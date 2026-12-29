"""Páginas nuevas del Centro de mando: Apps de agentes y Misiones (6.6.0).

Cada agente/app aparece con un avatar sprite de Hallownest, sus permisos
declarados y el estado real de las decisiones. Las misiones muestran el aviso
de capacidades, los permisos tipo Android y el resultado de la ejecución.
"""
from __future__ import annotations

import math
import time
from pathlib import Path

import cairo
from gi.repository import Gtk

from . import panel as W
from .core import short

ASSETS = Path(__file__).resolve().parent.parent / "assets" / "sprites"

# Un sprite distinto por mini agente; el orden refuerza la identidad visual.
AGENT_SPRITES = {
    "Claude Code": "minion_tint_0.png",
    "Codex": "minion_tint_1.png",
    "OpenCode": "minion_tint_2.png",
    "Claude (web)": "minion_tint_3.png",
    "ChatGPT": "minion_tint_4.png",
    "Gemini": "minion_tint_5.png",
    "Perplexity": "minion_tint_6.png",
}
FALLBACK_SPRITES = ["minion_tint_7.png", "void_3_tint.png", "void_5_tint.png"]
STATE_PILL = {
    "queued": ("waiting", "en cola"),
    "running": ("running", "trabajando"),
    "done": ("done", "hecho"),
    "failed": ("error", "falló"),
    "cancelled": ("cancelled", "cancelada"),
    "rejected": ("error", "rechazada"),
}


def avatar_file(name: str) -> Path | None:
    f = ASSETS / AGENT_SPRITES.get(name, "minion_tint_0.png")
    return f if f.exists() else None


class SpriteAvatar(Gtk.DrawingArea):
    """Avatar de mini agente dibujado con los sprites de Hallownest."""

    def __init__(self, name: str, size: int = 48) -> None:
        super().__init__()
        self.set_size_request(size, size)
        self._file = avatar_file(name)
        self._surface = None
        if self._file and self._file.exists():
            try:
                self._surface = cairo.ImageSurface.create_from_png(str(self._file))
            except Exception:  # noqa: BLE001
                self._surface = None
        self.connect("draw", self._draw)

    def _draw(self, _w, cr) -> bool:
        alloc = self.get_allocation()
        w, h = alloc.width, alloc.height
        cx, cy = w / 2, h / 2
        # Disco marfil translúcido: da contraste a las siluetas oscuras y
        # evita que los sprites se pierdan sobre el fondo tinta del panel.
        r = w / 2 - 2
        cr.set_source_rgba(0.925, 0.910, 0.863, 0.14)
        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.fill()
        cr.set_source_rgba(0.663, 0.780, 0.820, 0.55)
        cr.set_line_width(1.1)
        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.stroke()
        # halo teal suave
        grad = cairo.RadialGradient(cx, cy, 2, cx, cy, w / 2)
        grad.add_color_stop_rgba(0, 0.23, 0.50, 0.59, 0.30)
        grad.add_color_stop_rgba(1, 0.23, 0.50, 0.59, 0.0)
        cr.set_source(grad)
        cr.arc(cx, cy, w / 2, 0, 2 * math.pi)
        cr.fill()
        if self._surface is not None:
            sw, sh = self._surface.get_width(), self._surface.get_height()
            if sw and sh:
                scale = min((w - 8) / sw, (h - 8) / sh)
                dw, dh = sw * scale, sh * scale
                cr.set_source_surface(self._surface, cx - dw / 2, cy - dh / 2)
                cr.paint()
        return False


