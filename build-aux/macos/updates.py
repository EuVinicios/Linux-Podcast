"""Send the installed PodFlow package over pinned SSH. No user data in the bundle."""
import fcntl
import gzip
import hashlib
import ipaddress
import json
import os
import plistlib
import shutil
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tempfile
import time

HOME = Path.home()
BASE = HOME / ".local/share/podflow"
STATE = HOME / ".local/state/podflow-mac"
RUNTIME = HOME / "Library/Application Support/PodFlow"
PYTHON = "/opt/homebrew/opt/python@3.14/bin/python3.14"
RECEIVER = "~/.local/lib/podflow-mac/updates.py"
MAX_BYTES = 32 * 1024 * 1024
BUNDLE = "io.github.euvinicios.PodFlow"
NATIVE = {"PodFlow.m", "build.sh", "host.py", "updates.py", "formulae.txt", "app.svg", "symbolic.svg"}
SUFFIXES = (".py", ".json", ".css", ".svg")


def program_file(path):
    if path.parts[:1] == ("_macos",):
        return len(path.parts) == 2 and path.name in NATIVE
    return path.suffix in SUFFIXES


def package(root):
    """Only ship the program under share/podflow/podflow, never its parent."""
    files = {}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if path.is_symlink():
            raise ValueError(f"Link inesperado: {rel}")
        if path.is_file() and program_file(rel) and "__pycache__" not in rel.parts:
            files[rel.as_posix()] = path.read_text("utf-8")
    version = validate(files)
    raw = json.dumps(files, ensure_ascii=False, separators=(",", ":")).encode()
    if len(raw) > MAX_BYTES:
        raise ValueError("Pacote muito grande")
    return version, hashlib.sha256(raw).hexdigest(), gzip.compress(raw, compresslevel=4, mtime=0)


def validate(files):
    for name in files:
        path = PurePosixPath(name)
        if (path.is_absolute() or ".." in path.parts or path.as_posix() != name
                or not program_file(path)):
            raise ValueError("Caminho inválido")
    for name in ("__init__.py", "main.py", "window.py", "core/media_sync.py", "ui/style.css"):
        if not files.get(name):
            raise ValueError(f"Pacote incompleto: {name}")
    if any(name.startswith("_macos/") for name in files):
        if not all(files.get("_macos/" + name) for name in NATIVE):
            raise ValueError("Receita nativa incompleta")
    return read_version(files["config.py"])


def read_version(config):
    version = re.search(r'^VERSION = "([0-9]+(?:\.[0-9]+){2}[^"]*)"$', config, re.M)
    if not version:
        raise ValueError("Versão não encontrada")
    return version[1]


def switch(base, name, release):
    tmp = base / ("." + name + ".new")
    tmp.unlink(missing_ok=True)
    tmp.symlink_to(release.relative_to(base), target_is_directory=True)
    os.replace(tmp, base / name)


def check_runtime(stage):
    # Match the bundled interpreter, without opening a window or reading credentials.
    code = """
import os, sys
from pathlib import Path
for path in Path("src").rglob("*.py"):
    compile(path.read_bytes(), str(path), "exec")
sys.path.insert(0, os.getcwd())
import gi
gi._gi.Repository.get_default().prepend_library_path('/opt/homebrew/lib')
from src import main, window
from gi.repository import Adw, Gst
Gst.init(None)
if Adw.get_minor_version() < 9 or not Gst.ElementFactory.find('playbin3'):
    raise RuntimeError('Dependências do PodFlow indisponíveis')
"""
    env = dict(os.environ, PODFLOW_OFFLINE="1", PODFLOW_SECRETS="file",
               GI_TYPELIB_PATH="/opt/homebrew/lib/girepository-1.0",
               XDG_DATA_DIRS="/opt/homebrew/share:/usr/share")
    subprocess.run([PYTHON, "-IB", "-c", code], cwd=stage, check=True, env=env, timeout=120)


def install(base, digest, stream, check=check_runtime):
    base = base.resolve()  # macOS aliases /var to /private/var, including temporary folders
    with gzip.GzipFile(fileobj=stream) as archive:
        raw = archive.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES or hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("Falha de integridade")
    files = json.loads(raw)
    version = validate(files)
    releases = base / "releases"
    releases.mkdir(parents=True, exist_ok=True, mode=0o700)
    dest = releases / digest
    with tempfile.TemporaryDirectory(dir=releases) as tmp:
        stage = Path(tmp)
        for name, data in files.items():
            if check and name.endswith(".py"):
                compile(data, name, "exec")
            elif name.endswith(".json"):
                json.loads(data)
            path = stage / "src" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(data, encoding="utf-8")
        if check:
            check(stage)
        if not dest.exists():
            stage.rename(dest)
        elif package(dest / "src")[1] != digest:
            raise ValueError("Versão local inconsistente")
    if check is None:
        switch(base, "pending", dest)
        (base / "wake").touch()
    else:
        activate(base, dest)
    return version


