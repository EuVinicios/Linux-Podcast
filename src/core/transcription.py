"""Transcript orchestration: free RSS transcripts, progressive live OpenRouter STT, and study tools.

Cascade for any episode:
  1. SQLite cache (instant, zero network, zero cost)
  2. Official `<podcast:transcript>` from RSS (free, works without any API key)
  3. Progressive look-ahead OpenRouter STT (opt-in BYOK, transcribes short slices
     ahead of the playback cursor and caches them permanently in SQLite)
"""

from __future__ import annotations

import hashlib
import logging
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from typing import TypeVar

from gi.repository import GObject, Gst

from ..api import http, openrouter
from ..api.transcript_parser import parse_transcript
from ..i18n import _
from ..models import Episode, StudyNote, TranscriptSegment
from ..utils import tasks
from ..utils.text import split_translation_phrases
from .audio_chunks import AudioExtractionCancelled, AudioExtractionError, extract_wav_chunk
from .transcript_join import CHUNK_SECONDS, OVERLAP_SECONDS, readable_segments

log = logging.getLogger(__name__)

LOOKAHEAD_CHUNKS = 1  # transcribe current chunk + 1 chunk ahead
TRANSLATION_BATCH = 12
_ReviewResult = TypeVar("_ReviewResult")


def make_study_note_id(episode_id: str, text: str) -> str:
    digest = hashlib.sha1(f"{episode_id}\n{text.strip().lower()}".encode("utf-8")).hexdigest()[:20]
    return f"sn_{digest}"


