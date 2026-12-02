"""PodFlow interface translations. Brazilian Portuguese is the source language."""

import json
import re

from gi.repository import GLib

from .config import PKG_DIR

LANGUAGE_SETTING = "interface_language"
LANGUAGES = ("system", "pt_BR", "en", "es")

_language = "pt_BR"
_messages: dict[str, str] = {}


def configure(language: str = "system") -> None:
    """Load the selected interface language before constructing the UI."""
    global _language, _messages
    if language not in LANGUAGES or language == "system":
        language = "pt_BR"
        for name in GLib.get_language_names():
            code = re.split(r"[_@.\-]", name, maxsplit=1)[0].lower()
            if code in ("pt", "en", "es"):
                language = "pt_BR" if code == "pt" else code
                break

    messages = {}
    if language != "pt_BR":
        catalog = PKG_DIR / "locale" / f"{language}.json"
        messages = json.loads(catalog.read_text(encoding="utf-8"))
    _language, _messages = language, messages


def current_language() -> str:
    return _language


def _(message: str) -> str:
    return _messages.get(message, message)


def N_(message: str) -> str:
    """Mark a constant for translation when it is displayed."""
    return message


def ngettext(singular: str, plural: str, count: int) -> str:
    return _(singular if count == 1 else plural)
