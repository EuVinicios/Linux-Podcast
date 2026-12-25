"""Reconcile the shared speech at the edges of progressive STT slices."""

from __future__ import annotations

import re
from dataclasses import replace

from ..models import TranscriptSegment
from ..utils.text import split_translation_phrases, transcript_word_spans

CHUNK_SECONDS = 40.0
OVERLAP_SECONDS = 1.5
_TOKEN = re.compile(r"\w+(?:['’]\w+)*")


def _tokens(text: str) -> list[tuple[str, int]]:
    return [(m[0].casefold().replace('’', "'"), m.start()) for m in _TOKEN.finditer(text)]


def _finished(text: str) -> bool:
    return text.rstrip('"\'”’)]').endswith(('.', '!', '?', '。', '！', '？'))


def _split_pause(seg: TranscriptSegment) -> list[TranscriptSegment]:
    """Older caches may include the beginning of a new sentence after a long pause."""
    if not any(b.start - a.end >= 1.0 for a, b in zip(seg.words, seg.words[1:])):
        return [seg]
    if seg.text != " ".join(w.word for w in seg.words):
        return [seg]
    phrases = split_translation_phrases(seg.text)
    if seg.translation and len(phrases) != len(seg.translation_parts):
        return [seg]
    pieces = []
    start = 0
    for i, phrase in enumerate(phrases):
        end = start + len(phrase.split())
        words = seg.words[start:end]
        if not words:
            return [seg]
        translation = seg.translation_parts[i] if seg.translation else ""
        pieces.append(replace(seg, text=phrase, words=words, start=words[0].start,
                              end=words[-1].end, translation=translation, translation_parts=[]))
        start = end
    return pieces if start == len(seg.words) else [seg]


def readable_segments(segments: list[TranscriptSegment]) -> list[TranscriptSegment]:
    """Rejoin adjacent sentence fragments, including old cache entries, without rewriting them."""
    result: list[TranscriptSegment] = []
    for raw in segments:
        if raw.source != "openrouter":
            result.append(raw)
            continue
        for seg in _split_pause(raw):
            prev = result[-1] if result else None
            if not prev or prev.source != seg.source or prev.speaker != seg.speaker:
                result.append(seg)
                continue
            if prev.start <= seg.start and seg.end <= prev.end:
                # A short duplicate inside the completed reading must not take
                # the highlight away from it. Compare whole words, not substrings.
                short = [t for t, _ in _tokens(seg.text)]
                long = [t for t, _ in _tokens(prev.text)]
                if short and any(long[i:i + len(short)] == short for i in range(len(long))):
                    continue
            if (not _finished(prev.text) and -0.1 <= seg.start - prev.end <= 0.35
                    and seg.end - prev.start <= 15 and len(prev.text) + len(seg.text) <= 260):
                translation = (f"{prev.translation} {seg.translation}"
                               if prev.translation and seg.translation else "")
                result[-1] = replace(prev, end=seg.end, text=f"{prev.text} {seg.text}",
                                     words=prev.words + seg.words, translation=translation,
                                     translation_parts=[])
            else:
                result.append(seg)
    return result


def _shared_words(a: TranscriptSegment, b: TranscriptSegment, complete: bool,
                  aw: list[str], bw: list[str]) -> tuple[int, int]:
    """Return the matching suffix/prefix sizes, allowing for a clipped word."""
    if b.start >= a.end:
        return 0, 0
    for count in range(min(len(aw), len(bw)), 0, -1):
        last = bw[count - 1]
        if (aw[-count:-1] == bw[:count - 1]
                and (aw[-1] == last or (not complete and len(aw[-1]) >= 3
                                       and last.startswith(aw[-1])))):
            return count, count

    # A model may transcribe the clipped word differently on either edge. Anchor
    # the splice on two consecutive, independently timed words in the shared audio.
    if len(aw) != len(a.words) or len(bw) != len(b.words):
        return 0, 0
    for i in range(len(aw) - 2, -1, -1):
        if a.words[i].start < b.start - 0.25:
            break
        for j in range(len(bw) - 1):
            if b.words[j].start > a.end:
                break
            if (aw[i:i + 2] == bw[j:j + 2] and
                    all(abs(a.words[i + k].start - b.words[j + k].start) <= 0.25
                        for k in (0, 1))):
                # Keep the entire right-hand reading when it encloses the fragment.
                if (i == 0 and b.start <= a.start and b.end >= a.end
                        and aw == bw[j:j + len(aw)]):
                    return len(aw), j + len(aw)
                if (i + 2 == len(aw) or (not complete and i + 3 == len(aw)
                                        and j + 3 <= len(bw))):
                    return len(aw) - i, j + len(aw) - i
    return 0, 0


