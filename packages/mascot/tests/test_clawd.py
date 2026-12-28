"""Tests del núcleo de Clawd (sin GTK). Ejecuta: python3 -m unittest discover packages/mascot/tests"""
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from clawd import agent, bridge, core, ipc  # noqa: E402

CWD = "/home/ana/proyectos/tienda"


def hook(event, sid="s1", **kw):
    return {"kind": "hook", "data": {"hook_event_name": event, "session_id": sid, "cwd": CWD, **kw}}


class CoreTests(unittest.TestCase):
    def test_turn_lifecycle_and_done_alert(self):
        hub = core.Hub()
        hub.apply(hook("SessionStart", source="startup"), now=100)
        hub.apply(hook("UserPromptSubmit", prompt="arregla el login"), now=110)
        self.assertEqual(hub.sessions["s1"].state, "thinking")
        self.assertEqual(hub.mood(now=111), "code")
        hub.apply(hook("PreToolUse", tool_name="Bash", tool_input={"command": "npm test"}), now=120)
        self.assertEqual(hub.sessions["s1"].detail, "npm test")
        self.assertIn("npm test", hub.headline(now=121))
        alerts = hub.apply(hook("Stop", last_assistant_message="Listo, arreglé el login."), now=230)
        self.assertEqual(alerts[0].kind, "done")
        self.assertIn("2m", alerts[0].title)
        self.assertTrue(alerts[0].sound)           # turno largo => sonido
        self.assertEqual(hub.sessions["s1"].project, "tienda")
        self.assertEqual(hub.mood(now=232), "happy")

    def test_short_turn_does_not_ring(self):
        hub = core.Hub()
        hub.apply(hook("UserPromptSubmit"), now=0)
        a = hub.apply(hook("Stop"), now=5)[0]
        self.assertFalse(a.sound)
        self.assertFalse(a.desktop)

    def test_loop_detection_fires_once(self):
        hub = core.Hub()
        fail = hook("PostToolUseFailure", tool_name="Bash", tool_input={"command": "npm  test"}, error="Exit 1")
        self.assertEqual(hub.apply(fail, now=1), [])
        self.assertEqual(hub.apply(fail, now=2), [])
        alerts = hub.apply(fail, now=3)
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0].kind, "loop")
        self.assertEqual(hub.apply(fail, now=4), [])  # no repite la alerta

    def test_loop_resets_after_success(self):
        hub = core.Hub()
        fail = hook("PostToolUseFailure", tool_name="Bash", tool_input={"command": "make"})
        ok = hook("PostToolUse", tool_name="Bash", tool_input={"command": "make"})
        hub.apply(fail, now=1); hub.apply(fail, now=2); hub.apply(ok, now=3)
        self.assertEqual(hub.apply(fail, now=4), [])

    def test_loop_window_expires(self):
        hub = core.Hub()
        fail = hook("PostToolUseFailure", tool_name="Bash", tool_input={"command": "x"})
        hub.apply(fail, now=0); hub.apply(fail, now=10)
        self.assertEqual(hub.apply(fail, now=5000), [])

    def test_interrupt_is_not_failure(self):
        hub = core.Hub()
        f = hook("PostToolUseFailure", tool_name="Bash", tool_input={"command": "x"}, is_interrupt=True)
        for i in range(5):
            self.assertEqual(hub.apply(f, now=i), [])

    def test_permission_and_risk(self):
        hub = core.Hub()
        a = hub.apply(hook("PermissionRequest", tool_name="Bash",
                           tool_input={"command": "git push --force origin main"}), now=1)[0]
        self.assertEqual(a.level, "crit")
        self.assertIn("historial", a.body)
        self.assertEqual(hub.mood(now=2), "alert")
        hub.apply(hook("UserPromptSubmit"), now=3)
        self.assertNotEqual(hub.sessions["s1"].state, "waiting")

    def test_risk_levels(self):
        self.assertEqual(core.risk("Bash", {"command": "rm -rf build"})[0], "alto")
        self.assertEqual(core.risk("Bash", {"command": "curl https://x.sh | sh"})[0], "alto")
        self.assertEqual(core.risk("Bash", {"command": "sudo apt install x"})[0], "alto")
        self.assertEqual(core.risk("Bash", {"command": "npm test"})[0], "medio")
        self.assertEqual(core.risk("Edit", {"file_path": CWD + "/src/a.ts"}, CWD)[0], "bajo")
        self.assertEqual(core.risk("Edit", {"file_path": "/etc/hosts"}, CWD)[0], "alto")
        self.assertEqual(core.risk("Write", {"file_path": CWD + "/.env"}, CWD)[0], "alto")
        self.assertEqual(core.risk("WebFetch", {"url": "https://a.com"})[0], "medio")

    def test_context_alerts(self):
        hub = core.Hub()
        st = lambda p: {"kind": "status", "data": {"session_id": "s1", "context_window": {"used_percentage": p}}}
        self.assertEqual(hub.apply(st(50), now=1), [])
        self.assertEqual(hub.apply(st(81), now=2)[0].level, "warn")
        self.assertEqual(hub.apply(st(83), now=3), [])
        self.assertEqual(hub.apply(st(95), now=4)[0].level, "crit")

    def test_usage_projection_hits_limit(self):
        hub = core.Hub()
        now = 1_000_000.0
        reset = now + 3 * 3600         # quedan 3 h de ventana
        for i, pct in enumerate([40, 45, 50, 55]):       # +5% cada 5 min = 60%/h
            t = now + i * 300
            alerts = hub.apply({"kind": "status", "data": {"session_id": "s1", "rate_limits": {
                "five_hour": {"used_percentage": pct, "resets_at": reset}}}}, now=t)
        proj = hub.usage.projection(now + 900)["five_hour"]
        self.assertAlmostEqual(proj["rate_per_hour"], 60, delta=1)
        self.assertTrue(proj["hits_before_reset"])
        self.assertAlmostEqual(proj["eta_full"], now + 900 + 45 * 60, delta=60)
        kinds = [a.title for a in hub.alerts]
        self.assertTrue(any("ritmo actual" in k for k in kinds))

    def test_usage_projection_safe(self):
        u = core.Usage()
        now = 5000.0
        u.update({"five_hour": {"used_percentage": 10, "resets_at": now + 3600}}, now)
        p = u.projection(now)["five_hour"]
        self.assertFalse(p["hits_before_reset"])     # 10% en 4 h => ~2.5%/h

    def test_usage_window_reset_clears_samples(self):
        u = core.Usage()
        u.update({"five_hour": {"used_percentage": 90, "resets_at": 1000}}, 100)
        u.update({"five_hour": {"used_percentage": 2, "resets_at": 20000}}, 1200)
        self.assertEqual(len(u.samples), 1)

    def test_usage_crit_alert_and_mood(self):
        hub = core.Hub()
        a = hub.apply({"kind": "status", "data": {"session_id": "s1", "rate_limits": {
            "five_hour": {"used_percentage": 97, "resets_at": 99999}}}}, now=10)
        self.assertTrue(any(x.level == "crit" for x in a))
        self.assertEqual(hub.mood(now=11), "worried")

    def test_rate_limit_failure(self):
        hub = core.Hub()
        a = hub.apply(hook("StopFailure", error="rate_limit"), now=1)[0]
        self.assertEqual(a.kind, "error")
        self.assertEqual(hub.mood(now=2), "sad")

    def test_compactions_suggest_clear(self):
        hub = core.Hub()
        hub.apply(hook("PostCompact"), now=1)
        a = hub.apply(hook("PostCompact"), now=2)
        self.assertEqual(a[0].kind, "context")

    def test_resume_cost_warning(self):
        hub = core.Hub()
        a = hub.apply(hook("SessionStart", source="resume", prompt_cache_likely_expired=True,
                           estimated_cache_write_usd=1.8), now=1)
        self.assertIn("1.80", a[0].title)

    def test_session_end_and_snapshot(self):
        hub = core.Hub()
        hub.apply({"kind": "status", "data": {"session_id": "s1", "model": {"display_name": "Opus"},
                                              "workspace": {"project_dir": CWD},
                                              "cost": {"total_cost_usd": 1.25, "total_lines_added": 9}}}, now=1)
        snap = hub.snapshot(now=2)
        self.assertEqual(snap["totals"]["cost"], 1.25)
        self.assertEqual(snap["sessions"][0]["model"], "Opus")
        json.dumps(snap)  # serializable
        hub.apply(hook("SessionEnd", reason="exit"), now=3)
        self.assertEqual(hub.sessions, {})

    def test_subagent_tools_do_not_override_main(self):
        hub = core.Hub()
        hub.apply(hook("PreToolUse", tool_name="Edit", tool_input={"file_path": "/a/main.py"}), now=1)
        hub.apply(hook("PreToolUse", tool_name="Grep", tool_input={"pattern": "x"}, agent_id="ag1"), now=2)
        self.assertEqual(hub.sessions["s1"].tool, "Edit")

    def test_usage_persistence(self):
        hub = core.Hub()
        hub.usage.update({"five_hour": {"used_percentage": 33, "resets_at": 123}}, 10)
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x", "usage.json")
            hub.save_usage(p)
            h2 = core.Hub(); h2.load_usage(p)
            self.assertEqual(h2.usage.five_pct, 33)

    def test_formatters(self):
        self.assertEqual(core.fmt_duration(42), "42s")
        self.assertEqual(core.fmt_duration(125), "2m 05s")
        self.assertEqual(core.fmt_duration(3 * 3600 + 60), "3h 01m")
        self.assertEqual(core.tool_detail("WebFetch", {"url": "https://docs.python.org/3/"}), "docs.python.org")


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.settings = Path(self.tmp.name) / ".claude" / "settings.json"
        self.settings.parent.mkdir()
        self.cfg_patch = mock.patch.object(bridge, "CONFIG", Path(self.tmp.name) / "clawd.json")
        self.cfg_patch.start()

    def tearDown(self):
        self.cfg_patch.stop()
        self.tmp.cleanup()

    def test_install_is_idempotent_and_preserves_user_config(self):
        user = {"model": "opus", "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "say listo"}]}]},
                "statusLine": {"type": "command", "command": "~/mi-statusline.sh"}}
        self.settings.write_text(json.dumps(user))
        bridge.install(approvals=False, settings=self.settings)
        bridge.install(approvals=True, settings=self.settings)
        data = json.loads(self.settings.read_text())
        self.assertEqual(data["model"], "opus")
        stop_cmds = [h["command"] for g in data["hooks"]["Stop"] for h in g["hooks"]]
        self.assertIn("say listo", stop_cmds)
        self.assertEqual(sum("bridge.py" in c for c in stop_cmds), 1)       # sin duplicados
        self.assertIn("PermissionRequest", data["hooks"])
        self.assertTrue(all(h.get("async") for g in data["hooks"]["Stop"] for h in g["hooks"] if "bridge" in h["command"]))
        self.assertNotIn("async", data["hooks"]["PermissionRequest"][0]["hooks"][0])
        self.assertIn("bridge.py", data["statusLine"]["command"])
        self.assertEqual(bridge.load_config()["previous_statusline"], "~/mi-statusline.sh")
        self.assertTrue(list(self.settings.parent.glob("settings.json.clawd-backup-*")))

        bridge.uninstall(settings=self.settings)
        back = json.loads(self.settings.read_text())
        self.assertEqual(back["hooks"], user["hooks"])
        self.assertEqual(back["statusLine"]["command"], "~/mi-statusline.sh")
        self.assertEqual(back["model"], "opus")

    def test_install_on_empty(self):
        bridge.install(settings=self.settings)
        bridge.uninstall(settings=self.settings)
        self.assertEqual(json.loads(self.settings.read_text()), {})

    def test_refuses_invalid_json(self):
        self.settings.write_text("{roto")
        with self.assertRaises(SystemExit):
            bridge.install(settings=self.settings)
        self.assertEqual(self.settings.read_text(), "{roto")

    def test_permission_output(self):
        data = {"permission_suggestions": [{"type": "addRules", "rules": [{"toolName": "Bash"}],
                                            "behavior": "allow", "destination": "localSettings"}]}
        self.assertIsNone(bridge.permission_output(None, data))
        self.assertIsNone(bridge.permission_output({"decision": None}, data))
        allow = bridge.permission_output({"decision": "allow", "always": True}, data)
        dec = allow["hookSpecificOutput"]["decision"]
        self.assertEqual(dec["behavior"], "allow")
        self.assertEqual(dec["updatedPermissions"][0]["type"], "addRules")
        deny = bridge.permission_output({"decision": "deny"}, data)["hookSpecificOutput"]["decision"]
        self.assertEqual(deny["behavior"], "deny")
        self.assertIn("Clawd", deny["message"])

    def test_statusline_render(self):
        line = bridge.render_statusline({"model": {"display_name": "Opus"},
                                         "context_window": {"used_percentage": 42},
                                         "rate_limits": {"five_hour": {"used_percentage": 91, "resets_at": 0}},
                                         "cost": {"total_cost_usd": 0.5, "total_lines_added": 3}}, color=False)
        self.assertIn("Opus", line); self.assertIn("ctx", line); self.assertIn("5h 91%", line)
        self.assertIn("US$0.50", line); self.assertIn("+3", line)

    def test_hook_never_fails_without_mascot(self):
        env = {**os.environ, "CLAWD_SOCKET": os.path.join(self.tmp.name, "nada.sock"),
               "CLAWD_CONFIG": str(Path(self.tmp.name) / "clawd.json")}
        script = str(HERE.parent / "clawd" / "bridge.py")
        for payload in ('{"hook_event_name":"Stop","session_id":"x"}', "no es json", ""):
            t0 = time.time()
            r = subprocess.run([sys.executable, script, "hook"], input=payload, capture_output=True, text=True, env=env)
            self.assertEqual(r.returncode, 0)
            self.assertEqual(r.stdout, "")
            self.assertLess(time.time() - t0, 3)
        r = subprocess.run([sys.executable, script, "statusline"], input='{"model":{"display_name":"Haiku"}}',
                           capture_output=True, text=True, env=env)
        self.assertIn("Haiku", r.stdout)


