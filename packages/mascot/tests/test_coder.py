"""Modelo local para programar: selección por RAM, descarga anunciada y liberación."""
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

from clawd import bridge, providers  # noqa: E402


class CoderPickTests(unittest.TestCase):
    def test_por_ram_disponible(self):
        self.assertEqual(providers.coder_pick(1.0)["model"], "qwen2.5-coder:0.5b")
        self.assertEqual(providers.coder_pick(2.0)["model"], "qwen2.5-coder:1.5b")
        self.assertEqual(providers.coder_pick(6.0)["model"], "qwen2.5-coder:7b")

    def test_ficha_incluye_tamano_y_licencia(self):
        info = providers.coder_pick(2.0)
        self.assertEqual(info["license"], "Apache-2.0")
        self.assertEqual(info["size_mb"], 986)
        texto = providers.coder_announcement(info)
        self.assertIn("qwen2.5-coder:1.5b", texto)
        self.assertIn("986 MB", texto)
        self.assertIn("Apache-2.0", texto)

    def test_nunca_ofrece_3b_por_licencia(self):
        modelos = [c["model"] for c in providers.CODER_MODELS]
        self.assertNotIn("qwen2.5-coder:3b", modelos)
        for ram in (0.5, 1.0, 2.0, 4.0, 8.0, 16.0, 32.0):
            self.assertNotEqual(providers.coder_pick(ram)["model"], "qwen2.5-coder:3b")

    def test_plan_marca_instalado(self):
        with mock.patch.object(providers, "available_ram_gb", return_value=2.0), \
                mock.patch.object(providers, "ollama_models", return_value=["qwen2.5-coder:1.5b"]):
            info = providers.coder_plan()
        self.assertTrue(info["installed"])
        with mock.patch.object(providers, "available_ram_gb", return_value=2.0), \
                mock.patch.object(providers, "ollama_models", return_value=[]):
            self.assertFalse(providers.coder_plan()["installed"])


class DescargaTests(unittest.TestCase):
    def test_anuncia_antes_de_descargar(self):
        pasos = []
        with mock.patch.object(providers, "ollama_pull", return_value=(True, "descargado")) as pull:
            ok, _ = providers.download_coder("qwen2.5-coder:1.5b", progress=pasos.append)
        self.assertTrue(ok)
        pull.assert_called_once_with("qwen2.5-coder:1.5b")
        texto = "\n".join(pasos)
        self.assertIn("986 MB", texto)
        self.assertIn("Apache-2.0", texto)
        self.assertLess(texto.index("986 MB"), texto.index("Descargando"))

    def test_pull_envia_el_modelo(self):
        with mock.patch.object(providers, "_pull_request", return_value={"status": "success"}) as req:
            ok, msg = providers.ollama_pull("qwen2.5-coder:1.5b")
        self.assertTrue(ok, msg)
        req.assert_called_once_with("qwen2.5-coder:1.5b")

    def test_pull_informa_error(self):
        with mock.patch.object(providers, "_pull_request", return_value={"error": "sin red"}):
            ok, msg = providers.ollama_pull("qwen2.5-coder:1.5b")
        self.assertFalse(ok)
        self.assertIn("sin red", msg)


class KeepAliveTests(unittest.TestCase):
    def test_chat_ollama_deja_keep_alive_corto(self):
        calls = []

        def fake_request(url, body, *a, **kw):
            calls.append((url, body))
            if url.endswith("/chat/completions"):
                return {"choices": [{"message": {"content": "ok"}}]}
            return {"done": True}

        with mock.patch.object(providers, "_request", side_effect=fake_request):
            text = providers.chat("ollama", "qwen2.5-coder:1.5b", [{"role": "user", "content": "hola"}])
        self.assertEqual(text, "ok")
        self.assertEqual(len(calls), 2)
        url, body = calls[1]
        self.assertTrue(url.endswith("/api/generate"))
        self.assertEqual(body["keep_alive"], "30s")
        self.assertEqual(body["model"], "qwen2.5-coder:1.5b")


class CliCoderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = Path(self.tmp.name) / "config.json"
        self.p = mock.patch.object(bridge, "CONFIG", self.cfg)
        self.p.start()

    def tearDown(self):
        self.p.stop()
        self.tmp.cleanup()

    def test_models_coder_configura_sin_descargar(self):
        buf = io.StringIO()
        with mock.patch.object(providers, "available_ram_gb", return_value=2.0), \
                mock.patch.object(providers, "ollama_models", return_value=[]), \
                mock.patch.object(providers, "download_coder") as download, redirect_stdout(buf):
            code = bridge.main(["models", "--coder"])
        self.assertEqual(code, 0)
        download.assert_not_called()
        data = json.loads(self.cfg.read_text())
        self.assertEqual(data["brain"], {"provider": "ollama", "model": "qwen2.5-coder:1.5b"})
        self.assertEqual(data["coder_model"], "qwen2.5-coder:1.5b")
        self.assertIn("--download", buf.getvalue())

    def test_models_coder_download_explicito(self):
        buf = io.StringIO()
        with mock.patch.object(providers, "available_ram_gb", return_value=2.0), \
                mock.patch.object(providers, "ollama_models", return_value=[]), \
                mock.patch.object(providers, "download_coder", return_value=(True, "listo")) as download, \
                redirect_stdout(buf):
            code = bridge.main(["models", "--coder", "--download"])
        self.assertEqual(code, 0)
        download.assert_called_once()
        self.assertIn("listo", buf.getvalue())

    def test_models_coder_si_falla_descarga_sale_1(self):
        with mock.patch.object(providers, "available_ram_gb", return_value=2.0), \
                mock.patch.object(providers, "ollama_models", return_value=[]), \
                mock.patch.object(providers, "download_coder", return_value=(False, "sin red")), \
                redirect_stdout(io.StringIO()):
            code = bridge.main(["models", "--coder", "--download"])
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
