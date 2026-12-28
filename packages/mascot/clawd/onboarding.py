"""Configuración en un clic: detecta tu equipo y deja Clawd listo sin preguntas.

`detect()` mira qué hay (Claude Code, Ollama, claves en variables de entorno,
RAM, Node, git) y `autosetup()` aplica valores seguros por defecto:

- conecta Claude Code (hooks, statusline y aprobaciones desde la burbuja);
- activa el Guardián en modo vigilante;
- elige el mejor modelo disponible para el chat y la revisión por varios modelos;
- instala las skills de Clawd (en español);
- opcional: el paquete de plugins Esencial (necesita internet).

Nada de esto es irreversible: `clawd uninstall` deja Claude Code como estaba.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import time

from . import extensions as X
from . import providers as P

TUTORIAL = [
    ("meet", "Conoce a Clawd", "Clic sobre Clawd abre este panel; clic derecho, el menú. Arrástrala a donde quieras.",
     "Ver demo", "demo"),
    ("permission", "Aprueba sin volver a la terminal",
     "Cuando Claude pida permiso, Clawd levanta los brazos y te muestra Permitir / Siempre / Denegar con el riesgo.",
     "Simular un permiso", "demo"),
    ("limits", "Nunca más un límite por sorpresa",
     "En Resumen ves el límite de 5 horas y el semanal, y a qué hora llegarías al 100% al ritmo actual.",
     "Ir a Resumen", "page:overview"),
    ("guard", "El Guardián te cuida",
     "Bloquea lo catastrófico (rm -rf ~, mkfs...) y te pregunta por lo riesgoso aunque Claude esté en modo automático.",
     "Ver Guardián", "page:guard"),
    ("agent", "Delega una tarea",
     "En Agente escribes qué hacer: Claude trabaja en segundo plano, en una rama aparte y con tope de gasto.",
     "Crear tarea", "page:agent"),
    ("council", "Pide una segunda opinión",
     "La revisión por varios modelos hace que varias IA opinen por separado y una síntesis reúna: ideal para decisiones de diseño.",
     "Abrir revisión por varios modelos", "page:council"),
    ("extensions", "Amplía a Claude con extensiones",
     "Instala plugins, servidores MCP y skills con un clic. El paquete Esencial es un buen comienzo.",
     "Ver Extensiones", "page:extensions"),
    ("models", "Elige el modelo de Clawd",
     "Clawd usa Ollama si lo tienes, o modelos gratis en la nube. Pega una clave gratis para respuestas mucho mejores.",
     "Ver Modelos", "page:models"),
]


def _version(cmd: list[str]) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=10).stdout.strip().splitlines()[0][:60]
    except (OSError, subprocess.TimeoutExpired, IndexError):
        return ""


def detect() -> dict:
    claude = X.claude_exe()
    keys = [pid for pid in P.PROVIDERS if pid not in ("ollama", "claude", "pollinations") and P.key_for(pid)]
    models = P.ollama_models()
    pick, why = P.ollama_pick()
    return {
        "claude": claude, "claude_version": _version([claude, "--version"]) if claude else "",
        "ollama": bool(shutil.which("ollama")), "ollama_running": bool(models) or _ollama_up(), "ollama_models": models,
        "ollama_pick": pick, "ollama_pick_why": why,
        "ram_gb": round(P.total_ram_gb(), 1), "keys": keys,
        "npx": bool(shutil.which("npx")), "uvx": bool(shutil.which("uvx")), "git": bool(shutil.which("git")),
        "notify": bool(shutil.which("notify-send")),
        "session": os.environ.get("XDG_SESSION_TYPE", ""), "desktop": os.environ.get("XDG_CURRENT_DESKTOP", ""),
    }


def _ollama_up() -> bool:
    import urllib.request
    try:
        urllib.request.urlopen(f"{P.OLLAMA}/api/version", timeout=1.5)
        return True
    except Exception:  # noqa: BLE001
        return False


def checklist(d: dict) -> list[tuple[bool, str, str]]:
    """(ok, título, detalle) para la pantalla de bienvenida."""
    brains = len(d["keys"]) + (1 if d["ollama_models"] else 0)
    return [
        (bool(d["claude"]), "Claude Code", (d["claude_version"] or "Instalado") if d["claude"] else
         "No lo encontré: instálalo para usar sesiones, permisos y agente (https://claude.com/claude-code)."),
        (bool(d["ollama_models"]), "Modelo local (Ollama)",
         f"{len(d['ollama_models'])} modelo(s) instalado(s)" if d["ollama_models"] else
         f"Opcional. Para tu RAM ({d['ram_gb']:g} GB) te recomiendo {d['ollama_pick']}: {d['ollama_pick_why']}."),
        (brains > 0, "Modelos gratis en la nube",
         ("Claves detectadas: " + ", ".join(P.PROVIDERS[k].name for k in d["keys"])) if d["keys"] else
         "Sin claves aún: Clawd usará Pollinations (sin cuenta). Con una clave gratis de Google o Groq mejora mucho."),
        (d["npx"] or d["uvx"], "Node / uv para servidores MCP",
         "Listo" if (d["npx"] and d["uvx"]) else "Algunos MCP necesitan Node.js (npx) o uv (uvx)."),
        (d["git"], "git", "Para que el agente trabaje en ramas aparte."),
        (d["notify"], "Notificaciones del escritorio", "notify-send listo" if d["notify"] else "Instala libnotify-bin para avisos del sistema."),
    ]


def choose_brain(prefer_local: bool = True) -> dict | None:
    recs = P.recommend(prefer_local=prefer_local)
    return {"provider": recs[0]["provider"], "model": recs[0]["model"]} if recs else None


def autosetup(cfg: dict, plugins: bool = False, progress=None) -> list[tuple[bool, str]]:
    """Aplica la configuración recomendada. Devuelve [(ok, qué se hizo)]."""
    from . import bridge     # import tardío: bridge ajusta sys.path
    say = progress or (lambda _m: None)
    steps: list[tuple[bool, str]] = []
    d = detect()
    if d["claude"]:
        say("Conectando Claude Code…")
        try:
            bridge.install(approvals=True)
            steps.append((True, "Claude Code conectado: avisos, statusline y aprobaciones desde la burbuja"))
        except SystemExit as exc:
            steps.append((False, f"No pude conectar Claude Code: {exc}"))
        cfg["approvals"] = True
    else:
        steps.append((False, "Claude Code no está instalado; lo conecto cuando lo instales (clawd install)"))
    cfg.setdefault("guard_level", "vigilante")
    steps.append((True, "Guardián en modo vigilante"))
    say("Eligiendo el modelo…")
    brain = choose_brain(cfg.get("prefer_local", True))
    if brain:
        cfg["brain"] = brain
        steps.append((True, f"Modelo de Clawd: {P.label(brain)}"))
    else:
        steps.append((False, "No encontré modelos; agrega una clave gratis en Modelos"))
    say("Instalando skills…")
    res = X.install_all_skills()
    okn = sum(1 for _n, ok, _m in res if ok)
    steps.append((okn > 0, f"{okn} skills de Clawd instaladas en Claude Code"))
    if plugins and d["claude"]:
        say("Instalando el paquete Esencial de plugins…")
        out = X.install_pack("esencial", progress=lambda n: say(f"Instalando {n}…"))
        good = [n for n, ok, _m in out if ok]
        steps.append((len(good) == len(out), f"Plugins: {', '.join(good) or 'ninguno'}"))
    cfg["setup_done"] = time.time()
    return steps


def apply_super(cfg: dict, on: bool) -> list[str]:
    """Modo autónomo: menos interrupciones, más ayuda. Todo reversible."""
    cfg["super_power"] = on
    if on:
        cfg["_before_super"] = {k: cfg.get(k) for k in ("default_mode", "council_tasks", "guard_level")}
        cfg["default_mode"] = "auto"
        cfg["council_tasks"] = True
        if cfg.get("guard_level", "off") == "off":
            cfg["guard_level"] = "vigilante"
        return ["Aprueba solo lo seguro: lecturas, tests y ediciones dentro del proyecto",
                "El Guardián sigue bloqueando lo peligroso",
                "Tareas del agente en modo automático, con plan y revisión por varios modelos"]
    before = cfg.pop("_before_super", None) or {}
    for k, v in before.items():
        if v is None:
            cfg.pop(k, None)
        else:
            cfg[k] = v
    return ["Modo autónomo apagado: Claude vuelve a preguntarte como antes"]
