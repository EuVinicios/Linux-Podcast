"""Background transfer of resume positions and completed audio for a paired Mac.

The user agent runs independently of GTK. Neither endpoint needs the keychain.
The only binary payloads are finished PodFlow downloads, streamed one at a
time. A receipt prevents re-downloading a file the user subsequently removed.
"""
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path

if __package__:
    from . import peer
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import peer


def manifest(db):
    state = db.execute("SELECT token FROM peer_state").fetchone()
    rows = db.execute("SELECT id,position,last_played_at FROM episodes WHERE "
                      "last_played_at IS NOT NULL AND played=0 AND position>0 "
                      "ORDER BY last_played_at DESC LIMIT 100")
    recent = [tuple(r) for r in rows]
    files = [r[0] for r in db.execute("SELECT id FROM episodes WHERE download_state='done'")]
    return {"pair": state[0], "recent": recent, "files": files}


def reconcile(db, remote):
    if db.execute("SELECT token FROM peer_state").fetchone()[0] != remote["pair"]:
        raise ValueError("Bibliotecas não pareadas")
    with db:
        db.execute("CREATE TABLE IF NOT EXISTS peer_audio (episode_id TEXT PRIMARY KEY)")
        db.executemany("UPDATE episodes SET position=?,last_played_at=? WHERE id=? AND played=0 "
                       "AND coalesce(last_played_at,0)<? AND coalesce(last_played_at,0)<unixepoch()-10",
                       [(pos, at, eid, at) for eid, pos, at in remote["recent"]])
        return [eid for eid in remote["files"] if not db.execute(
            "SELECT 1 FROM peer_audio WHERE episode_id=? UNION ALL SELECT 1 FROM episodes "
            "WHERE id=? AND download_state IN ('done','queued','downloading')",
            (eid, eid)).fetchone()]


def line(stream, value):
    stream.write(json.dumps(value, separators=(",", ":")).encode() + b"\n")
    stream.flush()


def copy(src, dest, count):
    while count:
        block = src.read(min(count, 256 * 1024))
        if not block:
            raise EOFError("Transferência de áudio incompleta")
        dest.write(block)
        count -= len(block)


def send(db, root, output, requested):
    for eid in requested:
        row = db.execute("SELECT * FROM episodes WHERE id=? AND download_state='done'", (eid,)).fetchone()
        if row is None:
            continue
        path = Path(row["download_path"]).resolve()
        if not path.is_relative_to(root.resolve()) or not path.is_file() or path.stem != eid:
            continue
        size = path.stat().st_size
        if not size or size != row["download_size"]:
            continue
        podcast = db.execute("SELECT * FROM podcasts WHERE id=?", (row["podcast_id"],)).fetchone()
        episode = {k: row[k] for k in row.keys() if not k.startswith("download_")}
        with path.open("rb") as source:
            line(output, [dict(podcast), episode, size, path.suffix])
            copy(source, output, size)
    line(output, None)


def receive(db, root, source, requested):
    while (header := json.loads(source.readline())) is not None:
        podcast, episode, size, ext = header
        eid = episode["id"]
        if (eid not in requested or not re.fullmatch("e[0-9a-f]{24}", eid)
                or not re.fullmatch(r"\.[a-z0-9]{1,8}", ext) or size <= 0):
            raise ValueError("Arquivo inesperado")
        root.mkdir(exist_ok=True, parents=True, mode=0o700)
        target = root / (eid + ext)
        with tempfile.NamedTemporaryFile(dir=root) as temp:
            copy(source, temp, size)
            temp.flush()
            with peer.transaction(db, True):
                peer._put(db, "podcasts", podcast)
                peer._put(db, "episodes", episode)
                if db.execute("UPDATE episodes SET download_state='done',download_path=?,download_size=? "
                              "WHERE id=? AND download_state IN ('','failed')",
                              (str(target), size, eid)).rowcount:
                    os.link(temp.name, target)
                    db.execute("INSERT OR IGNORE INTO peer_audio VALUES (?)", (eid,))


def exchange(db, root, source, output, client):
    # Exchange just the indexes first. Large transfers never hold a DB lock.
    local = manifest(db)
    if client:
        line(output, local)
    wanted = reconcile(db, json.loads(source.readline()))
    if not client:
        line(output, local)
    if client:
        line(output, wanted)
    requested = json.loads(source.readline())
    if not client:
        line(output, wanted)
    if client:
        send(db, root, output, requested)
    receive(db, root, source, wanted)
    if not client:
        send(db, root, output, requested)


def main():
    os.umask(0o077)
    base = Path.home() / ".local/share/podflow"
    path = base / "podflow.db"
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=10)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        settings = {k: json.loads(v) for k, v in db.execute(
            "SELECT key,value FROM settings WHERE key IN ('sync_account','sync_auto')")}
        if not settings.get("sync_auto", True) or not settings.get("sync_account"):
            return
        if sys.argv[1:] == ["--serve"]:
            exchange(db, base / "downloads", sys.stdin.buffer, sys.stdout.buffer, False)
            return
        target = settings["sync_account"].get("tailnet")
        if target:
            from tailnet import ssh
            args = ssh(target)
            args.remove("-C")  # audio is already compressed
            args.append("python3 -I ~/.local/share/podflow/podflow/core/media_sync.py --serve")
            with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
                exchange(db, base / "downloads", proc.stdout, proc.stdin, True)


if __name__ == "__main__":
    main()