def _join_edge(left: list[TranscriptSegment], right: list[TranscriptSegment]) -> None:
    """Match whole tokens only within shared audio, never a substring or a later repeat."""
    while left and right:
        a, b = left[-1], right[0]
        if b.start > a.end + 0.25 or (a.speaker and b.speaker and a.speaker != b.speaker):
            return
        complete = _finished(a.text)
        at, bt = _tokens(a.text), _tokens(b.text)
        if not at or not bt:
            return
        tail, head = _shared_words(a, b, complete, [t for t, _ in at], [t for t, _ in bt])
        if tail == len(at) and (head < len(bt) or b.end > a.end):
            # A more complete reading of the fragment. Retain the original seek point.
            right[0] = replace(b, start=min(a.start, b.start))
            left.pop()
            continue
        if head == len(bt) and at[-1][0] == bt[-1][0]:
            right.pop(0)
            continue
        if (not complete and b.end - a.start <= 16.0
                and (tail or b.start >= a.end - 0.1 or a.start == b.start)):
            # Preserve all unmatched text, including untimed words and punctuation.
            cut = at[-tail][1] if tail else len(a.text)
            begin = bt[head - tail][1] if head > tail else 0
            following = [w for start, _, w in transcript_word_spans(b) if start >= begin]
            join_time = following[0].start if following else b.start
            words = [w for _, end, w in transcript_word_spans(a)
                     if end <= cut and w.start < join_time]
            left[-1] = replace(a, text=f"{a.text[:cut].rstrip()} {b.text[begin:]}".strip(),
                               start=min(a.start, b.start), end=max(a.end, b.end),
                               words=words + following, translation="", translation_parts=[])
            right.pop(0)
        elif head and head < len(bt):
            # A finished sentence was echoed at the beginning of the next slice.
            cut = bt[head][1]
            words = [w for start, _, w in transcript_word_spans(b) if start >= cut]
            start = words[0].start if words else a.end
            right[0] = replace(b, text=b.text[cut:], start=min(start, b.end - 0.001),
                               words=words, translation="", translation_parts=[])
        return


def merge_chunk(neighbors: list[TranscriptSegment], incoming: list[TranscriptSegment],
                end: float) -> list[TranscriptSegment]:
    """Join in audio order, even after seeking or receiving the next slice first."""
    left = [s for s in neighbors if s.start < end - OVERLAP_SECONDS]
    right = neighbors[len(left):]
    middle = readable_segments(incoming)
    _join_edge(left, middle)
    combined = left + middle
    _join_edge(combined, right)
    # SQLite uses (episode, start) as the key. Never overwrite a distinct line
    # when the provider assigns the same timestamp to two pieces of speech.
    result: list[TranscriptSegment] = []
    for seg in sorted(combined + right, key=lambda s: s.start):
        if result and seg.start == result[-1].start:
            prev = result[-1]
            if prev.text == seg.text:
                result[-1] = max((prev, seg), key=lambda s: s.end)
            else:
                result[-1] = replace(prev, end=max(prev.end, seg.end),
                                     text=f"{prev.text} {seg.text}", translation="",
                                     translation_parts=[], words=prev.words + seg.words)
        else:
            result.append(seg)
    return result
