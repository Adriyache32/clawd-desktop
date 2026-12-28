"""Registro de agentes que Clawd puede vigilar.

Cada agente declara cómo se detecta y cómo se conecta. Solo Claude Code
necesita escribir configuración (hooks y statusline); OpenCode y Codex se leen
desde sus propios archivos locales, sin tocarlos.
"""
from __future__ import annotations

import json
import os
import shutil
import time
from dataclasses import dataclass
from pathlib import Path

HOME = Path.home()
MARKER = "clawd"


def claude_settings() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or HOME / ".claude") / "settings.json"


def opencode_db() -> Path:
    base = Path(os.environ.get("XDG_DATA_HOME") or HOME / ".local" / "share")
    return base / "opencode" / "opencode.db"


def codex_sessions() -> Path:
    return Path(os.environ.get("CODEX_HOME") or HOME / ".codex")


@dataclass(frozen=True)
class Agent:
    key: str
    name: str
    kind: str          # hooks | sqlite | sessions
    path: Path
    exe: str
    detail: str

    def installed(self) -> bool:
        return bool(shutil.which(self.exe)) or self.path.exists()

    def connected(self) -> bool:
        if self.kind == "hooks":
            try:
                data = json.loads(self.path.read_text())
            except (OSError, ValueError):
                return False
            hooks = data.get("hooks") or {}
            return any(MARKER in str(h.get("command", ""))
                       for groups in hooks.values() for g in groups for h in g.get("hooks", []))
        if self.kind == "sqlite":
            return self.path.is_file()
        if (self.path / "session_index.jsonl").is_file():
            return True
        sessions = self.path / "sessions"
        try:
            return sessions.is_dir() and any(sessions.rglob("*.jsonl"))
        except OSError:
            return False


AGENTS: dict[str, Agent] = {
    "claude": Agent("claude", "Claude Code", "hooks", claude_settings(), "claude",
                    "hooks y statusline en settings.json (con respaldo)"),
    "opencode": Agent("opencode", "OpenCode", "sqlite", opencode_db(), "opencode",
                      "lectura de su base local, sin tocar su configuración"),
    "codex": Agent("codex", "Codex", "sessions", codex_sessions(), "codex",
                   "lectura de sus sesiones JSONL, sin tocar su configuración"),
}


def get(key: str) -> Agent:
    try:
        return AGENTS[key]
    except KeyError:
        raise KeyError(f"agente desconocido: {key}. Usa: {', '.join(AGENTS)}") from None


def detect_all() -> dict[str, bool]:
    return {key: agent.installed() for key, agent in AGENTS.items()}


def state(key: str) -> dict:
    agent = get(key)
    return {"agent": agent.key, "name": agent.name, "kind": agent.kind,
            "path": str(agent.path), "detail": agent.detail,
            "installed": agent.installed(), "connected": agent.connected()}


def mark(key: str, connected: bool) -> None:
    """Deja constancia en la configuración de Clawd de qué agentes se conectaron."""
    from clawd import bridge
    cfg = bridge.load_config()
    agents = cfg.setdefault("agents", {})
    if connected:
        agents[key] = time.time()
    else:
        agents.pop(key, None)
    bridge.save_config(cfg)
