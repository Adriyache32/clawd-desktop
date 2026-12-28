"""Extensiones por agente: listar, agregar/quitar MCP y skills, manifiesto y hash."""
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from clawd import agent_ext, bridge  # noqa: E402


class BaseEnv(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.claude = root / "claude"
        self.opencode = root / "opencode"
        self.codex_home = root / "codex"
        self.codex_skills = root / "agents-skills"
        self.opencode.mkdir()
        self.claude.mkdir()
        self.codex_home.mkdir()
        self.env = mock.patch.dict(os.environ, {
            "CLAUDE_CONFIG_DIR": str(self.claude),
            "OPENCODE_CONFIG_DIR": str(self.opencode),
            "CODEX_HOME": str(self.codex_home),
            "CODEX_SKILLS_DIR": str(self.codex_skills),
        })
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()


class ListadoTests(BaseEnv):
    def test_opencode_lista_mcp_legacy_y_v2(self):
        (self.opencode / "opencode.json").write_text(json.dumps({
            "provider": {"x": {}},
            "mcp": {"servers": {"memory": {"type": "local", "command": ["npx", "x"]}},
                    "legacy": {"type": "local", "command": ["npx", "y"]}},
        }))
        skills = self.opencode / "skills" / "mia"
        skills.mkdir(parents=True)
        (skills / "SKILL.md").write_text("---\nname: mia\ndescription: propia\n---\n")
        (self.opencode / "plugins").mkdir()
        (self.opencode / "plugins" / "hola.js").write_text("export default {}\n")
        info = agent_ext.extensions_for("opencode")
        self.assertEqual(sorted(info["mcp"]), ["legacy", "memory"])
        self.assertEqual([s["name"] for s in info["skills"]], ["mia"])
        self.assertEqual(info["skills"][0]["origin"], "usuario")
        self.assertIn("hola", info["plugins"])

    def test_codex_lista_mcp_del_toml(self):
        (self.codex_home / "config.toml").write_text(
            'model = "x"\n\n[mcp_servers.memory]\ncommand = "npx"\nargs = ["-y", "server"]\n')
        info = agent_ext.extensions_for("codex")
        self.assertEqual(sorted(info["mcp"]), ["memory"])
        self.assertEqual(info["mcp"]["memory"]["command"], "npx")

    def test_claude_lista_skills_y_mcp(self):
        (self.claude / "skills" / "mias").mkdir(parents=True)
        (self.claude / "skills" / "mias" / "SKILL.md").write_text("---\nname: mias\ndescription: x\n---\n")
        (self.claude.parent / ".claude.json").write_text(json.dumps({"mcpServers": {"fetch": {"command": "uvx"}}}))
        with mock.patch.object(agent_ext, "claude_json", return_value=self.claude.parent / ".claude.json"):
            info = agent_ext.extensions_for("claude")
        self.assertIn("fetch", info["mcp"])
        self.assertEqual(info["skills"][0]["name"], "mias")


class McpTests(BaseEnv):
    def test_opencode_add_mcp_respalda_y_revierte(self):
        cfg = self.opencode / "opencode.json"
        cfg.write_text(json.dumps({"provider": {"x": {}}}))
        ok, msg = agent_ext.add_mcp_for("opencode", "memory")
        self.assertTrue(ok, msg)
        data = json.loads(cfg.read_text())
        self.assertIn("provider", data)
        self.assertEqual(data["mcp"]["servers"]["memory"]["command"][0], "npx")
        self.assertTrue(list(self.opencode.glob("opencode.json.bak-*")))
        ok, _ = agent_ext.remove_mcp_for("opencode", "memory")
        self.assertTrue(ok)
        self.assertNotIn("memory", json.loads(cfg.read_text())["mcp"]["servers"])

    def test_opencode_add_es_idempotente(self):
        (self.opencode / "opencode.json").write_text("{}")
        self.assertTrue(agent_ext.add_mcp_for("opencode", "memory")[0])
        self.assertTrue(agent_ext.add_mcp_for("opencode", "memory")[0])
        data = json.loads((self.opencode / "opencode.json").read_text())
        self.assertEqual(list(data["mcp"]["servers"]), ["memory"])

    def test_codex_add_mcp_y_quitar_sin_tocar_lo_demas(self):
        cfg = self.codex_home / "config.toml"
        cfg.write_text('model = "x"\n\n[mcp_servers.viejo]\ncommand = "viejo"\n')
        ok, msg = agent_ext.add_mcp_for("codex", "memory")
        self.assertTrue(ok, msg)
        text = cfg.read_text()
        self.assertIn('[mcp_servers.memory]', text)
        self.assertIn('[mcp_servers.viejo]', text)
        self.assertIn('model = "x"', text)
        self.assertTrue(agent_ext.remove_mcp_for("codex", "memory")[0])
        text = cfg.read_text()
        self.assertNotIn("memory", text)
        self.assertIn('[mcp_servers.viejo]', text)

    def test_mcp_desconocido(self):
        self.assertFalse(agent_ext.add_mcp_for("opencode", "no-existe")[0])

    def test_claude_conectado_sigue_usando_su_cli(self):
        with mock.patch("clawd.extensions.add_mcp_from_catalog", return_value=(True, "ok")) as add:
            ok, _ = agent_ext.add_mcp_for("claude", "memory")
        self.assertTrue(ok)
        add.assert_called_once_with("memory")


class SkillTests(BaseEnv):
    def test_install_skill_en_opencode_con_marcador_y_hash(self):
        ok, msg = agent_ext.install_skill_for("opencode", "depurar-bug")
        self.assertTrue(ok, msg)
        dst = self.opencode / "skills" / "depurar-bug"
        self.assertTrue((dst / "SKILL.md").exists())
        meta = json.loads((dst / ".clawd").read_text())
        self.assertEqual(meta["origin"], "clawd")
        self.assertEqual(meta["sha256"], agent_ext.tree_sha256(dst))
        self.assertTrue(agent_ext.verify_skill(dst)[0])
        self.assertTrue(agent_ext.remove_skill_for("opencode", "depurar-bug")[0])
        self.assertFalse(dst.exists())

    def test_no_pisa_skill_propia(self):
        own = self.opencode / "skills" / "depurar-bug"
        own.mkdir(parents=True)
        (own / "SKILL.md").write_text("---\nname: depurar-bug\ndescription: mía\n---\n")
        ok, msg = agent_ext.install_skill_for("opencode", "depurar-bug")
        self.assertFalse(ok)
        self.assertIn("propia", msg.lower())
        self.assertIn("mía", (own / "SKILL.md").read_text())

    def test_verifica_hash_y_detecta_manipulacion(self):
        self.assertTrue(agent_ext.install_skill_for("codex", "revision-de-codigo")[0])
        dst = self.codex_skills / "revision-de-codigo"
        ok, msg = agent_ext.verify_skill(dst)
        self.assertTrue(ok, msg)
        (dst / "SKILL.md").write_text("cambiado")
        ok, msg = agent_ext.verify_skill(dst)
        self.assertFalse(ok)
        self.assertIn("hash", msg.lower())

    def test_list_skill_muestra_origen_y_estado(self):
        self.assertTrue(agent_ext.install_skill_for("opencode", "tests-primero")[0])
        own = self.opencode / "skills" / "propia"
        own.mkdir(parents=True)
        (own / "SKILL.md").write_text("---\nname: propia\ndescription: x\n---\n")
        info = agent_ext.extensions_for("opencode")
        by = {s["name"]: s for s in info["skills"]}
        self.assertEqual(by["tests-primero"]["origin"], "clawd")
        self.assertTrue(by["tests-primero"]["verified"])
        self.assertEqual(by["propia"]["origin"], "usuario")


class ManifiestoTests(unittest.TestCase):
    def test_manifiesto_valido(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "clawd-plugin.json"
            p.write_text(json.dumps({
                "name": "saludo", "version": "1.0.0", "description": "Ejemplo",
                "poses": ["alert", "code"], "commands": ["clawd ext list"],
                "panel": {"title": "Saludo", "items": ["hola"]},
            }))
            data = agent_ext.load_manifest(p)
        self.assertEqual(data["name"], "saludo")
        self.assertEqual(data["poses"], ["alert", "code"])

    def test_manifiesto_rechaza_pose_desconocida_y_claves_de_codigo(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "clawd-plugin.json"
            p.write_text(json.dumps({"name": "x", "version": "1.0.0", "poses": ["volar"]}))
            with self.assertRaises(ValueError):
                agent_ext.load_manifest(p)
            p.write_text(json.dumps({"name": "x", "version": "1.0.0", "script": "mala.py"}))
            with self.assertRaises(ValueError):
                agent_ext.load_manifest(p)

    def test_manifiesto_json_invalido(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "clawd-plugin.json"
            p.write_text("{roto")
            with self.assertRaises(ValueError):
                agent_ext.load_manifest(p)

    def test_manifiestos_instalados_son_solo_datos(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "uno").mkdir()
            (root / "uno" / "clawd-plugin.json").write_text(json.dumps(
                {"name": "uno", "version": "1.0.0", "poses": ["code"]}))
            (root / "malo").mkdir()
            (root / "malo" / "clawd-plugin.json").write_text("{}")
            with mock.patch.object(agent_ext, "MANIFEST_DIRS", [root]):
                items = agent_ext.installed_manifests()
        self.assertEqual([m["name"] for m in items], ["uno"])


class CliTests(BaseEnv):
    def test_cli_ext_list(self):
        (self.opencode / "opencode.json").write_text("{}")
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = bridge.main(["ext", "list", "opencode"])
        self.assertEqual(code, 0)
        self.assertIn("OpenCode", buf.getvalue())

    def test_cli_ext_add_y_rm_mcp(self):
        (self.opencode / "opencode.json").write_text("{}")
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(bridge.main(["ext", "add", "mcp", "memory", "opencode"]), 0)
            self.assertEqual(bridge.main(["ext", "rm", "mcp", "memory", "opencode"]), 0)
        self.assertIn("memory", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
