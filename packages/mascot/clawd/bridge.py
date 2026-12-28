#!/usr/bin/env python3
"""clawd-bridge: une Claude Code con Clawd.

Uso:
  clawd-bridge hook             # lo llama Claude Code en cada hook (JSON por stdin)
  clawd-bridge guard            # Guardián: hook PreToolUse síncrono (bloquea / pregunta / aprueba)
  clawd-bridge statusline       # statusline de Claude Code (JSON por stdin)
  clawd-bridge install [--approvals] [--no-statusline]
  clawd-bridge uninstall
  clawd-bridge status
  clawd-bridge demo             # envía eventos de ejemplo a la mascota
  clawd-bridge setup [--auto] [--plugins]   # detecta tu equipo y deja todo listo
  clawd-bridge models           # modelos recomendados (locales y gratis en la nube)
  clawd-bridge models --coder [--download]  # modelo local para programar
  clawd-bridge key <proveedor> <clave>      # guarda una clave gratis (0600)
  clawd-bridge council "<pregunta>"         # varias IA opinan y una sintetiza
  clawd-bridge ext list [agente]  # plugins, MCP y skills por agente
  clawd-bridge ext add|rm mcp|skill <nombre> [agente]
  clawd-bridge ext pack <esencial|equipo|seguridad|web|super>
  clawd-bridge super on|off     # modo autónomo
  clawd-bridge connect [agente] [--dry-run]   # conecta Claude Code, OpenCode o Codex
  clawd-bridge disconnect [agente]
  clawd-bridge doctor           # qué agente está instalado y conectado

Reglas de oro: es rápido, solo usa la biblioteca estándar y NUNCA rompe Claude
Code. Si la mascota no está abierta, los eventos se descartan en silencio y la
terminal funciona como siempre.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))

from clawd import ipc  # noqa: E402

CONFIG = Path(os.environ.get("CLAWD_CONFIG", Path.home() / ".config" / "clawd" / "config.json"))
MARKER = re.compile(r"clawd[/\\]bridge\.py|clawd-bridge")

# Eventos que escucha Clawd. Ninguno bloquea a Claude ("async": true) salvo
# PermissionRequest, que solo se instala si activas las aprobaciones.
EVENTS = [
    "SessionStart", "UserPromptSubmit", "PreToolUse", "PostToolUse", "PostToolUseFailure",
    "Notification", "Stop", "StopFailure", "SubagentStart", "SubagentStop",
    "PreCompact", "PostCompact", "SessionEnd",
]
# Eventos que solo existen en versiones recientes: (evento, versión mínima).
# En versiones anteriores Claude los ignora, pero /doctor los marca como inválidos.
NEWER_EVENTS = [("Interrupt", (2, 1, 335))]


def claude_version() -> tuple | None:
    exe = os.environ.get("CLAWD_CLAUDE") or shutil.which("claude")
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", out)
    return tuple(int(x) for x in m.groups()) if m else None


def events_for(version: tuple | None) -> list:
    return EVENTS + [ev for ev, need in NEWER_EVENTS if version and version >= need]


# --------------------------------------------------------------------------- config

def load_config() -> dict:
    try:
        return json.loads(CONFIG.read_text())
    except (OSError, ValueError):
        return {}


def save_config(cfg: dict) -> None:
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, indent=2, ensure_ascii=False))
    os.chmod(tmp, 0o600)
    tmp.replace(CONFIG)


def claude_settings_path() -> Path:
    base = os.environ.get("CLAUDE_CONFIG_DIR") or str(Path.home() / ".claude")
    return Path(base) / "settings.json"


def bridge_command(sub: str) -> str:
    return f"{shlex.quote(sys.executable or 'python3')} {shlex.quote(str(Path(__file__).resolve()))} {sub}"


# --------------------------------------------------------------------------- hook

def _read_stdin() -> dict:
    try:
        raw = sys.stdin.read()
        data = json.loads(raw) if raw.strip() else {}
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def cmd_hook() -> int:
    data = _read_stdin()
    event = data.get("hook_event_name", "")
    if event == "PermissionRequest":
        cfg = load_config()
        if not cfg.get("approvals"):
            return 0
        wait = float(cfg.get("approval_wait", 40))
        reply = ipc.send({"kind": "permission", "id": uuid.uuid4().hex[:12], "wait": wait, "data": data},
                         want_reply=True, timeout=wait + 3)
        out = permission_output(reply, data)
        if out:
            sys.stdout.write(json.dumps(out))
        return 0
    # Recortamos campos enormes para que el socket vaya liviano.
    for key in ("tool_response",):
        data.pop(key, None)
    if isinstance(data.get("last_assistant_message"), str):
        data["last_assistant_message"] = data["last_assistant_message"][:2000]
    ipc.send({"kind": "hook", "data": data})
    return 0


def cmd_guard() -> int:
    """Hook PreToolUse síncrono. Lee el nivel en cada llamada: cambiarlo no exige reinstalar."""
    from clawd import guard
    data = _read_stdin()
    cfg = load_config()
    decision, reason = guard.evaluate(data.get("tool_name", ""), data.get("tool_input"), data.get("cwd"),
                                      level=cfg.get("guard_level", guard.DEFAULT_LEVEL),
                                      super_power=bool(cfg.get("super_power")),
                                      extra_block=cfg.get("guard_block") or [])
    out = guard.hook_output(decision, reason)
    if out:
        sys.stdout.write(json.dumps(out))
        ipc.send({"kind": "guard", "data": {"decision": decision, "reason": reason, "tool": data.get("tool_name", ""),
                                            "input": data.get("tool_input"), "session_id": data.get("session_id"),
                                            "cwd": data.get("cwd")}}, timeout=0.3)
    return 0


def permission_output(reply: dict | None, data: dict) -> dict | None:
    """Traduce la respuesta de la burbuja al formato oficial de PermissionRequest.

    Sin respuesta (Clawd cerrada o el usuario no tocó nada) devolvemos None:
    Claude Code muestra el diálogo normal en la terminal.
    """
    if not reply or reply.get("decision") not in ("allow", "deny"):
        return None
    decision: dict = {"behavior": reply["decision"]}
    if reply["decision"] == "allow" and reply.get("always"):
        sugg = data.get("permission_suggestions") or []
        if sugg:
            decision["updatedPermissions"] = [sugg[0]]
    if reply["decision"] == "deny":
        decision["message"] = reply.get("message") or "El usuario lo denegó desde Clawd."
    return {"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": decision}}


# --------------------------------------------------------------------------- statusline

ORANGE, DIM, RESET, RED, YELLOW, GREEN = "\033[38;2;217;119;87m", "\033[2m", "\033[0m", "\033[31m", "\033[33m", "\033[32m"


def _bar(pct: float, width: int = 8) -> str:
    filled = max(0, min(width, round(pct / 100 * width)))
    return "█" * filled + "░" * (width - filled)


def _tint(pct: float) -> str:
    return RED if pct >= 90 else YELLOW if pct >= 70 else GREEN


def render_statusline(data: dict, color: bool = True) -> str:
    c = (lambda code: code) if color else (lambda code: "")
    parts = [f"{c(ORANGE)}✻ Clawd{c(RESET)}"]
    model = (data.get("model") or {}).get("display_name")
    if model:
        parts.append(model)
    cw = data.get("context_window") or {}
    if cw.get("used_percentage") is not None:
        p = float(cw["used_percentage"])
        parts.append(f"ctx {c(_tint(p))}{_bar(p)}{c(RESET)} {p:.0f}%")
    rl = data.get("rate_limits") or {}
    five = rl.get("five_hour") or {}
    if five.get("used_percentage") is not None:
        p = float(five["used_percentage"])
        reset = five.get("resets_at")
        when = time.strftime("%H:%M", time.localtime(float(reset))) if reset else ""
        parts.append(f"5h {c(_tint(p))}{p:.0f}%{c(RESET)}" + (f" {c(DIM)}↻{when}{c(RESET)}" if when else ""))
    week = rl.get("seven_day") or {}
    if week.get("used_percentage") is not None:
        p = float(week["used_percentage"])
        parts.append(f"sem {c(_tint(p))}{p:.0f}%{c(RESET)}")
    cost = data.get("cost") or {}
    if cost.get("total_cost_usd") is not None:
        parts.append(f"US${float(cost['total_cost_usd']):.2f}")
    add, rem = cost.get("total_lines_added"), cost.get("total_lines_removed")
    if add is not None or rem is not None:
        parts.append(f"{c(GREEN)}+{add or 0}{c(RESET)} {c(RED)}−{rem or 0}{c(RESET)}")
    return f" {c(DIM)}·{c(RESET)} ".join(parts)


def cmd_statusline() -> int:
    raw = sys.stdin.read()
    try:
        data = json.loads(raw) if raw.strip() else {}
    except ValueError:
        data = {}
    if isinstance(data, dict) and data:
        ipc.send({"kind": "status", "data": data})
    previous = load_config().get("previous_statusline")
    if previous:
        # Respetamos la statusline que ya tenías: Clawd solo escucha.
        try:
            res = subprocess.run(previous, shell=True, input=raw, capture_output=True, text=True, timeout=5)
            sys.stdout.write(res.stdout)
            return 0
        except (OSError, subprocess.TimeoutExpired):
            pass
    sys.stdout.write(render_statusline(data if isinstance(data, dict) else {}) + "\n")
    return 0


# --------------------------------------------------------------------------- install

def _is_ours(hook: dict) -> bool:
    return bool(MARKER.search(str(hook.get("command", ""))))


def install(approvals: bool = False, statusline: bool = True, settings: Path | None = None) -> dict:
    settings = settings or claude_settings_path()
    settings.parent.mkdir(parents=True, exist_ok=True)
    try:
        current = json.loads(settings.read_text()) if settings.exists() else {}
    except ValueError as exc:
        raise SystemExit(f"{settings} no es JSON válido ({exc}); no lo toco.")
    if settings.exists():
        backup = settings.with_name(f"settings.json.clawd-backup-{time.strftime('%Y%m%d-%H%M%S')}")
        shutil.copy2(settings, backup)
    cfg = load_config()
    current = _strip(current)
    hooks = current.setdefault("hooks", {})
    cmd = bridge_command("hook")
    for ev in events_for(claude_version()):
        hooks.setdefault(ev, []).append({"hooks": [{"type": "command", "command": cmd, "async": True, "timeout": 10}]})
    from clawd import guard
    hooks.setdefault("PreToolUse", []).append(
        {"matcher": guard.MATCHER, "hooks": [{"type": "command", "command": bridge_command("guard"), "timeout": 10}]})
    cfg.setdefault("guard_level", guard.DEFAULT_LEVEL)
    if approvals:
        wait = int(cfg.get("approval_wait", 40))
        hooks.setdefault("PermissionRequest", []).append(
            {"matcher": "*", "hooks": [{"type": "command", "command": cmd, "timeout": wait + 10}]})
    if statusline:
        sl = current.get("statusLine")
        if sl and not _is_ours(sl) and sl.get("command"):
            cfg["previous_statusline"] = sl["command"]
        current["statusLine"] = {"type": "command", "command": bridge_command("statusline"), "padding": 0,
                                 "refreshInterval": 30}
    cfg["approvals"] = approvals
    cfg["installed_at"] = time.time()
    save_config(cfg)
    _write_json(settings, current)
    return current


def _strip(current: dict) -> dict:
    """Quita solo lo que instaló Clawd; deja intacto todo lo demás."""
    hooks = current.get("hooks") or {}
    for ev in list(hooks):
        groups = []
        for group in hooks[ev] or []:
            kept = [h for h in group.get("hooks", []) if not _is_ours(h)]
            if kept:
                groups.append({**group, "hooks": kept})
        if groups:
            hooks[ev] = groups
        else:
            hooks.pop(ev)
    if "hooks" in current and not hooks:
        current.pop("hooks")
    sl = current.get("statusLine")
    if sl and _is_ours(sl):
        prev = load_config().get("previous_statusline")
        if prev:
            current["statusLine"] = {"type": "command", "command": prev}
        else:
            current.pop("statusLine")
    return current


def uninstall(settings: Path | None = None) -> dict:
    settings = settings or claude_settings_path()
    if not settings.exists():
        return {}
    current = _strip(json.loads(settings.read_text()))
    _write_json(settings, current)
    cfg = load_config()
    cfg.pop("previous_statusline", None)
    cfg["approvals"] = False
    save_config(cfg)
    return current


def _write_json(path: Path, data: dict) -> None:
    tmp = path.with_suffix(".clawd-tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    tmp.replace(path)


def status() -> dict:
    settings = claude_settings_path()
    try:
        current = json.loads(settings.read_text())
    except (OSError, ValueError):
        current = {}
    hooks = current.get("hooks") or {}
    events = sorted(ev for ev, groups in hooks.items()
                    if any(_is_ours(h) for g in groups or [] for h in g.get("hooks", [])))
    return {
        "settings": str(settings),
        "hooks": events,
        "statusline": _is_ours(current.get("statusLine") or {}),
        "approvals": "PermissionRequest" in events,
        "guard": any(" guard" in str(h.get("command", "")) and _is_ours(h)
                     for g in hooks.get("PreToolUse") or [] for h in g.get("hooks", [])),
        "guard_level": load_config().get("guard_level", "off"),
        "super_power": bool(load_config().get("super_power")),
        "mascot_running": bool(ipc.send({"kind": "ping"}, want_reply=True)),
        "claude": shutil.which("claude") or "",
    }


# --------------------------------------------------------------------------- demo

def demo() -> int:
    """Simula una sesión para ver a Clawd en acción sin gastar tokens."""
    sid = "demo-" + uuid.uuid4().hex[:6]
    cwd = str(Path.home() / "proyectos" / "tienda-web")
    now = time.time()
    steps = [
        ("status", {"session_id": sid, "model": {"display_name": "Opus"}, "workspace": {"project_dir": cwd},
                    "context_window": {"used_percentage": 34, "context_window_size": 200000},
                    "cost": {"total_cost_usd": 0.42, "total_lines_added": 120, "total_lines_removed": 18},
                    "rate_limits": {"five_hour": {"used_percentage": 61, "resets_at": now + 5400},
                                    "seven_day": {"used_percentage": 23, "resets_at": now + 4 * 86400}}}),
        ("hook", {"hook_event_name": "SessionStart", "session_id": sid, "cwd": cwd, "source": "startup"}),
        ("hook", {"hook_event_name": "UserPromptSubmit", "session_id": sid, "cwd": cwd,
                  "prompt": "Arregla el test de checkout que falla"}),
        ("hook", {"hook_event_name": "PreToolUse", "session_id": sid, "cwd": cwd, "tool_name": "Bash",
                  "tool_input": {"command": "npm test -- checkout"}}),
        ("hook", {"hook_event_name": "PostToolUseFailure", "session_id": sid, "cwd": cwd, "tool_name": "Bash",
                  "tool_input": {"command": "npm test -- checkout"}, "error": "Exit code 1"}),
        ("hook", {"hook_event_name": "PreToolUse", "session_id": sid, "cwd": cwd, "tool_name": "Edit",
                  "tool_input": {"file_path": cwd + "/src/checkout.ts"}}),
        ("hook", {"hook_event_name": "PostToolUse", "session_id": sid, "cwd": cwd, "tool_name": "Edit",
                  "tool_input": {"file_path": cwd + "/src/checkout.ts"}}),
        ("hook", {"hook_event_name": "Stop", "session_id": sid, "cwd": cwd,
                  "last_assistant_message": "Listo: el test fallaba porque el total no redondeaba a 2 decimales. "
                                            "Corregí calcTotal() y agregué un caso de prueba."}),
    ]
    for kind, data in steps:
        if not ipc.send({"kind": kind, "data": data}):
            print("Clawd no está abierta. Ábrela con: systemctl --user start claude-mascot")
            return 1
        time.sleep(1.6)
    print("Demo enviada a Clawd.")
    return 0


# --------------------------------------------------------------------------- v5: un clic

def cli_more(sub: str, args: list[str]) -> int:
    from clawd import council as C, onboarding as O, providers as P
    cfg = load_config()
    if sub == "setup":
        if "--auto" not in args:
            for ok, title, detail in O.checklist(O.detect()):
                print(f"  {'✓' if ok else '·'} {title}: {detail}")
            print("\nPara dejar todo listo: clawd setup --auto")
            return 0
        steps = O.autosetup(cfg, plugins="--plugins" in args, progress=lambda m: print("  …", m))
        save_config({**load_config(), **cfg})
        for ok, text in steps:
            print(f"  {'✓' if ok else '·'} {text}")
        return 0
    if sub in ("models", "recommend"):
        if "--coder" in args:
            return cmd_models_coder(cfg, args)
        recs = P.recommend(prefer_local=cfg.get("prefer_local", True))
        print("Modelos recomendados (el primero es el que usa Clawd):")
        for i, r in enumerate(recs, 1):
            print(f"  {i}. {P.label(r)} — {r['reason']}")
        missing = P.suggestions()
        if missing:
            print("\nPara mejorar, consigue una clave gratis:")
            for s_ in missing[:4]:
                print(f"  · {s_['name']}: {s_.get('signup', '')}  →  clawd key {s_['provider']} <clave>")
        return 0
    if sub == "key":
        if len(args) < 2 or args[0] not in P.PROVIDERS:
            print("Uso: clawd key <proveedor> <clave>. Proveedores:", ", ".join(P.PROVIDERS))
            return 2
        P.save_key(args[0], args[1])
        ok, msg = P.test(args[0])
        print(("✓ " if ok else "✗ ") + msg)
        return 0 if ok else 1
    if sub in ("council", "consejo"):
        q = " ".join(args).strip()
        if not q:
            print('Uso: clawd council "¿Postgres o SQLite para este proyecto?"')
            return 2
        def prog(kind, d):
            if kind == "member":
                b = d["brain"]
                print(f"  {'✓' if d['answer'] else '✗'} {P.label(b)} ({d['seconds']} s)")
            elif kind == "chair":
                print(f"  … sintetiza {P.label(d['chair'])}")
        out = C.ask(q, on_progress=prog)
        if out.get("error"):
            print(out["error"])
            return 1
        print("\n" + out["synthesis"])
        return 0
    if sub == "super":
        on = (args[:1] or ["on"])[0] in ("on", "si", "sí", "1")
        for line in O.apply_super(cfg, on):
            print("  ·", line)
        save_config(cfg)
        return 0
    if sub == "ext":
        return cmd_ext(args)
    return 2


def cmd_models_coder(cfg: dict, args: list[str]) -> int:
    from clawd import providers as P
    info = P.coder_plan()
    print(P.coder_announcement(info))
    cfg = {**cfg, "brain": {"provider": "ollama", "model": info["model"]}, "coder_model": info["model"]}
    save_config(cfg)
    if info["installed"]:
        print(f"✓ {info['model']} ya está instalado y configurado como cerebro.")
        return 0
    if "--download" in args:
        ok, msg = P.download_coder(info["model"], progress=print)
        print(("✓ " if ok else "✗ ") + msg)
        return 0 if ok else 1
    print(f"No está descargado. Para bajarlo ({info['size_mb']} MB, {info['license']}): "
          "clawd models --coder --download")
    return 0


def cmd_ext(args: list[str]) -> int:
    from clawd import agent_ext as AE, extensions as X
    if not args:
        print(json.dumps(X.summary(), indent=2, ensure_ascii=False))
        return 0
    if args[0] == "pack" and len(args) > 1:
        if args[1] not in X.PACKS:
            print("Paquete desconocido. Usa:", ", ".join(X.PACKS))
            return 2
        for name, ok, msg in X.install_pack(args[1], progress=lambda n: print("  … instalando", n)):
            print(f"  {'✓' if ok else '✗'} {name} {'' if ok else msg}")
        return 0
    if args[0] == "list":
        keys = [args[1]] if len(args) > 1 else ["claude", "opencode", "codex"]
        for key in keys:
            try:
                print(AE.format_listing(key))
            except KeyError as exc:
                print(exc)
                return 2
        return 0
    if args[0] in ("add", "rm") and len(args) >= 3 and args[1] in ("mcp", "skill"):
        action, kind, name = args[0], args[1], args[2]
        key = args[3] if len(args) > 3 else AE.default_agent()
        try:
            if kind == "mcp":
                fn = AE.add_mcp_for if action == "add" else AE.remove_mcp_for
            else:
                fn = AE.install_skill_for if action == "add" else AE.remove_skill_for
            ok, msg = fn(key, name)
        except KeyError as exc:
            print(exc)
            return 2
        print(("✓ " if ok else "✗ ") + msg)
        return 0 if ok else 1
    print("Uso: clawd ext [list [agente] | add|rm mcp|skill <nombre> [agente] | pack <paquete>]")
    return 2


# --------------------------------------------------------------------------- agentes

def cmd_connect(args: list[str]) -> int:
    from clawd import agents as A
    dry = "--dry-run" in args or "-n" in args
    wanted = [a for a in args if not a.startswith("-")] or ["auto"]
    keys = list(A.AGENTS) if "auto" in wanted else wanted
    for key in keys:
        try:
            agent = A.get(key)
        except KeyError as exc:
            print(exc)
            return 2
        if not agent.installed():
            print(f"{agent.name}: no está instalado ({agent.exe} no aparece en el PATH).")
            continue
        if agent.kind == "hooks":
            if dry:
                print(f"{agent.name}: escribiría hooks y statusline en {agent.path}")
                continue
            install(approvals="--approvals" in args)
            print(f"{agent.name}: conectado por hooks en {agent.path}")
        else:
            print(f"{agent.name}: conectado, {agent.detail}")
        if not dry:
            A.mark(key, True)
    return 0


def cmd_disconnect(args: list[str]) -> int:
    from clawd import agents as A
    wanted = [a for a in args if not a.startswith("-")] or list(A.AGENTS)
    for key in wanted:
        try:
            agent = A.get(key)
        except KeyError as exc:
            print(exc)
            return 2
        if agent.kind == "hooks":
            uninstall()
            print(f"{agent.name}: desconectado, tu configuración quedó como estaba.")
        else:
            print(f"{agent.name}: no se toca su configuración; Clawd deja de leerla.")
        A.mark(key, False)
    return 0


def cmd_doctor() -> int:
    from clawd import agents as A
    rows = [A.state(key) for key in A.AGENTS]
    print(f"{'agente':<14}{'instalado':<11}{'conectado':<12}detalle")
    for r in rows:
        print(f"{r['name']:<14}{'sí' if r['installed'] else 'no':<11}"
              f"{'sí' if r['connected'] else 'no':<12}{r['detail']}")
    running = bool(ipc.send({"kind": "ping"}, want_reply=True))
    print(f"\nmascota: {'abierta' if running else 'cerrada'} · socket: {ipc.socket_path()}")
    return 0


# --------------------------------------------------------------------------- main

def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    sub = argv[0] if argv else "status"
    if sub in ("--version", "-V", "version"):
        from clawd import __version__
        print(f"Clawd {__version__}")
        return 0
    try:
        if sub == "hook":
            return cmd_hook()
        if sub == "statusline":
            return cmd_statusline()
        if sub == "guard":
            return cmd_guard()
    except Exception:  # noqa: BLE001 - nunca rompemos Claude Code
        return 0
    if sub == "connect":
        return cmd_connect(argv[1:])
    if sub == "disconnect":
        return cmd_disconnect(argv[1:])
    if sub == "doctor":
        return cmd_doctor()
    if sub == "install":
        install(approvals="--approvals" in argv, statusline="--no-statusline" not in argv)
        st = status()
        print(f"Clawd conectada a Claude Code ({st['settings']}).")
        print(f"  hooks: {len(st['hooks'])} eventos · statusline: {'sí' if st['statusline'] else 'no'} · "
              f"aprobar desde Clawd: {'sí' if st['approvals'] else 'no'}")
        print("  Si ya tenías settings.json, quedó un respaldo al lado. Reinicia tus sesiones de Claude Code.")
        return 0
    if sub == "uninstall":
        uninstall()
        print("Clawd desconectada de Claude Code. Tu configuración original quedó intacta.")
        return 0
    if sub == "status":
        print(json.dumps(status(), indent=2, ensure_ascii=False))
        return 0
    if sub == "demo":
        return demo()
    if sub in ("setup", "models", "recommend", "key", "council", "consejo", "ext", "super"):
        return cli_more(sub, argv[1:])
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
