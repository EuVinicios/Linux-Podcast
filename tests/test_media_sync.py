import io
import tempfile
import time
import unittest
from pathlib import Path

import tests  # noqa: F401
from src.core import media_sync, peer
from src.core.database import Database
from src.models import Episode, Podcast, make_episode_id


class MediaSyncTests(unittest.TestCase):
    def setUp(self):
        self.a = Database(":memory:", seed=False)
        self.b = Database(":memory:", seed=False)
        self.eid = make_episode_id("p", "demo")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        for db in (self.a, self.b):
            self.addCleanup(db.close)
            peer.pair(db._conn, "example")
            db.upsert_podcast(Podcast(id="p", title="Example"))
            db.upsert_episodes("p", [Episode(id=self.eid, podcast_id="p", title="Demo")])

    def test_position_and_local_playback_guard(self):
        self.a.save_progress(self.eid, 75)
        data = media_sync.manifest(self.a._conn)
        media_sync.reconcile(self.b._conn, data)
        self.assertEqual(self.b.get_episode(self.eid).position, 75)
        self.b.save_progress(self.eid, 32)
        data["recent"] = [(self.eid, 76, int(time.time()) + 1)]
        media_sync.reconcile(self.b._conn, data)
        self.assertEqual(self.b.get_episode(self.eid).position, 32)

    def test_audio_atomic_and_removal_stays_local(self):
        audio = self.root / (self.eid + ".mp3")
        audio.write_bytes(b"clip" * 100000)
        self.a.set_download(self.eid, "done", str(audio), audio.stat().st_size)
        data = media_sync.manifest(self.a._conn)
        wanted = media_sync.reconcile(self.b._conn, data)
        out = io.BytesIO()
        media_sync.send(self.a._conn, self.root, out, wanted)
        dest = self.root / "to"
        with self.assertRaises(EOFError):
            media_sync.receive(self.b._conn, dest, io.BytesIO(out.getvalue()[:-20]), wanted)
        self.assertFalse(self.b.list_downloaded())
        out.seek(0)
        media_sync.receive(self.b._conn, dest, out, wanted)
        self.assertEqual(Path(self.b.get_episode(self.eid).download_path).read_bytes(), audio.read_bytes())
        self.b.set_download(self.eid, "")
        self.assertFalse(media_sync.reconcile(self.b._conn, data))
