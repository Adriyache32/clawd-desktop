"""Centro de mando de Clawd (GTK3).

Se abre con un clic sobre la mascota. Muestra en un solo lugar lo que Claude Code
no te muestra: cuánto te queda del límite y a qué hora se acaba al ritmo actual,
qué sesión te está esperando, quién está atascado y qué hizo cada tarea del
agente independiente.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import subprocess
import time

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk, Pango  # noqa: E402

from . import __version__  # noqa: E402
from . import activity as A  # noqa: E402
from .agent import MODES, Task  # noqa: E402
from .core import fmt_clock, fmt_duration, fmt_when, short  # noqa: E402
from .orchestrator_ui import OrchestratorPages  # noqa: E402
from .panel_more import MorePages  # noqa: E402

# Paleta Hallownest (6.6.0): tinta #0e1218, capa teal #3b7f96, marfil #ece8dc.
# Las claves orange/orange2 se conservan como alias para toda la UI heredada.
C = {
    "bg": "#0e1218", "surface": "#151b23", "surface2": "#1d2630", "border": "#235065",
    "text": "#ece8dc", "muted": "#8ba0aa", "orange": "#3b7f96", "orange2": "#a9c7d1",
    "green": "#8fc4ad", "yellow": "#d8be82", "red": "#d47878", "blue": "#7fb3c9",
}

CSS = f"""
window.clawd-panel, .clawd-panel {{ background-color: {C['bg']}; color: {C['text']}; }}
.clawd-panel *, headerbar * {{ font-family: "Inter", "Cantarell", "DejaVu Sans", sans-serif; }}
headerbar, .clawd-panel headerbar {{ background-image: none; background-color: {C['bg']};
    border-bottom: 1px solid {C['border']}; box-shadow: none; padding: 6px 10px; min-height: 46px; }}
headerbar .title {{ font-weight: 700; font-size: 14px; color: {C['text']}; }}
headerbar .subtitle {{ color: {C['muted']}; font-size: 11.5px; }}
.sidebar {{ background-color: {C['surface']}; border-right: 1px solid {C['border']}; padding: 16px 10px 12px 10px; }}
.sidebar separator {{ background-color: {C['border']}; margin: 8px 8px; min-height: 1px; }}
.navbtn {{ background-image: none; background-color: transparent; border: none; border-left: 2px solid transparent;
    box-shadow: none; color: {C['muted']}; padding: 8px 12px 8px 12px; border-radius: 0 6px 6px 0;
    font-size: 13.5px; }}
.navbtn:hover {{ background-color: {C['surface2']}; color: {C['text']}; }}
.navbtn.active {{ background-color: alpha({C['orange']}, 0.12); border-left: 2px solid {C['orange']};
    color: {C['orange2']}; font-weight: 600; }}
.navbadge {{ background-color: {C['orange']}; color: #131210; border-radius: 9px; padding: 0 7px;
    font-size: 10.5px; font-weight: 700; min-width: 10px; }}
.brand-name {{ font-size: 16px; font-weight: 700; color: {C['text']}; }}
.brand-sub {{ font-size: 11px; color: {C['muted']}; }}
.ver {{ color: {C['muted']}; font-size: 10.5px; padding: 0 10px; }}
.page {{ padding: 26px 32px 32px 32px; }}
.h1 {{ font-size: 23px; font-weight: 700; color: {C['text']}; }}
.h2 {{ font-size: 11px; font-weight: 700; color: {C['muted']}; }}
.lead {{ color: {C['muted']}; font-size: 13.5px; }}
.card {{ background-color: {C['surface']}; border: 1px solid {C['border']}; border-radius: 10px; padding: 18px; }}
.card.attention {{ border-color: alpha({C['orange']}, 0.55); background-color: alpha({C['orange']}, 0.06); }}
.card.crit {{ border-color: alpha({C['red']}, 0.65); background-color: alpha({C['red']}, 0.07); }}
.stat-num {{ font-size: 28px; font-weight: 700; color: {C['text']}; }}
.stat-label {{ color: {C['muted']}; font-size: 12px; }}
.title {{ font-weight: 600; font-size: 14.5px; color: {C['text']}; }}
.muted {{ color: {C['muted']}; }}
.small {{ font-size: 12px; }}
.mono {{ font-family: "DejaVu Sans Mono", monospace; font-size: 12px; }}
.pill {{ border-radius: 999px; padding: 2px 9px; font-size: 10.5px; font-weight: 700; }}
.pill.thinking, .pill.tool, .pill.running {{ background-color: alpha({C['blue']}, 0.16); color: {C['blue']}; }}
.pill.waiting, .pill.queued {{ background-color: alpha({C['orange']}, 0.18); color: {C['orange2']}; }}
.pill.done {{ background-color: alpha({C['green']}, 0.16); color: {C['green']}; }}
.pill.error, .pill.failed {{ background-color: alpha({C['red']}, 0.16); color: {C['red']}; }}
.pill.idle, .pill.cancelled, .pill.compacting {{ background-color: {C['surface2']}; color: {C['muted']}; }}
.pill.risk-alto {{ background-color: alpha({C['red']}, 0.18); color: {C['red']}; }}
.pill.risk-medio {{ background-color: alpha({C['yellow']}, 0.16); color: {C['yellow']}; }}
.pill.risk-bajo {{ background-color: alpha({C['green']}, 0.16); color: {C['green']}; }}
.chip {{ background-color: {C['surface2']}; color: {C['muted']}; border-radius: 5px; padding: 1px 7px; font-size: 11px; }}
button.primary {{ background-image: none; background-color: {C['orange']}; color: #131210; border: 1px solid {C['orange']};
    border-radius: 8px; padding: 7px 14px; font-weight: 600; box-shadow: none; text-shadow: none; }}
button.primary:hover {{ background-color: {C['orange2']}; border-color: {C['orange2']}; }}
button.primary:active {{ background-color: {C['orange']}; }}
button.primary:disabled {{ background-color: {C['surface2']}; border-color: {C['border']}; color: {C['muted']}; }}
button.ghost {{ background-image: none; background-color: {C['surface2']}; color: {C['text']};
    border: 1px solid {C['border']}; border-radius: 8px; padding: 6px 12px; font-weight: 500;
    box-shadow: none; text-shadow: none; }}
button.ghost:hover {{ border-color: {C['muted']}; background-color: {C['surface']}; }}
button.danger {{ background-image: none; background-color: alpha({C['red']}, 0.14); color: {C['red']};
    border: 1px solid alpha({C['red']}, 0.45); border-radius: 8px; padding: 6px 12px; font-weight: 500;
    box-shadow: none; text-shadow: none; }}
button.danger:hover {{ background-color: alpha({C['red']}, 0.22); }}
entry, textview, textview text, spinbutton, combobox button, .clawd-panel filechooserbutton button {{
    background-image: none; background-color: {C['surface2']}; color: {C['text']}; border: 1px solid {C['border']};
    border-radius: 8px; box-shadow: none; caret-color: {C['orange']}; }}