def activate(base, dest):
    current = base / "current"
    if current.is_symlink() and current.resolve() != dest:
        switch(base, "previous", current.resolve(strict=True))
    switch(base, "current", dest)


def send(target, force=False):
    user, _, ip = target.partition("@")
    if (not re.fullmatch("[A-Za-z_][A-Za-z0-9_.-]*", user)
            or ipaddress.ip_address(ip) not in ipaddress.ip_network("100.64.0.0/10")):
        raise ValueError("Esperado usuário@IPv4 do Tailscale")
    state = STATE / "delivered"
    # The retry timer may run during a make install or after a failed copy.
    busy = BASE / ".installing"
    completed = BASE / ".installed"
    revision = completed.stat().st_mtime_ns if completed.exists() else None
    if busy.exists():
        return
    version, digest, payload = package(BASE / "podflow")
    if busy.exists() or (completed.exists() and completed.stat().st_mtime_ns != revision):
        return
    marker = f"{target} {digest}"
    if not force and state.is_file() and state.read_text() == marker:
        return
    cmd = ["/usr/bin/ssh", "-T", "-oBatchMode=yes", "-oStrictHostKeyChecking=yes",
           "-oConnectTimeout=8", "-oServerAliveInterval=10", "-oServerAliveCountMax=2",
           target, f"/usr/bin/python3 -IB {RECEIVER} receive {digest}"]
    reply = subprocess.run(cmd, input=payload, stdout=subprocess.PIPE, timeout=155, check=True)
    if reply.stdout.strip() != digest.encode():
        raise RuntimeError("Mac não confirmou o recebimento")
    tmp = state.with_suffix(".new")
    tmp.write_text(marker)
    os.replace(tmp, state)
    print(f"PodFlow {version} recebido no Mac ({digest[:12]})")


def running():
    return subprocess.run(["/usr/bin/pgrep", "-x", "PodFlow"],
                          stdout=subprocess.DEVNULL).returncode != 1


def brew(*args, outdated=False):
    env = dict(os.environ, HOMEBREW_NO_AUTO_UPDATE="1", HOMEBREW_NO_INSTALL_CLEANUP="1",
               HOMEBREW_NO_INSTALLED_DEPENDENTS_CHECK="1", HOMEBREW_NO_ANALYTICS="1",
               HOMEBREW_NO_ENV_HINTS="1", GIT_TERMINAL_PROMPT="0")
    # Keep the app private but let Homebrew use normal package permissions.
    result = subprocess.run(["/opt/homebrew/bin/brew", *args], env=env, umask=0o022,
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            text=True, timeout=1800)
    # With named arguments, 'outdated' returns 1 when upgrades are available.
    if result.returncode and not (outdated and result.returncode == 1):
        result.check_returncode()
    return result.stdout


def dependencies(names):
    brew("update", "--quiet")
    installed = set(brew("list", "--formula", "-1").splitlines())
    missing = [name for name in names if name not in installed]
    if missing and running():
        raise OSError("PodFlow aberto durante a verificação")
    if missing:
        print("Instalando", *missing, flush=True)
        brew("install", "--formula", *missing)
    report = json.loads(brew("outdated", "--json=v2", "--formula", *names, outdated=True))
    upgrades = [item["name"] for item in report["formulae"]
                if item["name"] in names and not item["pinned"]]
    if upgrades and running():
        raise OSError("PodFlow aberto durante a verificação")
    if upgrades:
        print("Atualizando", *upgrades, flush=True)
        brew("upgrade", "--formula", *upgrades)


def fingerprint(recipe, version, names):
    # Changing a stylesheet alone does not require relinking the native host.
    parts = [version, *[str((Path("/opt/homebrew/opt") / name).resolve()) for name in names]]
    for name in sorted(NATIVE):
        parts.extend((name, (recipe / name).read_text("utf-8")))
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def verify(app):
    subprocess.run(["/usr/bin/codesign", "--verify", "--strict", app], check=True)
    proof = RUNTIME / "verified"
    proof.unlink(missing_ok=True)
    nonce = os.urandom(16).hex()
    # LaunchServices provides the user's Keychain context. 'open -W' alone
    # does not report a Python exception in the launched process.
    subprocess.run(["/usr/bin/open", "-gnW", app, "--args", "--verify-build", nonce],
                   check=True, timeout=180)
    if not proof.exists() or proof.read_text() != nonce:
        raise RuntimeError("Falha ao testar o executável e o Chaves")
    proof.unlink()


def build(release, candidate):
    recipe = release / "src/_macos"
    with tempfile.TemporaryDirectory(dir=RUNTIME) as tmp:
        work = Path(tmp)
        shutil.copytree(release / "src", work / "src", ignore=shutil.ignore_patterns("_macos"))
        scripts = work / "build-aux/macos"
        shutil.copytree(recipe, scripts)
        for variant, svg, suffix in (("scalable", "app.svg", ""), ("symbolic", "symbolic.svg", "-symbolic")):
            icons = work / "data/icons/hicolor" / variant / "apps"
            icons.mkdir(parents=True)
            shutil.copyfile(recipe / svg, icons / (BUNDLE + suffix + ".svg"))
        subprocess.run(["/bin/bash", scripts / "build.sh"], check=True, timeout=300, cwd=work)
        candidate.parent.mkdir(exist_ok=True)
        if candidate.exists():
            shutil.rmtree(candidate)
        (work / "PodFlow.app").rename(candidate)


