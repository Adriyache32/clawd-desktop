#!/usr/bin/env python3
"""Clawd: la mascota de escritorio que acompaña a Claude Code.

Vigila tus sesiones de Claude Code (hooks + statusline), te avisa cuando te
necesita, cuida tus límites de uso, detecta cuando Claude se atasca y ejecuta
tareas como agente independiente. También conversa por Ollama y abre apps.
"""
from __future__ import annotations

import importlib.util
import sys
import json
import math
import os
import pwd
import random
import re
import shutil
import sqlite3
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import fcntl

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from clawd import __version__, bridge, notify  # noqa: E402
from clawd import activity as ACT  # noqa: E402
from clawd import providers  # noqa: E402
from clawd import agent_apps, permissions, mission, disclosure, orchestrator  # noqa: E402
from clawd.agent import Task, TaskQueue  # noqa: E402
from clawd.core import Hub, fmt_when, short  # noqa: E402
from clawd.ipc import Server  # noqa: E402

HOME = Path.home()
DB = HOME / ".local" / "share" / "opencode" / "opencode.db"
PROPS = Path(os.environ.get("MASCOT_MC_PROPS", str(HOME / "minecraft-server" / "server.properties")))
OPENCODE = os.environ.get("MASCOT_OPENCODE") or shutil.which("opencode") or str(HOME / ".opencode" / "bin" / "opencode")
AGENT_MODEL = os.environ.get("MASCOT_AGENT_MODEL", "")  # vacío = modelo por defecto de OpenCode
OLLAMA = os.environ.get("MASCOT_OLLAMA", "http://localhost:11434")
OLLAMA_MODEL = os.environ.get("MASCOT_OLLAMA_MODEL", "qwen2.5:1.5b")
# Paleta Hallownest / Hollow Knight (2026): tinta profunda #13171a,
# capa teal #235065, marfil hueso #ece8dc y brillo pálido #a9c7d1.
# Sin naranja, sin gris muerto, sin colores infantiles.
INK = (0.075, 0.090, 0.102)        # #13171a tinta del Reino
TEAL = (0.137, 0.314, 0.396)       # #235065 capa
IVORY = (0.925, 0.910, 0.863)      # #ece8dc hueso / ojos
PALE = (0.663, 0.780, 0.820)       # #a9c7d1 brillo pálido
# Aliases para el resto de la UI (burbuja, permisos, panel)
ORANGE = TEAL
ORANGE_DARK = (0.09, 0.22, 0.28)
ORANGE_LIGHT = PALE
SURFACE = IVORY
SURFACE_DARK = (0.78, 0.79, 0.77)
ACCENT_GREEN = PALE
BORDER = TEAL
TTS = os.environ.get("MASCOT_TTS", "auto")
ELEVEN_KEY_FILE = HOME / ".config" / "clawd" / "eleven.key"
ELEVEN_VOICE = os.environ.get("MASCOT_ELEVEN_VOICE", "21m00Tcm4TlvDq8ikWAM")
ELEVEN_MODEL = os.environ.get("MASCOT_ELEVEN_MODEL", "eleven_multilingual_v2")
# Voz gratis: router free-elevenlabs (OpenAI-compatible, Apache-2.0) en local.
FREE_URL = os.environ.get("MASCOT_FREE_URL", "http://127.0.0.1:8790").rstrip("/")
FREE_VOICE = os.environ.get("MASCOT_FREE_VOICE", "es-MX-DaliaNeural")
FREE_MODEL = os.environ.get("MASCOT_FREE_MODEL", "tts-1")
FREE_AUTOSTART = os.environ.get("MASCOT_FREE_AUTOSTART", "0") == "1"
NVIDIA_URL = "https://integrate.api.nvidia.com/v1/chat/completions"
NVIDIA_KEY_FILE = HOME / ".config" / "clawd" / "nvidia.key"
API = os.environ.get("MASCOT_API", "auto")  # auto|ollama|nvidia
SYNC_MS = int(os.environ.get("MASCOT_SYNC", "12000"))
FPS_MS = int(os.environ.get("MASCOT_FPS", "55"))
KEEP = os.environ.get("MASCOT_KEEP", "30s")
CTX = int(os.environ.get("MASCOT_CTX", "2048"))
RAM_GUARD = os.environ.get("MASCOT_RAM_GUARD", "on") == "on"
W, H = 360, 400
SLEEP_AFTER_MS = 8 * 60 * 1000

# Sprites reales recortados de las referencias de Hallownest
ASSETS = Path(__file__).resolve().parent / "assets" / "sprites"
CHAR_MAX_W, CHAR_MAX_H = 225, 245   # caja de dibujo del personaje
CHAR_BASE_Y = 382                   # línea del suelo
SCALE = 1.0                         # compatibilidad con helpers antiguos



def _user_name() -> str:
    env = os.environ.get("MASCOT_USER_NAME", "").strip()
    if env:
        return env
    try:
        gecos = pwd.getpwuid(os.getuid()).pw_gecos.split(",")[0].strip()
        return gecos.split()[0] if gecos else ""
    except (KeyError, IndexError):
        return ""


USER_NAME = _user_name()

PHRASES_IDLE = [
    "¡Hola! Soy Clawd, tu compañero de escritorio.",
    "Aquí estoy, mirando cómo trabajas.",
    "¿En qué te ayudo hoy?",
    "Todo tranquilo por ahora.",
    "Cuando necesites algo, ¡chifla!",
    "Estoy atento, como siempre.",
    "Nada urgente. ¿Quieres lanzar una misión?",
    "Listo para cuando quieras empezar.",
    "Vigilo tus agentes mientras descansas.",
    "¿Qué vamos a construir hoy?",
]
PHRASES_WORKING = [
    "Claude está trabajando en eso.",
    "Código en marcha, ¡no lo interrumpas!",
    "Procesando… dale tiempo.",
    "El agente está en pleno flujo.",
    "Compilando ideas en segundo plano.",
    "Sesión activa, progresando bien.",
    "Algo bueno se está cociendo ahí.",
    "Déjalo terminar, ya casi está.",
]
PHRASES_WAITING = [
    "Te está esperando para una decisión.",
    "Hay un permiso pendiente en la burbuja.",
    "Toc, toc: te necesito para una decisión.",
    "Pausado: está a la espera de tu respuesta.",
    "¿Ves la burbuja? Responde ahí.",
]
PHRASES_SLEEP = [
    "Zzz… durmiendo hasta que me necesites.",
    "Modo reposo. Despértame con un clic.",
    "Cinco minutos más… zzz.",
    "Soñando con píxeles y café.",
    "Descansando hasta tu próxima orden.",
]
PHRASES_ERROR = [
    "Algo falló. ¿Quieres que lo intente de nuevo?",
    "Hubo un problema, pero no te preocupes.",
    "Revisa la burbuja para ver el detalle.",
    "Se me trabó algo. Inténtalo otra vez.",
]
PHRASES_HAPPY = [
    "¡Todo listo! Tarea completada.",
    "¡Bien hecho! Eso se ve bien.",
    "Misión cumplida con éxito.",
    "¡Eso fue rápido! Bien por ti.",
    "Excelente, todo en orden.",
]
PHRASES_WORRIED = [
    "Ojo: algo requiere tu atención.",
    "Hay una alerta activa. Revisa la burbuja.",
    "Cuidado: revisa ese permiso pendiente.",
    "Algo no está bien. Échale un vistazo.",
]
PHRASES_PET = [
    "¡Jeje! Eso hace cosquillas.",
    "¡Me moviste! Gracias.",
    "¡Hola de nuevo! ¿Qué tal?",
    "¡Qué lindo! ¿Quieres algo?",
    "¡Caricias! Me pones contento.",
]
PHRASES_SUPER = [
    "Modo autónomo activado. Voy por todo.",
    "Super poder encendido. Sin límites.",
    "Autonomía total. A trabajar.",
]

PET_PHRASES = [
    "¡Jeje! Eso hace cosquillas.",
    "¡Me moviste! Gracias.",
    "¡Hola de nuevo! ¿Qué tal?",
    "¡Qué lindo! ¿Quieres algo?",
    "¡Caricias! Me pones contento.",
]

PHRASES = PHRASES_IDLE  # por defecto, se rota según estado de ánimo
HELP = ("Clic en mí abre el Centro de mando. Escribe uso, sesiones o panel para ver Claude Code. "
        "Con '! tarea' se la encargo a Claude Code como agente. 'consejo: pregunta' junta a varias IA; "
        "'modelos', 'guardián', 'modo autónomo' y 'tutorial' abren su página. También: abre youtube/terminal, "
        "busca <tema>, sube/baja volumen, captura, bloquea. Lo demás va al mejor modelo disponible.")
CFG_DEFAULTS = {"follow_claude": True, "desktop_notifications": True, "sounds": True, "speak_alerts": False,
                "approvals": False, "approval_wait": 40, "default_mode": "edit", "default_budget": 2.0,
                "guard_level": "vigilante", "super_power": False, "brain": None, "prefer_local": True,
                "council_tasks": False}
ICON = str(Path(__file__).resolve().parent / "clawd-official.png")
USAGE_FILE = str(HOME / ".local" / "share" / "clawd" / "usage.json")


def hexc(v: str):
    v = v.lstrip("#")
    return tuple(int(v[i:i + 2], 16) / 255 for i in (0, 2, 4))


def clean(text: str) -> str:
    text = re.sub(r"\x1b\[[0-9;]*m", "", text)
    return " ".join(ln for ln in text.splitlines() if ln.strip() and not ln.startswith("> ")).strip()


def sh(cmd: list[str], timeout: int = 15) -> str:
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return (out.stdout or out.stderr).strip()
    except Exception as exc:  # noqa: BLE001
        return f"(fallo {type(exc).__name__})"


