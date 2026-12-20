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
        d.body.get_last_child().get_last_child().emit("clicked")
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
