"""Permisos tipo Android para apps de agentes.

Cada permiso tiene un nombre (archivos:leer, archivos:escribir, shell:ejecutar,
red:acceder, comandos:aprobar) y una decisión: siempre | esta_vez | denegar.
Las decisiones se guardan y se respetan en futuras misiones. Nada oculto.
"""
from __future__ import annotations

import json
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path



DATA = Path(__import__("os").environ.get("CLAWD_DATA",
     str(Path.home() / ".local" / "share" / "clawd")))
PERMISSIONS_FILE = DATA / "permissions.json"

DECISION_ALWAYS = "siempre"
DECISION_ONCE = "esta_vez"
DECISION_DENY = "denegar"
ALL_DECISIONS = (DECISION_ALWAYS, DECISION_ONCE, DECISION_DENY)


@dataclass
class Permission:
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    app: str = ""                 # nombre de la app/agente
    permission: str = ""          # uno de ALL_PERMISSIONS
    decision: str = DECISION_DENY # siempre | esta_vez | denegar
    granted_at: float = 0.0
    expires_at: float | None = None  # None = sin expiración (siempre)
    reason: str = ""
    count_used: int = 0

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Permission":
        fields = set(Permission.__dataclass_fields__)
        return cls(**{k: v for k, v in d.items() if k in fields})

    def is_granted(self, now: float | None = None) -> bool:
        if self.decision == DECISION_DENY:
            return False
        if self.decision == DECISION_ONCE:
            return self.count_used == 0
        # siempre
        if self.expires_at is not None and now is not None and now > self.expires_at:
            return False
        return True

    def mark_used(self) -> None:
        if self.decision == DECISION_ONCE:
            self.count_used += 1
            if self.count_used >= 1:
                self.decision = DECISION_DENY


class PermissionStore:
    """Persistencia de permisos tipo Android."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or PERMISSIONS_FILE
        self.permissions: list[Permission] = []
        self._load()

    def _load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        for d in raw[-200:]:
            try:
                self.permissions.append(Permission.from_dict(d))
            except (TypeError, ValueError):
                continue

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps([p.to_dict() for p in self.permissions[-200:]],
                                  ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def get(self, app: str, permission: str) -> Permission | None:
        for p in self.permissions:
            if p.app == app and p.permission == permission:
                return p
        return None

    def set(self, app: str, permission: str, decision: str,
            expires_at: float | None = None, reason: str = "") -> Permission:
        p = self.get(app, permission)
        if p:
            p.decision = decision
            p.expires_at = expires_at
            p.reason = reason
            p.granted_at = time.time()
            if decision == DECISION_DENY:
                p.count_used = 0
        else:
            p = Permission(app=app, permission=permission, decision=decision,
                           expires_at=expires_at, reason=reason,
                           granted_at=time.time())
            self.permissions.append(p)
        self.save()
        return p

    def grant_once(self, app: str, permission: str, reason: str = "") -> Permission:
        return self.set(app, permission, DECISION_ONCE, reason=reason)

    def grant_always(self, app: str, permission: str, reason: str = "") -> Permission:
        return self.set(app, permission, DECISION_ALWAYS, reason=reason)

    def deny(self, app: str, permission: str, reason: str = "") -> Permission:
        return self.set(app, permission, DECISION_DENY, reason=reason)

    def check(self, app: str, permission: str, now: float | None = None) -> tuple[bool, Permission | None]:
        """Devuelve (permitido, permiso_o_None)."""
        p = self.get(app, permission)
        if p is None:
            return False, None
        return p.is_granted(now), p

    def list_all(self) -> list[Permission]:
        return list(self.permissions)

    def for_app(self, app: str) -> list[Permission]:
        return [p for p in self.permissions if p.app == app]

    def stats(self) -> dict:
        out: dict[str, int] = {d: 0 for d in (DECISION_ALWAYS, DECISION_ONCE, DECISION_DENY)}
        for p in self.permissions:
            out[p.decision] = out.get(p.decision, 0) + 1
        return out