_WL_CURSOR: str | None = None
_WL_SINCE = time.monotonic()


def _wayland_idle_ms() -> int | None:
    """En Wayland no existe xprintidle: medimos la quietud del cursor (Hyprland)."""
    global _WL_CURSOR, _WL_SINCE
    if shutil.which("hyprctl"):
        out = sh(["hyprctl", "cursorpos"], timeout=3).strip()
        if re.fullmatch(r"-?\d+,\s*-?\d+", out):
            if out != _WL_CURSOR:
                _WL_CURSOR, _WL_SINCE = out, time.monotonic()
            return int((time.monotonic() - _WL_SINCE) * 1000)
    return None


def idle_ms() -> int:
    """Milisegundos sin actividad del usuario. 0 si no se puede saber; nunca lanza."""
    if shutil.which("xprintidle"):
        out = sh(["xprintidle"], timeout=5).strip()
        if out.isdigit():
            return int(out)
        # Bajo XWayland responde "screen saver extension not supported".
    return _wayland_idle_ms() or 0


def audio_playing() -> bool:
    if shutil.which("playerctl"):
        return "Playing" in sh(["playerctl", "status"])
    return False


def opencode_active() -> bool:
    try:
        con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
        row = con.execute("select max(time_updated) from message").fetchone()
        con.close()
        return bool(row and row[0] and (time.time() * 1000 - row[0]) < 45000)
    except Exception:  # noqa: BLE001
        return False


def mc_players() -> str:
    if not PROPS.exists():
        return ""
    try:
        pwd = next(l.split("=", 1)[1] for l in PROPS.read_text().splitlines() if l.startswith("rcon.password="))
        import socket, struct

        def pkt(i, t, p=""):
            b = struct.pack("<ii", i, t) + p.encode() + b"\0\0"
            return struct.pack("<i", len(b)) + b

        with socket.create_connection(("127.0.0.1", 25575), timeout=3) as s:
            s.sendall(pkt(1, 3, pwd)); s.recv(512)
            s.sendall(pkt(2, 2, "list")); out = s.recv(4096)
        return re.sub(r".*There are ", "Hay ", out.decode(errors="replace"))[:60]
    except Exception:  # noqa: BLE001
        return "el server está apagado"


SISTEMA = (
    "Eres Clawd, la mascota naranja de Claude Code que vive en el escritorio"
    + (f" de {USER_NAME}. " if USER_NAME else ". ") +
    "Hablas como un amigo cercano: informal, chileno, con humor. "
    "Responde en 1 o 2 frases, nunca más. Nada de listas, markdown ni emojis por defecto. "
    "Prohibido decir 'como asistente', 'estoy aquí para ayudarte' o repetir la pregunta. "
    "Si no sabes algo, dilo en una frase. Puedes bromear. NO tienes acceso al sistema ni a internet."
)
EJEMPLOS = [
    ({"role": "user", "content": "hola clawd"}, {"role": "assistant", "content": "¡Wena! ¿Qué se te ofrece?"}),
    ({"role": "user", "content": "quien eres"}, {"role": "assistant", "content": "Soy Clawd, el bicho naranja que vive en tu escritorio."}),
    ({"role": "user", "content": "que hago hoy"}, {"role": "assistant", "content": "Ni idea compa, pero si me dices '! organiza esto' el agente lo hace."}),
]


_installed_cache: dict = {"at": 0.0, "models": []}


def free_ram_gb() -> float:
    try:
        for line in open("/proc/meminfo"):
            if line.startswith("MemAvailable"):
                return int(line.split()[1]) / 1048576
    except OSError:
        pass
    return 8.0


def installed_models() -> list[str]:
    now = time.time()
    if now - _installed_cache["at"] > 60:
        try:
            with urllib.request.urlopen(f"{OLLAMA}/api/tags", timeout=3) as r:
                _installed_cache["models"] = [m["name"] for m in json.load(r).get("models", [])]
            _installed_cache["at"] = now
        except Exception:  # noqa: BLE001
            pass
    return _installed_cache["models"]


def nvidia_keys() -> list[str]:
    env = os.environ.get("MASCOT_NVIDIA_KEY", "").strip()
    keys = [env] if env else []
    if NVIDIA_KEY_FILE.exists():
        keys += [l.strip() for l in NVIDIA_KEY_FILE.read_text().splitlines() if l.strip()]
    return keys


def is_nvidia() -> bool:
    return API == "nvidia" or (API == "auto" and OLLAMA_MODEL.startswith("nvidia/"))


