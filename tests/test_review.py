import os
import sqlite3
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import tests  # noqa: F401
from src.api.openrouter import PhraseStudy, StudyVocabItem
from src.core.database import Database
from src.core.review import ReviewDeck
from src.models import Episode, Podcast, StudyNote


def populate(db):
    db.upsert_podcast(Podcast(id="p", title="Podcast"))
    db.upsert_episodes("p", [Episode(id="ep", podcast_id="p", title="Episode")])


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.db = Database(":memory:", seed=False)
        self.addCleanup(self.db.close)
        populate(self.db)
        self.deck = ReviewDeck(self.db)
        clock = patch("src.core.review._now", return_value=int(datetime(2025, 4, 1, 12).timestamp()))
        self.now = clock.start()
        self.addCleanup(clock.stop)

    def save(self, key="a", **kwargs):
        kwargs.setdefault("translation", f"Tradução {key}")
        note = StudyNote(key, "ep", f"Phrase {key}", saved=True, **kwargs)
        self.db.save_study_note(note)
        return note

    def test_saved_vocabulary_from_markdown_prefers_expressions(self):
        study = PhraseStudy("Tradução", "Resumo", [
            StudyVocabItem("first", "primeiro"),
            StudyVocabItem("take off", "decolar", "em um avião"),
            StudyVocabItem("Take  Off", "duplicado"),
            StudyVocabItem("give up", "desistir"),
            StudyVocabItem("last", "último"),
        ], "Gramática")
        note = self.save(explanation=study.to_markdown())
        self.db.save_study_note(note)
        self.assertEqual(self.deck.summary().total, 3)
        card = self.deck.next_card()
        self.assertEqual((card.front, card.back, card.tip), ("take off", "decolar", "em um avião"))
        self.assertFalse(card.ai)
        self.assertTrue(self.deck.rate(card, 3))
        self.assertEqual(self.deck.next_card().front, "give up")
        self.assertFalse(self.deck.pending_notes())
        self.assertEqual(self.deck.add_generated(note.id, [("late", "result", "")]), 0)
        self.assertEqual(self.deck.summary().total, 3)

    def test_phrase_fallback_without_vocabulary(self):
        self.save(explanation="Resumo")
        self.save("b", translation="", explanation="Explicação")
        self.save("c", translation="")
        card = self.deck.next_card()
        self.assertEqual((card.front, card.back, card.tip), ("Phrase a", "Tradução a", "Resumo"))
        self.deck.rate(card, 4)
        card = self.deck.next_card()
        self.assertEqual((card.front, card.back), ("Phrase b", "Explicação"))
        self.deck.rate(card, 4)
        card = self.deck.next_card()
        self.assertIn("…", card.front)
        self.assertEqual(card.back, "Phrase c")

    def test_generated_cards_replace_only_once_and_invalidate_old_question(self):
        note = self.save()
        old = self.deck.next_card()
        self.assertEqual(self.deck.add_generated(note.id, [("", "back", ""), ("a", " ", "")]), 0)
        self.assertEqual(self.deck.next_card().id, old.id)
        cards = [(" a ", "A", "tip"), ("A", "dup", ""), ("b", "B", ""),
                 ("c", "C", ""), ("d", "D", "")]
        self.assertEqual(self.deck.add_generated(note.id, cards), 3)
        self.assertEqual(self.deck.add_generated(note.id, cards), 0)
        self.assertFalse(self.deck.rate(old, 2))
        self.db.save_study_note(note)
        self.assertEqual(self.deck.summary().total, 3)
        self.assertFalse(self.deck.pending_notes())
        card = self.deck.next_card()
        self.assertTrue(card.ai)
        self.assertEqual((card.front, card.back, card.tip), ("a", "A", "tip"))

    def test_ai_batch_ignores_removed_notes(self):
        for key in range(8):
            self.save(str(key), created_at=100 + key)
        self.assertEqual(len(self.deck.pending_notes(100)), 5)
        self.assertEqual(self.deck.pending_notes(0), [])
        self.db.delete_study_note("7")
        self.assertEqual(self.deck.add_generated("7", [("a", "A", "")]), 0)
        self.assertEqual([note.id for note in self.deck.pending_notes(2)], ["6", "5"])

    def test_generated_cards_precede_other_new_cards_but_not_due_reviews(self):
        self.save("a")
        self.save("b")
        self.save("c")
        self.deck.rate(self.deck.next_card(), 1)
        self.deck.add_generated("c", [("generated", "answer", "")])
        self.assertEqual(self.deck.next_card().note.id, "c")
        self.now.return_value += 60
        self.assertEqual(self.deck.next_card().note.id, "a")

    def test_removing_note_hides_cards_and_restoring_resumes_progress(self):
        note = self.save()
        first = self.deck.next_card()
        self.assertTrue(self.deck.rate(first, 1))
        self.now.return_value += 60
        due = self.deck.next_card()
        self.db.delete_study_note(note.id)
        self.assertIsNone(self.deck.next_card())
        self.assertFalse(self.deck.rate(due, 3))
        summary = self.deck.summary()
        self.assertEqual((summary.total, summary.due, summary.next_due), (0, 0, 0))
        self.db.save_study_note(note)
        self.assertEqual(self.deck.next_card(), due)
        self.assertEqual(self.deck.summary().due, 1)
        self.db._exec("DELETE FROM episodes WHERE id = 'ep'")
        self.assertEqual(self.deck.summary().total, 0)
        self.assertEqual(self.db._one("SELECT count(*) FROM review_log")[0], 0)

    def test_ratings_follow_the_preview_and_lapses_relearn(self):
        self.save()
        for rating in (2, 3, 3, 3, 4, 1, 3):
            card = self.deck.next_card()
            intervals = self.deck.intervals(card)
            self.assertEqual(sorted(set(intervals)), list(intervals))
            delay = intervals[rating - 1]
            self.assertTrue(self.deck.rate(card, rating))
            self.assertIsNone(self.deck.next_card())
            self.assertEqual(self.deck.summary().next_due, self.now.return_value + delay)
            if rating == 1:
                self.assertLess(delay, 3600)
                self.assertEqual(self.deck.summary().lapses, 1)
                before_lapse = card.days
            self.now.return_value += delay
        recovered = self.deck.next_card()
        self.assertGreaterEqual(recovered.days, 1)
        self.assertLess(recovered.days, before_lapse)
        self.assertEqual(recovered.reps, 7)

    def test_rate_once_and_roll_back_if_logging_fails(self):
        self.save()
        card = self.deck.next_card()
        for rating in (0, 5, 2.5, True):
            self.assertFalse(self.deck.rate(card, rating))
        self.db._exec("""CREATE TRIGGER fail BEFORE INSERT ON review_log
                         BEGIN SELECT raise(ABORT, 'test'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.deck.rate(card, 3)
        self.assertEqual(self.deck.next_card(), card)
        self.db._exec("DROP TRIGGER fail")
        self.assertTrue(self.deck.rate(card, 1))
        self.assertFalse(self.deck.rate(card, 1))
        self.now.return_value += 60
        self.assertFalse(self.deck.rate(card, 4))
        self.assertEqual(self.deck.summary().today, 1)

    def test_due_first_and_daily_quota_applies_only_to_new_cards(self):
        self.save()
        self.save("b")
        self.assertEqual(self.deck.summary().limit, 5)
        self.deck.set_limit(99)
        self.assertEqual(self.deck.summary().limit, 30)
        card = self.deck.next_card()
        self.deck.rate(card, 1)
        waiting = self.deck.next_card()
        self.assertNotEqual(waiting.id, card.id)
        self.now.return_value += 60
        self.assertEqual(self.deck.next_card().id, card.id)
        self.deck.set_limit(0)
        self.assertFalse(self.deck.rate(waiting, 4))
        summary = self.deck.summary()
        self.assertEqual((summary.limit, summary.due, summary.new, summary.unseen), (1, 1, 0, 1))
        self.assertTrue(self.deck.rate(self.deck.next_card(), 4))
        self.assertIsNone(self.deck.next_card())
        self.assertEqual(self.deck.summary().today, 2)
        self.deck.set_limit(2)
        self.assertEqual(self.deck.next_card(), waiting)

    def test_day_resets_at_local_midnight_even_on_dst_transition(self):
        self.save()
        self.save("b")
        self.deck.set_limit(1)
        try:
            with patch.dict(os.environ, TZ="EST5EDT,M3.2.0,M11.1.0"):
                time.tzset()
                self.now.return_value = int(datetime(2025, 3, 9).timestamp())
                self.deck.rate(self.deck.next_card(), 4)
                tomorrow = self.now.return_value + 23 * 3600
                self.assertEqual(self.deck.summary().next_due, tomorrow)
                self.now.return_value = tomorrow - 1
                self.assertIsNone(self.deck.next_card())
                self.now.return_value += 1
                summary = self.deck.summary()
                self.assertEqual((summary.today, summary.new, summary.due), (0, 1, 0))
        finally:
            time.tzset()

    def test_upgrade_v4_backfills_only_saved_notes_once_and_keeps_schedule(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "old.db"
            old = Database(path, seed=False)
            populate(old)
            old.save_study_note(StudyNote("a", "ep", "A", explanation="• here — aqui", saved=True))
            old.save_study_note(StudyNote("b", "ep", "B", translation="Be"))
            old._exec("DROP TABLE review_log")
            old._exec("DROP TABLE review_cards")
            old._exec("PRAGMA user_version = 4")
            old.close()

            db = Database(path, seed=False)
            deck = ReviewDeck(db)
            self.assertEqual(deck.summary().total, 1)
            self.assertEqual(deck.next_card().front, "here")
            deck.set_limit(2)
            self.assertTrue(deck.rate(deck.next_card(), 3))
            snapshot = deck.summary()
            db.close()

            with patch("src.core.review._local_cards") as backfill:
                db = Database(path, seed=False)
                backfill.assert_not_called()
            self.assertEqual(ReviewDeck(db).summary(), snapshot)
            # A user temporarily returning to 0.8 would save without making cards.
            db._exec("UPDATE study_notes SET saved = 1 WHERE id = 'b'")
            db.close()
            db = Database(path, seed=False)
            self.assertEqual(ReviewDeck(db).next_card().back, "Be")
            self.assertEqual(ReviewDeck(db).summary().total, 2)
            db.close()
