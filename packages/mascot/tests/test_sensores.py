"""Sensores: Clawd no debe morir cuando una herramienta responde texto (Wayland/XWayland)."""
import importlib.util
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "claude-mascot.py"


def load_mascota():
    try:
        import cairo  # noqa: F401
        import gi  # noqa: F401
    except Exception:  # noqa: BLE001
        raise unittest.SkipTest("PyGObject/cairo no disponibles")
    spec = importlib.util.spec_from_file_location("clawd_mascota", SRC)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class IdleTests(unittest.TestCase):
    def setUp(self):
        self.m = load_mascota()

    def test_xprintidle_con_texto_no_revienta(self):
        # Bajo XWayland xprintidle responde texto en vez de un número.
        with mock.patch.object(self.m.shutil, "which", return_value="/usr/bin/xprintidle"), \
                mock.patch.object(self.m, "sh", return_value="screen saver extension not supported\n"):
            self.assertEqual(self.m.idle_ms(), 0)

    def test_xprintidle_normal(self):
        with mock.patch.object(self.m.shutil, "which", return_value="/usr/bin/xprintidle"), \
                mock.patch.object(self.m, "sh", return_value="12345\n"):
            self.assertEqual(self.m.idle_ms(), 12345)

    def test_wayland_sin_hyprctl(self):
        with mock.patch.object(self.m.shutil, "which", return_value=None):
            self.assertIsNone(self.m._wayland_idle_ms())

    def test_wayland_hyprctl_invalido(self):
        with mock.patch.object(self.m.shutil, "which", return_value="/usr/bin/hyprctl"), \
                mock.patch.object(self.m, "sh", return_value="HYPRLAND_INSTANCE_SIGNATURE not set\n"):
            self.assertIsNone(self.m._wayland_idle_ms())

    def test_wayland_cursor_quieto_acumula(self):
        with mock.patch.object(self.m.shutil, "which", return_value="/usr/bin/hyprctl"), \
                mock.patch.object(self.m, "sh", return_value="10, 20\n"):
            primero = self.m._wayland_idle_ms()
            segundo = self.m._wayland_idle_ms()
        self.assertGreaterEqual(primero, 0)
        self.assertGreaterEqual(segundo, primero)


class CliHelpTests(unittest.TestCase):
    def test_ayuda_no_abre_la_ventana(self):
        load_mascota()
        out = subprocess.run([sys.executable, str(SRC), "--help"],
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0)
        self.assertIn("Comandos:", out.stdout)


if __name__ == "__main__":
    unittest.main()
