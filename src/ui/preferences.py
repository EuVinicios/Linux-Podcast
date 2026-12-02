"""Preferences dialog: appearance, storage and the sync account."""

from __future__ import annotations

from gi.repository import Adw, Gdk, Gio, Gtk

from ..i18n import LANGUAGE_SETTING, LANGUAGES, N_, _, ngettext
from ..utils.time_format import format_size
from .ai_page import AIPage
from .helpers import follow_style_preferences, get_app
from .sync_page import SyncPage

SCHEMES = (("system", N_("Seguir o sistema"), Adw.ColorScheme.DEFAULT),
           ("light", N_("Claro"), Adw.ColorScheme.FORCE_LIGHT),
           ("dark", N_("Escuro"), Adw.ColorScheme.FORCE_DARK))


# Same family as the app icon; white text on it passes WCAG AA (4.9:1). In light mode
# the accent is Apple Podcasts' own AccentColor (#7224D8, 7.1:1 with white text),
# read from the app's Assets.car; its dark variant (#9C5AF2) only reaches 4.1:1,
# so the dark style keeps the brand purple, which is nearly the same hue.
BRAND_ACCENT = "#9b3fe8"
BRAND_ACCENT_LIGHT = "#7224d8"
ACCENTS = (("brand", N_("Roxo do PodFlow")), ("system", N_("Cor de destaque do sistema")))
_accent_provider: Gtk.CssProvider | None = None


def apply_accent(value: str) -> None:
    """Paint Libadwaita's accent with the brand purple, or follow GNOME's setting."""
    global _accent_provider
    display = Gdk.Display.get_default()
    if display is None:
        return
    if _accent_provider is None:
        _accent_provider = follow_style_preferences(Gtk.CssProvider())
        # Ubuntu's Yaru-patched Libadwaita pins --accent-color to the system accent,
        # so derive it from the background again, as stock Adwaita does.
        _accent_provider.load_from_string(
            f":root {{ --accent-bg-color: {BRAND_ACCENT_LIGHT}; --accent-color: oklab(from "
            "var(--accent-bg-color) var(--standalone-color-oklab)); }\n"
            "@media (prefers-color-scheme: dark) {\n"
            f"  :root {{ --accent-bg-color: {BRAND_ACCENT}; }}\n"
            "}\n")
    Gtk.StyleContext.remove_provider_for_display(display, _accent_provider)
    if value != "system":
        Gtk.StyleContext.add_provider_for_display(display, _accent_provider,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)


def apply_color_scheme(value: str) -> None:
    for key, _label, scheme in SCHEMES:
        if key == value:
            Adw.StyleManager.get_default().set_color_scheme(scheme)
            return
    Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.DEFAULT)


class PreferencesDialog(Adw.PreferencesDialog):
    __gtype_name__ = "PodFlowPreferencesDialog"

    def __init__(self, page_name: str | None = None):
        super().__init__(title=_("Preferências"), search_enabled=False,
                         content_width=760, content_height=680)
        app = get_app()
        page = Adw.PreferencesPage(title=_("Geral"), name="general",
                                   icon_name="preferences-system-symbolic")
        self.add(page)

        language = Adw.PreferencesGroup(title=_("Idioma"))
        page.add(language)
        language_row = Adw.ComboRow(
            title=_("Idioma da interface"),
            subtitle=_("Feche e reabra o PodFlow para aplicar a mudança"),
            model=Gtk.StringList.new([_("Seguir o sistema"), "Português (Brasil)",
                                      "English", "Español"]))
        selected_language = app.db.get_setting(LANGUAGE_SETTING, "system")
        language_row.set_selected(LANGUAGES.index(selected_language)
                                  if selected_language in LANGUAGES else 0)
        language_row.connect("notify::selected", self._on_language)
        language.add(language_row)

        appearance = Adw.PreferencesGroup(title=_("Aparência"))
        page.add(appearance)
        theme = Adw.ComboRow(title=_("Tema"),
                             subtitle=_("O PodFlow acompanha o modo claro/escuro do GNOME"),
                             model=Gtk.StringList.new([_(label) for _k, label, _s in SCHEMES]))
        current = app.db.get_setting("color_scheme", "system")
        keys = [key for key, _label, _scheme in SCHEMES]
        theme.set_selected(keys.index(current) if current in keys else 0)
        theme.connect("notify::selected", self._on_theme, keys)
        appearance.add(theme)

        accent = Adw.ComboRow(title=_("Cor de destaque"),
                              model=Gtk.StringList.new([_(label) for _k, label in ACCENTS]))
        current_accent = app.db.get_setting("accent", "brand")
        accent_keys = [key for key, _label in ACCENTS]
        accent.set_selected(accent_keys.index(current_accent)
                            if current_accent in accent_keys else 0)
        accent.connect("notify::selected", self._on_accent, accent_keys)
        appearance.add(accent)

        storage = Adw.PreferencesGroup(title=_("Armazenamento"))
        page.add(storage)
        self.cache_row = Adw.ActionRow(title=_("Cache de capas"))
        clear_cache = Gtk.Button(label=_("Limpar"), valign=Gtk.Align.CENTER)
        clear_cache.connect("clicked", self._on_clear_cache)
        self.cache_row.add_suffix(clear_cache)
        storage.add(self.cache_row)

        self.downloads_row = Adw.ActionRow(title=_("Episódios baixados"))
        open_folder = Gtk.Button(icon_name="folder-open-symbolic", valign=Gtk.Align.CENTER,
                                 tooltip_text=_("Abrir pasta"), css_classes=["flat"])
        open_folder.connect("clicked", self._on_open_folder)
        self.downloads_row.add_suffix(open_folder)
        storage.add(self.downloads_row)

        about = Adw.PreferencesGroup(title=_("Dados"),
                                     description=_("Rankings, buscas e capas vêm das APIs públicas "
                                                   "da Apple para o Brasil. Os episódios são "
                                                   "reproduzidos direto dos feeds dos produtores."))
        page.add(about)
        self.add(AIPage(self))
        self.add(SyncPage(self))
        if page_name:
            self.set_visible_page_name(page_name)
        self._update_sizes()

    def _on_language(self, row: Adw.ComboRow, _pspec) -> None:
        selected = row.get_selected()
        if selected < len(LANGUAGES):
            get_app().db.set_setting(LANGUAGE_SETTING, LANGUAGES[selected])

    def _on_theme(self, row: Adw.ComboRow, _pspec, keys: list[str]) -> None:
        value = keys[row.get_selected()]
        get_app().db.set_setting("color_scheme", value)
        apply_color_scheme(value)

    def _on_accent(self, row: Adw.ComboRow, _pspec, keys: list[str]) -> None:
        value = keys[row.get_selected()]
        get_app().db.set_setting("accent", value)
        apply_accent(value)

    def _update_sizes(self) -> None:
        app = get_app()
        self.cache_row.set_subtitle(format_size(app.images.disk_usage()) or _("Vazio"))
        downloads = app.db.list_downloaded()
        total = sum(e.download_size for e in downloads)
        count = len(downloads)
        text = ngettext("1 episódio", "{count} episódios", count).format(count=count)
        self.downloads_row.set_subtitle(f"{text} · {format_size(total)}" if total else _("Nenhum"))

    def _on_clear_cache(self, _button) -> None:
        get_app().images.clear()
        self._update_sizes()
        self.add_toast(Adw.Toast(title=_("Cache de capas limpo")))

    def _on_open_folder(self, _button) -> None:
        folder = Gio.File.new_for_path(str(get_app().downloads.directory))
        Gtk.FileLauncher.new(folder).launch(self.get_root(), None, None, None)
