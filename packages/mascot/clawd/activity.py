"""Detector de trabajo activo en Claude Code, OpenCode y Codex.

No depende de GTK: lee el estado de los hooks de Claude Code (si está
conectado), la base local de OpenCode y la fecha de las sesiones de Claude
Code y Codex. También mira procesos de un solo disparo (`claude -p`,
`opencode run`) como respaldo. Todo es tolerante a errores: si un archivo no
existe o cambia de formato, devuelve None en vez de romper la mascota.
"""
from __future__ import annotations

import json
import os
import sqlite3
import time
from dataclasses import asdict, dataclass
from pathlib import Path

HOME = Path.home()
OPENCODE_DB = Path(os.environ.get("XDG_DATA_HOME") or HOME / ".local" / "share") / "opencode" / "opencode.db"
CLAUDE_PROJECTS = Path(os.environ.get("CLAUDE_CONFIG_DIR") or HOME / ".claude") / "projects"
CODEX_SESSIONS = Path(os.environ.get("CODEX_HOME") or HOME / ".codex") / "sessions"

NAMES = {"claude": "Claude Code", "opencode": "OpenCode", "codex": "Codex"}
ACTIVE_STATES = ("thinking", "tool", "compacting", "waiting")
HUB_WINDOW_S = 180.0
OPENCODE_WINDOW_S = 45.0
CLAUDE_FILE_WINDOW_S = 45.0
CODEX_FILE_WINDOW_S = 60.0


@dataclass
class Activity:
    agent: str
    name: str
    project: str
    detail: str
    source: str
    cwd: str = ""
    ts: float = 0.0

    def to_dict(self) -> dict:
        return asdict(self)


def _project(cwd: str | None) -> str:
    if not cwd:
        return ""
    p = Path(cwd)
    return p.name or str(p)


def _activity(agent: str, source: str, project: str = "", detail: str = "", cwd: str = "",
              ts: float = 0.0) -> Activity:
    name = NAMES.get(agent, agent)
    return Activity(agent=agent, name=name, project=project or "sin proyecto",
                    detail=detail, source=source, cwd=cwd or "", ts=ts)


def _recent(ts: float, now: float, window: float) -> bool:
    return bool(ts) and now - window <= ts <= now + 30


# --------------------------------------------------------------------------- señales

def from_hub(hub, now: float | None = None, window: float = HUB_WINDOW_S) -> Activity | None:
    """Sesión de Claude Code que los hooks tienen en estado activo."""
    if hub is None:
        return None
    now = time.time() if now is None else now
    best = None
    for s in list(getattr(hub, "sessions", {}).values()):
        if s.state not in ACTIVE_STATES:
            continue
        if not _recent(s.last, now, window):
            continue
        if best is None or s.last > best.last:
            best = s
    if best is None:
        return None
    if best.state == "waiting":
        detail = f"espera {best.waiting_reason or 'tu respuesta'}"
    elif best.state == "compacting":
        detail = "compactando contexto"
    elif best.state == "tool" and best.tool:
        detail = f"{best.tool} {best.detail}".strip()
    else:
        detail = "trabajando"
    return _activity("claude", "hooks", best.project or _project(best.cwd), detail, best.cwd or "", best.last)


def from_opencode(now: float | None = None, path: Path | None = None,
                  window: float = OPENCODE_WINDOW_S) -> Activity | None:
    """Último mensaje de OpenCode en su base local (solo lectura).

    OpenCode v2 guarda las sesiones en `session_v2` y deja congelada la tabla
    `message` de v1; se consulta ambas y gana la marca más reciente.
    """
    now = time.time() if now is None else now
    path = OPENCODE_DB if path is None else path
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=1.0)
    except (sqlite3.Error, OSError):
        return None
    best: tuple | None = None
    try:
        row = con.execute(
            "select time_updated, directory, title from session_v2 "
            "where time_archived is null or time_archived = 0 "
            "order by time_updated desc limit 1").fetchone()
        if row and row[0]:
            best = row
    except sqlite3.Error:
        pass
    try:
        row = con.execute(
            "select m.time_updated, s.directory, s.title "
            "from message m left join session s on s.id = m.session_id "
            "order by m.time_updated desc limit 1").fetchone()
        if row and row[0] and (best is None or row[0] > best[0]):
            best = row
    except sqlite3.Error:
        try:
            row = con.execute("select max(time_updated) from message").fetchone()
            if row and row[0] and (best is None or row[0] > best[0]):
                best = (row[0], None, None)
        except sqlite3.Error:
            pass
    finally:
        con.close()
    if not best or not best[0]:
        return None
    raw = float(best[0])
    ts = raw / 1000.0 if raw > 100_000_000_000 else raw
    if not _recent(ts, now, window):
        return None
    directory = best[1] or ""
    title = (best[2] or "").strip()
    return _activity("opencode", "base local", _project(directory),
                     "sesión activa" + (f": {title[:48]}" if title else ""), directory, ts)


def _claude_file_cwd(path: Path) -> str:
    """Lee las primeras líneas del JSONL buscando `cwd` sin cargar el archivo entero."""
    try:
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            for _ in range(40):
                line = fh.readline()
                if not line:
                    break
                try:
                    data = json.loads(line)
                except ValueError:
                    continue
                if isinstance(data, dict) and isinstance(data.get("cwd"), str):
                    return data["cwd"]
    except OSError:
        pass
    return ""


