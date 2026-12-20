"""Daily practice, kept separate from playback and the current episode."""

from __future__ import annotations

import re
import time
from collections import deque
from datetime import datetime, timedelta

from gi.repository import Adw, Gdk, GLib, GObject, Gtk

from ..core.review import ReviewDeck
from ..i18n import _, ngettext
from ..utils.time_format import format_clock, format_date, format_duration
from .helpers import clear, label


def _column(spacing=10, **kwargs):
    return Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing, **kwargs)


def _center(text, *classes):
    widget = label(text, classes, xalign=0.5, wrap=True)
    widget.set_justify(Gtk.Justification.CENTER)
    return widget


def _interval(seconds):
    if seconds < 86400:
        return format_duration(seconds)
    days = round(seconds / 86400)
    return ngettext("1 dia", "{n} dias", days).format(n=days)


class ReviewRoutine(GObject.Object):
    """One assistant and one limit for the sidebar and the notebook dialog."""

    __gsignals__ = {
        "changed": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "limit-changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self, app, deck):
        super().__init__()
        self.app = app
        self.deck = deck
        self.busy = False

    def populate(self, container, stats):
        routine = _column(8)
        row = Gtk.Box(spacing=8)
        title = label(_("Novos cartões por dia"), ("heading",), wrap=True)
        title.set_hexpand(True)
        row.append(title)
        spin = Gtk.SpinButton.new_with_range(1, 30, 1)
        spin.set_value(stats.limit)
        spin.set_numeric(True)
        spin.set_sensitive(not self.busy)
        spin.update_property([Gtk.AccessibleProperty.LABEL], [title.get_text()])
        spin.connect("value-changed", self._limit_changed, container)
        row.append(spin)
        routine.append(row)
        routine.append(label(_("As revisões vêm primeiro e não contam para o limite."),
                             ("caption", "dim-label"), wrap=True))
        container.append(routine)
        self._ai_tools(container, stats)

    def _limit_changed(self, spin, container):
        self.deck.set_limit(spin.get_value_as_int())
        # Keep the spin button (and keyboard focus) stable while adjusting the limit.
        container.remove(container.get_last_child())
        self._ai_tools(container, self.deck.summary())
        self.emit("limit-changed")

    def _ai_tools(self, container, stats):
        box = _column(10, css_classes=["card", "review-tools"])
        container.append(box)
        box.append(label(_("Assistente de estudo"), ("heading",)))
        if self.busy:
            progress = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
            progress.append(Adw.Spinner(width_request=18, height_request=18))
            progress.append(label(_("Preparando seu treino…")))
            box.append(progress)
            return
        if not self.app.ai.configured:
            box.append(label(_("O treino funciona offline. Conecte o OpenRouter para criar cartões "
                               "e receber sugestões de rotina com IA."), ("dim-label",), wrap=True))
            settings = Gtk.Button(label=_("Configurações de IA e OpenRouter"))
            settings.connect("clicked", self._configure)
            box.append(settings)
            self._proposal(box, stats)
            return
        pending = self.deck.pending_notes(limit=5)
        if pending:
            box.append(label(_("Criar cartões envia até 5 trechos ainda não estudados ao OpenRouter. "
                               "A rotina usa só contagens do treino. Pode haver custo."),
                             ("caption", "dim-label"), wrap=True))
        else:
            box.append(label(_("A sugestão envia apenas contagens do treino ao OpenRouter. Pode haver custo."),
                             ("caption", "dim-label"), wrap=True))
        actions = Gtk.Box(spacing=8, homogeneous=True)
        if pending:
            generate = Gtk.Button(label=_("Criar com IA"), css_classes=["review-link"])
            generate.connect("clicked", lambda *_: self._generate(pending))
            actions.append(generate)
        suggest = Gtk.Button(label=_("Sugerir rotina"))
        suggest.connect("clicked", lambda *_: self._suggest(stats))
        actions.append(suggest)
        box.append(actions)
        self._proposal(box, stats)

    def _proposal(self, box, stats):
        proposal = self.app.db.get_setting("review_routine", None)
        if proposal:
            limit, advice = proposal
            box.append(Gtk.Separator())
            box.append(label(advice, wrap=True, selectable=True))
            if limit != stats.limit:
                apply = Gtk.Button(label=_("Usar limite diário: {n}").format(n=limit))
                apply.connect("clicked", lambda *_: self._apply(limit))
                box.append(apply)

    def _configure(self, button):
        from .preferences import PreferencesDialog

        prefs = PreferencesDialog("ai")
        prefs.connect("closed", lambda *_: self.emit("changed", ""))
        prefs.present(button)

    def _apply(self, limit):
        self.deck.set_limit(limit)
        self.emit("changed", "")

    def _finish(self, message):
        self.busy = False
        self.emit("changed", message)

    def _failed(self, _error):
        self._finish(_("A IA não respondeu como esperado. Seu caderno continua disponível."))

    def _generate(self, notes):
        def done(result):
            count = sum(self.deck.add_generated(note_id, cards) for note_id, cards in result.items())
            self._finish(_("Cartões criados: {n}").format(n=count))

        if self.busy:
            return
        self.busy = True
        self.emit("changed", "")
        self.app.transcription.generate_flashcards(notes, on_done=done, on_error=self._failed)

    def _suggest(self, stats):
        def done(result):
            self.app.db.set_setting("review_routine", list(result))
            self._finish(_("Sugestão salva. Seu limite não mudou."))

        if self.busy:
            return
        self.busy = True
        self.emit("changed", "")
        counts = {key: getattr(stats, key) for key in
                  ("total", "due", "new", "unseen", "today", "lapses", "limit")}
        self.app.transcription.suggest_routine(counts, on_done=done, on_error=self._failed)


class FlashcardsDialog(Adw.Dialog):
    __gtype_name__ = "PodFlowFlashcardsDialog"
    __gsignals__ = {"reviewed": (GObject.SignalFlags.RUN_FIRST, None, ())}

    def __init__(self, app):
        super().__init__(title=_("Caderno de estudos"), content_width=496, content_height=596)
        self.app = app
        self.deck = ReviewDeck(app.db)
        self.card = None
        self.routine = ReviewRoutine(app, self.deck)
        self.routine.connect("changed", self._routine_changed)
        self.routine.connect("limit-changed", self._limit_changed)
        self._practice = None
        self._direct = False
        self._timer = 0
        self._completed = 0
        self._answer = None
        self._toast = Adw.ToastOverlay()
        toolbar = Adw.ToolbarView()
        self._toast.set_child(toolbar)
        self.set_child(self._toast)
        header = Adw.HeaderBar()
        self._back = Gtk.Button(icon_name="go-previous-symbolic", tooltip_text=_("Voltar"))
        self._back.connect("clicked", lambda *_: self._home())
        header.pack_start(self._back)
        toolbar.add_top_bar(header)
        self.body = _column(16, css_classes=["review-content"])
        self.scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=self.body)
        toolbar.set_content(self.scroll)
        self.footer = _column(8, css_classes=["review-footer"])
        toolbar.add_bottom_bar(self.footer)
        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._key_pressed)
        self.add_controller(keys)
        self.connect("map", lambda *_: self._next() if self._direct else self._home())
        self.connect("closed", self._closed)

    def start(self, parent, cards=None):
        """Start scheduled review, or a separate ungraded session for these cards."""
        if self.routine.busy or self.get_mapped():
            return
        self._direct = True
        self._completed = 0
        self._practice = deque(cards) if cards is not None else None
        self.present(parent)

    def _routine_changed(self, _routine, message):
        if self.get_mapped() and self.card is None:
            self._home()
            if message:
                self._toast.add_toast(Adw.Toast.new(message))
                self._show_after_layout(self.body.get_last_child())

    def _limit_changed(self, *_):
        if self.get_mapped() and self.card is None:
            self.body.remove(self.body.get_first_child())
            self._hero(self.deck.summary())

    def _closed(self, *_):
        self._cancel_refresh()
        self.card = self._answer = None
        self._practice = None
        self._direct = False
        clear(self.body)
        clear(self.footer)

    def _cancel_refresh(self):
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0

    def _reset(self, training):
        self._cancel_refresh()
        clear(self.body)
        clear(self.footer)
        self._answer = None
        self._back.set_visible(training and not self._direct)
        self.footer.set_visible(training)
        self.scroll.get_vadjustment().set_value(0)

    def _home(self):
        self._reset(False)
        self._completed = 0
        self.card = None
        stats = self.deck.summary()
        if not stats.total and not self.app.db.list_saved_study_notes(limit=1):
            self.body.append(Adw.StatusPage(
                icon_name="accessories-dictionary-symbolic", title=_("Seu primeiro flashcard"),
                description=_("Na transcrição, abra o dicionário de uma frase e escolha “Salvar no caderno”. "
                              "As palavras e expressões de todos os episódios aparecem aqui.")))
            return

        self._hero(stats)
        self.routine.populate(self.body, stats)

    def _hero(self, stats):
        self._cancel_refresh()

        def refresh():
            self._timer = 0
            self._home()
            return GLib.SOURCE_REMOVE

        tomorrow = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
        update_at = min(stats.next_due or float("inf"), tomorrow.timestamp())
        self._timer = GLib.timeout_add_seconds(max(1, int(update_at - time.time()) + 1), refresh)

        available = stats.due + stats.new
        hero = _column(12, css_classes=["card", "review-hero"])
        hero.append(_center(_("Treino de hoje") if available or not stats.total else _("Tudo em dia!"), "title-2"))
        counters = Gtk.Box(homogeneous=True, spacing=4)
        for count, title in ((stats.due, _("A revisar")), (stats.new, _("Novos")),
                             (stats.today, _("Respostas"))):
            cell = _column(2)
            cell.append(_center(str(count), "title-1", "accent", "numeric"))
            cell.append(_center(title, "caption", "dim-label"))
            counters.append(cell)
        hero.append(counters)
        if available:
            start = Gtk.Button(label=_("Começar treino"), css_classes=["suggested-action", "pill"],
                               sensitive=not self.routine.busy)
            start.connect("clicked", lambda *_: self._next())
            hero.append(start)
        elif stats.next_due:
            due = datetime.fromtimestamp(stats.next_due)
            hero.append(_center(_("Próximo treino: {date} às {time}").format(
                date=format_date(stats.next_due), time=due.strftime("%H:%M")), "heading"))
        else:
            hero.append(_center(_("Crie cartões com IA para os trechos sem tradução ou explicação.")))
        self.body.prepend(hero)

    def _next(self):
        practice = self._practice is not None
        if practice:
            remaining = len(self._practice)
            card = self._practice.popleft() if self._practice else None
        else:
            card = self.deck.next_card()
            stats = self.deck.summary()
            remaining = stats.due + stats.new
        self.card = card
        if card is None:
            if self._direct:
                self.close()
                self.app._toast(_("Prática concluída. Sua agenda não mudou.") if practice
                                else _("Treino concluído!"))
            else:
                self._home()
            return
        self._reset(True)
        status = Gtk.Box(spacing=8)
        title = _("Prática livre") if practice else (_("Revisão") if card.reps else _("Novo cartão"))
        status.append(label(title, ("heading", "accent")))
        status.append(Gtk.Box(hexpand=True))
        status.append(label(_("{done} de {total}").format(done=self._completed + 1,
                            total=self._completed + remaining), ("numeric", "dim-label")))
        progress = _column(8)
        progress.append(status)
        progress.append(Gtk.ProgressBar(fraction=(self._completed + 1) / (self._completed + max(1, remaining))))
        self.body.append(progress)

        face = _column(16, css_classes=["card", "review-face"], vexpand=True)
        self.body.append(face)
        source = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
        episode = self.app.db.get_episode(card.note.episode_id)
        source.append(Gtk.Image(icon_name="audio-x-generic-symbolic", css_classes=["accent"]))
        if episode:
            show = label(episode.podcast_title or episode.title, ("caption-heading",), ellipsize=True)
            show.set_tooltip_text(episode.title)
            source.append(show)
        source.append(label(format_clock(card.note.start), ("numeric", "caption", "dim-label")))
        face.append(source)
        prompt = _column(12, vexpand=True, valign=Gtk.Align.CENTER)
        front = _center(card.front, "review-term" if len(card.front) < 45 else "title-3")
        front.set_selectable(True)
        prompt.append(front)
        text = card.note.text.strip()
        if text.casefold() not in (card.front.casefold(), card.back.casefold()):
            context = _center("", "review-context")
            match = re.search(re.escape(card.front), text, re.IGNORECASE)
            if match:
                before, word, after = map(GLib.markup_escape_text,
                                          (text[:match.start()], match.group(), text[match.end():]))
                context.set_markup(f'“{before}<b>{word}</b>{after}”')
            else:
                context.set_text(text)
            prompt.append(context)
        face.append(prompt)
        self._answer = _column(10, visible=False, vexpand=True, valign=Gtk.Align.CENTER)
        self._answer.append(Gtk.Separator())
        answer = _center(card.back, "title-3", "accent")
        answer.set_selectable(True)
        self._answer.append(answer)
        if card.tip:
            self._answer.append(_center(card.tip, "review-context"))
        face.append(self._answer)
        reveal = Gtk.Button(label=_("Mostrar resposta"), css_classes=["pill", "suggested-action"],
                            tooltip_text=_("Mostrar resposta (Espaço)"))
        reveal.connect("clicked", lambda *_: self._reveal())
        self.footer.append(reveal)
        reveal.grab_focus()

    def _reveal(self):
        if not self.card or self._answer.get_visible():
            return
        self._answer.set_visible(True)
        clear(self.footer)
        if self._practice is not None:
            self.footer.append(_center(_("Esta prática não altera a próxima revisão."), "caption", "dim-label"))
            buttons = Gtk.Box(homogeneous=True, spacing=8)
            again = Gtk.Button(label=_("De novo"), css_classes=["pill"])
            again.connect("clicked", lambda *_: self._advance(True))
            buttons.append(again)
            next_card = Gtk.Button(label=_("Próximo") if self._practice else _("Concluir"),
                                   css_classes=["pill", "suggested-action"])
            next_card.connect("clicked", lambda *_: self._advance(False))
            buttons.append(next_card)
            self.footer.append(buttons)
            next_card.grab_focus()
            self._show_after_layout(self._answer)
            return
        self.footer.append(_center(_("Como foi lembrar?"), "heading"))
        grades = Gtk.Box(homogeneous=True, spacing=6)
        self.footer.append(grades)
        names = (_("De novo"), _("Difícil"), _("Bom"), _("Fácil"))
        for index, seconds in enumerate(self.deck.intervals(self.card), 1):
            content = _column(3)
            content.append(_center(names[index - 1], "heading"))
            content.append(_center(_interval(seconds), "caption", "numeric"))
            button = Gtk.Button(child=content, css_classes=["review-grade", f"grade-{index}"],
                                tooltip_text=f"{index} · {names[index - 1]}")
            button.connect("clicked", lambda _b, grade=index: self._rate(grade))
            grades.append(button)
        self._answer.set_focusable(True)
        self._answer.grab_focus()
        self._show_after_layout(self._answer)

    def _show_after_layout(self, target):
        # After revealing a long definition, bring it into view even on a
        # phone-sized window without scrolling past the start of the answer.
        def scroll_to_answer(widget, _clock):
            ok, bounds = widget.compute_bounds(self.body)
            if ok and bounds.get_height() > 0:
                adj = self.scroll.get_vadjustment()
                top = bounds.get_y()
                bottom = top + bounds.get_height()
                if bottom > adj.get_page_size():
                    adj.set_value(min(top, bottom + 32 - adj.get_page_size()))
                return GLib.SOURCE_REMOVE
            return GLib.SOURCE_CONTINUE

        target.add_tick_callback(scroll_to_answer)

    def _advance(self, repeat):
        if self._practice is None or not self.card or not self._answer.get_visible():
            return
        if repeat:
            self._practice.append(self.card)
        self._completed += 1
        self._next()

    def _rate(self, grade):
        if self._practice is not None or not self.card or not self._answer.get_visible():
            return
        if self.deck.rate(self.card, grade):
            self._completed += 1
            self.emit("reviewed")
        self._next()

    def _key_pressed(self, _controller, keyval, _code, state):
        if not self.card or state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK):
            return False
        if keyval == Gdk.KEY_space:
            if self._practice is not None and self._answer.get_visible():
                self._advance(False)
            else:
                self._reveal()
            return True
        if Gdk.KEY_1 <= keyval <= Gdk.KEY_4:
            self._rate(keyval - Gdk.KEY_0)
            return True
        return False
