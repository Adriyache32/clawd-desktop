"""Registro de apps de agentes de Clawd.

Soporta CLIs (claude, codex, opencode) y apps de escritorio/web (Claude web,
ChatGPT, Gemini, Perplexity y otras). Cada app declara su tipo, cómo se lanza
o qué URL tiene, y los permisos que pide.
"""
from __future__ import annotations

import json
import os
import shutil
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path



DATA = Path(__import__("os").environ.get("CLAWD_DATA",
     str(Path.home() / ".local" / "share" / "clawd")))
APPS_FILE = DATA / "agent_apps.json"

EXTRA_BIN_DIRS = (".npm-global/bin", ".opencode/bin", ".local/bin", ".cargo/bin")


def find_executable(command: str) -> str | None:
    """Localiza un CLI aunque el servicio systemd no traiga los binarios del usuario en PATH."""
    found = shutil.which(command)
    if found:
        return found
    home = Path.home()
    for rel in EXTRA_BIN_DIRS:
        candidate = home / rel / command
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


@dataclass
class AgentApp:
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    name: str = ""                 # nombre visible (Claude Code, ChatGPT, etc.)
    app_type: str = "cli"          # cli | web | desktop
    command: str = ""              # comando de lanzamiento (cli) o vacío
    url: str = ""                  # URL si es web/desktop
    icon: str = ""                 # ruta o emoji/icono
    description: str = ""
    permissions: list[str] = field(default_factory=list)  # permisos que pide
    installed: bool = False        # si el comando existe en PATH (solo cli)
    last_mission: str | None = None     # id de la última misión
    created: float = field(default_factory=time.time)
    enabled: bool = True

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "AgentApp":
        fields = set(AgentApp.__dataclass_fields__)
        return cls(**{k: v for k, v in d.items() if k in fields})


class AgentAppStore:
    """Registro persistente de apps de agentes."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or APPS_FILE
        self.apps: list[AgentApp] = []
        self._load()
        self._ensure_defaults()

    def _load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        for d in raw[-200:]:
            try:
                self.apps.append(AgentApp.from_dict(d))
            except (TypeError, ValueError):
                continue

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps([a.to_dict() for a in self.apps[-200:]],
                                  ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def _ensure_defaults(self) -> None:
        """Apps conocidas si el registro está vacío."""
        if self.apps:
            return
        defaults = [
            AgentApp(name="Claude Code", app_type="cli", command="claude",
                     description="Agente de código de Anthropic",
                     permissions=["files:read", "files:write", "shell:execute", "commands:approve"]),
            AgentApp(name="Codex", app_type="cli", command="codex",
                     description="Agente de código de OpenAI",
                     permissions=["files:read", "files:write", "shell:execute", "commands:approve"]),
            AgentApp(name="OpenCode", app_type="cli", command="opencode",
                     description="Agente de código de OpenCode",
                     permissions=["files:read", "files:write", "shell:execute", "commands:approve"]),
            AgentApp(name="Claude (web)", app_type="web",
                     url="https://claude.ai",
                     description="Claud en el navegador",
                     permissions=["files:read", "network:access"]),
            AgentApp(name="ChatGPT", app_type="web",
                     url="https://chat.openai.com",
                     description="Asistente de OpenAI",
                     permissions=["files:read", "network:access"]),
            AgentApp(name="Gemini", app_type="web",
                     url="https://gemini.google.com",
                     description="Modelo de Google",
                     permissions=["files:read", "network:access"]),
            AgentApp(name="Perplexity", app_type="web",
                     url="https://perplexity.ai",
                     description="Motor de respuestas con citas",
                     permissions=["files:read", "network:access"]),
        ]
        for a in defaults:
            if not self.get(a.name):
                a.installed = shutil.which(a.command) is not None if a.command else True
                self.apps.append(a)
        self.save()

    def get(self, name: str) -> AgentApp | None:
        return next((a for a in self.apps if a.name == name), None)

    def get_by_id(self, app_id: str) -> AgentApp | None:
        return next((a for a in self.apps if a.id == app_id), None)

    def list_all(self) -> list[AgentApp]:
        return list(self.apps)

    def add(self, app: AgentApp) -> AgentApp:
        if self.get(app.name):
            raise ValueError(f"Ya existe una app llamada «{app.name}»")
        if app.app_type == "cli" and app.command:
            app.installed = shutil.which(app.command) is not None
        else:
            app.installed = bool(app.url)
        self.apps.append(app)
        self.save()
        return app

    def remove(self, name: str) -> bool:
        before = len(self.apps)
        self.apps = [a for a in self.apps if a.name != name]
        if len(self.apps) < before:
            self.save()
            return True
        return False

    def update(self, app: AgentApp) -> None:
        for i, a in enumerate(self.apps):
            if a.id == app.id:
                self.apps[i] = app
                self.save()
                return
        self.add(app)

    def enable(self, name: str, enabled: bool = True) -> None:
        a = self.get(name)
        if a:
            a.enabled = enabled
            self.save()

    def refresh_installed(self) -> None:
        for a in self.apps:
            if a.app_type == "cli" and a.command:
                a.installed = find_executable(a.command) is not None

    def stats(self) -> dict:
        total = len(self.apps)
        enabled = sum(1 for a in self.apps if a.enabled)
        installed = sum(1 for a in self.apps if a.installed)
        return {"total": total, "enabled": enabled, "installed": installed}
