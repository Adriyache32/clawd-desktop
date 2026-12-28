"""Páginas v5 del Centro de mando: Bienvenida, Tutorial, Revisión, Modelos,
Extensiones y Guardián. Es un mixin de `Panel` para no inflar panel.py.

Regla: todo lo que toca la red o la CLI de Claude corre en un hilo y vuelve a
GTK con GLib.idle_add. La interfaz nunca se congela.
"""
from __future__ import annotations

import shlex
import threading
import time

from gi.repository import GLib, Gtk

from . import council as CO
from . import extensions as X
from . import guard as G
from . import onboarding as O
from . import providers as P
from .core import short


def _w():
    """Ayudantes compartidos con panel.py (import tardío para evitar ciclos)."""
    from . import panel
    return panel


def bg(work, done=None) -> None:
    """Corre `work()` en un hilo y entrega el resultado a `done(res)` en el hilo de GTK."""
    def run():
        try:
            res = work()
        except Exception as exc:  # noqa: BLE001 - se muestra al usuario
            res = exc
        if done:
            GLib.idle_add(lambda: (done(res), False)[1])
    threading.Thread(target=run, daemon=True).start()


def mark(ok: bool) -> str:
    C = _w().C
    return f"<span foreground='{C['green'] if ok else C['muted']}'>{'✓' if ok else '○'}</span>"


def esc(text) -> str:
    return GLib.markup_escape_text(str(text))


EXAMPLES = [("SQLite o Postgres", "¿SQLite o Postgres para una app de inventario con 5 usuarios?"),
            ("Autenticación de una API", "¿Cómo estructuro la autenticación de una API con FastAPI y JWT?"),
            ("Monorepo o varios repos", "¿Monorepo o varios repos para un equipo de 4 personas?"),
            ("Revisar mi arquitectura", "Tengo un frontend React, una API Node y una cola de trabajos. ¿Qué riesgos ves y qué "
                                        "simplificarías?")]


