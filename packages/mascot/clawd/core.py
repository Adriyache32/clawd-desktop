"""Núcleo de Clawd: convierte eventos de Claude Code en estado y alertas.

No depende de GTK ni de red: todo lo que entra son diccionarios (JSON de hooks
o de la statusline) y todo lo que sale son diccionarios y objetos `Alert`.
Así se puede probar con `python -m unittest` en CI.
"""
from __future__ import annotations

import json
import os
import re
import time
from collections import deque
from dataclasses import asdict, dataclass, field

FIVE_HOURS = 5 * 3600
SEVEN_DAYS = 7 * 24 * 3600

# Umbrales por defecto (se pueden cambiar en ~/.config/clawd/config.json)
DEFAULTS = {
    "usage_warn": 80,          # % del límite de 5 h / semanal para avisar
    "usage_crit": 95,
    "context_warn": 80,        # % de la ventana de contexto
    "context_crit": 92,
    "loop_failures": 3,        # mismos fallos seguidos para decir "atascado"
    "loop_window_s": 900,
    "compactions_suggest_clear": 2,
    "session_stale_s": 10 * 60,
}


# --------------------------------------------------------------------------- utilidades

def project_name(cwd: str | None) -> str:
    if not cwd:
        return "sin proyecto"
    return os.path.basename(os.path.normpath(cwd)) or cwd


def fmt_duration(seconds: float) -> str:
    seconds = max(0, int(seconds))
    if seconds < 60:
        return f"{seconds}s"
    m, s = divmod(seconds, 60)
    if m < 60:
        return f"{m}m {s:02d}s" if m < 10 else f"{m}m"
    h, m = divmod(m, 60)
    if h < 24:
        return f"{h}h {m:02d}m"
    d, h = divmod(h, 24)
    return f"{d}d {h}h"


def fmt_clock(epoch: float | None) -> str:
    if not epoch:
        return "—"
    return time.strftime("%H:%M", time.localtime(epoch))


def fmt_when(epoch: float | None, now: float) -> str:
    """'a las 17:40' si es hoy, 'el mié 09:00' si no."""
    if not epoch:
        return "—"
    lt, ln = time.localtime(epoch), time.localtime(now)
    if (lt.tm_year, lt.tm_yday) == (ln.tm_year, ln.tm_yday):
        return f"a las {time.strftime('%H:%M', lt)}"
    dias = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]
    return f"el {dias[lt.tm_wday]} {time.strftime('%H:%M', lt)}"


def short(text: str | None, n: int = 90) -> str:
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return text if len(text) <= n else text[: n - 1] + "…"


def tool_detail(tool: str, tool_input: dict | None) -> str:
    """Resumen legible de lo que hace una herramienta."""
    ti = tool_input or {}
    if tool in ("Bash", "PowerShell", "Monitor"):
        return short(ti.get("command"), 80)
    if tool in ("Edit", "MultiEdit", "Write", "Read", "NotebookEdit"):
        return os.path.basename(str(ti.get("file_path") or ti.get("notebook_path") or ""))
    if tool in ("Grep", "Glob"):
        return short(ti.get("pattern"), 60)
    if tool in ("WebFetch",):
        m = re.match(r"https?://([^/]+)", str(ti.get("url") or ""))
        return m.group(1) if m else short(ti.get("url"), 60)
    if tool in ("WebSearch",):
        return short(ti.get("query"), 60)
    if tool in ("Task", "Agent"):
        return short(ti.get("description") or ti.get("subagent_type"), 60)
    for key in ("description", "command", "path", "query", "url"):
        if ti.get(key):
            return short(ti[key], 60)
    return ""


