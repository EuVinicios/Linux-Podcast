"""A phrase, its explanation and a preview of the cards going into the notebook."""

from __future__ import annotations

from dataclasses import replace

from gi.repository import Adw, Gdk, Gtk

from ...core.review import study_details
from ...i18n import _, ngettext
from ...models import StudyNote, TranscriptSegment
from ...utils.time_format import format_clock
from ..helpers import clear, label


def _column(spacing=8, *classes):
    return Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing, css_classes=list(classes))


def _text(text, *classes):
    widget = label(text, classes, wrap=True, selectable=True, max_width_chars=16)
    widget.set_hexpand(True)
    return widget


class StudyDialog(Adw.Dialog):
    """Stay independent of the cue widget: live updates may replace it while reading."""

    __gtype_name__ = "PodFlowStudyDialog"

    def __init__(self, panel, segment: TranscriptSegment):
        super().__init__(title=_("Estudar frase"), content_width=570,
                         width_request=280, height_request=240)
        self.panel = panel
        self.episode_id = panel._episode.id
        self.segment = segment
        self.context = panel._context_for(segment)
        self.note: StudyNote | None = None
        self.closed = False
        self.choices = []
        self.existing = set()
        self._preview = False
        self._signals = []
        self.overlay = Adw.ToastOverlay()
        self.set_child(self.overlay)
        toolbar = Adw.ToolbarView()
        self.overlay.set_child(toolbar)
        header = Adw.HeaderBar()
        toolbar.add_top_bar(header)
        self.listen = Gtk.Button(css_classes=["pill", "study-listen"])
        self.listen.connect("clicked", self._listen)
        header.pack_start(self.listen)
        self.copy = Gtk.Button(icon_name="edit-copy-symbolic", tooltip_text=_("Copiar explicação"),
                               sensitive=False)
        self.copy.connect("clicked", self._copy)
        header.pack_end(self.copy)

        self.body = _column(18, "study-body")
        self.scroll = Gtk.ScrolledWindow(child=self.body, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                         max_content_height=580, propagate_natural_height=True)
        toolbar.set_content(self.scroll)
        self.hero = _column(10, "study-phrase")
        self.body.append(self.hero)
        self.hero.append(_text(segment.text, "study-original"))
        self.translation = _text("", "study-translation")
        self.hero.append(self.translation)
        self.details = _column(16)
        self.body.append(self.details)

        self.footer = Gtk.Box(spacing=10, css_classes=["study-actions"])
        toolbar.add_bottom_bar(self.footer)
        self.remove_note = Gtk.Button(icon_name="user-trash-symbolic",
                                      css_classes=["flat", "circular"],
                                      tooltip_text=_("Remover do caderno"), valign=Gtk.Align.CENTER)
        self.remove_note.connect("clicked", self._remove)
        self.footer.append(self.remove_note)
        self.save = Gtk.Button(hexpand=True, css_classes=["pill", "suggested-action"])
        self.save.connect("clicked", self._save)
        self.footer.append(self.save)
        self.connect("closed", self._closed)

    def open(self):
        pb = self.panel.playback
        self._signals = [pb.connect("position-changed", self._position),
                         pb.connect("state-changed", self._sync_audio),
                         pb.connect("episode-changed", lambda *_: self.close())]
        self._sync_audio()
        self._load()
        self.present(self.panel)

    def _closed(self, *_args):
        self.closed = True
        for handler in self._signals:
            self.panel.playback.disconnect(handler)
        self._signals.clear()

    def _sync_audio(self, *_args):
        playing = self.panel.playback.is_playing
        icon = "media-playback-pause-symbolic" if playing else "media-playback-start-symbolic"
        self.listen.set_child(Adw.ButtonContent(icon_name=icon, label=format_clock(self.segment.start)))
        self.listen.set_tooltip_text(_("Pausar") if playing else _("Repetir esta frase"))

    def _listen(self, _button):
        if self.panel.playback.is_playing:
            self._preview = False
            self.panel.playback.pause()
        else:
            self.panel._on_seek_segment(self.segment)
            self._preview = True

    def _position(self, pb, position, _duration):
        if self._preview and position >= self.segment.end:
            self._preview = False
            pb.pause()

    def _load(self, *_args):
        self.footer.set_visible(False)
        self.translation.set_visible(False)
        clear(self.details)
        status = Gtk.Box(spacing=10, halign=Gtk.Align.CENTER)
        status.append(Adw.Spinner(width_request=20, height_request=20))
        status.append(label(_("Analisando expressão com IA…"), ("dim-label",), wrap=True))
        self.details.append(status)
        self._resize()
        self.panel.transcription.study_segment(self.episode_id, self.segment, self.context,
                                               on_done=self._show_note, on_error=self._failed)

    def _resize(self):
        # Keep a stable reading width as asynchronous content arrives. Adwaita
        # caps the sheet at the parent window's size on smaller displays.
        width = self.get_content_width()
        height = self.overlay.measure(Gtk.Orientation.VERTICAL, width).natural
        self.set_content_height(height)

    def _failed(self, error):
        if self.closed:
            return
        clear(self.details)
        self.details.append(label(_("Não foi possível analisar"), ("heading",)))
        self.details.append(_text(str(error), "dim-label"))
        retry = Gtk.Button(label=_("Tentar novamente"), css_classes=["pill"], halign=Gtk.Align.CENTER)
        retry.connect("clicked", self._load)
        self.details.append(retry)
        self._resize()

    def _show_note(self, note: StudyNote):
        if self.closed:
            return
        self.note = note
        self.copy.set_sensitive(True)
        self.translation.set_text(note.translation)
        self.translation.set_visible(bool(note.translation))
        clear(self.details)
        summary, vocab, tip = study_details(note.explanation)
        if summary:
            meaning = _column(5)
            meaning.append(label(_("Em contexto"), ("heading",)))
            meaning.append(_text(summary, "study-explanation"))
            self.details.append(meaning)
        if tip:
            hint = Gtk.Box(spacing=8, css_classes=["study-hint"])
            hint.append(Gtk.Image(icon_name="dialog-information-symbolic", valign=Gtk.Align.START))
            hint.append(_text(_("Dica: {tip}").format(tip=tip), "study-explanation"))
            self.details.append(hint)

        self.choices.clear()
        self.existing = self.panel.db.study_card_fronts(note.id)
        if vocab:
            cards = _column(8)
            title = Gtk.Box(spacing=8)
            title.append(label(_("Flashcards"), ("heading",)))
            title.append(Gtk.Box(hexpand=True))
            self.count = label("", ("caption", "dim-label"))
            title.append(self.count)
            cards.append(title)
            group = _column(0, "card", "study-choices")
            cards.append(group)
            self.details.append(cards)
            defaults = sorted(vocab, key=lambda item: len(item[0].split()) < 2)[:3]
            if note.translation or summary:
                self._choice(group, (note.text, note.translation or summary, summary),
                             _("Frase completa"), "", False)
            for item in vocab:
                if item[0] != note.text or not self.choices:
                    self._choice(group, item, item[0], item[1], item in defaults)

        self.footer.set_visible(True)
        self._sync_save()
        self._resize()
        self.scroll.get_vadjustment().set_value(0)

    def _choice(self, group, card, title, meaning, default):
        if self.choices:
            group.append(Gtk.Separator())
        text = _column(2)
        text.set_hexpand(True)
        text.append(label(title, ("heading",), wrap=True, max_width_chars=16))
        if meaning:
            text.append(label(meaning, wrap=True, max_width_chars=16))
            if card[2]:
                text.append(label(card[2], ("dim-label", "caption"), wrap=True, max_width_chars=16))
        check = Gtk.CheckButton(child=text, css_classes=["study-choice"],
                                active=card[0] in self.existing or (not self.existing and default))
        check.update_property([Gtk.AccessibleProperty.LABEL], [title])
        check.connect("toggled", self._sync_save)
        group.append(check)
        self.choices.append((check, card))

    def _sync_save(self, *_args):
        saved = self.note.saved
        pending = 0
        if self.choices:
            for check, card in self.choices:
                locked = card[0] in self.existing
                check.set_can_target(not locked)
                check.set_focusable(not locked)
                check.update_state([Gtk.AccessibleState.DISABLED], [locked])
                if locked:
                    check.add_css_class("study-locked")
                pending += int(not locked and check.get_active())
            n = len(self.existing) + pending
            self.count.set_text(ngettext("1 cartão", "{n} cartões", n).format(n=n))
        self.remove_note.set_visible(saved)
        done = saved and not pending
        title = _("Salvo no caderno") if done else (
            _("Adicionar cartões") if saved else _("Salvar no caderno"))
        self.save.set_child(Adw.ButtonContent(icon_name="object-select-symbolic" if done
                                              else "starred-symbolic", label=title,
                                              can_shrink=True))
        self.save.set_sensitive(not done and bool(pending or self.existing or not self.choices))
        self.save.set_css_classes(["pill", "study-saved" if done else "suggested-action"])

    def _save(self, *_args):
        cards = [card for check, card in self.choices if check.get_active()]
        self.note = replace(self.note, saved=True)
        self.panel.db.save_study_note(self.note, cards=cards)
        self.existing = self.panel.db.study_card_fronts(self.note.id)
        self._sync_save()

    def _remove(self, *_args):
        self.panel.db.delete_study_note(self.note.id)
        self.note.saved = False
        self._sync_save()
        toast = Adw.Toast(title=_("Anotação removida do caderno"), button_label=_("Desfazer"))
        toast.connect("button-clicked", self._save)
        self.overlay.add_toast(toast)

    def _copy(self, *_args):
        parts = [self.note.text, self.note.translation, self.note.explanation]
        Gdk.Display.get_default().get_clipboard().set("\n\n".join(filter(None, parts)))
        self.overlay.add_toast(Adw.Toast(title=_("Nota de estudo copiada"), timeout=2))
