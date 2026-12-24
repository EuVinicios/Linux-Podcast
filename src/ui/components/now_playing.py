"""Apple Podcasts-style Now Playing ("Em Reprodução") full sheet view."""

from __future__ import annotations

from gi.repository import Adw, Gdk, Gio, GLib, Graphene, Gsk, Gtk

from ...core.playback import RATES
from ...core.player import PlayerState
from ...i18n import _
from ...models import Episode
from ...utils import colors
from ...utils.text import html_to_markup
from ...utils.time_format import (format_clock, format_date, format_duration,
                                  format_long_date, format_remaining, format_size,
                                  format_speed)
from ..helpers import clear, episode_menu, get_app, label
from .cover import CoverImage
from .marquee import MarqueeLabel
from .player_bar import _skip_icon
from .queue_drawer import QueueRow
from .sleep_timer import SleepTimerButton
from .transcript_panel import TranscriptPanel


def _rgba(rgb: colors.RGB, alpha: float) -> Gdk.RGBA:
    color = Gdk.RGBA()
    color.red, color.green, color.blue = rgb
    color.alpha = alpha
    return color


class NowPlayingView(Gtk.Widget):
    """Expandable Now Playing screen with artwork, transport, notes and Up Next queue."""

    __gtype_name__ = "PodFlowNowPlayingView"

    def __init__(self):
        super().__init__(css_classes=["now-playing-sheet"])
        app = get_app()
        self.playback = app.playback
        self._compact = False
        self._user_seeking = False
        self._seek_source = 0
        self._release_source = 0
        self._pre_mute_volume = 1.0
        self._panel_mode: str | None = None
        self._rgb: colors.RGB | None = None

        self.adjustment = Gtk.Adjustment(lower=0, upper=1, step_increment=5, page_increment=30)
        self.volume_adjustment = Gtk.Adjustment(lower=0, upper=1, step_increment=0.05,
                                                page_increment=0.1)

        self._root_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL,
                                 css_classes=["now-playing-root"])
        self._root_box.set_parent(self)

        # -- top header bar (collapse button + actions)
        header = Gtk.Box(spacing=8, css_classes=["now-playing-header"])
        self.close_button = Gtk.Button(icon_name="go-down-symbolic",
                                       css_classes=["flat", "circular", "np-header-btn"],
                                       action_name="win.close-now-playing",
                                       tooltip_text=_("Minimizar reprodutor"))
        header.append(self.close_button)
        self.reading_title = Gtk.Box(hexpand=True, visible=False, css_classes=["reading-title"],
                                     valign=Gtk.Align.CENTER)
        header.append(self.reading_title)
        self.header_space = Gtk.Box(hexpand=True)
        header.append(self.header_space)

        self.reading_button = Gtk.ToggleButton(visible=False, valign=Gtk.Align.CENTER,
                                               css_classes=["flat", "pill", "np-header-btn"])
        self.reading_action = Adw.ButtonContent(icon_name="view-fullscreen-symbolic",
                                                label=_("Modo leitura"))
        self.reading_button.set_child(self.reading_action)
        self.reading_button.set_tooltip_text(_("Ampliar transcrição"))
        self.reading_button.connect("toggled", self._on_reading_toggled)
        header.append(self.reading_button)

        self.show_button = Gtk.Button(css_classes=["flat", "pill", "np-header-btn"],
                                      action_name="win.open-current-podcast",
                                      tooltip_text=_("Ver programa"))
        self.show_button.set_child(Adw.ButtonContent(icon_name="go-next-symbolic",
                                                     label=_("Ver programa")))
        header.append(self.show_button)

        self.more_button = Gtk.MenuButton(icon_name="view-more-horizontal-symbolic",
                                          css_classes=["flat", "circular", "np-header-btn"],
                                          tooltip_text=_("Mais opções"))
        self.more_button.set_create_popup_func(self._build_episode_menu)
        header.append(self.more_button)
        self._root_box.append(header)

        # -- main area
        self.body_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=36,
                                halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER,
                                vexpand=True, hexpand=True, css_classes=["now-playing-body"])

        # Left / main player column
        player_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16,
                             valign=Gtk.Align.CENTER, vexpand=True,
                             css_classes=["now-playing-player"])

        # Compact mini-header shown when Notes or Queue is active on narrow screens
        self.compact_header = Gtk.Box(spacing=12, valign=Gtk.Align.CENTER, visible=False,
                                      css_classes=["np-compact-header"])
        self.compact_cover = CoverImage(48, radius=8)
        self.compact_header.append(self.compact_cover)
        compact_titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True,
                                 valign=Gtk.Align.CENTER)
        self.compact_title = label("", ("np-compact-title",), ellipsize=True, max_width_chars=12)
        self.compact_subtitle = label("", ("caption", "dim-label"), ellipsize=True,
                                      max_width_chars=12)
        compact_titles.append(self.compact_title)
        compact_titles.append(self.compact_subtitle)
        self.compact_header.append(compact_titles)
        compact_click = Gtk.GestureClick()
        compact_click.connect("released", self._on_compact_clicked)
        self.compact_header.add_controller(compact_click)
        self.compact_header.set_cursor_from_name("pointer")
        player_box.append(self.compact_header)

        self.compact_panel_revealer = Gtk.Revealer(
            transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN, visible=False)
        player_box.append(self.compact_panel_revealer)

        # Large cover art
        self.cover_wrap = Gtk.Box(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER,
                                  css_classes=["now-playing-cover-wrap"])
        self.cover = CoverImage(280, radius=18)
        self.cover.set_halign(Gtk.Align.CENTER)
        self.cover_wrap.append(self.cover)
        player_box.append(self.cover_wrap)

        # Episode date, title, podcast link + save star
        self.meta_row = Gtk.Box(spacing=12, valign=Gtk.Align.CENTER,
                                css_classes=["now-playing-meta"])
        titles_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3, hexpand=True,
                             valign=Gtk.Align.CENTER)
        self.eyebrow = label("", ("np-eyebrow", "dim-label"), ellipsize=True, max_width_chars=12)
        titles_col.append(self.eyebrow)
        self.title = MarqueeLabel(("np-title",))
        titles_col.append(self.title)
        self.podcast_button = Gtk.Button(css_classes=["flat", "np-podcast-button"],
                                         halign=Gtk.Align.START,
                                         action_name="win.open-current-podcast",
                                         tooltip_text=_("Ver programa"))
        self.podcast_label = label("", ("np-podcast",), ellipsize=True, max_width_chars=24)
        self.podcast_button.set_child(self.podcast_label)
        titles_col.append(self.podcast_button)
        self.meta_row.append(titles_col)

        self.save_button = Gtk.Button(icon_name="non-starred-symbolic",
                                      css_classes=["flat", "circular", "np-icon-btn"],
                                      valign=Gtk.Align.CENTER, tooltip_text=_("Salvar episódio"))
        self.save_button.connect("clicked", self._on_toggle_saved)
        self.meta_row.append(self.save_button)
        player_box.append(self.meta_row)

        # Scrubber / progress bar
        progress_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2,
                               css_classes=["now-playing-progress"])
        self.scale = Gtk.Scale(adjustment=self.adjustment, draw_value=False, hexpand=True,
                               css_classes=["player-scale", "now-playing-scale"])
        self.scale.connect("change-value", self._on_change_value)
        progress_box.append(self.scale)
        times_row = Gtk.Box( css_classes=["np-times-row"])
        self.elapsed = label("0:00", ("time-label", "numeric", "dim-label"), xalign=0.0)
        self.remaining = label("--:--", ("time-label", "numeric", "dim-label"), xalign=1.0)
        self.remaining.set_hexpand(True)
        times_row.append(self.elapsed)
        times_row.append(self.remaining)
        progress_box.append(times_row)
        player_box.append(progress_box)

        # Main transport controls
        transport = Gtk.Box(spacing=28, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER,
                            css_classes=["now-playing-transport"])
        self.back_button = Gtk.Button(css_classes=["flat", "circular", "np-transport"],
                                      action_name="app.skip-back",
                                      tooltip_text=_("Voltar 15 segundos"))
        self.back_button.set_child(_skip_icon("podflow-skip-back-symbolic", "15", pixel_size=32,
                                              number_css="np-skip-number"))
        self.play_button = Gtk.Button(css_classes=["circular", "play-main", "np-play"],
                                      action_name="app.play-pause", tooltip_text=_("Reproduzir"))
        self.play_stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.play_icon = Gtk.Image(icon_name="media-playback-start-symbolic", pixel_size=26)
        self.play_stack.add_named(self.play_icon, "icon")
        self.play_stack.add_named(Adw.Spinner(), "spinner")
        self.play_button.set_child(self.play_stack)
        self.forward_button = Gtk.Button(css_classes=["flat", "circular", "np-transport"],
                                         action_name="app.skip-forward",
                                         tooltip_text=_("Avançar 30 segundos"))
        self.forward_button.set_child(_skip_icon("podflow-skip-forward-symbolic", "30",
                                                 pixel_size=32, number_css="np-skip-number"))
        for widget in (self.back_button, self.play_button, self.forward_button):
            transport.append(widget)
        player_box.append(transport)

        # Volume bar
        volume_row = Gtk.Box(spacing=8, valign=Gtk.Align.CENTER,
                             css_classes=["now-playing-volume-row"])
        self.mute_button = Gtk.Button(icon_name="audio-volume-low-symbolic",
                                      css_classes=["flat", "circular", "dim-label", "np-vol-btn"],
                                      valign=Gtk.Align.CENTER, tooltip_text=_("Silenciar"))
        self.mute_button.connect("clicked", self._on_mute_clicked)
        self.volume_scale = Gtk.Scale(adjustment=self.volume_adjustment, draw_value=False,
                                      hexpand=True,
                                      css_classes=["player-scale", "now-playing-volume"])
        self.volume_adjustment.set_value(self.playback.volume)
        self.volume_scale.connect("value-changed", self._on_volume_changed)
        self.max_vol_button = Gtk.Button(
            icon_name="audio-volume-high-symbolic",
            css_classes=["flat", "circular", "dim-label", "np-vol-btn"],
            valign=Gtk.Align.CENTER, tooltip_text=_("Volume máximo"))
        self.max_vol_button.connect("clicked", lambda *_: self.playback.set_volume(1.0))
        for widget in (self.mute_button, self.volume_scale, self.max_vol_button):
            volume_row.append(widget)
        player_box.append(volume_row)

        # Bottom utility buttons: Speed, Sleep timer, Transcript, Episode Notes, Up Next Queue
        self.footer = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER,
                              css_classes=["now-playing-footer"])
        self.speed_label = Gtk.Label(label=format_speed(self.playback.rate))
        self.speed_button = Gtk.MenuButton(child=self.speed_label,
                                           css_classes=["flat", "pill", "np-pill", "speed"],
                                           tooltip_text=_("Velocidade de reprodução"),
                                           valign=Gtk.Align.CENTER)
        self.speed_button.set_menu_model(self._speed_menu())
        self.sleep_button = SleepTimerButton()
        self.sleep_button.add_css_class("pill")
        self.sleep_button.add_css_class("np-pill")

        self.notes_button = Gtk.ToggleButton(icon_name="dialog-information-symbolic",
                                             css_classes=["flat", "pill", "np-pill"],
                                             tooltip_text=_("Notas do episódio"),
                                             valign=Gtk.Align.CENTER)
        self._notes_handler = self.notes_button.connect(
            "toggled", lambda btn: self._on_panel_toggled("notes", btn.get_active()))

        self.transcript_button = Gtk.ToggleButton(icon_name="accessories-dictionary-symbolic",
                                                  css_classes=["flat", "pill", "np-pill"],
                                                  tooltip_text=_("Transcrição e Estudo"),
                                                  valign=Gtk.Align.CENTER)
        self._transcript_handler = self.transcript_button.connect(
            "toggled", lambda btn: self._on_panel_toggled("transcript", btn.get_active()))

        self.queue_button = Gtk.ToggleButton(css_classes=["flat", "pill", "np-pill"],
                                             tooltip_text=_("A Seguir"),
                                             valign=Gtk.Align.CENTER)
        queue_btn_box = Gtk.Box(spacing=6, halign=Gtk.Align.CENTER)
        queue_btn_box.append(Gtk.Image(icon_name="view-list-bullet-symbolic"))
        self.queue_badge = Gtk.Label(css_classes=["numeric", "caption-heading"], visible=False)
        queue_btn_box.append(self.queue_badge)
        self.queue_button.set_child(queue_btn_box)
        self._queue_handler = self.queue_button.connect(
            "toggled", lambda btn: self._on_panel_toggled("queue", btn.get_active()))

        for widget in (self.speed_button, self.sleep_button, self.transcript_button,
                       self.notes_button, self.queue_button):
            self.footer.append(widget)
        player_box.append(self.footer)

        self.player_clamp = Adw.Clamp(maximum_size=420, tightening_threshold=340,
                                      hexpand=True, child=player_box)
        self.body_row.append(self.player_clamp)

        # -- Side panel (Episode Notes / Transcript / Up Next Queue)
        self.panel_card = self._build_panel_card()
        self.panel_clamp = Adw.Clamp(maximum_size=460, tightening_threshold=460,
                                     hexpand=False, child=self.panel_card)
        self.side_revealer = Gtk.Revealer(
            transition_type=Gtk.RevealerTransitionType.SLIDE_LEFT,
            child=self.panel_clamp, reveal_child=False,
            hexpand=False, valign=Gtk.Align.CENTER)
        self.body_row.append(self.side_revealer)

        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                      vscrollbar_policy=Gtk.PolicyType.AUTOMATIC,
                                      vexpand=True, hexpand=True, child=self.body_row)
        # Keep the reading switch reachable between phone and two-column widths.
        self.player_area = Adw.BreakpointBin(child=scroller, vexpand=True,
                                             width_request=260, height_request=120)
        tablet = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 910px"))
        tablet.add_setter(scroller, "hscrollbar-policy", Gtk.PolicyType.AUTOMATIC)
        tablet.connect("apply", lambda *_: self._set_tablet(True))
        tablet.connect("unapply", lambda *_: self._set_tablet(False))
        self._tablet = False
        self.player_area.add_breakpoint(tablet)
        self._root_box.append(self.player_area)

        # The transcript and playback widgets have a single owner at a time.
        # Reuse them so switching layouts never cues audio or starts transcription.
        self.player_box = player_box
        self.progress_box = progress_box
        self.transport = transport
        self.volume_row = volume_row
        self.reader = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8,
                              css_classes=["reading-page"])
        self.reading_controls = Gtk.CenterBox(css_classes=["reading-controls"])
        self.reader.append(self.reading_controls)
        self.reading_clamp = Adw.Clamp(maximum_size=960, tightening_threshold=860,
                                       vexpand=True, visible=False, child=self.reader)
        self._root_box.append(self.reading_clamp)

        # -- signals
        pb = self.playback
        pb.connect("episode-changed", lambda _pb, ep: self._on_episode(ep))
        pb.connect("state-changed", lambda *_: self._sync_state())
        pb.connect("buffering-changed", lambda *_: self._sync_state())
        pb.connect("position-changed", self._on_position)
        pb.connect("rate-changed",
                   lambda _pb, rate: self.speed_label.set_label(format_speed(rate)))
        pb.connect("volume-changed", self._on_volume_external)
        app.db.connect("episode-changed", self._on_db_episode_changed)
        app.db.connect("queue-changed", lambda *_: self._rebuild_queue())
        Adw.StyleManager.get_default().connect("notify::dark", lambda *_: self.queue_draw())
        self._update_volume_icon(pb.volume)
        self._rebuild_queue()
        if pb.current is not None:
            self._on_episode(pb.current)

    # -- panel construction ----------------------------------------------------------

    def _build_panel_card(self) -> Gtk.Widget:
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10,
                       css_classes=["now-playing-panel"])
        card.set_size_request(460, 540)

        self.panel_stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE,
                                     vexpand=True, hexpand=True,
                                     hhomogeneous=True, vhomogeneous=True)

        # Notes page
        notes_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, vexpand=True)
        notes_header = Gtk.Box(spacing=8)
        notes_header.append(label(_("NOTAS DO EPISÓDIO"), ("queue-section", "dim-label"),
                                   xalign=0.0))
        notes_header.append(Gtk.Box(hexpand=True))
        self.notes_meta = label("", ("caption", "dim-label", "numeric"), xalign=1.0)
        notes_header.append(self.notes_meta)
        notes_page.append(notes_header)

        notes_body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10,
                             css_classes=["np-notes-body"])
        self.notes_title = label("", ("title-4",), wrap=True, xalign=0.0, max_width_chars=10)
        self.notes_text = label("", ("np-notes-text",), wrap=True, selectable=True, xalign=0.0,
                                max_width_chars=10)
        notes_body.append(self.notes_title)
        notes_body.append(self.notes_text)
        notes_scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                          propagate_natural_width=False,
                                          propagate_natural_height=False,
                                          child=notes_body, vexpand=True)
        notes_page.append(notes_scroll)
        self.panel_stack.add_named(notes_page, "notes")

        # Queue page
        queue_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, vexpand=True)
        queue_header = Gtk.Box(spacing=8)
        queue_header.append(label(_("A SEGUIR"), ("queue-section", "dim-label"), xalign=0.0))
        queue_header.append(Gtk.Box(hexpand=True))
        self.clear_queue_button = Gtk.Button(label=_("Limpar"), css_classes=["flat", "caption"],
                                             tooltip_text=_("Limpar A Seguir"))
        self.clear_queue_button.connect("clicked", lambda *_: get_app().db.queue_clear())
        queue_header.append(self.clear_queue_button)
        queue_page.append(queue_header)

        self.queue_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        queue_scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                          propagate_natural_width=False,
                                          propagate_natural_height=False,
                                          child=self.queue_box, vexpand=True)
        queue_page.append(queue_scroll)
        self.panel_stack.add_named(queue_page, "queue")

        # Transcript & Study page
        self.transcript_panel = TranscriptPanel()
        self.panel_stack.add_named(self.transcript_panel, "transcript")

        card.append(self.panel_stack)
        return card

    # -- panel toggling & responsiveness ---------------------------------------------

    def _set_tablet(self, tablet: bool) -> None:
        self._tablet = tablet
        # The switch reparents children and changes the outer header too.
        # Finish the breakpoint's allocation before updating those ancestors.
        if self._panel_mode == "transcript" and not self._compact:
            GLib.idle_add(self._sync_panel_layout)

    def set_compact(self, compact: bool) -> None:
        if compact == self._compact:
            return
        self._compact = compact
        if self.reading_button.get_active():
            self.transcript_panel.remember_scroll()
            self.transcript_panel.set_reading(True, compact)
        self._sync_panel_layout()

    def _layout_columns(self, compact: bool) -> None:
        if compact == self.has_css_class("compact"):
            return
        if compact:
            self.add_css_class("compact")
            self.footer.set_spacing(4)
            if self.panel_clamp.get_child() is self.panel_card:
                self.panel_clamp.set_child(None)
            if self.compact_panel_revealer.get_child() is not self.panel_card:
                self.compact_panel_revealer.set_child(self.panel_card)
            self.panel_card.set_size_request(-1, 320)
            self.panel_card.set_hexpand(True)
        else:
            self.remove_css_class("compact")
            self.footer.set_spacing(8)
            if self.compact_panel_revealer.get_child() is self.panel_card:
                self.compact_panel_revealer.set_child(None)
            if self.panel_clamp.get_child() is not self.panel_card:
                self.panel_clamp.set_child(self.panel_card)
            self.panel_card.set_hexpand(False)
            self.panel_card.set_size_request(460, 540)

    def _on_compact_clicked(self, *_args) -> None:
        if self.reading_button.get_active():
            self.reading_button.set_active(False)
        else:
            self._set_panel(None)

    def _on_reading_toggled(self, button: Gtk.ToggleButton) -> None:
        reading = button.get_active()
        panel = self.transcript_panel
        panel.remember_scroll()
        self.player_area.set_visible(not reading)
        if reading:
            self.panel_stack.remove(panel)
            for widget in (self.compact_header, self.progress_box, self.transport, self.volume_row):
                self.player_box.remove(widget)
            self.footer.remove(self.speed_button)
            self.reading_title.append(self.compact_header)
            self.reader.prepend(self.progress_box)
            self.reader.prepend(panel)
            self.reading_controls.set_start_widget(self.speed_button)
            self.reading_controls.set_center_widget(self.transport)
            self.reading_controls.set_end_widget(self.volume_row)
        else:
            self.reader.remove(panel)
            self.reader.remove(self.progress_box)
            self.reading_controls.set_start_widget(None)
            self.reading_controls.set_center_widget(None)
            self.reading_controls.set_end_widget(None)
            self.reading_title.remove(self.compact_header)
            self.player_box.prepend(self.compact_header)
            self.player_box.insert_child_after(self.progress_box, self.meta_row)
            self.player_box.insert_child_after(self.transport, self.progress_box)
            self.player_box.insert_child_after(self.volume_row, self.transport)
            self.footer.prepend(self.speed_button)
            self.panel_stack.add_named(panel, "transcript")
            self.panel_stack.set_visible_child(panel)
        self.reading_clamp.set_visible(reading)
        self.header_space.set_visible(not reading)
        self.reading_title.set_visible(reading)
        self.show_button.set_visible(not reading)
        self.reading_action.set_icon_name("view-restore-symbolic" if reading else "view-fullscreen-symbolic")
        button.set_tooltip_text(_("Voltar ao player") if reading else _("Ampliar transcrição"))
        self._sync_panel_layout()
        panel.set_reading(reading, self._compact)

    def _on_panel_toggled(self, mode: str, active: bool) -> None:
        self._set_panel(mode if active else None)

    def _set_panel(self, mode: str | None) -> None:
        if mode != "transcript":
            self.reading_button.set_active(False)
        self._panel_mode = mode
        for btn, handler, target in ((self.notes_button, self._notes_handler, "notes"),
                                     (self.transcript_button, self._transcript_handler, "transcript"),
                                     (self.queue_button, self._queue_handler, "queue")):
            btn.handler_block(handler)
            btn.set_active(mode == target)
            btn.handler_unblock(handler)
        if mode is not None and not self.reading_button.get_active():
            self.panel_stack.set_visible_child_name(mode)
            if mode == "transcript":
                self.transcript_panel.on_panel_opened()
        self._sync_panel_layout()

    def _sync_panel_layout(self) -> None:
        open_panel = self._panel_mode is not None
        reading = self.reading_button.get_active()
        transcript = self._panel_mode == "transcript"
        compact = self._compact or (transcript and self._tablet and not reading)
        self._layout_columns(compact)
        self.side_revealer.set_visible(not compact and open_panel)
        self.side_revealer.set_reveal_child(not compact and open_panel)
        self.compact_panel_revealer.set_visible(compact and open_panel)
        self.compact_panel_revealer.set_reveal_child(compact and open_panel)
        self.reading_button.set_visible(transcript)
        if reading:
            self.reading_action.set_label("" if compact else _("Voltar ao player"))
        else:
            self.reading_action.set_label(_("Modo leitura"))
        self.compact_cover.set_size(36 if reading else 48)
        self.show_button.get_child().set_label("" if compact and transcript else _("Ver programa"))
        self.compact_header.set_visible(reading or (compact and open_panel))
        self.transport.set_spacing((4 if compact else 18) if reading else 28)
        self.volume_scale.set_visible(not (reading and compact))
        self.max_vol_button.set_visible(not (reading and compact))
        self.volume_scale.set_size_request(108 if reading else -1, -1)
        self.volume_row.set_halign(Gtk.Align.END if reading else Gtk.Align.FILL)
        self.volume_row.set_hexpand(not reading)
        self.cover_wrap.set_visible(not (compact and open_panel))
        self.meta_row.set_visible(not (compact and open_panel))
        self.cover.set_size(210 if compact else 240 if open_panel else 280)

    # -- playback & database updates -------------------------------------------------

    @staticmethod
    def _speed_menu() -> Gio.Menu:
        menu = Gio.Menu()
        for rate in RATES:
            menu.append(format_speed(rate), f"app.playback-rate({rate:.2f})")
        return menu

    def _on_episode(self, episode: Episode | None) -> None:
        if episode is None:
            return
        self.title.set_text(episode.title)
        self.compact_title.set_text(episode.title)
        self.podcast_label.set_text(episode.podcast_title or _("Podcast"))
        details = (episode.podcast_title, format_date(episode.published))
        self.compact_subtitle.set_text(" — ".join(part for part in details if part))

        eyebrow_parts = []
        if episode.published:
            eyebrow_parts.append(format_long_date(episode.published))
        if episode.season and episode.number:
            eyebrow_parts.append(f"T{episode.season} · E{episode.number}")
        elif episode.number:
            eyebrow_parts.append(_("Episódio {num}").format(num=episode.number))
        eyebrow_text = " · ".join(eyebrow_parts).upper()
        self.eyebrow.set_text(eyebrow_text)
        self.eyebrow.set_visible(bool(eyebrow_text))

        self.cover.set_source(episode.cover_url, episode.podcast_title, episode.podcast_accent)
        self.compact_cover.set_source(episode.cover_url, episode.podcast_title,
                                      episode.podcast_accent)
        self._update_saved_button(episode)
        self._update_notes(episode)
        self.transcript_panel.set_episode(episode)
        self._update_times(self.playback.position, self.playback.duration)
        self._sync_state()
        self._rebuild_queue()

        rgb = (colors.parse_hex(episode.podcast_accent)
               or colors.placeholder_color(episode.podcast_title or episode.title))
        self._set_backdrop(rgb)
        if episode.cover_url:
            app = get_app()
            if app is not None and getattr(app, "images", None) is not None:
                app.images.dominant_color(episode.cover_url, self._on_color)

    def _on_color(self, rgb: colors.RGB | None) -> None:
        if rgb is not None:
            self._set_backdrop(rgb)

    def _set_backdrop(self, rgb: colors.RGB) -> None:
        self._rgb = rgb
        self.queue_draw()

    def _on_db_episode_changed(self, db, episode_id: str) -> None:
        current = self.playback.current
        if current is None or current.id != episode_id:
            return
        fresh = db.get_episode(episode_id)
        if fresh is not None:
            self.playback.current.saved = fresh.saved
            self.playback.current.played = fresh.played
            self.playback.current.download_state = fresh.download_state
            self.playback.current.download_path = fresh.download_path
            self.playback.current.download_size = fresh.download_size
            self._update_saved_button(fresh)
            self._update_notes(fresh)

    def _update_saved_button(self, episode: Episode) -> None:
        saved = bool(episode.saved)
        self.save_button.set_icon_name("starred-symbolic" if saved else "non-starred-symbolic")
        self.save_button.set_tooltip_text(
            _("Remover dos salvos") if saved else _("Salvar episódio"))
        if saved:
            self.save_button.add_css_class("accent")
        else:
            self.save_button.remove_css_class("accent")

    def _update_notes(self, episode: Episode) -> None:
        self.notes_title.set_text(episode.title)
        meta_parts = []
        if episode.duration:
            meta_parts.append(format_duration(episode.duration))
        if episode.is_downloaded and episode.download_size:
            meta_parts.append(format_size(episode.download_size))
        self.notes_meta.set_text(" · ".join(meta_parts))
        markup = html_to_markup(episode.description) or GLib.markup_escape_text(
            episode.summary or _("Sem descrição para este episódio."))
        try:
            self.notes_text.set_markup(markup)
        except GLib.Error:
            self.notes_text.set_text(episode.summary or _("Sem descrição para este episódio."))

    def _rebuild_queue(self) -> None:
        app = get_app()
        if app is None:
            return
        clear(self.queue_box)
        current = self.playback.current
        episodes = [e for e in app.db.queue_list() if current is None or e.id != current.id]
        count = len(episodes)
        self.clear_queue_button.set_sensitive(bool(episodes))
        self.queue_badge.set_text(str(count))
        self.queue_badge.set_visible(count > 0)
        if not episodes:
            empty = Adw.StatusPage(
                icon_name="view-list-bullet-symbolic",
                title=_("Nada em A Seguir"),
                description=_("Use o menu de um episódio para adicioná-lo à fila."),
                css_classes=["compact"], vexpand=True)
            self.queue_box.append(empty)
            return
        listbox = Gtk.ListBox(css_classes=["boxed-list", "queue-list"],
                              selection_mode=Gtk.SelectionMode.NONE)
        listbox.connect("row-activated", lambda _lb, row: row.activate_action(
            "app.play-episode", GLib.Variant("s", row.episode.id)))
        for index, episode in enumerate(episodes):
            listbox.append(QueueRow(episode, index))
        self.queue_box.append(listbox)

    def _sync_state(self) -> None:
        state = self.playback.state
        loading = state == PlayerState.LOADING or self.playback.is_buffering
        playing = state in (PlayerState.PLAYING, PlayerState.LOADING)
        self.play_stack.set_visible_child_name("spinner" if loading else "icon")
        self.play_icon.set_from_icon_name(
            "media-playback-pause-symbolic" if playing else "media-playback-start-symbolic")
        self.play_button.set_tooltip_text(_("Pausar") if playing else _("Reproduzir"))
        self.title.set_running(playing)
        if playing:
            self.cover_wrap.add_css_class("playing")
        else:
            self.cover_wrap.remove_css_class("playing")

    def _on_position(self, _pb, position: float, duration: float) -> None:
        if not self._user_seeking:
            self._update_times(position, duration)
        self.transcript_panel.update_position(position)

    def _update_times(self, position: float, duration: float) -> None:
        upper = max(duration, position, 1.0)
        if abs(self.adjustment.get_upper() - upper) > 0.5:
            self.adjustment.set_upper(upper)
        self.adjustment.set_value(position)
        self.elapsed.set_text(format_clock(position))
        self.remaining.set_text(format_remaining(position, duration))

    # -- user interaction ------------------------------------------------------------

    def _on_change_value(self, _scale, _scroll, value: float) -> bool:
        self._user_seeking = True
        duration = self.playback.duration
        value = max(0.0, min(value, self.adjustment.get_upper()))
        self.elapsed.set_text(format_clock(value))
        self.remaining.set_text(format_remaining(value, duration))
        if self._seek_source:
            GLib.source_remove(self._seek_source)
        self._seek_source = GLib.timeout_add(150, self._commit_seek, value)
        return False

    def _commit_seek(self, value: float) -> bool:
        self._seek_source = 0
        self.playback.seek(value)
        if self._release_source:
            GLib.source_remove(self._release_source)
        self._release_source = GLib.timeout_add(450, self._release_seek)
        return GLib.SOURCE_REMOVE

    def _release_seek(self) -> bool:
        self._release_source = 0
        self._user_seeking = False
        return GLib.SOURCE_REMOVE

    def _on_volume_changed(self, scale: Gtk.Scale) -> None:
        value = scale.get_value()
        if abs(value - self.playback.volume) > 0.001:
            self.playback.set_volume(value)
        self._update_volume_icon(value)

    def _on_volume_external(self, _pb, volume: float) -> None:
        if abs(self.volume_adjustment.get_value() - volume) > 0.001:
            self.volume_adjustment.set_value(volume)
        self._update_volume_icon(volume)

    def _on_mute_clicked(self, _button) -> None:
        if self.playback.volume > 0.01:
            self._pre_mute_volume = self.playback.volume
            self.playback.set_volume(0.0)
        else:
            self.playback.set_volume(self._pre_mute_volume if self._pre_mute_volume > 0.05 else 1.0)

    def _update_volume_icon(self, volume: float) -> None:
        icon = "audio-volume-muted-symbolic" if volume <= 0.001 else "audio-volume-low-symbolic"
        self.mute_button.set_icon_name(icon)

    def _on_toggle_saved(self, _button) -> None:
        current = self.playback.current
        if current is not None:
            self.activate_action("app.toggle-saved", GLib.Variant("s", current.id))

    def _build_episode_menu(self, button: Gtk.MenuButton) -> None:
        app = get_app()
        current = self.playback.current
        if app is None or current is None:
            return
        fresh = app.db.get_episode(current.id) or current
        menu = episode_menu(fresh, in_queue=app.db.in_queue(fresh.id),
                            downloading=app.downloads.is_active(fresh.id),
                            show_podcast=True)
        button.set_menu_model(menu)

    # -- GtkWidget vfuncs ------------------------------------------------------------

    def do_measure(self, orientation: Gtk.Orientation, for_size: int):
        if orientation == Gtk.Orientation.VERTICAL:
            min_s, nat_s, _mb, _nb = self._root_box.measure(orientation, -1)
            # Keep minimum height modest so small windows (360×480) still fit, while
            # requesting a tall natural height so Adw.BottomSheet fills the window.
            return min(min_s, 320), max(nat_s, 4000), -1, -1
        min_s, nat_s, _mb, _nb = self._root_box.measure(orientation, -1)
        return min_s, nat_s, -1, -1

    def do_size_allocate(self, width: int, height: int, baseline: int) -> None:
        self._root_box.allocate(width, height, baseline, None)

    def do_snapshot(self, snapshot: Gtk.Snapshot) -> None:
        width, height = self.get_width(), self.get_height()
        if width > 0 and height > 0:
            rect = Graphene.Rect().init(0, 0, width, height)
            dark = Adw.StyleManager.get_default().get_dark()
            base = (0.11, 0.11, 0.13) if dark else (0.96, 0.96, 0.97)
            snapshot.append_color(_rgba(base, 1.0), rect)
            if self._rgb is not None:
                top = Gsk.ColorStop()
                top.offset = 0.0
                top.color = _rgba(self._rgb, 0.46 if dark else 0.28)
                mid = Gsk.ColorStop()
                mid.offset = 0.55
                mid.color = _rgba(self._rgb, 0.18 if dark else 0.10)
                bottom = Gsk.ColorStop()
                bottom.offset = 1.0
                bottom.color = _rgba(self._rgb, 0.04 if dark else 0.02)
                snapshot.append_linear_gradient(rect, Graphene.Point().init(0, 0),
                                                Graphene.Point().init(0, height),
                                                [top, mid, bottom])
        self.snapshot_child(self._root_box, snapshot)

    def do_dispose(self) -> None:
        if self._seek_source:
            GLib.source_remove(self._seek_source)
            self._seek_source = 0
        if self._release_source:
            GLib.source_remove(self._release_source)
            self._release_source = 0
        if self._root_box.get_parent() is self:
            self._root_box.unparent()
        super().do_dispose()
