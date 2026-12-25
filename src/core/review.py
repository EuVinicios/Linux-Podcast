"""Local spaced repetition for saved phrases; no network or model required."""

from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, NamedTuple

from ..models import StudyNote

if TYPE_CHECKING:
    from .database import Database

_DAY = 86400
_LIMIT_KEY = "review_daily_new"
_DEFAULT_LIMIT = 5
_FIRST, _LEARNING, _REVIEW = range(3)
_Content = tuple[str, str, str]


@dataclass(frozen=True)
class Card:
    id: int
    note: StudyNote
    front: str
    back: str
    tip: str
    reps: int
    ai: bool
    step: int
    days: int
    ease: int  # percentage, modified only after graduation


@dataclass(frozen=True)
class Summary:
    total: int
    due: int
    new: int
    unseen: int
    today: int
    lapses: int
    next_due: int
    limit: int


def _unique(cards: list[_Content]) -> list[_Content]:
    result = []
    seen = set()
    for item in cards:
        if not isinstance(item, (list, tuple)) or len(item) != 3:
            continue
        if not all(isinstance(value, str) for value in item):
            continue
        front, back, tip = (value.strip() for value in item)
        key = " ".join(front.casefold().split())
        if not front or not back or key in seen:
            continue
        seen.add(key)
        result.append((front, back, tip))
        if len(result) == 3:
            break
    return result


def study_details(explanation: str) -> tuple[str, list[_Content], str]:
    """Read PhraseStudy.to_markdown, including notes cached in another UI language."""
    summary = []
    vocabulary = []
    grammar = ""
    seen = set()
    for line in explanation.splitlines():
        line = line.strip()
        if line.startswith(("Dica: ", "Tip: ", "Consejo: ")):
            grammar = line.partition(": ")[2]
            continue
        if not line.startswith("• ") or " — " not in line:
            summary.append(line)
            continue
        front, _, back = line[2:].partition(" — ")
        tip = ""
        if back.endswith(")") and " (" in back:
            back, tip = back[:-1].split(" (", 1)
        key = " ".join(front.casefold().split())
        if not key or not back.strip():
            summary.append(line)
        elif key not in seen:
            vocabulary.append((front.strip(), back.strip(), tip.strip()))
            seen.add(key)
    return "\n".join(summary).strip(), vocabulary, grammar


def _local_cards(text: str, translation: str, explanation: str) -> list[_Content]:
    _, vocabulary, _ = study_details(explanation)
    vocabulary.sort(key=lambda item: len(item[0].split()) < 2)  # expressions first
    cards = _unique(vocabulary)
    if cards:
        return cards
    text, translation, explanation = text.strip(), translation.strip(), explanation.strip()
    if translation or explanation:
        return [(text, translation or explanation, explanation if translation else "")]
    # Legacy transcript-only note: ask for the missing word instead of showing
    # a blank answer or inventing a translation.
    word = max(text.split(), key=len, default="")
    return [(text.replace(word, word[:1] + "…"), text, "")] if word else []


def ensure_review_cards(conn: sqlite3.Connection, note_id: str | None = None) -> None:
    """Backfill missing cards on open or for the individual note being saved."""
    sql = """SELECT id, text, translation, explanation FROM study_notes n
             WHERE saved = 1 AND NOT EXISTS (
                 SELECT 1 FROM review_cards WHERE note_id = n.id)"""
    if note_id is not None:
        sql += " AND n.id = ?"
    for row in conn.execute(sql, (note_id,) if note_id is not None else ()):
        cards = _local_cards(row["text"], row["translation"], row["explanation"])
        conn.executemany(
            "INSERT INTO review_cards (note_id, front, back, tip) VALUES (?, ?, ?, ?)",
            [(row["id"], *card) for card in cards],
        )


def _now() -> int:
    return int(time.time())


class _Activity(NamedTuple):
    answers: int
    lapses: int
    introduced: int
    tomorrow: int


def _today(conn: sqlite3.Connection, now: int) -> _Activity:
    # Convert each midnight separately: local days need not be 24 hours long.
    midnight = datetime.combine(datetime.fromtimestamp(now).date(), datetime.min.time())
    tomorrow = int((midnight + timedelta(days=1)).timestamp())
    # Unsaving a note hides its cards, but does not undo today's practice or
    # refund its new-card allowance.
    row = conn.execute(
        """SELECT count(*), coalesce(sum(rating = 1), 0), coalesce(sum(was_new), 0)
           FROM review_log WHERE rated_at >= ? AND rated_at < ?""",
        (int(midnight.timestamp()), tomorrow),
    ).fetchone()
    return _Activity(*row, tomorrow)


