"""Tests de Clawd 5: Guardián, proveedores, Consejo, extensiones, configuración en un clic."""
import io
import json
import os
import stat
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from clawd import agent, bridge, core, council, extensions, guard, onboarding, providers  # noqa: E402

FAKE = str(HERE / "fake_claude.py")


# --------------------------------------------------------------------------- guardián

class GuardTests(unittest.TestCase):
    cwd = "/home/u/proyecto"

    def ev(self, tool, inp, **kw):
        return guard.evaluate(tool, inp, self.cwd, **kw)[0]

    def test_catastrophic_always_denied(self):
        for cmd in ("rm -rf ~", "rm -rf ~/", "rm -rf /", "rm -r -f $HOME", "sudo rm -rf --no-preserve-root /", "mkfs.ext4 /dev/sda1",
                    ":(){ :|:& };:", "dd if=/dev/zero of=/dev/sda"):
            self.assertEqual(self.ev("Bash", {"command": cmd}), "deny", cmd)
            self.assertEqual(self.ev("Bash", {"command": cmd}, super_power=True), "deny", cmd)

    def test_risky_asks_in_vigilante_denies_in_strict(self):
        self.assertEqual(self.ev("Bash", {"command": "git push --force origin main"}), "deny")
        cmd = {"command": "git push --force origin feature/x"}
        self.assertEqual(self.ev("Bash", cmd, level="vigilante"), "ask")
        self.assertEqual(self.ev("Bash", cmd, level="estricto"), "deny")

    def test_secrets(self):
        self.assertEqual(self.ev("Bash", {"command": "cat .env"}), "ask")
        self.assertEqual(self.ev("Read", {"file_path": "/home/u/.ssh/id_rsa"}), "ask")
        self.assertEqual(self.ev("Read", {"file_path": "/home/u/.ssh/id_rsa"}, level="estricto"), "deny")

    def test_safe_command(self):
        self.assertTrue(guard.safe_command("git status && npm test"))
        self.assertTrue(guard.safe_command("ls -la | grep src"))
        self.assertFalse(guard.safe_command("echo hola > archivo.txt"))
        self.assertFalse(guard.safe_command("ls $(rm -rf x)"))
        self.assertFalse(guard.safe_command("npm install left-pad"))

    def test_super_power_allows_only_safe_things(self):
        self.assertEqual(self.ev("Read", {"file_path": "src/app.py"}, super_power=True), "allow")
        self.assertEqual(self.ev("Edit", {"file_path": self.cwd + "/src/app.py"}, super_power=True), "allow")
        self.assertEqual(self.ev("Bash", {"command": "pytest -q"}, super_power=True), "allow")
        self.assertNotEqual(self.ev("Edit", {"file_path": "/etc/hosts"}, super_power=True), "allow")
        self.assertNotEqual(self.ev("Bash", {"command": "npm install x"}, super_power=True), "allow")
        self.assertIsNone(self.ev("Bash", {"command": "rm -rf node_modules"}, level="off"))
        self.assertIsNone(self.ev("Read", {"file_path": "src/app.py"}))

    def test_off_and_custom_rules(self):
        self.assertIsNone(self.ev("Bash", {"command": "git push --force"}, level="off"))
        self.assertEqual(self.ev("Bash", {"command": "terraform destroy -auto-approve"},
                                 extra_block=["terraform destroy"]), "deny")
        self.assertIsNone(self.ev("Bash", {"command": "ls"}, extra_block=["[inválida"]))

    def test_hook_output_shape(self):
        out = guard.hook_output("deny", "borraría tu disco")
        h = out["hookSpecificOutput"]
        self.assertEqual(h["hookEventName"], "PreToolUse")
        self.assertEqual(h["permissionDecision"], "deny")
        self.assertIn("Guardián", h["permissionDecisionReason"])
        self.assertIsNone(guard.hook_output(None, ""))


class GuardBridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = Path(self.tmp.name) / "config.json"
        self.p = mock.patch.object(bridge, "CONFIG", self.cfg)
        self.p.start()

    def tearDown(self):
        self.p.stop()
        self.tmp.cleanup()

    def run_guard(self, payload):
        buf = io.StringIO()
        with mock.patch("sys.stdin", io.StringIO(json.dumps(payload))), redirect_stdout(buf), \
                mock.patch.object(bridge.ipc, "send", return_value=None):
            self.assertEqual(bridge.main(["guard"]), 0)
        return json.loads(buf.getvalue()) if buf.getvalue() else None

    def test_cmd_guard_blocks_and_respects_level(self):
        out = self.run_guard({"tool_name": "Bash", "tool_input": {"command": "rm -rf ~"}, "cwd": "/tmp"})
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.cfg.write_text(json.dumps({"guard_level": "off"}))
        self.assertIsNone(self.run_guard({"tool_name": "Bash", "tool_input": {"command": "rm -rf ~"}, "cwd": "/tmp"}))

    def test_cmd_guard_never_crashes(self):
        buf = io.StringIO()
        with mock.patch("sys.stdin", io.StringIO("no es json")), redirect_stdout(buf):
            self.assertEqual(bridge.main(["guard"]), 0)

    def test_install_adds_guard_and_uninstall_removes_it(self):
        settings = Path(self.tmp.name) / "settings.json"
        settings.write_text(json.dumps({"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [
            {"type": "command", "command": "mi-hook"}]}]}}))
        bridge.install(settings=settings)
        data = json.loads(settings.read_text())
        groups = data["hooks"]["PreToolUse"]
        ours = [g for g in groups if g.get("matcher") == guard.MATCHER]
        self.assertEqual(len(ours), 1)
        self.assertIn("guard", ours[0]["hooks"][0]["command"])
        self.assertEqual(json.loads(self.cfg.read_text()).get("guard_level"), "vigilante")
        bridge.uninstall(settings=settings)
        data = json.loads(settings.read_text())
        cmds = [h["command"] for g in data["hooks"]["PreToolUse"] for h in g["hooks"]]
        self.assertEqual(cmds, ["mi-hook"])


class HubGuardTests(unittest.TestCase):
    def test_guard_events_counted_and_alerted(self):
        hub = core.Hub()
        alerts = hub.apply({"kind": "guard", "data": {"decision": "deny", "tool": "Bash",
                                                      "input": {"command": "rm -rf ~"}, "reason": "borraría tu disco",
                                                      "session_id": "s1", "cwd": "/home/u/web"}})
        self.assertTrue(any(a.kind == "guard" and a.level == "crit" for a in alerts))
        hub.apply({"kind": "guard", "data": {"decision": "allow", "tool": "Read", "session_id": "s1",
                                             "cwd": "/home/u/web"}})
        snap = hub.snapshot()
        self.assertEqual(snap["guard"]["stats"], {"deny": 1, "ask": 0, "allow": 1})
        self.assertEqual(snap["guard"]["log"][0]["project"], "web")


# --------------------------------------------------------------------------- proveedores

class FakeLLM(BaseHTTPRequestHandler):
    calls: list = []

    def log_message(self, *_a):
        pass

    def _send(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/ok/models"):
            self._send(200, {"data": [{"id": "llama-3.1-8b"}, {"id": "llama-3.3-70b"}, {"id": "text-embed-3"}]})
        else:
            self._send(404, {})

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(n))
        FakeLLM.calls.append((self.path, body["model"], self.headers.get("Authorization")))
        if self.path.startswith("/limited"):
            self._send(429, {"error": "rate"})
            return
        question = body["messages"][-1]["content"]
        if "Opinión A" in question:
            text = "RESPUESTA: usar SQLite\nCOINCIDEN:\n- simple\nDIFIEREN: nada relevante\nCONFIANZA: alta, coinciden"
        else:
            text = f"<think>pienso</think>respuesta de {body['model']}"
        self._send(200, {"choices": [{"message": {"content": text}}]})


class ProviderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), FakeLLM)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{cls.srv.server_port}"
        cls.fake = {
            "ok": providers.Provider("ok", "OK", url + "/ok", prefer=(r"llama-3\.3-70b",), quality=90),
            "lim": providers.Provider("lim", "Limitado", url + "/limited", quality=95, fixed=("m1",)),
            "free": providers.Provider("free", "Gratis", url + "/ok", needs_key=False, quality=50, fixed=("f1",)),
        }

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patches = [mock.patch.dict(providers.PROVIDERS, self.fake, clear=True),
                        mock.patch.object(providers, "KEYS", Path(self.tmp.name) / "keys.json"),
                        mock.patch.object(providers, "CACHE", Path(self.tmp.name) / "cache"),
                        mock.patch.object(providers, "ollama_models", return_value=[])]
        for p in self.patches:
            p.start()
        providers._models_cache.clear()
        providers.save_key("ok", "k-ok")
        providers.save_key("lim", "k-lim")
        FakeLLM.calls.clear()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        providers._models_cache.clear()
        self.tmp.cleanup()

    def test_keys_are_private(self):
        mode = stat.S_IMODE(os.stat(providers.KEYS).st_mode)
        self.assertEqual(mode, 0o600)
        self.assertEqual(providers.key_for("ok"), "k-ok")
        providers.save_key("ok", None)
        self.assertEqual(providers.key_for("ok"), "")

    def test_list_and_best_model(self):
        models = providers.list_models("ok")
        self.assertEqual(models, ["llama-3.1-8b", "llama-3.3-70b"])     # sin embeddings
        self.assertEqual(providers.best_model("ok"), "llama-3.3-70b")
        self.assertGreater(providers._version_key("glm-5.3"), providers._version_key("glm-4.7"))

    def test_chat_strips_thinking_and_sends_key(self):
        text = providers.chat("ok", "llama-3.3-70b", [{"role": "user", "content": "hola"}])
        self.assertEqual(text, "respuesta de llama-3.3-70b")
        self.assertEqual(FakeLLM.calls[-1][2], "Bearer k-ok")

    def test_chat_auto_falls_back_with_friendly_error(self):
        with self.assertRaises(providers.ProviderError) as cm:
            providers.chat("lim", "m1", [{"role": "user", "content": "hola"}])
        self.assertIn("cupo", str(cm.exception))
        text, used = providers.chat_auto([{"role": "user", "content": "hola"}],
                                         [{"provider": "lim", "model": "m1"}, {"provider": "ok", "model": "x"}])
        self.assertEqual(used["provider"], "ok")
        self.assertIn("respuesta", text)

    def test_missing_key_is_clear(self):
        providers.save_key("ok", None)
        with self.assertRaises(providers.ProviderError) as cm:
            providers.chat("ok", "x", [{"role": "user", "content": "hola"}])
        self.assertIn("falta la clave", str(cm.exception))

    def test_recommend_orders_by_quality(self):
        recs = providers.recommend()
        self.assertEqual([r["provider"] for r in recs], ["lim", "ok", "free"])
        self.assertTrue(all(r["reason"] for r in recs))

    def test_council_end_to_end(self):
        members = [{"provider": "ok", "model": "a"}, {"provider": "free", "model": "b"},
                   {"provider": "lim", "model": "m1"}]
        seen = []
        out = council.ask("¿SQLite o Postgres?", members=members, on_progress=lambda k, d: seen.append(k))
        self.assertNotIn("error", out)
        self.assertEqual(sum(1 for m in out["members"] if m["answer"]), 2)   # el limitado falla
        sec = council.sections(out["synthesis"])
        self.assertEqual(sec["RESPUESTA"], "usar SQLite")
        self.assertTrue(sec["CONFIANZA"].startswith("alta"))
        self.assertIn("chair", seen)

    def test_council_needs_two(self):
        out = council.ask("hola", members=[{"provider": "ok", "model": "a"}])
        self.assertEqual(out["error"], council.NEEDS_MORE)
        self.assertEqual(council.pick_members(recs=[]), [])

    def test_pick_members_diverse(self):
        recs = [{"provider": "ok", "model": "a"}, {"provider": "ok", "model": "b"}, {"provider": "free", "model": "c"}]
        self.assertEqual([m["provider"] for m in council.pick_members(recs=recs)], ["ok", "free"])
        self.assertEqual(len(council.pick_members(recs=recs[:2])), 2)


class SectionsTests(unittest.TestCase):
    def test_tolerant_parsing(self):
        sec = council.sections("**RESPUESTA:** Usa A.\nMás detalle\n## COINCIDEN\n- x\nCONFIANZA: media")
        self.assertEqual(sec["RESPUESTA"], "Usa A.\nMás detalle")
        self.assertEqual(sec["COINCIDEN"], "- x")
        self.assertEqual(sec["DIFIEREN"], "")
        self.assertEqual(sec["CONFIANZA"], "media")


# --------------------------------------------------------------------------- extensiones

class ExtensionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": self.tmp.name})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_bundled_skills_are_valid(self):
        bundled = extensions.bundled_skills()
        self.assertGreaterEqual(len(bundled), 6)
        for s in bundled:
            self.assertTrue(s["description"], s["name"])
            self.assertEqual(s["name"], s["dir"])

    def test_install_and_remove_skill(self):
        ok, _ = extensions.install_skill("depurar-bug")
        self.assertTrue(ok)
        names = [s["dir"] for s in extensions.skills()]
        self.assertIn("depurar-bug", names)
        self.assertTrue(extensions.remove_skill("depurar-bug")[0])
        self.assertNotIn("depurar-bug", [s["dir"] for s in extensions.skills()])

    def test_never_removes_foreign_skills(self):
        mine = Path(self.tmp.name) / "skills" / "propia"
        mine.mkdir(parents=True)
        (mine / "SKILL.md").write_text("---\nname: propia\ndescription: x\n---\n")
        self.assertFalse(extensions.remove_skill("propia")[0])
        self.assertTrue(mine.exists())

    def test_create_skill(self):
        ok, _ = extensions.create_skill("Estilo de mi Equipo", "al escribir React", "Usa componentes funcionales.")
        self.assertTrue(ok)
        info = next(s for s in extensions.skills() if s["dir"] == "estilo-de-mi-equipo")
        self.assertEqual(info["description"], "al escribir React")
        self.assertFalse(extensions.create_skill("", "", "")[0])

    def test_mcp_servers_reads_claude_json(self):
        (Path(self.tmp.name) / ".claude.json").write_text(json.dumps({"mcpServers": {"memory": {"command": "npx"}}}))
        self.assertIn("memory", extensions.mcp_servers())

    def test_add_mcp_validates_and_calls_cli(self):
        self.assertFalse(extensions.add_mcp("mal nombre", ["npx", "x"])[0])
        with mock.patch.object(extensions, "_run", return_value=(True, "ok")) as run:
            ok, _ = extensions.add_mcp("memory", ["npx", "-y", "@modelcontextprotocol/server-memory"])
        self.assertTrue(ok)
        args = run.call_args[0][0]
        self.assertEqual(args[:4], ["mcp", "add", "-s", "user"])
        self.assertIn("memory", args)


