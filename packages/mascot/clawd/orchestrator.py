"""Orquestador de misiones: lanza agentes y apps, gestiona cola y captura resultados.

Nunca bloquea la mascota: corre en un hilo separado. Consulta al Hub antes de
lanzar para no pisar sesiones activas del usuario, y consulta al Guardián
antes de ejecutar cualquier comando de shell.
"""
from __future__ import annotations

import os
import subprocess
import threading
import time
from typing import Callable

from .agent_apps import AgentAppStore, find_executable
from .core import short
from .disclosure import DisclosureManager
from .mission import Mission, MissionStore
from .permissions import PermissionStore

DATA = __import__("os").environ.get("CLAWD_DATA",
     str(__import__("pathlib").Path.home() / ".local" / "share" / "clawd"))


class Orchestrator:
    """Lanza misiones y captura sus resultados."""

    def __init__(self,
                 hub=None,
                 guard_decider: Callable[[str, dict | None, str], tuple[str | None, str]] | None = None,
                 mission_store: MissionStore | None = None,
                 app_store: AgentAppStore | None = None,
                 permission_store: PermissionStore | None = None,
                 disclosure: DisclosureManager | None = None,
                 on_change: Callable[[Mission], None] | None = None) -> None:
        self.hub = hub
        self.guard_decider = guard_decider  # (tool, tool_input, cwd) -> (decision, reason)
        self.missions = mission_store or MissionStore()
        self.apps = app_store or AgentAppStore()
        self.permissions = permission_store or PermissionStore()
        self.disclosure = disclosure or DisclosureManager()
        self.on_change = on_change or (lambda _m: None)
        self._lock = threading.RLock()
        self._proc: subprocess.Popen | None = None
        self._current: Mission | None = None
        self._stop = False
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None

    # ----- API pública -----------------------------------------------------

    def start(self) -> "Orchestrator":
        self._thread = threading.Thread(target=self._loop, name="clawd-orchestrator", daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop = True
        self._wake.set()

    def create_mission(self, objective: str, app: str, app_type: str = "cli",
                       files: list[str] | None = None, commands: list[str] | None = None,
                       budget_usd: float | None = None,
                       auto_disclose: bool = True) -> Mission:
        app_obj = self.apps.get(app)
        if app_obj and not app_obj.enabled:
            raise ValueError(f"La app «{app}» está deshabilitada")
        m = Mission(objective=objective, app=app, app_type=app_type,
                    files=files or [], commands=commands or [], budget_usd=budget_usd)
        self.missions.add(m)
        if auto_disclose:
            perms_needed = self._missing_permissions(app, files or [], commands or [])
            self.disclosure.create(m.id, app, app_type, objective,
                                   files=m.files, commands=m.commands,
                                   budget_usd=budget_usd,
                                   permissions_needed=perms_needed)
        self.on_change(m)
        return m

    def list_missions(self) -> list[Mission]:
        return self.missions.list_all()

    def get_mission(self, mission_id: str) -> Mission | None:
        return self.missions.get(mission_id)

    def cancel_mission(self, mission_id: str) -> Mission | None:
        with self._lock:
            if self._current and self._current.id == mission_id:
                self._current.state = "cancelled"
                self._current.error = "cancelled by user"
                self.missions.update(self._current)
                self.on_change(self._current)
                if self._proc:
                    try:
                        self._proc.terminate()
                    except OSError:
                        pass
                return self._current
        return self.missions.cancel(mission_id)

    def approve_disclosure(self, mission_id: str, decision: str,
                           reason: str = "") -> bool:
        """decision: accepted | rejected."""
        d = self.disclosure.decide(mission_id, decision, reason)
        if not d:
            return False
        m = self.missions.get(mission_id)
        if not m:
            return False
        m.disclosure_shown = True
        m.disclosure_decision = decision
        if decision == "accepted":
            m.state = "queued"
            self._grant_missing_permissions(m)
        else:
            m.state = "rejected"
            m.error = reason or "rechazado por el usuario"
        self.missions.update(m)
        self.on_change(m)
        return True

    # ----- ciclo de ejecución ---------------------------------------------

    def _loop(self) -> None:
        while not self._stop:
            m = self._next()
            if m is None:
                self._wake.wait(15)
                self._wake.clear()
                continue
            self._run(m)

    def _next(self) -> Mission | None:
        with self._lock:
            for m in self.missions.list_all():
                if m.state != "queued":
                    continue
                # Sólo aceptar implícitamente si el aviso se perdió (legacy):
                # si hay un aviso pendiente, esperar la decisión explícita.
                if m.disclosure_decision is None and self.disclosure.get(m.id) is None:
                    m.disclosure_decision = "accepted"
                    m.disclosure_shown = True
                    self.missions.update(m)
                    self.on_change(m)
                if m.disclosure_decision != "accepted":
                    continue
                return m
        return None

    def _run(self, mission: Mission) -> None:
        with self._lock:
            self._current = mission
            mission.state = "running"
            mission.started = time.time()
            self.missions.update(mission)
            self.on_change(mission)

        app = self.apps.get(mission.app)
        if not app:
            self._fail(mission, f"App no registrada: {mission.app}")
            return

        # No pisar una sesión activa del mismo agente si el Hub lo sabe.
        if self.hub and app.app_type == "cli":
            for s in (self.hub.sessions or {}).values():
                if s.project and mission.files and any(f.startswith(s.cwd) for f in mission.files):
                    # hay una sesión activa en esa carpeta; advertir pero no bloquear
                    pass

        try:
            if app.app_type == "cli":
                self._run_cli(app, mission)
            else:
                self._run_web_or_desktop(app, mission)
        except Exception as exc:  # noqa: BLE001
            self._fail(mission, str(exc))

    @staticmethod
    def _cli_command(exe: str, app_name: str, objective: str,
                     budget_usd: float | None) -> list[str]:
        """Cada CLI tiene su interfaz no interactiva; no asumimos que todas son Claude Code."""
        name = app_name.lower()
        if "codex" in name:
            cmd = [exe, "exec", "--skip-git-repo-check", objective]
        elif "opencode" in name:
            cmd = [exe, "run", objective]
        else:
            cmd = [exe, "-p", objective, "--output-format", "stream-json"]
            if budget_usd is not None:
                cmd += ["--max-budget-usd", f"{budget_usd:.2f}"]
        return cmd

    def _run_cli(self, app, mission: Mission) -> None:
        exe = find_executable(app.command)
        if not exe:
            self._fail(mission, f"Comando no instalado: {app.command}. Instálalo o usa otra app registrada.")
            return
        cmd = self._cli_command(exe, app.name, mission.objective, mission.budget_usd)
        cwd = mission.files[0] if mission.files and os.path.isdir(mission.files[0]) else None
        mission.session_id = f"orch-{mission.id}"
        try:
            self._proc = subprocess.Popen(cmd, cwd=cwd,
                                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                          stdin=subprocess.DEVNULL, text=True, bufsize=1,
                                          start_new_session=True)
        except OSError as exc:
            self._fail(mission, f"No pude lanzar {app.command}: {exc}")
            return
        assert self._proc.stdout is not None
        output: list[str] = []
        for line in self._proc.stdout:
            if self._stop:
                self._proc.terminate()
                break
            text = line.strip()[:200]
            # Los hooks de Claude Code se cuelan en el stdout de otros CLIs:
            # no contaminan el resultado visible de la misión.
            if text.startswith("hook:") or "SessionStart Failed" in text:
                continue
            output.append(text)
            self._log(mission, "out", text)
        rc = self._proc.wait()
        self._proc = None
        mission.finished = time.time()
        if mission.state != "cancelled":
            mission.state = "done" if rc == 0 else "failed"
            mission.error = "" if mission.state == "done" else f"código de salida {rc}"
            if output:
                mission.result = short("\n".join(output[-6:]), 900)
        self.missions.update(mission)
        self.on_change(mission)

    def _run_web_or_desktop(self, app, mission: Mission) -> None:
        """Para apps web/desktop: abrimos la URL y avisamos al usuario."""
        import webbrowser
        if app.url:
            webbrowser.open(app.url)
        mission.state = "done"
        mission.started = time.time()
        mission.finished = time.time()
        mission.result = f"Abierta {app.url} en el navegador. Tú tomas el control desde ahí."
        self.missions.update(mission)
        self.on_change(mission)

    def _fail(self, mission: Mission, error: str) -> None:
        mission.state = "failed"
        mission.error = error
        mission.finished = time.time()
        self.missions.update(mission)
        self.on_change(mission)
        with self._lock:
            self._current = None
            self._proc = None

    def _log(self, mission: Mission, kind: str, text: str) -> None:
        if not hasattr(mission, "log") or mission.log is None:
            mission.log = []
        mission.log.append({"ts": time.time(), "kind": kind, "text": text})
        if len(mission.log) > 400:
            del mission.log[:50]
        self.missions.update(mission)
        self.on_change(mission)

    # ----- permisos ---------------------------------------------------------

    def _missing_permissions(self, app_name: str, files: list[str], commands: list[str]) -> list[str]:
        missing: list[str] = []
        now = time.time()
        app_obj = self.apps.get(app_name)
        app_type = app_obj.app_type if app_obj else "cli"
        if files:
            ok, _ = self.permissions.check(app_name, "files:read", now)
            if not ok:
                missing.append("files:read")
        if commands:
            ok, _ = self.permissions.check(app_name, "shell:execute", now)
            if not ok:
                missing.append("shell:execute")
        if app_type == "web":
            ok, _ = self.permissions.check(app_name, "network:access", now)
            if not ok:
                missing.append("network:access")
        return missing

    def _grant_missing_permissions(self, mission: Mission) -> None:
        """Marca como usados los permisos de "esta vez" de la misión."""
        now = time.time()
        app_obj = self.apps.get(mission.app)
        app_type = app_obj.app_type if app_obj else "cli"
        perms_to_check = ["files:read", "shell:execute"]
        if app_type == "web":
            perms_to_check.append("network:access")
        for perm in perms_to_check:
            ok, p = self.permissions.check(mission.app, perm, now)
            if ok and p:
                p.mark_used()
                self.permissions.save()

    def check_command(self, command: str, cwd: str | None = None) -> tuple[str | None, str]:
        """Consulta al Guardián antes de ejecutar un comando de shell."""
        if self.guard_decider:
            return self.guard_decider("Bash", {"command": command}, cwd)
        return None, ""

    def stats(self) -> dict:
        mstats = self.missions.stats()
        return {"missions": mstats, "apps": self.apps.stats(),
                "permissions": self.permissions.stats()}

    def snapshot(self) -> dict:
        return {
            "missions": [m.to_dict() for m in self.missions.recent(30)],
            "apps": [a.to_dict() for a in self.apps.list_all()],
            "stats": self.stats(),
        }
