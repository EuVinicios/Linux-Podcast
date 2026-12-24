"""Two-device extension to gPodder, over an already authenticated SSH connection.

Only paired libraries have these triggers. A change counter is local to each
database. The Mac commits both cursors with the received data, so an interrupted
round trip can be replayed. No database lock is held while waiting for SSH.
"""
from __future__ import annotations

import json
import sqlite3
import sys
from contextlib import contextmanager
from pathlib import Path

# Natural keys matter: the same card can have different local integer IDs.
KEYS = {
    "settings": ("key",),
    "podcasts": ("id",),
    "episodes": ("id",),
    "queue": (),
    "transcript_segments": ("episode_id", "start_time"),
    "transcript_chunks": ("episode_id", "chunk_index"),
    "study_notes": ("id",),
    "review_cards": ("note_id", "front"),
}
FIELDS = {
    "settings": ("value",),
    "podcasts": ("last_seen_at",),
    "episodes": ("saved", "saved_at"),
}
PREFERENCES = ("accent", "color_scheme", "interface_language", "following_order",
               "review_daily_new", "review_routine", "rate", "volume", "sidebar_icon_only",
               "ai_stt_model", "ai_study_model", "ai_source_lang", "ai_target_lang",
               "ai_auto_transcribe", "ai_bilingual_default", "last_episode")


@contextmanager
def transaction(db, write=False):
    db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


def pair(db, token):
    """Install before making the initial SQLite backup, never on an unpaired app."""
    with transaction(db, True):
        db.execute("CREATE TABLE peer_state (token TEXT, sent INTEGER DEFAULT 0, "
                   "received INTEGER DEFAULT 0, importing INTEGER DEFAULT 0)")
        db.execute("INSERT INTO peer_state(token) VALUES (?)", (token,))
        db.execute("CREATE TABLE peer_changes (seq INTEGER PRIMARY KEY AUTOINCREMENT, "
                   "kind TEXT, item TEXT, stamp TEXT, local INTEGER, UNIQUE(kind,item))")
        _install_triggers(db)


def refresh_triggers(db):
    """Upgrade paired journals in-place without losing pending changes or cursors."""
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='peer_state'").fetchone():
        with transaction(db, True):
            _install_triggers(db)


def _install_triggers(db):
    for table, keys in KEYS.items():
        for event in ("INSERT", "UPDATE", "DELETE"):
            ref = "OLD" if event == "DELETE" else "NEW"
            key = "json_array(" + ",".join(f"{ref}.{k}" for k in keys) + ")"
            guard = "(SELECT importing FROM peer_state)=0"
            if table == "settings":
                guard += f" AND ({ref}.key IN {PREFERENCES} OR {ref}.key GLOB 'episode_order:*')"
            if table in ("episodes", "podcasts"):
                if event != "UPDATE":
                    continue
                field = FIELDS[table][0]
                guard += f" AND OLD.{field} IS NOT NEW.{field}"
            elif table == "settings" and event == "UPDATE":
                guard += " AND OLD.value IS NOT NEW.value"
            action = event
            if table in ("episodes", "podcasts"):
                action = f"UPDATE OF {field}"
            # An edit made after importing a row wins even if the two clocks
            # show the same millisecond. Preserve the prior stamp as a prefix.
            db.execute(f"DROP TRIGGER IF EXISTS peer_{table}_{event}")
            db.execute(f"""CREATE TRIGGER peer_{table}_{event} AFTER {action} ON {table}
                WHEN {guard} BEGIN
                INSERT INTO peer_changes(kind,item,stamp,local)
                VALUES ('{table}',{key},strftime('%Y%m%d%H%M%f','now')||hex(randomblob(8)),1)
                ON CONFLICT(kind,item) DO UPDATE SET seq=excluded.seq,local=1,
                    stamp=max(peer_changes.stamp||'0',excluded.stamp);
                END""")


def _where(table):
    return " AND ".join(f"{k}=?" for k in KEYS[table])


def _read(db, table, key):
    if table == "queue":
        return [r[0] for r in db.execute("SELECT episode_id FROM queue ORDER BY position")]
    row = db.execute(f"SELECT * FROM {table} WHERE {_where(table)}", key).fetchone()
    if row is None:
        return None
    if table in FIELDS:
        return {f: row[f] for f in FIELDS[table]}
    result = dict(row)
    if table == "review_cards":
        result["history"] = [tuple(r) for r in db.execute(
            "SELECT rated_at,rating,was_new FROM review_log WHERE card_id=?", (result.pop("id"),))]
    return result


