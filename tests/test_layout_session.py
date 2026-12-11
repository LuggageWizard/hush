import os
import tempfile
import unittest
from pathlib import Path

from hush.core.layout import Rect, covers, layout_changed, overlay_rects, union_bounds
from hush.core.options import Options
from hush.core.policy import LEFT, InputEvent, Kind
from hush.core.session import (ERROR, HOTKEY, INPUT, TIMEOUT, Session, WakeResult, append_line,
                               append_log, log_line)

MAIN = Rect(0, 0, 2560, 1440)
PORTRAIT_LEFT = Rect(-1080, -480, 0, 1440)  # a portrait monitor left of the main one


class LayoutTests(unittest.TestCase):
    def test_one_window_per_monitor_left_to_right(self):
        self.assertEqual(overlay_rects([MAIN, PORTRAIT_LEFT]), [PORTRAIT_LEFT, MAIN])

    def test_negative_coordinates_and_size(self):
        self.assertEqual((PORTRAIT_LEFT.width, PORTRAIT_LEFT.height), (1080, 1920))
        self.assertEqual(PORTRAIT_LEFT.describe(), "1080x1920 at (-1080, -480)")

    def test_mirrored_and_empty_monitors_dropped(self):
        self.assertEqual(overlay_rects([MAIN, MAIN, Rect(5, 5, 5, 9)]), [MAIN])

    def test_covers(self):
        mons = [MAIN, PORTRAIT_LEFT]
        self.assertTrue(covers(overlay_rects(mons), mons))
        self.assertFalse(covers([MAIN], mons))
        self.assertFalse(covers([Rect(0, 0, 2559, 1440)], [MAIN]))

    def test_union_and_change(self):
        self.assertEqual(union_bounds([MAIN, PORTRAIT_LEFT]), Rect(-1080, -480, 2560, 1440))
        self.assertIsNone(union_bounds([]))
        self.assertFalse(layout_changed([MAIN, PORTRAIT_LEFT], [PORTRAIT_LEFT, MAIN]))
        self.assertTrue(layout_changed([MAIN, PORTRAIT_LEFT], [MAIN]))


def click(t, injected=False, kind=Kind.BUTTON_DOWN):
    return InputEvent(kind, t, injected, LEFT)


class SessionTests(unittest.TestCase):
    def test_real_click_ends_after_release(self):
        s = Session(Options(), now=0)
        self.assertFalse(s.tick(0.2).hide)
        self.assertTrue(s.on_input(click(2)).wake)
        t = s.tick(2.05)
        self.assertTrue(t.hide)
        self.assertFalse(t.quit)  # still waiting to swallow the release
        s.on_input(click(2.1, kind=Kind.BUTTON_UP))
        self.assertTrue(s.tick(2.15).quit)
        r = s.result(3)
        self.assertEqual((r.reason, r.detail, r.seconds), (INPUT, "left click", 2))
        self.assertEqual(r.summary(), "Woke after 2 seconds: left click.")

    def test_injected_click_keeps_it_dark(self):
        s = Session(Options(), now=0)
        self.assertFalse(s.on_input(click(5, injected=True)).wake)
        self.assertFalse(s.tick(6).hide)
        self.assertFalse(s.over)

    def test_hotkey_ends_immediately(self):
        s = Session(Options(), now=0)
        s.on_hotkey(3)
        self.assertEqual(s.tick(3), s.tick(3.1))
        self.assertTrue(s.tick(3).quit)
        self.assertEqual(s.result(4).reason, HOTKEY)

    def test_auto_wake(self):
        s = Session(Options(max_duration=60), now=10)
        self.assertFalse(s.tick(69).quit)
        t = s.tick(70)
        self.assertTrue(t.hide and t.quit)
        r = s.result(70)
        self.assertEqual((r.reason, r.seconds), (TIMEOUT, 60))
        self.assertEqual(r.summary(), "Woke by itself after 1 minute (auto-wake).")

    def test_first_reason_wins(self):
        s = Session(Options(), now=0)
        s.on_hotkey(1)
        s.on_input(click(2))
        self.assertEqual(s.result(3).reason, HOTKEY)

    def test_periodic_jobs(self):
        s = Session(Options(), now=0, rehook_every=5, monitors_every=2, raise_every=1)
        t = s.tick(1.0)
        self.assertTrue(t.raise_windows)
        self.assertFalse(t.rehook or t.check_monitors)
        self.assertTrue(s.tick(2.0).check_monitors)
        self.assertTrue(s.tick(5.0).rehook)
        self.assertFalse(s.tick(5.1).rehook)

    def test_error_result(self):
        s = Session(Options(), now=0)
        s.on_error(1, "boom")
        self.assertTrue(s.tick(1).quit)
        self.assertEqual(s.result(1).summary(), "Stopped: boom.")
        self.assertEqual(Session(Options(), now=0).result(1).reason, ERROR)


class LogTests(unittest.TestCase):
    def test_log_keeps_newest_lines(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "x" / "hush.log"
            for i in range(7):
                append_log(path, f"line {i}", keep=3)
            self.assertEqual(path.read_text(encoding="utf-8").splitlines(), ["line 4", "line 5", "line 6"])

    def test_own_log_survives_non_utf8_content(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "hush.log"
            path.write_bytes(b"old \xff\xfe line\n")
            append_log(path, "new")
            self.assertEqual(path.read_text(encoding="utf-8").splitlines()[-1], "new")

    def test_user_log_is_only_appended_to(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "mine.log"
            path.write_bytes(b"".join(b"line %d\n" % i for i in range(800)) + b"\xff\n")
            append_line(path, "new")
            data = path.read_bytes()
            self.assertTrue(data.startswith(b"line 0\n"))
            self.assertTrue(data.endswith(b"\xff\nnew" + os.linesep.encode()))

    def test_log_line_includes_warnings(self):
        line = log_line(WakeResult(INPUT, "key press", 61, warnings=["w1"]))
        self.assertIn("Woke after 1 minute 1 second: key press.", line)
        self.assertIn("Warnings: w1", line)


if __name__ == "__main__":
    unittest.main()
