"""Aviso de capacidades: qué hará una misión antes de ejecutarla.

Se persiste en ~/.local/share/clawd/disclosures.json para que los avisos
pendientes y las decisiones sobrevivan a un reinicio de la mascota.
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable


@dataclass
class Disclosure:
    mission_id: str
    app: str
    app_type: str
    objective: str
    files: list[str] = field(default_factory=list)
    commands: list[str] = field(default_factory=list)
    budget_usd: float | None = None
    permissions_needed: list[str] = field(default_factory=list)  # permisos sin decisión previa
    ts: float = field(default_factory=time.time)
    decision: str | None = None  # accepted | rejected | pending
    decided_at: float | None = None
    reason: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Disclosure":
        known = {k: v for k, v in d.items() if k in cls.__dataclass_fields__}
        return cls(**known)

    def summary(self) -> str:
        parts = [f"{self.app} quiere: {self.objective}"]
        if self.files:
            parts.append("archivos: " + ", ".join(self.files))
        if self.commands:
            parts.append("comandos: " + ", ".join(self.commands))
        if self.budget_usd is not None:
            parts.append(f"límite ${self.budget_usd:g}")
        if self.permissions_needed:
            parts.append("permisos: " + ", ".join(self.permissions_needed))
        return " · ".join(parts)


class DisclosureManager:
    """Gestiona avisos de capacidades y espera la decisión del usuario.

    `on_show` se llama para mostrar el aviso (burbuja/notificación/panel).
    `on_decision` se llama cuando el usuario acepta o rechaza.
    """

    def __init__(self,
                 on_show: Callable[[Disclosure], None] | None = None,
                 on_decision: Callable[[Disclosure], None] | None = None,
                 path: Path | str | None = None) -> None:
        self.on_show = on_show
        self.on_decision = on_decision
        self.path = Path(path) if path else (Path(os.environ.get("CLAWD_DATA",
                        str(Path.home() / ".local" / "share" / "clawd"))) / "disclosures.json")
        self.pending: dict[str, Disclosure] = {}
        self.history: list[Disclosure] = []
        self._load()

    def _load(self) -> None:
        try:
            data = json.loads(self.path.read_text())
        except (OSError, ValueError):
            return
        for item in data.get("history", [])[-100:]:
            try:
                d = Disclosure.from_dict(item)
                self.history.append(d)
                if d.decision in (None, "pending"):
                    self.pending[d.mission_id] = d
            except (TypeError, ValueError):
                continue

    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"history": [d.to_dict() for d in self.history[-100:]]},
                                      indent=1, ensure_ascii=False))
            os.replace(tmp, self.path)
        except OSError:
            pass

    def create(self, mission_id: str, app: str, app_type: str, objective: str,
               files: list[str] | None = None, commands: list[str] | None = None,
               budget_usd: float | None = None,
               permissions_needed: list[str] | None = None) -> Disclosure:
        d = Disclosure(mission_id=mission_id, app=app, app_type=app_type,
                       objective=objective, files=files or [], commands=commands or [],
                       budget_usd=budget_usd,
                       permissions_needed=permissions_needed or [])
        self.pending[d.mission_id] = d
        self.history.append(d)
        self._save()
        if self.on_show:
            self.on_show(d)
        return d

    def decide(self, mission_id: str, decision: str, reason: str = "") -> Disclosure | None:
        """decision: accepted | rejected."""
        d = self.pending.get(mission_id)
        if not d:
            return None
        if d.decision is not None:
            return d
        d.decision = decision
        d.decided_at = time.time()
        d.reason = reason
        self.pending.pop(mission_id, None)
        self._save()
        if self.on_decision:
            self.on_decision(d)
        return d

    def get(self, mission_id: str) -> Disclosure | None:
        return self.pending.get(mission_id)
