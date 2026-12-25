"""Parsers for podcast transcripts: WebVTT, SRT, Podcasting 2.0 JSON, Whisper JSON and text."""

from __future__ import annotations

import html
import json
import math
import re
from bisect import bisect_left
from itertools import accumulate
from typing import Any

from ..models import TranscriptSegment, TranscriptWord
from ..utils.text import split_translation_phrases

_TAG_RE = re.compile(r"<[^>]+>")
_VOICE_RE = re.compile(r"<v(?:\.[^>\s]+)*\s+([^>]+)>", re.I)
_TIME_RE = re.compile(
    r"(?:(\d{1,3}):)?(\d{2}):(\d{2})[.,](\d{1,3})"
)
_CUE_LINE_RE = re.compile(
    r"^\s*((?:\d{1,3}:)?\d{2}:\d{2}[.,]\d{1,3})\s*-->\s*((?:\d{1,3}:)?\d{2}:\d{2}[.,]\d{1,3})"
)


def _parse_timestamp(value: str) -> float | None:
    match = _TIME_RE.search(value.strip())
    if not match:
        return None
    hours = int(match.group(1) or 0)
    minutes = int(match.group(2))
    seconds = int(match.group(3))
    millis_str = match.group(4).ljust(3, "0")[:3]
    millis = int(millis_str)
    return hours * 3600.0 + minutes * 60.0 + seconds + millis / 1000.0


def _clean_cue_text(raw: str) -> tuple[str, str]:
    """Strip VTT/SRT markup and extract optional `<v Speaker>` voice tag."""
    speaker = ""
    voice = _VOICE_RE.search(raw)
    if voice:
        speaker = html.unescape(voice.group(1)).strip()
    text = _TAG_RE.sub("", raw)
    text = html.unescape(text)
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    joined = " ".join(lines)
    joined = re.sub(r"\s+", " ", joined).strip()
    if not speaker and ": " in joined:
        prefix, rest = joined.split(": ", 1)
        if 1 <= len(prefix) <= 32 and prefix.replace(" ", "").replace("-", "").isalpha():
            # Only split obvious "Speaker Name: text" prefixes when capitalized.
            if prefix[0].isupper() and not any(ch in prefix for ch in ".!?"):
                speaker = prefix.strip()
                joined = rest.strip()
    return joined, speaker


def parse_vtt_or_srt(text: str, *, source: str = "rss") -> list[TranscriptSegment]:
    """Parse WebVTT or SubRip (SRT) captions into ordered transcript segments."""
    text = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    blocks = re.split(r"\n{2,}", text)
    segments: list[TranscriptSegment] = []

    for block in blocks:
        lines = [line for line in block.split("\n") if line.strip()]
        if not lines:
            continue
        first_upper = lines[0].strip().upper()
        if first_upper.startswith(("WEBVTT", "NOTE", "STYLE", "REGION")):
            continue

        cue_idx = -1
        match = None
        for idx, line in enumerate(lines[:2]):
            m = _CUE_LINE_RE.match(line)
            if m:
                cue_idx = idx
                match = m
                break
        if match is None:
            continue

        start = _parse_timestamp(match.group(1))
        end = _parse_timestamp(match.group(2))
        if start is None or end is None:
            continue
        if end < start:
            end = start

        body = "\n".join(lines[cue_idx + 1:])
        cleaned, speaker = _clean_cue_text(body)
        if not cleaned:
            continue
        segments.append(TranscriptSegment(
            start=round(start, 3),
            end=round(max(end, start + 0.2), 3),
            text=cleaned,
            speaker=speaker,
            source=source,
        ))

    segments.sort(key=lambda s: s.start)
    return segments


def _float(value: Any, default: float = 0.0) -> float:
    if isinstance(value, bool):
        return default
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return number if math.isfinite(number) else default


def first_duration(*values: Any) -> float:
    """Pick the first usable duration; providers sometimes send zero or NaN."""
    for value in values:
        seconds = _float(value)
        if seconds > 0:
            return seconds
    return 0.0


