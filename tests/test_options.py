import json
import tempfile
import unittest
from pathlib import Path

from hush.core.options import (Options, build_parser, format_duration, load_settings,
                               options_from_args, parse_duration, parse_hotkey,
                               save_settings, settings_dir)


class DurationTests(unittest.TestCase):
    def test_parses_common_forms(self):
        cases = {"90": 90, "90s": 90, "5m": 300, "1h30m": 5400, "1h 30m": 5400, "2.5 hours": 9000,
                 "3 seconds": 3, "15 minutes": 900, "right away": 0, "0": 0, "1 hour": 3600}
        for text, seconds in cases.items():
            self.assertEqual(parse_duration(text), seconds, text)

    def test_numbers_pass_through(self):
        self.assertEqual(parse_duration(12), 12.0)

    def test_never(self):
        self.assertIsNone(parse_duration("never", allow_never=True))
        self.assertIsNone(parse_duration("", allow_never=True))
        with self.assertRaises(ValueError):
            parse_duration("never")

    def test_rejects_garbage(self):
        for bad in ("soon", "5x", "-5", "m5", "", "5 parsecs", "1,5 hours", "1h30", "10m 5"):
            with self.assertRaises(ValueError, msg=bad):
                parse_duration(bad)
        with self.assertRaises(ValueError):
            parse_duration(-3)

    def test_format(self):
        self.assertEqual(format_duration(None), "never")
        self.assertEqual(format_duration(0), "right away")
        self.assertEqual(format_duration(1), "1 second")
        self.assertEqual(format_duration(5400), "1 hour 30 minutes")
        self.assertEqual(format_duration(0.5), "0.5 seconds")

    def test_format_then_parse_round_trips(self):
        for s in (None, 0, 3, 45, 60, 900, 3600, 5400, 7200):
            self.assertEqual(parse_duration(format_duration(s), allow_never=True), s)


class HotkeyTests(unittest.TestCase):
    def test_parse_and_display(self):
        hk = parse_hotkey(" Ctrl + Alt + Shift + h ")
        self.assertEqual(hk.modifiers, {"ctrl", "alt", "shift"})
        self.assertEqual(hk.key, "h")
        self.assertEqual(str(hk), "Ctrl+Alt+Shift+H")
        self.assertEqual(str(parse_hotkey("win+f12")), "Win+F12")
        self.assertEqual(str(parse_hotkey("control+esc")), "Ctrl+Escape")

    def test_rejects_bad_hotkeys(self):
        for bad in ("h", "shift+h", "ctrl+alt", "ctrl+h+j", "ctrl+ctrl+h", "ctrl+banana", "ctrl++h", "ctrl+f25", "",
                    "ctrl+pause", "ctrl+break", "ctrl+²", "ctrl+é"):
            with self.assertRaises(ValueError, msg=bad):
                parse_hotkey(bad)


class OptionsTests(unittest.TestCase):
    def test_defaults_are_valid(self):
        Options().validate()

    def test_validate_limits(self):
        for bad in (dict(delay=-1), dict(delay=4000), dict(max_duration=0.5), dict(grace=11),
                    dict(hotkey="h"), dict(keep_awake="yes"), dict(monitors_off=1)):
            with self.assertRaises(ValueError, msg=bad):
                Options(**bad).validate()

    def test_from_dict_keeps_good_values_and_drops_bad_ones(self):
        o = Options.from_dict({"delay": 5, "grace": "lots", "hotkey": "h", "max_duration": 600,
                               "keep_awake": False, "surprise": 1})
        self.assertEqual(o.delay, 5)
        self.assertEqual(o.grace, Options().grace)
        self.assertEqual(o.hotkey, Options().hotkey)
        self.assertEqual(o.max_duration, 600)
        self.assertFalse(o.keep_awake)
        self.assertEqual(Options.from_dict("not a dict"), Options())

    def test_from_dict_rejects_booleans_and_strings_for_times(self):
        o = Options.from_dict({"max_duration": True, "delay": "5", "grace": False})
        self.assertEqual(o, Options())
        self.assertIsNone(Options.from_dict({"max_duration": None}).max_duration)


class SettingsFileTests(unittest.TestCase):
    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "sub" / "settings.json"
            opts = Options(delay=3, max_duration=7200, hotkey="ctrl+alt+q", hide_from_capture=False)
            save_settings(path, opts)
            self.assertEqual(load_settings(path), opts)

    def test_missing_or_corrupt_file_gives_defaults(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "settings.json"
            self.assertEqual(load_settings(path), Options())
            path.write_text("{not json", encoding="utf-8")
            self.assertEqual(load_settings(path), Options())
            path.write_text(json.dumps([1, 2]), encoding="utf-8")
            self.assertEqual(load_settings(path), Options())

    def test_settings_dir_per_platform(self):
        home = Path("/home/x")
        self.assertEqual(settings_dir({"APPDATA": r"C:\AD"}, "win32", home), Path(r"C:\AD") / "Hush")
        self.assertEqual(settings_dir({}, "darwin", home), home / "Library" / "Application Support" / "Hush")
        self.assertEqual(settings_dir({}, "linux", home), home / ".config" / "hush")
        self.assertEqual(settings_dir({"XDG_CONFIG_HOME": "/cfg"}, "linux", home), Path("/cfg") / "hush")


class CommandLineTests(unittest.TestCase):
    def parse(self, *argv, base=None):
        return options_from_args(build_parser().parse_args(list(argv)), base)

    def test_no_flags_keep_base(self):
        base = Options(delay=4)
        self.assertEqual(self.parse(base=base), base)

    def test_flags_override(self):
        o = self.parse("--now", "--delay", "5s", "--max", "2h", "--hotkey", "Ctrl+Alt+Q",
                       "--grace", "1", "--allow-sleep", "--show-in-screenshots")
        self.assertEqual((o.delay, o.max_duration, o.hotkey, o.grace, o.keep_awake, o.hide_from_capture),
                         (5, 7200, "ctrl+alt+q", 1, False, False))

    def test_monitors_off_is_on_by_default_and_can_be_switched(self):
        self.assertTrue(self.parse().monitors_off)
        self.assertFalse(self.parse("--keep-monitors-on").monitors_off)
        self.assertTrue(self.parse("--monitors-off", base=Options(monitors_off=False)).monitors_off)
        self.assertTrue(Options.from_dict({"delay": 1}).monitors_off)  # settings saved by 0.1.0
        self.assertFalse(Options.from_dict({"monitors_off": False}).monitors_off)

    def test_max_never_clears_saved_value(self):
        self.assertIsNone(self.parse("--max", "never", base=Options(max_duration=60)).max_duration)

    def test_bad_values_raise(self):
        with self.assertRaises(ValueError):
            self.parse("--delay", "soon")
        with self.assertRaises(ValueError):
            self.parse("--hotkey", "q")

    def test_conflicting_flags_rejected(self):
        with self.assertRaises(SystemExit):
            build_parser().parse_args(["--keep-awake", "--allow-sleep"])


if __name__ == "__main__":
    unittest.main()