# --------------------------------------------------------------------------- un clic + agente

class OnboardingTests(unittest.TestCase):
    def test_super_power_is_reversible(self):
        cfg = {"default_mode": "edit", "guard_level": "off"}
        onboarding.apply_super(cfg, True)
        self.assertEqual((cfg["default_mode"], cfg["guard_level"], cfg["council_tasks"]), ("auto", "vigilante", True))
        onboarding.apply_super(cfg, False)
        self.assertEqual(cfg["default_mode"], "edit")
        self.assertEqual(cfg["guard_level"], "off")
        self.assertNotIn("council_tasks", cfg)
        self.assertFalse(cfg["super_power"])

    def test_checklist_is_human(self):
        d = {"claude": "", "claude_version": "", "ollama_models": [], "ollama_pick": "qwen3:4b",
             "ollama_pick_why": "equilibrado", "ram_gb": 8, "keys": [], "npx": True, "uvx": False, "git": True,
             "notify": False}
        items = onboarding.checklist(d)
        self.assertEqual(len(items), 6)
        self.assertFalse(items[0][0])
        self.assertIn("qwen3:4b", items[1][2])

    def test_tutorial_actions_are_known(self):
        for _k, _t, _d, _c, action in onboarding.TUTORIAL:
            self.assertTrue(action == "demo" or action.startswith("page:"))


class FakeCouncil:
    NEEDS_MORE = council.NEEDS_MORE
    sections = staticmethod(council.sections)

    def __init__(self, n=2):
        self.n, self.calls = n, []

    def pick_members(self):
        return [{"provider": "x", "model": str(i)} for i in range(self.n)]

    def plan(self, task, files, members):
        self.calls.append(("plan", task, files))
        return {"synthesis": "RESPUESTA: 1. leer 2. testear\nCONFIANZA: alta"}

    def review(self, task, result, diff, members):
        self.calls.append(("review", task, result))
        return {"synthesis": "RESPUESTA: bien\nVEREDICTO: aprobar"}


class AgentCouncilTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def queue(self, fake):
        return agent.TaskQueue(claude=FAKE, path=self.dir / "tasks.json", council=fake)

    def test_council_plans_and_reviews(self):
        fake = FakeCouncil()
        q = self.queue(fake)
        t = q.run(agent.Task(prompt="agrega tests", cwd=str(self.dir), branch=False, council=True))
        self.assertEqual(t.status, "done")
        self.assertEqual(t.council_plan, "1. leer 2. testear")
        self.assertIn("VEREDICTO", t.review)
        self.assertEqual([c[0] for c in fake.calls], ["plan", "review"])
        self.assertIn("consejo", [e["kind"] for e in t.log])
        cmd = agent.build_command(t, "claude")
        self.assertIn("1. leer 2. testear", cmd[2])

    def test_council_skipped_without_models(self):
        fake = FakeCouncil(n=1)
        t = self.queue(fake).run(agent.Task(prompt="hola", cwd=str(self.dir), branch=False, council=True))
        self.assertEqual(t.status, "done")
        self.assertEqual(fake.calls, [])
        self.assertTrue(any("omitido" in e["text"] for e in t.log))

    def test_council_off_by_default(self):
        fake = FakeCouncil()
        self.queue(fake).run(agent.Task(prompt="hola", cwd=str(self.dir), branch=False))
        self.assertEqual(fake.calls, [])


class CliTests(unittest.TestCase):
    def test_new_subcommands_dispatch(self):
        with mock.patch.object(bridge, "cli_more", return_value=0) as cm:
            for sub in ("setup", "models", "key", "council", "ext", "super"):
                self.assertEqual(bridge.main([sub, "x"]), 0)
        self.assertEqual(cm.call_count, 6)

    def test_council_cli_requires_question(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(bridge.cli_more("council", []), 2)
        self.assertIn("Uso", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