def _latest_file(root: Path, pattern: str) -> Path | None:
    try:
        files = list(root.glob(pattern))
    except OSError:
        return None
    if not files:
        return None
    try:
        return max(files, key=lambda p: p.stat().st_mtime)
    except OSError:
        return None


def from_claude_files(now: float | None = None, root: Path | None = None,
                      window: float = CLAUDE_FILE_WINDOW_S) -> Activity | None:
    """Sesión de Claude Code que escribió hace poco (funciona sin hooks)."""
    now = time.time() if now is None else now
    root = CLAUDE_PROJECTS if root is None else root
    path = _latest_file(root, "*/*.jsonl")
    if path is None:
        return None
    try:
        ts = path.stat().st_mtime
    except OSError:
        return None
    if not _recent(ts, now, window):
        return None
    cwd = _claude_file_cwd(path)
    return _activity("claude", "sesión reciente", _project(cwd), "escribiendo en su sesión", cwd, ts)


def from_codex_files(now: float | None = None, root: Path | None = None,
                     window: float = CODEX_FILE_WINDOW_S) -> Activity | None:
    now = time.time() if now is None else now
    root = CODEX_SESSIONS if root is None else root
    path = _latest_file(root, "**/*.jsonl")
    if path is None:
        return None
    try:
        ts = path.stat().st_mtime
    except OSError:
        return None
    if not _recent(ts, now, window):
        return None
    return _activity("codex", "sesión reciente", "", "escribiendo en su sesión", "", ts)


def _proc_args(pid_dir: Path) -> tuple[list[str], str]:
    try:
        raw = (pid_dir / "cmdline").read_bytes()
    except OSError:
        return [], ""
    args = [a.decode("utf-8", "replace") for a in raw.split(b"\0") if a]
    try:
        cwd = os.readlink(pid_dir / "cwd")
    except OSError:
        cwd = ""
    return args, cwd


def identify(args: list[str]) -> tuple[str, str] | None:
    """Reconoce procesos de un solo disparo; los servidores permanentes no cuentan."""
    if not args:
        return None
    names = [os.path.basename(a) for a in args[:4]]
    joined = " ".join(args[:6])
    if "claude-mascot" in joined or "webui.py" in joined:
        return None
    if "opencode" in names:
        if "serve" in args or any("opencode-pty" in a for a in args):
            return None
        if "run" in args:
            return "opencode", "opencode run"
        return None
    if "claude" in names or "@anthropic-ai/claude-code" in joined or "/claude-code/cli.js" in joined:
        if "-p" in args or "--print" in args:
            return "claude", "claude -p"
        return None
    if "codex" in names and ("exec" in args or "-q" in args or "--quiet" in args):
        return "codex", "codex exec"
    return None


def from_processes(now: float | None = None, proc_root: Path | str = "/proc") -> list[Activity]:
    now = time.time() if now is None else now
    root = Path(proc_root)
    found: list[Activity] = []
    try:
        entries = list(root.iterdir())
    except OSError:
        return found
    for entry in entries:
        if not entry.name.isdigit():
            continue
        args, cwd = _proc_args(entry)
        hit = identify(args)
        if not hit:
            continue
        agent, detail = hit
        found.append(_activity(agent, "proceso", _project(cwd), detail, cwd, now))
        if len(found) >= 4:
            break
    return found


# --------------------------------------------------------------------------- API

def detect_all(hub=None, now: float | None = None, *, opencode_db: Path | None = None,
               claude_root: Path | None = None, codex_root: Path | None = None,
               proc_root: Path | str = "/proc", processes: bool = True) -> list[Activity]:
    """Todas las señales activas, la más reciente primero (sin duplicar agente)."""
    now = time.time() if now is None else now
    candidates: list[Activity] = []
    for item in (
        from_hub(hub, now),
        from_opencode(now, opencode_db),
        from_claude_files(now, claude_root),
        from_codex_files(now, codex_root),
    ):
        if item:
            candidates.append(item)
    if processes:
        candidates.extend(from_processes(now, proc_root))
    candidates.sort(key=lambda a: a.ts, reverse=True)
    out: list[Activity] = []
    seen: set[str] = set()
    for item in candidates:
        if item.agent in seen:
            continue
        seen.add(item.agent)
        out.append(item)
    return out


def detect(hub=None, now: float | None = None, **kwargs) -> Activity | None:
    items = detect_all(hub, now, **kwargs)
    return items[0] if items else None


def bubble_line(activity: Activity | dict | None) -> str:
    if not activity:
        return ""
    d = activity if isinstance(activity, dict) else activity.to_dict()
    name = d.get("name") or NAMES.get(d.get("agent", ""), "Un agente")
    project = d.get("project") or "tu proyecto"
    if project == "sin proyecto":
        return f"{name} está trabajando"
    return f"{name} trabaja en {project}"


def help_text(activity: Activity | dict | None) -> str:
    if not activity:
        return "Sin agentes trabajando ahora."
    d = activity if isinstance(activity, dict) else activity.to_dict()
    agent = d.get("agent")
    if agent == "claude":
        return "Puedes ver su sesión, el límite y los permisos en este panel."
    if agent == "opencode":
        return "Puedes pedir una revisión por varios modelos o abrir su carpeta."
    return "Puedes pedir una revisión o abrir su carpeta."
