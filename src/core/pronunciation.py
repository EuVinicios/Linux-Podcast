"""Offline English pronunciation. Never load study audio into the podcast queue."""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

from ..utils import tasks
from .player import AudioPlayer

_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="podflow-voice")
VOICE = Path.home() / ".local/lib/podflow-voice"


@lru_cache(maxsize=24)
def synthesize(text: str, slow: bool = False) -> bytes:
    # Strip speech-engine directives in untrusted transcript text. Send plain
    # text via stdin so that words starting with "-" cannot become options.
    text = " ".join(re.sub(r"[\[\]\x00]", "", text).split())[:450]
    if not text:
        raise ValueError("Empty utterance")
    with tempfile.TemporaryDirectory() as folder:
        wav = Path(folder) / "voice.wav"
        if sys.platform == "darwin":
            command = ["/usr/bin/say", "-v", "Samantha", "-r", "95" if slow else "165",
                       "-o", wav, "--data-format=LEI16@22050", "-f", "-"]
        elif (VOICE / "venv/bin/piper").is_file() and (VOICE / "en_US-lessac-medium.onnx").is_file():
            command = [VOICE / "venv/bin/piper", "-m", VOICE / "en_US-lessac-medium.onnx",
                       "--length-scale", "1.42" if slow else "1.04", "-f", wav]
        else:
            command = [shutil.which("espeak-ng") or "espeak", "-v", "en-us", "-s",
                       "110" if slow else "155", "-w", wav, "--stdin"]
        subprocess.run(command, input=text.encode(), stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=18, check=True)
        data = wav.read_bytes()
        if data[:4] != b"RIFF" or len(data) <= 44:
            raise ValueError("Invalid speech audio")
        return data


class Pronunciation:
    def __init__(self, playback):
        self.playback = playback
        self.player = self.file = self.request = None
        self._finished = None

    def speak(self, text, slow, finished):
        self.stop()
        self._finished = finished

        def ready(data):
            if self.request is not request:
                return
            try:
                self.file = tempfile.NamedTemporaryFile(suffix=".wav")
                self.file.write(data)
                self.file.flush()
                self.player = AudioPlayer()
                self.player.connect("eos", lambda *_: self.stop())
                self.player.connect("error", lambda *_: self.stop(failed=True))
                self.player.set_volume(self.playback.volume)
                self.playback.set_speaking(True)
                self.player.load(Path(self.file.name).as_uri())
            except Exception:
                self.stop(failed=True)

        def failed(_error):
            if self.request is request:
                self.stop(failed=True)

        request = self.request = tasks.run_async(
            synthesize, text, slow, on_done=ready, on_error=failed, pool=_pool)

    def stop(self, failed=False):
        if self.request:
            self.request.cancel()
            self.request = None
        if self.player:
            self.player.shutdown()
            self.player = None
            self.playback.set_speaking(False)
        if self.file:
            self.file.close()
            self.file = None
        if self._finished:
            callback, self._finished = self._finished, None
            callback(failed)
