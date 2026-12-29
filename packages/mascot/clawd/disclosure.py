"""Aviso de capacidades: lo que una app/agente va a hacer antes de ejecutar.

Se muestra en burbuja, notificación de escritorio y panel. El usuario debe
aceptar o rechazar. Nada oculto.
"""
from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from typing import Callable




@dataclass
class Disclosure:
    """Lo que se le dice al usuario antes de lanzar una misión."""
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

    def summary(self) -> str:
        """Texto legible del aviso para mostrar al usuario."""
        parts = [f"«{self.app}» quiere ejecutar la misión: {self.objective}"]
        if self.files:
            parts.append(f"Archivos: {', '.join(self.files[:5])}"
                         + (f" y {len(self.files) - 5} más" if len(self.files) > 5 else ""))
        if self.commands:
            parts.append(f"Comandos: {', '.join(self.commands[:3])}"
                         + (f" y {len(self.commands) - 3} más" if len(self.commands) > 3 else ""))
        if self.budget_usd is not None:
            parts.append(f"Presupuesto: US${self.budget_usd:.2f}")
        if self.permissions_needed:
            parts.append(f"Permisos pendientes: {', '.join(self.permissions_needed)}")
        return " · ".join(parts)


class DisclosureManager:
    """Gestiona avisos de capacidades y espera la decisión del usuario.

    `on_show` se llama para mostrar el aviso (burbuja/notificación/panel).
    `on_decision` se llama cuando el usuario acepta o rechaza.
    """

    def __init__(self,
                 on_show: Callable[[Disclosure], None] | None = None,
                 on_decision: Callable[[Disclosure], None] | None = None) -> None:
        self.on_show = on_show
        self.on_decision = on_decision
        self.pending: dict[str, Disclosure] = {}

    def create(self, mission_id: str, app: str, app_type: str, objective: str,
               files: list[str] | None = None, commands: list[str] | None = None,
               budget_usd: float | None = None,
               permissions_needed: list[str] | None = None) -> Disclosure:
        d = Disclosure(mission_id=mission_id, app=app, app_type=app_type,
                       objective=objective, files=files or [], commands=commands or [],
                       budget_usd=budget_usd,
                       permissions_needed=permissions_needed or [])
        self.pending[d.mission_id] = d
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
        if self.on_decision:
            self.on_decision(d)
        return d

    def get(self, mission_id: str) -> Disclosure | None:
        return self.pending.get(mission_id)
