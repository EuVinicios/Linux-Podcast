"""Local GStreamer regression tests for the audio sent to transcription."""

import io
import math
import struct
import tempfile
import threading
import unittest
import wave
from pathlib import Path
from unittest import mock

import tests  # noqa: F401  (isolated directories and pinned GI versions)
from gi.repository import Gst

from src.core import audio_chunks
from src.core.audio_chunks import AudioExtractionCancelled, AudioExtractionError, extract_wav_chunk


class AudioChunkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Gst.init(None)
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.root = Path(directory.name)
        # Each 100 ms has a different value, including inside the 1.5 s overlap.
        cls.pcm = b"".join(struct.pack("<h", i * 30 - 12000) * 1600 for i in range(830))
        path = cls.root / "markers.wav"
        with wave.open(str(path), "wb") as output:
            output.setparams((1, 2, 16000, 0, "NONE", ""))
            output.writeframes(cls.pcm)
        cls.uri = path.as_uri()

    def read_pcm(self, chunk, expected_frames):
        self.assertEqual(len(chunk), 44 + expected_frames * 2)
        self.assertEqual(int.from_bytes(chunk[4:8], "little"), len(chunk) - 8)
        with wave.open(io.BytesIO(chunk), "rb") as audio:
            self.assertEqual(audio.getparams()[:4], (1, 2, 16000, expected_frames))
            return audio.readframes(expected_frames)

    def test_exact_pcm_at_offsets_and_end_of_file(self):
        for start, end in ((0, 40), (38.5, 80), (78.5, 120), (0.4, 1.4), (5, 5.25), (82.9, 85)):
            with self.subTest(start=start, end=end):
                expected = self.pcm[round(start * 32000):round(end * 32000)]
                actual = self.read_pcm(extract_wav_chunk(self.uri, start, end), len(expected) // 2)
                self.assertTrue(actual == expected, "PCM does not match requested offset")

    def test_no_audio_returns_empty_not_an_empty_wav(self):
        for start, end in ((83, 84), (90, 91), (5, 5), (5, 4)):
            with self.subTest(start=start, end=end):
                self.assertEqual(len(extract_wav_chunk(self.uri, start, end)), 0)

    def test_non_seekable_stream_never_returns_the_whole_episode(self):
        with mock.patch.object(Gst.Pipeline, "seek", return_value=False):
            pcm = self.read_pcm(extract_wav_chunk(self.uri, 0, 1), 16000)
            self.assertEqual(pcm, self.pcm[:32000])
            with self.assertRaises(AudioExtractionError):
                extract_wav_chunk(self.uri, 0.4, 1.4)

    def test_cancellation_and_timeout_before_preroll(self):
        cancel = threading.Event()
        cancel.set()
        with self.assertRaises(AudioExtractionCancelled):
            extract_wav_chunk(self.uri, 0, 40, cancel=cancel)
        with self.assertRaises(AudioExtractionError):
            extract_wav_chunk(self.uri, 0, 40, timeout=0)

    def test_timeout_during_decoding_does_not_return_partial_audio(self):
        emit = Gst.Element.emit
        with mock.patch.object(audio_chunks, "time") as clock:
            clock.monotonic.return_value = 0

            def expire_after_sample(sink, signal, *args):
                sample = emit(sink, signal, *args)
                if signal == "try-pull-sample" and sample is not None:
                    clock.monotonic.return_value = 10
                return sample

            with mock.patch.object(Gst.Element, "emit", expire_after_sample):
                with self.assertRaises(AudioExtractionError):
                    extract_wav_chunk(self.uri, 38.5, 80, timeout=5)
            self.assertEqual(clock.monotonic.return_value, 10)

    def test_mp3_seek_and_stereo_resampling(self):
        if not Gst.ElementFactory.find("lamemp3enc") or not any(
            Gst.ElementFactory.find(name) for name in ("mpg123audiodec", "avdec_mp3", "avdec_mp3float")
        ):
            self.skipTest("MP3 encoder/decoder not installed")

        source = self.root / "tones.wav"
        mp3 = self.root / "tones.mp3"
        with wave.open(str(source), "wb") as output:
            output.setparams((2, 2, 48000, 0, "NONE", ""))
            for hz in (180, 660, 660):
                tone = b"".join(struct.pack("<h", int(12000 * math.sin(2 * math.pi * hz * i / 48000)))
                                * 2 for i in range(4800))
                output.writeframes(tone * 10)
        pipeline = Gst.parse_launch("filesrc name=src ! wavparse ! lamemp3enc ! filesink name=dst")
        pipeline.get_by_name("src").set_property("location", str(source))
        pipeline.get_by_name("dst").set_property("location", str(mp3))
        try:
            pipeline.set_state(Gst.State.PLAYING)
            msg = pipeline.get_bus().timed_pop_filtered(5 * Gst.SECOND, Gst.MessageType.EOS | Gst.MessageType.ERROR)
            self.assertIsNotNone(msg)
            if msg.type == Gst.MessageType.ERROR:
                self.fail(msg.parse_error()[0].message)
        finally:
            pipeline.set_state(Gst.State.NULL)

        pcm = self.read_pcm(extract_wav_chunk(mp3.as_uri(), 1.3, 2.3), 16000)
        # Inspect the central half-second, away from MP3 encoder delay and padding.
        samples = struct.unpack("<8000h", pcm[8000:24000])
        crossings = sum(a < 0 <= b for a, b in zip(samples, samples[1:]))
        self.assertAlmostEqual(crossings * 2, 660, delta=4)
        self.assertEqual(extract_wav_chunk(mp3.as_uri(), 5, 6), b"")
