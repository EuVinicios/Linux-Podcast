"""Linux end of first pairing. Stream once over SSH, never write secrets to disk."""
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import uuid
from contextlib import closing
from pathlib import Path

from podflow.core import peer
from podflow.core.secrets import CredentialStore


def main():
    if not os.environ.get("SSH_CONNECTION") or sys.stdout.isatty():
        raise SystemExit("Apenas pelo instalador via SSH")
    os.umask(0o077)
    root = Path.home() / ".local/share/podflow"
    with closing(sqlite3.connect((root / "podflow.db").as_uri() + "?mode=rw",
                                 uri=True, timeout=10)) as db:
        account = json.loads(db.execute("SELECT value FROM settings WHERE key='sync_account'").fetchone()[0])
        if account["server"] not in ("http://localhost:8055", "http://127.0.0.1:8055"):
            raise SystemExit("Esperado gPodder local na porta 8055")
        store = CredentialStore()
        password = store.lookup(account["server"], account["username"])
        api_key = store.lookup("openrouter.ai", "api-key")
        if not (password and api_key):
            raise SystemExit("Chaveiro indisponível")
        if sys.argv[1:] == ["--credentials"]:
            token = db.execute("SELECT token FROM peer_state").fetchone()[0]
            if sys.stdin.readline().strip() != token:
                raise SystemExit("Bibliotecas não pareadas")
            print(json.dumps([password, api_key]))
            return
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='peer_state'").fetchone():
            backups = root / "backups"
            backups.mkdir(mode=0o700, exist_ok=True)
            with closing(sqlite3.connect(backups / f"pre-mac-{uuid.uuid4().hex[:10]}.db")) as backup:
                db.backup(backup)
            peer.pair(db, uuid.uuid4().hex)
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            path = Path(tmp) / "snapshot.db"
            with closing(sqlite3.connect(path)) as dest:
                db.backup(dest)
                dest.execute("PRAGMA journal_mode=DELETE")
                dest.execute("DELETE FROM sync_actions")
                dest.execute("DELETE FROM settings WHERE key IN ('sync_last','sync_error','sync_subs_since')")
                dest.execute("UPDATE episodes SET download_path='',download_state='',download_size=0 "
                             "WHERE download_state!='' OR download_path!=''")
                dest.execute("DELETE FROM peer_changes")
                dest.execute("UPDATE peer_state SET sent=0,received=0")
                dest.commit()
            print(json.dumps([password, api_key]), flush=True)
            with path.open("rb") as snapshot:
                shutil.copyfileobj(snapshot, sys.stdout.buffer)


if __name__ == "__main__":
    main()