def _read_words(raw: Any, limit: float) -> tuple[list[TranscriptWord], str]:
    """Keep untimed tokens in the fallback text, not in the highlight timings."""
    words: list[TranscriptWord] = []
    tokens: list[str] = []
    if isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                continue
            token = str(item.get("word") or item.get("text") or "").strip()
            if not token:
                continue
            tokens.append(token)
            start = _float(item.get("start"), -1.0)
            end = _float(item.get("end"), -1.0)
            if limit:
                end = min(end, limit)
            if 0 <= start < end:
                words.append(TranscriptWord(token, start, end))
    words.sort(key=lambda w: w.start)
    if len(words) == len(tokens):
        tokens = [w.word for w in words]
    return words, re.sub(r"\s+([.,!?;:])", r"\1", " ".join(tokens))


def parse_json_transcript(payload: Any, *, offset: float = 0.0,
                          source: str = "rss", duration: float = 0.0) -> list[TranscriptSegment]:
    """Parse Podcasting 2.0 JSON transcript or OpenAI/OpenRouter verbose_json."""
    if isinstance(payload, (bytes, bytearray)):
        payload = json.loads(payload.decode("utf-8", errors="replace"))
    elif isinstance(payload, str):
        payload = json.loads(payload)

    data = payload if isinstance(payload, dict) else {}
    raw = payload if isinstance(payload, list) else data.get("segments")
    if not isinstance(raw, list):
        raw = data.get("results")
    items = [item for item in raw if isinstance(item, dict)] if isinstance(raw, list) else []
    usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
    # Only the actual WAV gives a hard limit. RSS episode metadata and billed
    # seconds can be approximate and must not truncate valid timestamps.
    limit = first_duration(duration) if source == "openrouter" else 0.0
    top_words, words_text = _read_words(data.get("words"), limit)
    duration = first_duration(duration, data.get("duration"), usage.get("seconds"),
                              top_words[-1].end if top_words else 0.0)
    word_starts = [w.start for w in top_words]
    plain = str(data.get("text") or "").strip()

    # Work entirely in clip time. In particular, a missing end is relative to
    # the local start, not to an already offset playback position.
    segments: list[TranscriptSegment] = []
    for i, item in enumerate(items):
        words, tokens = _read_words(item.get("words"), limit)
        raw_text = str(item.get("body") or item.get("text") or "").strip()
        if not raw_text:
            raw_text = plain if len(items) == 1 and plain else tokens
        cleaned = re.sub(r"\s+", " ", html.unescape(_TAG_RE.sub("", raw_text))).strip()
        if not cleaned:
            continue
        complete = bool(words) and _words_match(cleaned.split(), words)
        start = _float(item.get("startTime", item.get("start")), -1.0)
        if start < 0 or (limit and start >= limit):
            start = words[0].start if complete else (segments[-1].end if segments else 0.0)
        if limit and start >= limit:
            # No audio remains for an extra cue. Keep the trailing text rather
            # than creating a zero-length cue beyond the end of the slice.
            segments[-1].text += " " + cleaned
            continue
        following = items[i + 1] if i + 1 < len(items) else {}
        next_start = _float(following.get("startTime", following.get("start")))
        end = _float(item.get("endTime", item.get("end")))
        if end <= start:
            # A partial list may stop well before the final spoken sentence.
            end = words[-1].end if complete else next_start
            if end <= start:
                span = (duration - start) / (len(items) - i) if duration > start else 2.0
                end = start + span
                if words:
                    end = max(end, words[-1].end)
        if limit:
            end = min(end, limit)
        if top_words and not complete:
            # Half-open intervals avoid attaching a boundary word to both cues.
            until = next_start if start < next_start < end else end
            shared = top_words[bisect_left(word_starts, start):bisect_left(word_starts, until)]
            if not words or (len(shared) > len(words) and _words_match(cleaned.split(), shared)):
                words = shared
        speaker = str(item.get("speaker") or "").strip()
        cue = TranscriptSegment(start, end, cleaned, speaker=speaker, words=words, source=source)
        if words:
            segments.extend(_group_words_into_segments(cue))
        elif end - start > 14.0 or len(cleaned) > 220:
            segments.extend(split_plain_text(cleaned, start_offset=start, duration=end - start,
                                             speaker=speaker, source=source))
        else:
            segments.append(cue)

    if not segments:
        text = plain or words_text
        if top_words:
            cue = TranscriptSegment(0.0, duration, text, words=top_words, source=source)
            segments = _group_words_into_segments(cue, words_only=True)
        else:
            segments = split_plain_text(text, duration=duration or 30.0, source=source)

    offset = _float(offset)
    for seg in segments:
        seg.start = round(offset + seg.start, 3)
        seg.end = round(offset + seg.end, 3)
        seg.words = [TranscriptWord(w.word, round(offset + w.start, 3), round(offset + w.end, 3))
                     for w in seg.words]
    segments.sort(key=lambda s: s.start)
    return segments