def tool_signature(tool: str, tool_input: dict | None) -> str:
    """Clave estable para detectar que Claude repite exactamente lo mismo."""
    ti = tool_input or {}
    if tool in ("Bash", "PowerShell"):
        cmd = re.sub(r"\s+", " ", str(ti.get("command", ""))).strip()
        return f"{tool}:{cmd[:200]}"
    if tool in ("Edit", "MultiEdit", "Write", "Read"):
        return f"{tool}:{ti.get('file_path', '')}"
    try:
        return f"{tool}:{json.dumps(ti, sort_keys=True)[:200]}"
    except (TypeError, ValueError):
        return f"{tool}:{str(ti)[:200]}"


_HIGH_RISK = [
    (r"\brm\s+(-[a-zA-Z]*[rf][a-zA-Z]*\s+)+", "borra archivos de forma recursiva o forzada"),
    (r"\bgit\s+push\b.*(--force\b|-f\b|--force-with-lease)", "reescribe el historial remoto"),
    (r"\bgit\s+reset\s+--hard\b", "descarta cambios locales"),
    (r"\bgit\s+clean\s+-[a-zA-Z]*f", "borra archivos sin seguimiento"),
    (r"\bgit\s+branch\s+-D\b", "borra una rama"),
    (r"\bsudo\b", "usa privilegios de administrador"),
    (r"(curl|wget)[^|]*\|\s*(sudo\s+)?(ba|z)?sh\b", "ejecuta un script descargado"),
    (r"\bchmod\s+(-R\s+)?777\b", "abre permisos a todos"),
    (r"\b(mkfs|dd\s+if=|shred)\b", "puede destruir un disco"),
    (r"\bDROP\s+(TABLE|DATABASE)\b|\bTRUNCATE\s+TABLE\b", "borra datos de una base"),
    (r">\s*/dev/sd[a-z]", "escribe directo a un disco"),
    (r"\b(npm|pnpm|yarn)\s+publish\b|\btwine\s+upload\b|\bcargo\s+publish\b", "publica un paquete"),
    (r"\bkubectl\s+delete\b|\bterraform\s+(destroy|apply)\b", "cambia infraestructura"),
]


def risk(tool: str, tool_input: dict | None, cwd: str | None = None) -> tuple[str, str]:
    """Clasifica un permiso en ('alto'|'medio'|'bajo', motivo)."""
    ti = tool_input or {}
    if tool in ("Bash", "PowerShell", "Monitor"):
        cmd = str(ti.get("command", ""))
        for pattern, why in _HIGH_RISK:
            if re.search(pattern, cmd, re.IGNORECASE):
                return "alto", why
        return "medio", "ejecuta un comando en tu equipo"
    if tool in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
        path = str(ti.get("file_path") or ti.get("notebook_path") or "")
        if cwd and path and not os.path.abspath(path).startswith(os.path.abspath(cwd) + os.sep):
            return "alto", "modifica un archivo fuera del proyecto"
        if re.search(r"(^|/)\.env|id_rsa|\.ssh/|credentials|secrets?\.", path):
            return "alto", "toca un archivo con secretos"
        return "bajo", "edita un archivo del proyecto"
    if tool in ("WebFetch", "WebSearch"):
        return "medio", "accede a internet"
    if tool.startswith("mcp__"):
        return "medio", "usa una herramienta MCP externa"
    return "bajo", "acción de lectura"


# --------------------------------------------------------------------------- modelos

@dataclass
class Alert:
    level: str            # ok | info | warn | crit
    title: str
    body: str = ""
    kind: str = "generic"  # done | permission | waiting | usage | context | loop | error | cost
    session_id: str | None = None
    ts: float = field(default_factory=time.time)
    sound: bool = False
    desktop: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Session:
    id: str
    cwd: str = ""
    project: str = "sin proyecto"
    name: str = ""
    model: str = ""
    state: str = "idle"       # idle | thinking | tool | waiting | compacting | done | error
    tool: str = ""
    detail: str = ""
    waiting_reason: str = ""
    started: float = 0.0
    last: float = 0.0
    turn_started: float = 0.0
    last_turn_s: float = 0.0
    turns: int = 0
    tools_used: int = 0
    ctx_pct: float | None = None
    ctx_size: int | None = None
    cost: float = 0.0
    lines_add: int = 0
    lines_del: int = 0
    compactions: int = 0
    subagents: int = 0
    last_message: str = ""
    permission_mode: str = ""
    transcript: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


