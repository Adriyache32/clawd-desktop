"""Tests del detector de trabajo activo (sin GTK)."""
import json
import os
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from clawd import activity, core  # noqa: E402


def make_opencode_db(path: Path, updated_ms: int, directory: str = "/home/ana/tienda", title: str = "Arreglar login"):
    con = sqlite3.connect(path)
    con.execute("create table session (id text primary key, directory text, title text)")
    con.execute("create table message (id text primary key, session_id text, time_updated integer)")
    con.execute("insert into session values ('s1', ?, ?)", (directory, title))
    con.execute("insert into message values ('m1', 's1', ?)", (updated_ms,))
    con.commit()
    con.close()


def make_opencode_db_v2(path: Path, updated_ms: int, directory: str = "/home/ana/tienda",
                        title: str = "Arreglar login", archived_ms: int | None = None,
                        legacy_ms: int | None = None):
    """Esquema OpenCode v2: las sesiones viven en session_v2, no en message."""
    con = sqlite3.connect(path)
    con.execute("create table session (id text primary key, directory text, title text)")
    con.execute("create table message (id text primary key, session_id text, time_updated integer)")
    con.execute("create table session_v2 (id text primary key, directory text, title text, "
                "time_archived integer, time_updated integer)")
    con.execute("insert into session_v2 values ('s2', ?, ?, ?, ?)", (directory, title, archived_ms, updated_ms))
    if legacy_ms is not None:
        con.execute("insert into session values ('s1', '/home/viejo/legacy', 'Sesión vieja')")
        con.execute("insert into message values ('m1', 's1', ?)", (legacy_ms,))
    con.commit()
    con.close()


class HubTests(unittest.TestCase):
    def test_sesion_activa_de_claude(self):
        hub = core.Hub()
        hub.apply({"kind": "hook", "data": {
            "hook_event_name": "UserPromptSubmit", "session_id": "s1", "cwd": "/home/ana/tienda"}}, now=100)
        hub.apply({"kind": "hook", "data": {
            "hook_event_name": "PreToolUse", "session_id": "s1", "cwd": "/home/ana/tienda",
            "tool_name": "Bash", "tool_input": {"command": "npm test"}}}, now=101)
        act = activity.from_hub(hub, now=105)
        self.assertIsNotNone(act)
        self.assertEqual((act.agent, act.project), ("claude", "tienda"))
        self.assertIn("Bash", act.detail)

    def test_sesion_vieja_o_idle_no_cuenta(self):
        hub = core.Hub()
        hub.apply({"kind": "hook", "data": {
            "hook_event_name": "UserPromptSubmit", "session_id": "s1", "cwd": "/x/tienda"}}, now=100)
        self.assertIsNone(activity.from_hub(hub, now=100 + 10_000))
        hub.apply({"kind": "hook", "data": {"hook_event_name": "Stop", "session_id": "s1",
                                            "cwd": "/x/tienda"}}, now=200)
        self.assertIsNone(activity.from_hub(hub, now=205))


class OpenCodeTests(unittest.TestCase):
    def test_base_reciente(self):
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "opencode.db"
            now = 1_800_000_000.0
            make_opencode_db(db, int((now - 5) * 1000))
            act = activity.from_opencode(now=now, path=db)
        self.assertIsNotNone(act)
        self.assertEqual(act.agent, "opencode")
        self.assertEqual(act.project, "tienda")
        self.assertIn("Arreglar login", act.detail)

    def test_base_vieja_o_inexistente(self):
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "opencode.db"
            now = 1_800_000_000.0
            make_opencode_db(db, int((now - 600) * 1000))
            self.assertIsNone(activity.from_opencode(now=now, path=db))
            self.assertIsNone(activity.from_opencode(now=now, path=Path(d) / "no-existe.db"))

    def test_esquema_v2_session_v2(self):
        """OpenCode v2 guarda las sesiones en session_v2; message queda congelado."""
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "opencode.db"
            now = 1_800_000_000.0
            make_opencode_db_v2(db, int((now - 5) * 1000))
            act = activity.from_opencode(now=now, path=db)
        self.assertIsNotNone(act)
        self.assertEqual(act.agent, "opencode")
        self.assertEqual(act.project, "tienda")
        self.assertIn("Arreglar login", act.detail)

    def test_v2_gana_a_v1_congelado(self):
        """Si message (v1) tiene una marca vieja y session_v2 una reciente, manda v2."""
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "opencode.db"
            now = 1_800_000_000.0
            make_opencode_db_v2(db, int((now - 5) * 1000), legacy_ms=int((now - 600) * 1000))
            act = activity.from_opencode(now=now, path=db)
        self.assertIsNotNone(act)
        self.assertEqual(act.project, "tienda")

    def test_v2_sesion_archivada_ignorada(self):
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "opencode.db"
            now = 1_800_000_000.0
            make_opencode_db_v2(db, int((now - 5) * 1000), archived_ms=int((now - 10) * 1000))
            self.assertIsNone(activity.from_opencode(now=now, path=db))


