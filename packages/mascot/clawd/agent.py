"""Agente independiente: cola de tareas que ejecuta Claude Code sin supervisión.

Cada tarea corre `claude -p` en la carpeta que elijas, con salida stream-json
para mostrar el progreso en vivo. Pensado para trabajo real:

- modos de permiso explícitos (plan = solo propone, edit = edita archivos,
  auto = el clasificador de Claude Code decide cada acción)
- tope de gasto por tarea (--max-budget-usd)
- rama git aparte para revisar el diff antes de mezclar
- programar para "cuando se reinicie el límite de 5 horas"
- historial persistente en ~/.local/share/clawd/tasks.json
- modo revisión: antes de correr, varias IA proponen un plan; al terminar,
  revisan el diff y dan un veredicto (con modelos gratuitos: no gasta tu límite)
"""
from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable

from .core import short, tool_detail

DATA = Path(os.environ.get("CLAWD_DATA", Path.home() / ".local" / "share" / "clawd"))
MODES = {
    "plan": ("plan", "Solo planifica: lee el código y propone cambios, no toca nada."),
    "edit": ("acceptEdits", "Edita archivos del proyecto; comandos fuera de lo básico se deniegan."),
    "auto": ("auto", "El clasificador de Claude Code revisa cada acción; lo riesgoso se deniega."),
}
SYSTEM_NOTE = (
    "Estás corriendo sin supervisión, lanzado desde Clawd (compañero de escritorio). "
    "Nadie puede responder preguntas: si falta información, toma la opción más segura y anótalo. "
    "Al final responde en español con: 1) qué hiciste, 2) archivos cambiados, 3) qué debe revisar el humano."
)


@dataclass
class Task:
    prompt: str
    cwd: str
    mode: str = "edit"
    model: str = ""
    budget: float | None = 2.0
    branch: bool = True
    schedule: str = "now"          # now | reset
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    status: str = "queued"         # queued | running | done | failed | cancelled
    created: float = field(default_factory=time.time)
    started: float = 0.0
    finished: float = 0.0
    log: list = field(default_factory=list)
    result: str = ""
    error: str = ""
    cost: float = 0.0
    turns: int = 0
    session_id: str = ""
    branch_name: str = ""
    diffstat: str = ""
    denials: int = 0
    council: bool = False
    council_plan: str = ""
    review: str = ""

    @property
    def title(self) -> str:
        return short(self.prompt, 60)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["title"] = self.title
        return d


def slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower().encode("ascii", "ignore").decode()).strip("-")
    return s[:32] or "tarea"


def build_command(task: Task, claude: str) -> list[str]:
    mode = MODES.get(task.mode, MODES["edit"])[0]
    prompt = task.prompt
    if task.council_plan:
        prompt += ("\n\nUn consejo de revisores propuso este plan. Úsalo como guía, corrígelo si ves algo mejor:\n"
                   + task.council_plan)
    cmd = [claude, "-p", prompt, "--output-format", "stream-json", "--verbose",
           "--permission-mode", mode, "--append-system-prompt", SYSTEM_NOTE,
           "--name", f"clawd: {task.title}"]
    if task.model:
        cmd += ["--model", task.model]
    if task.budget:
        cmd += ["--max-budget-usd", f"{float(task.budget):.2f}"]
    return cmd


def parse_event(line: str) -> list[tuple[str, str]] | dict | None:
    """Convierte una línea stream-json en entradas de log [(tipo, texto)] o el resultado final (dict)."""
    try:
        ev = json.loads(line)
    except ValueError:
        return [("raw", short(line, 200))] if line.strip() else None
    t = ev.get("type")
    if t == "result":
        return ev
    if t == "system":
        if ev.get("subtype") == "init":
            return [("init", f"sesión {ev.get('session_id', '')[:8]} · modelo {ev.get('model', '')}")]
        if ev.get("subtype") == "api_retry":
            return [("warn", "reintentando la API…")]
        if ev.get("subtype") == "permission_denied" or "denied" in str(ev.get("subtype", "")):
            return [("deny", "acción denegada por el modo de permisos")]
        return None
    out = []
    msg = ev.get("message") or {}
    for block in msg.get("content") or []:
        if not isinstance(block, dict):
            continue
        bt = block.get("type")
        if t == "assistant" and bt == "text" and block.get("text", "").strip():
            out.append(("text", short(block["text"], 400)))
        elif t == "assistant" and bt == "tool_use":
            name = block.get("name", "")
            out.append(("tool", f"{name} {tool_detail(name, block.get('input'))}".strip()))
        elif t == "user" and bt == "tool_result" and block.get("is_error"):
            content = block.get("content")
            if isinstance(content, list):
                content = " ".join(c.get("text", "") for c in content if isinstance(c, dict))
            out.append(("error", short(content, 200)))
    return out or None


