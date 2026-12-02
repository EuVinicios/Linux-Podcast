import ast
import json
import unittest
from datetime import datetime
from string import Formatter
from unittest.mock import patch

from src import config, i18n
from src.api import genres
from src.utils import time_format


class TranslationTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(i18n.configure, "pt_BR")

    def test_interface_catalogs_cover_marked_messages_and_keep_placeholders(self):
        messages = set()
        for source in config.PKG_DIR.rglob("*.py"):
            for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
                if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
                    continue
                if node.func.id not in ("_", "N_", "ngettext"):
                    continue
                count = 2 if node.func.id == "ngettext" else 1
                messages.update(arg.value for arg in node.args[:count]
                                if isinstance(arg, ast.Constant) and isinstance(arg.value, str))

        formatter = Formatter()

        def fields(message):
            return sorted((field, spec, conversion)
                          for _, field, spec, conversion in formatter.parse(message)
                          if field is not None)

        for language in ("en", "es"):
            with self.subTest(language=language):
                path = config.PKG_DIR / "locale" / f"{language}.json"
                translations = json.loads(path.read_text(encoding="utf-8"))
                self.assertEqual(messages, translations.keys())
                for message, translation in translations.items():
                    self.assertTrue(translation)
                    self.assertEqual(fields(message), fields(translation), message)

    def test_detects_supported_system_locale_and_honors_override(self):
        with patch.object(i18n.GLib, "get_language_names", return_value=["fr", "es_MX", "C"]):
            i18n.configure("system")
            self.assertEqual(i18n._("Preferências"), "Preferencias")
            i18n.configure("en")
            self.assertEqual(i18n._("Preferências"), "Preferences")
        with patch.object(i18n.GLib, "get_language_names", return_value=["fr", "C"]):
            i18n.configure("system")
            self.assertEqual(i18n._("Preferências"), "Preferências")

    def test_dates_and_catalog_genres_follow_interface_language(self):
        timestamp = datetime(2026, 12, 2).timestamp()
        i18n.configure("en")
        self.assertEqual(time_format.format_long_date(timestamp), "Dec 2, 2026")
        self.assertEqual(time_format.format_speed(1.25), "1.25×")
        self.assertEqual(genres.display_genre(1303, "Comédia"), "Comedy")
        i18n.configure("es")
        self.assertEqual(time_format.format_long_date(timestamp), "2 de dic. de 2026")
        self.assertEqual(time_format.format_time_left(0, 60), "Queda 1 min")
        self.assertEqual(time_format.format_speed(1.25), "1,25×")
        self.assertEqual(genres.display_genre(1303, "Comédia"), "Comedia")
        self.assertEqual(genres.display_genre(None, "Custom RSS category"), "Custom RSS category")
