#!/usr/bin/env python3
"""Clawd · instalador con interfaz web local (solo 127.0.0.1)."""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import subprocess
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HOME = Path.home()
SRC = Path(__file__).resolve().parent
MASCOT_DIR = SRC.parent / "mascot"
ROOT = SRC.parent.parent
APP_DIR = HOME / ".local" / "share" / "clawd" / "app"
APP = APP_DIR / "claude-mascot.py"
LEGACY_APP = HOME / ".local" / "bin" / "claude-mascot.py"
UNIT = HOME / ".config" / "systemd" / "user" / "claude-mascot.service"
AUTOSTART = HOME / ".config" / "autostart" / "claude-mascot.desktop"
PORT = int(os.environ.get("CLAWD_WEBUI_PORT", "8765"))
TOKEN = secrets.token_urlsafe(24)  # se inyecta en la página; otras webs no lo pueden leer
ALLOWED_HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,99}$")
APIS = {"ollama", "nvidia", "auto"}


def valid_model(model: object) -> str:
    """Nombre de modelo seguro: sin espacios, saltos de línea ni opciones (evita inyectar en systemd o en ollama)."""
    if not isinstance(model, str) or not MODEL_RE.match(model):
        raise ValueError("nombre de modelo no válido")
    return model

# Catálogo local: sin qwen2.5:3b (licencia de investigación). Los tres Qwen son Apache-2.0.
MODELS = [
    {"id": "qwen2.5:0.5b", "size": "~0.4 GB", "level": "mínimo", "license": "Apache-2.0"},
    {"id": "qwen2.5:1.5b", "size": "~1.0 GB", "level": "equilibrado", "license": "Apache-2.0"},
    {"id": "gemma3:4b", "size": "~3.3 GB", "level": "buen equilibrio", "license": "Gemma Terms"},
    {"id": "qwen2.5:7b", "size": "~4.7 GB", "level": "el más capaz", "license": "Apache-2.0"},
]
# Modelos de NVIDIA NIM: no se descargan ni ocupan RAM local. Requieren `clawd key nvidia <clave>`.
CLOUD_MODELS = [
    "deepseek-ai/deepseek-v4.1-flash",
    "google/gemma-4-31b-it",
    "meta/llama-3.2-90b-vision-instruct",
    "mistralai/mistral-large-2-instruct",
    "moonshotai/kimi-k3",
    "nvidia/nemotron-3-super-120b-a12b",
    "nvidia/nemotron-3-ultra-550b-a55b",
    "nvidia/nemotron-3.5-lightning-30b-a3b",
    "openai/gpt-oss-20b",
    "writer/palmyra-creative-122b",
    "z-ai/glm-5.3",
    "z-ai/glm-5.3-flash",
]


def run(cmd, timeout=600):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except Exception as exc:  # noqa: BLE001
        return 1, f"{type(exc).__name__}: {exc}"


def has(cmd: str) -> bool:
    return shutil.which(cmd) is not None


def ram_gb() -> float:
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemTotal"):
            return round(int(line.split()[1]) / 1048576, 1)
    return 0.0


def recommend() -> str:
    r = ram_gb()
    if r < 6:
        return "qwen2.5:0.5b"
    if r < 12:
        return "qwen2.5:1.5b"
    return "qwen2.5:7b"


def app_version() -> str:
    try:
        text = (MASCOT_DIR / "clawd" / "__init__.py").read_text(encoding="utf-8")
    except OSError:
        return "desconocida"
    m = re.search(r'__version__\s*=\s*"([^"]+)"', text)
    return m.group(1) if m else "desconocida"


def claude_settings() -> Path:
    base = os.environ.get("CLAUDE_CONFIG_DIR") or str(Path.home() / ".claude")
    return Path(base) / "settings.json"


