"""Tests del instalador web local (sin navegador ni GTK)."""
import http.client
import importlib.util
import json
import os
import re
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
WEBUI = HERE.parent.parent / "suite" / "webui.py"

_spec = importlib.util.spec_from_file_location("clawd_webui", WEBUI)
webui = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(webui)


class CatalogTests(unittest.TestCase):
    def test_recommend_por_ram(self):
        for ram, expected in ((4, "qwen2.5:0.5b"), (8, "qwen2.5:1.5b"), (16, "qwen2.5:7b")):
            with mock.patch.object(webui, "ram_gb", return_value=ram):
                self.assertEqual(webui.recommend(), expected)

    def test_catalogo_con_licencia_y_sin_3b(self):
        ids = [m["id"] for m in webui.MODELS]
        self.assertNotIn("qwen2.5:3b", ids)
        self.assertIn("qwen2.5:1.5b", ids)
        for m in webui.MODELS:
            self.assertEqual(set(m), {"id", "size", "level", "license"})
            self.assertTrue(m["license"])
        self.assertTrue(webui.CLOUD_MODELS)
        self.assertTrue(all("/" in m for m in webui.CLOUD_MODELS))

    def test_valid_model(self):
        self.assertEqual(webui.valid_model("qwen2.5:1.5b"), "qwen2.5:1.5b")
        for bad in ("", "-x", "modelo con espacios", "x\nExecStart=/bin/sh", "a" * 120):
            with self.assertRaises(ValueError):
                webui.valid_model(bad)

    def test_act_rechaza_api_y_modelo(self):
        with self.assertRaises(ValueError):
            webui.act("install", {"api": "malo"})
        with self.assertRaises(ValueError):
            webui.act("install", {"api": "ollama", "model": "x y"})
        self.assertEqual(webui.act("desconocida", {}), "acción desconocida")