entry:focus, textview:focus, spinbutton:focus, combobox button:focus {{ border-color: alpha({C['orange']}, 0.7); }}
textview {{ padding: 10px; }}
textview text {{ border: none; background-color: transparent; }}
spinbutton entry {{ border: none; background-color: transparent; }}
spinbutton button {{ background-image: none; background-color: transparent; border: none; box-shadow: none;
    color: {C['muted']}; padding: 0 5px; min-width: 22px; }}
spinbutton button:hover {{ background-color: {C['surface']}; color: {C['text']}; }}
combobox arrow, filechooserbutton arrow {{ background-image: none; background-color: transparent; border: none;
    box-shadow: none; color: {C['text']}; -gtk-icon-shadow: none; min-width: 16px; min-height: 16px; }}
combobox window.popup, popover {{ background-color: {C['surface']}; border: 1px solid {C['border']}; }}
menu, .menu {{ background-color: {C['surface']}; border: 1px solid {C['border']}; padding: 4px; }}
menuitem {{ padding: 6px 12px; color: {C['text']}; }}
menuitem:hover {{ background-color: {C['surface2']}; }}
scrolledwindow, viewport, list, list row {{ background-color: transparent; }}
list row {{ padding: 0; }}
list row:hover {{ background-color: transparent; }}
levelbar trough {{ background-color: {C['surface2']}; border: none; border-radius: 4px; min-height: 8px; padding: 0; }}
levelbar block {{ min-height: 8px; }}
levelbar block.filled {{ background-color: {C['blue']}; border: none; border-radius: 4px; }}
levelbar block.filled.high {{ background-color: {C['yellow']}; }}
levelbar block.filled.full {{ background-color: {C['red']}; }}
levelbar block.empty {{ background-color: transparent; border: none; }}
switch {{ background-image: none; background-color: {C['surface2']}; border: 1px solid {C['border']};
    border-radius: 999px; box-shadow: none; }}
switch:checked {{ background-image: none; background-color: {C['orange']}; border-color: {C['orange']}; }}
switch slider {{ background-image: none; background-color: #f2eee6; border: none; border-radius: 999px;
    box-shadow: 0 1px 2px alpha(black, 0.35); }}
switch:disabled {{ opacity: 0.5; }}
check, radio {{ background-image: none; background-color: {C['surface2']}; border: 1px solid {C['border']};
    box-shadow: none; color: {C['text']}; }}
