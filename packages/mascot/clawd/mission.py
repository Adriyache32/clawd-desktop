"""Modelo de misión: encarga una tarea a un agente o app de Clawd.

Cada misión tiene un objetivo, el agente/app a usar, archivos y comandos
permitidos, un presupuesto en USD y un estado que avanza por el ciclo de
vida. Se persiste en ~/.local/share/clawd/missions.json para sobrevivir a
reinicios de la mascota.
"""
from __future__ import annotations

import json
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent.parent / "data"  # noqa: E402 (se sobreescribe abajo)
DATA = Path(__import__("os").environ.get("CLAWD_DATA",
     str(Path.home() / ".local" / "share" / "clawd")))
MISSIONS_FILE = DATA / "missions.json"

STATES = ("queued", "running", "done", "failed", "cancelled", "rejected")
APP_TYPES = ("cli", "web", "desktop")

PERMISSION_FILES = "files:read"
PERMISSION_WRITE_FILES = "files:write"
PERMISSION_SHELL = "shell:execute"
PERMISSION_NET = "network:access"
PERMISSION_APPROVE = "commands:approve"

ALL_PERMISSIONS = (
    PERMISSION_FILES,
    PERMISSION_WRITE_FILES,
    PERMISSION_SHELL,
    PERMISSION_NET,
    PERMISSION_APPROVE,
)


@dataclass
class Mission:
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    objective: str = ""
    app: str = ""                 # nombre de la app/agente registrada
    app_type: str = "cli"         # cli | web | desktop
    files: list[str] = field(default_factory=list)   # archivos que puede tocar
    commands: list[str] = field(default_factory=list)  # comandos de shell permitidos
    budget_usd: float | None = None
    state: str = "queued"         # queued | running | done | failed | cancelled | rejected
    created: float = field(default_factory=time.time)
    started: float = 0.0
    finished: float = 0.0
    result: str = ""
    error: str = ""
    cost_usd: float = 0.0
    turn_count: int = 0
    session_id: str = ""
    disclosure_shown: bool = False
    disclosure_decision: str | None = None  # accepted | rejected | pending
    permissions_checked: bool = False

    @property
    def title(self) -> str:
        from .core import short
        return short(self.objective, 60) or "Misión sin título"

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Mission":
        fields = set(Mission.__dataclass_fields__)
        return cls(**{k: v for k, v in d.items() if k in fields})


class MissionStore:
    """Persistencia ligera de misiones."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or MISSIONS_FILE
        self.missions: list[Mission] = []
        self._load()

    def _load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        for d in raw[-200:]:
            try:
                self.missions.append(Mission.from_dict(d))
            except (TypeError, ValueError):
                continue

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps([m.to_dict() for m in self.missions[-200:]],
                                  ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def add(self, mission: Mission) -> Mission:
        self.missions.append(mission)
        self.save()
        return mission

    def get(self, mission_id: str) -> Mission | None:
        return next((m for m in self.missions if m.id == mission_id), None)

    def list_all(self) -> list[Mission]:
        return list(self.missions)

    def update(self, mission: Mission) -> None:
        for i, m in enumerate(self.missions):
            if m.id == mission.id:
                self.missions[i] = mission
                self.save()
                return
        self.add(mission)

    def remove(self, mission_id: str) -> None:
        self.missions = [m for m in self.missions if m.id != mission_id or m.state == "running"]
        self.save()

    def cancel(self, mission_id: str) -> Mission | None:
        m = self.get(mission_id)
        if not m:
            return None
        if m.state == "queued":
            m.state = "cancelled"
        elif m.state == "running":
            m.state = "cancelled"
            m.error = "cancelled by user"
        self.update(m)
        return m

    def recent(self, limit: int = 20) -> list[Mission]:
        return sorted(self.missions, key=lambda m: m.created, reverse=True)[:limit]

    def by_state(self, state: str) -> list[Mission]:
        return [m for m in self.missions if m.state == state]

    def total_cost(self) -> float:
        return round(sum(m.cost_usd for m in self.missions), 4)

    def stats(self) -> dict:
        out: dict[str, int] = {s: 0 for s in STATES}
        for m in self.missions:
            out[m.state] = out.get(m.state, 0) + 1
        return out