class ClaudeStateTests(unittest.TestCase):
    def test_claude_connected_lee_hooks(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = Path(tmp) / "settings.json"
            with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": tmp}):
                self.assertFalse(webui.claude_connected())
                settings.write_text("{invalido", encoding="utf-8")
                self.assertFalse(webui.claude_connected())
                hooked = {"hooks": {"Stop": [{"hooks": [
                    {"command": "/home/x/.local/share/clawd/app/clawd/bridge.py hook"}]}]}}
                settings.write_text(json.dumps(hooked), encoding="utf-8")
                self.assertTrue(webui.claude_connected())
                other = {"hooks": {"Stop": [{"hooks": [{"command": "otro-programa"}]}]}}
                settings.write_text(json.dumps(other), encoding="utf-8")
                self.assertFalse(webui.claude_connected())

    def test_configured_lee_unidad(self):
        with tempfile.TemporaryDirectory() as tmp:
            unit = Path(tmp) / "unit"
            with mock.patch.object(webui, "UNIT", unit):
                self.assertEqual(webui.configured(), {})
                unit.write_text("[Service]\nEnvironment=MASCOT_OLLAMA_MODEL=qwen2.5:1.5b\n"
                                "Environment=MASCOT_API=nvidia\n", encoding="utf-8")
                self.assertEqual(webui.configured(), {"model": "qwen2.5:1.5b", "api": "nvidia"})


class StatusTests(unittest.TestCase):
    def test_status_incluye_catalogo_version_y_claude(self):
        with mock.patch.object(webui, "run", return_value=(0, "active\n")), \
                mock.patch.object(webui, "has", side_effect=lambda c: c in ("ollama", "claude", "apt")), \
                mock.patch.object(webui, "ram_gb", return_value=8.0), \
                mock.patch.object(webui, "configured", return_value={"model": "qwen2.5:1.5b", "api": "ollama"}), \
                mock.patch.object(webui, "claude_connected", return_value=True), \
                mock.patch.object(webui, "APP", Path("/no/existe")), \
                mock.patch.object(webui.subprocess, "run", return_value=mock.Mock(returncode=0)):
            st = webui.status()
        self.assertRegex(st["version"], r"^\d+\.\d+\.\d+$")
        self.assertEqual(st["service"], "active")
        self.assertEqual(st["pm"], "apt")
        self.assertTrue(st["claude"])
        self.assertTrue(st["claude_connected"])
        self.assertFalse(st["installed"])
        self.assertEqual(st["recommend"], "qwen2.5:1.5b")
        self.assertEqual(st["catalog"]["local"], webui.MODELS)
        self.assertEqual(st["catalog"]["cloud"], webui.CLOUD_MODELS)
        self.assertEqual(st["configured_model"], "qwen2.5:1.5b")


class PageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = webui.PAGE.read_text(encoding="utf-8")

    def test_pagina_local_sin_relleno(self):
        html = self.html
        self.assertIn("__CLAWD_TOKEN__", html)
        self.assertNotIn("http://", html)
        self.assertNotIn("https://", html)
        self.assertNotIn("onclick=", html)
        self.assertNotIn("gradient(", html)
        self.assertNotIn("★", html)
        for phrase in ("El cerebro", "inteligencia", "Modo super poder", "presidenta"):
            self.assertNotIn(phrase, html)
        self.assertIn("prefers-reduced-motion", html)
        self.assertIn('aria-live="polite"', html)
        self.assertIn('name="clawd-token"', html)

    def test_cuatro_pasos_y_botones_tipados(self):
        for step in ("system", "model", "install", "connect"):
            self.assertIn('id="panel-' + step + '"', self.html)
            self.assertIn('data-step="' + step + '"', self.html)
        for tag in re.findall(r"<button\b[^>]*>", self.html):
            self.assertIn('type="button"', tag)


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.fake_status = {
            "deps_ok": True, "deps_missing": False, "ollama": True, "ram": 8.0,
            "recommend": "qwen2.5:1.5b", "service": "active", "installed": True,
            "models": ["qwen2.5:1.5b"], "pm": "apt", "port": 0, "version": "6.3.5",
            "catalog": {"local": webui.MODELS, "cloud": webui.CLOUD_MODELS},
            "claude": True, "claude_connected": False,
            "configured_model": "qwen2.5:1.5b", "configured_api": "ollama",
        }
        self.act_calls = []

        def fake_act(action, body):
            self.act_calls.append((action, body))
            return "hecho"

        self.patches = [
            mock.patch.object(webui, "status", side_effect=lambda: dict(self.fake_status)),
            mock.patch.object(webui, "act", side_effect=fake_act),
        ]
        for p in self.patches:
            p.start()
        self.server = webui.ThreadingHTTPServer(("127.0.0.1", 0), webui.Handler)
        self.port = self.server.server_address[1]
        self.host_patch = mock.patch.object(
            webui, "ALLOWED_HOSTS", {f"127.0.0.1:{self.port}", f"localhost:{self.port}"})
        self.host_patch.start()
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.host_patch.stop()
        for p in reversed(self.patches):
            p.stop()

    def request(self, method, path, body=None, extra=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        headers = {"Host": f"127.0.0.1:{self.port}"}
        if extra:
            headers.update(extra)
        conn.request(method, path, body=body, headers=headers)
        res = conn.getresponse()
        data = res.read()
        out = {k.lower(): v for k, v in res.getheaders()}
        conn.close()
        return res.status, out, data

    def test_get_pagina_inyecta_token_y_cabeceras(self):
        code, headers, data = self.request("GET", "/")
        self.assertEqual(code, 200)
        html = data.decode("utf-8")
        self.assertIn(webui.TOKEN, html)
        self.assertNotIn("__CLAWD_TOKEN__", html)
        self.assertIn("default-src 'none'", headers.get("content-security-policy", ""))
        self.assertIn("frame-ancestors 'none'", headers.get("content-security-policy", ""))
        self.assertEqual(headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(headers.get("cache-control"), "no-store")

    def test_get_status(self):
        code, _, data = self.request("GET", "/api/status")
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(data)["service"], "active")

    def test_get_icono(self):
        code, headers, data = self.request("GET", "/favicon.ico")
        self.assertEqual(code, 200)
        self.assertEqual(headers.get("content-type"), "image/png")
        self.assertTrue(data.startswith(b"\x89PNG"))

    def test_host_invalido_rechazado(self):
        code, _, _ = self.request("GET", "/api/status", extra={"Host": "evil.example"})
        self.assertEqual(code, 403)

    def test_post_exige_token_y_origin(self):
        body = json.dumps({"approvals": True})
        json_ct = {"Content-Type": "application/json"}
        code, _, _ = self.request("POST", "/api/connect", body=body, extra=json_ct)
        self.assertEqual(code, 403)
        code, _, _ = self.request("POST", "/api/connect", body=body,
                                  extra={**json_ct, "X-Clawd-Token": "otro"})
        self.assertEqual(code, 403)
        code, _, _ = self.request("POST", "/api/connect", body=body,
                                  extra={**json_ct, "X-Clawd-Token": webui.TOKEN,
                                         "Origin": "http://evil.example"})
        self.assertEqual(code, 403)
        code, _, data = self.request(
            "POST", "/api/connect", body=body,
            extra={**json_ct, "X-Clawd-Token": webui.TOKEN,
                   "Origin": f"http://127.0.0.1:{self.port}"})
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(data), {"ok": True, "message": "hecho", "status": self.fake_status})
        self.assertEqual(self.act_calls, [("connect", {"approvals": True})])

    def test_post_cuerpo_invalido(self):
        code, _, data = self.request(
            "POST", "/api/install", body="{malo",
            extra={"Content-Type": "application/json", "X-Clawd-Token": webui.TOKEN})
        self.assertEqual(code, 400)
        self.assertFalse(json.loads(data)["ok"])


if __name__ == "__main__":
    unittest.main()
