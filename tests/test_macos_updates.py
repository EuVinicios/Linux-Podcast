"""Exercise the actual release format and atomic activation with no SSH or user data."""

import importlib.util
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("updates", ROOT / "build-aux/macos/updates.py")
updates = importlib.util.module_from_spec(spec)
spec.loader.exec_module(updates)


class UpdateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.app = self.base / "linux/podflow"
        alias = self.base / "alias"
        alias.symlink_to(self.base, target_is_directory=True)
        self.runtime = alias / "mac"
        for name in ("__init__.py", "main.py", "window.py", "core/media_sync.py", "ui/style.css"):
            path = self.app / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_text("# test")
        (self.app / "config.py").write_text('VERSION = "0.10.0"')

    def publish(self, check=lambda _: None):
        version, digest, payload = updates.package(self.app)
        result = updates.install(self.runtime, digest, io.BytesIO(payload), check)
        self.assertEqual(result, version)
        return (self.runtime / "current").resolve(strict=True)

    def test_no_library_or_transient_files(self):
        before = updates.package(self.app)
        (self.app.parent / "credentials.json").write_text("private")
        (self.app.parent / "podflow.db").write_text("private")
        (self.app / "test.pyc").write_text("generated")
        self.assertEqual(before, updates.package(self.app))
        with self.assertRaises(ValueError):
            updates.validate({"../main.py": "invalid"})

    def test_preserves_current_session_and_previous_release(self):
        first = self.publish()
        self.assertEqual(self.publish(), first)
        (self.app / "config.py").write_text('VERSION = "0.10.1"')
        second = self.publish()
        self.assertNotEqual(first, second)
        self.assertEqual((self.runtime / "previous").resolve(), first)
        self.assertEqual((first / "src/config.py").read_text(), 'VERSION = "0.10.0"')
        (self.app / "ui/style.css").write_text("window {}")
        self.assertNotEqual(second, self.publish())

    def test_damaged_release_never_replaces_active_version(self):
        active = self.publish()
        (self.app / "main.py").write_text("bad python!")
        with self.assertRaises(SyntaxError):
            self.publish()
        (self.app / "main.py").write_text("# ok")
        with self.assertRaisesRegex(RuntimeError, "GTK"):
            self.publish(lambda _: (_ for _ in ()).throw(RuntimeError("GTK")))
        _, _, data = updates.package(self.app)
        with self.assertRaises(ValueError):
            updates.install(self.runtime, "0" * 64, io.BytesIO(data))
        self.assertEqual((self.runtime / "current").resolve(), active)

    def test_retry_offline_mac_and_skip_already_acknowledged_version(self):
        with patch.object(updates, "BASE", self.app.parent), patch.object(updates, "STATE", self.base), \
                patch.object(updates.subprocess, "run") as run:
            target = "test@100.64.0.1"
            busy = self.app.parent / ".installing"
            busy.touch()
            updates.send(target)
            run.assert_not_called()
            busy.unlink()
            run.side_effect = TimeoutError()
            with self.assertRaises(TimeoutError):
                updates.send(target)
            self.assertFalse((self.base / "delivered").exists())
            run.side_effect = None
            run.return_value.stdout = updates.package(self.app)[1].encode()
            updates.send(target)
            updates.send(target)
            self.assertEqual(run.call_count, 2)
            self.assertIn("-oStrictHostKeyChecking=yes", run.call_args.args[0])
            with self.assertRaises(ValueError):
                updates.send("unsafe@192.168.1.1")

    def queue(self):
        native = self.app / "_macos"
        native.mkdir(exist_ok=True)
        for name in updates.NATIVE:
            (native / name).write_text("gtk4\n" if name == "formulae.txt" else "# test")
        _, digest, data = updates.package(self.app)
        updates.install(self.runtime, digest, io.BytesIO(data), None)
        return (self.runtime / "pending").resolve(strict=True)

    def simulate_mac(self):
        # Keep Homebrew, the keychain and the real Applications folder out of tests.
        from contextlib import ExitStack
        context = ExitStack()
        self.addCleanup(context.close)
        context.enter_context(patch.dict(updates.os.environ))
        context.enter_context(patch.object(updates, "HOME", self.base))
        context.enter_context(patch.object(updates, "RUNTIME", self.runtime.resolve()))
        for name in ("dependencies", "check_runtime", "running", "build", "verify", "exchange"):
            context.enter_context(patch.object(updates, name))
        updates.running.return_value = False
        updates.build.side_effect = lambda release, candidate: candidate.mkdir(parents=True, exist_ok=True)
        (self.base / "Applications/PodFlow.app").mkdir(parents=True)

    def test_waits_for_exit_and_reuses_verified_build(self):
        self.simulate_mac()
        previous = self.publish()
        release = self.queue()
        updates.running.return_value = True
        updates.maintain()
        updates.maintain()
        updates.dependencies.assert_not_called()
        updates.exchange.assert_not_called()
        self.assertEqual((self.runtime / "current").resolve(), previous)
        updates.running.return_value = False
        updates.maintain()
        updates.maintain()
        updates.build.assert_called_once()
        updates.dependencies.assert_called_once_with(["gtk4"])
        updates.exchange.assert_called_once()
        self.assertEqual((self.runtime / "current").resolve(), release)
        self.assertFalse((self.runtime / "pending").exists())
        (self.app / "ui/style.css").write_text("button {}")
        css = self.queue()
        updates.maintain()
        self.assertEqual((self.runtime / "current").resolve(), css)
        updates.build.assert_called_once()
        (self.app / "config.py").write_text('VERSION = "0.11.0"')
        self.queue()
        updates.maintain()
        self.assertEqual(updates.build.call_count, 2)
        updates.dependencies.assert_called_once()

    def test_failed_candidate_preserves_previous_and_retries(self):
        self.simulate_mac()
        previous = self.publish()
        release = self.queue()
        updates.verify.side_effect = RuntimeError("Chaves")
        with self.assertRaisesRegex(RuntimeError, "Chaves"):
            updates.maintain()
        self.assertEqual((self.runtime / "current").resolve(), previous)
        self.assertEqual((self.runtime / "pending").resolve(), release)
        updates.exchange.assert_not_called()
        updates.verify.side_effect = None
        updates.maintain()
        self.assertEqual((self.runtime / "current").resolve(), release)

    def test_brew_scoped_to_dependencies_respects_pins(self):
        report = '{"formulae":[{"name":"gtk4","pinned":true},{"name":"unrelated","pinned":false},' \
                 '{"name":"python@3.14","pinned":false}]}'
        with patch.object(updates, "running", return_value=False), patch.object(updates, "brew", side_effect=["", "gtk4\npython@3.14", "", report, ""]) as brew:
            updates.dependencies(["gtk4", "python@3.14", "librsvg"])
            brew.assert_any_call("install", "--formula", "librsvg")
            self.assertEqual(brew.call_args.args, ("upgrade", "--formula", "python@3.14"))

    def test_rejects_extra_shell_files_and_incomplete_recipe(self):
        self.queue()
        (self.app / "_macos/private.sh").write_text("not packaged")
        before = updates.package(self.app)
        (self.app / "_macos/private.sh").unlink()
        self.assertEqual(before, updates.package(self.app))
        (self.app / "_macos/PodFlow.m").unlink()
        with self.assertRaisesRegex(ValueError, "incompleta"):
            updates.package(self.app)
