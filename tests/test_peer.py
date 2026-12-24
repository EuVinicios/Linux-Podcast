import json
import unittest

import tests  # noqa: F401
from src.core import peer, tailnet
from src.core.database import Database
from src.core.review import ReviewDeck
from src.models import Episode, Podcast, StudyNote, TranscriptSegment


class PeerTests(unittest.TestCase):
    def setUp(self):
        self.a = Database(":memory:", seed=False)
        self.b = Database(":memory:", seed=False)
        for db in (self.a, self.b):
            self.addCleanup(db.close)
            peer.pair(db._conn, "test")
        self.a.upsert_podcast(Podcast(id="p", title="Example"))
        self.a.upsert_episodes("p", [Episode(id="e", podcast_id="p", title="Sound")])

    def exchange(self):
        a, b = self.a._conn, self.b._conn
        packet = peer.export(a, a.execute("SELECT sent FROM peer_state").fetchone()[0])
        peer.apply(b, json.loads(json.dumps(packet)))
        result = peer.export(b, packet["since"])
        peer.apply(a, json.loads(json.dumps(result)), packet["end"])
        return packet, result

    def note(self):
        self.a.save_study_note(StudyNote(id="n", episode_id="e", start=0, end=1,
                                         text="hi", translation="oi", saved=True))

    def test_bidirectional_reviews_remap_and_replay(self):
        self.b._exec("INSERT INTO sqlite_sequence(name,seq) VALUES ('review_cards',101)")
        self.note()
        self.exchange()
        deck = ReviewDeck(self.b)
        card = deck.next_card()
        self.assertGreater(card.id, 100)
        self.assertTrue(deck.rate(card, 3))
        _, response = self.exchange()
        peer.apply(self.a._conn, response)
        self.assertEqual(ReviewDeck(self.a).summary().today, 1)
        self.assertEqual(ReviewDeck(self.a).summary(), deck.summary())
        self.a.delete_study_note("n")
        self.exchange()
        self.assertEqual(deck.summary().total, 0)
        self.assertEqual(deck.summary().today, 1)

    def test_new_edit_after_import_survives_clock_skew_and_upgrade(self):
        self.a.set_setting("review_daily_new", 3)
        self.a._exec("UPDATE peer_changes SET stamp='99991231235959999'")
        self.exchange()
        self.b.set_setting("review_daily_new", 7)
        peer.refresh_triggers(self.b._conn)
        self.exchange()
        self.assertEqual(ReviewDeck(self.a).limit, 7)
        self.assertFalse(any(r["changes"] for r in self.exchange()))

    def test_ai_replacement(self):
        self.note()
        self.exchange()
        ReviewDeck(self.b).add_generated("n", [("hello", "olá", "hint")])
        self.exchange()
        self.assertEqual(ReviewDeck(self.a).next_card().front, "hello")
        self.assertEqual(ReviewDeck(self.a).summary().total, 1)

    def test_preferences_and_queue_without_credentials(self):
        self.a.set_setting("sync_account", {"username": "ignored"})
        self.a.set_setting("review_daily_new", 8)
        self.a.set_saved("e", True)
        self.a.queue_add("e")
        self.a.save_transcript_segments("e", [TranscriptSegment(1.25, 2.5, "hi")])
        self.a.save_transcript_segments("e", [TranscriptSegment(1.25, 2.5, "hello")])
        packet, result = self.exchange()
        self.assertNotIn("ignored", json.dumps(packet))
        self.assertFalse(result["changes"])
        self.assertEqual(self.b.queue_ids(), ["e"])
        self.assertEqual(self.b.list_transcript_segments("e")[0].text, "hello")
        self.assertTrue(self.b.get_episode("e").saved)
        self.assertEqual(ReviewDeck(self.b).limit, 8)
        self.b.clear_transcript("e")
        self.b.queue_clear()
        self.b.set_saved("e", False)
        self.exchange()
        self.assertFalse(self.a.queue_ids())
        self.assertFalse(self.a.get_episode("e").saved)
        self.assertFalse(self.a.has_transcript("e"))
        self.assertFalse(any(r["changes"] for r in self.exchange()))

    def test_wrong_pair_cannot_write(self):
        self.note()
        packet = peer.export(self.a._conn, 0)
        packet["token"] = "other"
        with self.assertRaises(ValueError):
            peer.apply(self.b._conn, packet)
        self.assertIsNone(self.b.get_episode("e"))

    def test_ssh_pinned_to_tailnet(self):
        for target in ["-x@100.64.0.1", "user@192.168.1.2", "user@host", "user@localhost"]:
            with self.assertRaises(ValueError):
                tailnet.ssh(target)
        self.assertIn("-oStrictHostKeyChecking=yes", tailnet.ssh("user@100.64.0.1"))