def _words_match(tokens: list[str], words: list[TranscriptWord]) -> bool:
    return len(tokens) == len(words) and all(
        re.sub(r"\W", "", token).casefold() == re.sub(r"\W", "", word.word).casefold()
        for token, word in zip(tokens, words))


def _group_words_into_segments(cue: TranscriptSegment, *,
                               words_only: bool = False) -> list[TranscriptSegment]:
    """Split only when word boundaries map safely onto the supplied text."""
    tokens = cue.text.split()
    words = cue.words
    if not _words_match(tokens, words):
        # Partial word lists are still useful for highlighting. They are not a
        # replacement for the transcript (or a reliable basis for cutting it).
        return [cue]

    phrases = split_translation_phrases(cue.text, clauses=False)
    breaks = set(accumulate(len(phrase.split()) for phrase in phrases))
    breaks.add(len(words))
    segments: list[TranscriptSegment] = []
    first = 0
    for i, word in enumerate(words, 1):
        pause = i < len(words) and words[i].start - word.end >= 1.0
        if i not in breaks and not pause:
            if i - first < 22 and word.end - words[first].start < 9.0:
                continue
            # Prefer an imminent phrase boundary to a short, orphaned tail.
            if any(i + n in breaks for n in (1, 2, 3)):
                continue
        if first == 0 and i == len(words) and not words_only:
            return [cue]  # Preserve the provider's explicit short-cue timestamps.
        segments.append(TranscriptSegment(
            start=words[first].start,
            end=word.end,
            text=" ".join(tokens[first:i]),
            speaker=cue.speaker,
            words=words[first:i],
            source=cue.source,
        ))
        first = i
    return segments


def split_plain_text(text: str, *, start_offset: float = 0.0, duration: float = 30.0,
                     speaker: str = "", source: str = "rss") -> list[TranscriptSegment]:
    """Split untimed text into proportional sentences so it remains navigable."""
    text = text.lstrip("\ufeff").strip()
    if not text:
        return []
    parts = [phrase for paragraph in re.split(r"\n{2,}", text)
             for phrase in split_translation_phrases(re.sub(r"\s+", " ", paragraph))]
    if not parts:
        return []

    total_chars = sum(len(p) for p in parts) or 1
    total_dur = first_duration(duration) or len(parts) * 3.0
    cursor = start_offset = _float(start_offset)
    chars = 0
    segments: list[TranscriptSegment] = []
    for part in parts:
        chars += len(part)
        end = start_offset + total_dur * (chars / total_chars)
        segments.append(TranscriptSegment(
            start=round(cursor, 3),
            end=round(end, 3),
            text=part,
            speaker=speaker,
            source=source,
        ))
        cursor = end
    return segments


def parse_transcript(data: bytes, mime_type: str = "", url: str = "",
                     duration: float = 0.0, *, source: str = "rss") -> list[TranscriptSegment]:
    """Auto-detect format (VTT, SRT, JSON, plain text) and parse into segments."""
    mime = (mime_type or "").lower().split(";")[0].strip()
    lower_url = (url or "").lower().split("?")[0]
    text = data.decode("utf-8", errors="replace").lstrip("\ufeff")
    stripped = text.lstrip()

    if mime == "application/json" or lower_url.endswith(".json") or stripped.startswith(("{", "[")):
        try:
            return parse_json_transcript(stripped, source=source, duration=duration)
        except ValueError:
            pass

    if (mime in ("text/vtt", "application/x-subrip", "application/srt", "text/srt")
            or lower_url.endswith((".vtt", ".srt"))
            or stripped.upper().startswith("WEBVTT")
            or _CUE_LINE_RE.search(stripped[:600])):
        parsed = parse_vtt_or_srt(text, source=source)
        if parsed:
            return parsed

    return split_plain_text(text, duration=duration, source=source)
