"""Entry point for the embedded interpreter inside PodFlow.app."""

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import uuid
from contextlib import closing
from pathlib import Path

import _podflow
import gi

gi._gi.Repository.get_default().prepend_library_path(str(Path(os.environ["GI_TYPELIB_PATH"]).parent))


def credential(*args):
    # Pass secrets only through anonymous pipes, never argv or the environment.
    helper = Path.home() / ".local/lib/podflow-mac/PodFlowKeychain"
    result = subprocess.run([helper], input=json.dumps(args).encode(), stdout=subprocess.PIPE,
                            timeout=15)
    if result.returncode == 3 and (len(args) == 2 or args[2] is None):
        return None
    if result.returncode:
        raise OSError("Não foi possível acessar o Chaves")
    return result.stdout.decode() if len(args) == 2 else None


_podflow.credential = credential


def enroll(target):
    from src import config
    from src.core.tailnet import ssh

    destination = config.db_path()
    if destination.exists():
        raise FileExistsError("Biblioteca já instalada")
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        path = Path(tmp) / "library.db"
        cmd = ssh(target) + ["python3 ~/.local/share/podflow/enroll.py"]
        with subprocess.Popen(cmd, stdout=subprocess.PIPE) as proc:
            password, key = json.loads(proc.stdout.readline())
            with path.open("xb") as f:
                shutil.copyfileobj(proc.stdout, f)
            if proc.wait():
                raise RuntimeError("Transferência incompleta")
        with closing(sqlite3.connect(path)) as db:
            if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or db.execute(
                    "PRAGMA foreign_key_check").fetchone():
                raise RuntimeError("Biblioteca inconsistente")
            account = json.loads(db.execute("SELECT value FROM settings WHERE key='sync_account'").fetchone()[0])
            account.update(tailnet=target, device_id="podflow-" + uuid.uuid4().hex[:10], storage="keyring")
            db.execute("UPDATE settings SET value=? WHERE key='sync_account'", (json.dumps(account),))
            db.commit()
            save_credentials(account, password, key)
        os.link(path, destination)  # refuse to replace a concurrently created library
    print("PodFlow: biblioteca e credenciais verificadas", file=sys.stderr)


def save_credentials(account, password, key):
    for service, name, secret in [(account["server"], account["username"], password),
                                  ("openrouter.ai", "api-key", key)]:
        _podflow.credential(service, name, secret)
        if _podflow.credential(service, name) != secret:
            raise RuntimeError("Falha ao verificar o Chaves")


def run():
    # Resolve once. A running session keeps its own code and resources even
    # when the Linux host publishes a newer release during playback.
    runtime = Path.home() / "Library/Application Support/PodFlow"
    active = runtime / "current"
    if sys.argv[1:2] == ["--verify-build"]:
        import src.config
        from gi.repository import Adw, Gst
        Gst.init(None)
        if Adw.get_minor_version() < 9 or not Gst.ElementFactory.find("playbin3"):
            raise RuntimeError("GStreamer ou Libadwaita indisponível")
        # A removed API key is valid. ACL errors must still abort activation.
        credential("openrouter.ai", "api-key")
        with closing(sqlite3.connect(src.config.db_path().as_uri() + "?mode=ro", uri=True)) as db:
            row = db.execute("SELECT value FROM settings WHERE key='sync_account'").fetchone()
            if row and (account := json.loads(row[0])) and account.get("server"):
                credential(account["server"], account["username"])
        (runtime / "verified").write_text(sys.argv[2])
        return
    if active.is_symlink():
        release = active.resolve(strict=True)
        if release.parent != runtime / "releases":
            raise ValueError("Diretório de atualização inválido")
        sys.path.insert(0, str(release))
    if sys.argv[1:] == ["--check-release"]:
        from src import config
        print(f"PodFlow {config.VERSION} · {config.PKG_DIR.parent.name}", file=sys.stderr)
        return
    if sys.argv[1:2] == ["--pair"]:
        enroll(sys.argv[2])
        return
    if sys.argv[1:] in (["--check-pair"], ["--import-credentials"]):
        import ctypes
        security = ctypes.CDLL("/System/Library/Frameworks/Security.framework/Security")
        security.SecKeychainSetUserInteractionAllowed(False)
        from src import config
        with closing(sqlite3.connect(config.db_path().as_uri() + "?mode=ro", uri=True)) as db:
            account = json.loads(db.execute("SELECT value FROM settings WHERE key='sync_account'").fetchone()[0])
            token = db.execute("SELECT token FROM peer_state").fetchone()[0]
        if sys.argv[1:] == ["--import-credentials"]:
            from src.core.tailnet import ssh
            cmd = ssh(account["tailnet"]) + ["python3 ~/.local/share/podflow/enroll.py --credentials"]
            secrets = subprocess.check_output(cmd, input=(token + "\n").encode(), timeout=30)
            save_credentials(account, *json.loads(secrets))
        if not (_podflow.credential("openrouter.ai", "api-key") and
                _podflow.credential(account["server"], account["username"])):
            raise RuntimeError("Chaves indisponível")
        print("PodFlow: leitura das credenciais confirmada", file=sys.stderr)
        return
    if "--check-host" in sys.argv:
        import src  # noqa: F401
        from gi.repository import Adw, Gst
        Gst.init(None)
        print("GTK", Adw.get_minor_version(), Gst.version(), file=sys.stderr)
        _podflow.credential("diagnostic", "test", "temporary")
        assert _podflow.credential("diagnostic", "test") == "temporary"
        _podflow.credential("diagnostic", "test", None)
        print("Keychain OK", file=sys.stderr)
        return
    from src.main import main
    if _podflow.reduce_motion():
        from gi.repository import Gtk
        Gtk.Settings.get_default().set_property("gtk-enable-animations", False)
    try:
        main()
    finally:
        if (runtime / "pending").exists():
            (runtime / "wake").touch()