def export(db, since):
    db.row_factory = sqlite3.Row
    with transaction(db):
        state = db.execute("SELECT * FROM peer_state").fetchone()
        out = {"token": state["token"], "since": state["received"], "end": since,
               "changes": [], "episodes": {}, "podcasts": {}}
        episodes, podcasts = set(), set()
        for row in db.execute("SELECT * FROM peer_changes WHERE local=1 AND seq>? ORDER BY seq",
                              (since,)):
            table = row["kind"]
            key = json.loads(row["item"])
            data = _read(db, table, key)
            out["changes"].append([table, key, row["stamp"], data])
            out["end"] = row["seq"]
            if table == "queue":
                episodes.update(data)
            elif table == "podcasts":
                podcasts.add(key[0])
            elif table == "episodes" or table.startswith("transcript_"):
                episodes.add(key[0])
            elif table == "study_notes" and data:
                episodes.add(data["episode_id"])
            elif table == "settings" and key == ["last_episode"] and data:
                episodes.add(json.loads(data["value"]))
        for eid in episodes:
            row = db.execute("SELECT * FROM episodes WHERE id=?", (eid,)).fetchone()
            if row:
                out["episodes"][eid] = {k: row[k] for k in row.keys() if not k.startswith("download_")}
                podcasts.add(row["podcast_id"])
        for pid in podcasts:
            row = db.execute("SELECT * FROM podcasts WHERE id=?", (pid,)).fetchone()
            if row:
                out["podcasts"][pid] = dict(row)
        return out


def _put(db, table, values, replace=False):
    # Never interpolate a peer-supplied field name into SQL.
    columns = [r[1] for r in db.execute(f"PRAGMA table_info({table})") if r[1] in values]
    conflict = "DO NOTHING"
    if replace:
        updates = [f"{k}=excluded.{k}" for k in columns if k not in KEYS[table]]
        conflict = "DO UPDATE SET " + ",".join(updates)
    db.execute(f"INSERT INTO {table} ({','.join(columns)}) VALUES "
               f"({','.join('?' for _ in columns)}) ON CONFLICT {conflict}",
               [values[k] for k in columns])


def _merge_card(db, key, data, newer):
    row = db.execute("SELECT id,reps FROM review_cards WHERE note_id=? AND front=?", key).fetchone()
    if data is None:
        if row and newer and not row["reps"]:
            db.execute("DELETE FROM review_cards WHERE id=?", (row["id"],))
        return
    card = dict(data)
    history = card.pop("history")
    card.pop("id", None)
    if not row or (card["reps"], newer) > (row["reps"], False):
        _put(db, "review_cards", card, True)
    cid = db.execute("SELECT id FROM review_cards WHERE note_id=? AND front=?", key).fetchone()[0]
    existing = {tuple(r) for r in db.execute(
        "SELECT rated_at,rating,was_new FROM review_log WHERE card_id=?", (cid,))}
    db.executemany("INSERT INTO review_log VALUES (?,?,?,?)",
                   [(cid, *entry) for entry in history if tuple(entry) not in existing])


def apply(db, packet, sent=None):
    db.row_factory = sqlite3.Row
    changed = set()
    with transaction(db, True):
        state = db.execute("SELECT * FROM peer_state").fetchone()
        if packet["token"] != state["token"]:
            raise ValueError("Bibliotecas não pareadas")
        if packet["changes"]:
            db.execute("UPDATE peer_state SET importing=1")
        for table in ("podcasts", "episodes"):
            for record in packet[table].values():
                _put(db, table, record)
        # A note may have been edited after its cards were created.
        for table, key, stamp, data in sorted(packet["changes"], key=lambda c: list(KEYS).index(c[0])):
            if table == "settings" and key[0] not in PREFERENCES and not key[0].startswith("episode_order:"):
                raise ValueError("Preferência não compartilhada")
            item = db.execute("SELECT json_array(" + ",".join("?" for _ in key) + ")", key).fetchone()[0]
            old = db.execute("SELECT stamp FROM peer_changes WHERE kind=? AND item=?",
                             (table, item)).fetchone()
            newer = not old or stamp > old[0]
            if table == "review_cards":
                _merge_card(db, key, data, newer)
            elif not newer:
                continue
            elif table == "queue":
                db.execute("DELETE FROM queue")
                db.executemany("INSERT INTO queue VALUES (?,?)", [(k, i) for i, k in enumerate(data)])
            elif data is None:
                if table not in ("episodes", "podcasts", "study_notes"):
                    db.execute(f"DELETE FROM {table} WHERE {_where(table)}", key)
            elif table in ("episodes", "podcasts"):
                fields = FIELDS[table]
                db.execute(f"UPDATE {table} SET " + ",".join(f"{k}=?" for k in fields) +
                           " WHERE id=?", [*(data[k] for k in fields), key[0]])
            else:
                _put(db, table, {**data, **dict(zip(KEYS[table], key))}, True)
            if newer:
                db.execute("INSERT OR REPLACE INTO peer_changes(kind,item,stamp,local) VALUES (?,?,?,0)",
                           (table, item, stamp))
            changed.add((table, key[0] if key else ""))
        if packet["changes"] or (sent is not None and sent != state["sent"]):
            db.execute("UPDATE peer_state SET importing=0, received=max(received,?), sent=?",
                       (packet["end"], state["sent"] if sent is None else sent))
    return changed


def serve(path):
    db = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=10)
    db.execute("PRAGMA foreign_keys=ON")
    packet = json.loads(sys.stdin.readline())
    apply(db, packet)
    reply = export(db, packet["since"])
    db.close()
    print(json.dumps(reply, separators=(",", ":")), flush=True)
    sys.stdin.read(1)  # retain the SSH port forward until gPodder is done


if __name__ == "__main__":
    path = Path.home() / ".local/share/podflow/podflow.db"
    if sys.argv[1:] == ["--refresh-triggers"]:
        if path.is_file():
            refresh_triggers(sqlite3.connect(path, timeout=10))
    else:
        serve(path)
