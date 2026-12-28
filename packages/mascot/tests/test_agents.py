"""Registro de agentes y comandos connect/disconnect/doctor."""
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from clawd import agents, bridge  # noqa: E402


class RegistroTests(unittest.TestCase):
    def test_tres_agentes(self):
        self.assertEqual(sorted(agents.AGENTS), ["claude", "codex", "opencode"])

    def test_detect_all_no_revienta(self):
        falsos = {
            "claude": agents.Agent("claude", "Claude Code", "hooks", Path("/nada/settings.json"), "claude", ""),
            "opencode": agents.Agent("opencode", "OpenCode", "sqlite", Path("/nada/opencode.db"), "opencode", ""),
            "codex": agents.Agent("codex", "Codex", "sessions", Path("/nada/sessions"), "codex", ""),
        }
        with mock.patch.dict(agents.AGENTS, falsos), \
                mock.patch.object(agents.shutil, "which", return_value=None):
            out = agents.detect_all()
        self.assertEqual(set(out), {"claude", "codex", "opencode"})
        self.assertFalse(any(out.values()))

    def test_agente_desconocido(self):
        with self.assertRaises(KeyError):
            agents.get("cursor")

    def test_claude_connected_detecta_hooks(self):
        with tempfile.TemporaryDirectory() as d:
            settings = Path(d) / "settings.json"
            settings.write_text(json.dumps({"hooks": {"Stop": [
                {"hooks": [{"type": "command", "command": "python3 /x/clawd/bridge.py hook"}]}]}}))
            agente = agents.Agent("claude", "Claude Code", "hooks", settings, "claude", "")
            self.assertTrue(agente.connected())

    def test_claude_connected_sin_hooks(self):
        with tempfile.TemporaryDirectory() as d:
            settings = Path(d) / "settings.json"
            settings.write_text(json.dumps({"hooks": {"Stop": [
                {"hooks": [{"type": "command", "command": "notify-send hola"}]}]}}))
            agente = agents.Agent("claude", "Claude Code", "hooks", settings, "claude", "")
            self.assertFalse(agente.connected())

    def test_settings_json_invalido_no_conecta(self):
        with tempfile.TemporaryDirectory() as d:
            settings = Path(d) / "settings.json"
            settings.write_text("{esto no es json")
            agente = agents.Agent("claude", "Claude Code", "hooks", settings, "claude", "")
            self.assertFalse(agente.connected())


class ConnectTests(unittest.TestCase):
    def test_dry_run_no_escribe(self):
        with tempfile.TemporaryDirectory() as d:
            settings = Path(d) / "settings.json"
            settings.write_text("{}")
            agente = agents.Agent("claude", "Claude Code", "hooks", settings, "claude", "")
            buf = io.StringIO()
            with mock.patch.dict(agents.AGENTS, {"claude": agente}), \
                    mock.patch.object(bridge, "install") as inst, \
                    mock.patch.object(agents, "mark") as mark, \
                    redirect_stdout(buf):
                self.assertEqual(bridge.cmd_connect(["claude", "--dry-run"]), 0)
            inst.assert_not_called()
            mark.assert_not_called()
            self.assertIn("escribiría", buf.getvalue())

    def test_agente_no_instalado_avisa(self):
        buf = io.StringIO()
        agente = agents.Agent("codex", "Codex", "sessions", Path("/nada"), "codex-inexistente", "")
        with mock.patch.dict(agents.AGENTS, {"codex": agente}), \
                mock.patch.object(agents.shutil, "which", return_value=None), redirect_stdout(buf):
            self.assertEqual(bridge.cmd_connect(["codex"]), 0)
        self.assertIn("no está instalado", buf.getvalue())

    def test_connect_claude_escribe_y_marca(self):
        with tempfile.TemporaryDirectory() as d:
            settings = Path(d) / "settings.json"
            settings.write_text("{}")
            agente = agents.Agent("claude", "Claude Code", "hooks", settings, "claude", "")
            with mock.patch.dict(agents.AGENTS, {"claude": agente}), \
                    mock.patch.object(bridge, "install") as inst, \
                    mock.patch.object(agents, "mark") as mark, \
                    redirect_stdout(io.StringIO()):
                self.assertEqual(bridge.cmd_connect(["claude"]), 0)
            inst.assert_called_once()
            mark.assert_called_once_with("claude", True)

    def test_connect_dos_veces_no_duplica(self):
        with tempfile.TemporaryDirectory() as d:
            settings = Path(d) / "settings.json"
            settings.write_text(json.dumps({"hooks": {}}))
            with mock.patch.object(bridge, "claude_settings_path", return_value=settings), \
                    mock.patch.object(bridge, "claude_version", return_value=(2, 1, 358)), \
                    mock.patch.object(bridge, "load_config", return_value={}), \
                    mock.patch.object(bridge, "save_config"):
                bridge.install()
                bridge.install()
            data = json.loads(settings.read_text())
            for groups in data["hooks"].values():
                comandos = [h["command"] for g in groups for h in g["hooks"]]
                self.assertEqual(len(comandos), len(set(comandos)))


class DoctorTests(unittest.TestCase):
    def test_doctor_lista_los_tres(self):
        buf = io.StringIO()
        with mock.patch.object(bridge.ipc, "send", return_value=None), redirect_stdout(buf):
            self.assertEqual(bridge.cmd_doctor(), 0)
        texto = buf.getvalue()
        for nombre in ("Claude Code", "OpenCode", "Codex"):
            self.assertIn(nombre, texto)
        self.assertIn("mascota:", texto)


if __name__ == "__main__":
    unittest.main()