class FileTests(unittest.TestCase):
    def test_sesion_reciente_de_claude_sin_hooks(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "projects"
            folder = root / "-home-ana-tienda"
            folder.mkdir(parents=True)
            path = folder / "s1.jsonl"
            path.write_text(json.dumps({"type": "user", "cwd": "/home/ana/tienda"}) + "\n", encoding="utf-8")
            now = path.stat().st_mtime + 10
            act = activity.from_claude_files(now=now, root=root)
            self.assertIsNotNone(act)
            self.assertEqual((act.agent, act.project), ("claude", "tienda"))
            self.assertIsNone(activity.from_claude_files(now=now + 600, root=root))

    def test_sesion_reciente_de_codex(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "sessions"
            folder = root / "2026" / "12"
            folder.mkdir(parents=True)
            path = folder / "s.jsonl"
            path.write_text("{}\n", encoding="utf-8")
            act = activity.from_codex_files(now=path.stat().st_mtime + 5, root=root)
            self.assertIsNotNone(act)
            self.assertEqual(act.agent, "codex")
            self.assertIsNone(activity.from_codex_files(now=path.stat().st_mtime + 600, root=root))


class ProcessTests(unittest.TestCase):
    def _proc(self, root: Path, pid: int, args: list[str], cwd: str) -> None:
        p = root / str(pid)
        p.mkdir(parents=True)
        (p / "cmdline").write_bytes(b"\0".join(a.encode() for a in args) + b"\0")
        if cwd:
            os.symlink(cwd, p / "cwd")

    def test_identifica_solo_procesos_de_un_disparo(self):
        self.assertIsNone(activity.identify(["/home/x/.opencode/bin/opencode", "serve", "--service"]))
        self.assertIsNone(activity.identify(["python3", "/x/claude-mascot.py"]))
        self.assertIsNone(activity.identify(["/usr/bin/claude"]))  # terminal abierta pero sin trabajo
        self.assertEqual(activity.identify(["claude", "-p", "haz algo"]), ("claude", "claude -p"))
        self.assertEqual(activity.identify(["opencode", "run", "test"]), ("opencode", "opencode run"))
        self.assertEqual(activity.identify(["codex", "exec", "test"]), ("codex", "codex exec"))
        self.assertEqual(activity.identify(["node", "/x/@anthropic-ai/claude-code/cli.js", "-p", "x"])[0],
                         "claude")

    def test_lee_proc(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "proc"
            self._proc(root, 100, ["claude", "-p", "revisa"], "/home/ana/proyecto")
            self._proc(root, 101, ["opencode", "serve"], "/home/ana/otro")
            items = activity.from_processes(now=1000.0, proc_root=root)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].agent, "claude")
        self.assertEqual(items[0].project, "proyecto")

    def test_detect_prioriza_el_mas_reciente_y_no_duplica(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "proc"
            self._proc(root, 1, ["claude", "-p", "x"], "/home/ana/proyecto")
            items = activity.detect_all(now=1000.0, claude_root=Path(d) / "vacio",
                                        codex_root=Path(d) / "vacio", opencode_db=Path(d) / "nada.db",
                                        proc_root=root)
        self.assertEqual([a.agent for a in items], ["claude"])

    def test_respaldo_sin_hub_ni_archivos(self):
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "opencode.db"
            now = time.time()
            make_opencode_db(db, int((now - 3) * 1000))
            items = activity.detect_all(now=now, opencode_db=db, claude_root=Path(d) / "vacio",
                                        codex_root=Path(d) / "vacio", proc_root=Path(d) / "proc")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].agent, "opencode")


class TextTests(unittest.TestCase):
    def test_frases(self):
        act = activity.Activity("opencode", "OpenCode", "tienda", "", "base local")
        self.assertEqual(activity.bubble_line(act), "OpenCode trabaja en tienda")
        self.assertIn("revisión", activity.help_text(act))
        self.assertEqual(activity.bubble_line(None), "")
        self.assertIn("Sin agentes", activity.help_text(None))


if __name__ == "__main__":
    unittest.main()