class Usage:
    """Límites de 5 horas y semanales tal como los reporta la statusline."""

    def __init__(self) -> None:
        self.five_pct: float | None = None
        self.five_reset: float | None = None
        self.week_pct: float | None = None
        self.week_reset: float | None = None
        self.updated: float = 0.0
        self.samples: deque[tuple[float, float]] = deque(maxlen=240)   # (t, five_pct)
        self.week_samples: deque[tuple[float, float]] = deque(maxlen=240)

    def update(self, rate_limits: dict, now: float) -> None:
        five = rate_limits.get("five_hour") or {}
        week = rate_limits.get("seven_day") or {}
        if "used_percentage" in five:
            reset = _num(five.get("resets_at"))
            if reset and self.five_reset and abs(reset - self.five_reset) > 60:
                self.samples.clear()          # nueva ventana de 5 h
            self.five_pct = float(five["used_percentage"])
            self.five_reset = reset or self.five_reset
            if not self.samples or now - self.samples[-1][0] >= 20 or self.samples[-1][1] != self.five_pct:
                self.samples.append((now, self.five_pct))
        if "used_percentage" in week:
            reset = _num(week.get("resets_at"))
            if reset and self.week_reset and abs(reset - self.week_reset) > 3600:
                self.week_samples.clear()
            self.week_pct = float(week["used_percentage"])
            self.week_reset = reset or self.week_reset
            if not self.week_samples or now - self.week_samples[-1][0] >= 60:
                self.week_samples.append((now, self.week_pct))
        self.updated = now

    @staticmethod
    def _rate(samples, pct, reset, window, now) -> float | None:
        """% por hora. Usa los últimos 30 min si hay datos; si no, el promedio de la ventana."""
        recent = [(t, p) for t, p in samples if now - t <= 1800]
        if len(recent) >= 2 and recent[-1][0] - recent[0][0] >= 180:
            dt = recent[-1][0] - recent[0][0]
            dp = recent[-1][1] - recent[0][1]
            if dp > 0:
                return dp / dt * 3600
            return 0.0
        if pct is not None and reset:
            elapsed = now - (reset - window)
            if elapsed >= 600 and pct > 0:
                return pct / elapsed * 3600
        return None

    def projection(self, now: float | None = None) -> dict:
        now = time.time() if now is None else now
        out = {}
        for key, pct, reset, window, samples in (
            ("five_hour", self.five_pct, self.five_reset, FIVE_HOURS, self.samples),
            ("seven_day", self.week_pct, self.week_reset, SEVEN_DAYS, self.week_samples),
        ):
            if pct is None:
                out[key] = None
                continue
            reset_valid = reset if reset and reset > now else None
            rate = self._rate(samples, pct, reset_valid, window, now)
            eta = None
            if rate and rate > 0 and pct < 100:
                eta = now + (100 - pct) / rate * 3600
            hits = bool(eta and reset_valid and eta < reset_valid - 120)
            out[key] = {
                "used": round(pct, 1),
                "resets_at": reset_valid,
                "rate_per_hour": round(rate, 2) if rate is not None else None,
                "eta_full": eta,
                "hits_before_reset": hits,
                "spare_at_reset": None if not (rate is not None and reset_valid)
                else round(max(0.0, 100 - pct - rate * (reset_valid - now) / 3600), 1),
            }
        return out


def _num(v) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


# --------------------------------------------------------------------------- hub

