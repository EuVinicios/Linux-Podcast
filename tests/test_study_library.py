import os
import time
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

import tests  # noqa: F401
from src.core.database import Database
from src.core.review import ReviewDeck
from src.core.study_library import StudyLibrary, anki_tsv
from src.models import Episode, Podcast, StudyNote


class StudyLibraryTests(unittest.TestCase):
    def setUp(self):
        self.db = Database(":memory:", seed=False)
        self.addCleanup(self.db.close)
        for key, title in [("p", "Ciência"), ("q", "Artes")]:
            self.db.upsert_podcast(Podcast(key, title, feed_url="https://private/" + key))
            self.db.upsert_episodes(key, [Episode("ep-" + key, key, "Episódio " + key)])
        self.library = StudyLibrary(self.db)
        self.deck = ReviewDeck(self.db)
        clock = patch("src.core.review._now", return_value=1_750_000_000)
        self.now = clock.start()
        self.addCleanup(clock.stop)

    def save(self, key="a", podcast="p", text="Phrase", **kwargs):
        kwargs.setdefault("translation", "Tradução")
        kwargs.setdefault("saved", True)
        note = StudyNote(key, "ep-" + podcast, text, **kwargs)
        self.db.save_study_note(note)
        return note

    def test_unsaved_and_cached_notes_are_never_listed_or_exported(self):
        self.save(saved=False)
        self.save("b", text="Secret")
        self.db.delete_study_note("b")
        self.assertEqual(self.library.podcasts(), [])
        self.assertEqual(self.library.browse().total, 0)
        self.assertEqual(self.library.browse(cards=True).total, 0)
        self.assertEqual(self.library.cards(note_id="b"), [])
        self.save("c", "q")
        self.save("d", "q")
        self.assertEqual(self.library.podcasts(), [("q", "Artes")])
        self.assertNotIn("Secret", anki_tsv(self.library.cards()))

    def test_filter_across_notes_titles_and_cards_without_duplicates(self):
        note = self.save(text="Café in Straße", explanation="Oração", created_at=123)
        self.deck.add_generated(note.id, [("MÉTRO", "rápido", ""), ("metro rail", "trem", "")])
        self.save("b", "q", text="literal 100%_", translation="Pronto")
        self.assertEqual(self.library.podcasts(), [("q", "Artes"), ("p", "Ciência")])
        for query in ("  CAFE  ", "STRASSE", "traduc\u0327ao", "oracao", "ciencia",
                      "episodio P", "metro", "RAPIDO"):
            with self.subTest(query=query):
                page = self.library.browse(query=query)
                self.assertEqual(page.total, 1)
                entry, = page.items
                self.assertEqual(entry.note, note)
                self.assertEqual((entry.podcast_id, entry.podcast_title, entry.episode_title),
                                 ("p", "Ciência", "Episódio p"))
                self.assertEqual((entry.card, entry.due, entry.card_count), (None, 0, 2))
        self.assertEqual(self.library.browse(query="%_").items[0].note.id, "b")
        self.assertEqual(self.library.browse(query="' OR 1=1 --").total, 0)
        self.assertEqual(self.library.browse(query="metro", podcast_id="q").total, 0)
        self.assertEqual(self.library.browse(cards=True, query="epISODio P").total, 2)
        page = self.library.browse(cards=True, query="RAPIDO")
        self.assertEqual(page.total, 1)
        entry, = page.items
        self.assertEqual(entry.card_count, 2)
        self.assertEqual(entry.card.front, "MÉTRO")
        self.assertIs(entry.note, entry.card.note)
        self.assertEqual(self.library.cards(query="RAPIDO", podcast_id="p"), [entry.card])

    def test_paging_is_stable_beyond_100_and_only_materializes_the_page(self):
        for i in range(124):
            self.save(f"n{i:03}", created_at=1 + i // 2)
        expected = [f"n{i + j:03}" for i in range(122, -1, -2) for j in (0, 1)]
        statements = []
        self.db._conn.set_trace_callback(statements.append)
        self.addCleanup(self.db._conn.set_trace_callback, None)
        for cards in (False, True):
            statements.clear()
            with patch.object(self.db, "_study_note", wraps=self.db._study_note) as mapper:
                page = self.library.browse(cards=cards, offset=105, limit=8, query="PHRASE")
                self.assertEqual(page.total, 124)
                self.assertEqual([entry.note.id for entry in page.items], expected[105:113])
                self.assertEqual(mapper.call_count, 8)
                self.assertLessEqual(sum(sql.startswith("SELECT") for sql in statements), 2)
            end = self.library.browse(cards=cards, offset=124)
            self.assertEqual((end.total, end.items), (124, []))
            self.assertEqual(len(self.library.browse(cards=cards).items), 30)
        self.assertEqual([card.note.id for card in self.library.cards()], expected)

    def test_statuses_match_review_boundaries_and_do_not_consume_quota(self):
        self.save()
        self.deck.add_generated("a", [("one", "um", ""), ("two", "dois", ""), ("three", "três", "")])
        self.save("b", "q")
        first, second = self.library.cards(note_id="a")[:2]
        self.assertTrue(self.deck.rate(first, 1))
        self.assertTrue(self.deck.rate(second, 4))
        self.now.return_value += 60
        self.deck.set_limit(2)
        before = self.deck.summary()
        self.assertEqual((before.due, before.new, before.unseen), (1, 0, 2))
        for status, front in [("due", "one"), ("scheduled", "two"), ("new", "three")]:
            with self.subTest(status=status):
                page = self.library.browse(cards=True, podcast_id="p", status=status)
                self.assertEqual(page.total, 1)
                entry, = page.items
                self.assertEqual(entry.card_count, 3)
                self.assertEqual(entry.card.front, front)
                self.assertEqual(self.library.cards(status=status, note_id="a"), [entry.card])
                self.assertEqual(self.library.cards(status=status, note_id="a", podcast_id="q"), [])
        due, = self.library.browse(cards=True, status="due").items
        self.assertEqual(due.card, self.deck.next_card())
        self.assertEqual(due.due, self.now.return_value)
        self.assertEqual(len(self.library.cards(status="new")), 2)
        self.assertEqual(self.deck.summary(), before)

    def test_local_activity_counts_answers_and_streak_across_dst_and_midnight(self):
        self.save()
        card, = self.library.cards()
        self.assertEqual(self.library.activity().week, (0,) * 7)
        self.assertEqual(self.library.activity().streak, 0)
        try:
            with patch.dict(os.environ, TZ="EST5EDT,M3.2.0,M11.1.0"):
                time.tzset()
                today = datetime(2025, 3, 10)
                self.now.return_value = int(today.timestamp())
                for days in [12, *range(1, 10)]:
                    self.log(card.id, today - timedelta(days=days))
                self.log(card.id, today - timedelta(seconds=1))
                self.db.delete_study_note("a")
                activity = self.library.activity()
                self.assertEqual(activity.week, (1, 1, 1, 1, 1, 2, 0))
                self.assertEqual(activity.streak, 9)
                self.log(card.id, today)
                activity = self.library.activity()
                self.assertEqual(activity.week, (1, 1, 1, 1, 1, 2, 1))
                self.assertEqual(activity.streak, 10)
                self.now.return_value = int((today + timedelta(days=2)).timestamp())
                self.assertEqual(self.library.activity().streak, 0)
        finally:
            time.tzset()

    def log(self, card_id, when):
        self.db._exec("INSERT INTO review_log VALUES (?, ?, 1, 0)", (card_id, int(when.timestamp())))

    def test_anki_escapes_html_and_control_lines_and_omits_private_data(self):
        self.save("private-id", text="Say <hi> & 'bye'", start=12345, created_at=67891,
                  translation="private translation", explanation="private explanation")
        self.deck.add_generated("private-id", [("#term\t&\r\nnext", 'resposta "á" <b>',
                                                "[sound:local]\n#html:false<script>")])
        self.deck.rate(self.deck.next_card(), 4)
        data = anki_tsv(self.library.cards()).encode("utf-8").decode("utf-8")
        self.assertEqual(data.splitlines(), [
            "#separator:tab", "#html:true",
            "&#35;term &amp;<br>next\tresposta &quot;á&quot; &lt;b&gt;"
            "<br><br><i>&#91;sound:local]<br>#html:false&lt;script&gt;</i>"
            "<br><br>“Say &lt;hi&gt; &amp; &#x27;bye&#x27;”",
        ])
        self.assertTrue(data.endswith("\n"))

    def test_anki_does_not_repeat_phrase_as_context(self):
        self.save()
        self.assertEqual(anki_tsv(self.library.cards()).splitlines()[2:], ["Phrase\tTradução"])

    def test_practice_difficult_uses_latest_rating(self):
        self.save()
        self.assertEqual(self.library.cards(status="difficult"), [])
        self.deck.rate(self.deck.next_card(), 2)
        self.assertEqual(self.library.browse(cards=True, status="difficult").total, 1)
        self.now.return_value += 600
        self.deck.rate(self.deck.next_card(), 3)
        self.assertEqual(self.library.cards(status="difficult"), [])
