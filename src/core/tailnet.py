"""The Mac opens one short-lived SSH connection to its paired Linux library."""

from __future__ import annotations

import ipaddress
import json
import re
import socket
import sqlite3
import subprocess
import threading
from contextlib import closing, contextmanager

if __package__:
    from . import peer
else:
    import peer


def ssh(target):
    user, _, address = target.partition("@")
    if (not re.fullmatch("[a-zA-Z_][a-zA-Z0-9_.-]*", user)
            or ipaddress.ip_address(address) not in ipaddress.ip_network("100.64.0.0/10")):
        raise ValueError("Endereço Tailscale inválido")
    return ["/usr/bin/ssh", "-T", "-C", "-oBatchMode=yes", "-oStrictHostKeyChecking=yes",
            "-oConnectTimeout=8", "-oServerAliveInterval=10", "-oServerAliveCountMax=2",
            "-oExitOnForwardFailure=yes", target]


def notify(db, changes):
    tables = {t for t, _ in changes}
    if tables.intersection(("study_notes", "review_cards", "settings")):
        db._emit("study-notes-changed")
    if "queue" in tables:
        db._emit("queue-changed")
    if "podcasts" in tables:
        db._emit("subscriptions-changed")
    for table, key in changes:
        if table == "transcript_segments":
            db._emit("transcript-changed", key)
        elif table == "episodes":
            db._emit("episode-changed", key)


@contextmanager
def connection(db, target, server):
    if not target:
        yield server
        return
    if server not in ("http://localhost:8055", "http://127.0.0.1:8055"):
        raise ValueError("Servidor local incompatível")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    args = ssh(target)
    args[-1:-1] = ["-L", f"127.0.0.1:{port}:127.0.0.1:8055"]
    args.append("python3 -I ~/.local/share/podflow/podflow/core/peer.py")
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        timer = threading.Timer(120, proc.kill)
        timer.daemon = True
        timer.start()
        try:
            with closing(sqlite3.connect(db.path, timeout=10)) as local:
                local.execute("PRAGMA foreign_keys=ON")
                sent = local.execute("SELECT sent FROM peer_state").fetchone()[0]
                packet = peer.export(local, sent)
                proc.stdin.write(json.dumps(packet, separators=(",", ":")).encode() + b"\n")
                proc.stdin.flush()
                reply = proc.stdout.readline()
                if not reply:
                    raise ConnectionError("Tailscale / SSH")
                changes = peer.apply(local, json.loads(reply), packet["end"])
            notify(db, changes)
            yield f"http://127.0.0.1:{port}"
        finally:
            timer.cancel()
            proc.terminate()


def watch(db):
    """Refresh open Linux views after the SSH helper commits to the WAL."""
    from gi.repository import GLib

    if not db._one("SELECT 1 FROM sqlite_master WHERE name='peer_state'"):
        return 0
    last = db._one("SELECT coalesce(max(seq),0) FROM peer_changes")[0]
    version = db._one("PRAGMA data_version")[0]
    is_client = bool((db.get_setting("sync_account") or {}).get("tailnet"))

    def poll():
        nonlocal version, last
        current = db._one("PRAGMA data_version")[0]
        if current != version:
            version = current
            db._emit("downloads-changed")
            db._emit("history-changed")
            if is_client:  # the in-process SSH exchange already emits its own signals
                return GLib.SOURCE_CONTINUE
            changes = set()
            for seq, table, item in db._query(
                    "SELECT seq,kind,item FROM peer_changes WHERE seq>? AND local=0 ORDER BY seq", (last,)):
                last = seq
                key = json.loads(item)
                changes.add((table, key[0] if key else ""))
            notify(db, changes)
        return GLib.SOURCE_CONTINUE

    return GLib.timeout_add_seconds(5, poll)
