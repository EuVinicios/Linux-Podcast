"""The full study notebook, independent of Now Playing."""

from __future__ import annotations

import random
import time
from datetime import date, datetime, timedelta

from gi.repository import Adw, Gio, GLib, Gtk, Pango

from ...core.review import study_details
from ...core.study_library import StudyLibrary, anki_tsv
from ...i18n import _, ngettext
from ...utils import tasks
from ...utils.time_format import WEEKDAYS, format_clock, format_date
from ..helpers import clear, label, page_box, reveal_after_layout, scrolled_page, status_page
from .base import ViewPage


def _column(spacing=8, **kw):
    return Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing, **kw)


def _button(icon, tooltip, callback):
    button = Gtk.Button(icon_name=icon, tooltip_text=tooltip, css_classes=["flat", "circular"],
                        valign=Gtk.Align.CENTER)
    button.connect("clicked", lambda *_: callback())
    return button


def _due_time(stamp):
    return _("{date} às {time}").format(date=format_date(stamp),
                                       time=datetime.fromtimestamp(stamp).strftime("%H:%M"))


class _StudyRow(Gtk.ListBoxRow):
    """Keep source, sentence pair and actions aligned independently of text length."""

    def __init__(self, front, back):
        super().__init__(selectable=False, css_classes=["english-entry"])
        box = _column(0)
        self.set_child(box)
        self.head = Gtk.Box(spacing=8, css_classes=["english-source"])
        box.append(self.head)
        self.arrow = Gtk.Image(icon_name="pan-down-symbolic", css_classes=["dim-label"])
        body = _column(5, css_classes=["english-pair"])
        box.append(body)
        self.original = label(front, ("english-original",), wrap=True, max_width_chars=16)
        self.translation = label(back, ("english-translation",), wrap=True, max_width_chars=16)
        self.translation.set_visible(bool(back))
        body.append(self.original)
        body.append(self.translation)
        self.extra = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN,
                                  transition_duration=160)
        box.append(self.extra)
        self.update_property([Gtk.AccessibleProperty.LABEL], [front])
        self.set_expanded(False)

    def get_title(self):
        return self.original.get_text()

    def get_expanded(self):
        return self.extra.get_reveal_child()

    def set_expanded(self, expanded):
        self.extra.set_reveal_child(expanded)
        self.update_state([Gtk.AccessibleState.EXPANDED], [expanded])
        self.arrow.set_from_icon_name("pan-up-symbolic" if expanded else "pan-down-symbolic")
        for line in (self.original, self.translation):
            line.set_lines(-1 if expanded else 3)
            line.set_ellipsize(Pango.EllipsizeMode.NONE if expanded else Pango.EllipsizeMode.END)
            line.set_selectable(expanded)