class ReviewDeck:
    def __init__(self, db: Database):
        self.db = db

    @property
    def limit(self) -> int:
        value = self.db.get_setting(_LIMIT_KEY, _DEFAULT_LIMIT)
        return value if type(value) is int and 1 <= value <= 30 else _DEFAULT_LIMIT

    def set_limit(self, value: int) -> None:
        self.db.set_setting(_LIMIT_KEY, max(1, min(30, int(value))))

    def summary(self) -> Summary:
        now = _now()
        with self.db._tx() as conn:
            limit = self.limit
            today, lapses, introduced, tomorrow = _today(conn, now)
            total, due, unseen, upcoming = conn.execute(
                """SELECT count(*), count(CASE WHEN c.due BETWEEN 1 AND ? THEN 1 END),
                          count(CASE WHEN c.due = 0 THEN 1 END),
                          min(CASE WHEN c.due > ? THEN c.due END)
                   FROM review_cards c JOIN study_notes n ON n.id = c.note_id
                   WHERE n.saved = 1""", (now, now),
            ).fetchone()
        new = min(unseen, max(0, limit - introduced))
        if unseen > new:
            upcoming = min(upcoming or tomorrow, tomorrow)
        return Summary(total, due, new, unseen, today, lapses, upcoming or 0, limit)

    def next_card(self) -> Card | None:
        now = _now()
        select = """SELECT n.*, c.id AS card_id, c.front, c.back, c.tip, c.ai, c.reps,
                           c.step, c.days, c.ease
                    FROM review_cards c JOIN study_notes n ON n.id = c.note_id
                    WHERE n.saved = 1 AND """
        with self.db._tx() as conn:
            row = conn.execute(select + "c.due BETWEEN 1 AND ? ORDER BY c.due, c.id LIMIT 1",
                               (now,)).fetchone()
            if not row and _today(conn, now).introduced < self.limit:
                row = conn.execute(select + "c.due = 0 ORDER BY c.ai DESC, c.id LIMIT 1").fetchone()
        if not row:
            return None
        return Card(row["card_id"], self.db._study_note(row), row["front"], row["back"],
                    row["tip"], row["reps"], bool(row["ai"]), row["step"], row["days"], row["ease"])

    @staticmethod
    def intervals(card: Card) -> tuple[int, int, int, int]:
        """Seconds for Again, Hard, Good and Easy, shared by preview and commit."""
        if card.step == _FIRST:
            return 60, 5 * 60, 10 * 60, 4 * _DAY
        if card.step == _LEARNING:
            days = max(1, card.days)
            return 60, 10 * 60, days * _DAY, max(4, days * 2) * _DAY
        hard = min(3650, max(card.days + 1, round(card.days * 1.2)))
        good = min(3650, max(hard + 1, round(card.days * card.ease / 100)))
        easy = min(3650, max(good + 1, round(good * 1.3)))
        return 10 * 60, hard * _DAY, good * _DAY, easy * _DAY

    def rate(self, card: Card, rating: int) -> bool:
        if type(rating) is not int or not 1 <= rating <= 4:
            return False
        delay = self.intervals(card)[rating - 1]
        step, days, ease = card.step, card.days, card.ease
        if step == _REVIEW:
            ease = min(300, max(130, ease + (-20, -15, 0, 15)[rating - 1]))
            if rating == 1:
                # Relearn in minutes; on success retain half the prior interval.
                step, days = _LEARNING, max(1, days // 2)
        elif rating == 1:
            step = _FIRST
        elif rating == 3:
            step = _LEARNING
        if delay >= _DAY:
            step, days = _REVIEW, delay // _DAY

        with self.db._tx(immediate=True) as conn:
            now = _now()
            if not card.reps and _today(conn, now).introduced >= self.limit:
                return False
            updated = conn.execute(
                """UPDATE review_cards SET reps = reps + 1, due = ?, step = ?, days = ?, ease = ?
                   WHERE id = ? AND reps = ? AND due <= ? AND EXISTS (
                       SELECT 1 FROM study_notes WHERE id = review_cards.note_id AND saved = 1)""",
                (now + delay, step, days, ease, card.id, card.reps, now),
            )
            if not updated.rowcount:
                return False
            conn.execute("INSERT INTO review_log (card_id, rated_at, rating, was_new) "
                         "VALUES (?, ?, ?, ?)", (card.id, now, rating, int(not card.reps)))
        return True

    def pending_notes(self, limit: int = 5) -> list[StudyNote]:
        rows = self.db._query(
            """SELECT n.* FROM study_notes n WHERE n.saved = 1 AND NOT EXISTS (
                   SELECT 1 FROM review_cards c WHERE c.note_id = n.id AND (c.ai OR c.reps > 0))
               ORDER BY n.created_at DESC, n.id LIMIT ?""", (max(0, min(limit, 5)),),
        )
        return [self.db._study_note(row) for row in rows]

    def add_generated(self, note_id: str, cards: list[_Content]) -> int:
        """Replace untouched local cards once; late AI results cannot erase progress."""
        cards = _unique(cards)
        if not cards:
            return 0
        with self.db._tx(immediate=True) as conn:
            note = conn.execute(
                """SELECT 1 FROM study_notes n WHERE id = ? AND saved = 1 AND NOT EXISTS (
                       SELECT 1 FROM review_cards c WHERE c.note_id = n.id AND (c.ai OR c.reps > 0))""",
                (note_id,),
            ).fetchone()
            if not note:
                return 0
            conn.execute("DELETE FROM review_cards WHERE note_id = ?", (note_id,))
            conn.executemany(
                "INSERT INTO review_cards (note_id, front, back, tip, ai) VALUES (?, ?, ?, ?, 1)",
                [(note_id, *card) for card in cards],
            )
        return len(cards)
