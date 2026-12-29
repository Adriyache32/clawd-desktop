"""Pruebas del orquestador 6.6.0: misiones, permisos, avisos y comandos por app."""
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from clawd import disclosure as D  # noqa: E402
from clawd import mission as M  # noqa: E402
from clawd import orchestrator as O  # noqa: E402
from clawd import permissions as P  # noqa: E402


class OrchestratorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.missions = M.MissionStore(root / "missions.json")
        self.perms = P.PermissionStore(root / "permissions.json")
        self.disc = D.DisclosureManager(path=root / "disclosures.json")
        self.orch = O.Orchestrator(mission_store=self.missions,
                                   permission_store=self.perms,
                                   disclosure=self.disc)

    def tearDown(self):
        self.tmp.cleanup()

    def test_disclosure_summary_y_persistencia(self):
        m = self.orch.create_mission("Crear portada HTML", "Codex", files=["site/index.html"])
        d = self.disc.get(m.id)
        self.assertIsNotNone(d)
        self.assertIn("Codex", d.summary())
        self.assertIn("site/index.html", d.summary())
        # Un nuevo manager lee los avisos pendientes del disco
        other = D.DisclosureManager(path=self.disc.path)
        self.assertIn(m.id, other.pending)
        self.assertTrue(self.orch.approve_disclosure(m.id, "accepted"))
        self.assertEqual(self.orch.get_mission(m.id).state, "queued")
        self.assertEqual(self.orch.get_mission(m.id).disclosure_decision, "accepted")
        self.assertNotIn(m.id, D.DisclosureManager(path=self.disc.path).pending)

    def test_rechazo_no_encola(self):
        m = self.orch.create_mission("No hacer nada", "ChatGPT", app_type="web")
        self.assertTrue(self.orch.approve_disclosure(m.id, "rejected"))
        self.assertEqual(self.orch.get_mission(m.id).state, "rejected")

    def test_permisos_tipo_android(self):
        self.perms.grant_always("Codex", "files:read")
        ok, p = self.perms.check("Codex", "files:read")
        self.assertTrue(ok)
        self.assertEqual(p.decision, "siempre")
        self.perms.deny("Codex", "shell:execute")
        ok2, p2 = self.perms.check("Codex", "shell:execute")
        self.assertFalse(ok2)
        self.assertEqual(p2.decision, "denegar")

    def test_comando_por_app(self):
        self.assertEqual(O.Orchestrator._cli_command("/bin/codex", "Codex", "hola", None),
                         ["/bin/codex", "exec", "--skip-git-repo-check", "hola"])
        self.assertEqual(O.Orchestrator._cli_command("/bin/opencode", "OpenCode", "hola", None),
                         ["/bin/opencode", "run", "hola"])
        cmd = O.Orchestrator._cli_command("/bin/claude", "Claude Code", "hola", 1.5)
        self.assertIn("-p", cmd)
        self.assertIn("--max-budget-usd", cmd)

    def test_cancelar_mision(self):
        m = self.orch.create_mission("Tarea larga", "Codex")
        self.orch.approve_disclosure(m.id, "accepted")
        c = self.orch.cancel_mission(m.id)
        self.assertIsNotNone(c)
        self.assertEqual(c.state, "cancelled")


if __name__ == "__main__":
    unittest.main()