class TaskQueue:
    def __init__(self, on_change: Callable[[Task], None] | None = None,
                 can_run_reset: Callable[[], bool] | None = None,
                 claude: str | None = None, path: Path | None = None, council=None) -> None:
        self.path = path or DATA / "tasks.json"
        self.claude = claude or os.environ.get("CLAWD_CLAUDE") or shutil.which("claude") or ""
        self.on_change = on_change or (lambda _t: None)
        self.can_run_reset = can_run_reset or (lambda: True)
        self.tasks: list[Task] = []
        self._proc: subprocess.Popen | None = None
        self._current: Task | None = None
        self._lock = threading.RLock()
        self._wake = threading.Event()
        self._stop = False
        self._council = council      # inyectable en tests; por defecto clawd.council
        self.load()

    # ----- persistencia
    def load(self) -> None:
        try:
            raw = json.loads(self.path.read_text())
        except (OSError, ValueError):
            return
        fields = set(Task.__dataclass_fields__)
        for d in raw:
            t = Task(**{k: v for k, v in d.items() if k in fields})
            if t.status == "running":      # la mascota se cerró en medio de la tarea
                t.status, t.error = "failed", "Clawd se cerró mientras corría"
            self.tasks.append(t)

    def save(self) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            data = [t.to_dict() for t in self.tasks[-100:]]
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1))
        tmp.replace(self.path)

    # ----- API
    def add(self, task: Task) -> Task:
        if not os.path.isdir(task.cwd):
            raise ValueError(f"La carpeta no existe: {task.cwd}")
        if not task.prompt.strip():
            raise ValueError("Escribe qué quieres que haga Claude")
        with self._lock:
            self.tasks.append(task)
        self.save()
        self.on_change(task)
        self._wake.set()
        return task

    def cancel(self, task_id: str) -> None:
        with self._lock:
            t = self.get(task_id)
            if not t:
                return
            if t.status == "queued":
                t.status = "cancelled"
            elif t.status == "running" and self._proc:
                try:
                    os.killpg(self._proc.pid, signal.SIGTERM)
                except OSError:
                    pass
                t.status = "cancelled"
        self.save()
        self.on_change(t)

    def retry(self, task_id: str) -> Task | None:
        t = self.get(task_id)
        if not t:
            return None
        return self.add(Task(prompt=t.prompt, cwd=t.cwd, mode=t.mode, model=t.model,
                             budget=t.budget, branch=t.branch, council=t.council))

    def remove(self, task_id: str) -> None:
        with self._lock:
            self.tasks = [t for t in self.tasks if t.id != task_id or t.status == "running"]
        self.save()

    def get(self, task_id: str) -> Task | None:
        return next((t for t in self.tasks if t.id == task_id), None)

    def start(self) -> "TaskQueue":
        threading.Thread(target=self._loop, name="clawd-agent", daemon=True).start()
        return self

    def stop(self) -> None:
        self._stop = True
        self._wake.set()

    # ----- ejecución
    def _next(self) -> Task | None:
        with self._lock:
            for t in self.tasks:
                if t.status != "queued":
                    continue
                if t.schedule == "reset" and not self.can_run_reset():
                    continue
                return t
        return None

    def _loop(self) -> None:
        while not self._stop:
            task = self._next()
            if task is None:
                self._wake.wait(15)
                self._wake.clear()
                continue
            self.run(task)

    def _log(self, task: Task, kind: str, text: str) -> None:
        task.log.append({"ts": time.time(), "kind": kind, "text": text})
        if len(task.log) > 400:
            del task.log[:50]
        self.on_change(task)

    def _git(self, task: Task, *args: str) -> str:
        try:
            res = subprocess.run(["git", *args], cwd=task.cwd, capture_output=True, text=True, timeout=20)
            return res.stdout.strip() if res.returncode == 0 else ""
        except (OSError, subprocess.TimeoutExpired):
            return ""

    # ----- consejo
    def _council_mod(self):
        if self._council is None:
            from . import council
            self._council = council
        return self._council

    def _council_plan(self, task: Task) -> None:
        C = self._council_mod()
        members = C.pick_members()
        if len(members) < 2:
            self._log(task, "warn", "Revisión (omitido): " + C.NEEDS_MORE)
            return
        self._log(task, "consejo", f"La revisión ({len(members)} modelos) está preparando un plan…")
        files = self._git(task, "ls-files") or ""
        out = C.plan(task.prompt, "\n".join(files.splitlines()[:200]), members)
        if out.get("synthesis"):
            task.council_plan = C.sections(out["synthesis"]).get("RESPUESTA") or out["synthesis"]
            self._log(task, "consejo", "Plan de la revisión: " + short(task.council_plan, 400))
        else:
            self._log(task, "warn", "La revisión no respondió: " + short(out.get("error", ""), 200))

    def _council_review(self, task: Task) -> None:
        C = self._council_mod()
        members = C.pick_members()
        if len(members) < 2:
            return
        self._log(task, "consejo", "La revisión está revisando el resultado…")
        diff = self._git(task, "diff", "HEAD") or ""
        out = C.review(task.prompt, task.result, diff, members)
        if out.get("synthesis"):
            task.review = out["synthesis"]
            verdict = next((ln for ln in task.review.splitlines() if "VEREDICTO" in ln.upper()), "")
            self._log(task, "consejo", "Revisión: " + short(verdict or task.review, 300))

    def run(self, task: Task) -> Task:
        if not self.claude:
            task.status, task.error = "failed", "No encontré el comando `claude`. Instala Claude Code primero."
            self.save(); self.on_change(task)
            return task
        task.status, task.started = "running", time.time()
        self._current = task
        self._log(task, "info", f"Iniciando en {task.cwd} · modo {task.mode}"
                  + (f" · tope US${task.budget:.2f}" if task.budget else ""))
        if task.branch and self._git(task, "rev-parse", "--is-inside-work-tree") == "true":
            name = f"clawd/{slug(task.prompt)}-{task.id[:4]}"
            if self._git(task, "switch", "-c", name) is not None and self._git(task, "branch", "--show-current") == name:
                task.branch_name = name
                self._log(task, "info", f"Rama nueva: {name}")
        if task.council:
            self._council_plan(task)
        try:
            self._proc = subprocess.Popen(build_command(task, self.claude), cwd=task.cwd, stdout=subprocess.PIPE,
                                          stderr=subprocess.PIPE, stdin=subprocess.DEVNULL, text=True,
                                          bufsize=1, start_new_session=True)
        except OSError as exc:
            task.status, task.error = "failed", str(exc)
            self.save(); self.on_change(task)
            return task
        result = None
        assert self._proc.stdout is not None
        for line in self._proc.stdout:
            parsed = parse_event(line)
            if isinstance(parsed, dict):
                result = parsed
            elif parsed:
                for kind, text in parsed:
                    if kind == "init":
                        try:
                            task.session_id = json.loads(line).get("session_id", "")
                        except ValueError:
                            pass
                    self._log(task, kind, text)
        self._proc.wait()
        stderr = (self._proc.stderr.read() if self._proc.stderr else "") or ""
        for pipe in (self._proc.stdout, self._proc.stderr):
            if pipe:
                pipe.close()
        code = self._proc.returncode
        self._proc = None
        task.finished = time.time()
        if result:
            task.result = str(result.get("result") or "")
            task.cost = float(result.get("total_cost_usd") or 0)
            task.turns = int(result.get("num_turns") or 0)
            task.denials = len(result.get("permission_denials") or [])
            task.session_id = result.get("session_id") or task.session_id
        if task.status != "cancelled":
            ok = code == 0 and result is not None and not result.get("is_error")
            task.status = "done" if ok else "failed"
            if not ok:
                task.error = short((result or {}).get("result") or stderr or f"código de salida {code}", 300)
        if task.branch_name:
            task.diffstat = self._git(task, "diff", "--stat", "HEAD")
            untracked = self._git(task, "ls-files", "--others", "--exclude-standard")
            if untracked:
                task.diffstat += f"\n{len(untracked.splitlines())} archivo(s) nuevo(s)"
        if task.council and task.status == "done":
            self._council_review(task)
        self._log(task, "done" if task.status == "done" else "error",
                  {"done": "Tarea terminada", "failed": "La tarea falló", "cancelled": "Cancelada"}[task.status])
        self._current = None
        self.save()
        self.on_change(task)
        return task
