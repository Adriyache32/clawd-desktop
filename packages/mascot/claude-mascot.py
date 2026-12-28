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
ORANGE = (0.851, 0.467, 0.341)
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

EYE_DARK = (0.14, 0.14, 0.13)
SCALE = 2.45
# Paleta del personaje y la burbuja (misma base que el panel y el instalador web).
INK = (0.075, 0.071, 0.063)
SURFACE = (0.106, 0.098, 0.086)
BORDER = (0.255, 0.231, 0.196)
TEXT = (0.941, 0.918, 0.863)
MUTED = (0.64, 0.60, 0.54)
ORANGE = (0.878, 0.478, 0.329)
ORANGE_DARK = (0.745, 0.384, 0.259)
ORANGE_LIGHT = (0.941, 0.62, 0.475)
EYE = (0.12, 0.105, 0.09)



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

PHRASES = ["¡Hola! Soy Clawd.", "¿En qué te ayudo?", "¿Programamos algo?", "Aquí estoy, mirando cómo trabajas."]
PET_PHRASES = ["¡Jeje!", "¡Eso hace cosquillas!", "¡Me moviste!", "¡Hola de nuevo!", "¡Qué lindo!"]
SLEEP_PHRASES = ["Zzz…", "Soñando con píxeles…", "Cinco minutos más…"]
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

        self.frame = 0; self.blink = False; self.bounce = 0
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
        provider.load_from_data(
            b"*,window,box{background-color:transparent;background-image:none;border:none;box-shadow:none;}"
            b"entry{background-color:#1b1916;border:1px solid #35302a;border-radius:13px;"
            b"padding:8px 12px;margin:0 16px 12px 16px;color:#efeae0;caret-color:#e07a54;"
            b"box-shadow:none;outline:none;}"
            b"entry:focus{border-color:#5a4a3d;}"
            b"entry selection{background-color:#e07a54;color:#131210;}")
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
    def _dispatch(self, msg: dict):
        """Corre en hilos del socket: todo cambio de estado se pasa al hilo de GTK."""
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
            return self.hub.snapshot()
        if kind == "open_panel":
            GLib.idle_add(lambda: (self.open_panel(msg.get("page")), False)[1])
            return {"ok": True}
        return {"ok": False, "error": "mensaje desconocido"}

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
        """Cada segundo: comenta lo que hace Claude si nadie más usa la burbuja."""
        if self.mode != "idle" or time.monotonic() < self.quiet_until or self.hub.pending:
            return True
        if not self.cfg.get("follow_claude", True):
            return True
        line = self.hub.headline()
        running = next((t for t in self.queue.tasks if t.status == "running"), None)
        if not line and running and running.log:
            line = f"Agente · {short(running.log[-1]['text'], 70)}"
        if not line and self.activity:
            line = ACT.bubble_line(self.activity)
        if line and line != self.full_text:
            self.full_text = line; self.shown = len(line); self.headline_shown = True
        elif not line and self.headline_shown:
            self.headline_shown = False
        if self.frame % 600 == 0:
            self.hub.prune()
        return True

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
        r = min(r, w / 2, h / 2)
        cr.new_sub_path()
        cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
        cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
        cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
        cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
        cr.close_path()

    @staticmethod
    def _ellipse(cr, cx, cy, rx, ry) -> None:
        cr.save()
        cr.translate(cx, cy)
        cr.scale(rx, ry)
        cr.arc(0, 0, 1, 0, 2 * math.pi)
        cr.restore()

    @staticmethod
    def _font(cr, size: float, bold: bool = False, mono: bool = False) -> None:
        family = "DejaVu Sans Mono" if mono else "Inter"
        cr.select_font_face(family, cairo.FONT_SLANT_NORMAL,
                            cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
        cr.set_font_size(size)

    def _bubble_frame(self, cr, bx, by, bw, bh, border=None) -> None:
        border = border or BORDER
        r = 14.0
        cx = W / 2
        cr.new_sub_path()
        cr.arc(bx + bw - r, by + r, r, -math.pi / 2, 0)
        cr.arc(bx + bw - r, by + bh - r, r, 0, math.pi / 2)
        cr.line_to(cx + 9, by + bh)
        cr.line_to(cx + 1, by + bh + 11)
        cr.line_to(cx - 9, by + bh)
        cr.arc(bx + r, by + bh - r, r, math.pi / 2, math.pi)
        cr.arc(bx + r, by + r, r, math.pi, 3 * math.pi / 2)
        cr.close_path()
        cr.set_source_rgba(*SURFACE, 0.97)
        cr.fill_preserve()
        cr.set_source_rgb(*border)
        cr.set_line_width(1.0)
        cr.stroke()

    def _draw_bubble(self, cr) -> None:
        self.buttons = []
        if self.hub.pending and self.mode != "thinking":
            self._draw_permission(cr, next(iter(self.hub.pending.values())))
            return
        text = self.full_text[: self.shown] if self.mode != "thinking" else "pensando"
        self._font(cr, 13.5)
        lines = wrap(text, 46)
        bw = min(W - 20, max(cr.text_extents(l).width for l in lines) + 32)
        bh = len(lines) * 18 + 18
        bx = (W - bw) / 2
        by = 8.0
        self._bubble_bottom = by + bh
        self._bubble_frame(cr, bx, by, bw, bh)
        y = by + 20
        cr.set_source_rgb(*TEXT)
        for line in lines:
            cr.move_to(bx + 16, y)
            cr.show_text(line)
            y += 18

    def _draw_permission(self, cr, p: dict) -> None:
        """Burbuja con botones: aprobar sin volver a la terminal."""
        col = RISK_RGB.get(p["risk"], ORANGE)
        bw, bx, by = W - 20, 10.0, 6.0
        self._font(cr, 11.5, mono=True)
        detail = wrap(p["detail"] or p["tool"], 46)[:2]
        bh = 34 + 15 * len(detail) + 18 + 34
        self._bubble_bottom = by + bh
        self._bubble_frame(cr, bx, by, bw, bh, col)
        self._font(cr, 12.5, bold=True)
        cr.set_source_rgb(*TEXT)
        cr.move_to(bx + 14, by + 22)
        cr.show_text(short(f"{p['project']} pide permiso", 38))
        self._font(cr, 11)
        cr.set_source_rgb(*MUTED)
        head_tool = short(p["tool"], 26)
        ext = cr.text_extents(head_tool)
        cr.move_to(bx + bw - 14 - ext.width, by + 22)
        cr.show_text(head_tool)
        self._font(cr, 11.5, mono=True)
        cr.set_source_rgb(0.90, 0.87, 0.82)
        y = by + 41
        for line in detail:
            cr.move_to(bx + 14, y)
            cr.show_text(line)
            y += 15
        self._font(cr, 10.5)
        cr.set_source_rgb(*col)
        cr.move_to(bx + 14, y + 3)
        left = max(0, int(p.get("deadline", 0) - time.time()))
        cr.show_text(short(f"riesgo {p['risk']}: {p['why']}", 47) + (f" · {left}s" if left else ""))
        y += 14
        specs = [("Permitir", "allow", ORANGE, True), ("Denegar", "deny", RISK_RGB["alto"], False),
                 ("Terminal", "terminal", MUTED, False)]
        if p.get("suggestions"):
            specs.insert(1, ("Siempre", "always", ORANGE, False))
        gap, x = 6, bx + 14
        width = (bw - 28 - gap * (len(specs) - 1)) / len(specs)
        for text, action, c, filled in specs:
            self._rounded(cr, x, y, width, 25, 7)
            if filled:
                cr.set_source_rgb(*c)
                cr.fill()
                cr.set_source_rgb(*INK)
            else:
                cr.set_source_rgb(*c)
                cr.set_line_width(1.0)
                cr.stroke()
                cr.set_source_rgb(*c)
            self._font(cr, 11.5, bold=filled)
            ext = cr.text_extents(text)
            cr.move_to(x + (width - ext.width) / 2 - ext.x_bearing, y + 16.5)
            cr.show_text(text)
            self.buttons.append((x, y, width, 25, action))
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
        if mood == "worried":
            return "worried"
        if self.activity:
            return "work"
        if self.idle > SLEEP_AFTER_MS:
            return "sleep"
        if self.audio:
            return "music"
        return "idle"

    @staticmethod
    def _eye_arc(cr, cx: float, cy: float, rx: float, happy: bool) -> None:
        cr.new_sub_path()
        if happy:
            cr.arc(cx, cy + 2, rx, math.pi, 2 * math.pi)
        else:
            cr.arc(cx, cy - 2, rx, 0, math.pi)
        cr.set_source_rgb(*EYE)
        cr.set_line_width(2.2)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.stroke()

    def _draw_clawd(self, cr, oy: float) -> None:
        pose = self._pose()
        sitting = pose in ("code", "work")
        if pose == "alert" and self.frame % 26 == 0:
            self.bounce = 10
        step = 1 if (self.frame // 8) % 2 == 0 else -1
        bob = int(3 * math.sin(self.frame / 9))
        breath = 0.6 * math.sin(self.frame / 11)
        ox = (W - 100 * SCALE) / 2

        cr.save()
        cr.translate(ox, oy + bob)
        cr.scale(SCALE, SCALE)

        # sombra
        cr.set_source_rgba(0, 0, 0, 0.28)
        self._ellipse(cr, 50, 90.5, 33, 4.2)
        cr.fill()

        # orejas / antenas redondeadas
        for ex, rot in ((23, -0.28), (77, 0.28)):
            cr.save()
            cr.translate(ex, 13)
            cr.rotate(rot)
            self._rounded(cr, -5.5, -13, 11, 20, 5.5)
            cr.set_source_rgb(*ORANGE_DARK)
            cr.fill()
            self._ellipse(cr, 0, -5, 2.6, 5.5)
            cr.set_source_rgba(*ORANGE_LIGHT, 0.55)
            cr.fill()
            cr.restore()

        # patas
        legs = (22, 38, 54, 70) if not sitting else (21, 38, 55, 71)
        for i, lx in enumerate(legs):
            dy = 0
            if pose in ("idle", "worried") and not sitting:
                dy = step * (1.4 if i % 2 == 0 else -1.4)
            top = 62 if not sitting else 68
            self._rounded(cr, lx - 5, top + dy, 11, 22, 5.5)
            cr.set_source_rgb(*ORANGE_DARK)
            cr.fill()
            self._ellipse(cr, lx, top + dy + 19.5, 3.4, 1.4)
            cr.set_source_rgba(*ORANGE_LIGHT, 0.35)
            cr.fill()

        # brazos normales (detrás del cuerpo)
        if not sitting and pose != "alert":
            wave = 0.8 * math.sin(self.frame / 12)
            for side in (-1, 1):
                sx = 17 if side < 0 else 83
                hx = 7 if side < 0 else 93
                hy = 53 + wave * side
                cr.set_source_rgb(*ORANGE_DARK)
                cr.set_line_width(8.5)
                cr.set_line_cap(cairo.LINE_CAP_ROUND)
                cr.move_to(sx, 43)
                cr.line_to(hx, hy)
                cr.stroke()
                cr.set_source_rgb(*ORANGE)
                self._ellipse(cr, hx, hy, 5.6, 5.6)
                cr.fill()

        # cuerpo
        body = lambda: self._rounded(cr, 13, 11, 74, 64 + breath * 0.4, 29)
        body()
        cr.set_source_rgb(*ORANGE)
        cr.fill_preserve()
        cr.save()
        cr.clip()
        cr.set_source_rgba(*ORANGE_DARK, 0.28)
        cr.rectangle(13, 59, 74, 20)
        cr.fill()
        self._ellipse(cr, 38, 27, 22, 11)
        cr.set_source_rgba(*ORANGE_LIGHT, 0.36)
        cr.fill()
        self._ellipse(cr, 50, 60, 21, 12)
        cr.set_source_rgba(*ORANGE_LIGHT, 0.30)
        cr.fill()
        cr.restore()
        cr.set_source_rgba(*ORANGE_DARK, 0.45)
        cr.set_line_width(0.7)
        body()
        cr.stroke()

        # mejillas
        for bx in (22.5, 77.5):
            self._ellipse(cr, bx, 49.5, 4.8, 2.6)
            cr.set_source_rgba(0.98, 0.58, 0.45, 0.42)
            cr.fill()

        # ojos
        if pose in ("sleep", "happy"):
            for cx in (36.5, 63.5):
                self._eye_arc(cr, cx, 38, 5.8, happy=pose == "happy")
        elif self.blink:
            cr.set_source_rgb(*EYE)
            cr.set_line_width(2.4)
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            for cx in (36.5, 63.5):
                cr.move_to(cx - 5.6, 38)
                cr.line_to(cx + 5.6, 38)
                cr.stroke()
        else:
            big = 0.8 if pose == "alert" else 0.0
            for cx in (36.5, 63.5):
                self._ellipse(cr, cx, 38, 7.2 + big, 9.2 + big)
                cr.set_source_rgb(*EYE)
                cr.fill()
                cr.set_source_rgb(1, 1, 1)
                self._ellipse(cr, cx - 2.4, 34.4, 2.3, 2.7)
                cr.fill()
                self._ellipse(cr, cx + 2.2, 41.2, 1.0, 1.2)
                cr.set_source_rgba(1, 1, 1, 0.7)
                cr.fill()

        # cejas
        cr.set_source_rgb(*EYE)
        cr.set_line_width(1.7)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        if pose == "alert":
            cr.move_to(29, 25.5); cr.line_to(42, 24); cr.stroke()
            cr.move_to(58, 24); cr.line_to(71, 25.5); cr.stroke()
        elif pose in ("worried", "sad"):
            cr.move_to(29, 26.5); cr.line_to(42, 28.5); cr.stroke()
            cr.move_to(58, 28.5); cr.line_to(71, 26.5); cr.stroke()
        elif pose == "code" or pose == "work":
            cr.set_source_rgba(*EYE, 0.55)
            cr.move_to(30, 27.5); cr.line_to(42, 27.5); cr.stroke()
            cr.move_to(58, 27.5); cr.line_to(70, 27.5); cr.stroke()

        # boca
        cr.set_source_rgb(*EYE)
        cr.set_line_width(1.8)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        if pose == "happy":
            self._ellipse(cr, 50, 55, 5.2, 4.0)
            cr.set_source_rgb(*EYE); cr.fill()
            self._ellipse(cr, 50, 57.6, 3.1, 1.4)
            cr.set_source_rgb(*ORANGE_LIGHT); cr.fill()
        elif pose in ("sad", "worried"):
            cr.new_sub_path()
            cr.arc(50, 58.5, 4.8, math.pi * 1.15, math.pi * 1.85)
            cr.stroke()
        elif pose == "alert":
            self._ellipse(cr, 50, 54.5, 3.0, 3.8)
            cr.fill()
        elif pose in ("code", "work"):
            cr.move_to(47, 54.5); cr.line_to(53, 54.5); cr.stroke()
        elif pose == "sleep":
            cr.new_sub_path()
            cr.arc(50, 53.5, 2.8, 0.2 * math.pi, 0.8 * math.pi)
            cr.stroke()
        else:
            cr.new_sub_path()
            cr.arc(50, 51.5, 4.8, 0.18 * math.pi, 0.82 * math.pi)
            cr.stroke()

        # portátil para programar o trabajar
        if sitting:
            self._rounded(cr, 24, 70, 52, 8, 3)
            cr.set_source_rgb(0.20, 0.23, 0.27)
            cr.fill()
            self._rounded(cr, 29, 44, 42, 28, 3.5)
            cr.set_source_rgb(0.12, 0.14, 0.17)
            cr.fill_preserve()
            cr.set_source_rgb(0.30, 0.34, 0.40)
            cr.set_line_width(0.9)
            cr.stroke()
            self._rounded(cr, 31.5, 46.5, 37, 23, 2.5)
            cr.set_source_rgb(0.18, 0.21, 0.25)
            cr.fill()
            cols = (ORANGE, (0.56, 0.73, 0.88), (0.62, 0.80, 0.67), (0.85, 0.80, 0.62))
            widths = (14, 22, 11, 18, 9)
            for i in range(5):
                yy = 50 + i * 4
                if i == 4:
                    ln = 10
                else:
                    ln = widths[(i + self.frame // 8) % len(widths)]
                self._rounded(cr, 35, yy, ln, 1.8, 0.9)
                cr.set_source_rgb(*cols[i % len(cols)])
                cr.fill()
            if (self.frame // 14) % 2 == 0:
                self._rounded(cr, 35 + 12.5, 66, 1.6, 2.0, 0.4)
                cr.set_source_rgb(*TEXT)
                cr.fill()
            # manos tecleando sobre el portátil
            tap = 0.8 * math.sin(self.frame / 3)
            for side in (-1, 1):
                sx = 18 if side < 0 else 82
                hx = 33 if side < 0 else 67
                hy = 73 + tap * side
                cr.set_source_rgb(*ORANGE_DARK)
                cr.set_line_width(8.0)
                cr.set_line_cap(cairo.LINE_CAP_ROUND)
                cr.move_to(sx, 45)
                cr.line_to(hx, hy)
                cr.stroke()
                cr.set_source_rgb(*ORANGE)
                self._ellipse(cr, hx, hy, 5.2, 5.2)
                cr.fill()

        # brazos levantados en alerta
        if pose == "alert":
            wave = int(2 * math.sin(self.frame / 3))
            for side in (-1, 1):
                sx = 17 if side < 0 else 83
                hx = 5 if side < 0 else 95
                hy = 20 + wave * side
                cr.set_source_rgb(*ORANGE_DARK)
                cr.set_line_width(8.5)
                cr.set_line_cap(cairo.LINE_CAP_ROUND)
                cr.move_to(sx, 40)
                cr.line_to(hx, hy)
                cr.stroke()
                cr.set_source_rgb(*ORANGE)
                self._ellipse(cr, hx, hy, 5.8, 5.8)
                cr.fill()
            if (self.frame // 6) % 2 == 0:
                cr.set_source_rgb(*ORANGE)
                self._ellipse(cr, 86, 13, 6.2, 6.2)
                cr.fill()
                self._font(cr, 8, bold=True)
                cr.set_source_rgb(*INK)
                cr.move_to(84.6, 16)
                cr.show_text("!")

        # auriculares
        if pose == "music":
            cr.set_source_rgb(0.22, 0.24, 0.28)
            cr.set_line_width(4.4)
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            cr.new_sub_path()
            cr.arc(50, 42, 39, math.pi, 2 * math.pi)
            cr.stroke()
            for hx in (2, 87):
                self._rounded(cr, hx, 30, 11, 21, 5)
                cr.set_source_rgb(0.58, 0.76, 0.72)
                cr.fill()
                self._rounded(cr, hx + 3.5, 34, 4, 13, 2)
                cr.set_source_rgb(0.40, 0.58, 0.55)
                cr.fill()

        # gota de sudor
        if pose == "worried":
            cr.set_source_rgb(0.56, 0.74, 0.90)
            cr.new_sub_path()
            cr.move_to(80, 20)
            cr.curve_to(84, 26, 85, 29, 80, 29.5)
            cr.curve_to(75, 29, 76, 26, 80, 20)
            cr.fill()

        # zzz
        if pose == "sleep":
            self._font(cr, 6.2, bold=True)
            zz = int(self.frame / 14) % 3 + 1
            cr.set_source_rgba(*ORANGE_LIGHT, 0.9)
            for i in range(zz):
                cr.move_to(77 + i * 5, 18 - i * 7)
                cr.show_text("z")
            self._font(cr, 4.4, bold=True)
            cr.move_to(74, 27)
            cr.show_text("z")

        cr.restore()

    def _on_draw(self, _w, cr) -> bool:
        cr.set_source_rgba(0, 0, 0, 0)
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        self._font(cr, 13.5)
        self._draw_bubble(cr)
        oy = 94 - self.bounce + max(0, min(20, int(getattr(self, "_bubble_bottom", 60)) - 60))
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
            self.blink = True; GLib.timeout_add(140, self._unblink)
        self.area.queue_draw()
        return True

    def _unblink(self) -> bool:
        self.blink = False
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


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] in ("--version", "-V", "version"):
        raise SystemExit(bridge.main(["--version"]))
    if len(sys.argv) > 1 and sys.argv[1] in ("-h", "--help", "help"):
        print(__doc__)
        print("Comandos: install, uninstall, status, demo, setup, models, recommend, key,")
        print("          council|consejo, ext, super, connect, disconnect, doctor,")
        print("          guard, hook, statusline, --version")
        print("Sin argumentos abre la mascota; --panel abre el Centro de mando.")
        raise SystemExit(0)
    if len(sys.argv) > 1 and sys.argv[1] in ("hook", "statusline", "guard", "install", "uninstall", "status", "demo",
                                             "setup", "models", "recommend", "key", "council", "consejo", "ext",
                                             "super", "connect", "disconnect", "doctor"):
        raise SystemExit(bridge.main(sys.argv[1:]))   # atajo: claude-mascot.py install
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