class OrchestratorPages:
    """Mixin de Panel. Usa self.app.orch, self._page, self._clear, self._changed."""

    # ------------------------------------------------------------------ apps
    def _build_apps(self) -> Gtk.Box:
        W_ = W
        page = self._page("Apps de agentes",
                          "CLIs y apps web que Clawd puede dirigir. Cada una declara sus permisos: nada se hace a escondidas.")
        hero = W_.card("attention", spacing=8)
        hero.pack_start(W_.label("UN ORQUESTADOR, NO UN SOLO AGENTE", "h2"), False, False, 0)
        hero.pack_start(W_.label(
            "Clawd elige la app disponible, te muestra qué va a tocar y cuánto puede costar, y pide permiso "
            "como una app de Android: permitir siempre, solo esta vez o denegar. Si una app no está instalada "
            "o no inició sesión, usa otra sin bloquearte.", "lead", wrap=True), False, False, 0)
        page.pack_start(hero, False, False, 0)

        bar = Gtk.Box(spacing=10)
        self.apps_summary = W_.label("", "small", "muted")
        bar.pack_start(self.apps_summary, True, True, 0)
        bar.pack_end(W_.button("Actualizar", "ghost", self._reload_apps), False, False, 0)
        bar.pack_end(W_.button("+ Nueva misión", "primary", lambda: self.show_page("missions", focus=True)), False, False, 0)
        page.pack_start(bar, False, False, 0)

        self.apps_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        page.pack_start(self.apps_box, False, False, 0)
        self._refresh_apps(None)
        return page

    def _reload_apps(self, *_a) -> None:
        orch = getattr(self.app, "orch", None)
        if orch:
            orch.apps.refresh_installed()
        self._sigs.pop("apps", None)
        self._refresh_apps(None)

    def _permission_chip(self, app_name: str, perm: str) -> Gtk.Widget:
        W_ = W
        orch = getattr(self.app, "orch", None)
        p = orch.permissions.get(app_name, perm) if orch else None
        decision = p.decision if p else "sin decidir"
        cls = {"siempre": "done", "esta_vez": "waiting", "denegar": "error"}.get(decision, "idle")
        return W_.label(f"{perm} · {decision}", "pill", cls)

    def _refresh_apps(self, _snap: dict | None = None) -> None:
        W_ = W
        orch = getattr(self.app, "orch", None)
        if not orch or not hasattr(self, "apps_box"):
            return
        apps = orch.apps.list_all()
        perms = orch.permissions.list_all()
        sig = repr([(a.id, a.name, a.installed, a.enabled) for a in apps] +
                   [(p.app, p.permission, p.decision) for p in perms])
        if not self._changed("apps", sig):
            return
        self._clear(self.apps_box)
        installed = sum(1 for a in apps if a.installed or a.app_type != "cli")
        granted = sum(1 for p in perms if p.decision in ("siempre", "esta_vez"))
        self.apps_summary.set_text(f"{len(apps)} apps registradas · {installed} disponibles · {granted} permisos concedidos")

        for a in apps:
            card = W_.card(spacing=8)
            top = Gtk.Box(spacing=12)
            top.pack_start(SpriteAvatar(a.name, 52), False, False, 0)
            info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            title_row = Gtk.Box(spacing=8)
            title_row.pack_start(W_.label(a.name, "title"), False, False, 0)
            kind = {"cli": "CLI", "web": "Web", "desktop": "Escritorio"}.get(a.app_type, a.app_type)
            title_row.pack_start(W_.label(kind, "chip"), False, False, 0)
            state = "disponible" if (a.installed or a.app_type != "cli") else "no instalada"
            title_row.pack_start(W_.label(state, "pill", "done" if state == "disponible" else "idle"), False, False, 0)
            info.pack_start(title_row, False, False, 0)
            info.pack_start(W_.label(short(a.description or a.command or a.url, 90), "small", "muted", wrap=True),
                            False, False, 0)
            top.pack_start(info, True, True, 0)
            top.pack_end(W_.button("Dar misión", "ghost", lambda _b, n=a.name: self._pick_app(n)), False, False, 0)
            card.pack_start(top, False, False, 0)

            if a.permissions:
                prows = Gtk.Box(spacing=6)
                prows.set_margin_top(4)
                prows.pack_start(W_.label("Permisos:", "small", "muted"), False, False, 0)
                for perm in a.permissions:
                    prows.pack_start(self._permission_chip(a.name, perm), False, False, 0)
                    dec_box = Gtk.Box(spacing=4)
                    dec_box.pack_start(W_.button("Siempre", "ghost",
                                                 lambda _b, n=a.name, p=perm: self._set_permission(n, p, "siempre")),
                                       False, False, 0)
                    dec_box.pack_start(W_.button("Esta vez", "ghost",
                                                 lambda _b, n=a.name, p=perm: self._set_permission(n, p, "esta_vez")),
                                       False, False, 0)
                    dec_box.pack_start(W_.button("Denegar", "danger",
                                                 lambda _b, n=a.name, p=perm: self._set_permission(n, p, "denegar")),
                                       False, False, 0)
                    prows.pack_start(dec_box, False, False, 0)
                card.pack_start(prows, False, False, 0)
            self.apps_box.pack_start(card, False, False, 0)
        self.apps_box.show_all()

    def _set_permission(self, app: str, perm: str, decision: str) -> None:
        orch = getattr(self.app, "orch", None)
        if orch:
            orch.permissions.set(app, perm, decision)
        self._sigs.pop("apps", None)
        self._refresh_apps(None)

    def _pick_app(self, name: str) -> None:
        self.show_page("missions", focus=True)
        if hasattr(self, "mission_app"):
            idx = 0
            for i, a in enumerate(getattr(self.app, "orch").apps.list_all()):
                if a.name == name:
                    idx = i
                    break
            self.mission_app.set_active(idx)

    # ------------------------------------------------------------------ misiones
    def _build_missions(self) -> Gtk.Box:
        W_ = W
        page = self._page("Misiones",
                          "Asigna un objetivo a un agente. Antes de actuar verás el aviso de capacidades y pedirá permisos.")
        orch = getattr(self.app, "orch", None)
        apps = orch.apps.list_all() if orch else []

        form = W_.card("attention", spacing=10)
        form.pack_start(W_.label("NUEVA MISIÓN", "h2"), False, False, 0)
        row1 = Gtk.Box(spacing=10)
        self.mission_goal = Gtk.Entry()
        self.mission_goal.set_placeholder_text("Objetivo concreto, por ejemplo: crear la portada de mi cafetería en HTML")
        self.mission_goal.set_hexpand(True)
        row1.pack_start(self.mission_goal, True, True, 0)
        row1.pack_start(W_.label("Agente:", "small", "muted"), False, False, 0)
        self.mission_app = Gtk.ComboBoxText()
        for a in apps:
            self.mission_app.append_text(a.name)
        if apps:
            self.mission_app.set_active(0)
        row1.pack_start(self.mission_app, False, False, 0)
        form.pack_start(row1, False, False, 0)

        row2 = Gtk.Box(spacing=10)
        self.mission_files = Gtk.Entry()
        self.mission_files.set_placeholder_text("Archivos o carpeta (separados por coma; vacío = sin tocar archivos)")
        self.mission_files.set_hexpand(True)
        row2.pack_start(self.mission_files, True, True, 0)
        row2.pack_start(W_.label("Presupuesto $:", "small", "muted"), False, False, 0)
        self.mission_budget = Gtk.SpinButton.new_with_range(0, 100, 0.5)
        self.mission_budget.set_value(0)
        row2.pack_start(self.mission_budget, False, False, 0)
        self.mission_send = W_.button("Crear y avisar", "primary", self._create_mission)
        row2.pack_end(self.mission_send, False, False, 0)
        form.pack_start(row2, False, False, 0)
        self.mission_msg = W_.label("", "small", "muted", wrap=True)
        form.pack_start(self.mission_msg, False, False, 0)
        # Enter en el objetivo crea la misión
        self.mission_goal.connect("activate", lambda _e: self._create_mission())
        page.pack_start(form, False, False, 0)

        page.pack_start(W_.label("AVISO DE CAPACIDADES", "h2"), False, False, 0)
        self.disclosure_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        page.pack_start(self.disclosure_box, False, False, 0)

        head = Gtk.Box(spacing=10)
        head.pack_start(W_.label("HISTORIAL DE MISIONES", "h2"), False, False, 0)
        self.missions_summary = W_.label("", "small", "muted")
        head.pack_start(self.missions_summary, False, False, 0)
        page.pack_start(head, False, False, 0)
        self.missions_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        page.pack_start(self.missions_box, False, False, 0)
        self._refresh_missions(None)
        return page

    def _create_mission(self, *_a) -> None:
        orch = getattr(self.app, "orch", None)
        if not orch:
            self.mission_msg.set_text("El orquestador no está activo.")
            return
        goal = self.mission_goal.get_text().strip()
        if not goal:
            self.mission_msg.set_text("Escribe un objetivo primero.")
            self.mission_goal.grab_focus()
            return
        app_name = self.mission_app.get_active_text() or ""
        files = [x.strip() for x in self.mission_files.get_text().split(",") if x.strip()]
        budget = float(self.mission_budget.get_value()) or None
        try:
            m = orch.create_mission(goal, app_name, files=files, budget_usd=budget)
        except Exception as exc:  # noqa: BLE001
            self.mission_msg.set_text(f"No pude crear la misión: {exc}")
            return
        self.mission_goal.set_text("")
        self.mission_files.set_text("")
        self.mission_msg.set_text(f"Misión {m.id} creada. Revisa el aviso de capacidades y aprueba o rechaza.")
        self._sigs.pop("missions", None)
        self._refresh_missions(None)

    def _refresh_missions(self, _snap: dict | None = None) -> None:
        orch = getattr(self.app, "orch", None)
        if not orch or not hasattr(self, "missions_box"):
            return
        missions = orch.list_missions()
        pending = [d for d in orch.disclosure.pending.values() if d.decision in (None, "pending")]
        sig = repr([(m.id, m.state, m.result[:80], m.error[:80]) for m in missions] +
                   [(d.mission_id, d.decision) for d in pending])
        if not self._changed("missions", sig):
            return
        W_ = W
        self._clear(self.disclosure_box)
        self._clear(self.missions_box)
        stats = orch.missions.stats()
        self.missions_summary.set_text(
            f"{len(missions)} total · {stats.get('queued', 0)} en cola · {stats.get('running', 0)} activas · "
            f"{stats.get('done', 0)} hechas · ${orch.missions.total_cost():.3f}")

        # aviso(s) pendientes de capacidades
        for d in pending:
            card = W_.card("attention", spacing=8)
            card.pack_start(SpriteAvatar(d.app, 44), False, False, 0)
            card.pack_start(W_.label("CLAWD PIDE PERMISO PARA ACTUAR", "h2"), False, False, 0)
            card.pack_start(W_.label(d.summary(), "small", wrap=True), False, False, 0)
            row = Gtk.Box(spacing=8)
            row.pack_start(W_.button("Aprobar y ejecutar", "primary",
                                     lambda _b, mid=d.mission_id: self._decide(mid, "accepted")), False, False, 0)
            row.pack_start(W_.button("Rechazar", "danger",
                                     lambda _b, mid=d.mission_id: self._decide(mid, "rejected")), False, False, 0)
            card.pack_start(row, False, False, 0)
            self.disclosure_box.pack_start(card, False, False, 0)

        if not pending:
            self.disclosure_box.pack_start(
                W_.label("Sin avisos pendientes. Toda misión nueva se anuncia aquí antes de ejecutarse.", "small", "muted"),
                False, False, 0)

        if not missions:
            self.missions_box.pack_start(
                W_.label("Todavía no hay misiones. Crea una arriba para ver a Clawd orquestar agentes.", "empty"),
                False, False, 0)
        for m in reversed(missions[-30:]):
            card = W_.card(spacing=6)
            top = Gtk.Box(spacing=10)
            top.pack_start(SpriteAvatar(m.app, 40), False, False, 0)
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            cls, label_state = STATE_PILL.get(m.state, ("idle", m.state))
            title = Gtk.Box(spacing=8)
            title.pack_start(W_.label(short(m.objective, 90), "title"), False, False, 0)
            title.pack_start(W_.label(label_state, "pill", cls), False, False, 0)
            title.pack_start(W_.label(m.app, "chip"), False, False, 0)
            col.pack_start(title, False, False, 0)
            meta = (f"{time.strftime('%H:%M', time.localtime(m.created))} · {m.id}"
                    + (f" · {', '.join(m.files)}" if m.files else "")
                    + (f" · límite ${m.budget_usd:g}" if m.budget_usd else "")
                    + (f" · ${m.cost_usd:.3f}" if m.cost_usd else ""))
            col.pack_start(W_.label(meta, "small", "muted"), False, False, 0)
            if m.result:
                col.pack_start(W_.label(short(m.result, 180), "mono", wrap=True), False, False, 0)
            if m.error:
                col.pack_start(W_.label(short(m.error, 180), "small", "muted", wrap=True), False, False, 0)
            top.pack_start(col, True, True, 0)
            if m.state in ("queued", "running"):
                top.pack_end(W_.button("Cancelar", "danger",
                                       lambda _b, mid=m.id: self._cancel_mission(mid)), False, False, 0)
            card.pack_start(top, False, False, 0)
            self.missions_box.pack_start(card, False, False, 0)

        self.disclosure_box.show_all()
        self.missions_box.show_all()

    def _decide(self, mission_id: str, decision: str) -> None:
        orch = getattr(self.app, "orch", None)
        if orch:
            orch.approve_disclosure(mission_id, decision)
        self._sigs.pop("missions", None)
        self._refresh_missions(None)

    def _cancel_mission(self, mission_id: str) -> None:
        orch = getattr(self.app, "orch", None)
        if orch:
            orch.cancel_mission(mission_id)
        self._sigs.pop("missions", None)
        self._refresh_missions(None)