class TranscriptionManager(GObject.Object):
    __gtype_name__ = "PodFlowTranscriptionManager"

    __gsignals__ = {
        # episode_id
        "segments-updated": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        # episode_id, state ("idle", "loading", "transcribing", "ready", "error"), detail
        "state-changed": (GObject.SignalFlags.RUN_FIRST, None, (str, str, str)),
        # episode_id
        "translation-updated": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
    }

    def __init__(self, db, ai, playback=None):
        super().__init__()
        self.db = db
        self.ai = ai
        self.playback = playback
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="podflow-stt")
        self._study_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="podflow-study")
        self._lock = threading.Lock()
        self._states: dict[str, tuple[str, str]] = {}
        self._rss_attempted: set[str] = set()
        self._live_episodes: set[str] = set()
        self._in_flight_chunks: dict[tuple[str, int], threading.Event] = {}
        self._retry_after: dict[tuple[str, int], float] = {}
        self._translating: set[str] = set()

        if playback is not None:
            playback.connect("episode-changed", self._on_episode_changed)
            playback.connect("position-changed", self._on_position_changed)
            playback.connect("seeked", self._on_seeked)

    # -- status helpers --------------------------------------------------------------

    def state_for(self, episode_id: str) -> tuple[str, str]:
        return self._states.get(episode_id, ("idle", ""))

    def is_live_active(self, episode_id: str) -> bool:
        return episode_id in self._live_episodes

    def segments_for(self, episode_id: str) -> list[TranscriptSegment]:
        return readable_segments(self.db.list_transcript_segments(episode_id))

    def source_for(self, episode_id: str) -> str:
        return self.db.transcript_source(episode_id)

    def _set_state(self, episode_id: str, state: str, detail: str = "") -> None:
        if self._states.get(episode_id) == (state, detail):
            return
        self._states[episode_id] = (state, detail)
        if tasks.is_main_thread():
            self.emit("state-changed", episode_id, state, detail)
        else:
            tasks.idle(self.emit, "state-changed", episode_id, state, detail)

    # -- RSS free transcript (Layer 1 & 2) -------------------------------------------

    def ensure_free_transcript(self, episode: Episode) -> bool:
        """Load cached transcript or fetch `<podcast:transcript>` from RSS (free).

        Returns True if a transcript is already available or being fetched from RSS.
        """
        if self.db.has_transcript(episode.id):
            src = self.db.transcript_source(episode.id)
            if src == "rss":
                self._set_state(episode.id, "ready", _("Transcrição oficial do podcast"))
            return True
        if not episode.transcript_url or episode.id in self._rss_attempted:
            return False

        self._rss_attempted.add(episode.id)
        self._set_state(episode.id, "loading", _("Carregando transcrição do feed…"))

        def worker() -> list[TranscriptSegment]:
            data = http.get_bytes(episode.transcript_url, timeout=20.0,
                                  max_bytes=12 * 1024 * 1024)
            return parse_transcript(data, episode.transcript_type, episode.transcript_url,
                                    duration=float(episode.duration or 0), source="rss")

        def done(segments: list[TranscriptSegment]) -> None:
            if segments:
                if self.is_live_active(episode.id):
                    self.stop_live(episode.id)
                self.db.save_transcript_segments(episode.id, segments, replace=True)
                self._set_state(episode.id, "ready", _("Transcrição oficial do podcast"))
                self.emit("segments-updated", episode.id)
            else:
                self._set_state(episode.id, "idle", "")

        def failed(error: BaseException) -> None:
            log.info("Não foi possível baixar transcrição RSS (%s): %s", episode.title, error)
            self._set_state(episode.id, "idle", "")

        tasks.run_async(worker, on_done=done, on_error=failed, pool=self._pool)
        return True

    # -- Live progressive OpenRouter transcription (Layer 3) -------------------------

    def start_live(self, episode: Episode, position: float | None = None) -> bool:
        """Activate progressive look-ahead AI transcription for ``episode``."""
        if not self.ai.configured:
            self._set_state(episode.id, "error",
                            _("Configure sua chave do OpenRouter nas Preferências"))
            return False
        if not episode.audio_url and not episode.is_downloaded:
            self._set_state(episode.id, "error", _("Este episódio não tem áudio disponível"))
            return False
        if self.db.transcript_source(episode.id) == "rss":
            self._set_state(episode.id, "ready", _("Transcrição oficial do podcast"))
            return True

        self._live_episodes.add(episode.id)
        pos = float(position if position is not None else (
            self.playback.position if self.playback and self.playback.current
            and self.playback.current.id == episode.id else episode.position
        ))
        self._schedule_window(episode, pos, reset_cancel=True)
        return True

    def stop_live(self, episode_id: str | None = None) -> None:
        if episode_id is None:
            self._live_episodes.clear()
        else:
            self._live_episodes.discard(episode_id)
        for key in list(self._in_flight_chunks):
            if episode_id is None or key[0] == episode_id:
                self._in_flight_chunks.pop(key).set()
        self._retry_after = {k: t for k, t in self._retry_after.items()
                             if episode_id is not None and k[0] != episode_id}
        if episode_id:
            if self.db.has_transcript(episode_id):
                self._set_state(episode_id, "ready", _("Transcrição em pausa"))
            else:
                self._set_state(episode_id, "idle", "")

    def _audio_uri(self, episode: Episode) -> str:
        if episode.is_downloaded and Path(episode.download_path).is_file():
            return Gst.filename_to_uri(episode.download_path)
        return episode.audio_url

    def _schedule_window(self, episode: Episode, position: float, *,
                         reset_cancel: bool = False) -> None:
        if episode.id not in self._live_episodes or not self.ai.configured:
            return
        duration = float(episode.duration or 0.0)
        if (self.playback is not None and self.playback.current
                and self.playback.current.id == episode.id):
            duration = float(self.playback.duration or duration)

        chunk_idx = max(0, int(position // CHUNK_SECONDS))
        pos_in_chunk = position - chunk_idx * CHUNK_SECONDS
        done_chunks = self.db.list_transcribed_chunks(episode.id)
        wanted: list[int] = []
        # Always ensure current chunk; prefetch next chunk only after 45% through current one
        # so pausing AI quickly never bills an unnecessary future slice.
        lookahead = LOOKAHEAD_CHUNKS if pos_in_chunk >= CHUNK_SECONDS * 0.45 else 0
        for idx in range(chunk_idx, chunk_idx + lookahead + 1):
            start_t = idx * CHUNK_SECONDS
            if duration > 0 and start_t >= duration:
                break
            if idx not in done_chunks:
                wanted.append(idx)

        # The player emits position-changed immediately before seeked. Do not cancel
        # the very job just started for the seek destination (even when paused).
        if reset_cancel:
            for key in list(self._in_flight_chunks):
                if key[0] != episode.id or key[1] not in wanted:
                    self._in_flight_chunks.pop(key).set()
        if not wanted:
            self._set_state(episode.id, "ready", _("OpenRouter · Ao vivo"))
            return
        for idx in wanted:
            key = (episode.id, idx)
            if (key in self._in_flight_chunks
                    or self._retry_after.get(key, 0) > time.monotonic()):
                continue
            cancel = self._in_flight_chunks[key] = threading.Event()
            self._set_state(episode.id, "transcribing", _("Transcrevendo áudio ao vivo…"))
            finish = partial(self._chunk_finished, key, cancel)
            tasks.run_async(self._transcribe_chunk, episode, idx, duration, cancel,
                            on_done=finish, on_error=finish, pool=self._pool)

    def _transcribe_chunk(self, episode: Episode, idx: int, duration: float,
                          cancel: threading.Event) -> None:
        if cancel.is_set() or idx in self.db.list_transcribed_chunks(episode.id):
            return
        api_key = self.ai.get_api_key()
        if not api_key:
            raise openrouter.OpenRouterError(_("Chave do OpenRouter não encontrada"), status=401)
        start = idx * CHUNK_SECONDS
        extract_start = max(0.0, start - OVERLAP_SECONDS)
        end = start + CHUNK_SECONDS
        if duration > 0:
            end = min(end, duration)
        wav_bytes = extract_wav_chunk(self._audio_uri(episode), extract_start, end, cancel=cancel)
        if cancel.is_set():
            return
        if not wav_bytes:
            raise AudioExtractionError(_("Não foi possível abrir o áudio para transcrição"))
        existing = self.db.list_transcript_segments(episode.id, start=extract_start - CHUNK_SECONDS,
                                                    end=extract_start)
        result = openrouter.transcribe_audio(
            api_key, wav_bytes, model=self.ai.stt_model, audio_format="wav",
            offset_seconds=extract_start, language=self.ai.source_language,
            prompt=self._prompt_before(existing, extract_start),
        )
        self.ai.record_usage(result.cost_usd, result.duration_seconds or (end - extract_start))
        if not cancel.is_set():
            self.db.save_transcript_chunk(episode.id, idx, end, result.segments)

    def _chunk_finished(self, key: tuple[str, int], cancel: threading.Event,
                        error: BaseException | None) -> None:
        # Jobs and status belong to the main loop. A cancelled delivery must not
        # clear a replacement started for the same slice after a rapid seek back.
        if isinstance(error, openrouter.OpenRouterError) and error.cost_usd:
            self.ai.record_usage(error.cost_usd)
        if self._in_flight_chunks.get(key) is not cancel:
            return
        del self._in_flight_chunks[key]
        episode_id, idx = key
        if isinstance(error, AudioExtractionCancelled):
            return
        if error is not None:
            log.warning("Transcrição falhou (bloco %d): %s", idx, error)
            if (isinstance(error, openrouter.OpenRouterError)
                    and (error.cost_usd or error.status in (400, 401, 402, 403, 404))):
                # Do not automatically pay again for a malformed response.
                self.stop_live(episode_id)
            else:
                # A 100 ms playback tick must not become a tight API retry loop.
                self._retry_after[key] = time.monotonic() + 10.0
            self._set_state(episode_id, "error", str(error))
            return
        self._retry_after.pop(key, None)
        self.emit("segments-updated", episode_id)
        if not any(k[0] == episode_id for k in self._in_flight_chunks):
            self._set_state(episode_id, "ready", _("OpenRouter · Ao vivo"))

    @staticmethod
    def _prompt_before(segments: list[TranscriptSegment], timestamp: float) -> str:
        prior = [s.text for s in segments if s.end <= timestamp]
        if not prior:
            return ""
        tail = " ".join(prior[-2:])
        return tail[-200:]

    # -- Playback hooks --------------------------------------------------------------

    def _on_episode_changed(self, _playback, episode: Episode | None) -> None:
        for key in list(self._in_flight_chunks):
            if episode is None or key[0] != episode.id:
                self._in_flight_chunks.pop(key).set()
        if episode is None:
            return
        has_free = self.ensure_free_transcript(episode)
        if not has_free and self.ai.configured and self.ai.auto_transcribe:
            self.start_live(episode)

    def _on_position_changed(self, _playback, position: float, _duration: float) -> None:
        episode = self.playback.current if self.playback else None
        if episode is None or episode.id not in self._live_episodes:
            return
        self._schedule_window(episode, position, reset_cancel=False)

    def _on_seeked(self, _playback, position: float) -> None:
        episode = self.playback.current if self.playback else None
        if episode is None or episode.id not in self._live_episodes:
            return
        self._schedule_window(episode, position, reset_cancel=True)

    # -- Study Mode: Bilingual Translation & Contextual Breakdown --------------------

    def translate_missing_segments(self, episode_id: str, *,
                                   around_time: float = 0.0,
                                   on_error: Callable[[BaseException], None] | None = None) -> None:
        """Translate untranslated segments near ``around_time`` in batches and cache them."""
        if not self.ai.configured:
            if on_error:
                on_error(openrouter.OpenRouterError(
                    _("Configure sua chave do OpenRouter nas Preferências para traduzir")))
            return
        with self._lock:
            if episode_id in self._translating:
                return
            self._translating.add(episode_id)

        segments = self.db.list_transcript_segments(episode_id)
        missing = []
        for seg in segments:
            phrases = split_translation_phrases(seg.text)
            if phrases and (not seg.translation.strip()
                            or (len(phrases) > 1 and len(seg.translation_parts) != len(phrases))):
                missing.append((seg, phrases))
        if not missing:
            with self._lock:
                self._translating.discard(episode_id)
            return

        # Prioritize segments starting at/near the user's current listening position.
        missing.sort(key=lambda item: (
            max(item[0].start - around_time, around_time - item[0].end, 0.0),
            -item[0].start,
        ))
        batch: list[tuple[TranscriptSegment, list[str]]] = []
        size = 0
        for seg, phrases in missing:
            if batch and size + len(phrases) > TRANSLATION_BATCH:
                break
            batch.append((seg, phrases))
            size += len(phrases)
        batch.sort(key=lambda item: item[0].start)
        model = self.ai.study_model
        target_lang = self.ai.target_language

        def worker() -> list[tuple[TranscriptSegment, list[str]]]:
            api_key = self.ai.get_api_key()
            if not api_key:
                raise openrouter.OpenRouterError(_("Chave do OpenRouter não encontrada"))
            texts = [phrase for _, phrases in batch for phrase in phrases]
            translated, cost = openrouter.translate_segments(
                api_key, texts, model=model, target_lang=target_lang)
            self.ai.record_usage(cost)
            result = []
            index = 0
            for seg, phrases in batch:
                end = index + len(phrases)
                parts = translated[index:end]
                if len(parts) == len(phrases) and all(parts):
                    result.append((seg, parts))
                index = end
            return result

        def done(translations: list[tuple[TranscriptSegment, list[str]]]) -> None:
            try:
                if translations:
                    self.db.save_bilingual_translations(episode_id, translations)
            finally:
                with self._lock:
                    self._translating.discard(episode_id)
            if translations:
                self.emit("translation-updated", episode_id)

        def failed(error: BaseException) -> None:
            with self._lock:
                self._translating.discard(episode_id)
            log.warning("Tradução bilíngue falhou: %s", error)
            if on_error:
                on_error(error)

        tasks.run_async(worker, on_done=done, on_error=failed, pool=self._study_pool)

    def study_segment(self, episode_id: str, segment: TranscriptSegment,
                      context: str = "", *,
                      on_done: Callable[[StudyNote], None],
                      on_error: Callable[[BaseException], None]) -> None:
        """Fetch or generate a cached AI study explanation for a single transcript segment."""
        note_id = make_study_note_id(episode_id, segment.text)
        cached = self.db.get_study_note(note_id)
        if cached is not None and cached.explanation:
            on_done(cached)
            return

        if not self.ai.configured:
            on_error(openrouter.OpenRouterError(
                _("Configure sua chave do OpenRouter nas Preferências para estudar expressões")))
            return

        model = self.ai.study_model
        target_lang = self.ai.target_language

        def worker() -> StudyNote:
            api_key = self.ai.get_api_key()
            if not api_key:
                raise openrouter.OpenRouterError(_("Chave do OpenRouter não encontrada"))
            study, cost = openrouter.explain_phrase(
                api_key, segment.text, context=context, model=model, target_lang=target_lang)
            self.ai.record_usage(cost)
            note = StudyNote(
                id=note_id,
                episode_id=episode_id,
                text=segment.text,
                start=segment.start,
                end=segment.end,
                translation=study.translation or segment.translation,
                explanation=study.to_markdown(),
                saved=cached.saved if cached is not None else False,
                created_at=int(time.time()),
            )
            self.db.save_study_note(note)
            if note.translation and not segment.translation:
                self.db.save_bilingual_translations(episode_id, [(segment, [note.translation])])
            return note

        tasks.run_async(worker, on_done=on_done, on_error=on_error, pool=self._study_pool)

    def _run_review(self, request: Callable[[str], tuple[_ReviewResult | None, float]], *,
                    on_done: Callable[[_ReviewResult], None],
                    on_error: Callable[[BaseException], None]) -> None:
        if not self.ai.configured:
            on_error(openrouter.OpenRouterError(_("Configure sua chave do OpenRouter nas Preferências")))
            return

        def worker() -> _ReviewResult:
            api_key = self.ai.get_api_key()
            if not api_key:
                raise openrouter.OpenRouterError(_("Chave do OpenRouter não encontrada"))
            try:
                result, cost = request(api_key)
            except openrouter.OpenRouterError as error:
                # A malformed completion can still be billed by the provider.
                if error.cost_usd:
                    self.ai.record_usage(error.cost_usd)
                raise
            if cost:
                self.ai.record_usage(cost)
            if not result:
                raise openrouter.OpenRouterError(_("Resposta inválida do OpenRouter"))
            return result

        tasks.run_async(worker, on_done=on_done, on_error=on_error, pool=self._study_pool)

    def generate_flashcards(self, notes: list[StudyNote], *,
                            on_done: Callable[[openrouter.GeneratedCards], None],
                            on_error: Callable[[BaseException], None]) -> None:
        """Return card candidates by local note ID; only the caller may save them."""
        excerpts = {note.id: note.text for note in notes[:openrouter.FLASHCARD_BATCH]}
        request = partial(openrouter.generate_flashcards, excerpts=excerpts,
                          model=self.ai.study_model, target_lang=self.ai.target_language)
        self._run_review(request, on_done=on_done, on_error=on_error)

    def suggest_routine(self, stats: dict[str, int], *,
                        on_done: Callable[[tuple[int, str]], None],
                        on_error: Callable[[BaseException], None]) -> None:
        """Return a suggested new-card limit and plan without changing preferences."""
        request = partial(openrouter.suggest_routine, stats=stats.copy(), model=self.ai.study_model)
        self._run_review(request, on_done=on_done, on_error=on_error)

    def toggle_save_note(self, note: StudyNote) -> StudyNote:
        updated = StudyNote(
            id=note.id,
            episode_id=note.episode_id,
            text=note.text,
            start=note.start,
            end=note.end,
            translation=note.translation,
            explanation=note.explanation,
            saved=not note.saved,
            created_at=note.created_at or int(time.time()),
        )
        self.db.save_study_note(updated)
        return updated

    def shutdown(self) -> None:
        self.stop_live()
        self._pool.shutdown(wait=False, cancel_futures=True)
        self._study_pool.shutdown(wait=False, cancel_futures=True)