class MorePages:
    """Se mezcla en Panel. Usa self.app, self._page, self._clear, self._set_cfg, self.show_page."""

    # ================================================================ bienvenida
    def _build_welcome(self) -> Gtk.Box:
        W = _w()
        page = self._page("Bienvenida", "Clawd se configura con un comando y queda lista para trabajar con Claude Code.")
        hero = W.card("attention", spacing=12)
        hero.pack_start(W.label("Deja todo listo en un clic", "h1"), False, False, 0)
        hero.pack_start(W.label("Conecto Claude Code, activo el Guardián, elijo el mejor modelo gratis para tu equipo "
                                "e instalo las skills en español. Nada es irreversible: Desconectar deja todo como "
                                "estaba.", "lead", wrap=True), False, False, 0)
        row = Gtk.Box(spacing=12)
        self.setup_btn = W.button("Dejar todo listo", "primary", self._run_setup)
        self.setup_btn.set_size_request(220, 44)
        row.pack_start(self.setup_btn, False, False, 0)
        self.setup_plugins = Gtk.CheckButton(label="Instalar también los plugins Esenciales (requiere internet)")
        self.setup_plugins.set_active(True)
        row.pack_start(self.setup_plugins, False, False, 0)
        hero.pack_start(row, False, False, 0)
        self.setup_msg = W.label("", "small", "muted", wrap=True)
        hero.pack_start(self.setup_msg, False, False, 0)
        self.setup_result = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        hero.pack_start(self.setup_result, False, False, 0)
        page.pack_start(hero, False, False, 0)

        page.pack_start(W.label("TU EQUIPO", "h2"), False, False, 0)
        self.detect_box = W.card(spacing=10)
        self.detect_box.pack_start(W.label("Revisando tu equipo…", "muted"), False, False, 0)
        page.pack_start(self.detect_box, False, False, 0)

        nxt = Gtk.Box(spacing=10)
        nxt.pack_start(W.button("Ver el tutorial (2 min)", "ghost", lambda: self.show_page("tutorial")), False, False, 0)
        nxt.pack_start(W.button("Probar con una demo", "ghost", self.app.run_demo), False, False, 0)
        page.pack_start(nxt, False, False, 0)
        return page

    def _load_welcome(self) -> None:
        bg(O.detect, self._show_detect)

    def _show_detect(self, d) -> None:
        W = _w()
        self._clear(self.detect_box)
        if isinstance(d, Exception):
            self.detect_box.pack_start(W.label(f"No pude revisar el equipo: {d}", "muted", wrap=True), False, False, 0)
        else:
            for ok, title, detail in O.checklist(d):
                row = Gtk.Box(spacing=12)
                row.pack_start(W.label(mark(ok), markup=True), False, False, 0)
                col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
                col.pack_start(W.label(title, "title"), False, False, 0)
                col.pack_start(W.label(detail, "small", "muted", wrap=True), False, False, 0)
                row.pack_start(col, True, True, 0)
                self.detect_box.pack_start(row, False, False, 0)
        if self.app.cfg.get("setup_done") and not self.setup_result.get_children():
            self.setup_msg.set_text("Ya está configurada. Puedes repetirlo cuando quieras: no duplica nada.")
            self.setup_btn.set_label("Repetir configuración")
        self.detect_box.show_all()

    def _run_setup(self) -> None:
        self.setup_btn.set_sensitive(False)
        self.setup_btn.set_label("Configurando…")
        self._clear(self.setup_result)
        cfg = dict(self.app.cfg)
        plugins = self.setup_plugins.get_active()

        def say(msg):
            GLib.idle_add(lambda: (self.setup_msg.set_text(msg), False)[1])

        def done(steps):
            W = _w()
            self.setup_btn.set_sensitive(True)
            if isinstance(steps, Exception):
                self.setup_btn.set_label("Reintentar")
                self.setup_msg.set_text(f"Algo falló: {steps}")
                return
            for k in ("approvals", "guard_level", "brain", "setup_done"):
                if k in cfg:
                    self._set_cfg(k, cfg[k])
            self.setup_btn.set_label("Listo")
            self.setup_msg.set_text("Clawd quedó lista. Reinicia tus sesiones de Claude Code para que tomen los cambios.")
            for ok, text in steps:
                self.setup_result.pack_start(W.label(f"{mark(ok)}  {esc(text)}", "small", markup=True, wrap=True),
                                             False, False, 0)
            self.setup_result.show_all()
            self._sigs.pop("conn", None)
            self._load_welcome()
        bg(lambda: O.autosetup(cfg, plugins=plugins, progress=say), done)

    # ================================================================ tutorial
    def _build_tutorial(self) -> Gtk.Box:
        W = _w()
        page = self._page("Tutorial", "Ocho pasos cortos. Cada uno tiene un botón para probarlo en vivo.")
        top = W.card(spacing=8)
        self.tut_text = W.label("", "title")
        top.pack_start(self.tut_text, False, False, 0)
        self.tut_bar = W.Bar(0, 8, "orange")
        top.pack_start(self.tut_bar, False, False, 0)
        page.pack_start(top, False, False, 0)
        self.tut_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        page.pack_start(self.tut_box, False, False, 0)
        self._render_tutorial()
        return page

    def _render_tutorial(self) -> None:
        W = _w()
        done = set(self.app.cfg.get("tutorial") or [])
        self._clear(self.tut_box)
        n = sum(1 for s in O.TUTORIAL if s[0] in done)
        self.tut_text.set_text(f"{n} de {len(O.TUTORIAL)} pasos" + (" · ¡completo!" if n == len(O.TUTORIAL) else ""))
        self.tut_bar.pct = 100 * n / len(O.TUTORIAL)
        self.tut_bar.queue_draw()
        for i, (key, title, desc, cta, action) in enumerate(O.TUTORIAL, 1):
            c = W.card(spacing=14, horizontal=True)
            num = W.label(str(i) if key not in done else "✓", "stat-num", xalign=0.5)
            num.set_size_request(40, -1)
            c.pack_start(num, False, False, 0)
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            col.pack_start(W.label(title, "title"), False, False, 0)
            col.pack_start(W.label(desc, "small", "muted", wrap=True), False, False, 0)
            c.pack_start(col, True, True, 0)
            btn = W.button(cta, "ghost" if key in done else "primary",
                           lambda k=key, a=action: self._tutorial_go(k, a))
            btn.set_valign(Gtk.Align.CENTER)
            c.pack_end(btn, False, False, 0)
            self.tut_box.pack_start(c, False, False, 0)
        self.tut_box.show_all()

    def _tutorial_go(self, key: str, action: str) -> None:
        done = list(self.app.cfg.get("tutorial") or [])
        if key not in done:
            done.append(key)
            self._set_cfg("tutorial", done)
        self._render_tutorial()
        if action == "demo":
            self.app.run_demo()
        elif action.startswith("page:"):
            self.show_page(action[5:])

    # ================================================================ consejo
    def _build_council(self) -> Gtk.Box:
        W = _w()
        page = self._page("Revisión por varios modelos", "Varias IA responden por separado y una síntesis reúne en qué coinciden, "
                                     "en qué difieren y con cuánta confianza. Usa modelos gratis: no gasta tu límite.")
        form = W.card(spacing=10)
        self.council_q = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False)
        self.council_q.set_size_request(-1, 70)
        form.pack_start(W.label("Tu pregunta", "title"), False, False, 0)
        form.pack_start(self.council_q, False, False, 0)
        ex = Gtk.Box(spacing=6)
        ex.pack_start(W.label("Ideas:", "small", "muted"), False, False, 0)
        for title, q in EXAMPLES:
            b = W.button(title, "ghost", lambda q=q: self.council_q.get_buffer().set_text(q))
            b.set_tooltip_text(q)
            ex.pack_start(b, False, False, 0)
        form.pack_start(ex, False, False, 0)
        row = Gtk.Box(spacing=10)
        self.council_members = W.label("Buscando modelos…", "small", "muted", wrap=True)
        row.pack_start(self.council_members, True, True, 0)
        self.council_claude = Gtk.CheckButton(label="Sumar a Claude")
        self.council_claude.set_tooltip_text("Agrega a tu Claude Code como miembro (gasta de tu límite).")
        self.council_claude.connect("toggled", lambda *_: self._load_council())
        row.pack_start(self.council_claude, False, False, 0)
        self.council_btn = W.button("Revisar con varios modelos", "primary", self._ask_council)
        row.pack_end(self.council_btn, False, False, 0)
        form.pack_start(row, False, False, 0)
        page.pack_start(form, False, False, 0)
        self.council_out = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        page.pack_start(self.council_out, False, False, 0)
        self._council_list: list[dict] = []
        return page

    def _load_council(self) -> None:
        inc = self.council_claude.get_active()

        def done(members):
            if isinstance(members, Exception):
                members = []
            self._council_list = members
            if len(members) < 2:
                self.council_members.set_text(CO.NEEDS_MORE)
            else:
                self.council_members.set_text("Miembros: " + " · ".join(P.label(m) for m in members))
        bg(lambda: CO.pick_members(include_claude=inc), done)

    def _ask_council(self) -> None:
        W = _w()
        buf = self.council_q.get_buffer()
        q = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False).strip()
        if not q:
            self.council_members.set_text("Escribe una pregunta primero.")
            return
        members = self._council_list
        if len(members) < 2:
            self.council_members.set_text(CO.NEEDS_MORE)
            return
        self.council_btn.set_sensitive(False)
        self.council_btn.set_label("Deliberando…")
        self._clear(self.council_out)
        grid = Gtk.Box(spacing=12, homogeneous=True)
        cols = []
        for m in members:
            c = W.card(spacing=6)
            head = Gtk.Box(spacing=6)
            who = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            who.pack_start(W.label(m["model"], "title", ellipsize=True), False, False, 0)
            prov = P.PROVIDERS.get(m["provider"])
            who.pack_start(W.label(prov.name if prov else m["provider"], "small", "muted", ellipsize=True),
                           False, False, 0)
            head.pack_start(who, True, True, 0)
            st = W.pill("pensando", "running")
            st.set_valign(Gtk.Align.START)
            head.pack_end(st, False, False, 0)
            c.pack_start(head, False, False, 0)
            body = W.label("…", "small", "muted", wrap=True, selectable=True)
            c.pack_start(body, False, False, 0)
            grid.pack_start(c, True, True, 0)
            cols.append((st, body))
        self.council_syn = W.card("attention", spacing=8)
        self.council_syn.pack_start(W.label("La síntesis espera las opiniones…", "muted"), False, False, 0)
        self.council_out.pack_start(self.council_syn, False, False, 0)
        self.council_out.pack_start(W.label("OPINIONES INDEPENDIENTES", "h2"), False, False, 0)
        self.council_out.pack_start(grid, False, False, 0)
        self.council_out.show_all()

        def prog(kind, d):
            def ui():
                if kind == "member":
                    st, body = cols[d["index"]]
                    st.set_text(f"{d['seconds']} s" if d["answer"] else "falló")
                    ctx = st.get_style_context()
                    ctx.remove_class("running")
                    ctx.add_class("done" if d["answer"] else "failed")
                    body.set_text(short(d["answer"] or d["error"], 900))
                elif kind == "chair":
                    self._clear(self.council_syn)
                    self.council_syn.pack_start(W.label(f"Sintetiza {P.label(d['chair'])}…", "muted"), False, False, 0)
                    self.council_syn.show_all()
                return False
            GLib.idle_add(ui)

        def done(out):
            self.council_btn.set_sensitive(True)
            self.council_btn.set_label("Revisar con varios modelos")
            self._clear(self.council_syn)
            if isinstance(out, Exception) or out.get("error"):
                err = out if isinstance(out, Exception) else out["error"]
                self.council_syn.pack_start(W.label(str(err), "small", wrap=True), False, False, 0)
            else:
                self._render_synthesis(self.council_syn, out)
            self.council_syn.show_all()
        bg(lambda: CO.ask(q, members=members, on_progress=prog), done)

    def _render_synthesis(self, box: Gtk.Box, out: dict) -> None:
        W = _w()
        sec = CO.sections(out["synthesis"])
        head = Gtk.Box(spacing=8)
        head.pack_start(W.label("SÍNTESIS DEL CONSEJO", "h2"), False, False, 0)
        conf = (sec.get("CONFIANZA") or "").lower()
        cls = "done" if conf.startswith("alta") else "waiting" if conf.startswith("media") else "error"
        if conf:
            head.pack_start(W.pill("confianza " + conf.split()[0].strip(".,"), cls), False, False, 0)
        head.pack_end(W.label(f"{out['seconds']} s · síntesis {P.label(out.get('chair'))}", "small", "muted"),
                      False, False, 0)
        box.pack_start(head, False, False, 0)
        box.pack_start(W.label(sec["RESPUESTA"] or out["synthesis"], wrap=True, selectable=True), False, False, 0)
        two = Gtk.Box(spacing=12, homogeneous=True)
        for key, title in (("COINCIDEN", "En qué coinciden"), ("DIFIEREN", "En qué difieren")):
            if sec.get(key):
                c = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
                c.pack_start(W.label(title, "title"), False, False, 0)
                c.pack_start(W.label(sec[key], "small", "muted", wrap=True, selectable=True), False, False, 0)
                two.pack_start(c, True, True, 0)
        box.pack_start(two, False, False, 0)
        if out.get("note"):
            box.pack_start(W.label(out["note"], "small", "muted"), False, False, 0)

    # ================================================================ modelos
    def _build_models(self) -> Gtk.Box:
        W = _w()
        page = self._page("Modelos", "El cerebro del chat de Clawd y de la revisión por varios modelos. Clawd elige el proveedor disponible de mayor calidad; "
                                     "tú solo pegas una clave gratis si quieres respuestas mejores.")
        self.brain_card = W.card("attention", spacing=6)
        page.pack_start(self.brain_card, False, False, 0)
        opts = Gtk.Box(spacing=10)
        self._switch(opts, "prefer_local", "Preferir modelos locales",
                     "Si tienes Ollama, se usa primero: privado y sin límites.", True,
                     on_change=lambda _v: self._load_models(refresh=True))
        page.pack_start(opts, False, False, 0)
        page.pack_start(W.label("RECOMENDADOS PARA TI", "h2"), False, False, 0)
        self.recs_box = W.card(spacing=8)
        page.pack_start(self.recs_box, False, False, 0)
        page.pack_start(W.label("PROVEEDORES GRATUITOS", "h2"), False, False, 0)
        self.prov_box = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=2,
                                    min_children_per_line=1, column_spacing=12, row_spacing=12, homogeneous=True)
        page.pack_start(self.prov_box, False, False, 0)
        page.pack_start(W.label("Las claves se guardan solo en tu equipo (~/.config/clawd/keys.json, permisos 0600). "
                                "Los límites gratuitos cambian seguido: Clawd salta al siguiente modelo si uno falla.",
                                "small", "muted", wrap=True), False, False, 0)
        return page

    def _load_models(self, refresh: bool = False) -> None:
        prefer = bool(self.app.cfg.get("prefer_local", True))
        bg(lambda: (P.recommend(prefer_local=prefer), P.ollama_pick(), P.ollama_models()), self._show_models)

    def _show_models(self, res) -> None:
        W = _w()
        C = W.C
        self._clear(self.brain_card)
        self._clear(self.recs_box)
        if isinstance(res, Exception):
            self.recs_box.pack_start(W.label(str(res), "muted"), False, False, 0)
            self.recs_box.show_all()
            return
        recs, (pick, why), local = res
        brain = self.app.cfg.get("brain")
        auto = not brain
        current = brain or (recs[0] if recs else None)
        self.brain_card.pack_start(W.label("CEREBRO ACTUAL", "h2"), False, False, 0)
        line = Gtk.Box(spacing=10)
        line.pack_start(W.label(P.label(current) if current else "Ninguno disponible", "h1"), False, False, 0)
        line.pack_start(W.pill("automático" if auto else "elegido por ti", "done" if auto else "waiting"), False, False, 0)
        if not auto:
            line.pack_end(W.button("Volver a automático", "ghost",
                                   lambda: (self._set_cfg("brain", None), self._load_models())), False, False, 0)
        self.brain_card.pack_start(line, False, False, 0)
        self.brain_card.pack_start(W.label("Si falla, Clawd prueba el siguiente de la lista sin que hagas nada.",
                                           "small", "muted"), False, False, 0)
        if not recs:
            self.recs_box.pack_start(W.label("Sin modelos disponibles. Pega una clave gratis abajo o instala Ollama.",
                                             "muted", wrap=True), False, False, 0)
        for i, r in enumerate(recs):
            row = Gtk.Box(spacing=10)
            row.pack_start(W.label(f"<span foreground='{C['orange']}'><b>{i + 1}</b></span>", markup=True), False, False, 0)
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            col.pack_start(W.label(P.label(r), "title", ellipsize=True), False, False, 0)
            col.pack_start(W.label(r["reason"], "small", "muted", ellipsize=True), False, False, 0)
            row.pack_start(col, True, True, 0)
            if r.get("private"):
                row.pack_start(W.pill("privado", "done"), False, False, 0)
            is_cur = current and r["provider"] == current.get("provider") and r["model"] == current.get("model")
            b = W.button("En uso" if is_cur else "Usar", "ghost",
                         lambda r=r: (self._set_cfg("brain", {"provider": r["provider"], "model": r["model"]}),
                                      self._load_models()))
            b.set_sensitive(not is_cur)
            row.pack_end(b, False, False, 0)
            self.recs_box.pack_start(row, False, False, 0)
        if not local:
            tip = W.label(f"Revisión por varios modelos: con tu RAM, instala Ollama y el modelo {pick} ({why}) para tener un cerebro "
                          f"privado y sin límites:  ollama pull {pick}", "small", "muted", wrap=True, selectable=True)
            self.recs_box.pack_start(tip, False, False, 0)
        self._render_providers()
        self.brain_card.show_all()
        self.recs_box.show_all()

    def _render_providers(self) -> None:
        W = _w()
        for child in self.prov_box.get_children():
            self.prov_box.remove(child)
            child.destroy()
        for pid, p in P.PROVIDERS.items():
            if pid == "claude":
                continue
            c = W.card(spacing=6)
            head = Gtk.Box(spacing=8)
            head.pack_start(W.label(p.name, "title", ellipsize=True), True, True, 0)
            src = P.key_source(pid) if p.needs_key else ""
            ready = (not p.needs_key) or bool(P.key_for(pid))
            head.pack_end(W.pill("listo" if ready else "sin clave", "done" if ready else "idle"), False, False, 0)
            c.pack_start(head, False, False, 0)
            c.pack_start(W.label(p.free, "small", "muted", wrap=True), False, False, 0)
            if src:
                c.pack_start(W.label(f"Clave desde: {src}", "small", "muted"), False, False, 0)
            msg = W.label("", "small", "muted", wrap=True)
            row = Gtk.Box(spacing=6)
            if p.needs_key or pid == "pollinations":
                entry = Gtk.Entry(placeholder_text="Pega tu clave aquí", visibility=False)
                entry.set_hexpand(True)
                row.pack_start(entry, True, True, 0)
                row.pack_start(W.button("Guardar y probar", "primary",
                                        lambda pid=pid, e=entry, m=msg: self._save_key(pid, e, m)), False, False, 0)
            else:
                row.pack_start(W.button("Probar", "ghost", lambda pid=pid, m=msg: self._test_provider(pid, m)),
                               False, False, 0)
            c.pack_start(row, False, False, 0)
            if p.signup:
                link = Gtk.LinkButton.new_with_label(p.signup, "Obtener clave gratis" if p.needs_key else "Sitio")
                link.set_halign(Gtk.Align.START)
                c.pack_start(link, False, False, 0)
            c.pack_start(msg, False, False, 0)
            self.prov_box.add(c)
        self.prov_box.show_all()

    def _save_key(self, pid: str, entry: Gtk.Entry, msg: Gtk.Label) -> None:
        key = entry.get_text().strip()
        if not key:
            msg.set_text("Pega la clave primero.")
            return
        P.save_key(pid, key)
        entry.set_text("")
        self._test_provider(pid, msg, reload=True)

    def _test_provider(self, pid: str, msg: Gtk.Label, reload: bool = False) -> None:
        msg.set_text("Probando…")

        def done(res):
            ok, text = res if not isinstance(res, Exception) else (False, str(res))
            msg.set_text(("✓ " if ok else "✗ ") + text)
            if reload and ok:
                self._load_models(refresh=True)
        bg(lambda: P.test(pid), done)

    # ================================================================ extensiones
    def _build_extensions(self) -> Gtk.Box:
        W = _w()
        page = self._page("Extensiones", "Plugins, servidores MCP y skills para Claude Code, con un clic. "
                                         "Todo se instala en tu usuario y se quita igual de fácil.")
        page.pack_start(W.label("PAQUETES", "h2"), False, False, 0)
        packs = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=5, min_children_per_line=3,
                            column_spacing=10, row_spacing=10, homogeneous=True)
        desc = {"esencial": "Lo mínimo para trabajar mejor desde hoy.", "equipo": "Revisión de PR y flujo de equipo.",
                "seguridad": "Avisos de seguridad mientras edita.", "web": "Navegador real y mejor diseño.",
                "super": "Todo lo recomendado, de una vez."}
        self.pack_msg = W.label("", "small", "muted", wrap=True)
        for key, (title, names) in X.PACKS.items():
            c = W.card("attention" if key == "super" else "", spacing=6)
            c.pack_start(W.label(title, "title"), False, False, 0)
            c.pack_start(W.label(desc.get(key, ""), "small", "muted", wrap=True), False, False, 0)
            c.pack_start(W.label(", ".join(names), "small", wrap=True), False, False, 0)
            c.pack_end(W.button("Instalar paquete", "primary" if key in ("esencial", "super") else "ghost",
                                lambda k=key: self._install_pack(k)), False, False, 0)
            packs.add(c)
        page.pack_start(packs, False, False, 0)
        page.pack_start(self.pack_msg, False, False, 0)

        page.pack_start(W.label("PLUGINS RECOMENDADOS", "h2"), False, False, 0)
        self.plug_box = W.card(spacing=8)
        self.plug_box.pack_start(W.label("Consultando Claude Code…", "muted"), False, False, 0)
        page.pack_start(self.plug_box, False, False, 0)
        search = W.card(spacing=8)
        search.pack_start(W.label("Buscar en el directorio oficial (más de 7.000 plugins)", "title"), False, False, 0)
        self.plug_search = Gtk.SearchEntry(placeholder_text="Ej.: docker, supabase, figma, testing…")
        self.plug_search.connect("activate", lambda *_: self._search_plugins())
        search.pack_start(self.plug_search, False, False, 0)
        self.plug_results = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        search.pack_start(self.plug_results, False, False, 0)
        page.pack_start(search, False, False, 0)

        page.pack_start(W.label("SERVIDORES MCP", "h2"), False, False, 0)
        self.mcp_box = W.card(spacing=8)
        page.pack_start(self.mcp_box, False, False, 0)
        custom = W.card(spacing=8)
        custom.pack_start(W.label("Agregar un MCP propio", "title"), False, False, 0)
        row = Gtk.Box(spacing=8)
        self.mcp_name = Gtk.Entry(placeholder_text="nombre")
        self.mcp_cmd = Gtk.Entry(placeholder_text="comando (npx -y paquete) o URL https://…")
        self.mcp_cmd.set_hexpand(True)
        row.pack_start(self.mcp_name, False, False, 0)
        row.pack_start(self.mcp_cmd, True, True, 0)
        row.pack_start(W.button("Agregar", "primary", self._add_custom_mcp), False, False, 0)
        custom.pack_start(row, False, False, 0)
        self.mcp_msg = W.label("", "small", "muted", wrap=True)
        custom.pack_start(self.mcp_msg, False, False, 0)
        page.pack_start(custom, False, False, 0)

        page.pack_start(W.label("SKILLS", "h2"), False, False, 0)
        self.skill_box = W.card(spacing=8)
        page.pack_start(self.skill_box, False, False, 0)
        create = W.card(spacing=8)
        create.pack_start(W.label("Crear una skill", "title"), False, False, 0)
        create.pack_start(W.label("Una skill le enseña a Claude cómo hacer algo a tu manera. Claude la usa sola cuando "
                                  "la descripción calza con lo que pides.", "small", "muted", wrap=True), False, False, 0)
        self.sk_name = Gtk.Entry(placeholder_text="nombre (ej.: estilo-de-mi-equipo)")
        self.sk_desc = Gtk.Entry(placeholder_text="cuándo usarla (ej.: al escribir componentes React)")
        self.sk_body = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR)
        self.sk_body.set_size_request(-1, 70)
        for w in (self.sk_name, self.sk_desc, self.sk_body):
            create.pack_start(w, False, False, 0)
        row = Gtk.Box(spacing=8)
        self.sk_msg = W.label("", "small", "muted", wrap=True)
        row.pack_start(self.sk_msg, True, True, 0)
        row.pack_end(W.button("Crear skill", "primary", self._create_skill), False, False, 0)
        create.pack_start(row, False, False, 0)
        page.pack_start(create, False, False, 0)
        return page

    def _load_extensions(self) -> None:
        bg(lambda: {"plugins": X.installed_plugins(), "mcp": X.mcp_servers(), "skills": X.skills(),
                    "bundled": X.bundled_skills(), "claude": bool(X.claude_exe())}, self._show_extensions)

    def _show_extensions(self, s) -> None:
        W = _w()
        for box in (self.plug_box, self.mcp_box, self.skill_box):
            self._clear(box)
        if isinstance(s, Exception):
            self.plug_box.pack_start(W.label(str(s), "muted"), False, False, 0)
            self.plug_box.show_all()
            return
        have = {p["name"]: p for p in s.get("plugins", [])}
        if not s.get("claude"):
            self.plug_box.pack_start(W.label("Instala Claude Code para usar plugins.", "muted"), False, False, 0)
        for name, cat, desc in X.RECOMMENDED:
            self.plug_box.pack_start(self._ext_row(name, desc, cat, name in have,
                                                   lambda n=name: self._ext_action(X.install_plugin, n),
                                                   lambda n=name: self._ext_action(X.uninstall_plugin, n)),
                                     False, False, 0)
        extra = [n for n in have if n not in {r[0] for r in X.RECOMMENDED}]
        if extra:
            self.plug_box.pack_start(W.label("También instalados: " + ", ".join(extra), "small", "muted", wrap=True),
                                     False, False, 0)
        servers = s.get("mcp", {})
        for m in X.MCP_CATALOG:
            self.mcp_box.pack_start(self._ext_row(m["title"], m["desc"], m["needs"], m["name"] in servers,
                                                  lambda n=m["name"]: self._ext_action(X.add_mcp_from_catalog, n),
                                                  lambda n=m["name"]: self._ext_action(X.remove_mcp, n)),
                                    False, False, 0)
        others = [n for n in servers if n not in {m["name"] for m in X.MCP_CATALOG}]
        for n in others:
            self.mcp_box.pack_start(self._ext_row(n, "Servidor MCP configurado por ti", "propio", True, None,
                                                  lambda n=n: self._ext_action(X.remove_mcp, n)), False, False, 0)
        mine = {k["dir"]: k for k in s.get("skills", [])}
        for k in s.get("bundled", []):
            self.skill_box.pack_start(self._ext_row(k["name"], k["description"], "Clawd", k["dir"] in mine,
                                                    lambda n=k["dir"]: self._ext_action(X.install_skill, n),
                                                    lambda n=k["dir"]: self._ext_action(X.remove_skill, n)),
                                      False, False, 0)
        own = [k for d, k in mine.items() if d not in {b["dir"] for b in s.get("bundled", [])}]
        for k in own:
            self.skill_box.pack_start(self._ext_row(k["name"], k["description"], "tuya", True, None,
                                                    (lambda n=k["dir"]: self._ext_action(X.remove_skill, n))
                                                    if k["clawd"] else None), False, False, 0)
        for box in (self.plug_box, self.mcp_box, self.skill_box):
            box.show_all()

    def _ext_row(self, title, desc, tag, installed, on_install, on_remove) -> Gtk.Box:
        W = _w()
        row = Gtk.Box(spacing=10)
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        head = Gtk.Box(spacing=6)
        head.pack_start(W.label(title, "title"), False, False, 0)
        head.pack_start(W.label(tag, "chip"), False, False, 0)
        col.pack_start(head, False, False, 0)
        col.pack_start(W.label(short(desc, 160), "small", "muted", wrap=True), False, False, 0)
        row.pack_start(col, True, True, 0)
        if installed:
            row.pack_end(W.button("Quitar", "ghost", on_remove) if on_remove else W.pill("instalado", "done"),
                         False, False, 0)
            if on_remove:
                row.pack_end(W.pill("instalado", "done"), False, False, 0)
        elif on_install:
            row.pack_end(W.button("Instalar", "ghost", on_install), False, False, 0)
        return row

    def _ext_action(self, fn, name) -> None:
        self.pack_msg.set_text(f"Trabajando en {name}…")

        def done(res):
            ok, msg = res if not isinstance(res, Exception) else (False, str(res))
            self.pack_msg.set_text(("✓ " if ok else "✗ ") + (msg or name) +
                                   (" · Reinicia Claude Code para usarlo." if ok else ""))
            self._load_extensions()
        bg(lambda: fn(name), done)

    def _install_pack(self, key: str) -> None:
        self.pack_msg.set_text(f"Instalando el paquete {X.PACKS[key][0]}… (puede tardar un minuto)")

        def prog(n):
            GLib.idle_add(lambda: (self.pack_msg.set_text(f"Instalando {n}…"), False)[1])

        def done(res):
            if isinstance(res, Exception):
                self.pack_msg.set_text(str(res))
            else:
                good = [n for n, ok, _ in res if ok]
                bad = [f"{n} ({m})" for n, ok, m in res if not ok]
                self.pack_msg.set_text(f"✓ {len(good)} listos" + (f" · ✗ {', '.join(bad)}" if bad else "") +
                                       " · Reinicia Claude Code para usarlos.")
            self._load_extensions()
        bg(lambda: X.install_pack(key, progress=prog), done)

    def _search_plugins(self) -> None:
        W = _w()
        q = self.plug_search.get_text().strip().lower()
        self._clear(self.plug_results)
        if not q:
            return
        self.plug_results.pack_start(W.label("Buscando…", "small", "muted"), False, False, 0)
        self.plug_results.show_all()

        def done(items):
            self._clear(self.plug_results)
            items = [] if isinstance(items, Exception) else items
            hits = [i for i in items if q in i["name"].lower() or q in i["description"].lower()][:12]
            if not hits:
                self.plug_results.pack_start(W.label("Sin resultados.", "small", "muted"), False, False, 0)
            for i in hits:
                self.plug_results.pack_start(self._ext_row(i["name"], i["description"], "directorio", False,
                                                           lambda n=i["name"]: self._ext_action(X.install_plugin, n),
                                                           None), False, False, 0)
            self.plug_results.show_all()
        bg(X.catalog, done)

    def _add_custom_mcp(self) -> None:
        name, cmd = self.mcp_name.get_text().strip(), self.mcp_cmd.get_text().strip()
        if not name or not cmd:
            self.mcp_msg.set_text("Completa nombre y comando o URL.")
            return
        target = cmd if cmd.startswith(("http://", "https://")) else shlex.split(cmd)

        def done(res):
            ok, msg = res if not isinstance(res, Exception) else (False, str(res))
            self.mcp_msg.set_text(("✓ " if ok else "✗ ") + (msg or name))
            if ok:
                self.mcp_name.set_text("")
                self.mcp_cmd.set_text("")
            self._load_extensions()
        bg(lambda: X.add_mcp(name, target), done)

    def _create_skill(self) -> None:
        buf = self.sk_body.get_buffer()
        ok, msg = X.create_skill(self.sk_name.get_text(), self.sk_desc.get_text(),
                                 buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False))
        self.sk_msg.set_text(("✓ " if ok else "✗ ") + msg)
        if ok:
            for e in (self.sk_name, self.sk_desc):
                e.set_text("")
            buf.set_text("")
            self._load_extensions()

    # ================================================================ guardián
    def _build_guard(self) -> Gtk.Box:
        W = _w()
        page = self._page("Guardián", "Revisa cada acción de Claude antes de que ocurra, incluso en modo automático. "
                                      "Corre aunque Clawd esté cerrada y responde en milisegundos.")
        lv = Gtk.Box(spacing=12, homogeneous=True)
        self.guard_cards = {}
        for key, (title, desc) in G.LEVELS.items():
            b = Gtk.Button()
            b.set_can_focus(False)
            b.get_style_context().add_class("navbtn")
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            col.pack_start(W.label(title, "title"), False, False, 0)
            col.pack_start(W.label(desc, "small", "muted", wrap=True), False, False, 0)
            c = W.card(spacing=4)
            c.pack_start(col, False, False, 0)
            b.add(c)
            b.connect("clicked", lambda _b, k=key: (self._set_cfg("guard_level", k), self._paint_guard()))
            lv.pack_start(b, True, True, 0)
            self.guard_cards[key] = c
        page.pack_start(lv, False, False, 0)

        sp = W.card("attention", spacing=8)
        self._switch(sp, "super_power", "Modo autónomo",
                     "Claude deja de preguntarte por lo trivial: el Guardián aprueba lecturas, tests y ediciones dentro "
                     "del proyecto, y bloquea lo peligroso. Las tareas del agente usan modo automático y revisión por varios modelos.",
                     False, on_change=self._toggle_super)
        self.super_msg = W.label("", "small", "muted", wrap=True)
        sp.pack_start(self.super_msg, False, False, 0)
        page.pack_start(sp, False, False, 0)

        stats = Gtk.Box(spacing=12, homogeneous=True)
        self.guard_nums = {}
        for key, title in (("deny", "Bloqueadas"), ("ask", "Te preguntó"), ("allow", "Aprobadas solas")):
            c = W.card(spacing=2)
            n = W.label("0", "stat-num")
            c.pack_start(n, False, False, 0)
            c.pack_start(W.label(title, "stat-label"), False, False, 0)
            stats.pack_start(c, True, True, 0)
            self.guard_nums[key] = n
        page.pack_start(stats, False, False, 0)

        page.pack_start(W.label("REGISTRO", "h2"), False, False, 0)
        self.guard_log_box = W.card(spacing=2)
        page.pack_start(self.guard_log_box, False, False, 0)

        rules = W.card(spacing=8)
        rules.pack_start(W.label("Reglas propias", "title"), False, False, 0)
        rules.pack_start(W.label("Una por línea (expresión regular). Si un comando o ruta calza, se bloquea. "
                                 "Ej.: terraform destroy · prod\\.env · DROP TABLE", "small", "muted", wrap=True),
                         False, False, 0)
        self.rules_view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR)
        self.rules_view.get_style_context().add_class("mono")
        self.rules_view.set_size_request(-1, 70)
        self.rules_view.get_buffer().set_text("\n".join(self.app.cfg.get("guard_block") or []))
        rules.pack_start(self.rules_view, False, False, 0)
        row = Gtk.Box(spacing=8)
        self.rules_msg = W.label("", "small", "muted")
        row.pack_start(self.rules_msg, True, True, 0)
        row.pack_end(W.button("Guardar reglas", "primary", self._save_rules), False, False, 0)
        rules.pack_start(row, False, False, 0)
        page.pack_start(rules, False, False, 0)
        self._paint_guard()
        return page

    def _paint_guard(self) -> None:
        cur = self.app.cfg.get("guard_level", G.DEFAULT_LEVEL)
        for key, c in self.guard_cards.items():
            ctx = c.get_style_context()
            (ctx.add_class if key == cur else ctx.remove_class)("attention")

    def _toggle_super(self, on: bool) -> None:
        cfg = dict(self.app.cfg)
        lines = O.apply_super(cfg, on)
        for k in ("default_mode", "council_tasks", "guard_level", "_before_super", "super_power"):
            if k in cfg:
                self._set_cfg(k, cfg[k])
            elif k in self.app.cfg:
                self.app.cfg.pop(k, None)
        self.app.save_cfg()
        self.super_msg.set_text(" · ".join(lines))
        self._paint_guard()
        if hasattr(self, "council_sw"):
            self.council_sw.set_active(bool(self.app.cfg.get("council_tasks")))
        if hasattr(self, "mode_combo"):
            self.mode_combo.set_active_id(self.app.cfg.get("default_mode", "edit"))

    def _save_rules(self) -> None:
        import re
        buf = self.rules_view.get_buffer()
        lines = [ln.strip() for ln in buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False).splitlines()
                 if ln.strip()]
        bad = []
        for ln in lines:
            try:
                re.compile(ln)
            except re.error:
                bad.append(ln)
        if bad:
            self.rules_msg.set_text("Expresión no válida: " + ", ".join(bad))
            return
        self._set_cfg("guard_block", lines)
        self.rules_msg.set_text(f"✓ {len(lines)} regla(s) activas, sin reiniciar nada.")

    def _refresh_guard(self, snap: dict) -> None:
        W = _w()
        C = W.C
        g = snap.get("guard") or {"stats": {}, "log": []}
        if not self._changed("guard", g):
            return
        for k, lab in self.guard_nums.items():
            lab.set_text(str(g["stats"].get(k, 0)))
        self._clear(self.guard_log_box)
        if not g["log"]:
            self.guard_log_box.pack_start(W.label("Sin acciones revisadas todavía. Cuando Claude trabaje, verás aquí "
                                                  "lo que el Guardián bloqueó, preguntó o aprobó.", "muted", wrap=True),
                                          False, False, 0)
        colors = {"deny": (C["red"], "bloqueó"), "ask": (C["yellow"], "preguntó"), "allow": (C["green"], "aprobó")}
        for e in reversed(g["log"]):
            col, verb = colors.get(e["decision"], (C["muted"], e["decision"]))
            row = Gtk.Box(spacing=10)
            row.get_style_context().add_class("logline")
            row.pack_start(W.label(time.strftime("%H:%M:%S", time.localtime(e["ts"])), "small", "muted"), False, False, 0)
            row.pack_start(W.label(f"<span foreground='{col}'><b>{verb}</b></span>", markup=True), False, False, 0)
            row.pack_start(W.label(e.get("project", ""), "chip"), False, False, 0)
            row.pack_start(W.label(f"{e['tool']} {e['detail']}", "mono", ellipsize=True), True, True, 0)
            row.pack_end(W.label(short(e.get("reason", ""), 60), "small", "muted"), False, False, 0)
            self.guard_log_box.pack_start(row, False, False, 0)
        self.guard_log_box.show_all()

    # ================================================================ hooks del panel
    def _on_show(self, key: str) -> None:
        loaders = {"welcome": self._load_welcome, "models": self._load_models,
                   "extensions": self._load_extensions, "council": self._load_council}
        last = getattr(self, "_loaded_at", {})
        self._loaded_at = last
        if key in loaders and time.time() - last.get(key, 0) > 30:
            last[key] = time.time()
            loaders[key]()