class EnglishView(ViewPage):
    __gtype_name__ = "PodFlowEnglishView"

    def __init__(self, dialog):
        super().__init__(_("Inglês"), "english")
        self.dialog = dialog
        self.library = StudyLibrary(self.app.db)
        self._timer = 0
        self._loaded = 0
        self._podcasts = []
        self._last_filters = None
        self._filters_updating = False
        self._status = ("", "due", "new", "scheduled", "difficult")
        self.content = page_box(20)
        self.content.set_valign(Gtk.Align.START)
        self.scroll = scrolled_page(self.content, maximum=1140)
        self.set_body(self.scroll)
        self.dashboard = Gtk.Box(spacing=16, homogeneous=True)
        self.content.append(self.dashboard)
        self.tabs = Adw.ToggleGroup(css_classes=["round"], homogeneous=True, can_shrink=True)
        for name, title in (("notes", _("Caderno")), ("cards", _("Flashcards")), ("routine", _("Rotina"))):
            self.tabs.add(Adw.Toggle(name=name, label=title))
        self.tabs.set_active_name("notes")
        self.tab_row = Gtk.Box(spacing=10)
        self.tab_row.append(self.tabs)
        self.tab_spacer = Gtk.Box(hexpand=True)
        self.tab_row.append(self.tab_spacer)
        self.count = label("", ("dim-label", "numeric"))
        self.tab_row.append(self.count)
        self.content.append(self.tab_row)

        self.browser = _column(12)
        self.content.append(self.browser)
        self.filter_row = Gtk.Box(spacing=8)
        self.search = Gtk.SearchEntry(placeholder_text=_("Buscar no caderno"), hexpand=True, search_delay=250)
        self.filter_row.append(self.search)
        self.selectors = Gtk.Box(spacing=8)
        self.podcast = Gtk.DropDown(tooltip_text=_("Filtrar por podcast"), enable_search=True)
        self.state = Gtk.DropDown(model=Gtk.StringList.new([
            _("Todos os cartões"), _("A revisar"), _("Novos"), _("Agendados"), _("Para reforçar")]),
            tooltip_text=_("Filtrar por estado"))
        self.selectors.append(self.podcast)
        self.selectors.append(self.state)
        self.filter_row.append(self.selectors)
        self.browser.append(self.filter_row)
        self.actions = Gtk.Box(spacing=8)
        self.practice = Gtk.Button(label=_("Prática livre"), css_classes=["pill", "review-link"],
                                   tooltip_text=_("Praticar os cartões filtrados sem alterar a agenda"))
        self.practice.connect("clicked", lambda *_: self._practice())
        self.actions.append(self.practice)
        self.export = Gtk.Button(label=_("Exportar para o Anki"), css_classes=["pill"],
                                 tooltip_text=_("Salvar os cartões filtrados em TSV, sem o histórico"))
        self.export.connect("clicked", lambda *_: self._export())
        self.actions.append(self.export)
        self.browser.append(self.actions)
        self.results = Gtk.ListBox(css_classes=["english-results"],
                                   selection_mode=Gtk.SelectionMode.NONE)
        self.results.connect("row-activated",
                             lambda _box, row: row.set_expanded(not row.get_expanded()))
        self.browser.append(self.results)
        self.empty = status_page("system-search-symbolic", _("Nada encontrado"), _("Tente outros termos."))
        self.browser.append(self.empty)
        self.more = Gtk.Button(label=_("Carregar mais"), halign=Gtk.Align.CENTER, css_classes=["pill"])
        self.more.connect("clicked", lambda *_: self._list(append=True))
        self.browser.append(self.more)
        self.options = _column(16)
        self.content.append(self.options)
        self.tabs.connect("notify::active-name", lambda *_: self._show_tab())
        self.search.connect("search-changed", lambda *_: self._filter())
        for dropdown in (self.podcast, self.state):
            dropdown.connect("notify::selected", lambda *_: self._filter())
        self.app.db.connect("study-notes-changed", lambda *_: self.schedule_rebuild())
        self.app.ai.connect("changed", lambda *_: self.schedule_rebuild())
        dialog.connect("reviewed", lambda *_: self.schedule_rebuild(80))
        dialog.routine.connect("changed", self._routine_changed)
        dialog.routine.connect("limit-changed", self._limit_changed)
        dialog.connect("closed", lambda *_: self.schedule_rebuild(50))
        self.connect("unmap", self._unmap)
        self.connect("map", lambda *_: self._on_showing() if self._dirty else None)

    def set_compact(self, compact):
        super().set_compact(compact)
        orientation = Gtk.Orientation.VERTICAL if compact else Gtk.Orientation.HORIZONTAL
        for widget in (self.dashboard, self.filter_row, self.actions):
            widget.set_orientation(orientation)
        self.dashboard.set_homogeneous(not compact)
        self.tabs.set_hexpand(compact)
        self.tab_spacer.set_visible(not compact)
        self.count.set_visible(not compact and self.tabs.get_active_name() != "routine")
        self.podcast.set_hexpand(compact)
        self.selectors.set_orientation(orientation)
        self.schedule_rebuild(50)

    def _unmap(self, *_):
        if not self.dialog.get_mapped():
            self.dialog.voice.stop()
        self._dirty = True
        if self._rebuild_source:
            GLib.source_remove(self._rebuild_source)
            self._rebuild_source = 0
        self._cancel_timer()

    def _cancel_timer(self):
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0

    def _routine_changed(self, _routine, message):
        if self.get_mapped() and not self.dialog.get_mapped() and self.tabs.get_active_name() == "routine":
            self._dashboard(self.dialog.deck.summary())
            self._show_tab()
            reveal_after_layout(self.scroll, self.options.get_last_child())
        else:
            if self.get_mapped() and not self.dialog.get_mapped() and message:
                self.toast(message)
            self.schedule_rebuild(30)

    def _limit_changed(self, *_):
        if self.dialog.get_mapped() or not self.get_mapped():
            self.schedule_rebuild()
        else:
            self._dashboard(self.dialog.deck.summary())

    def rebuild(self):
        self._filters_updating = True
        selected = self._podcast_id()
        self._podcasts = [("", _("Todos os podcasts")), *self.library.podcasts()]
        titles = [text if len(text) <= 22 else text[:21] + "…" for _, text in self._podcasts]
        self.podcast.set_model(Gtk.StringList.new(titles))
        self.podcast.set_selected(next((i for i, (pid, _) in enumerate(self._podcasts) if pid == selected), 0))
        self._filters_updating = False
        self._dashboard(self.dialog.deck.summary())
        self._show_tab()

    def _dashboard(self, stats):
        self._cancel_timer()
        clear(self.dashboard)
        tomorrow = datetime.combine(date.today() + timedelta(days=1), datetime.min.time()).timestamp()
        delay = min(stats.next_due or tomorrow, tomorrow) - time.time()

        def refresh():
            self._timer = 0
            self.schedule_rebuild(10)
            return GLib.SOURCE_REMOVE

        self._timer = GLib.timeout_add_seconds(max(1, int(delay) + 1), refresh)
        daily = _column(12, css_classes=["card", "english-daily"])
        self.dashboard.append(daily)
        heading = Gtk.Box(spacing=8)
        heading.append(Gtk.Image(icon_name="accessories-dictionary-symbolic", css_classes=["accent"]))
        heading.append(label(_("Treino de hoje"), ("title-2",), wrap=True))
        daily.append(heading)
        if stats.total:
            counters = Gtk.Box(spacing=8, homogeneous=True, vexpand=True, valign=Gtk.Align.CENTER)
            for value, title in ((stats.due, _("A revisar")), (stats.new, _("Novos")),
                                 (stats.today, _("Respostas"))):
                cell = _column(2)
                cell.append(label(str(value), ("title-1", "accent", "numeric")))
                cell.append(label(title, ("dim-label", "caption"), wrap=True))
                counters.append(cell)
            daily.append(counters)
            if stats.due + stats.new:
                start = Gtk.Button(label=_("Começar treino"), css_classes=["pill", "suggested-action"],
                                   sensitive=not self.dialog.routine.busy)
                start.connect("clicked", lambda *_: self.dialog.start(self.window))
                daily.append(start)
            else:
                daily.append(label(_("Próxima revisão") + "  ·  " + _due_time(stats.next_due),
                                   ("caption-heading",), wrap=True))
                extra = Gtk.Button(label=_("Prática livre"), css_classes=["pill", "review-link"],
                                   sensitive=not self.dialog.routine.busy)
                extra.connect("clicked", lambda *_: self._practice(all_cards=True))
                daily.append(extra)
        else:
            daily.append(label(_("Abra o dicionário na transcrição e escolha “Salvar no caderno”. "
                                 "As frases de todos os episódios ficam aqui."), wrap=True))
            daily.append(Gtk.Button(label=_("Explorar programas"), css_classes=["pill", "suggested-action"],
                                    action_name="win.show-section", action_target=GLib.Variant("s", "explore")))
        self.dashboard.append(self._activity())

    def _activity(self):
        activity = self.library.activity()
        box = _column(8, css_classes=["card", "english-week"])
        title = Gtk.Box(spacing=6)
        title.append(label(_("Últimos 7 dias"), ("title-3",), wrap=True))
        title.append(Gtk.Box(hexpand=True))
        if activity.streak:
            text = ngettext("1 dia seguido", "{n} dias seguidos", activity.streak).format(n=activity.streak)
            title.append(label(text, ("transcript-status-pill",), wrap=True))
        box.append(title)
        if self.compact:
            box.set_visible(self.tabs.get_active_name() == "routine")
        chart = Gtk.Box(homogeneous=True, spacing=4, vexpand=True, valign=Gtk.Align.CENTER)
        peak = max(1, max(activity.week))
        for i, count in enumerate(activity.week):
            day = date.today() - timedelta(days=6 - i)
            weekday = _(WEEKDAYS[day.weekday()])
            cell = _column(5, valign=Gtk.Align.END, tooltip_text=f"{weekday} · {count}")
            cell.append(label(str(count), ("numeric", "caption-heading"), xalign=0.5))
            bar = Gtk.Box(width_request=18, height_request=4 + round(46 * count / peak),
                          halign=Gtk.Align.CENTER, css_classes=["english-bar"])
            if not count:
                bar.add_css_class("empty")
            cell.append(bar)
            cell.append(label(weekday[:3], ("caption", "accent" if i == 6 else "dim-label"), xalign=0.5))
            chart.append(cell)
        box.append(chart)
        box.append(label(ngettext("1 resposta na semana", "{n} respostas na semana", sum(activity.week))
                         .format(n=sum(activity.week)), ("caption", "dim-label")))
        return box

    def _show_tab(self):
        tab = self.tabs.get_active_name()
        routine = tab == "routine"
        if self.dashboard.get_last_child():
            self.dashboard.get_last_child().set_visible(not self.compact or routine)
        self.options.set_visible(routine)
        self.browser.set_visible(not routine)
        self.count.set_visible(not routine and not self.compact)
        clear(self.options)
        if routine:
            self.dialog.routine.populate(self.options, self.dialog.deck.summary())
            return
        self.actions.set_visible(tab == "cards")
        self.state.set_visible(tab == "cards")
        self.search.set_placeholder_text(_("Buscar nos flashcards") if tab == "cards" else _("Buscar no caderno"))
        self._list()

    def _filter(self):
        # A delayed search can arrive after navigating away or closing the window.
        if (self.get_mapped() and not self._filters_updating and self.browser.get_visible()
                and self._filters() != self._last_filters):
            self._list()

    def _podcast_id(self):
        index = self.podcast.get_selected()
        return self._podcasts[index][0] if index < len(self._podcasts) else ""

    def _filters(self):
        cards = self.tabs.get_active_name() == "cards"
        return dict(query=self.search.get_text().strip(), podcast_id=self._podcast_id(),
                    status=self._status[self.state.get_selected()] if cards else "")

    def _list(self, append=False):
        cards = self.tabs.get_active_name() == "cards"
        expanded = set()
        if not append:
            expanded = {row.key for row in self.results if row.get_expanded()}
            self.results.remove_all()
            self._loaded = 0
        self._last_filters = self._filters()
        page = self.library.browse(cards=cards, offset=self._loaded, **self._last_filters)
        count = page.total
        self.count.set_text((ngettext("1 cartão", "{n} cartões", count) if cards else
                             ngettext("1 anotação", "{n} anotações", count)).format(n=count))
        self.results.set_visible(bool(count))
        self.empty.set_visible(not count and len(self._podcasts) > 1)
        self.practice.set_sensitive(bool(count) and not self.dialog.routine.busy)
        self.export.set_sensitive(bool(count))
        for entry in page.items:
            row = self._row(entry)
            row.key = (entry.note.id, entry.card.id if entry.card else None)
            if row.key in expanded:
                row.set_expanded(True)
            self.results.append(row)
        self._loaded += len(page.items)
        self.more.set_visible(self._loaded < count)

    def _row(self, entry):
        card, note = entry.card, entry.note
        front = card.front if card else note.text
        back = card.back if card else note.translation
        row = _StudyRow(front, back)
        time_button = Gtk.Button(child=Adw.ButtonContent(icon_name="media-playback-start-symbolic",
                                                       label=format_clock(note.start)),
                                 css_classes=["english-time", "numeric"],
                                 tooltip_text=_("Ouvir a partir daqui"), valign=Gtk.Align.CENTER)
        time_button.connect("clicked", lambda *_: self._listen(note))
        row.head.append(time_button)
        source = f"{entry.podcast_title}  ·  {entry.episode_title}"
        show = label(entry.podcast_title, ("caption-heading", "english-show"), ellipsize=True,
                     max_width_chars=32)
        show.set_tooltip_text(source)
        row.head.append(show)
        if self.compact:
            show.set_hexpand(True)
        else:
            episode = label("·  " + entry.episode_title, ("caption", "dim-label"), ellipsize=True,
                            max_width_chars=10)
            episode.set_hexpand(True)
            episode.set_tooltip_text(source)
            row.head.append(episode)
        if card:
            status = _("Novo cartão") if not card.reps else (
                _("A revisar") if entry.due <= time.time() else _due_time(entry.due))
            if not self.compact:
                row.head.append(label(status, ("caption-heading", "english-state")))
            row.head.append(self.dialog.voice_button(front))
        if entry.card_count:
            practice = _button("podflow-cards-symbolic", _("Prática livre"), lambda: self._practice(entry))
            practice.add_css_class("accent")
            practice.set_sensitive(not self.dialog.routine.busy)
            row.head.append(practice)
        row.head.append(row.arrow)

        detail = _column(10, css_classes=["english-detail"])
        detail.append(Gtk.Separator())
        detail.append(label(source, ("caption-heading", "accent"), wrap=True, selectable=True,
                            max_width_chars=16))
        if card and self.compact:
            detail.append(label(status, ("caption",)))
        summary, vocabulary, tip = study_details(note.explanation)
        seen = {front, back, ""}
        for text in (note.text, note.translation, card.tip if card else "", summary):
            if text not in seen:
                detail.append(label(text, wrap=True, selectable=True, max_width_chars=16))
                seen.add(text)
        for term, meaning, usage in vocabulary:
            if card and (term, meaning, usage) == (card.front, card.back, card.tip):
                continue
            item = _column(3, css_classes=["english-term"])
            item.append(label(term, ("heading",), wrap=True, selectable=True, max_width_chars=16))
            item.append(label(meaning, wrap=True, selectable=True, max_width_chars=16))
            if usage:
                item.append(label(usage, ("caption",), wrap=True, selectable=True, max_width_chars=16))
            detail.append(item)
        if tip:
            detail.append(label(_("Dica: {tip}").format(tip=tip), ("study-hint",), wrap=True,
                                selectable=True, max_width_chars=16))
        tools = Gtk.Box(spacing=4)
        listen = Gtk.Button(child=Adw.ButtonContent(icon_name="media-playback-start-symbolic",
                                                    label=_("Ouvir a partir daqui"), can_shrink=True),
                            tooltip_text=_("Ouvir a partir daqui"),
                            css_classes=["review-link", "pill", "transcript-action-pill"])
        listen.connect("clicked", lambda *_: self._listen(note))
        tools.append(listen)
        tools.append(Gtk.Box(hexpand=True))
        tools.append(_button("edit-copy-symbolic", _("Copiar"), lambda: self._copy(entry)))
        if not card:
            tools.append(_button("user-trash-symbolic", _("Remover do caderno"), lambda: self._remove(note)))
        detail.append(tools)
        row.extra.set_child(detail)
        return row

    def _listen(self, note):
        self.dialog.voice.stop()
        episode = self.app.db.get_episode(note.episode_id)
        if not episode or not (episode.audio_url or episode.is_downloaded):
            self.toast(_("Este episódio não tem áudio disponível"))
            return
        self.window.now_playing.transcript_panel.loop_btn.set_active(False)
        self.app.playback.play_episode(episode, start_at=note.start)

    def _copy(self, entry):
        note, card = entry.note, entry.card
        parts = (card.front, card.back, card.tip, note.text) if card else (
            note.text, note.translation, note.explanation)
        self.get_clipboard().set("\n\n".join(dict.fromkeys(filter(None, parts))))
        self.toast(_("Nota de estudo copiada"))

    def _remove(self, note):
        self.app.db.delete_study_note(note.id)
        self.window.show_undo_toast(_("Anotação removida do caderno"), lambda: self.app.db.save_study_note(note))

    def _practice(self, entry=None, all_cards=False):
        if all_cards:
            cards = self.library.cards()
        elif entry is None:
            cards = self.library.cards(**self._filters())
        else:
            cards = [entry.card] if entry.card else self.library.cards(note_id=entry.note.id)
        if cards:
            random.shuffle(cards)
            self.dialog.start(self.window, cards)

    def _export(self):
        filters = self._filters()
        chooser = Gtk.FileDialog(title=_("Exportar para o Anki"), initial_name="PodFlow-Anki.tsv")

        def selected(dialog, result):
            try:
                target = dialog.save_finish(result)
            except GLib.Error as error:
                if not error.matches(Gtk.dialog_error_quark(), Gtk.DialogError.DISMISSED):
                    failed(error)
                return

            def save():
                cards = self.library.cards(**filters)
                if not cards:
                    raise ValueError("Empty selection")
                data = anki_tsv(cards).encode("utf-8")
                target.replace_contents(data, None, False, Gio.FileCreateFlags.PRIVATE, None)
                return len(cards)

            tasks.run_async(save, on_done=lambda n: self.toast(_("Cartões exportados: {n}").format(n=n)),
                            on_error=failed)

        def failed(_error):
            self.toast(_("Não foi possível salvar os cartões."))

        chooser.save(self.window, None, selected)