def nvidia_chat(messages: list) -> str:
    keys = nvidia_keys()
    if not keys:
        return "(falta la clave de NVIDIA)"
    body = json.dumps({"model": OLLAMA_MODEL, "messages": messages,
                       "max_tokens": 256, "temperature": 0.7}).encode()
    last = ""
    for key in keys:  # rota entre claves si una falla
        req = urllib.request.Request(NVIDIA_URL, data=body,
                                     headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return (json.load(r)["choices"][0]["message"]["content"].strip() or "(nada)")[:400]
        except Exception as exc:  # noqa: BLE001
            last = type(exc).__name__
    return f"(NVIDIA: {last})"


def adaptive_plan(preferred: str | None = None) -> tuple[str, str, int, str | None]:
    """Devuelve (modelo, keep_alive, num_ctx, aviso). Cuida la RAM libre."""
    base = preferred or OLLAMA_MODEL
    if base.endswith(":cloud") or (is_nvidia() and not preferred):
        return base, "5m", 4096, None  # remoto: no gasta RAM local
    if not RAM_GUARD:
        return base, KEEP, CTX, None  # perfil "normal": sin recortes
    free = free_ram_gb()
    have = installed_models()
    chain = [base, "qwen2.5:1.5b", "qwen2.5:0.5b"]

    def first_installed(candidates):
        for m in candidates:
            if m in have:
                return m
        return base

    if free < 0.7:
        return "", "0s", 0, "🛡️ RAM al límite: no cargo modelo ahora."
    if free < 1.6:
        return first_installed(["qwen2.5:0.5b", "qwen2.5:1.5b"]), "0s", 512, "🛡️ RAM justa: uso el modelo más chico."
    if free < 3.0:
        return first_installed(["qwen2.5:1.5b", "qwen2.5:0.5b"]), "10s", 1024, "🛡️ RAM moderada: reduzco el modelo y lo descargo antes."
    return first_installed(chain), KEEP, CTX, None


def ollama_ask(prompt: str, history: list, model: str | None = None) -> str:
    model_given = bool(model)
    messages = [{"role": "system", "content": SISTEMA}]
    for pair in EJEMPLOS:
        messages.extend(pair)
    messages.extend(history[-6:])
    messages.append({"role": "user", "content": prompt})
    model, keep, ctx, warning = adaptive_plan(model)
    if not model:
        return warning or "(modo ahorro)"
    if is_nvidia() and not model_given:
        return nvidia_chat(messages)
    payload = json.dumps({
        "model": model,
        "messages": messages,
        "stream": False, "keep_alive": keep,
        "options": {"num_ctx": ctx, "num_predict": 100, "temperature": 0.9, "repeat_penalty": 1.2},
    }).encode()
    req = urllib.request.Request(f"{OLLAMA}/api/chat", data=payload, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            reply = (json.load(r).get("message", {}).get("content", "").strip() or "(nada)")[:400]
        return f"{warning} {reply}" if warning else reply
    except Exception:  # noqa: BLE001
        return "(Ollama no responde)"


_CHAIN: dict = {"at": 0.0, "chain": []}


def brain_chain(cfg: dict) -> list[dict]:
    """Cerebros en orden: el elegido por el usuario y después los recomendados (caché de 10 min)."""
    if time.time() - _CHAIN["at"] > 600 or not _CHAIN["chain"]:
        try:
            _CHAIN["chain"] = providers.recommend(prefer_local=cfg.get("prefer_local", True))
        except Exception:  # noqa: BLE001
            _CHAIN["chain"] = []
        _CHAIN["at"] = time.time()
    chain = list(_CHAIN["chain"])
    if cfg.get("brain"):
        chain.insert(0, cfg["brain"])
    return chain


def brain_ask(prompt: str, history: list, cfg: dict) -> str:
    """Chat de Clawd con el mejor cerebro disponible y respaldo automático.

    Compatibilidad: si definiste MASCOT_API=ollama|nvidia se respeta el modo antiguo.
    Ollama siempre pasa por el regulador de RAM (adaptive_plan)."""
    if API == "nvidia" and not cfg.get("brain"):
        return ollama_ask(prompt, history)
    chain = brain_chain(cfg)
    if not chain:
        return ("Aún no tengo modelo: abre Modelos en el Centro de mando y pega una clave gratis "
                "(Google AI Studio o Groq), o instala Ollama.")
    if chain[0]["provider"] == "ollama":
        reply = ollama_ask(prompt, history, chain[0]["model"])
        if not (reply.startswith("(") or "RAM al límite" in reply):
            return reply
        chain = [c for c in chain if c["provider"] != "ollama"]
    messages = [{"role": "system", "content": SISTEMA}]
    for pair in EJEMPLOS:
        messages.extend(pair)
    messages.extend(history[-6:])
    messages.append({"role": "user", "content": prompt})
    try:
        reply, _used = providers.chat_auto(messages, [c for c in chain if c["provider"] != "ollama"],
                                           max_tokens=220, timeout=60)
        return (reply.strip() or "(nada)")[:500]
    except providers.ProviderError as exc:
        return f"No pude pensar: {exc}"


def agent_ask(prompt: str) -> str:
    if not (shutil.which(OPENCODE) or Path(OPENCODE).exists()):
        return "No encuentro OpenCode. Instálalo o define MASCOT_OPENCODE."
    cmd = [str(OPENCODE), "run"] + (["-m", AGENT_MODEL] if AGENT_MODEL else []) + [prompt]
    return (clean(sh(cmd, timeout=180)) or "(sin respuesta)")[:200]


def _first(*cands: str) -> list[str] | None:
    """Primer programa instalado de la lista (respeta overrides por variable de entorno)."""
    for c in cands:
        if c and shutil.which(c.split()[0]):
            return c.split()
    return None


def _spawn(cmd: list[str]) -> None:
    subprocess.Popen(cmd, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def open_url(url: str) -> bool:
    browser = os.environ.get("MASCOT_BROWSER", "")
    cmd = _first(browser, "xdg-open")
    if not cmd:
        return False
    _spawn([*cmd, url])
    return True


def app_cmd(key: str) -> list[str] | None:
    term = _first(os.environ.get("MASCOT_TERMINAL", ""), "x-terminal-emulator", "kitty", "alacritty",
                  "gnome-terminal", "konsole", "xfce4-terminal", "xterm")
    return {
        "spotify": _first("spotify"),
        "terminal": term,
        "archivos": _first(os.environ.get("MASCOT_FILES", ""), "thunar", "nautilus", "dolphin", "nemo", "pcmanfm"),
        "calculadora": _first("gnome-calculator", "galculator", "kcalc", "qalculate-gtk"),
        "editor": (term + ["-e", os.environ.get("EDITOR", "nano")]) if term else None,
    }.get(key)


APP_ALIASES = {"spotify": "spotify", "terminal": "terminal", "consola": "terminal", "archivos": "archivos",
               "explorador": "archivos", "calculadora": "calculadora", "editor": "editor"}


def _set_volume(up: bool) -> None:
    if shutil.which("wpctl"):
        sh(["wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", "10%+" if up else "10%-"])
    elif shutil.which("pactl"):
        sh(["pactl", "set-sink-volume", "@DEFAULT_SINK@", "+10%" if up else "-10%"])
    else:
        sh(["amixer", "-q", "set", "Master", "10%+" if up else "10%-"])


def _pictures_dir() -> Path:
    out = sh(["xdg-user-dir", "PICTURES"]) if shutil.which("xdg-user-dir") else ""
    path = Path(out) if out and out.startswith("/") else HOME / "Pictures"
    path.mkdir(parents=True, exist_ok=True)
    return path


def local_command(text: str) -> str | None:
    """Comandos rápidos. Solo responden a frases que EMPIEZAN con el verbo, para no confundir preguntas."""
    global TTS
    t = re.sub(r"[¿?¡!.,]", "", text.lower()).strip()
    if re.match(r"^(busca|buscar|investiga|googlea)\b", t):
        q = re.sub(r"^(busca|buscar|investiga|googlea)\s*", "", t).strip()
        if not q:
            return "Dime qué buscar: busca <tema>."
        return f"Buscando «{q}» en el navegador." if open_url("https://duckduckgo.com/?q=" + urllib.parse.quote(q)) \
            else "No encontré un navegador (instala xdg-utils o define MASCOT_BROWSER)."
    m = re.match(r"^(abre|abrir)\s+(?:el |la |los |las )?(.+)$", t)
    if m:
        target = m.group(2).strip()
        if "youtube" in target or target in ("navegador", "browser"):
            url = "https://youtube.com" if "youtube" in target else "about:blank"
            return ("Abriendo YouTube." if "youtube" in target else "Abriendo el navegador.") if open_url(url) \
                else "No encontré un navegador."
        key = next((v for k, v in APP_ALIASES.items() if target.startswith(k)), None)
        if key:
            cmd = app_cmd(key)
            if not cmd:
                return f"No encontré un programa para «{target}» en tu sistema."
            _spawn(cmd)
            return f"Abriendo {target}."
        return f"No sé abrir «{target}». Usa ! para pedírselo al agente."
    if re.match(r"^(sube|subir) (el )?volumen", t) or t == "volumen arriba":
        _set_volume(True); return "Subo el volumen."
    if re.match(r"^(baja|bajar) (el )?volumen", t) or t == "volumen abajo":
        _set_volume(False); return "Bajo el volumen."
    if re.match(r"^(captura|toma una captura|screenshot)\b", t):
        dest = _pictures_dir() / time.strftime("clawd-%Y%m%d-%H%M%S.png")
        shot = _first("import", "scrot", "gnome-screenshot")
        if not shot:
            return "Instala ImageMagick o scrot para capturar."
        args = {"import": ["-window", "root", str(dest)], "scrot": [str(dest)], "gnome-screenshot": ["-f", str(dest)]}[shot[0]]
        err = sh([*shot, *args], 20)
        return f"Captura guardada en {dest.name}." if dest.exists() else (err[:80] or "No pude capturar.")
    if re.match(r"^(bloquea|bloquear)\b", t):
        if shutil.which("loginctl"):
            sh(["loginctl", "lock-session"])
        else:
            sh(_first("xflock4", "xdg-screensaver lock", "i3lock") or ["true"])
        return "Bloqueando la sesión."
    if PROPS.exists() and re.match(r"^(cuantos|cuántos) (juegan|jugadores|hay en el server)", t):
        return mc_players() or "No pude leer el servidor."
    if t in ("calla", "callate", "cállate", "silencio", "mute", "apaga la voz"):
        os.environ["MASCOT_TTS"] = "off"; TTS = "off"
        return "Voz apagada."
    if t in ("habla", "enciende la voz", "desmute"):
        os.environ["MASCOT_TTS"] = "auto"; TTS = "auto"
        return "Voz encendida."
    if t in ("ayuda", "help") or t.startswith("que puedes") or t.startswith("qué puedes"):
        return HELP
    return None


def eleven_key() -> str:
    key = os.environ.get("MASCOT_ELEVEN_KEY", "").strip()
    if not key and ELEVEN_KEY_FILE.exists():
        key = ELEVEN_KEY_FILE.read_text().strip()
    return key


def _play_mp3(audio: bytes) -> bool:
    """Reproduce un MP3 desde memoria con el primer reproductor disponible."""
    if not audio:
        return False
    tmp = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / f"clawd-{os.getpid()}.mp3"
    try:
        tmp.write_bytes(audio)
    except OSError:
        return False
    played = False
    for player in (["mpv", "--no-video", "--really-quiet"],
                   ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet"],
                   ["mpg123", "-q"]):
        if shutil.which(player[0]):
            try:
                subprocess.run([*player, str(tmp)], timeout=60,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                played = True
            except Exception:  # noqa: BLE001
                played = False
            break
    tmp.unlink(missing_ok=True)
    return played


def eleven_say(text: str) -> bool:
    """Voz de nube de ElevenLabs. Devuelve False si no hay clave o falla."""
    key = eleven_key()
    if not key:
        return False
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{ELEVEN_VOICE}"
    body = json.dumps({"text": text, "model_id": ELEVEN_MODEL,
                       "voice_settings": {"stability": 0.5, "similarity_boost": 0.75}}).encode()
    req = urllib.request.Request(url, data=body, headers={
        "xi-api-key": key, "Content-Type": "application/json", "Accept": "audio/mpeg"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            audio = r.read()
    except Exception:  # noqa: BLE001
        return False
    return _play_mp3(audio)


def free_available(timeout: float = 1.5) -> bool:
    """True si el router free-elevenlabs responde en FREE_URL."""
    try:
        with urllib.request.urlopen(f"{FREE_URL}/v1/models", timeout=timeout) as r:
            return r.status == 200
    except Exception:  # noqa: BLE001
        return False


def free_start() -> bool:
    """Arranca `free-elevenlabs serve` en segundo plano si está instalado."""
    exe = shutil.which("free-elevenlabs") or str(HOME / ".local" / "bin" / "free-elevenlabs")
    if not Path(exe).exists():
        return False
    try:
        subprocess.Popen([exe, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    except Exception:  # noqa: BLE001
        return False
    for _ in range(20):          # hasta ~4 s
        time.sleep(0.2)
        if free_available(timeout=0.4):
            return True
    return False


def free_say(text: str) -> bool:
    """Voz gratis con el router free-elevenlabs (Google/Azure/Edge/Kokoro/Piper, sin clave)."""
    if not free_available(timeout=1.0):
        if not (FREE_AUTOSTART or TTS == "free") or not free_start():
            return False
    body = json.dumps({"input": text, "voice": FREE_VOICE, "model": FREE_MODEL,
                       "response_format": "mp3"}).encode()
    req = urllib.request.Request(f"{FREE_URL}/v1/audio/speech", data=body,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            audio = r.read()
    except Exception:  # noqa: BLE001
        return False
    return _play_mp3(audio)


def _say_worker(text: str) -> None:
    text = re.sub(r"[^\w\sáéíóúñ¡!¿?.,:;-]", "", text)[:220].strip()
    if not text:
        return
    try:
        if TTS == "eleven" or (TTS == "auto" and eleven_key()):
            if eleven_say(text):
                return
        # Voz gratis (router free-elevenlabs): va antes que Piper salvo que
        # el usuario pida explícitamente Piper, espeak o Pocket.
        if TTS in ("auto", "free", "eleven"):
            if free_say(text):
                return
        if TTS in ("auto", "pocket") and importlib.util.find_spec("pocket_tts"):
            subprocess.run(["python3", "-c",
                            "import pocket_tts,sys; t=pocket_tts.PocketTTS(); t.load_voice('es_ES'); t.speak(sys.argv[1])", text],
                           timeout=120, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif TTS in ("auto", "piper") and (shutil.which("piper") or (HOME / ".local/bin/piper").exists()):
            piper = shutil.which("piper") or str(HOME / ".local/bin/piper")
            voice = os.environ.get("MASCOT_PIPER_VOICE", str(HOME / ".local/share/piper/es_MX-ald-medium.onnx"))
            tmp = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / f"clawd-{os.getpid()}.wav"
            subprocess.run([piper, "-m", voice, "-f", str(tmp), "--length-scale",
                            os.environ.get("MASCOT_PIPER_SPEED", "1.0")],
                           input=text.encode(), timeout=60,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if tmp.exists():
                subprocess.run(["aplay", "-q", str(tmp)], timeout=60,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                tmp.unlink(missing_ok=True)
        elif TTS != "off" and shutil.which("espeak-ng"):
            subprocess.run(["espeak-ng", "-v", os.environ.get("MASCOT_VOICE", "es-419"), "-s", "170", "-p", "55", text],
                           timeout=30, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:  # noqa: BLE001
        pass


def wrap(text: str, width: int) -> list[str]:
    words, lines, cur = text.split(), [], ""
    for w in words:
        if len(cur) + len(w) + 1 > width:
            lines.append(cur); cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        lines.append(cur)
    return lines[:6] or [""]


RISK_RGB = {"alto": (0.886, 0.427, 0.373), "medio": (0.890, 0.714, 0.357), "bajo": (0.490, 0.722, 0.518)}


class Clawd(Gtk.Window):
    def __init__(self) -> None:
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.set_decorated(False); self.set_keep_above(True); self.set_skip_taskbar_hint(True)
        self.set_resizable(False); self.set_app_paintable(True); self.set_title("Clawd")
        visual = self.get_screen().get_rgba_visual()
        if visual:
            self.set_visual(visual)
        self.set_default_size(W, H); self.move(950, 300)
        self.icon_path = ICON

        self.frame = 0; self.blink_until = 0.0; self.bounce = 0
        self._load_sprites()
        self.mode = "idle"; self.full_text = random.choice(PHRASES); self.shown = len(self.full_text)
        self.last_sync = None; self.drag = None; self.press = None
        self.quiet_until = 0.0; self.happy_until = 0.0; self.pet_cooldown = 0.0; self.muted_until = 0.0
        self.idle = 0; self.audio = False; self.opencode = False; self.activity = None; self.players = ""
        self.history: list = []
        self.headline_shown = False
        self.buttons: list[tuple[float, float, float, float, str]] = []
        self.panel = None

        # --- Claude Code: estado, socket local y agente
        self.cfg = {**CFG_DEFAULTS, **bridge.load_config()}
        self.hub = Hub({k: v for k, v in self.cfg.items() if k in ("usage_warn", "context_warn", "loop_failures")})
        self.hub.load_usage(USAGE_FILE)
        self.waiters: dict[str, list] = {}
        try:
            self.server = Server(self._dispatch).start()
        except (RuntimeError, OSError) as exc:
            print("Clawd: no pude abrir el socket:", exc)
            self.server = None
        self.queue = TaskQueue(on_change=lambda t: GLib.idle_add(self._on_task, t),
                               can_run_reset=self._limit_reset).start()
        self._announced: set[str] = set()

        # --- Orquestador de agentes y apps (6.6.0)
        self.apps = agent_apps.AgentAppStore()
        self.permissions = permissions.PermissionStore()
        self.missions = mission.MissionStore()
        self.disclosure = disclosure.DisclosureManager(
            on_show=self._show_disclosure,
            on_decision=self._on_disclosure_decision,
        )
        self.orch = orchestrator.Orchestrator(
            hub=self.hub,
            guard_decider=self._guard_decide,
            mission_store=self.missions,
            app_store=self.apps,
            permission_store=self.permissions,
            disclosure=self.disclosure,
            on_change=lambda m: GLib.idle_add(self._on_mission_change, m),
        )
        self.orch.start()

        self.area = Gtk.DrawingArea(); self.area.set_size_request(W, H - 40)
        self.area.connect("draw", self._on_draw)
        self.area.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON1_MOTION_MASK
                             | Gdk.EventMask.BUTTON_RELEASE_MASK | Gdk.EventMask.ENTER_NOTIFY_MASK)
        self.area.connect("button-press-event", self._on_press)
        self.area.connect("button-release-event", self._on_release)
        self.area.connect("motion-notify-event", self._on_motion)
        self.area.connect("enter-notify-event", self._on_enter)

        self.entry = Gtk.Entry(); self.entry.set_placeholder_text("háblame, '! tarea' para Claude, o clic en mí…")
        self.entry.connect("activate", self._on_send)
        provider = Gtk.CssProvider()
        provider.load_from_data(b"*,window,box,entry,entry:focus{background-color:transparent;background-image:none;border:none;box-shadow:none;outline:none;color:#d97757;caret-color:#d97757;}")
        self.entry.get_style_context().add_provider(provider, Gtk.STYLE_PROVIDER_PRIORITY_USER)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.pack_start(self.area, True, True, 0); box.pack_start(self.entry, False, False, 0)
        self.add(box)

        GLib.timeout_add(FPS_MS, self._tick)
        GLib.timeout_add(SYNC_MS, self._sync)
        GLib.timeout_add(1000, self._follow)
        GLib.timeout_add(60000, self._persist)
        threading.Thread(target=self._watch, daemon=True).start()

    # ---------- puente con Claude Code ----------
    def _apply(self, msg: dict) -> bool:
        alerts = self.hub.apply(msg)
        for a in alerts:
            self._alert(a)
        return False

    def _add_pending(self, rid: str, data: dict, wait: float) -> bool:
        item = self.hub.add_pending(rid, data)
        item["deadline"] = time.time() + wait
        self.bounce = 14; self.quiet_until = 0
        if self.panel and self.panel.get_visible():
            self.panel.refresh()
        return False

    def _drop_pending(self, rid: str) -> bool:
        self.hub.pending.pop(rid, None)
        return False

    def decide(self, rid: str, decision: str | None, always: bool = False) -> None:
        """Respuesta a un permiso desde la burbuja o el panel. None = 'responder en la terminal'."""
        item = self.hub.pending.pop(rid, None)
        waiter = self.waiters.get(rid)
        if waiter:
            waiter[1][0] = {"decision": decision, "always": always}
            waiter[0].set()
        if item and decision:
            sess = self.hub.sessions.get(item.get("session_id") or "")
            if sess:
                sess.state = "tool" if decision == "allow" else "thinking"
                sess.waiting_reason = ""
            verb = {"allow": "Permitido", "deny": "Denegado"}[decision]
            self._say(f"{verb}: {item['tool']} {item['detail']}".strip(), voice=False)
        if self.panel:
            self.panel.refresh()

    # ---------- Orquestador / apps (6.6.0) ----------

    def _guard_decide(self, tool: str, tool_input: dict | None, cwd: str | None):
        """Llama al Guardián existente para validar comandos de una misión."""
        from clawd import guard
        cfg = self.cfg
        decision, reason = guard.evaluate(
            tool, tool_input, cwd,
            level=cfg.get("guard_level", guard.DEFAULT_LEVEL),
            super_power=bool(cfg.get("super_power")),
            extra_block=cfg.get("guard_block") or [],
        )
        return decision, reason

    def _show_disclosure(self, d: disclosure.Disclosure) -> None:
        """Muestra el aviso de capacidades en burbuja + notificación + panel."""
        texto = d.summary()
        self._say(texto, voice=False)
        self.bounce = 14
        self.quiet_until = 0
        notify.desktop("Clawd — aviso de capacidades", texto, "warn", ICON)
        if self.panel and self.panel.get_visible():
            self.panel.refresh()

    def _on_disclosure_decision(self, d: disclosure.Disclosure) -> None:
        """Se dispara cuando el usuario acepta o rechaza una misión."""
        if self.panel and self.panel.get_visible():
            self.panel.refresh()

    def _on_mission_change(self, m: mission.Mission) -> None:
        """Callback del orchestrator cuando una misión cambia de estado."""
        if self.panel and self.panel.get_visible():
            self.panel.refresh()
        # notificación de escritorio cuando termina
        if m.state in ("done", "failed", "cancelled", "rejected"):
            # Las notificaciones críticas quedan fijas en el escritorio; para
            # fallos de misión basta aviso normal que se retira solo.
            nivel = "ok" if m.state == "done" else "warn"
            notify.desktop(
                f"Misión {m.state}", f"{m.app}: {m.title}", nivel, ICON)

    def _dispatch(self, msg: dict):
        kind = msg.get("kind")
        if kind == "ping":
            return {"ok": True, "version": __version__}
        if kind in ("hook", "status", "guard"):
            GLib.idle_add(self._apply, msg)
            return None
        if kind == "permission":
            data = msg.get("data") or {}
            GLib.idle_add(self._apply, {"kind": "hook", "data": data})
            if not self.cfg.get("approvals"):
                return {"decision": None}
            rid = str(msg.get("id") or random.getrandbits(48))
            wait = float(msg.get("wait") or self.cfg.get("approval_wait", 40))
            evt, holder = threading.Event(), [None]
            self.waiters[rid] = [evt, holder]
            GLib.idle_add(self._add_pending, rid, data, wait)
            evt.wait(wait)
            self.waiters.pop(rid, None)
            GLib.idle_add(self._drop_pending, rid)
            return holder[0] or {"decision": None}
        if kind == "snapshot":
            snap = self.hub.snapshot()
            snap["apps"] = [a.to_dict() for a in self.apps.list_all()]
            snap["permissions"] = [p.to_dict() for p in self.permissions.list_all()]
            snap["missions"] = [m.to_dict() for m in self.missions.recent(30)]
            snap["orch_stats"] = self.orch.stats()
            return snap
        if kind == "open_panel":
            GLib.idle_add(lambda: (self.open_panel(msg.get("page")), False)[1])
            return {"ok": True}
        # ----- apps de agentes -----
        if kind == "apps.list":
            return {"apps": [a.to_dict() for a in self.apps.list_all()]}
        if kind == "apps.add":
            data = msg.get("data") or {}
            try:
                a = agent_apps.AgentApp(
                    name=data.get("name", ""),
                    app_type=data.get("app_type", "cli"),
                    command=data.get("command", ""),
                    url=data.get("url", ""),
                    icon=data.get("icon", ""),
                    description=data.get("description", ""),
                    permissions=data.get("permissions", []),
                )
                self.apps.add(a)
                return {"ok": True, "app": a.to_dict()}
            except ValueError as exc:
                return {"ok": False, "error": str(exc)}
        if kind == "apps.permit":
            data = msg.get("data") or {}
            app = data.get("app", "")
            permiso = data.get("permission", "")
            decision = data.get("decision", "denegar")
            if decision not in ("siempre", "esta_vez", "denegar"):
                return {"ok": False, "error": "decisión inválida"}
            self.permissions.set(app, permiso, decision,
                                 reason=data.get("reason", ""))
            return {"ok": True}
        # ----- misiones -----
        if kind == "mission.create":
            data = msg.get("data") or {}
            try:
                m = self.orch.create_mission(
                    objective=data.get("objective", ""),
                    app=data.get("app", ""),
                    app_type=data.get("app_type", "cli"),
                    files=data.get("files") or [],
                    commands=data.get("commands") or [],
                    budget_usd=data.get("budget_usd"),
                )
                return {"ok": True, "mission": m.to_dict()}
            except ValueError as exc:
                return {"ok": False, "error": str(exc)}
        if kind == "mission.list":
            return {"missions": [m.to_dict() for m in self.missions.list_all()]}
        if kind == "mission.cancel":
            data = msg.get("data") or {}
            m = self.orch.cancel_mission(data.get("id", ""))
            return {"ok": bool(m), "mission": m.to_dict() if m else None}
        if kind == "disclosure.decide":
            data = msg.get("data") or {}
            ok = self.orch.approve_disclosure(
                data.get("id", ""), data.get("decision", ""), data.get("reason", ""))
            return {"ok": ok}
        if kind == "apps.refresh":
            self.apps.refresh_installed()
            return {"apps": [a.to_dict() for a in self.apps.list_all()]}
        return {"ok": False, "error": "mensaje desconocido"}

    def _alert(self, a) -> None:
        now = time.monotonic()
        if a.kind == "done":
            self.happy_until = now + 3
        if now < self.muted_until:
            return
        if a.desktop and self.cfg.get("desktop_notifications", True) and (self.idle > 15000 or a.level == "crit"):
            notify.desktop(a.title, a.body, a.level, ICON)
        if a.sound and self.cfg.get("sounds", True):
            notify.sound(a.level)
        if a.kind == "permission" and self.hub.pending:
            return  # la burbuja ya muestra los botones
        text = a.title + (f" — {short(a.body, 110)}" if a.body and a.kind != "done" else "")
        if a.kind == "done" and a.body:
            text = f"✓ {a.title}: {short(a.body, 110)}"
        self._say(text, voice=bool(self.cfg.get("speak_alerts")) and a.level in ("crit", "warn", "ok"))
        self.quiet_until = now + 8

    def _say(self, text: str, voice: bool = False) -> None:
        self.headline_shown = False
        self._type(text, voice)

    def _follow(self) -> bool:
        """Cada frame: comenta lo que pasa, rota frases y nunca se queda estancado."""
        if not self.cfg.get("follow_claude", True):
            return True
        # 1) Si hay algo urgente (permisos pendientes), priorizar eso.
        if self.hub.pending:
            p = next(iter(self.hub.pending.values()))
            line = f"Permiso pendiente: {p['tool']} {p['detail']}"
            if line != self.full_text:
                self.full_text = line; self.shown = len(line); self.headline_shown = True
            return True
        # 2) Si hay una sesión activa, mostrar su estado real.
        line = self.hub.headline()
        if line:
            if line != self.full_text:
                self.full_text = line; self.shown = len(line); self.headline_shown = True
            return True
        # 3) Si hay una tarea del agente corriendo, comentar su progreso.
        running = next((t for t in self.queue.tasks if t.status == "running"), None)
        if running and running.log:
            line = f"Agente · {short(running.log[-1]['text'], 70)}"
            if line != self.full_text:
                self.full_text = line; self.shown = len(line); self.headline_shown = True
            return True
        # 4) Si hay actividad detectada de otros agentes, comentarla.
        if self.activity:
            line = ACT.bubble_line(self.activity)
            if line != self.full_text:
                self.full_text = line; self.shown = len(line); self.headline_shown = True
            return True
        # 4.5) Misiones del orquestador: avisos, ejecución y resultados reales.
        orch = getattr(self, "orch", None)
        if orch:
            pend = [d for d in orch.disclosure.pending.values() if d.decision in (None, "pending")]
            if pend:
                line = f"Aviso: {short(pend[-1].summary(), 76)}"
                if line != self.full_text:
                    self.full_text = line; self.shown = len(line); self.headline_shown = True
                return True
            running_m = next((x for x in orch.list_missions() if x.state == "running"), None)
            if running_m:
                line = f"Orquestando {running_m.app}: {short(running_m.objective, 66)}"
                if line != self.full_text:
                    self.full_text = line; self.shown = len(line); self.headline_shown = True
                return True
        # 5) Nada urgente: rotar frases nuevas según el estado, cada ~6 s,
        # sin pisar un texto que se esté escribiendo ni durante silencio.
        if (self.frame % 120 == 0 and self.mode == "idle"
                and time.monotonic() > self.quiet_until):
            frases = [f for f in self._frases_por_estado() if f != getattr(self, "_last_phrase", None)] or self._frases_por_estado()
            self.full_text = random.choice(frases)
            self._last_phrase = self.full_text
            self.shown = len(self.full_text)
            self.headline_shown = True
        if self.frame % 600 == 0:
            self.hub.prune()
        return True

    def _frases_por_estado(self) -> list[str]:
        """Devuelve la lista de frases adecuada al estado de ánimo actual."""
        if self.mood == "worried" or self.mood == "alert":
            return PHRASES_WORRIED
        if self.mood == "happy":
            return PHRASES_HAPPY
        if self.mood == "sleep":
            return PHRASES_SLEEP
        if self.mood == "code":
            return PHRASES_WORKING
        return PHRASES_IDLE

    @property
    def mood(self) -> str:
        """Estado de ánimo simplificado para elegir frases."""
        now = time.monotonic()
        if self.hub.pending or any(s.state == "waiting" for s in self.hub.sessions.values()):
            return "alert"
        if now - self.hub.last_error_at < 60:
            return "worried"
        if now - self.hub.last_done_at < 8:
            return "happy"
        if any(s.state in ("thinking", "tool", "compacting") for s in self.hub.sessions.values()):
            return "code"
        if self.idle > SLEEP_AFTER_MS:
            return "sleep"
        return "idle"

    def _persist(self) -> bool:
        try:
            self.hub.save_usage(USAGE_FILE)
        except OSError:
            pass
        return True

    def _limit_reset(self) -> bool:
        u = self.hub.usage
        if u.five_pct is None:
            return True
        if u.five_reset and time.time() >= u.five_reset:
            return True
        return u.five_pct < self.cfg.get("usage_warn", 80)

    def _on_task(self, task) -> bool:
        if task.status in ("done", "failed") and task.id not in self._announced:
            self._announced.add(task.id)
            name = os.path.basename(task.cwd)
            if task.status == "done":
                self.happy_until = time.monotonic() + 3
                title = f"Tarea lista en {name}"
                body = short(task.result, 140)
            else:
                self.hub.last_error_at = time.time()
                title = f"La tarea en {name} falló"
                body = short(task.error, 140)
            if self.cfg.get("desktop_notifications", True):
                notify.desktop(title, body, "ok" if task.status == "done" else "crit", ICON)
            if self.cfg.get("sounds", True):
                notify.sound("ok" if task.status == "done" else "crit")
            self._say(f"{'✓' if task.status == 'done' else '✗'} {title}: {body}",
                      voice=bool(self.cfg.get("speak_alerts")))
            self.quiet_until = time.monotonic() + 10
        if self.panel and self.panel.get_visible():
            self.panel.refresh()
        return False

    # ---------- API para el panel ----------
    def save_cfg(self) -> None:
        cfg = bridge.load_config()
        cfg.update(self.cfg)
        bridge.save_config(cfg)

    def bridge_status(self) -> dict:
        st = bridge.status() if self.frame % 5 == 0 or not hasattr(self, "_bst") else self._bst
        self._bst = st
        return st

    def connect_claude(self, approvals: bool) -> str:
        self.save_cfg()
        bridge.install(approvals=approvals)
        self.cfg = {**CFG_DEFAULTS, **bridge.load_config()}
        self._bst = bridge.status()
        return ("Conectada. Las sesiones nuevas de Claude Code ya hablan con Clawd "
                "(reinicia las que estaban abiertas).")

    def disconnect_claude(self) -> str:
        bridge.uninstall()
        self.cfg = {**CFG_DEFAULTS, **bridge.load_config()}
        self._bst = bridge.status()
        return "Desconectada. Tu settings.json quedó como estaba."

    def run_demo(self) -> None:
        threading.Thread(target=bridge.demo, daemon=True).start()

    def open_panel(self, page: str | None = None) -> None:
        from clawd.panel import Panel
        if self.panel is None:
            self.panel = Panel(self)
        self.panel.show_all()
        if page:
            self.panel.show_page(page, focus=page == "agent")
        self.panel.refresh()
        self.panel.present()

    # ---------- sensores de fondo ----------
    def _watch(self) -> None:
        while True:
            # Un sensor que falla no debe matar al resto del bucle.
            for name, sensor in (("idle", idle_ms), ("audio", audio_playing)):
                try:
                    setattr(self, name, sensor())
                except Exception:  # noqa: BLE001
                    pass
            try:
                act = ACT.detect(self.hub)
                self.activity = act.to_dict() if act else None
                self.opencode = bool(act and act.agent == "opencode")
            except Exception:  # noqa: BLE001
                self.activity = None
            now = time.monotonic()
            if PROPS.exists() and now - getattr(self, "_mc_at", 0.0) > 60:
                try:
                    self.players = mc_players(); self._mc_at = now
                except Exception:  # noqa: BLE001
                    pass
            time.sleep(3)

    # ---------- dibujo ----------
    @staticmethod
    def _rounded(cr, x, y, w, h, r) -> None:
        cr.new_sub_path()
        cr.arc(x + w - r, y + r, r, -math.pi / 2, 0); cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
        cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi); cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
        cr.close_path()

    def _bubble_frame(self, cr, bx, by, bw, bh, border=PALE) -> None:
        # halo suave teal, sin borde gris
        cr.set_source_rgba(*TEAL, 0.22); self._rounded(cr, bx - 2, by - 2, bw + 4, bh + 4, 14); cr.fill()
        # cuerpo de la burbuja: tinta del Reino
        cr.set_source_rgba(*INK, 0.96); self._rounded(cr, bx, by, bw, bh, 12); cr.fill_preserve()
        cr.set_source_rgb(*border); cr.set_line_width(1.2); cr.stroke()
        # colita hacia el personaje
        cx = W / 2
        cr.move_to(cx - 10, by + bh); cr.line_to(cx + 2, by + bh + 17); cr.line_to(cx + 10, by + bh)
        cr.set_source_rgba(*INK, 0.96); cr.fill_preserve(); cr.set_source_rgb(*border); cr.stroke()

    def _draw_bubble(self, cr) -> None:
        self.buttons = []
        if self.hub.pending and self.mode != "thinking":
            self._draw_permission(cr, next(iter(self.hub.pending.values())))
            return
        text = self.full_text[: self.shown] if self.mode != "thinking" else "· · ·"
        cr.set_font_size(13)
        lines = wrap(text, 42)
        bw = min(W - 20, max(cr.text_extents(l).width for l in lines) + 26)
        bh = len(lines) * 17 + 16; bx = (W - bw) / 2; by = 8.0
        self._bubble_frame(cr, bx, by, bw, bh)
        y = by + 12
        for line in lines:
            cr.set_source_rgb(*IVORY); cr.move_to(bx + 13, y); cr.show_text(line); y += 17

    def _draw_permission(self, cr, p: dict) -> None:
        """Burbuja con botones: aprobar sin volver a la terminal."""
        col = RISK_RGB.get(p["risk"], ORANGE)
        bw, bx, by = W - 20, 10.0, 6.0
        cr.set_font_size(12.5)
        detail = wrap(p["detail"] or p["tool"], 44)[:2]
        bh = 30 + 16 * len(detail) + 18 + 34
        self._bubble_frame(cr, bx, by, bw, bh, col)
        cr.select_font_face("DejaVu Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_source_rgb(*IVORY); cr.move_to(bx + 12, by + 20)
        cr.show_text(short(f"{p['project']} pide permiso · {p['tool']}", 40))
        cr.select_font_face("DejaVu Sans Mono", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        cr.set_font_size(12); cr.set_source_rgb(*PALE)
        y = by + 38
        for line in detail:
            cr.move_to(bx + 12, y); cr.show_text(line); y += 16
        cr.select_font_face("DejaVu Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        cr.set_font_size(11); cr.set_source_rgb(*col); cr.move_to(bx + 12, y)
        left = max(0, int(p.get("deadline", 0) - time.time()))
        cr.show_text(short(f"riesgo {p['risk']}: {p['why']}", 40) + (f" · {left}s" if left else ""))
        y += 10
        specs = [("Permitir", "allow", ORANGE, True), ("Denegar", "deny", RISK_RGB["alto"], False),
                 ("Terminal", "terminal", (0.64, 0.62, 0.57), False)]
        if p.get("suggestions"):
            specs.insert(1, ("Siempre", "always", ORANGE, False))
        gap, x = 6, bx + 12
        width = (bw - 24 - gap * (len(specs) - 1)) / len(specs)
        for text, action, c, filled in specs:
            self._rounded(cr, x, y, width, 24, 8)
            if filled:
                cr.set_source_rgb(*c); cr.fill()
                cr.set_source_rgb(0.10, 0.10, 0.10)
            else:
                cr.set_source_rgb(*c); cr.set_line_width(1.2); cr.stroke()
                cr.set_source_rgb(*c)
            cr.set_font_size(12)
            ext = cr.text_extents(text)
            cr.move_to(x + (width - ext.width) / 2 - ext.x_bearing, y + 16); cr.show_text(text)
            self.buttons.append((x, y, width, 24, action))
            x += width + gap

    def _pose(self) -> str:
        mood = self.hub.mood()
        if mood == "alert":
            return "alert"
        if self.mode in ("thinking", "typing"):
            return "code"
        if mood == "sad":
            return "sad"
        if mood in ("code",) or any(t.status == "running" for t in self.queue.tasks):
            return "code"
        if mood == "happy":
            self.happy_until = max(self.happy_until, time.monotonic() + 0.2)
            return "happy"
        if mood == "worried":
            return "worried"
        if self.activity:
            return "work"
        if self.idle > SLEEP_AFTER_MS:
            return "sleep"
        if self.audio:
            return "music"
        return "idle"

    SPRITE_MAP = {
        "idle": (0, 3),
        "code": (3, 5, 0, 4),
        "work": (3, 5, 0, 4),
        "alert": (0, 3),
        "sad": (1, 2),
        "worried": (1, 4),
        "sleep": (2,),
        "music": (4, 0),
        "happy": (3, 0),
    }

    @staticmethod
    def _tint(surf, color) -> "cairo.ImageSurface":
        out = cairo.ImageSurface(cairo.FORMAT_ARGB32, surf.get_width(), surf.get_height())
        cr = cairo.Context(out)
        cr.set_source_surface(surf, 0, 0)
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_IN)
        cr.set_source_rgb(*color)
        cr.paint()
        return out

    def _load_sprites(self) -> None:
        """Carga los sprites reales recortados de las referencias de Hallownest."""
        self.sprites = {}
        for prefix, count in (("diosenos", 6), ("effort", 5), ("heart", 8)):
            for i in range(count):
                f = ASSETS / f"{prefix}_{i}.png"
                if f.exists():
                    try:
                        surf = cairo.ImageSurface.create_from_png(str(f))
                        self.sprites[f"{prefix}_{i}"] = surf
                        if prefix in ("effort", "heart"):
                            self.sprites[f"{prefix}_tint_{i}"] = self._tint(surf, PALE)
                    except Exception:  # noqa: BLE001
                        pass

    def _draw_sprite(self, cr, key: str, cx: float, bottom: float,
                     max_w: float, max_h: float, alpha: float = 1.0) -> None:
        surf = self.sprites.get(key)
        if surf is None:
            return
        sw, sh = surf.get_width(), surf.get_height()
        if not sw or not sh:
            return
        scale = min(max_w / sw, max_h / sh)
        dw, dh = sw * scale, sh * scale
        cr.save()
        cr.set_source_surface(surf, cx - dw / 2, bottom - dh)
        if alpha >= 0.999:
            cr.paint()
        else:
            cr.paint_with_alpha(alpha)
        cr.restore()

    def _draw_clawd(self, cr, oy: float) -> None:
        pose = self._pose()
        cx = W / 2
        # halo ambiental teal (más intenso cuando trabaja)
        strong = pose in ("code", "work")
        glow = cairo.RadialGradient(cx, oy + 145, 10, cx, oy + 145, 132)
        glow.add_color_stop_rgba(0, *TEAL, 0.28 if strong else 0.14)
        glow.add_color_stop_rgba(1, *TEAL, 0.0)
        cr.set_source(glow)
        cr.arc(cx, oy + 145, 132, 0, 2 * math.pi)
        cr.fill()
        # sombra del suelo
        cr.save()
        cr.set_source_rgba(*INK, 0.30)
        cr.translate(cx, oy + 232)
        cr.scale(1, 0.16)
        cr.arc(0, 0, 62, 0, 2 * math.pi)
        cr.fill()
        cr.restore()

        frames = self.SPRITE_MAP.get(pose, (0,))
        speed = 10 if strong else 42
        key = f"diosenos_{frames[(self.frame // speed) % len(frames)]}"
        bottom = oy + 228 + int(2 * math.sin(self.frame / 14)) - self.bounce
        self._draw_sprite(cr, key, cx, bottom, CHAR_MAX_W, CHAR_MAX_H)

        # Fases de esfuerzo (1, 3, 5, 15, 20) de "fases modo effort"
        # dentro del área visible (360 px de alto)
        if pose in ("code", "work", "alert"):
            phase = (self.frame // 18) % 5
            for i in range(5):
                self._draw_sprite(cr, f"effort_tint_{i}", 18 + i * 17, oy + 222,
                                  13, 18, alpha=0.95 if i == phase else 0.25)

        # Siluetas de corazones al recibir caricias o estar feliz
        if time.monotonic() < self.happy_until or pose == "happy":
            for i in range(2):
                drift = (self.frame // 2 + i * 28) % 68
                hk = f"heart_tint_{(self.frame // 30 + i * 3) % 8}"
                self._draw_sprite(cr, hk, cx + (30 if i else -30), oy + 104 - drift,
                                  24, 24, alpha=max(0.0, 1 - drift / 68))

        # Indicadores de estado en paleta marfil/pálida
        if pose == "alert":
            cr.set_source_rgb(*IVORY)
            cr.set_line_width(3)
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            cr.move_to(cx + 66, oy + 62); cr.line_to(cx + 66, oy + 82); cr.stroke()
            cr.arc(cx + 66, oy + 54, 2.5, 0, 2 * math.pi); cr.fill()
        elif pose == "sleep":
            cr.set_source_rgb(*PALE); cr.set_font_size(16)
            cr.move_to(cx + 58, oy + 62); cr.show_text("z" * (int(self.frame / 12) % 3 + 1))
        elif pose == "music":
            cr.set_source_rgb(*PALE); cr.set_font_size(15)
            cr.move_to(cx + 58, oy + 62); cr.show_text("♫")

    def _on_draw(self, _w, cr) -> bool:
        cr.set_source_rgba(0, 0, 0, 0); cr.set_operator(cairo.OPERATOR_SOURCE); cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        cr.select_font_face("DejaVu Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        self._draw_bubble(cr)
        cr.select_font_face("DejaVu Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        oy = 128 + int(2 * math.sin(self.frame / 12))
        self._draw_clawd(cr, oy)
        return False

    # ---------- animación ----------
    def _tick(self) -> bool:
        self.frame += 1
        if self.bounce > 0:
            self.bounce -= 1
        if self.mode == "typing" and self.shown < len(self.full_text):
            self.shown = min(len(self.full_text), self.shown + 2)
            if self.shown >= len(self.full_text):
                self.mode = "idle"
        if self.frame % random.randint(60, 120) == 0:
            self.blink_until = time.monotonic() + 0.14; GLib.timeout_add(140, self._unblink)
        self.area.queue_draw()
        return True

    def _unblink(self) -> bool:
        self.blink_until = 0.0
        return False

    # ---------- interacción ----------
    def _hit(self, x: float, y: float) -> str | None:
        for bx, by, bw, bh, action in self.buttons:
            if bx <= x <= bx + bw and by <= y <= by + bh:
                return action
        return None

    def _on_press(self, _w, event) -> None:
        if event.button == 3:
            self._menu(event)
            return
        if event.button != 1:
            return
        action = self._hit(event.x, event.y)
        if action and self.hub.pending:
            rid = next(iter(self.hub.pending))
            decision = {"allow": "allow", "always": "allow", "deny": "deny"}.get(action)
            self.decide(rid, decision, always=action == "always")
            if action == "terminal":
                self._say("Te lo dejo en la terminal.")
            return
        self.drag = (int(event.x_root), int(event.y_root))
        self.press = (int(event.x_root), int(event.y_root), time.monotonic())

    def _on_release(self, _w, event) -> None:
        if event.button != 1 or not self.drag:
            return
        self.drag = None
        if self.press:
            px, py, t0 = self.press
            moved = abs(int(event.x_root) - px) + abs(int(event.y_root) - py)
            self.press = None
            if moved < 6 and time.monotonic() - t0 < 0.5:
                self._react("¡Abriendo el Centro de mando!", 0.6)
                self.open_panel()
                return
        self._react("¡Gracias por llevarme!", 0.4)

    def _on_motion(self, _w, event) -> None:
        if self.drag:
            dx = int(event.x_root) - self.drag[0]; dy = int(event.y_root) - self.drag[1]
            x, y = self.get_position(); self.move(x + dx, y + dy)
            self.drag = (int(event.x_root), int(event.y_root))

    def _on_enter(self, _w, _e) -> None:
        if not self.drag and time.monotonic() > self.pet_cooldown and not self.hub.pending \
                and not self.headline_shown and time.monotonic() > self.quiet_until:
            self._react(random.choice(PET_PHRASES), 1.2)

    def _menu(self, event) -> None:
        menu = Gtk.Menu()
        items = [("Centro de mando", lambda: self.open_panel()),
                 ("Nueva tarea para Claude…", lambda: self.open_panel("agent")),
                 ("Sesiones de Claude Code", lambda: self.open_panel("sessions")),
                 ("Revisar con varios modelos…", lambda: self.open_panel("council")),
                 None,
                 ("Guardián", lambda: self.open_panel("guard")),
                 ("Extensiones: plugins, MCP y skills", lambda: self.open_panel("extensions")),
                 ("Modelos", lambda: self.open_panel("models")),
                 ("Desactivar Modo autónomo" if self.cfg.get("super_power") else "Activar Modo autónomo",
                  lambda: self._type(self._claude_command("super poder") or "", True)),
                 ("Tutorial", lambda: self.open_panel("tutorial")),
                 None,
                 ("Silenciar 1 hora" if time.monotonic() > self.muted_until else "Quitar silencio", self._toggle_mute),
                 ("Probar demo", self.run_demo),
                 None,
                 ("Salir", Gtk.main_quit)]
        for it in items:
            if it is None:
                menu.append(Gtk.SeparatorMenuItem()); continue
            mi = Gtk.MenuItem(label=it[0])
            mi.connect("activate", lambda _m, f=it[1]: f())
            menu.append(mi)
        menu.show_all()
        menu.popup_at_pointer(event)

    def _toggle_mute(self) -> None:
        if time.monotonic() > self.muted_until:
            self.muted_until = time.monotonic() + 3600
            self._say("Silencio por una hora. Sigo mirando.")
        else:
            self.muted_until = 0
            self._say("De vuelta.")

    def _react(self, text: str, seconds: float) -> None:
        self.pet_cooldown = time.monotonic() + seconds
        self.happy_until = time.monotonic() + seconds
        self.quiet_until = time.monotonic() + seconds + 4
        self.headline_shown = False
        self.full_text = text; self.shown = len(text); self.mode = "idle"; self.bounce = 12
        threading.Thread(target=_say_worker, args=(text,), daemon=True).start()

    def _type(self, text: str, voice: bool = False) -> None:
        self.full_text = text; self.shown = 0; self.mode = "typing"; self.bounce = 10
        if voice:
            threading.Thread(target=_say_worker, args=(text,), daemon=True).start()

    def _claude_command(self, text: str) -> str | None:
        """Preguntas rápidas sobre Claude Code, respondidas con datos reales."""
        t = text.lower().strip(" ?¿!¡.")
        if t in ("panel", "centro", "centro de mando", "dashboard"):
            self.open_panel(); return "Abriendo el Centro de mando."
        if t in ("demo", "prueba"):
            self.run_demo(); return "Simulo una sesión de Claude Code…"
        pages = {"modelos": "models", "cerebro": "models", "guardian": "guard", "guardián": "guard",
                 "extensiones": "extensions", "plugins": "extensions", "mcp": "extensions", "skills": "extensions",
                 "tutorial": "tutorial", "bienvenida": "welcome", "configurar": "welcome", "consejo": "council"}
        if t in pages:
            self.open_panel(pages[t]); return "Abriendo " + t + "."
        if t in ("super poder", "superpoder", "modo super poder", "super"):
            from clawd import onboarding
            on = not self.cfg.get("super_power")
            lines = onboarding.apply_super(self.cfg, on)
            self.save_cfg()
            return ("Modo autónomo activado. " if on else "") + " ".join(lines[:1]) + "."
        if t.startswith(("consejo:", "consejo ")) and len(t) > 9:
            q = text.split(":", 1)[1] if ":" in text else text[8:]
            self._council(q.strip())
            return "Convocando revisión por varios modelos… (en unos segundos te doy la síntesis)"
        if t in ("uso", "limite", "límite", "limites", "límites", "cuanto me queda", "cuánto me queda"):
            p = self.hub.usage.projection()
            five, week = p.get("five_hour"), p.get("seven_day")
            if not five:
                return "Aún no tengo datos de uso. Abre Claude Code con la statusline de Clawd conectada."
            msg = f"5 h: {five['used']:.0f}%, se reinicia {fmt_when(five['resets_at'], time.time())}."
            if five["hits_before_reset"]:
                msg += f" Ojo: al ritmo actual llegas al 100% {fmt_when(five['eta_full'], time.time())}."
            if week:
                msg += f" Semana: {week['used']:.0f}%."
            return msg
        if t in ("sesiones", "sesion", "sesión", "claude", "estado"):
            ss = list(self.hub.sessions.values())
            if not ss:
                return "No veo sesiones de Claude Code abiertas."
            parts = [f"{s.project} ({ {'thinking': 'pensando', 'tool': s.tool or 'trabajando', 'waiting': 'te espera', 'done': 'listo', 'error': 'error'}.get(s.state, 'en espera') })"
                     for s in ss[:4]]
            return f"{len(ss)} sesión(es): " + ", ".join(parts)
        return None

    def _council(self, question: str) -> None:
        from clawd import council

        def run():
            out = council.ask(question)
            if out.get("error"):
                msg = out["error"]
            else:
                sec = council.sections(out["synthesis"])
                n = sum(1 for m in out["members"] if m["answer"])
                msg = f"Revisión ({n} IA): " + short(sec["RESPUESTA"] or out["synthesis"], 330)
                if sec.get("CONFIANZA"):
                    msg += " · Confianza " + sec["CONFIANZA"].split()[0].lower().strip(".,")
            GLib.idle_add(self._type, msg, True)
        self.mode = "thinking"
        threading.Thread(target=run, daemon=True).start()

    def _default_folder(self) -> str:
        recent = sorted(self.hub.sessions.values(), key=lambda s: -s.last)
        if recent and recent[0].cwd and os.path.isdir(recent[0].cwd):
            return recent[0].cwd
        folder = self.cfg.get("default_project") or ""
        return folder if os.path.isdir(folder) else str(HOME)

    def _on_send(self, _entry) -> None:
        prompt = self.entry.get_text().strip()
        if not prompt:
            return
        self.entry.set_text("")
        self.quiet_until = time.monotonic() + 30
        self.headline_shown = False
        quick = self._claude_command(prompt)
        if quick is None:
            quick = local_command(prompt)
        if quick is not None:
            self.full_text = quick; self.shown = len(quick); self.mode = "idle"; self.bounce = 10
            return
        # Los agentes pueden tocar archivos: solo se usan con "!" explícito, nunca por palabras clave.
        if prompt.startswith("!"):
            order = prompt.lstrip("!").strip()
            if not order:
                return
            if self.queue.claude:
                folder = self._default_folder()
                task = Task(prompt=order, cwd=folder, mode=self.cfg.get("default_mode", "edit"),
                            budget=float(self.cfg.get("default_budget", 2.0)),
                            council=bool(self.cfg.get("council_tasks")))
                self.queue.add(task)
                self._say(f"Encargado a Claude Code en {os.path.basename(folder) or folder}. "
                          "Te aviso al terminar (clic en mí para ver el progreso).")
                return
            self.mode = "thinking"
            threading.Thread(target=lambda: GLib.idle_add(self._type, agent_ask(order), True), daemon=True).start()
            return
        self.mode = "thinking"
        self.history.append({"role": "user", "content": prompt})
        self.history = self.history[-12:]
        def _run():
            reply = brain_ask(prompt, self.history, self.cfg)
            self.history.append({"role": "assistant", "content": reply})
            GLib.idle_add(self._type, reply, True)
        threading.Thread(target=_run, daemon=True).start()

    def _sync(self) -> bool:
        if self.mode != "idle" or self.idle > 60000 or time.monotonic() < self.quiet_until or self.hub.sessions:
            return True
        if not DB.exists():
            return True
        try:
            con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
            row = con.execute(
                """select json_extract(p.data,'$.text') from part p join message m on p.message_id=m.id
                   where json_extract(p.data,'$.type')='text' and json_extract(m.data,'$.role')='assistant'
                   and length(coalesce(json_extract(p.data,'$.text'),''))>0
                   order by p.time_created desc limit 1""").fetchone()
            con.close()
        except Exception:  # noqa: BLE001
            return True
        text = row[0] if row else None
        if text and text != self.last_sync:
            self.last_sync = text
            self._type(clean(text))
        return True

    def shutdown(self) -> None:
        self._persist()
        if self.server:
            self.server.stop()
        self.orch.stop()
        self.queue.stop()


def _single_instance():
    """Evita dos Clawd a la vez (por ejemplo, autostart + servicio systemd)."""
    lock_path = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / f"clawd-{os.getuid()}.lock"
    handle = open(lock_path, "w")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("Clawd ya está abierta.")
        raise SystemExit(0)
    return handle


def _get_stores():
    """Devuelve (apps, perms, missions, orch) usando la instancia abierta si hay, o creando temporales."""
    if 'win' in globals() and win is not None:
        return win.apps, win.permissions, win.missions, win.orch
    return (agent_apps.AgentAppStore(), permissions.PermissionStore(),
            mission.MissionStore(), None)


def cmd_apps(args: list[str]) -> int:
    """Gestionar apps de agentes registradas."""
    apps, _, _, _ = _get_stores()
    if not args or args[0] == "list":
        for a in apps.list_all():
            inst = shutil.which(a.command) if a.command else bool(a.url)
            print(f"{a.name:20} | {a.app_type:8} | instalado={inst} | {'habilitada' if a.enabled else 'deshabilitada'}")
            for p in a.permissions:
                print(f"    · {p}")
        return 0
    if args[0] == "add" and len(args) >= 3:
        nombre, tipo = args[1], args[2]
        comando_o_url = args[3] if len(args) > 3 else ""
        perms = args[4:] if len(args) > 4 else []
        try:
            a = agent_apps.AgentApp(
                name=nombre, app_type=tipo,
                command=comando_o_url if tipo == "cli" else "",
                url=comando_o_url if tipo != "cli" else "",
                permissions=perms,
            )
            apps.add(a)
            print(f"App «{nombre}» registrada.")
        except ValueError as exc:
            print(f"Error: {exc}")
            return 2
        return 0
    print("Uso: clawd apps list | apps add <nombre> <cli|web|desktop> [comando_o_url] [permiso1 permiso2 …]")
    return 2


def cmd_mission(args: list[str]) -> int:
    """Crear, listar o cancelar misiones de agentes."""
    apps, perms, missions, orch = _get_stores()
    if not args or args[0] == "list":
        for m in missions.list_all():
            print(f"{m.id:10} | {m.state:10} | {m.app:20} | {m.title}")
        return 0
    if args[0] == "cancel" and len(args) > 1:
        if orch:
            m = orch.cancel_mission(args[1])
        else:
            m = missions.cancel(args[1])
        if m:
            print(f"Misión {args[1]} cancelada.")
        else:
            print(f"No se encontró la misión {args[1]}.")
            return 2
        return 0
    if args[0] == "create" or (args and not args[0].startswith("-")):
        # clawd mission <objetivo> --app <nombre> [--archivos <rutas>] [--presupuesto <usd>]
        objetivo = args[0]
        app_name = "Claude Code"
        files = []
        budget = None
        i = 1
        while i < len(args):
            if args[i] == "--app" and i + 1 < len(args):
                app_name = args[i + 1]; i += 2
            elif args[i] == "--archivos" and i + 1 < len(args):
                files = args[i + 1].split(","); i += 2
            elif args[i] == "--presupuesto" and i + 1 < len(args):
                try:
                    budget = float(args[i + 1])
                except ValueError:
                    print("Presupuesto inválido.")
                    return 2
                i += 2
            else:
                objetivo += " " + args[i]; i += 1
        try:
            if orch:
                m = orch.create_mission(
                    objective=objetivo.strip(), app=app_name, app_type="cli",
                    files=files, commands=[], budget_usd=budget,
                )
            else:
                m = mission.Mission(
                    objective=objetivo.strip(), app=app_name, app_type="cli",
                    files=files, commands=[], budget_usd=budget,
                )
                missions.add(m)
            print(f"Misión creada: {m.id} | {m.title} | estado={m.state}")
        except ValueError as exc:
            print(f"Error: {exc}")
            return 2
        return 0
    print("Uso: clawd mission list | mission cancel <id> | mission <objetivo> --app <nombre> [--archivos a,b] [--presupuesto N]")
    return 2


def cmd_permissions(args: list[str]) -> int:
    """Gestionar permisos tipo Android de las apps."""
    _, perms, _, _ = _get_stores()
    if not args or args[0] == "list":
        for p in perms.list_all():
            print(f"{p.app:20} | {p.permission:20} | {p.decision:10} | usado={p.count_used}")
        return 0
    if args[0] == "permit" and len(args) >= 4:
        app, permiso, decision = args[1], args[2], args[3]
        if decision not in ("siempre", "esta_vez", "denegar"):
            print("Decisión inválida. Usa: siempre | esta_vez | denegar")
            return 2
        perms.set(app, permiso, decision, reason="por CLI")
        print(f"Permiso «{permiso}» de «{app}» → {decision}")
        return 0
    print("Uso: clawd permissions list | permissions permit <app> <permiso> <siempre|esta_vez|denegar>")
    return 2


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] in ("--version", "-V", "version"):
        raise SystemExit(bridge.main(["--version"]))
    if len(sys.argv) > 1 and sys.argv[1] in ("-h", "--help", "help"):
        print(__doc__)
        print("Comandos: install, uninstall, status, demo, setup, models, recommend, key,")
        print("          council|consejo, ext, super, connect, disconnect, doctor,")
        print("          guard, hook, statusline, --version")
        print("          apps list|add, mission list|cancel|create, permissions list|permit")
        print("Sin argumentos abre la mascota; --panel abre el Centro de mando.")
        raise SystemExit(0)
    if len(sys.argv) > 1 and sys.argv[1] in ("hook", "statusline", "guard", "install", "uninstall", "status", "demo",
                                             "setup", "models", "recommend", "key", "council", "consejo", "ext",
                                             "super", "connect", "disconnect", "doctor"):
        raise SystemExit(bridge.main(sys.argv[1:]))   # atajo: claude-mascot.py install
    # ----- Comandos de orquestador de agentes (6.6.0) -----
    if len(sys.argv) > 1 and sys.argv[1] == "apps":
        raise SystemExit(cmd_apps(sys.argv[2:]))
    if len(sys.argv) > 1 and sys.argv[1] == "mission":
        raise SystemExit(cmd_mission(sys.argv[2:]))
    if len(sys.argv) > 1 and sys.argv[1] == "permissions":
        raise SystemExit(cmd_permissions(sys.argv[2:]))
    if "--panel" in sys.argv:
        from clawd import ipc
        if ipc.send({"kind": "open_panel"}, want_reply=True):
            raise SystemExit(0)      # ya estaba abierta: solo mostramos el panel
    _LOCK = _single_instance()
    win = Clawd()
    win.connect("destroy", Gtk.main_quit)
    win.show_all()
    if "--panel" in sys.argv:
        win.open_panel()
    elif not win.cfg.get("setup_done") or not win.cfg.get("tutorial_shown"):
        first = "welcome" if not win.cfg.get("setup_done") else "tutorial"      # primer arranque

        def _first_run():
            win.cfg["tutorial_shown"] = True
            win.save_cfg()
            win.open_panel(first)
            return False
        GLib.timeout_add(1500, _first_run)
    try:
        Gtk.main()
    finally:
        win.shutdown()
