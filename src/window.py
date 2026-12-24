"""Main window: sidebar + content navigation, queue drawer and player bar."""

from __future__ import annotations

import sys
from collections.abc import Callable

from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from .i18n import _
from .ui.components.now_playing import NowPlayingView
from .ui.components.player_bar import PlayerBar
from .ui.components.queue_drawer import QueueDrawer
from .ui.sidebar import SECTION_NAMES, NavigationSidebar, SidebarAccountButton
from .ui.views.charts_view import ChartsView
from .ui.views.explore_view import ExploreView
from .ui.views.library_views import (DownloadsView, FollowingView, HistoryView,
                                    LatestEpisodesView, SavedView)
from .ui.views.listen_now_view import ListenNowView
from .ui.views.podcast_detail import PodcastDetailPage
from .ui.views.search_view import SearchView


MACOS = sys.platform == "darwin"


def initial_size(width, height, monitor=None):
    """Window sizes are logical points, including on Retina displays."""
    if monitor is not None:
        bounds = monitor.get_geometry()
        width = min(width, bounds.width - 48)
        height = min(height, bounds.height - 96)
    return max(360, int(width)), max(480, int(height))


class PodFlowWindow(Adw.ApplicationWindow):
    __gtype_name__ = "PodFlowWindow"

    def __init__(self, app):
        super().__init__(application=app, title="PodFlow")
        self.app = app
        width, height = app.db.get_setting("window_size", [1280, 840])
        monitor = None
        if MACOS:
            self.add_css_class("macos")
            monitor = self.get_display().get_monitors().get_item(0)
        self.set_default_size(*initial_size(width, height, monitor))
        self.set_size_request(360, 480)
        if app.db.get_setting("window_maximized", False):
            self.maximize()
        self._pages: dict[str, Gtk.Widget] = {}
        self._compact = False
        self._sidebar_icon_only = app.db.get_setting("sidebar_icon_only", False)
        self._current_section = ""
        self._flashcards = None

        self._build()
        self._install_actions()
        self._install_breakpoints()

        key = Gtk.EventControllerKey()
        key.connect("key-pressed", self._on_key_pressed)
        self.add_controller(key)
        self.connect("close-request", self._on_close_request)

        app.playback.connect("episode-changed", lambda *_: self._sync_player_visibility())
        app.playback.connect("error", lambda _pb, message: self.show_toast(
            _("Não foi possível reproduzir: {error}").format(error=message)))
        app.library.connect("online-changed", lambda _l, online: self.banner.set_revealed(not online))
        app.db.connect("subscriptions-changed", lambda *_: self._update_badges())
        app.db.connect("episodes-changed", lambda *_: self._update_badges())
        self._update_badges()
        self._sync_player_visibility()

        last = app.db.get_setting("last_section", "listen-now")
        self.show_section(last if last in SECTION_NAMES and last != "search" else "listen-now")
        if self._sidebar_icon_only:
            self.set_sidebar_icon_only(True)

    # -- layout ----------------------------------------------------------------------

    def _build(self) -> None:
        self.toast_overlay = Adw.ToastOverlay()
        outer = Adw.ToolbarView()

        self.banner = Adw.Banner(title=_("Você está offline. Mostrando o conteúdo salvo."),
                                 revealed=not self.app.library.online)
        outer.add_top_bar(self.banner)

        self.sidebar = NavigationSidebar(self.show_section)
        sidebar_toolbar = Adw.ToolbarView()
        self.sidebar_header = Adw.HeaderBar()
        # On macOS the native traffic lights take up the leading 79 points.
        # Keep both actions together opposite them and avoid WindowTitle's
        # internal margins, which would truncate the brand even at 1152 pt.
        self.sidebar_title = (Gtk.Label(label="PodFlow", css_classes=["podflow-brand"])
                              if MACOS else Adw.WindowTitle(title="PodFlow"))
        self.sidebar_header.set_title_widget(self.sidebar_title)

        self.toggle_sidebar_btn = Gtk.Button(icon_name="sidebar-show-symbolic",
                                             tooltip_text=_("Ocultar menu lateral (Ctrl+B)"),
                                             css_classes=["flat"],
                                             action_name="win.toggle-sidebar")
        if not MACOS:
            self.sidebar_header.pack_start(self.toggle_sidebar_btn)

        self.sidebar_menu_btn = Gtk.MenuButton(icon_name="open-menu-symbolic", primary=True,
                                               tooltip_text=_("Menu principal"))
        self.sidebar_menu_btn.set_menu_model(self._primary_menu())
        self.sidebar_header.pack_end(self.sidebar_menu_btn)
        if MACOS:
            self.sidebar_header.pack_end(self.toggle_sidebar_btn)
        sidebar_toolbar.add_top_bar(self.sidebar_header)
        if MACOS:
            self.rail_expand = Gtk.Button(icon_name="sidebar-show-symbolic",
                                          tooltip_text=_("Mostrar menu lateral (Ctrl+B)").replace("Ctrl+", "⌘"),
                                          css_classes=["flat"], halign=Gtk.Align.CENTER,
                                          action_name="win.toggle-sidebar", visible=False)
            sidebar_toolbar.add_top_bar(self.rail_expand)

        self.sidebar_bottom_menu = Gtk.MenuButton(icon_name="open-menu-symbolic",
                                                  tooltip_text=_("Menu principal"),
                                                  css_classes=["flat"], halign=Gtk.Align.CENTER,
                                                  visible=False)
        self.sidebar_bottom_menu.set_menu_model(self._primary_menu())
        # Like Apple's sidebar, the account sits at the foot of the navigation.
        self.account_button = SidebarAccountButton(self.app.sync)
        bottom_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4,
                             css_classes=["sidebar-footer"])
        bottom_box.append(self.sidebar_bottom_menu)
        bottom_box.append(self.account_button)
        sidebar_toolbar.add_bottom_bar(bottom_box)

        if MACOS:
            height_bin = Adw.BreakpointBin(child=self.sidebar.widget, width_request=56, height_request=96)
            short = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-height: 570px"))
            short.connect("apply", lambda *_: self.sidebar.widget.add_css_class("short-sidebar"))
            short.connect("unapply", lambda *_: self.sidebar.widget.remove_css_class("short-sidebar"))
            height_bin.add_breakpoint(short)
            sidebar_toolbar.set_content(height_bin)
        else:
            sidebar_toolbar.set_content(self.sidebar.widget)
        sidebar_page = Adw.NavigationPage(title="PodFlow", tag="sidebar", child=sidebar_toolbar)

        self.content_nav = Adw.NavigationView()
        content_page = Adw.NavigationPage(title=_("Conteúdo"), tag="content", child=self.content_nav)

        self.split = Adw.NavigationSplitView(min_sidebar_width=220, max_sidebar_width=280,
                                             sidebar_width_fraction=0.22)
        if MACOS:
            self.split.set_sidebar_width_unit(Adw.LengthUnit.PX)
            self.split.set_min_sidebar_width(260)
            self.split.set_max_sidebar_width(288)
            self.toggle_sidebar_btn.set_tooltip_text(_("Ocultar menu lateral (Ctrl+B)").replace("Ctrl+", "⌘"))
        self.split.set_sidebar(sidebar_page)
        self.split.set_content(content_page)

        self.queue_drawer = QueueDrawer()
        self.queue_split = Adw.OverlaySplitView(sidebar_position=Gtk.PackType.END,
                                                show_sidebar=False, min_sidebar_width=300,
                                                max_sidebar_width=380)
        self.queue_split.set_content(self.split)
        self.queue_split.set_sidebar(self.queue_drawer)
        outer.set_content(self.queue_split)

        self.player_bar = PlayerBar()
        self.player_revealer = Gtk.Revealer(child=self.player_bar,
                                             transition_type=Gtk.RevealerTransitionType.SLIDE_UP)
        outer.add_bottom_bar(self.player_revealer)

        self.now_playing = NowPlayingView()
        self.now_playing_sheet = Adw.BottomSheet(
            content=outer,
            sheet=self.now_playing,
            full_width=True,
            show_drag_handle=True,
            can_open=False,
        )
        self.now_playing_sheet.connect("notify::open", self._on_sheet_open_changed)
        self.toast_overlay.set_child(self.now_playing_sheet)
        self.set_content(self.toast_overlay)

    def _primary_menu(self) -> Gio.Menu:
        menu = Gio.Menu()
        library = Gio.Menu()
        library.append(_("Atualizar biblioteca"), "app.refresh")
        library.append(_("Adicionar feed RSS…"), "app.add-feed")
        library.append(_("Treinar com flashcards"), "win.flashcards")
        menu.append_section(None, library)
        view = Gio.Menu()
        view.append(_("Mostrar menu lateral") if self._sidebar_icon_only else _("Ocultar menu lateral"),
                    "win.toggle-sidebar")
        menu.append_section(None, view)
        sync = Gio.Menu()
        sync_now = Gio.MenuItem.new(_("Sincronizar agora"), "app.sync")
        sync_now.set_attribute_value("hidden-when", GLib.Variant("s", "action-disabled"))
        sync.append_item(sync_now)
        sync.append(_("Conta e sincronização…"), "app.account")
        menu.append_section(None, sync)
        general = Gio.Menu()
        general.append(_("Preferências"), "app.preferences")
        general.append(_("Atalhos de teclado"), "app.shortcuts")
        general.append(_("Guia de uso"), "app.user-guide")
        general.append(_("Sobre o PodFlow"), "app.about")
        menu.append_section(None, general)
        return menu

    def _install_breakpoints(self) -> None:
        # macOS maps sp to a fraction of a point. The player, artwork and
        # native controls are measured in logical pixels, so use those here.
        medium = Adw.Breakpoint.new(Adw.BreakpointCondition.parse(
            "max-width: 920px" if MACOS else "max-width: 860sp"))
        medium.add_setter(self.split, "collapsed", True)
        medium.add_setter(self.queue_split, "collapsed", True)
        medium.add_setter(self.player_bar, "condensed", True)
        narrow = Adw.Breakpoint.new(Adw.BreakpointCondition.parse(
            "max-width: 660px" if MACOS else "max-width: 600sp"))
        narrow.add_setter(self.split, "collapsed", True)
        narrow.add_setter(self.queue_split, "collapsed", True)
        narrow.add_setter(self.player_bar, "compact", True)
        narrow.connect("apply", lambda *_: self._set_compact(True))
        narrow.connect("unapply", lambda *_: self._set_compact(False))
        self.split.connect("notify::collapsed", lambda *_: self._layout_sidebar())
        if MACOS:
            self.split.connect("notify::collapsed",
                               lambda *_: self.now_playing.set_compact(self.split.get_collapsed()))
        self.add_breakpoint(medium)
        self.add_breakpoint(narrow)

    def _set_compact(self, compact: bool) -> None:
        self._compact = compact
        self.now_playing.set_compact(compact or (MACOS and self.split.get_collapsed()))
        if compact:
            self.add_css_class("compact")
        else:
            self.remove_css_class("compact")
        for page in self._pages.values():
            page.set_compact(compact)
        for page in self.content_nav.get_navigation_stack():
            if hasattr(page, "set_compact") and page not in self._pages.values():
                page.set_compact(compact)

    # -- actions ---------------------------------------------------------------------

    def _install_actions(self) -> None:
        def add(name: str, callback, parameter: str | None = None) -> None:
            action = Gio.SimpleAction.new(name, GLib.VariantType.new(parameter) if parameter else None)
            action.connect("activate", callback)
            self.add_action(action)

        add("show-section", lambda _a, v: self.show_section(v.get_string()), "s")
        add("show-chart-genre", lambda _a, v: self.show_chart_genre(v.get_int32()), "i")
        add("open-podcast", lambda _a, v: self.open_podcast(v.get_string()), "s")
        add("mark-podcast-seen", lambda _a, v: self._mark_podcast_seen(v.get_string()), "s")
        add("play-podcast-latest", lambda _a, v: self._play_podcast_latest(v.get_string()), "s")
        add("unfollow-podcast", lambda _a, v: self._confirm_unfollow(v.get_string()), "s")
        add("open-current-podcast", lambda *_: self._open_current_podcast())
        add("open-now-playing", lambda *_: self.open_now_playing())
        add("close-now-playing", lambda *_: self.close_now_playing())
        add("toggle-now-playing", lambda *_: self.toggle_now_playing())
        add("flashcards", lambda *_: self._show_flashcards())
        add("search", lambda *_: self._focus_search())
        add("refresh", lambda *_: self._refresh_visible())
        add("toggle-sidebar", lambda *_: self.toggle_sidebar())
        self.add_action(Gio.PropertyAction.new("toggle-queue", self.queue_split, "show-sidebar"))

    @property
    def flashcards(self):
        from .ui.flashcards import FlashcardsDialog

        if self._flashcards is None:
            self._flashcards = FlashcardsDialog(self.app)
        return self._flashcards

    def _show_flashcards(self) -> None:
        if self.get_visible_dialog() is None:
            self.flashcards.present(self)

    def toggle_sidebar(self) -> None:
        if self.split.get_collapsed():
            self.split.set_show_content(not self.split.get_show_content())
            return
        self.set_sidebar_icon_only(not self._sidebar_icon_only)

    def set_sidebar_icon_only(self, icon_only: bool) -> None:
        self._sidebar_icon_only = icon_only
        self._layout_sidebar()
        self.app.db.set_setting("sidebar_icon_only", icon_only)

    def _layout_sidebar(self) -> None:
        # When navigation occupies the entire window it must always have labels.
        icon_only = self._sidebar_icon_only and not self.split.get_collapsed()
        if MACOS:
            self.rail_expand.set_visible(icon_only)
            self.toggle_sidebar_btn.set_visible(not icon_only)
        self.sidebar.set_collapsed(icon_only)
        self.account_button.set_compact(icon_only)
        if icon_only:
            self.split.set_min_sidebar_width(96 if MACOS else 56)
            self.split.set_max_sidebar_width(96 if MACOS else 56)
            self.split.set_sidebar_width_fraction(0.0)
            self.sidebar_title.set_visible(False)
            self.sidebar_menu_btn.set_visible(False)
            self.sidebar_bottom_menu.set_visible(True)
            self.toggle_sidebar_btn.set_tooltip_text(_("Mostrar menu lateral (Ctrl+B)"))
        else:
            self.split.set_min_sidebar_width(260 if MACOS else 220)
            self.split.set_max_sidebar_width(288 if MACOS else 280)
            self.split.set_sidebar_width_fraction(0.22)
            self.sidebar_title.set_visible(True)
            self.sidebar_menu_btn.set_visible(True)
            self.sidebar_bottom_menu.set_visible(False)
            self.toggle_sidebar_btn.set_tooltip_text(_("Ocultar menu lateral (Ctrl+B)"))
        self.sidebar_menu_btn.set_menu_model(self._primary_menu())
        self.sidebar_bottom_menu.set_menu_model(self._primary_menu())
        if MACOS:
            self.toggle_sidebar_btn.set_tooltip_text(
                self.toggle_sidebar_btn.get_tooltip_text().replace("Ctrl+", "⌘"))

    def _on_key_pressed(self, _controller, keyval, _keycode, state) -> bool:
        if self.get_visible_dialog() is not None:
            return False
        if keyval != Gdk.KEY_space or state & (Gdk.ModifierType.CONTROL_MASK |
                                               Gdk.ModifierType.ALT_MASK):
            return False
        focus = self.get_focus()
        if isinstance(focus, (Gtk.Editable, Gtk.Text)):
            return False
        if self.app.playback.current is None:
            return False
        self.app.playback.toggle()
        return True

    def _on_close_request(self, *_args) -> bool:
        db = self.app.db
        if not self.is_maximized():
            width, height = self.get_default_size()
            db.set_setting("window_size", [width, height])
        db.set_setting("window_maximized", self.is_maximized())
        db.set_setting("now_playing_open", self.now_playing_sheet.get_open())
        if self.app.playback is not None:
            self.app.playback._save_progress(final=True)
        return False

    # -- navigation ------------------------------------------------------------------

    def _page(self, name: str) -> Gtk.Widget:
        page = self._pages.get(name)
        if page is None:
            factories = {
                "listen-now": ListenNowView,
                "explore": ExploreView,
                "charts": ChartsView,
                "search": SearchView,
                "following": FollowingView,
                "saved": lambda: SavedView(self.app),
                "downloads": lambda: DownloadsView(self.app),
                "latest": lambda: LatestEpisodesView(self.app),
                "history": lambda: HistoryView(self.app),
                "english": self._english_view,
            }
            page = factories[name]()
            page.set_compact(self._compact)
            self._pages[name] = page
        return page

    def _english_view(self):
        from .ui.views.english_view import EnglishView

        return EnglishView(self.flashcards)

    def show_section(self, name: str) -> None:
        self.close_now_playing()
        if name not in SECTION_NAMES:
            name = "listen-now"
        page = self._page(name)
        stack = self.content_nav.get_navigation_stack()
        if self._current_section != name or stack.get_n_items() != 1:
            self.content_nav.replace([page])
        self._current_section = name
        self.sidebar.select(name)
        self.split.set_show_content(True)
        if name != "search":
            self.app.db.set_setting("last_section", name)

    def show_chart_genre(self, genre_id: int) -> None:
        self.show_section("charts")
        self._page("charts").select_genre(genre_id)

    def open_podcast(self, podcast_id: str) -> None:
        self.close_now_playing()
        if self.app.db.get_podcast(podcast_id) is None:
            return
        visible = self.content_nav.get_visible_page()
        if isinstance(visible, PodcastDetailPage) and visible.podcast_id == podcast_id:
            return
        page = PodcastDetailPage(podcast_id)
        page.set_compact(self._compact)
        self.content_nav.push(page)
        self.split.set_show_content(True)

    def _open_current_podcast(self) -> None:
        self.close_now_playing()
        current = self.app.playback.current
        if current is not None:
            self.open_podcast(current.podcast_id)

    def _on_sheet_open_changed(self, sheet, _pspec) -> None:
        if not sheet.get_open():
            self.now_playing.reading_button.set_active(False)

    def open_now_playing(self) -> None:
        if self.app.playback.current is not None:
            self.now_playing_sheet.set_open(True)

    def close_now_playing(self) -> None:
        if self.now_playing_sheet.get_open():
            self.now_playing_sheet.set_open(False)

    def toggle_now_playing(self) -> None:
        if self.now_playing_sheet.get_open():
            self.close_now_playing()
        else:
            self.open_now_playing()

    # -- show card context menu ----------------------------------------------------------

    def _mark_podcast_seen(self, podcast_id: str) -> None:
        podcast = self.app.db.get_podcast(podcast_id)
        if podcast is None:
            return
        unplayed_ids = [r["id"] for r in self.app.db._query(
            "SELECT id FROM episodes WHERE podcast_id = ? AND played = 0", (podcast_id,))]
        prev_seen = podcast.last_seen_at
        self.app.db.mark_all_played(podcast_id)
        self.app.db.mark_podcast_seen(podcast_id)

        def undo() -> None:
            for eid in unplayed_ids:
                self.app.db.set_played(eid, False)
            if prev_seen is not None:
                self.app.db._exec("UPDATE podcasts SET last_seen_at = ? WHERE id = ?",
                                  (prev_seen, podcast_id))
            if len(unplayed_ids) <= 50:
                for eid in unplayed_ids:
                    self.app.db._emit("episode-changed", eid)
            self.app.db._emit("episodes-changed", podcast_id)
            self.app.db._emit("subscriptions-changed")

        if unplayed_ids:
            self.show_undo_toast(
                _("Episódios de “{title}” marcados como vistos").format(title=podcast.title),
                undo=undo)
        else:
            self.show_toast(
                _("Novidades de “{title}” marcadas como vistas").format(title=podcast.title))

    def _play_podcast_latest(self, podcast_id: str) -> None:
        episode = self.app.db.latest_episode(podcast_id)
        if episode is None:
            self.show_toast(_("Nenhum episódio disponível ainda"))
            return
        self.app.playback.play_episode(episode)

    def _confirm_unfollow(self, podcast_id: str) -> None:
        podcast = self.app.db.get_podcast(podcast_id)
        if podcast is None or not podcast.subscribed:
            return
        dialog = Adw.AlertDialog(
            heading=_("Deixar de seguir “{title}”?").format(title=podcast.title),
            body=_("Você pode seguir novamente a qualquer momento."))
        dialog.add_response("cancel", _("Cancelar"))
        dialog.add_response("unfollow", _("Deixar de seguir"))
        dialog.set_response_appearance("unfollow", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_close_response("cancel")
        dialog.connect("response", lambda _d, response: response == "unfollow"
                       and self._unfollow(podcast_id))
        dialog.present(self)

    def _unfollow(self, podcast_id: str) -> None:
        podcast = self.app.db.get_podcast(podcast_id)
        if podcast is None:
            return
        self.app.library.set_subscribed(podcast_id, False)
        self.show_toast(_("Você deixou de seguir {title}").format(title=podcast.title))

    def _focus_search(self) -> None:
        self.show_section("search")
        self._page("search").focus_entry()

    def _refresh_visible(self) -> None:
        visible = self.content_nav.get_visible_page()
        if hasattr(visible, "refresh"):
            visible.refresh(force=True)

    def _sync_player_visibility(self) -> None:
        has_episode = self.app.playback.current is not None
        self.player_revealer.set_reveal_child(has_episode)
        if not has_episode:
            self.close_now_playing()

    def _update_badges(self) -> None:
        total = sum(p.new_count for p in self.app.db.list_subscriptions())
        self.sidebar.set_badge("following", total)

    def show_toast(self, message: str, timeout: int = 3) -> None:
        self.toast_overlay.add_toast(Adw.Toast(title=GLib.markup_escape_text(message),
                                               timeout=timeout))

    def show_undo_toast(self, message: str, undo: Callable[[], None],
                        timeout: int = 6) -> None:
        """Toast with a “Desfazer” button, for reversible bulk actions."""
        toast = Adw.Toast(title=GLib.markup_escape_text(message), timeout=timeout)
        toast.set_button_label(_("Desfazer"))
        toast.connect("button-clicked", lambda _toast: undo())
        self.toast_overlay.add_toast(toast)
