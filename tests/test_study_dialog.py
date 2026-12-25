"""Drive phrase study, notebook and export with a cached, offline explanation."""

import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import tests  # noqa: F401
from gi.repository import Adw

from src.core.database import Database
from src.core.review import ReviewDeck
from src.core.study_library import StudyLibrary, anki_tsv
from src.core.transcription import TranscriptionManager, make_study_note_id
from src.models import Episode, Podcast, StudyNote, TranscriptSegment
from src.ui.components.transcript_panel import TranscriptPanel
from tests.helpers import run_until


@unittest.skipUnless(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"), "requires GTK")
class StudyDialogTests(unittest.TestCase):
    def setUp(self):
        Adw.init()
        self.db = Database(":memory:", seed=False)
        self.addCleanup(self.db.close)
        ep = Episode("ep", "show", "Everyday English")
        self.db.upsert_podcast(Podcast("show", "Test"))
        self.db.upsert_episodes("show", [ep])
        self.segment = TranscriptSegment(12.5, 16.3, "Let's get together & catch up.", source="rss")
        self.db.save_transcript_segments("ep", [self.segment])
        self.note = StudyNote(make_study_note_id("ep", self.segment.text), "ep", self.segment.text,
                              12.5, 16.3, "Vamos nos reunir e colocar o papo em dia.",
                              "Um convite.\n\n• get together — reunir-se\n• catch up — conversar "
                              "(entre amigos)\n\nTip: Conversa informal.")
        self.db.save_study_note(self.note)
        self.pb = Mock(is_playing=False, current=ep, position=13.5)
        self.ai = Mock(configured=False, bilingual_default=False)
        self.manager = TranscriptionManager(self.db, self.ai, self.pb)
        self.addCleanup(self.manager.shutdown)
        app = SimpleNamespace(db=self.db, playback=self.pb, ai=self.ai, transcription=self.manager)
        with patch("src.ui.components.transcript_panel.get_app", return_value=app):
            self.panel = TranscriptPanel()
        self.panel.set_episode(ep)
        self.win = Adw.Window(content=self.panel, default_width=900, default_height=780)
        self.addCleanup(self.win.destroy)
        self.win.present()
        self.assertTrue(run_until(self.panel.get_mapped))

    def open(self):
        self.panel._rows[0].study_btn.emit("clicked")
        d = self.win.get_visible_dialog()
        self.assertTrue(run_until(lambda: d.scroll.get_width() > 0))
        return d

    def test_choose_cards_add_more_and_preserve_review_history(self):
        d = self.open()
        self.assertGreater(d.scroll.get_width(), 500)
        self.assertEqual(d.translation.get_text(), self.note.translation)
        phrase, first, second = [check for check, _ in d.choices]
        first.set_active(False)
        second.set_active(False)
        self.assertFalse(d.save.get_sensitive())
        phrase.set_active(True)
        d.save.emit("clicked")
        self.assertFalse(d.save.get_sensitive())
        self.assertEqual(self.db.study_card_fronts(self.note.id), {self.note.text})
        deck = ReviewDeck(self.db)
        card = deck.next_card()
        self.assertTrue(deck.rate(card, 3))
        second.set_active(True)
        d.save.emit("clicked")
        library = StudyLibrary(self.db)
        cards = library.cards()
        self.assertEqual([(c.front, c.reps) for c in cards], [(self.note.text, 1), ("catch up", 0)])
        self.assertIn("conversar", anki_tsv(cards))
        self.assertNotIn("reunir-se", anki_tsv(cards))
        self.assertEqual(len(self.db.list_saved_study_notes()), 1)
        d.remove_note.emit("clicked")
        self.assertFalse(library.cards())
        d.save.emit("clicked")
        self.assertEqual(library.cards(), cards)
        self.ai.get_api_key.assert_not_called()

    def test_short_preview_and_narrow_layout(self):
        self.note.explanation = "Contexto extenso para leitura. " * 40 + self.note.explanation
        self.db.save_study_note(self.note)
        self.win.set_default_size(360, 500)
        d = self.open()
        self.assertTrue(run_until(lambda: 0 < d.scroll.get_width() <= 360))
        self.assertTrue(run_until(d.save.get_mapped))
        self.assertTrue(run_until(lambda: d.scroll.get_vadjustment().get_upper()
                                  > d.scroll.get_height()))
        d.listen.emit("clicked")
        self.pb.seek.assert_called_once_with(12.5)
        self.pb.play.assert_called_once()
        d._position(self.pb, 16.3, 100)
        self.pb.pause.assert_called_once()
        d.close()
        self.assertTrue(run_until(lambda: d.closed))
        self.assertEqual(self.pb.disconnect.call_count, 3)

    def test_retry_and_ignore_result_after_closing(self):
        with patch.object(self.manager, "study_segment") as request:
            d = self.open()
            self.assertFalse(d.footer.get_visible())
            request.call_args.kwargs["on_error"](TimeoutError("<timeout>"))
            self.assertFalse(d.copy.get_sensitive())
            d.details.get_last_child().emit("clicked")
            self.assertEqual(request.call_count, 2)
            d.close()
            self.assertTrue(run_until(lambda: d.closed))
            request.call_args.kwargs["on_done"](self.note)
            self.assertIsNone(d.note)
