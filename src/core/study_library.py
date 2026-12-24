"""Read-only views of saved phrases, cards and local review activity."""

from __future__ import annotations

import re
import sqlite3
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache
from html import escape
from typing import TYPE_CHECKING

from ..models import StudyNote
from . import review
from .review import Card

if TYPE_CHECKING:
    from .database import Database


@dataclass(frozen=True)
class Activity:
    week: tuple[int, ...]
    streak: int


@dataclass(frozen=True)
class Entry:
    note: StudyNote
    podcast_id: str
    podcast_title: str
    episode_title: str
    card: Card | None
    due: int
    card_count: int


@dataclass(frozen=True)
class Page:
    total: int
    items: list[Entry]


_SOURCE = """FROM study_notes n JOIN episodes e ON e.id = n.episode_id
             JOIN podcasts p ON p.id = e.podcast_id"""
_CARD_FIELDS = """c.id AS card_id, c.front, c.back, c.tip, c.reps, c.ai,
                  c.step, c.days, c.ease, c.due"""
_ORDER = " ORDER BY n.created_at DESC, n.id"
_ACCENTS = re.compile(r"[\u0300-\u036f\u1ab0-\u1aff\u1dc0-\u1dff\ufe20-\ufe2f]")


def _fold(text: str) -> str:
    if text.isascii():
        return text.lower()
    return _ACCENTS.sub("", unicodedata.normalize("NFKD", text).casefold())


def _matches(query: str, *fields: str) -> bool:
    return any(query in _fold(field) for field in fields)


def _filtered(cards: bool, query: str, podcast_id: str, status: str,
              note_id: str = "") -> tuple[str, dict[str, str | int]]:
    source = _SOURCE
    conditions = ["n.saved = 1"]
    params: dict[str, str | int] = {}
    if cards:
        source += " JOIN review_cards c ON c.note_id = n.id"
        if status == "new":
            conditions.append("c.due = 0")
        elif status in ("due", "scheduled"):
            conditions.append("c.due BETWEEN 1 AND :now" if status == "due" else "c.due > :now")
            params["now"] = review._now()
        elif status == "difficult":
            conditions.append("""(SELECT rating FROM review_log WHERE card_id=c.id
                                   ORDER BY rated_at DESC, rowid DESC LIMIT 1) IN (1, 2)""")
        elif status:
            raise ValueError(f"Unknown card status: {status}")
    if podcast_id:
        conditions.append("e.podcast_id = :podcast_id")
        params["podcast_id"] = podcast_id
    if note_id:
        conditions.append("n.id = :note_id")
        params["note_id"] = note_id
    query = _fold(query.strip())
    if query:
        params["query"] = query
        note_match = "study_matches(:query, n.text, n.translation, n.explanation, p.title, e.title)"
        card_match = "study_matches(:query, c.front, c.back, c.tip)"
        if not cards:
            # Keep each matching note once, even if several cards match.
            card_match = f"EXISTS (SELECT 1 FROM review_cards c WHERE c.note_id = n.id AND {card_match})"
        conditions.append(f"({note_match} OR {card_match})")
    return source + " WHERE " + " AND ".join(conditions), params


def _card(row: sqlite3.Row, note: StudyNote) -> Card:
    return Card(row["card_id"], note, row["front"], row["back"], row["tip"], row["reps"],
                bool(row["ai"]), row["step"], row["days"], row["ease"])


class StudyLibrary:
    def __init__(self, db: Database):
        self.db = db
        # SQLite's built-in NOCASE is ASCII-only. Filter before LIMIT without
        # fetching every phrase and card into the UI or storing a second index.
        # A few cached comparisons reuse the same explanation for sibling cards.
        with db._lock:
            match = lru_cache(maxsize=8)(_matches)
            db._conn.create_function("study_matches", -1, match, deterministic=True)

    def podcasts(self) -> list[tuple[str, str]]:
        rows = self.db._query(f"""SELECT DISTINCT p.id, p.title {_SOURCE}
                                  WHERE n.saved = 1 ORDER BY p.title COLLATE NOCASE, p.id""")
        return [(row[0], row[1]) for row in rows]

    def activity(self) -> Activity:
        # Count answers even when a phrase has since been unsaved. Calendar
        # dates, rather than 86400-second bins, also handle both DST changes.
        today = datetime.fromtimestamp(review._now()).date()
        day = timedelta(days=1)
        tomorrow = datetime.combine(today + day, datetime.min.time())
        counts = dict(self.db._query(
            """SELECT date(rated_at, 'unixepoch', 'localtime') AS day, count(*)
               FROM review_log WHERE rated_at < ? GROUP BY day""", (int(tomorrow.timestamp()),),
        ))
        week = tuple(counts.get((today - i * day).isoformat(), 0) for i in range(6, -1, -1))
        cursor = today if week[-1] else today - day
        streak = 0
        while cursor.isoformat() in counts:
            streak += 1
            cursor -= day
        return Activity(week, streak)

    def browse(self, *, cards: bool = False, query: str = "", podcast_id: str = "",
               status: str = "", limit: int = 30, offset: int = 0) -> Page:
        source, params = _filtered(cards, query, podcast_id, status)
        fields = """n.*, p.id AS podcast_id, p.title AS podcast_title, e.title AS episode_title,
                    (SELECT count(*) FROM review_cards r WHERE r.note_id = n.id) AS card_count"""
        order = _ORDER
        if cards:
            fields += ", " + _CARD_FIELDS
            order += ", c.id"
        # One snapshot for the filtered total and page, including empty pages.
        offset = max(0, offset)
        with self.db._tx() as conn:
            total = conn.execute("SELECT count(*) " + source, params).fetchone()[0]
            if offset >= total or limit <= 0:
                return Page(total, [])
            rows = conn.execute(
                f"SELECT {fields} {source}{order} LIMIT :limit OFFSET :offset",
                dict(params, limit=limit, offset=offset),
            ).fetchall()
        items = []
        for row in rows:
            note = self.db._study_note(row)
            items.append(Entry(note, row["podcast_id"], row["podcast_title"], row["episode_title"],
                               _card(row, note) if cards else None, row["due"] if cards else 0,
                               row["card_count"]))
        return Page(total, items)

    def cards(self, *, query: str = "", podcast_id: str = "", status: str = "",
              note_id: str = "") -> list[Card]:
        """All matching cards for practice or export, independent of the daily quota."""
        source, params = _filtered(True, query, podcast_id, status, note_id)
        with self.db._tx() as conn:
            rows = conn.execute(f"SELECT n.*, {_CARD_FIELDS} {source}{_ORDER}, c.id", params)
            return [_card(row, self.db._study_note(row)) for row in rows]


def _html(text: str) -> str:
    # Keep a single TSV record per card. Brackets can trigger Anki's media or
    # LaTeX syntax even when the rest of the text is HTML-escaped.
    text = escape(text).replace("\t", " ").replace("[", "&#91;")
    return "<br>".join(text.splitlines())


def anki_tsv(cards: list[Card]) -> str:
    """Anki Desktop text import: two HTML fields, no source or scheduling metadata."""
    lines = ["#separator:tab", "#html:true"]
    for card in cards:
        front, back = _html(card.front), _html(card.back)
        if front.startswith("#"):  # Anki ignores comment lines.
            front = "&#35;" + front[1:]
        if card.tip:
            back += f"<br><br><i>{_html(card.tip)}</i>"
        context = card.note.text.strip()
        if context and context.casefold() not in (card.front.casefold(), card.back.casefold()):
            back += f"<br><br>“{_html(context)}”"
        lines.append(f"{front}\t{back}")
    return "\n".join(lines) + "\n"