def claude_connected() -> bool:
    """Solo lectura: ¿settings.json de Claude Code tiene hooks de Clawd?"""
    try:
        data = json.loads(claude_settings().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    hooks = data.get("hooks") if isinstance(data, dict) else None
    if not isinstance(hooks, dict):
        return False
    for groups in hooks.values():
        if not isinstance(groups, list):
            continue
        for group in groups:
            if not isinstance(group, dict):
                continue
            for hook in group.get("hooks") or []:
                if isinstance(hook, dict) and re.search(r"clawd[/\\]bridge\.py|clawd-bridge", str(hook.get("command", ""))):
                    return True
    return False


def configured() -> dict:
    """Modelo y API con los que se instaló el servicio (si existe la unidad)."""
    try:
        text = UNIT.read_text(encoding="utf-8")
    except OSError:
        return {}
    model = re.search(r"^Environment=MASCOT_OLLAMA_MODEL=(\S+)$", text, re.M)
    api = re.search(r"^Environment=MASCOT_API=(\S+)$", text, re.M)
    return {"model": model.group(1) if model else None, "api": api.group(1) if api else None}


def detect_pm() -> str:
    for pm in ("pacman", "apt", "dnf", "zypper"):
        if has(pm):
            return pm
    return ""


def pkgs() -> list[str]:
    return {
        "pacman": ["python-gobject", "python-cairo", "gtk3", "xorg-xprintidle", "playerctl", "imagemagick", "xdotool"],
        "apt": ["python3-gi", "python3-cairo", "gir1.2-gtk-3.0", "xprintidle", "playerctl", "imagemagick", "xdotool"],
        "dnf": ["python3-gobject", "python3-cairo", "gtk3", "xprintidle", "playerctl", "ImageMagick", "xdotool"],
    }.get(detect_pm(), [])


def status() -> dict:
    deps = subprocess.run(["python3", "-c", "import gi,cairo"], capture_output=True).returncode == 0
    svc = run(["systemctl", "--user", "is-active", "claude-mascot.service"])[1].strip()
    models = []
    if has("ollama"):
        rc, out = run(["ollama", "list"])
        for line in out.splitlines()[1:]:
            parts = line.split()
            if parts:
                models.append(parts[0])
    cfg = configured()
    return {
        "deps_ok": deps, "deps_missing": (not deps),
        "ollama": has("ollama"), "ram": ram_gb(), "recommend": recommend(),
        "service": svc or "apagada", "installed": APP.exists(),
        "models": models, "pm": detect_pm(), "port": PORT,
        "version": app_version(),
        "catalog": {"local": MODELS, "cloud": CLOUD_MODELS},
        "claude": has("claude"), "claude_connected": claude_connected(),
        "configured_model": cfg.get("model"), "configured_api": cfg.get("api"),
    }


def install_deps() -> str:
    pm = detect_pm()
    if not pm:
        return "No reconozco tu gestor de paquetes."
    cmd = {"pacman": ["pkexec", "pacman", "-S", "--needed", "--noconfirm", *pkgs()],
           "apt": ["pkexec", "sh", "-c", "apt-get update && apt-get install -y " + " ".join(pkgs())],
           "dnf": ["pkexec", "dnf", "install", "-y", *pkgs()]}[pm]
    rc, out = run(cmd)
    return "Dependencias instaladas." if rc == 0 else f"Falló: {out.strip()[:300]}"


def install_ollama() -> str:
    rc, out = run(["pkexec", "sh", "-c", "curl -fsSL https://ollama.com/install.sh | sh"])
    if rc == 0:
        run(["systemctl", "--user", "enable", "--now", "ollama"])
        return "Ollama instalado."
    return f"Falló: {out.strip()[:300]}"


def pull(model: str) -> str:
    if not has("ollama"):
        return "Ollama no está instalado."
    rc, out = run(["ollama", "pull", model], timeout=3600)
    return f"Modelo {model} listo." if rc == 0 else f"Falló: {out.strip()[:300]}"


def install_files(model: str, api: str = "ollama") -> str:
    APP.parent.mkdir(parents=True, exist_ok=True)
    UNIT.parent.mkdir(parents=True, exist_ok=True)
    AUTOSTART.parent.mkdir(parents=True, exist_ok=True)
    APP_DIR.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(APP_DIR / "clawd", ignore_errors=True)
    shutil.copytree(MASCOT_DIR / "clawd", APP_DIR / "clawd", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.rmtree(APP_DIR / "skills", ignore_errors=True)
    if (MASCOT_DIR / "skills").is_dir():
        shutil.copytree(MASCOT_DIR / "skills", APP_DIR / "skills")
    shutil.copy2(MASCOT_DIR / "claude-mascot.py", APP)
    if (MASCOT_DIR / "clawd-official.png").exists():
        shutil.copy2(MASCOT_DIR / "clawd-official.png", APP_DIR / "clawd-official.png")
    APP.chmod(0o755)
    LEGACY_APP.unlink(missing_ok=True)
    UNIT.write_text(f"""[Unit]
Description=Clawd - mascota de escritorio de Claude Code
After=graphical-session.target
PartOf=graphical-session.target

[Service]
Type=simple
ExecStart=/usr/bin/python3 {APP}
Environment=MASCOT_OLLAMA_MODEL={model}
Environment=MASCOT_API={api}
PassEnvironment=DISPLAY XAUTHORITY
Restart=on-failure
RestartSec=3

[Install]
WantedBy=default.target
""")
    AUTOSTART.write_text(f"""[Desktop Entry]
Type=Application
Name=Clawd
Comment=Mascota de escritorio de Claude Code
Exec=sh -c 'systemctl --user import-environment DISPLAY XAUTHORITY; systemctl --user start claude-mascot.service || /usr/bin/python3 "{APP}"'
Terminal=false
Categories=Utility;
""")
    run(["systemctl", "--user", "daemon-reload"])
    run(["systemctl", "--user", "enable", "claude-mascot.service"])
    return "Instalado."


def start_app() -> str:
    run(["systemctl", "--user", "import-environment", "DISPLAY", "XAUTHORITY"])
    rc, out = run(["systemctl", "--user", "restart", "claude-mascot.service"])
    return "Clawd está corriendo." if rc == 0 else f"No arrancó: {out.strip()[:200]}"


def stop_app() -> str:
    run(["systemctl", "--user", "stop", "claude-mascot.service"])
    return "Clawd detenida."


def connect_claude(approvals: bool) -> str:
    if not APP.exists():
        return "Primero instala Clawd."
    if not has("claude"):
        return "No encontré Claude Code (comando claude)."
    rc, out = run(["/usr/bin/python3", str(APP), "install", *(["--approvals"] if approvals else [])], timeout=30)
    return out.strip()[:400] if rc == 0 else f"Falló: {out.strip()[:300]}"


def uninstall() -> str:
    if APP.exists():
        run(["/usr/bin/python3", str(APP), "uninstall"], timeout=30)
    run(["systemctl", "--user", "disable", "--now", "claude-mascot.service"])
    for f in (UNIT, AUTOSTART, LEGACY_APP):
        f.unlink(missing_ok=True)
    shutil.rmtree(APP_DIR, ignore_errors=True)
    run(["systemctl", "--user", "daemon-reload"])
    return "Desinstalado."


def act(action: str, body: dict) -> str:
    if action == "deps":
        return install_deps()
    if action == "ollama":
        return install_ollama()
    if action == "pull":
        return pull(valid_model(body.get("model", recommend())))
    if action == "connect":
        return connect_claude(bool(body.get("approvals")))
    if action == "install":
        api = body.get("api", "ollama")
        if api not in APIS:
            raise ValueError("api no válida")
        return install_files(valid_model(body.get("model", recommend())), api)
    if action == "start":
        return start_app()
    if action == "stop":
        return stop_app()
    if action == "uninstall":
        return uninstall()
    return "acción desconocida"


PAGE = Path(__file__).with_name("webui.html")


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        if ctype.startswith("text/html"):
            self.send_header("Content-Security-Policy",
                             "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; "
                             "script-src 'unsafe-inline'; connect-src 'self'; form-action 'none'; "
                             "base-uri 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_a) -> None:  # silencio
        pass

    def _host_ok(self) -> bool:
        # Bloquea DNS rebinding: solo se acepta el host local exacto.
        return self.headers.get("Host", "") in ALLOWED_HOSTS

    def do_GET(self) -> None:
        if not self._host_ok():
            self._send(403, b"forbidden", "text/plain"); return
        if self.path.startswith("/api/status"):
            self._send(200, json.dumps(status()).encode(), "application/json")
        elif self.path.startswith("/clawd.png") or self.path.startswith("/favicon.ico"):
            img = (ROOT / "clawd-official.png").read_bytes()
            self._send(200, img, "image/png")
        else:
            page = PAGE.read_text(encoding="utf-8").replace("__CLAWD_TOKEN__", TOKEN)
            self._send(200, page.encode("utf-8"), "text/html; charset=utf-8")

    def do_POST(self) -> None:
        # Protección CSRF: una web cualquiera no puede enviar este encabezado ni conocer el token.
        origin = self.headers.get("Origin")
        if (not self._host_ok() or self.headers.get("X-Clawd-Token") != TOKEN
                or (origin and origin.split("//", 1)[-1] not in ALLOWED_HOSTS)
                or not self.headers.get("Content-Type", "").startswith("application/json")):
            self._send(403, b'{"ok": false, "message": "forbidden"}', "application/json"); return
        try:
            length = min(int(self.headers.get("Content-Length", 0)), 65536)
            body = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(body, dict):
                raise ValueError("cuerpo no válido")
            result, ok = act(self.path.rsplit("/", 1)[-1], body), True
        except (ValueError, json.JSONDecodeError) as exc:
            result, ok = f"Petición rechazada: {exc}", False
        self._send(200 if ok else 400, json.dumps({"ok": ok, "message": result,
                                                   "status": status()}).encode(), "application/json")


def main() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    url = f"http://127.0.0.1:{PORT}/"
    print(f"Clawd installer web en {url}")
    if os.environ.get("CLAWD_NO_BROWSER") != "1":
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