def exchange(a, b):
    # Darwin RENAME_SWAP leaves both complete bundles in place, even on error.
    import ctypes
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.renamex_np(os.fsencode(a), os.fsencode(b), 2):
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))


def maintain():
    os.environ["PATH"] = "/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"
    pending = RUNTIME / "pending"
    checked = RUNTIME / "brew-checked"
    installed = RUNTIME / "native-id"
    staged = RUNTIME / "staging/PodFlow.app"
    ready = RUNTIME / "staging/ready"
    app = HOME / "Applications/PodFlow.app"
    due = not checked.exists() or time.time() - checked.stat().st_mtime >= 86400
    target = pending if pending.exists() else RUNTIME / "current"
    if not target.exists():
        return
    release = target.resolve(strict=True)
    recipe = release / "src/_macos"
    if not recipe.exists():  # Waiting for the first native-capable package.
        return
    names = (recipe / "formulae.txt").read_text().split()
    if not names or any(not re.fullmatch(r"[a-z0-9][a-z0-9@.+_-]*", name) for name in names):
        raise ValueError("Lista de dependências inválida")
    due = due or checked.read_text().split() != names
    if not pending.exists() and not due and app.exists() and installed.exists():
        version = read_version((release / "src/config.py").read_text("utf-8"))
        if installed.read_text() == fingerprint(recipe, version, names):
            return
    busy = running()
    if busy and (not pending.exists() or (ready.exists() and ready.read_text().startswith(release.name + " "))):
        # A closing app also touches wake. Give its process time to exit.
        time.sleep(1)
        busy = running()
        if busy:
            return
    version, digest, _ = package(release / "src")
    if release.parent != RUNTIME / "releases" or digest != release.name:
        raise ValueError("Versão local inconsistente")
    if sys.platform == "darwin":
        due = due or any(not (Path("/opt/homebrew/opt") / name).exists() for name in names)
    failed = False
    if due and not busy:
        try:
            dependencies(names)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            # A working installation can still receive updates without internet.
            print("Homebrew indisponível, nova tentativa agendada:", exc, flush=True)
            failed = True
    check_runtime(release)
    key = fingerprint(recipe, version, names)
    rebuild = not installed.exists() or installed.read_text() != key or not app.exists()
    if rebuild:
        if not (staged.exists() and ready.exists() and ready.read_text() == digest + " " + key):
            ready.unlink(missing_ok=True)
            build(release, staged)
        verify(staged)
        ready.write_text(digest + " " + key)
        if running():
            print("Executável validado. Aguardando o fechamento do PodFlow.")
            return
        ready.unlink()
        if app.exists():
            exchange(app, staged)
        else:
            staged.rename(app)
    try:
        activate(RUNTIME, release)
    except Exception:
        if rebuild and staged.exists():
            exchange(app, staged)
        raise
    if rebuild:
        installed.write_text(key)
        if staged.exists():
            backup = RUNTIME / "PodFlow.previous"
            if backup.exists():
                shutil.rmtree(backup)
            staged.rename(backup)
    if due and not busy and not failed:
        checked.write_text(" ".join(names))
    if pending.exists():
        pending.unlink()
    print(time.strftime("%Y-%m-%d %H:%M"), "PodFlow", version, digest[:12],
          "executável atualizado" if rebuild else "executável mantido", flush=True)


def agent():
    label = BUNDLE + ".updates"
    domain = "gui/" + str(os.getuid())
    path = HOME / "Library/LaunchAgents" / (label + ".plist")
    log = str(HOME / "Library/Logs/PodFlow-updates.log")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(plistlib.dumps(dict(
        Label=label, ProgramArguments=["/usr/bin/python3", "-IB", str(Path(__file__).resolve()), "maintain"],
        StartInterval=300, RunAtLoad=True, ProcessType="Background",
        WatchPaths=[str(RUNTIME / "wake")], StandardOutPath=log, StandardErrorPath=log)))
    command = ["/bin/launchctl"]
    if not subprocess.run(command + ["print", domain + "/" + label], stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL).returncode:
        subprocess.run(command + ["bootout", domain + "/" + label], check=True)
    subprocess.run(command + ["bootstrap", domain, path], check=True)


def main():
    os.umask(0o077)
    action = sys.argv[1]
    base = STATE if action == "send" else RUNTIME
    base.mkdir(parents=True, exist_ok=True)
    with (base / "update.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if action == "receive":
            install(base, sys.argv[2], sys.stdin.buffer, check=None)
            print(sys.argv[2])
        elif action == "agent":
            agent()
        elif action == "maintain":
            maintain()
        elif action == "send":
            send(sys.argv[2], "--force" in sys.argv)
        else:
            raise ValueError(action)


if __name__ == "__main__":
    main()