class Hub:
    """Estado global de todas las sesiones de Claude Code que ve Clawd."""

    def __init__(self, config: dict | None = None) -> None:
        self.cfg = {**DEFAULTS, **(config or {})}
        self.sessions: dict[str, Session] = {}
        self.usage = Usage()
        self.timeline: deque[dict] = deque(maxlen=300)
        self.alerts: deque[Alert] = deque(maxlen=100)
        self.pending: dict[str, dict] = {}     # permisos esperando respuesta en la burbuja
        self._failures: dict[str, deque] = {}
        self._fired: set = set()
        self.last_error_at = float("-inf")
        self.last_done_at = float("-inf")
        self.guard_stats = {"deny": 0, "ask": 0, "allow": 0}
        self.guard_log: deque[dict] = deque(maxlen=60)

    # ----- entradas
    def apply(self, msg: dict, now: float | None = None) -> list[Alert]:
        now = time.time() if now is None else now
        kind = msg.get("kind")
        data = msg.get("data") or {}
        if kind == "status":
            return self._status(data, now)
        if kind == "hook":
            return self._hook(data, now)
        if kind == "guard":
            return self._guard(data, now)
        return []

    def _guard(self, data: dict, now: float) -> list[Alert]:
        decision = data.get("decision")
        if decision not in self.guard_stats:
            return []
        self.guard_stats[decision] += 1
        s = self._session(data, now)
        tool = data.get("tool", "")
        detail = tool_detail(tool, data.get("input"))
        reason = data.get("reason", "")
        self.guard_log.append({"ts": now, "decision": decision, "tool": tool, "detail": detail,
                               "reason": reason, "project": s.project})
        if decision == "allow":
            return []      # Modo autónomo: silencioso, solo cuenta
        icon = "🛡" if decision == "deny" else "?"
        self._log(s, icon, f"Guardián {'bloqueó' if decision == 'deny' else 'pidió confirmar'} {tool} {detail}: {reason}",
                  now, "crit" if decision == "deny" else "warn")
        if decision == "deny":
            return self._emit(Alert("crit", f"Guardián bloqueó {tool} en {s.project}", f"{detail} · {reason}",
                                    kind="guard", session_id=s.id, sound=True, desktop=True))
        return []

    def _session(self, data: dict, now: float) -> Session:
        sid = str(data.get("session_id") or "desconocida")
        s = self.sessions.get(sid)
        if s is None:
            s = Session(id=sid, started=now, last=now)
            self.sessions[sid] = s
        cwd = data.get("cwd") or (data.get("workspace") or {}).get("project_dir") \
            or (data.get("workspace") or {}).get("current_dir")
        if cwd:
            s.cwd = cwd
            s.project = project_name(cwd)
        model = data.get("model")
        if isinstance(model, dict):
            s.model = model.get("display_name") or model.get("id") or s.model
        elif isinstance(model, str) and model:
            s.model = model
        if data.get("permission_mode"):
            s.permission_mode = data["permission_mode"]
        if data.get("transcript_path"):
            s.transcript = data["transcript_path"]
        name = data.get("session_name") or data.get("session_title")
        if name:
            s.name = name
        s.last = now
        return s

    def _log(self, s: Session, icon: str, text: str, now: float, level: str = "info") -> None:
        self.timeline.append({"ts": now, "session": s.id, "project": s.project,
                              "icon": icon, "text": text, "level": level})

    def _fire(self, key, alert: Alert) -> list[Alert]:
        if key in self._fired:
            return []
        self._fired.add(key)
        self.alerts.append(alert)
        return [alert]

    def _emit(self, alert: Alert) -> list[Alert]:
        self.alerts.append(alert)
        return [alert]

    def _status(self, data: dict, now: float) -> list[Alert]:
        s = self._session(data, now)
        out: list[Alert] = []
        cw = data.get("context_window") or {}
        if cw.get("used_percentage") is not None:
            s.ctx_pct = float(cw["used_percentage"])
        if cw.get("context_window_size"):
            s.ctx_size = int(cw["context_window_size"])
        cost = data.get("cost") or {}
        if cost.get("total_cost_usd") is not None:
            s.cost = float(cost["total_cost_usd"])
        if cost.get("total_lines_added") is not None:
            s.lines_add = int(cost["total_lines_added"])
        if cost.get("total_lines_removed") is not None:
            s.lines_del = int(cost["total_lines_removed"])
        if data.get("rate_limits"):
            self.usage.update(data["rate_limits"], now)
            out += self._usage_alerts(now)
        if s.ctx_pct is not None:
            if s.ctx_pct >= self.cfg["context_crit"]:
                out += self._fire(("ctx", s.id, "crit"), Alert(
                    "crit", f"Contexto casi lleno en {s.project} ({s.ctx_pct:.0f}%)",
                    "Claude va a compactar pronto y puede olvidar detalles. Pide un resumen y empieza "
                    "una sesión nueva con /clear, o usa /compact con instrucciones.",
                    "context", s.id, now, sound=True, desktop=True))
            elif s.ctx_pct >= self.cfg["context_warn"]:
                out += self._fire(("ctx", s.id, "warn"), Alert(
                    "warn", f"Contexto al {s.ctx_pct:.0f}% en {s.project}",
                    "Buen momento para /compact antes de que la calidad baje.",
                    "context", s.id, now))
        return out

    def _usage_alerts(self, now: float) -> list[Alert]:
        out: list[Alert] = []
        u = self.usage
        proj = u.projection(now)
        for key, label, pct, reset in (("five_hour", "5 horas", u.five_pct, u.five_reset),
                                       ("seven_day", "semanal", u.week_pct, u.week_reset)):
            if pct is None:
                continue
            win = int(reset or 0)
            when = fmt_when(reset, now)
            if pct >= self.cfg["usage_crit"]:
                out += self._fire(("usage", key, win, "crit"), Alert(
                    "crit", f"Límite {label} al {pct:.0f}%",
                    f"Se reinicia {when}. Puedes dejar tareas en la cola de Clawd para que corran solas al reinicio.",
                    "usage", None, now, sound=True, desktop=True))
            elif pct >= self.cfg["usage_warn"]:
                out += self._fire(("usage", key, win, "warn"), Alert(
                    "warn", f"Límite {label} al {pct:.0f}%", f"Se reinicia {when}.", "usage", None, now,
                    desktop=True))
            p = proj.get(key)
            if p and p["hits_before_reset"] and pct >= 25:
                out += self._fire(("pace", key, win), Alert(
                    "warn", f"Al ritmo actual llegas al 100% {fmt_when(p['eta_full'], now)}",
                    f"El límite {label} se reinicia {when}. Considera Sonnet o Haiku para tareas simples, "
                    "o pausa tareas pesadas.", "usage", None, now, desktop=True))
        return out

    def _hook(self, data: dict, now: float) -> list[Alert]:
        ev = data.get("hook_event_name", "")
        s = self._session(data, now)
        out: list[Alert] = []
        in_subagent = bool(data.get("agent_id"))

        if ev == "SessionStart":
            s.state = "idle"
            src = data.get("source", "startup")
            self._log(s, "▶", {"startup": "sesión nueva", "resume": "sesión retomada", "clear": "/clear",
                               "compact": "contexto compactado", "fork": "sesión bifurcada"}.get(src, src), now)
            if src == "clear":
                s.compactions = 0
                s.ctx_pct = None
            usd = _num(data.get("estimated_cache_write_usd"))
            if data.get("prompt_cache_likely_expired") and usd and usd >= 0.5:
                out += self._emit(Alert(
                    "info", f"Retomar {s.project} costará ~US${usd:.2f}",
                    "La caché del prompt expiró y Claude va a reenviar todo el contexto. "
                    "Si no necesitas el historial, una sesión nueva es más barata.", "cost", s.id, now))
        elif ev == "UserPromptSubmit":
            s.state = "thinking"
            s.turn_started = now
            s.turns += 1
            s.waiting_reason = ""
            self._clear_pending(s.id)
            self._log(s, "›", short(data.get("prompt"), 70) or "nuevo mensaje", now)
        elif ev == "PreToolUse":
            if not in_subagent:
                s.state = "tool"
                s.tool = data.get("tool_name", "")
                s.detail = tool_detail(s.tool, data.get("tool_input"))
            s.tools_used += 1
            s.waiting_reason = ""
        elif ev == "PostToolUse":
            sig = tool_signature(data.get("tool_name", ""), data.get("tool_input"))
            self._failures.pop(f"{s.id}|{sig}", None)
            if not in_subagent and s.state in ("tool", "waiting"):
                s.state = "thinking"
            tool = data.get("tool_name", "")
            if tool in ("Edit", "Write", "MultiEdit"):
                self._log(s, "✎", f"{tool} {tool_detail(tool, data.get('tool_input'))}", now)
            elif tool in ("Bash",):
                self._log(s, "$", tool_detail(tool, data.get("tool_input")), now)
        elif ev == "PostToolUseFailure":
            tool = data.get("tool_name", "")
            if data.get("is_interrupt"):
                return out
            sig = tool_signature(tool, data.get("tool_input"))
            key = f"{s.id}|{sig}"
            q = self._failures.setdefault(key, deque(maxlen=10))
            q.append(now)
            while q and now - q[0] > self.cfg["loop_window_s"]:
                q.popleft()
            self._log(s, "✗", f"{tool} falló: {short(data.get('error'), 60)}", now, "warn")
            if len(q) >= self.cfg["loop_failures"]:
                out += self._fire(("loop", key, int(q[0])), Alert(
                    "warn", f"Claude parece atascado en {s.project}",
                    f"{tool} falló {len(q)} veces seguidas: {tool_detail(tool, data.get('tool_input'))}. "
                    "Pulsa Esc y dale una pista, o pídele que cambie de estrategia.",
                    "loop", s.id, now, sound=True, desktop=True))
        elif ev == "PermissionRequest":
            s.state = "waiting"
            tool = data.get("tool_name", "")
            s.tool = tool
            s.detail = tool_detail(tool, data.get("tool_input"))
            s.waiting_reason = f"permiso para {tool}"
            level, why = risk(tool, data.get("tool_input"), s.cwd)
            self._log(s, "?", f"pide permiso: {tool} {s.detail}", now, "warn")
            out += self._emit(Alert(
                "crit" if level == "alto" else "warn",
                f"{s.project}: Claude pide permiso para {tool}",
                f"{s.detail} · riesgo {level}: {why}", "permission", s.id, now, sound=True, desktop=True))
        elif ev == "Notification":
            ntype = data.get("notification_type") or data.get("matcher") or ""
            msg = data.get("message") or ""
            if ntype == "permission_prompt":
                s.state = "waiting"
                s.waiting_reason = s.waiting_reason or "permiso"
                out += self._fire(("perm-notif", s.id, s.turns, s.tools_used), Alert(
                    "warn", f"{s.project}: Claude espera tu permiso", short(msg, 120), "permission", s.id, now,
                    sound=True, desktop=True))
            elif ntype in ("idle_prompt", "agent_needs_input", "elicitation_dialog", "elicitation_url_dialog"):
                s.state = "waiting" if ntype != "idle_prompt" else "idle"
                s.waiting_reason = "tu respuesta"
                out += self._fire(("idle", s.id, s.turns, ntype), Alert(
                    "info", f"{s.project}: Claude espera tu respuesta", short(msg, 120), "waiting", s.id, now,
                    desktop=True))
            elif ntype == "agent_completed":
                out += self._emit(Alert("ok", "Agente en segundo plano terminó", short(msg, 120),
                                        "done", s.id, now, desktop=True))
            elif ntype.startswith("quota_auto_resume"):
                out += self._emit(Alert("info", "Claude retomó tras el límite" if ntype.endswith("fired")
                                        else "El límite se reinició", short(msg, 120), "usage", s.id, now))
        elif ev == "Stop":
            if data.get("stop_hook_active"):
                return out
            took = now - s.turn_started if s.turn_started else 0
            s.last_turn_s = took
            s.state = "done"
            s.tool = ""
            s.detail = ""
            s.waiting_reason = ""
            s.last_message = short(data.get("last_assistant_message"), 400)
            self._clear_pending(s.id)
            self.last_done_at = now
            bg = data.get("background_tasks") or []
            extra = f" · {len(bg)} tarea(s) en segundo plano" if bg else ""
            self._log(s, "✓", f"terminó en {fmt_duration(took)}{extra}", now, "ok")
            # Solo molestamos con sonido si la tarea fue larga (el usuario probablemente se fue).
            out += self._emit(Alert(
                "ok", f"{s.project}: Claude terminó ({fmt_duration(took)})",
                short(data.get("last_assistant_message"), 140), "done", s.id, now,
                sound=took >= 45, desktop=took >= 20))
        elif ev == "StopFailure":
            err = data.get("error", "unknown")
            s.state = "error"
            self.last_error_at = now
            self._log(s, "!", f"error de API: {err}", now, "crit")
            titles = {
                "rate_limit": "Llegaste al límite de uso",
                "authentication_failed": "Claude Code perdió la sesión",
                "billing_error": "Problema de facturación",
                "server_error": "Los servidores de Anthropic fallaron",
                "max_output_tokens": "La respuesta se cortó por largo",
            }
            body = short(data.get("error_details") or data.get("last_assistant_message"), 140)
            if err == "rate_limit" and self.usage.five_reset:
                body = f"Se reinicia {fmt_when(self.usage.five_reset, now)}. Deja tareas en la cola y Clawd las corre solo."
            out += self._emit(Alert("crit", f"{s.project}: {titles.get(err, 'Error de API')}", body,
                                    "error", s.id, now, sound=True, desktop=True))
        elif ev == "Interrupt":
            s.state = "idle"
            s.tool = ""
            self._clear_pending(s.id)
            self._log(s, "■", "interrumpido", now)
        elif ev == "SubagentStart":
            s.subagents += 1
            self._log(s, "⑂", f"subagente {data.get('agent_type', '')}", now)
        elif ev == "SubagentStop":
            s.subagents = max(0, s.subagents - 1)
        elif ev == "PreCompact":
            s.state = "compacting"
            self._log(s, "⇣", f"compactando ({data.get('trigger', 'auto')})", now)
        elif ev == "PostCompact":
            s.compactions += 1
            s.state = "thinking" if s.turn_started and s.state == "compacting" else "idle"
            if s.compactions >= self.cfg["compactions_suggest_clear"]:
                out += self._fire(("compact", s.id, s.compactions), Alert(
                    "info", f"{s.project} ya se compactó {s.compactions} veces",
                    "En sesiones muy largas Claude pierde precisión. Pídele un resumen del estado, "
                    "guárdalo en CLAUDE.md y abre una sesión nueva.", "context", s.id, now))
        elif ev == "SessionEnd":
            self._log(s, "■", f"sesión cerrada ({data.get('reason', '')})", now)
            self._clear_pending(s.id)
            self.sessions.pop(s.id, None)
        return out

    # ----- permisos desde la burbuja
    def add_pending(self, req_id: str, data: dict, now: float | None = None) -> dict:
        now = time.time() if now is None else now
        tool = data.get("tool_name", "")
        level, why = risk(tool, data.get("tool_input"), data.get("cwd"))
        item = {
            "id": req_id, "session_id": data.get("session_id"), "project": project_name(data.get("cwd")),
            "tool": tool, "detail": tool_detail(tool, data.get("tool_input")),
            "full": json.dumps(data.get("tool_input") or {}, ensure_ascii=False, indent=1)[:2000],
            "risk": level, "why": why, "ts": now,
            "suggestions": data.get("permission_suggestions") or [],
        }
        self.pending[req_id] = item
        return item

    def _clear_pending(self, session_id: str) -> None:
        for rid in [k for k, v in self.pending.items() if v.get("session_id") == session_id]:
            self.pending.pop(rid, None)

    # ----- salidas
    def prune(self, now: float | None = None) -> None:
        now = time.time() if now is None else now
        for sid in [k for k, s in self.sessions.items() if now - s.last > self.cfg["session_stale_s"]]:
            self.sessions.pop(sid, None)

    def mood(self, now: float | None = None) -> str | None:
        """Pose que debe tomar la mascota, o None si no hay nada de Claude Code."""
        now = time.time() if now is None else now
        if self.pending or any(s.state == "waiting" for s in self.sessions.values()):
            return "alert"
        if now - self.last_error_at < 60:
            return "sad"
        if now - self.last_done_at < 8:
            return "happy"
        if any(s.state in ("thinking", "tool", "compacting") for s in self.sessions.values()):
            return "code"
        u = self.usage
        if (u.five_pct or 0) >= self.cfg["usage_crit"]:
            return "worried"
        return None

    def headline(self, now: float | None = None) -> str:
        """Frase corta para la burbuja cuando Claude está trabajando.

        Ignora sesiones inactivas hace más de 10 minutos para no mostrar
        mensajes de hace tiempo.
        """
        now = time.time() if now is None else now
        active = [s for s in self.sessions.values()
                  if s.state in ("thinking", "tool", "compacting", "waiting")
                  and now - s.last <= 600]
        if not active:
            return ""
        s = max(active, key=lambda x: x.last)
        extra = f" (+{len(active) - 1} más)" if len(active) > 1 else ""
        if s.state == "waiting":
            return f"{s.project}: espera {s.waiting_reason or 'tu respuesta'}{extra}"
        if s.state == "compacting":
            return f"{s.project}: compactando contexto…{extra}"
        if s.state == "tool" and s.tool:
            return f"{s.project}: {s.tool} {s.detail}".strip() + extra
        took = fmt_duration(now - s.turn_started) if s.turn_started else ""
        return f"{s.project}: pensando… {took}".strip() + extra

    def snapshot(self, now: float | None = None) -> dict:
        now = time.time() if now is None else now
        u = self.usage
        return {
            "now": now,
            "sessions": sorted((s.to_dict() for s in self.sessions.values()), key=lambda d: -d["last"]),
            "usage": {"five_hour": u.five_pct, "five_reset": u.five_reset, "seven_day": u.week_pct,
                      "week_reset": u.week_reset, "updated": u.updated, "projection": u.projection(now)},
            "timeline": list(self.timeline)[-120:],
            "alerts": [a.to_dict() for a in list(self.alerts)[-30:]],
            "pending": list(self.pending.values()),
            "guard": {"stats": dict(self.guard_stats), "log": list(self.guard_log)[-40:]},
            "totals": {
                "cost": round(sum(s.cost for s in self.sessions.values()), 4),
                "lines_add": sum(s.lines_add for s in self.sessions.values()),
                "lines_del": sum(s.lines_del for s in self.sessions.values()),
                "active": sum(1 for s in self.sessions.values() if s.state in ("thinking", "tool", "compacting")),
                "waiting": sum(1 for s in self.sessions.values() if s.state == "waiting"),
            },
        }

    # ----- persistencia ligera (sobrevive a reinicios de la mascota)
    def save_usage(self, path: str) -> None:
        u = self.usage
        data = {"five_pct": u.five_pct, "five_reset": u.five_reset, "week_pct": u.week_pct,
                "week_reset": u.week_reset, "updated": u.updated, "samples": list(u.samples)[-60:]}
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(data, fh)
        os.replace(tmp, path)

    def load_usage(self, path: str) -> None:
        try:
            with open(path) as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            return
        u = self.usage
        u.five_pct, u.five_reset = data.get("five_pct"), data.get("five_reset")
        u.week_pct, u.week_reset = data.get("week_pct"), data.get("week_reset")
        u.updated = data.get("updated") or 0.0
        u.samples.extend(tuple(x) for x in data.get("samples") or [])