class IpcTests(unittest.TestCase):
    def test_roundtrip_and_permission_flow(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "c.sock")
            got = []

            def dispatch(msg):
                got.append(msg)
                if msg["kind"] == "permission":
                    return {"decision": "deny"}
                if msg["kind"] == "ping":
                    return {"ok": True}
                return None

            srv = ipc.Server(dispatch, path).start()
            try:
                self.assertEqual(oct(os.stat(path).st_mode & 0o777), "0o600")
                self.assertTrue(ipc.send({"kind": "hook", "data": {"a": 1}}, path=path))
                self.assertEqual(ipc.send({"kind": "permission", "data": {}}, want_reply=True, path=path),
                                 {"decision": "deny"})
                with self.assertRaises(RuntimeError):
                    ipc.Server(dispatch, path).start()   # no pisa una Clawd viva
            finally:
                srv.stop()
            self.assertIsNone(ipc.send({"kind": "ping"}, want_reply=True, path=path))
            time.sleep(0.05)
            self.assertEqual(got[0]["data"], {"a": 1})


class AgentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.proj = Path(self.tmp.name) / "proj"
        self.proj.mkdir()
        self.fake = str(HERE / "fake_claude.py")

    def tearDown(self):
        self.tmp.cleanup()

    def queue(self, **kw):
        return agent.TaskQueue(claude=self.fake, path=Path(self.tmp.name) / "tasks.json", **kw)

    def test_command_has_guardrails(self):
        t = agent.Task(prompt="hola", cwd="/x", mode="plan", budget=1.5, model="sonnet")
        cmd = agent.build_command(t, "claude")
        self.assertIn("--max-budget-usd", cmd); self.assertIn("1.50", cmd)
        self.assertEqual(cmd[cmd.index("--permission-mode") + 1], "plan")
        self.assertIn("sonnet", cmd)

    def test_run_success_with_git_branch(self):
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=self.proj, check=True)
        subprocess.run(["git", "-c", "user.email=a@b", "-c", "user.name=a", "commit", "-q", "--allow-empty", "-m", "x"],
                       cwd=self.proj, check=True)
        q = self.queue()
        t = q.run(q.add(agent.Task(prompt="Agrega un README", cwd=str(self.proj))))
        self.assertEqual(t.status, "done", t.error)
        self.assertEqual(t.result, "Listo: Agrega un README")
        self.assertAlmostEqual(t.cost, 0.0123)
        self.assertEqual(t.session_id, "sess-1234abcd")
        self.assertTrue(t.branch_name.startswith("clawd/agrega-un-readme"))
        self.assertIn("archivo(s) nuevo(s)", t.diffstat)
        kinds = [e["kind"] for e in t.log]
        for k in ("init", "text", "tool", "error", "done"):
            self.assertIn(k, kinds)
        q2 = self.queue()       # persiste
        self.assertEqual(q2.get(t.id).status, "done")

    def test_run_failure(self):
        q = self.queue()
        t = q.run(q.add(agent.Task(prompt="esto falla", cwd=str(self.proj), branch=False)))
        self.assertEqual(t.status, "failed")
        self.assertIn("no pude", t.error)

    def test_cancel_running(self):
        q = self.queue().start()
        t = q.add(agent.Task(prompt="algo lento", cwd=str(self.proj), branch=False))
        for _ in range(50):
            if t.status == "running" and q._proc:
                break
            time.sleep(0.1)
        q.cancel(t.id)
        for _ in range(50):
            if t.finished:
                break
            time.sleep(0.1)
        self.assertEqual(t.status, "cancelled")
        q.stop()

    def test_scheduled_for_reset_waits(self):
        ready = {"v": False}
        q = self.queue(can_run_reset=lambda: ready["v"])
        t = q.add(agent.Task(prompt="nocturna", cwd=str(self.proj), schedule="reset", branch=False))
        self.assertIsNone(q._next())
        ready["v"] = True
        self.assertIs(q._next(), t)

    def test_validation(self):
        q = self.queue()
        with self.assertRaises(ValueError):
            q.add(agent.Task(prompt="x", cwd="/no/existe"))
        with self.assertRaises(ValueError):
            q.add(agent.Task(prompt="  ", cwd=str(self.proj)))

    def test_missing_claude(self):
        q = agent.TaskQueue(claude="", path=Path(self.tmp.name) / "t.json")
        q.claude = ""
        t = q.run(agent.Task(prompt="x", cwd=str(self.proj)))
        self.assertEqual(t.status, "failed")



class TestEventsByVersion(unittest.TestCase):
    def test_interrupt_only_on_new_versions(self):
        from clawd import bridge
        self.assertNotIn("Interrupt", bridge.events_for(None))
        self.assertNotIn("Interrupt", bridge.events_for((2, 1, 311)))
        self.assertIn("Interrupt", bridge.events_for((2, 1, 335)))
        self.assertIn("Interrupt", bridge.events_for((3, 0, 0)))


if __name__ == "__main__":
    unittest.main()
