"""Live transcript boundaries, SQLite writes and player events without external services."""

import unittest
from unittest.mock import Mock, patch

import tests  # noqa: F401
from src.api import openrouter
from src.core.database import Database
from src.core.transcription import TranscriptionManager
from src.models import Episode, Podcast, TranscriptSegment, TranscriptWord
from tests.helpers import run_until


def cue(start, end, text, **kwargs):
    return TranscriptSegment(start, end, text, source="openrouter", **kwargs)


class LiveChunkTests(unittest.TestCase):
    def setUp(self):
        self.db = Database(":memory:", seed=False)
        self.addCleanup(self.db.close)
        self.ep = Episode("ep", "pod", "Show", audio_url="https://example.invalid/a", duration=120)
        self.db.upsert_podcast(Podcast("pod", "Podcast"))
        self.db.upsert_episodes("pod", [self.ep])
        self.ai = Mock(configured=True)
        self.player = Mock(current=self.ep, duration=120, position=0)
        self.manager = TranscriptionManager(self.db, self.ai, self.player)
        self.addCleanup(self.manager.shutdown)

    def save(self, idx, *segments):
        self.db.save_transcript_chunk("ep", idx, 40 * (idx + 1), list(segments))

    def test_longer_reading_wins_even_when_results_arrive_in_reverse(self):
        chunks = [cue(39, 40, "I want to", translation="Eu quero"),
                  cue(39.1, 43, "I want to hear the ending.")]
        for order in [(0, 1), (1, 0)]:
            self.db.clear_transcript("ep")
            for i in order:
                self.save(i, chunks[i])
            self.db.save_bilingual_translations("ep", [(chunks[0], ["Legenda atrasada"])])
            self.assertEqual(self.manager.segments_for("ep"),
                             [cue(39, 43, "I want to hear the ending.")])
            self.assertEqual(self.db.list_transcribed_chunks("ep"), {0, 1})

    def test_partial_last_word_is_completed_and_word_times_stay_absolute(self):
        self.save(0, cue(37, 40, "Today we will prac", words=[
            TranscriptWord("Today", 37, 38), TranscriptWord("we", 39, 39.3),
            TranscriptWord("will", 39.3, 39.7), TranscriptWord("prac", 39.7, 40)]))
        self.save(1, cue(39, 41, "we will practice!", words=[
            TranscriptWord("we", 39, 39.3), TranscriptWord("will", 39.3, 39.7),
            TranscriptWord("practice!", 39.7, 41)]))
        result, = self.manager.segments_for("ep")
        self.assertEqual(result.text, "Today we will practice!")
        self.assertEqual([w.start for w in result.words], [37, 39, 39.3, 39.7])
        self.assertEqual((result.start, result.end), (37, 41))

    def test_conflicting_edge_words_are_spliced_at_a_timed_anchor(self):
        self.save(0, cue(37, 40, "Today we will pray", words=[
            TranscriptWord("Today", 37, 38.9), TranscriptWord("we", 39, 39.3),
            TranscriptWord("will", 39.3, 39.7), TranscriptWord("pray", 39.7, 40)]))
        self.save(1, cue(38.5, 42, "day we will practice again!", words=[
            TranscriptWord("day", 38.5, 38.9), TranscriptWord("we", 39, 39.3),
            TranscriptWord("will", 39.3, 39.7), TranscriptWord("practice", 39.7, 41),
            TranscriptWord("again!", 41, 42)]))
        result, = self.manager.segments_for("ep")
        self.assertEqual(result.text, "Today we will practice again!")
        self.assertEqual(result.text, " ".join(w.word for w in result.words))

    def test_equal_start_times_do_not_drop_a_line(self):
        self.save(0, cue(4, 7, "Yes."), cue(4, 10, "Of course!"))
        self.assertEqual(self.manager.segments_for("ep"), [cue(4, 10, "Yes. Of course!")])

    def test_cached_pause_and_incomplete_sentence_are_repaired_for_reading_only(self):
        rows = [cue(518.5, 521, "That's the reporter. Thank you."),
                cue(519.1, 520, "That's the reporter."),
                cue(521.34, 530.38, "Thank you. The holidays are upon", words=[
                    TranscriptWord("Thank", 521.34, 521.48), TranscriptWord("you.", 521.54, 521.74),
                    TranscriptWord("The", 529.3, 529.42), TranscriptWord("holidays", 529.54, 529.92),
                    TranscriptWord("are", 529.98, 530.08), TranscriptWord("upon", 530.14, 530.38)]),
                cue(530.42, 536.46, "us, and the year is ending.", translation="Trecho antigo.")]
        self.db.save_transcript_segments("ep", rows)
        first, thanks, holiday = self.manager.segments_for("ep")
        self.assertEqual(first, rows[0])
        self.assertEqual((thanks.text, thanks.end), ("Thank you.", 521.74))
        self.assertEqual((holiday.start, holiday.end), (529.3, 536.46))
        self.assertEqual(holiday.text, "The holidays are upon us, and the year is ending.")
        self.assertEqual(holiday.translation, "")
        self.assertEqual(self.db.list_transcript_segments("ep"), rows)

    def test_completed_sentence_not_duplicated_and_real_repeat_preserved(self):
        first = cue(36, 39.8, "We are home.", translation="Estamos em casa.")
        self.save(0, first)
        self.save(1, cue(38.5, 41, "are home. Yes!", words=[TranscriptWord("Yes!", 40.1, 41)]),
                  cue(41.1, 41.5, "Yes!"))
        self.assertEqual(self.manager.segments_for("ep"), [
            first, cue(40.1, 41, "Yes!", words=[TranscriptWord("Yes!", 40.1, 41)]),
            cue(41.1, 41.5, "Yes!")])

    def test_distinct_short_words_and_silence(self):
        self.save(0, cue(39.4, 40, "No."))
        self.save(1, cue(40, 40.5, "No."), cue(79, 79.7, "he"))
        self.save(2, cue(80.6, 82, "the others"))
        self.assertEqual([s.text for s in self.manager.segments_for("ep")],
                         ["No.", "No.", "he", "the others"])

    def test_interrupted_write_does_not_mark_or_erase_the_chunk(self):
        first = cue(39.1, 42.8, "I want to listen.")
        self.save(1, first)
        with patch.object(self.db, "mark_chunk_transcribed", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.save(0, cue(39, 40, "I want to"))
        self.assertEqual(self.manager.segments_for("ep"), [first])
        self.assertEqual(self.db.list_transcribed_chunks("ep"), {1})

    def test_late_result_cannot_overwrite_rss(self):
        official = TranscriptSegment(39, 45, "Official.", source="rss")
        self.db.save_transcript_segments("ep", [official], replace=True)
        self.save(1, cue(39, 45, "Late."))
        self.assertEqual(self.manager.segments_for("ep"), [official])
        self.assertFalse(self.db.list_transcribed_chunks("ep"))

    @patch("src.core.transcription.tasks.run_async")
    def test_seek_keeps_destination_and_releases_old_and_prefetched_jobs(self, run):
        m = self.manager
        m.start_live(self.ep, 22)
        current, future = run.call_args_list
        m._on_position_changed(self.player, 81, 120)
        target = run.call_args
        m._on_seeked(self.player, 81)
        self.assertEqual(run.call_count, 3)
        self.assertTrue(current.args[-1].is_set())
        self.assertTrue(future.args[-1].is_set())
        self.assertFalse(target.args[-1].is_set())
        self.save(0, cue(1, 4, "Cached."))
        m._on_seeked(self.player, 2)
        self.assertTrue(target.args[-1].is_set())
        m._on_seeked(self.player, 42)
        self.assertEqual(run.call_count, 4)
        future.kwargs["on_done"](None)
        self.assertIn(("ep", 1), m._in_flight_chunks)

    @patch("src.core.transcription.extract_wav_chunk", return_value=b"")
    def test_empty_extraction_is_not_cached_or_retried_every_tick(self, extract):
        m = self.manager
        m.start_live(self.ep, 0)
        self.assertTrue(run_until(lambda: m.state_for("ep")[0] == "error"))
        for _ in range(5):
            m._on_position_changed(self.player, 1, 120)
        extract.assert_called_once()
        self.assertFalse(self.db.list_transcribed_chunks("ep"))

    @patch("src.core.transcription.extract_wav_chunk", return_value=b"audio")
    @patch("src.core.transcription.openrouter.transcribe_audio")
    def test_playback_duration_and_context_exclude_the_overlapping_audio(self, transcribe, extract):
        self.save(0, cue(34, 36, "First."), cue(38.9, 40, "Please"))
        self.player.duration = 56.25
        transcribe.return_value = openrouter.TranscriptionResult([cue(39, 44, "Please listen.")])
        self.manager.start_live(self.ep, 41)
        self.assertTrue(run_until(lambda: not self.manager._in_flight_chunks))
        self.assertEqual(extract.call_args.args[1:], (38.5, 56.25))
        self.assertEqual(transcribe.call_args.kwargs["offset_seconds"], 38.5)
        self.assertEqual(transcribe.call_args.kwargs["prompt"], "First.")
        self.assertEqual([s.text for s in self.manager.segments_for("ep")],
                         ["First.", "Please listen."])
