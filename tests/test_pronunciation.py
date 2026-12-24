"""Run pronunciation offline without sending text to a provider or playing sound."""
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

from src.core.pronunciation import Pronunciation, synthesize
from tests.helpers import make_wav, run_until


class PronunciationTests(unittest.TestCase):
    def setUp(self):
        self.playback = Mock(volume=0.6)
        self.voice = Pronunciation(self.playback)
        self.addCleanup(self.voice.stop)
        self.addCleanup(synthesize.cache_clear)

    def test_cached_audio_and_gstreamer_cleanup(self):
        def render(command, **kwargs):
            self.assertEqual(kwargs["input"], b"--slow word")
            self.assertNotIn("--slow", command)
            make_wav(Path(command[command.index("-o") + 1]), seconds=0.3)
        with patch("src.core.pronunciation.sys.platform", "darwin"), \
                patch("src.core.pronunciation.subprocess.run", side_effect=render) as run:
            self.assertTrue(synthesize("--slow [[word]]", False).startswith(b"RIFF"))
            synthesize("--slow [[word]]", True)
            self.assertEqual(run.call_count, 2)
        finished = []
        self.voice.speak("--slow [[word]]", False, finished.append)
        self.assertTrue(run_until(lambda: bool(finished), 15))
        self.assertEqual(finished, [False])
        self.assertIsNone(self.voice.file)
        self.assertEqual(self.playback.set_speaking.call_args_list, [call(True), call(False)])
        self.assertGreaterEqual(synthesize.cache_info().hits, 1)

    @patch("src.core.pronunciation.tasks.run_async")
    def test_stale_audio_cannot_play_after_advancing(self, run):
        run.side_effect = [Mock(), Mock()]
        first, second = Mock(), Mock()
        self.voice.speak("first", False, first)
        self.voice.speak("second", False, second)
        run.call_args_list[0].kwargs["on_done"](b"stale")
        first.assert_called_once_with(False)
        second.assert_not_called()
        self.assertIsNone(self.voice.player)
        run.call_args.kwargs["on_error"](TimeoutError())
        second.assert_called_once_with(True)
        self.playback.set_speaking.assert_not_called()
