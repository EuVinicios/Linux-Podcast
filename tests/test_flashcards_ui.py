"""Drive the real GTK study dialog without credentials, network, or audio."""

import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import tests  # noqa: F401
from src.core.database import Database
from src.models import Episode, Podcast, StudyNote
from tests.helpers import run_until


@unittest.skipUnless(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"), "requires GTK")
class FlashcardsUITests(unittest.TestCase):
    def setUp(self):
        from gi.repository import Adw
        from src.ui.flashcards import FlashcardsDialog

        Adw.init()
        self.db = Database(":memory:", seed=False)
        self.addCleanup(self.db.close)
        self.db.upsert_podcast(Podcast("p", "Test & Co."))
        self.db.upsert_episodes("p", [Episode("ep", "p", "Test")])
        self.app = SimpleNamespace(db=self.db, ai=SimpleNamespace(configured=True),
                                   transcription=Mock(), playback=Mock())
        self.dialog = FlashcardsDialog(self.app)
        self.addCleanup(self.dialog._closed)

    def save(self):
        note = StudyNote("n", "ep", "We <take off> & fly.", translation="Decolamos.", saved=True)
        self.db.save_study_note(note)

    def test_offline_reveal_grade_and_complete_without_playback(self):
        from gi.repository import Gdk, Gtk

        self.app.ai.configured = False
        d = self.dialog
        d._home()
        self.assertIsNone(d.card)
        self.save()
        d._home()
        row = d.body.get_first_child().get_next_sibling().get_first_child()
        spin = row.get_last_child()
        self.assertIsInstance(spin, Gtk.SpinButton)
        spin.set_value(2)
        self.assertEqual(d.deck.limit, 2)
        d.body.get_first_child().get_last_child().emit("clicked")
        self.assertFalse(d._answer.get_visible())
        d._key_pressed(None, Gdk.KEY_4, 0, 0)
        self.assertEqual(d.deck.summary().today, 0)
        self.assertTrue(d._key_pressed(None, Gdk.KEY_space, 0, 0))
        self.assertTrue(d._answer.get_visible())
        self.assertTrue(d._key_pressed(None, Gdk.KEY_3, 0, 0))
        self.assertIsNone(d.card)
        self.assertEqual(d.deck.summary().today, 1)
        self.assertIsNone(d.deck.next_card())
        self.assertFalse(self.app.playback.mock_calls)
        self.assertFalse(self.app.transcription.mock_calls)

    def test_explicit_generation_and_routine_are_separate_from_grading(self):
        self.save()
        d = self.dialog
        d._home()
        self.assertFalse(self.app.transcription.mock_calls)
        buttons = d.body.get_last_child().get_last_child()
        buttons.get_first_child().emit("clicked")
        self.assertTrue(d.routine.busy)
        call = self.app.transcription.generate_flashcards.call_args
        self.assertEqual(call.args[0][0].id, "n")
        call.kwargs["on_done"]({"n": [("take off", "decolar", "")]})
        self.assertTrue(d.deck.next_card().ai)
        d._home()
        d.body.get_last_child().get_last_child().get_last_child().emit("clicked")
        routine = self.app.transcription.suggest_routine.call_args
        self.assertTrue(all(type(v) is int for v in routine.args[0].values()))
        routine.kwargs["on_done"]((2, "Às 07:00, pratique por 10 minutos."))
        self.assertEqual(d.deck.limit, 5)
        d._home()
        plan = next(child for child in d.body.get_last_child() if child.has_css_class("review-plan"))
        plan.get_last_child().emit("clicked")
        self.assertEqual(d.deck.limit, 2)
        d._next()
        self.assertEqual(d.card.front, "take off")
        self.assertEqual(d.deck.summary().today, 0)

    def test_failed_generation_keeps_original_card(self):
        self.save()
        d = self.dialog
        before = d.deck.next_card()
        d.routine._generate(d.deck.pending_notes())
        self.app.transcription.generate_flashcards.call_args.kwargs["on_error"](TimeoutError())
        self.assertFalse(d.routine.busy)
        self.assertEqual(d.deck.next_card(), before)

    def test_sidebar_filters_free_practice_export_and_direct_review(self):
        from gi.repository import Adw, Gdk, Gio, Gtk
        from src.ui.views.english_view import EnglishView

        self.app._toast = Mock()
        self.app.ai.connect = Mock()
        self.save()
        self.db.upsert_podcast(Podcast("other", "Other"))
        self.db.upsert_episodes("other", [Episode("ep2", "other", "Other")])
        self.db.save_study_note(StudyNote("n2", "ep2", "Try again", translation="Tente de novo", saved=True))
        d = self.dialog
        window = Adw.Window(default_width=850, default_height=780)
        self.addCleanup(window.destroy)
        with patch("src.ui.views.base.get_app", return_value=self.app):
            view = EnglishView(d)
            window.set_content(view)
            window.present()
            self.assertTrue(run_until(lambda: view.results.get_row_at_index(1) is not None, 2))
            view.tabs.set_active_name("cards")
            view.search.set_text("decolamos")
            self.assertTrue(run_until(lambda: view.results.get_row_at_index(1) is None, 2))
            self.assertEqual(view.results.get_row_at_index(0).get_title(), "We <take off> & fly.")
            snapshot = d.deck.summary()
            view.practice.emit("clicked")
            self.assertTrue(run_until(lambda: d.card is not None, 2))
            self.assertEqual(d.card.note.id, "n")
            d._reveal()
            d._key_pressed(None, Gdk.KEY_4, 0, 0)
            d._advance(True)
            self.assertFalse(d._answer.get_visible())
            d._reveal()
            d._advance(False)
            self.assertTrue(run_until(lambda: not d.get_mapped(), 2))
            self.assertEqual(d.deck.summary(), snapshot)
            self.assertFalse(self.app.playback.mock_calls)

            with tempfile.TemporaryDirectory() as tmp, patch.object(Gtk, "FileDialog") as chooser:
                target = Path(tmp) / "export.tsv"
                dialog = chooser.return_value
                dialog.save_finish.return_value = Gio.File.new_for_path(str(target))
                dialog.save.side_effect = lambda parent, cancel, cb: cb(dialog, None)
                view.export.emit("clicked")
                self.assertTrue(run_until(target.exists, 3))
                self.assertIn("Decolamos.", target.read_text())
                self.assertNotIn("Try again", target.read_text())

            view.tabs.set_active_name("routine")
            spin = view.options.get_first_child().get_first_child().get_last_child()
            spin.set_value(1)
            self.assertEqual(d.deck.limit, 1)
            view.dashboard.get_first_child().get_last_child().emit("clicked")
            self.assertTrue(run_until(lambda: d.card is not None, 2))
            d._reveal()
            d._rate(4)
            self.assertTrue(run_until(lambda: not d.get_mapped(), 2))
            self.assertEqual(d.deck.summary().today, 1)
            self.assertEqual(view.library.activity().week[-1], 1)
            self.assertFalse(self.app.playback.mock_calls)
            self.assertFalse(self.app.transcription.mock_calls)

    def test_long_notebook_entries_expand_without_editing_or_regrading(self):
        from gi.repository import Adw, Pango
        from src.ui.views.english_view import EnglishView

        self.app.ai.connect = Mock()
        text = "Where did you meet your friends? " * 15
        translation = "Onde você encontrou seus amigos? " * 15
        self.db.save_study_note(StudyNote(
            "long", "ep", text, 530, 538, translation,
            "An example.\n\n• meet — encontrar (no passado: met)\n\nDica: Use did.", True))
        deck = self.dialog.deck
        self.assertTrue(deck.rate(deck.next_card(), 3))
        before = deck.summary()
        window = Adw.Window(default_width=380, default_height=720)
        self.addCleanup(window.destroy)
        with patch("src.ui.views.base.get_app", return_value=self.app):
            view = EnglishView(self.dialog)
            view.set_compact(True)
            window.set_content(view)
            window.present()
            self.assertTrue(run_until(lambda: view.results.get_row_at_index(0) is not None))
            row = view.results.get_row_at_index(0)
            self.assertTrue(run_until(lambda: row.get_width() > 0))
            self.assertLessEqual(row.get_width(), 380)
            self.assertEqual(row.original.get_lines(), 3)
            row.activate()
            self.assertTrue(row.get_expanded())
            self.assertEqual(row.original.get_ellipsize(), Pango.EllipsizeMode.NONE)
            self.assertEqual(row.get_title(), text)
            self.assertEqual(row.translation.get_text(), translation)
            self.assertEqual(row.head.get_first_child().get_child().get_label(), "8:50")
            view.rebuild()
            row = view.results.get_row_at_index(0)
            self.assertTrue(row.get_expanded())
            row.activate()
            self.assertFalse(row.get_expanded())
            view.tabs.set_active_name("cards")
            self.assertEqual(view.results.get_row_at_index(0).get_title(), "meet")
            self.assertEqual(deck.summary(), before)
            self.assertEqual(self.db.get_study_note("long").text, text)
            self.assertFalse(self.app.playback.mock_calls)

    def test_matching_limit_and_errors_are_visible_on_routine_tab(self):
        from gi.repository import Adw, Gtk
        from src.ui.views.english_view import EnglishView

        self.save()
        self.app.ai.connect = Mock()
        d = self.dialog
        window = Adw.Window(default_width=740, default_height=495)
        self.addCleanup(window.destroy)
        with patch("src.ui.views.base.get_app", return_value=self.app):
            view = EnglishView(d)
            window.set_content(view)
            window.present()
            self.assertTrue(run_until(lambda: view.results.get_row_at_index(0) is not None, 2))
            view.tabs.set_active_name("routine")

            def texts(widget):
                if isinstance(widget, Gtk.Label):
                    yield widget.get_text()
                for child in widget:
                    yield from texts(child)

            def suggest():
                view.options.get_last_child().get_last_child().get_last_child().emit("clicked")
                self.assertIn("Analisando suas revisões…", list(texts(view.options)))
                return self.app.transcription.suggest_routine.call_args.kwargs

            advice = "Às 18:00, estude por 10 minutos."
            suggest()["on_done"]((d.deck.limit, advice))
            self.assertIn(f"Seu limite já é de {d.deck.limit} por dia.", list(texts(view.options)))
            self.assertTrue(run_until(lambda: view.scroll.get_vadjustment().get_value() > 0, 2))
            suggest()["on_error"](TimeoutError())
            self.assertIn(advice, list(texts(view.options)))
            self.assertIn("O OpenRouter está ocupado. Tente novamente em instantes.", list(texts(view.options)))
            self.assertFalse(d.routine.busy)

    def test_word_slow_sentence_and_auto_voice_leave_reviews_unchanged(self):
        from gi.repository import Gdk

        self.save()
        self.db.set_setting("review_autoplay", True)
        d = self.dialog
        d.deck.add_generated("n", [("take off", "decolar", "")])
        with patch.object(d.voice, "speak") as speak:
            d._next()
            self.assertEqual(speak.call_args.args[:2], ("take off", False))
            d._key_pressed(None, Gdk.KEY_d, 0, 0)
            self.assertEqual(speak.call_args.args[:2], ("take off", True))
            d._slow.get_next_sibling().emit("clicked")
            self.assertEqual(speak.call_args.args[:2], ("We <take off> & fly.", False))
            self.assertFalse(d._answer.get_visible())
            self.assertEqual(d.deck.summary().today, 0)