check:checked, radio:checked {{ background-image: none; background-color: {C['orange']};
    border-color: {C['orange']}; color: #131210; }}
check:backdrop, radio:backdrop {{ background-image: none; }}
scrollbar slider {{ background-color: alpha({C['muted']}, 0.30); border-radius: 6px; min-width: 8px; min-height: 8px; }}
scrollbar slider:hover {{ background-color: alpha({C['muted']}, 0.55); }}
tooltip, tooltip.background {{ background-color: {C['surface2']}; color: {C['text']}; border: 1px solid {C['border']}; }}
.logline {{ padding: 3px 0; }}
.empty {{ color: {C['muted']}; font-size: 13px; padding: 28px; }}
separator {{ background-color: {C['border']}; min-height: 1px; }}
"""


def rgb(hexstr: str) -> tuple[float, float, float]:
    h = hexstr.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))  # type: ignore[return-value]


def tint_for(pct: float | None) -> str:
    if pct is None:
        return C["muted"]
    return C["red"] if pct >= 90 else C["yellow"] if pct >= 70 else C["green"]


def label(text: str = "", *classes: str, xalign: float = 0.0, wrap: bool = False, selectable: bool = False,
          ellipsize: bool = False, markup: bool = False) -> Gtk.Label:
    lab = Gtk.Label()
    if markup:
        lab.set_markup(text)
    else:
        lab.set_text(text)
    lab.set_xalign(xalign)
    if wrap:
        lab.set_line_wrap(True)
        lab.set_max_width_chars(72)
        lab.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
    if ellipsize:
        lab.set_ellipsize(Pango.EllipsizeMode.END)
    lab.set_selectable(selectable)
    for c in classes:
        lab.get_style_context().add_class(c)
    return lab


def button(text: str, kind: str = "ghost", cb=None) -> Gtk.Button:
    b = Gtk.Button(label=text)
    b.get_style_context().add_class(kind)
    b.set_can_focus(False)
    if cb:
        b.connect("clicked", lambda *_: cb())
    return b


def card(*classes: str, spacing: int = 8, horizontal: bool = False) -> Gtk.Box:
    box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL if horizontal else Gtk.Orientation.VERTICAL,
                  spacing=spacing)
    box.get_style_context().add_class("card")
    for c in classes:
        box.get_style_context().add_class(c)
    return box


def pill(text: str, cls: str) -> Gtk.Label:
    lab = label(text, "pill", cls)
    lab.set_valign(Gtk.Align.CENTER)
    lab.set_halign(Gtk.Align.START)
    return lab


STATE_TEXT = {"thinking": "Pensando", "tool": "Ejecutando", "waiting": "Te espera", "done": "Listo",
              "error": "Error", "idle": "En espera", "compacting": "Compactando"}
MODE_TEXT = {"plan": "Solo planificar", "edit": "Editar archivos", "auto": "Automático"}
TASK_TEXT = {"queued": "En cola", "running": "Trabajando", "done": "Terminada", "failed": "Falló",
             "cancelled": "Cancelada"}


class Bar(Gtk.DrawingArea):
    """Barra fina de progreso (la LevelBar de GTK no respeta bien la altura con temas)."""

    def __init__(self, pct: float | None, height: int = 8, color: str | None = None) -> None:
        super().__init__()
        self.pct = pct
        self.color = color
        self.set_size_request(80, height)
        self.set_valign(Gtk.Align.CENTER)
        self.connect("draw", self._draw)

    def _draw(self, _w, cr) -> bool:
        w, h = self.get_allocated_width(), self.get_allocated_height()
        r = h / 2

        def pill_path(width):
            cr.new_sub_path()
            cr.arc(width - r, r, r, -math.pi / 2, math.pi / 2)
            cr.arc(r, r, r, math.pi / 2, 3 * math.pi / 2)
            cr.close_path()
        cr.set_source_rgb(*rgb(C["surface2"]))
        pill_path(w)
        cr.fill()
        if self.pct:
            fw = max(h, w * min(100, self.pct) / 100)
            cr.set_source_rgb(*rgb(C[self.color] if self.color else C["red"] if self.pct >= 85 else C["yellow"] if self.pct >= 70 else C["blue"]))
            pill_path(fw)
            cr.fill()
        return False


class Ring(Gtk.DrawingArea):
    """Anillo de progreso para los límites de uso."""

    def __init__(self, size: int = 132) -> None:
        super().__init__()
        self.set_size_request(size, size)
        self.warn = False
        self.pct: float | None = None
        self.caption = ""
        self.connect("draw", self._draw)

    def set(self, pct: float | None, caption: str, warn: bool = False) -> None:
        if (pct, caption, warn) != (self.pct, self.caption, self.warn):
            self.pct, self.caption, self.warn = pct, caption, warn
            self.queue_draw()

    def _draw(self, _w, cr) -> bool:
        w, h = self.get_allocated_width(), self.get_allocated_height()
        r = min(w, h) / 2 - 9
        cx, cy = w / 2, h / 2
        cr.set_line_width(11)
        cr.set_line_cap(1)  # ROUND
        cr.set_source_rgb(*rgb(C["surface2"]))
        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.stroke()
        if self.pct is not None:
            frac = max(0.0, min(1.0, self.pct / 100))
            color = tint_for(self.pct)
            if self.warn and color == C["green"]:
                color = C["yellow"]       # aún hay cupo, pero el ritmo no alcanza
            cr.set_source_rgb(*rgb(color))
            start = -math.pi / 2
            if frac > 0.002:
                cr.arc(cx, cy, r, start, start + frac * 2 * math.pi)
                cr.stroke()
        cr.select_font_face("DejaVu Sans", 0, 1)
        txt = "—" if self.pct is None else f"{self.pct:.0f}%"
        cr.set_font_size(28)
        ext = cr.text_extents(txt)
        cr.set_source_rgb(*rgb(C["text"]))
        cr.move_to(cx - ext.width / 2 - ext.x_bearing, cy + 4)
        cr.show_text(txt)
        cr.select_font_face("DejaVu Sans", 0, 0)
        cr.set_font_size(11)
        ext = cr.text_extents(self.caption)
        cr.set_source_rgb(*rgb(C["muted"]))
        cr.move_to(cx - ext.width / 2 - ext.x_bearing, cy + 24)
        cr.show_text(self.caption)
        return False


class BrandMark(Gtk.DrawingArea):
    """Marca pequeña: el sprite real de Clawd en miniatura."""

    def __init__(self) -> None:
        super().__init__()
        self.set_size_request(34, 34)
        self.set_valign(Gtk.Align.CENTER)
        self._surf = None
        f = os.path.join(os.path.dirname(__file__), "..", "assets", "sprites", "diosenos_0_tint.png")
        if os.path.exists(f):
            try:
                self._surf = cairo.ImageSurface.create_from_png(f)
            except Exception:  # noqa: BLE001
                self._surf = None
        self.connect("draw", self._draw)

    def _draw(self, _w, cr) -> bool:
        if self._surf is not None:
            sw, sh = self._surf.get_width(), self._surf.get_height()
            if sw and sh:
                scale = min(32 / sw, 32 / sh)
                dw, dh = sw * scale, sh * scale
                cr.set_source_surface(self._surf, (34 - dw) / 2, (34 - dh) / 2)
                cr.paint()
                return False
        cr.set_source_rgb(*rgb(C["orange"]))
        cr.arc(17, 15, 11, 0, 2 * math.pi)
        cr.fill()
        return False


class Panel(OrchestratorPages, MorePages, Gtk.Window):
    def __init__(self, app) -> None:
        super().__init__(title="Clawd · Centro de mando")
        self.app = app
        self.set_default_size(1040, 680)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.get_style_context().add_class("clawd-panel")
        self._sigs: dict[str, str] = {}
        self._selected_task: str | None = None
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS.encode())
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), provider,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        icon = getattr(app, "icon_path", None)
        if icon and os.path.exists(icon):
            self.set_icon_from_file(icon)

        hb = Gtk.HeaderBar(show_close_button=True)
        hb.set_title("Centro de mando")
        self.subtitle_set = hb.set_subtitle
        self.set_titlebar(hb)
        self.new_task_btn = button("+ Nueva tarea", "primary", lambda: self.show_page("agent", focus=True))
        hb.pack_end(self.new_task_btn)

        root = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        self.add(root)
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        side.get_style_context().add_class("sidebar")
        side.set_size_request(222, -1)
        brand = Gtk.Box(spacing=9)
        brand.set_margin_start(8)
        brand.set_margin_end(8)
        brand.set_margin_bottom(14)
        brand.pack_start(BrandMark(), False, False, 0)
        brand_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        brand_col.set_valign(Gtk.Align.CENTER)
        brand_col.pack_start(label("Clawd", "brand-name"), False, False, 0)
        brand_col.pack_start(label("Centro de mando", "brand-sub"), False, False, 0)
        brand.pack_start(brand_col, True, True, 0)
        side.pack_start(brand, False, False, 0)
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=120)
        self.nav: dict[str, tuple[Gtk.Button, Gtk.Label]] = {}
        pages = [("overview", "Resumen", self._build_overview), ("sessions", "Sesiones", self._build_sessions),
                 ("agent", "Agente", self._build_agent), ("apps", "Apps de agentes", self._build_apps),
                 ("missions", "Misiones", self._build_missions), ("council", "Revisión", self._build_council),
                 ("guard", "Guardián", self._build_guard), None,
                 ("extensions", "Extensiones", self._build_extensions), ("models", "Modelos", self._build_models),
                 ("activity", "Actividad", self._build_activity), None,
                 ("welcome", "Bienvenida", self._build_welcome), ("tutorial", "Tutorial", self._build_tutorial),
                 ("settings", "Ajustes", self._build_settings)]
        for entry in pages:
            if entry is None:
                sep = Gtk.Separator()
                sep.set_margin_top(6)
                sep.set_margin_bottom(6)
                side.pack_start(sep, False, False, 0)
                continue
            key, title, build = entry
            btn = Gtk.Button()
            btn.get_style_context().add_class("navbtn")
            btn.set_can_focus(False)
            row = Gtk.Box(spacing=8)
            row.pack_start(label(title), True, True, 0)
            badge = label("", "navbadge", xalign=0.5)
            badge.set_no_show_all(True)
            row.pack_end(badge, False, False, 0)
            btn.add(row)
            btn.connect("clicked", lambda _b, k=key: self.show_page(k))
            side.pack_start(btn, False, False, 0)
            self.nav[key] = (btn, badge)
            page = build()
            scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
            scroller.add(page)
            self.stack.add_named(scroller, key)
        ver = label(f"v{__version__} · local, sin telemetría", "ver")
        ver.set_margin_start(10)
        ver.set_margin_top(8)
        side.pack_end(ver, False, False, 0)
        root.pack_start(side, False, False, 0)
        root.pack_start(self.stack, True, True, 0)
        self.show_page("welcome" if not app.cfg.get("setup_done") else "overview")
        self.connect("delete-event", self._on_close)
        self.refresh()
        self._timer = GLib.timeout_add(1000, self._tick)

    # ------------------------------------------------------------------ navegación
    def show_page(self, key: str, focus: bool = False) -> None:
        self.stack.set_visible_child_name(key)
        for k, (btn, _b) in self.nav.items():
            ctx = btn.get_style_context()
            (ctx.add_class if k == key else ctx.remove_class)("active")
        if focus and key == "agent":
            self.prompt_view.grab_focus()
        self._on_show(key)

    def _on_close(self, *_a) -> bool:
        self.hide()
        return True

    def _tick(self) -> bool:
        if self.get_visible():
            self.refresh()
        return True

    def _changed(self, key: str, data) -> bool:
        sig = hashlib.md5(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()
        if self._sigs.get(key) == sig:
            return False
        self._sigs[key] = sig
        return True

    @staticmethod
    def _clear(box: Gtk.Container) -> None:
        for child in box.get_children():
            box.remove(child)
            child.destroy()

    def _page(self, title: str, lead: str) -> Gtk.Box:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        page.get_style_context().add_class("page")
        head = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        head.pack_start(label(title, "h1"), False, False, 0)
        head.pack_start(label(lead, "lead", wrap=True), False, False, 0)
        page.pack_start(head, False, False, 0)
        return page

    # ------------------------------------------------------------------ resumen
    def _build_overview(self) -> Gtk.Box:
        page = self._page("Resumen", "Lo que pasa en tus sesiones y en los agentes que están trabajando, de un vistazo.")
        self.activity_card = card(spacing=0)
        page.pack_start(self.activity_card, False, False, 0)
        top = Gtk.Box(spacing=14, homogeneous=False)
        self.ring5, self.ring5_text = Ring(), label("", "small", "muted", wrap=True)
        self.ring7, self.ring7_text = Ring(), label("", "small", "muted", wrap=True)
        for title, ring, text in (("LÍMITE DE 5 HORAS", self.ring5, self.ring5_text),
                                  ("LÍMITE SEMANAL", self.ring7, self.ring7_text)):
            c = card(spacing=14, horizontal=True)
            c.pack_start(ring, False, False, 0)
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            col.set_valign(Gtk.Align.CENTER)
            col.pack_start(label(title, "h2"), False, False, 0)
            col.pack_start(text, False, False, 0)
            text.set_max_width_chars(28)
            c.pack_start(col, True, True, 0)
            top.pack_start(c, True, True, 0)
        page.pack_start(top, False, False, 0)

        stats = Gtk.Box(spacing=14, homogeneous=True)
        self.stat = {}
        for key, cap in (("active", "trabajando ahora"), ("waiting", "esperándote"),
                         ("cost", "gasto de las sesiones"), ("lines", "líneas cambiadas")):
            c = card(spacing=2)
            num = label("0", "stat-num")
            c.pack_start(num, False, False, 0)
            c.pack_start(label(cap, "stat-label"), False, False, 0)
            stats.pack_start(c, True, True, 0)
            self.stat[key] = num
        page.pack_start(stats, False, False, 0)

        page.pack_start(label("NECESITA TU ATENCIÓN", "h2"), False, False, 4)
        self.attention = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        page.pack_start(self.attention, False, False, 0)
        page.pack_start(label("ÚLTIMAS ALERTAS", "h2"), False, False, 4)
        self.alert_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        page.pack_start(self.alert_box, False, False, 0)
        return page

    def _refresh_activity_card(self) -> None:
        act = getattr(self.app, "activity", None)
        if not self._changed("activity_card", act or {}):
            return
        self._clear(self.activity_card)
        ctx = self.activity_card.get_style_context()
        (ctx.add_class if act else ctx.remove_class)("attention")
        row = Gtk.Box(spacing=12)
        dot = Gtk.Label()
        dot.set_markup(f"<span foreground='{C['green'] if act else C['muted']}'>●</span>")
        dot.set_valign(Gtk.Align.START)
        dot.set_margin_top(3)
        row.pack_start(dot, False, False, 0)
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        if act:
            name = act.get("name") or A.NAMES.get(act.get("agent", ""), "Agente")
            proj = act.get("project") or ""
            title = f"{name} trabajando en {proj}" if proj and proj != "sin proyecto" else f"{name} trabajando"
            meta = A.help_text(act)
            if act.get("detail"):
                meta = f"{act['detail']}. {meta}"
            col.pack_start(label(title, "title"), False, False, 0)
            col.pack_start(label(meta, "small", "muted", wrap=True), False, False, 0)
            if act.get("source"):
                col.pack_start(label(f"detectado por {act['source']}", "small", "muted"), False, False, 0)
        else:
            col.pack_start(label("Ningún agente trabajando ahora", "title"), False, False, 0)
            col.pack_start(label("Vigilo Claude Code, OpenCode y Codex. Cuando detecte trabajo, aparece aquí "
                                 "y la mascota se pone a teclear.", "small", "muted", wrap=True), False, False, 0)
        row.pack_start(col, True, True, 0)
        if act:
            actions = Gtk.Box(spacing=8)
            actions.set_valign(Gtk.Align.CENTER)
            cwd = act.get("cwd") or ""
            if cwd and os.path.isdir(cwd):
                actions.pack_start(button("Abrir carpeta", "ghost", lambda d=cwd: self._open(d)), False, False, 0)
            if act.get("agent") == "claude":
                actions.pack_start(button("Ver sesiones", "ghost", lambda: self.show_page("sessions")),
                                   False, False, 0)
            actions.pack_start(button("Pedir revisión", "primary", lambda: self.show_page("council")),
                               False, False, 0)
            row.pack_end(actions, False, False, 0)
        self.activity_card.pack_start(row, True, True, 0)
        self.activity_card.show_all()

    def _usage_text(self, p: dict | None, label_txt: str, now: float) -> str:
        if not p:
            return "Sin datos todavía. Aparecen cuando usas Claude Code con la statusline de Clawd."
        parts = []
        if p.get("resets_at"):
            parts.append(f"Se reinicia {fmt_when(p['resets_at'], now)} (en {fmt_duration(p['resets_at'] - now)}).")
        if p.get("hits_before_reset"):
            parts.append(f"⚠ Al ritmo actual llegas al 100% {fmt_when(p['eta_full'], now)}.")
        elif p.get("rate_per_hour") is not None and p.get("spare_at_reset") is not None:
            parts.append(f"Ritmo {p['rate_per_hour']:.1f}%/h: te sobrará ~{p['spare_at_reset']:.0f}% al reinicio.")
        return " ".join(parts) or label_txt

    def _refresh_overview(self, snap: dict) -> None:
        self._refresh_activity_card()
        now = snap["now"]
        proj = snap["usage"]["projection"]
        p5, p7 = proj.get("five_hour"), proj.get("seven_day")
        self.ring5.set(p5["used"] if p5 else None, "usado", bool(p5 and p5["hits_before_reset"]))
        self.ring7.set(p7["used"] if p7 else None, "usado", bool(p7 and p7["hits_before_reset"]))
        self.ring5_text.set_text(self._usage_text(p5, "", now))
        self.ring7_text.set_text(self._usage_text(p7, "", now))
        t = snap["totals"]
        self.stat["active"].set_text(str(t["active"]))
        self.stat["waiting"].set_text(str(t["waiting"] + len(snap["pending"])))
        self.stat["cost"].set_text(f"US${t['cost']:.2f}")
        self.stat["lines"].set_markup(
            f"<span foreground='{C['green']}'>+{t['lines_add']}</span> "
            f"<span foreground='{C['red']}'>−{t['lines_del']}</span>")

        waiting = [s for s in snap["sessions"] if s["state"] == "waiting"]
        att = {"pending": snap["pending"], "waiting": [(s["id"], s["waiting_reason"]) for s in waiting]}
        if self._changed("attention", att):
            self._clear(self.attention)
            for p in snap["pending"]:
                self.attention.pack_start(self._permission_card(p), False, False, 0)
            for s in waiting:
                if any(p["session_id"] == s["id"] for p in snap["pending"]):
                    continue
                c = card("attention", spacing=10, horizontal=True)
                col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
                col.pack_start(label(f"{s['project']} te espera", "title"), False, False, 0)
                col.pack_start(label(f"Claude necesita {s['waiting_reason'] or 'tu respuesta'} en la terminal.",
                                     "muted", "small"), False, False, 0)
                c.pack_start(col, True, True, 0)
                c.pack_end(button("Ir a la carpeta", "ghost", lambda d=s["cwd"]: self._open(d)), False, False, 0)
                self.attention.pack_start(c, False, False, 0)
            if not snap["pending"] and not waiting:
                self.attention.pack_start(label("Nada pendiente. Claude no te necesita ahora mismo.", "muted"),
                                          False, False, 0)
            self.attention.show_all()

        alerts = list(reversed(snap["alerts"]))[:6]
        if self._changed("alerts", alerts):
            self._clear(self.alert_box)
            if not alerts:
                self.alert_box.pack_start(label("Sin alertas.", "muted"), False, False, 0)
            for a in alerts:
                row = Gtk.Box(spacing=10)
                dot = {"crit": C["red"], "warn": C["yellow"], "ok": C["green"]}.get(a["level"], C["blue"])
                row.pack_start(label(f"<span foreground='{dot}'>●</span>", markup=True), False, False, 0)
                col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
                col.pack_start(label(a["title"], "small", wrap=True), False, False, 0)
                if a["body"]:
                    col.pack_start(label(a["body"], "small", "muted", wrap=True), False, False, 0)
                row.pack_start(col, True, True, 0)
                row.pack_end(label(fmt_clock(a["ts"]), "small", "muted"), False, False, 0)
                self.alert_box.pack_start(row, False, False, 0)
            self.alert_box.show_all()

    def _permission_card(self, p: dict) -> Gtk.Box:
        c = card("crit" if p["risk"] == "alto" else "attention", spacing=10)
        head = Gtk.Box(spacing=8)
        head.pack_start(label(f"{p['project']} pide permiso para {p['tool']}", "title"), False, False, 0)
        head.pack_start(pill(f"riesgo {p['risk']}", f"risk-{p['risk']}"), False, False, 0)
        left = max(0, int(p.get("deadline", 0) - time.time()))
        if left:
            head.pack_end(label(f"{left}s, luego pasa a la terminal", "small", "muted"), False, False, 0)
        c.pack_start(head, False, False, 0)
        c.pack_start(label(p["why"].capitalize() + ".", "muted", "small"), False, False, 0)
        code = label(p["detail"] or p["full"], "mono", wrap=True)
        c.pack_start(code, False, False, 0)
        row = Gtk.Box(spacing=8)
        row.pack_start(button("Permitir", "primary", lambda: self.app.decide(p["id"], "allow")), False, False, 0)
        if p.get("suggestions"):
            row.pack_start(button("Permitir siempre", "ghost", lambda: self.app.decide(p["id"], "allow", True)),
                           False, False, 0)
        row.pack_start(button("Denegar", "danger", lambda: self.app.decide(p["id"], "deny")), False, False, 0)
        row.pack_end(button("Responder en la terminal", "ghost", lambda: self.app.decide(p["id"], None)),
                     False, False, 0)
        c.pack_start(row, False, False, 0)
        return c

    # ------------------------------------------------------------------ sesiones
    def _build_sessions(self) -> Gtk.Box:
        page = self._page("Sesiones", "Cada terminal con Claude Code abierta. Clawd las detecta solo, vía hooks.")
        self.sessions_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        page.pack_start(self.sessions_box, False, False, 0)
        return page

    def _refresh_sessions(self, snap: dict) -> None:
        now = snap["now"]
        sessions = snap["sessions"]
        sig = [(s["id"], s["state"], s["tool"], s["detail"], round(s["ctx_pct"] or 0), round(s["cost"], 2),
                s["lines_add"], s["lines_del"], s["subagents"], s["last_message"][:40], int((now - s["last"]) // 30))
               for s in sessions]
        if not self._changed("sessions", sig):
            return
        self._clear(self.sessions_box)
        if not sessions:
            empty = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            empty.pack_start(label("No hay sesiones de Claude Code activas.", "empty", xalign=0.5), False, False, 0)
            hint = label("Abre una terminal y ejecuta claude. Si no aparece, revisa Ajustes → Conexión.",
                         "muted", xalign=0.5, wrap=True)
            empty.pack_start(hint, False, False, 0)
            self.sessions_box.pack_start(empty, False, False, 0)
        for s in sessions:
            c = card("attention" if s["state"] == "waiting" else "crit" if s["state"] == "error" else "", spacing=10)
            head = Gtk.Box(spacing=8)
            head.pack_start(label(s["name"] or s["project"], "title"), False, False, 0)
            head.pack_start(pill(STATE_TEXT.get(s["state"], s["state"]), s["state"]), False, False, 0)
            if s["model"]:
                head.pack_start(label(s["model"], "chip"), False, False, 0)
            if s["subagents"]:
                head.pack_start(label(f"{s['subagents']} subagente(s)", "chip"), False, False, 0)
            head.pack_end(label(f"hace {fmt_duration(now - s['last'])}", "small", "muted"), False, False, 0)
            c.pack_start(head, False, False, 0)
            if s["state"] in ("tool", "waiting") and s["tool"]:
                c.pack_start(label(f"{s['tool']}  {s['detail']}", "mono", ellipsize=True), False, False, 0)
            elif s["last_message"]:
                c.pack_start(label(short(s["last_message"], 220), "small", "muted", wrap=True), False, False, 0)
            ctx_row = Gtk.Box(spacing=10)
            ctx_row.pack_start(label("Contexto", "small", "muted"), False, False, 0)
            bar = Bar(s["ctx_pct"])
            ctx_row.pack_start(bar, True, True, 0)
            ctx_row.pack_start(label("—" if s["ctx_pct"] is None else f"{s['ctx_pct']:.0f}%", "small"), False, False, 0)
            c.pack_start(ctx_row, False, False, 0)
            foot = Gtk.Box(spacing=14)
            for txt in (f"US${s['cost']:.2f}", f"+{s['lines_add']} −{s['lines_del']}", f"{s['turns']} turnos",
                        f"{s['tools_used']} herramientas",
                        f"{s['compactions']} compactaciones" if s["compactions"] else "",
                        f"último turno {fmt_duration(s['last_turn_s'])}" if s["last_turn_s"] else ""):
                if txt:
                    foot.pack_start(label(txt, "small", "muted"), False, False, 0)
            if s["cwd"]:
                foot.pack_end(button("Abrir carpeta", "ghost", lambda d=s["cwd"]: self._open(d)), False, False, 0)
                foot.pack_end(button("Encargar tarea aquí", "ghost", lambda d=s["cwd"]: self._task_here(d)),
                              False, False, 0)
            c.pack_start(foot, False, False, 0)
            self.sessions_box.pack_start(c, False, False, 0)
        self.sessions_box.show_all()

    # ------------------------------------------------------------------ agente
    def _build_agent(self) -> Gtk.Box:
        page = self._page("Agente independiente",
                          "Encarga trabajo a Claude Code y sigue con lo tuyo. Corre en segundo plano, en una rama "
                          "aparte y con tope de gasto. Clawd te avisa al terminar.")
        form = card(spacing=12)
        self.prompt_view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False)
        self.prompt_view.set_size_request(-1, 92)
        self.prompt_view.get_buffer().set_text("")
        form.pack_start(label("¿Qué debe hacer Claude?", "title"), False, False, 0)
        form.pack_start(self.prompt_view, False, False, 0)
        form.pack_start(label("Ej.: «Agrega tests para src/cart.ts y arregla lo que falle» · «Revisa el último commit "
                              "y lista riesgos de seguridad»", "small", "muted", wrap=True), False, False, 0)

        grid = Gtk.Grid(column_spacing=14, row_spacing=10)
        grid.attach(label("Carpeta", "small", "muted"), 0, 0, 1, 1)
        self.folder_btn = Gtk.FileChooserButton(title="Carpeta del proyecto", action=Gtk.FileChooserAction.SELECT_FOLDER)
        self.folder_btn.set_hexpand(True)
        default = self.app.cfg.get("default_project") or os.path.expanduser("~")
        self.folder_btn.set_current_folder(default)
        grid.attach(self.folder_btn, 1, 0, 3, 1)

        grid.attach(label("Permisos", "small", "muted"), 0, 1, 1, 1)
        self.mode_combo = Gtk.ComboBoxText()
        for key, txt in (("plan", "Solo planificar"), ("edit", "Editar archivos"), ("auto", "Automático")):
            self.mode_combo.append(key, txt)
        self.mode_combo.set_active_id(self.app.cfg.get("default_mode", "edit"))
        grid.attach(self.mode_combo, 1, 1, 1, 1)
        self.mode_help = label("", "small", "muted", wrap=True)
        self.mode_combo.connect("changed", lambda *_: self.mode_help.set_text(
            MODES.get(self.mode_combo.get_active_id() or "edit")[1]))
        grid.attach(self.mode_help, 2, 1, 2, 1)

        grid.attach(label("Modelo", "small", "muted"), 0, 2, 1, 1)
        self.model_combo = Gtk.ComboBoxText()
        for key, txt in (("", "Predeterminado"), ("opus", "Opus"), ("sonnet", "Sonnet"), ("haiku", "Haiku")):
            self.model_combo.append(key, txt)
        self.model_combo.set_active_id(self.app.cfg.get("default_model", ""))
        grid.attach(self.model_combo, 1, 2, 1, 1)
        grid.attach(label("Tope US$", "small", "muted", xalign=1), 2, 2, 1, 1)
        self.budget = Gtk.SpinButton.new_with_range(0, 100, 0.5)
        self.budget.set_digits(2)
        self.budget.set_value(float(self.app.cfg.get("default_budget", 2.0)))
        grid.attach(self.budget, 3, 2, 1, 1)

        grid.attach(label("Rama git aparte", "small", "muted"), 0, 3, 1, 1)
        self.branch_sw = Gtk.Switch(active=True, halign=Gtk.Align.START)
        grid.attach(self.branch_sw, 1, 3, 1, 1)
        grid.attach(label("Cuándo", "small", "muted", xalign=1), 2, 3, 1, 1)
        self.when_combo = Gtk.ComboBoxText()
        self.when_combo.append("now", "Ahora")
        self.when_combo.append("reset", "Al reiniciarse el límite")
        self.when_combo.set_active_id("now")
        grid.attach(self.when_combo, 3, 3, 1, 1)
        grid.attach(label("Revisión", "small", "muted"), 0, 4, 1, 1)
        self.council_sw = Gtk.Switch(active=bool(self.app.cfg.get("council_tasks")), halign=Gtk.Align.START)
        grid.attach(self.council_sw, 1, 4, 1, 1)
        grid.attach(label("Varias IA gratis planifican antes y revisan el diff al final (no gasta tu límite).",
                          "small", "muted", wrap=True), 2, 4, 2, 1)
        form.pack_start(grid, False, False, 0)

        actions = Gtk.Box(spacing=10)
        self.form_msg = label("", "small", "muted", wrap=True)
        actions.pack_start(self.form_msg, True, True, 0)
        self.launch_btn = button("Lanzar tarea", "primary", self._launch)
        actions.pack_end(self.launch_btn, False, False, 0)
        form.pack_start(actions, False, False, 0)
        page.pack_start(form, False, False, 0)
        self.mode_combo.emit("changed")

        split = Gtk.Box(spacing=14)
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        left.set_size_request(270, -1)
        left.pack_start(label("TAREAS", "h2"), False, False, 0)
        self.task_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        left.pack_start(self.task_list, False, False, 0)
        split.pack_start(left, False, False, 0)
        self.task_detail = card(spacing=8)
        split.pack_start(self.task_detail, True, True, 0)
        page.pack_start(split, False, False, 0)
        return page

    def _task_here(self, folder: str) -> None:
        self.folder_btn.set_current_folder(folder)
        self.show_page("agent", focus=True)

    def _launch(self) -> None:
        buf = self.prompt_view.get_buffer()
        prompt = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False).strip()
        folder = self.folder_btn.get_filename() or ""
        task = Task(prompt=prompt, cwd=folder, mode=self.mode_combo.get_active_id() or "edit",
                    model=self.model_combo.get_active_id() or "", budget=self.budget.get_value() or None,
                    branch=self.branch_sw.get_active(), schedule=self.when_combo.get_active_id() or "now",
                    council=self.council_sw.get_active())
        try:
            self.app.queue.add(task)
        except ValueError as exc:
            self.form_msg.set_markup(f"<span foreground='{C['red']}'>{GLib.markup_escape_text(str(exc))}</span>")
            return
        if not self.app.queue.claude:
            self.form_msg.set_markup(f"<span foreground='{C['red']}'>No encontré el comando claude. "
                                     "Instala Claude Code para usar el agente.</span>")
        else:
            self.form_msg.set_text("En cola. Te aviso cuando termine." if task.schedule == "now"
                                   else "Programada para cuando se reinicie tu límite de 5 horas.")
        buf.set_text("")
        self._selected_task = task.id
        self.app.cfg["default_project"] = folder
        self.app.save_cfg()
        self.refresh()

    def _refresh_agent(self) -> None:
        tasks = list(reversed(self.app.queue.tasks))[:30]
        sig = [(t.id, t.status, len(t.log), t.cost) for t in tasks] + [self._selected_task]
        if not self._changed("tasks", sig):
            return
        self._clear(self.task_list)
        if not tasks:
            self.task_list.pack_start(label("Aún no hay tareas.", "muted"), False, False, 0)
        if self._selected_task is None and tasks:
            self._selected_task = tasks[0].id
        for t in tasks:
            b = Gtk.Button()
            b.set_can_focus(False)
            b.get_style_context().add_class("navbtn")
            if t.id == self._selected_task:
                b.get_style_context().add_class("active")
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            top = Gtk.Box(spacing=6)
            top.pack_start(pill(TASK_TEXT.get(t.status, t.status), t.status), False, False, 0)
            top.pack_start(label(os.path.basename(t.cwd), "small", "muted", ellipsize=True), True, True, 0)
            col.pack_start(top, False, False, 0)
            col.pack_start(label(t.title, "small", ellipsize=True), False, False, 0)
            b.add(col)
            b.connect("clicked", lambda _b, tid=t.id: self._select_task(tid))
            self.task_list.pack_start(b, False, False, 0)
        self.task_list.show_all()
        self._render_task_detail()

    def _select_task(self, tid: str) -> None:
        self._selected_task = tid
        self._sigs.pop("tasks", None)
        self._refresh_agent()

    def _render_task_detail(self) -> None:
        self._clear(self.task_detail)
        t = self.app.queue.get(self._selected_task) if self._selected_task else None
        if not t:
            self.task_detail.pack_start(label("Selecciona una tarea para ver su progreso.", "muted"), False, False, 0)
            self.task_detail.show_all()
            return
        head = Gtk.Box(spacing=8)
        head.pack_start(pill(TASK_TEXT.get(t.status, t.status), t.status), False, False, 0)
        head.pack_start(label(MODE_TEXT.get(t.mode, t.mode), "chip"), False, False, 0)
        if t.model:
            head.pack_start(label(t.model, "chip"), False, False, 0)
        if t.council:
            head.pack_start(label("◈ Revisión", "chip"), False, False, 0)
        if t.branch_name:
            chip = label("⑂ " + t.branch_name, "chip", ellipsize=True)
            chip.set_max_width_chars(34)
            chip.set_tooltip_text(t.branch_name)
            head.pack_start(chip, False, True, 0)
        meta = []
        if t.cost:
            meta.append(f"US${t.cost:.3f}")
        if t.turns:
            meta.append(f"{t.turns} turnos")
        if t.started:
            meta.append(fmt_duration((t.finished or time.time()) - t.started))
        self.task_detail.pack_start(head, False, False, 0)
        if meta:
            self.task_detail.pack_start(label(" · ".join(meta), "small", "muted"), False, False, 0)
        self.task_detail.pack_start(label(t.prompt, "title", wrap=True, selectable=True), False, False, 0)
        self.task_detail.pack_start(label(t.cwd, "mono", "muted", ellipsize=True), False, False, 0)
        if t.schedule == "reset" and t.status == "queued":
            self.task_detail.pack_start(label("Esperando que se reinicie tu límite de 5 horas.", "small", "muted"),
                                        False, False, 0)
        log = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        icons = {"text": ("·", C["orange"]), "tool": ("›", C["blue"]), "error": ("✗", C["red"]),
                 "deny": ("⦸", C["yellow"]), "done": ("✓", C["green"]), "info": ("·", C["muted"]),
                 "init": ("·", C["muted"]), "warn": ("!", C["yellow"]), "raw": ("·", C["muted"]),
                 "consejo": ("◈", C["orange2"])}
        for e in t.log[-60:]:
            ic, col = icons.get(e["kind"], ("·", C["muted"]))
            row = Gtk.Box(spacing=8)
            row.get_style_context().add_class("logline")
            row.pack_start(label(f"<span foreground='{col}'>{ic}</span>", markup=True), False, False, 0)
            row.pack_start(label(e["text"], "mono" if e["kind"] == "tool" else "small", wrap=True), True, True, 0)
            row.pack_end(label(time.strftime("%H:%M:%S", time.localtime(e["ts"])), "small", "muted"), False, False, 0)
            log.pack_start(row, False, False, 0)
        if t.log:
            self.task_detail.pack_start(Gtk.Separator(), False, False, 4)
            self.task_detail.pack_start(log, False, False, 0)
        if t.result:
            self.task_detail.pack_start(Gtk.Separator(), False, False, 4)
            self.task_detail.pack_start(label("RESULTADO", "h2"), False, False, 0)
            self.task_detail.pack_start(label(t.result, wrap=True, selectable=True), False, False, 0)
        if t.review:
            self.task_detail.pack_start(label("REVISIÓN DEL CONSEJO", "h2"), False, False, 0)
            self.task_detail.pack_start(label(t.review, "small", wrap=True, selectable=True), False, False, 0)
        if t.error:
            self.task_detail.pack_start(label(t.error, "small", wrap=True, selectable=True), False, False, 0)
        if t.diffstat:
            self.task_detail.pack_start(label("CAMBIOS", "h2"), False, False, 0)
            self.task_detail.pack_start(label(t.diffstat, "mono", wrap=True, selectable=True), False, False, 0)
        if t.denials:
            self.task_detail.pack_start(label(f"{t.denials} acción(es) denegadas por el modo de permisos. "
                                              "Prueba el modo Automático si eran necesarias.", "small", "muted",
                                              wrap=True), False, False, 0)
        row = Gtk.Box(spacing=8)
        if t.status in ("queued", "running"):
            row.pack_start(button("Cancelar", "danger", lambda: self.app.queue.cancel(t.id)), False, False, 0)
        else:
            row.pack_start(button("Repetir", "ghost", lambda: (self.app.queue.retry(t.id), self.refresh())),
                           False, False, 0)
        if t.session_id:
            row.pack_start(button("Continuar en terminal", "ghost", lambda: self._resume(t)), False, False, 0)
        row.pack_start(button("Abrir carpeta", "ghost", lambda: self._open(t.cwd)), False, False, 0)
        if t.status not in ("queued", "running"):
            row.pack_end(button("Quitar", "ghost", lambda: (self.app.queue.remove(t.id), self._select_task(None))),
                         False, False, 0)
        self.task_detail.pack_start(row, False, False, 6)
        self.task_detail.show_all()

    def _resume(self, t: Task) -> None:
        cmd = f"cd {json.dumps(t.cwd)} && claude --resume {t.session_id}"
        for term in (["x-terminal-emulator", "-e"], ["gnome-terminal", "--"], ["konsole", "-e"], ["xterm", "-e"]):
            try:
                subprocess.Popen([*term, "bash", "-lc", cmd], start_new_session=True)
                return
            except OSError:
                continue
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(cmd, -1)
        self.form_msg.set_text("Comando copiado al portapapeles: " + cmd)

    # ------------------------------------------------------------------ actividad
    def _build_activity(self) -> Gtk.Box:
        page = self._page("Actividad", "Línea de tiempo de todas las sesiones: prompts, ediciones, comandos y fallos.")
        self.timeline_box = card(spacing=2)
        page.pack_start(self.timeline_box, False, False, 0)
        return page

    def _refresh_activity(self, snap: dict) -> None:
        items = list(reversed(snap["timeline"]))[:120]
        if not self._changed("timeline", [(i["ts"], i["text"]) for i in items[:5]] + [len(items)]):
            return
        self._clear(self.timeline_box)
        if not items:
            self.timeline_box.pack_start(label("Sin actividad todavía.", "muted"), False, False, 0)
        colors = {"ok": C["green"], "warn": C["yellow"], "crit": C["red"]}
        for i in items:
            row = Gtk.Box(spacing=10)
            row.get_style_context().add_class("logline")
            row.pack_start(label(time.strftime("%H:%M:%S", time.localtime(i["ts"])), "small", "muted"), False, False, 0)
            col = colors.get(i["level"], C["orange"])
            row.pack_start(label(f"<span foreground='{col}'>{GLib.markup_escape_text(i['icon'])}</span>", markup=True),
                           False, False, 0)
            row.pack_start(label(i["project"], "chip"), False, False, 0)
            row.pack_start(label(i["text"], "small", ellipsize=True), True, True, 0)
            self.timeline_box.pack_start(row, False, False, 0)
        self.timeline_box.show_all()

    # ------------------------------------------------------------------ ajustes
    def _build_settings(self) -> Gtk.Box:
        page = self._page("Ajustes", "Todo queda en tu equipo: sin cuentas, sin telemetría, sin servidores externos.")
        conn = card(spacing=10)
        conn.pack_start(label("Conexión con Claude Code", "title"), False, False, 0)
        self.conn_status = label("", "small", "muted", wrap=True)
        conn.pack_start(self.conn_status, False, False, 0)
        row = Gtk.Box(spacing=8)
        self.connect_btn = button("Conectar", "primary", lambda: self._connect(True))
        row.pack_start(self.connect_btn, False, False, 0)
        row.pack_start(button("Desconectar", "ghost", lambda: self._connect(False)), False, False, 0)
        row.pack_start(button("Probar con una demo", "ghost", self.app.run_demo), False, False, 0)
        conn.pack_start(row, False, False, 0)
        page.pack_start(conn, False, False, 0)

        prefs = card(spacing=12)
        prefs.pack_start(label("Comportamiento", "title"), False, False, 0)
        self._switch(prefs, "approvals", "Aprobar permisos desde Clawd",
                     "Cuando Claude pida permiso, la burbuja muestra Permitir / Denegar. Si no respondes a tiempo, "
                     "la pregunta pasa a la terminal como siempre.", on_change=lambda v: self._connect(True))
        self._switch(prefs, "desktop_notifications", "Notificaciones de escritorio",
                     "Avisos del sistema cuando Claude termina una tarea larga, se atasca o te espera.")
        self._switch(prefs, "sounds", "Sonidos", "Un sonido corto en alertas importantes.")
        self._switch(prefs, "speak_alerts", "Leer alertas en voz alta", "Usa la voz configurada de Clawd.", False)
        self._switch(prefs, "follow_claude", "Mostrar lo que hace Claude en la burbuja",
                     "Clawd comenta en vivo: qué archivo edita, qué comando corre.")
        page.pack_start(prefs, False, False, 0)

        th = card(spacing=10)
        th.pack_start(label("Umbrales", "title"), False, False, 0)
        grid = Gtk.Grid(column_spacing=14, row_spacing=8)
        for i, (key, text, lo, hi) in enumerate((("usage_warn", "Avisar del límite de uso al (%)", 50, 99),
                                                 ("context_warn", "Avisar del contexto al (%)", 50, 99),
                                                 ("loop_failures", "Fallos iguales para «atascado»", 2, 10),
                                                 ("approval_wait", "Segundos para responder un permiso", 10, 300))):
            grid.attach(label(text, "small"), 0, i, 1, 1)
            spin = Gtk.SpinButton.new_with_range(lo, hi, 1)
            spin.set_value(float(self.app.cfg.get(key, self.app.hub.cfg.get(key, 40))))
            spin.connect("value-changed", lambda s, k=key: self._set_cfg(k, int(s.get_value())))
            grid.attach(spin, 1, i, 1, 1)
        th.pack_start(grid, False, False, 0)
        page.pack_start(th, False, False, 0)

        priv = card(spacing=6)
        priv.pack_start(label("Privacidad y seguridad", "title"), False, False, 0)
        for line in ("Clawd habla con Claude Code por un socket local (permisos 0600): solo tu usuario puede usarlo.",
                     "No guarda tus prompts ni tu código: solo estado de sesión, métricas y la línea de tiempo en memoria.",
                     "El agente corre con el modo de permisos que elijas, tope de gasto y rama git aparte.",
                     "Desconectar restaura tu settings.json original (se guarda un respaldo al conectar)."):
            priv.pack_start(label("· " + line, "small", "muted", wrap=True), False, False, 0)
        page.pack_start(priv, False, False, 0)
        return page

    def _switch(self, box, key, title, desc, default=True, on_change=None) -> None:
        row = Gtk.Box(spacing=12)
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        col.pack_start(label(title), False, False, 0)
        col.pack_start(label(desc, "small", "muted", wrap=True), False, False, 0)
        row.pack_start(col, True, True, 0)
        sw = Gtk.Switch(active=bool(self.app.cfg.get(key, default)), valign=Gtk.Align.CENTER)

        def changed(s, _p):
            self._set_cfg(key, s.get_active())
            if on_change:
                on_change(s.get_active())
        sw.connect("notify::active", changed)
        row.pack_end(sw, False, False, 0)
        box.pack_start(row, False, False, 0)

    def _set_cfg(self, key, value) -> None:
        self.app.cfg[key] = value
        if key in self.app.hub.cfg:
            self.app.hub.cfg[key] = value
        self.app.save_cfg()

    def _connect(self, on: bool) -> None:
        try:
            msg = self.app.connect_claude(bool(self.app.cfg.get("approvals"))) if on else self.app.disconnect_claude()
        except SystemExit as exc:
            msg = str(exc)
        self.conn_status.set_text(msg)
        self._sigs.pop("conn", None)

    def _refresh_settings(self) -> None:
        st = self.app.bridge_status()
        if not self._changed("conn", st):
            return
        if st.get("hooks"):
            txt = (f"Conectada: {len(st['hooks'])} hooks"
                   f"{', statusline' if st.get('statusline') else ''}"
                   f"{', aprobaciones desde Clawd' if st.get('approvals') else ''}. Archivo: {st['settings']}")
            self.connect_btn.set_label("Reconectar")
        else:
            txt = "Sin conectar. Pulsa Conectar para instalar los hooks y la statusline (no pisa tu configuración)."
            self.connect_btn.set_label("Conectar")
        if not st.get("claude"):
            txt += " · No encontré el comando claude en este equipo."
        self.conn_status.set_text(txt)

    # ------------------------------------------------------------------ util
    def _open(self, path: str) -> None:
        try:
            subprocess.Popen(["xdg-open", path], start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass

    def refresh(self) -> None:
        snap = self.app.hub.snapshot()
        self._refresh_overview(snap)
        self._refresh_sessions(snap)
        self._refresh_agent()
        self._refresh_activity(snap)
        self._refresh_settings()
        self._refresh_guard(snap)
        self._refresh_apps(snap)
        self._refresh_missions(snap)
        t = snap["totals"]
        need = t["waiting"] + len(snap["pending"])
        running = sum(1 for x in self.app.queue.tasks if x.status in ("running", "queued"))
        blocked = (snap.get("guard") or {}).get("stats", {}).get("deny", 0)
        orch = getattr(self.app, "orch", None)
        mission_alerts = (len([d for d in orch.disclosure.pending.values() if d.decision in (None, "pending")])
                          + sum(1 for m in orch.list_missions() if m.state in ("queued", "running"))) if orch else 0
        for key, count in (("overview", need), ("sessions", len(snap["sessions"])), ("agent", running),
                           ("missions", mission_alerts), ("guard", blocked)):
            badge = self.nav[key][1]
            badge.set_text(str(count))
            badge.set_visible(count > 0)
        n = len(snap["sessions"])
        u = snap["usage"]
        sub = f"{n} sesión{'es' if n != 1 else ''}"
        if u["five_hour"] is not None:
            sub += f" · 5 h al {u['five_hour']:.0f}%"
        if need:
            sub += f" · {need} esperándote"
        act = getattr(self.app, "activity", None)
        if act and act.get("name"):
            sub += f" · {act['name']} trabajando"
        self.subtitle_set(sub)
