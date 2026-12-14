import io
import tempfile
import unittest
from pathlib import Path

from hush import __version__
from hush.cli import main
from hush.core.layout import Rect
from hush.core.session import ERROR, INPUT, WakeResult
from hush.gui import confirm_text
from hush.core.options import Options
from hush.platforms import UnsupportedPlatformError, get_backend
from hush.platforms.base import Backend


class FakeBackend(Backend):
    name = "fake"

    def __init__(self, result=None):
        self.result = result or WakeResult(INPUT, "left click", 12.0, 2)
        self.ran_with = None

    def list_monitors(self):
        return [Rect(-1080, -480, 0, 1440), Rect(0, 0, 2560, 1440)]

    def hotkey_available(self, hotkey):
        return True

    def run_overlay(self, options, on_ready=None):
        self.ran_with = options
        if on_ready:
            on_ready(self.list_monitors())
        return self.result


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.out, self.err = io.StringIO(), io.StringIO()
        self.backend = FakeBackend()
        self.slept = []

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *argv):
        return main(list(argv), backend_factory=lambda: self.backend, sleep=self.slept.append,
                    settings_path=self.dir / "settings.json", log_path=self.dir / "hush.log",
                    stdout=self.out, stderr=self.err)

    def test_now_runs_overlay_and_logs(self):
        extra = self.dir / "extra.log"
        code = self.run_cli("--now", "--max", "30m", "--delay", "2s", "--log", str(extra))
        self.assertEqual(code, 0)
        self.assertEqual(self.backend.ran_with.max_duration, 1800)
        self.assertEqual(self.slept, [2.0])
        out = self.out.getvalue()
        self.assertIn("Hushed 2 screens", out)
        self.assertIn("Emergency exit: Ctrl+Alt+Shift+H", out)
        self.assertIn("Woke after 12 seconds: left click.", out)
        for log in (self.dir / "hush.log", extra):
            self.assertIn("left click", log.read_text(encoding="utf-8"))

    def test_error_result_exit_code(self):
        self.backend.result = WakeResult(ERROR, "hotkey taken")
        self.assertEqual(self.run_cli("--now"), 1)
        self.assertIn("Stopped: hotkey taken.", self.err.getvalue())

    def test_list_monitors(self):
        self.assertEqual(self.run_cli("--list-monitors"), 0)
        self.assertIn("Monitor 1: 1080x1920 at (-1080, -480)", self.out.getvalue())
        self.assertIsNone(self.backend.ran_with)

    def test_saved_settings_are_the_base(self):
        (self.dir / "settings.json").write_text('{"hotkey": "ctrl+alt+q"}', encoding="utf-8")
        self.run_cli("--now")
        self.assertEqual(self.backend.ran_with.hotkey, "ctrl+alt+q")

    def test_bad_option_exits_with_usage_error(self):
        with self.assertRaises(SystemExit) as cm:
            self.run_cli("--now", "--hotkey", "q")
        self.assertEqual(cm.exception.code, 2)

    def test_version(self):
        with self.assertRaises(SystemExit):
            import contextlib
            with contextlib.redirect_stdout(self.out):
                self.run_cli("--version")
        self.assertIn(__version__, self.out.getvalue())

    def test_unsupported_platform(self):
        def factory():
            raise UnsupportedPlatformError("not yet")
        code = main(["--now"], backend_factory=factory, settings_path=self.dir / "s.json",
                    log_path=self.dir / "l.log", stdout=self.out, stderr=self.err)
        self.assertEqual(code, 2)
        self.assertIn("not yet", self.err.getvalue())

    def test_get_backend_refuses_other_platforms(self):
        with self.assertRaises(UnsupportedPlatformError):
            get_backend("linux")


class ConfirmTextTests(unittest.TestCase):
    def test_mentions_wake_exit_and_auto_wake(self):
        text = confirm_text(Options(delay=5, max_duration=3600), screens=2)
        self.assertIn("All 2 screens will go black in 5 seconds.", text)
        self.assertIn("Emergency exit: Ctrl+Alt+Shift+H.", text)
        self.assertIn("Auto-wake after 1 hour.", text)
        self.assertIn("won't wake", text)
        self.assertIn("monitors will turn off", text)
        self.assertNotIn("monitors will turn off", confirm_text(Options(monitors_off=False), screens=2))


if __name__ == "__main__":
    unittest.main()
