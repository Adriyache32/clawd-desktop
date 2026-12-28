"""Voz gratis: el router free-elevenlabs (OpenAI-compatible) y su cadena de respaldo."""
import importlib.util
import json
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


class FakeResponse:
    def __init__(self, payload: bytes = b"ID3audio", status: int = 200):
        self.payload, self.status = payload, status

    def read(self):
        return self.payload

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FreeVoiceTests(unittest.TestCase):
    def setUp(self):
        self.m = load_mascota()

    def test_habla_y_reproduce(self):
        sent = {}

        def fake_urlopen(req, timeout=None):
            sent["url"] = req.full_url
            sent["body"] = json.loads(req.data.decode())
            return FakeResponse()

        with mock.patch.object(self.m.urllib.request, "urlopen", side_effect=fake_urlopen), \
                mock.patch.object(self.m, "free_available", return_value=True), \
                mock.patch.object(self.m, "_play_mp3", return_value=True) as play:
            self.assertTrue(self.m.free_say("hola"))

        self.assertTrue(sent["url"].endswith("/v1/audio/speech"))
        self.assertEqual(sent["body"]["input"], "hola")
        self.assertEqual(sent["body"]["voice"], self.m.FREE_VOICE)
        self.assertEqual(sent["body"]["response_format"], "mp3")
        play.assert_called_once()

    def test_sin_servidor_devuelve_false(self):
        with mock.patch.object(self.m, "free_available", return_value=False), \
                mock.patch.object(self.m, "free_start", return_value=False):
            self.assertFalse(self.m.free_say("hola"))

    def test_error_del_servidor_no_revienta(self):
        with mock.patch.object(self.m, "free_available", return_value=True), \
                mock.patch.object(self.m.urllib.request, "urlopen", side_effect=OSError("boom")):
            self.assertFalse(self.m.free_say("hola"))

    def test_audio_vacio_devuelve_false(self):
        with mock.patch.object(self.m, "free_available", return_value=True), \
                mock.patch.object(self.m.urllib.request, "urlopen", return_value=FakeResponse(b"")):
            self.assertFalse(self.m.free_say("hola"))

    def test_autostart_solo_en_modo_free(self):
        # En auto y sin MASCOT_FREE_AUTOSTART no debe lanzar el servidor.
        with mock.patch.object(self.m, "free_available", return_value=False), \
                mock.patch.object(self.m, "free_start") as start, \
                mock.patch.object(self.m, "TTS", "auto"), \
                mock.patch.object(self.m, "FREE_AUTOSTART", False):
            self.assertFalse(self.m.free_say("hola"))
            start.assert_not_called()

        with mock.patch.object(self.m, "free_available", return_value=False), \
                mock.patch.object(self.m, "free_start", return_value=False) as start, \
                mock.patch.object(self.m, "TTS", "free"):
            self.assertFalse(self.m.free_say("hola"))
            start.assert_called_once()

    def test_play_mp3_sin_reproductor(self):
        with mock.patch.object(self.m.shutil, "which", return_value=None):
            self.assertFalse(self.m._play_mp3(b"ID3audio"))

    def test_play_mp3_vacio(self):
        self.assertFalse(self.m._play_mp3(b""))


if __name__ == "__main__":
    unittest.main()
