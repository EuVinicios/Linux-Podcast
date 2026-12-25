"""Offline STT responses, including fallbacks with incomplete timing data."""

import io
import unittest
import wave
from unittest.mock import patch

import tests  # noqa: F401
from src.api import openrouter
from src.api.transcript_parser import parse_json_transcript, parse_transcript, split_plain_text
from src.models import TranscriptWord


class TranscriptTimingTests(unittest.TestCase):
    def test_partial_words_never_replace_the_transcript(self):
        text = "Hello, again! There is much more to this sentence than just the first word."
        words = [{"word": "Hello", "start": 0.1, "end": 0.4},
                 {"word": "again", "start": "NaN", "end": 0.9}]
        for payload in ({"text": text, "words": words, "duration": 15},
                        {"duration": 15, "segments": [{"text": text, "words": words}]},
                        {"segments": [{"start": 0, "end": 15, "text": text, "words": words}]}):
            with self.subTest(payload=payload):
                cues = parse_json_transcript(payload, offset=38.5)
                self.assertEqual(" ".join(c.text for c in cues), text)
                self.assertEqual([w for c in cues for w in c.words],
                                 [TranscriptWord("Hello", 38.6, 38.9)])
                self.assertEqual(cues[-1].end, 53.5)

    def test_words_alone_follow_pauses_and_keep_untimed_text(self):
        words = [{"word": "Hello", "start": 0.1, "end": 0.4},
                 {"word": "again", "start": 2.2, "end": 2.3}]
        cues = parse_json_transcript({"words": words}, offset=40)
        self.assertEqual([(c.text, c.start, c.end) for c in cues],
                         [("Hello", 40.1, 40.4), ("again", 42.2, 42.3)])
        words.insert(1, {"text": "there,"})
        cues = parse_json_transcript({"segments": [{"words": words}]})
        self.assertEqual(cues[0].text, "Hello there, again")
        self.assertEqual([w.word for w in cues[0].words], ["Hello", "again"])

    def test_regrouping_uses_original_spelling_and_sentence_boundaries(self):
        words = [{"word": w, "start": i * 0.5, "end": i * 0.5 + 0.4}
                 for i, w in enumerate("dr lee arrived are you ready".split())]
        cues = parse_json_transcript({"text": "Dr. Lee arrived. Are you ready?", "words": words},
                                     source="openrouter", offset=100)
        self.assertEqual([(c.text, c.start, c.end) for c in cues],
                         [("Dr. Lee arrived.", 100, 101.4), ("Are you ready?", 101.5, 102.9)])
        self.assertTrue(all(c.source == "openrouter" for c in cues))
        self.assertEqual(cues[1].words[0].start, 101.5)

    def test_shared_boundary_word_is_not_duplicated(self):
        payload = {
            "segments": [{"start": 0, "end": 1, "text": "Good!", "words": []},
                         {"start": 1, "end": 2, "text": "Next."}],
            "words": [{"word": "Good", "start": 0.9, "end": 1.0},
                      {"word": "Next", "start": 1.0, "end": 1.5}],
        }
        first, second = parse_json_transcript(payload, offset=40)
        self.assertEqual(first.words, [TranscriptWord("Good", 40.9, 41)])
        self.assertEqual(second.words, [TranscriptWord("Next", 41, 41.5)])
        self.assertEqual((first.start, second.end), (40, 42))

    def test_complete_global_words_fill_incomplete_segment_timings(self):
        words = [{"word": token, "start": i, "end": i + 0.7}
                 for i, token in enumerate("All three words".split())]
        payload = {"segments": [{"text": "All three words.", "words": words[:1], "end": 3}],
                   "words": list(reversed(words))}
        cue, = parse_json_transcript(payload)
        self.assertEqual([w.word for w in cue.words], ["All", "three", "words"])
        self.assertEqual((cue.start, cue.end), (0, 3))

    def test_soft_word_limit_does_not_orphan_the_sentence_ending(self):
        sentence = " ".join(["word"] * 22 + ["until", "the", "end."])
        text = sentence + " Next sentence here."
        words = [{"word": token, "start": i * 0.4, "end": (i + 1) * 0.4}
                 for i, token in enumerate(text.split())]
        cues = parse_json_transcript({"text": text, "words": words})
        self.assertEqual([cue.text for cue in cues], [sentence, "Next sentence here."])
        self.assertEqual(cues[0].end, 10)

    def test_punctuation_inside_a_token_never_loses_the_last_word(self):
        text = "はい。はい。はい。 終わり。"
        words = [{"word": token, "start": i, "end": i + 0.8}
                 for i, token in enumerate(text.split())]
        cues = parse_json_transcript({"text": text, "words": words})
        self.assertEqual(" ".join(c.text for c in cues), text)
        self.assertEqual(cues[-1].end, 1.8)

    def test_missing_ends_apply_offset_only_once(self):
        cues = parse_json_transcript([{"startTime": 1, "body": "First."},
                                      {"start": 2.25, "end": "inf", "text": "Second."}], offset=40)
        self.assertEqual([(c.start, c.end) for c in cues], [(41, 42.25), (42.25, 44.25)])

    def test_invalid_cues_do_not_overrun_wav_or_replace_valid_word_times(self):
        payload = {"segments": [
            {"start": 0.1, "end": 7, "text": "Still here.", "words": [
                {"word": "Still", "start": 0.2, "end": 0.5},
                {"word": "here", "start": 0.75, "end": 6.0}]},
            {"start": 8, "text": "And more."},
        ]}
        cues = parse_json_transcript(payload, source="openrouter", duration=1.25, offset=38.5)
        self.assertEqual(" ".join(c.text for c in cues), "Still here. And more.")
        self.assertTrue(all(38.5 <= c.start < c.end <= 39.75 for c in cues))
        self.assertEqual(cues[0].words, [TranscriptWord("Still", 38.7, 39),
                                        TranscriptWord("here", 39.25, 39.75)])

    def test_plain_text_respects_positive_duration_even_for_short_phrases(self):
        cues = split_plain_text("Go! No. Try again?", start_offset=3.5, duration=0.8)
        self.assertEqual(len(cues), 3)
        self.assertEqual((cues[0].start, cues[-1].end), (3.5, 4.3))
        self.assertTrue(all(c.start < c.end for c in cues))
        self.assertTrue(all(a.end == b.start for a, b in zip(cues, cues[1:])))
        rss = parse_transcript(b'{"text":"Go! No."}', "application/json", duration=1.25)
        self.assertEqual(rss[-1].end, 1.25)

    def test_bad_duration_falls_back_to_usage(self):
        for duration in (None, "nan", "Infinity", 0, -5, True, "bad"):
            with self.subTest(duration=duration):
                cues = parse_json_transcript({"text": "Short. Yes.", "duration": duration,
                                              "usage": {"seconds": "2.5"}}, offset=10)
                self.assertEqual(cues[-1].end, 12.5)

    @patch.object(openrouter, "_request_json")
    def test_actual_wav_length_bounds_estimates_not_billed_seconds(self, request):
        audio = io.BytesIO()
        with wave.open(audio, "wb") as wav:
            wav.setnchannels(2)
            wav.setsampwidth(2)
            wav.setframerate(8000)
            wav.writeframes(bytes(4 * 10000))  # 1.25 seconds
        for payload, billed in (({"text": "One. Two. Three."}, 1.25),
                                ({"text": "One. Two.", "duration": 20,
                                  "usage": {"seconds": 2}}, 2),
                                ({"segments": [{"text": "One.", "start": 0.1}],
                                  "usage": {"seconds": "nan"}}, 1.25)):
            with self.subTest(payload=payload):
                request.return_value = payload
                result = openrouter.transcribe_audio("test", audio.getvalue(), offset_seconds=38.5)
                self.assertEqual(result.segments[-1].end, 39.75)
                self.assertEqual(result.duration_seconds, billed)
        self.assertEqual(request.call_count, 3)

    @patch.object(openrouter, "_request_json")
    def test_unreadable_wav_uses_provider_duration(self, request):
        request.return_value = {"text": "One. Two.", "duration": 3, "usage": {"cost": "nan"}}
        result = openrouter.transcribe_audio("test", b"not a wave")
        self.assertEqual(result.segments[-1].end, 3)
        self.assertEqual(result.duration_seconds, 3)
        self.assertEqual(result.cost_usd, 0)

    @patch.object(openrouter, "_request_json")
    def test_invalid_response_is_not_silence_and_retains_cost(self, request):
        for payload in ({}, {"text": None, "words": {}, "usage": {"cost": 0.02}}):
            with self.subTest(payload=payload):
                request.return_value = payload
                with self.assertRaises(openrouter.OpenRouterError) as caught:
                    openrouter.transcribe_audio("test", b"")
                self.assertEqual(caught.exception.cost_usd, 0.02 if payload else 0.0)
        for payload in ({"text": ""}, {"segments": []}, {"words": []}, {"results": []}):
            with self.subTest(payload=payload):
                request.return_value = payload
                self.assertEqual(openrouter.transcribe_audio("test", b"").segments, [])
