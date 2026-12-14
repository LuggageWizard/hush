"""Options, their text formats, the command line, and saved settings."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import asdict, dataclass, fields, replace
from pathlib import Path

from hush import APP_NAME, __version__

# ---------------------------------------------------------------- durations

_UNITS = {
    "s": 1, "sec": 1, "secs": 1, "second": 1, "seconds": 1,
    "m": 60, "min": 60, "mins": 60, "minute": 60, "minutes": 60,
    "h": 3600, "hr": 3600, "hrs": 3600, "hour": 3600, "hours": 3600,
}
_PART = re.compile(r"(\d+(?:\.\d+)?)\s*([a-z]*)")
NEVER_WORDS = {"never", "off", "none", "no"}
NOW_WORDS = {"now", "right away", "immediately"}


def parse_duration(text, allow_never: bool = False):
    """Parse '90', '90s', '5m', '1h30m', '2.5 hours', 'right away' into seconds.

    With allow_never, 'never' / 'off' / '' give None.
    """
    if isinstance(text, (int, float)) and not isinstance(text, bool):
        if text < 0:
            raise ValueError("a time can't be negative")
        return float(text)
    s = str(text).strip().lower()
    if allow_never and (s == "" or s in NEVER_WORDS):
        return None
    if s in NOW_WORDS:
        return 0.0
    if not s:
        raise ValueError("enter a time such as 5s, 10m or 1h")
    if "," in s:
        raise ValueError(f"can't read the time {text!r}; use a dot for decimals (1.5h) and no commas")
    total, pos, parts = 0.0, 0, 0
    while pos < len(s):
        if s[pos] == " ":
            pos += 1
            continue
        m = _PART.match(s, pos)
        if not m or m.end() == pos:
            raise ValueError(f"can't read the time {text!r}; use something like 5s, 10m or 1h30m")
        number, unit = float(m.group(1)), m.group(2)
        if not unit and parts:
            raise ValueError(f"the time {text!r} needs a unit after every number, e.g. 1h30m")
        unit = unit or "s"
        if unit not in _UNITS:
            raise ValueError(f"unknown time unit {unit!r} in {text!r}; use s, m or h")
        total += number * _UNITS[unit]
        pos, parts = m.end(), parts + 1
    return total


def format_duration(seconds) -> str:
    """Readable form of a number of seconds: 0 -> 'right away', None -> 'never'."""
    if seconds is None:
        return "never"
    if seconds == 0:
        return "right away"
    if seconds < 60 and seconds != int(seconds):
        return f"{seconds:g} seconds"
    seconds = int(round(seconds))
    h, rest = divmod(seconds, 3600)
    m, s = divmod(rest, 60)
    parts = []
    if h:
        parts.append(f"{h} hour" + ("s" if h != 1 else ""))
    if m:
        parts.append(f"{m} minute" + ("s" if m != 1 else ""))
    if s:
        parts.append(f"{s} second" + ("s" if s != 1 else ""))
    return " ".join(parts)


# ------------------------------------------------------------------ hotkeys

MODIFIERS = ("ctrl", "alt", "shift", "win")
_MOD_ALIASES = {"control": "ctrl", "ctl": "ctrl", "option": "alt", "opt": "alt",
                "super": "win", "meta": "win", "cmd": "win", "command": "win", "windows": "win"}
NAMED_KEYS = ("pause", "scrolllock", "insert", "delete", "home", "end", "pageup", "pagedown",
              "space", "backspace", "tab", "enter", "escape")
_KEY_ALIASES = {"del": "delete", "ins": "insert", "pgup": "pageup", "pgdn": "pagedown",
                "esc": "escape", "return": "enter", "break": "pause"}


def _is_key(name: str) -> bool:
    if len(name) == 1 and name.isascii() and name.isalnum():
        return True
    if re.fullmatch(r"f([1-9]|1[0-9]|2[0-4])", name):
        return True
    return name in NAMED_KEYS


@dataclass(frozen=True)
class Hotkey:
    modifiers: frozenset
    key: str  # 'h', '7', 'f12', 'pause', ...

    def __str__(self) -> str:
        mods = [m.capitalize() for m in MODIFIERS if m in self.modifiers]
        key = self.key.upper() if len(self.key) == 1 or self.key.startswith("f") else self.key.capitalize()
        return "+".join(mods + [key])


def parse_hotkey(text: str) -> Hotkey:
    parts = [p.strip().lower() for p in str(text).split("+")]
    if not parts or any(not p for p in parts):
        raise ValueError(f"can't read the hotkey {text!r}; use something like ctrl+alt+shift+h")
    mods, keys = set(), []
    for p in parts:
        p = _MOD_ALIASES.get(p, p)
        p = _KEY_ALIASES.get(p, p)
        if p in MODIFIERS:
            if p in mods:
                raise ValueError(f"{p} appears twice in the hotkey {text!r}")
            mods.add(p)
        elif _is_key(p):
            keys.append(p)
        else:
            raise ValueError(f"unknown key {p!r} in the hotkey {text!r}")
    if len(keys) != 1:
        raise ValueError(f"the hotkey {text!r} needs exactly one key besides ctrl/alt/shift/win")
    if not mods & {"ctrl", "alt", "win"}:
        raise ValueError(f"the hotkey {text!r} needs ctrl, alt or win, so normal typing can't trigger it")
    if keys[0] == "pause" and "ctrl" in mods:
        raise ValueError("Windows sends Ctrl+Pause as Break, so it can't be a hotkey; pick another key")
    return Hotkey(frozenset(mods), keys[0])


# ------------------------------------------------------------------ options

MAX_DELAY = 3600.0            # 1 hour
MAX_AUTO_WAKE = 7 * 24 * 3600.0
MAX_GRACE = 10.0


@dataclass(frozen=True)
class Options:
    delay: float = 0.0                # seconds to wait before going dark
    max_duration: float | None = None  # wake by itself after this many seconds
    grace: float = 0.5                # ignore presses this soon after going dark
    hotkey: str = "ctrl+alt+shift+h"  # emergency exit
    keep_awake: bool = True           # stop the PC sleeping while hushed
    hide_from_capture: bool = True    # leave the black screens out of screenshots
    monitors_off: bool = True         # put the monitors themselves into standby

    def validate(self) -> "Options":
        if not 0 <= self.delay <= MAX_DELAY:
            raise ValueError("the delay must be between 0 and 1 hour")
        if self.max_duration is not None and not 1 <= self.max_duration <= MAX_AUTO_WAKE:
            raise ValueError("auto-wake must be between 1 second and 7 days, or never")
        if not 0 <= self.grace <= MAX_GRACE:
            raise ValueError("the grace period must be between 0 and 10 seconds")
        parse_hotkey(self.hotkey)
        for name in ("keep_awake", "hide_from_capture", "monitors_off"):
            if not isinstance(getattr(self, name), bool):
                raise ValueError(f"{name} must be true or false")
        return self

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data) -> "Options":
        """Build options from saved data; any missing or bad value falls back to its default."""
        opts = cls()
        if not isinstance(data, dict):
            return opts
        for f in fields(cls):
            if f.name not in data:
                continue
            try:
                candidate = replace(opts, **{f.name: data[f.name]})
                value = data[f.name]
                if f.name in ("delay", "grace", "max_duration") and value is not None \
                        and (isinstance(value, bool) or not isinstance(value, (int, float))):
                    raise ValueError
                candidate.validate()
            except (TypeError, ValueError):
                continue
            opts = candidate
        return opts


# ----------------------------------------------------------------- settings

def settings_dir(env=None, platform: str | None = None, home: Path | None = None) -> Path:
    env = os.environ if env is None else env
    platform = sys.platform if platform is None else platform
    home = Path.home() if home is None else home
    if platform == "win32":
        base = env.get("APPDATA")
        return Path(base) / APP_NAME if base else home / "AppData" / "Roaming" / APP_NAME
    if platform == "darwin":
        return home / "Library" / "Application Support" / APP_NAME
    base = env.get("XDG_CONFIG_HOME")
    return (Path(base) if base else home / ".config") / APP_NAME.lower()


def settings_file(**kw) -> Path:
    return settings_dir(**kw) / "settings.json"


def log_file(**kw) -> Path:
    return settings_dir(**kw) / "hush.log"


def load_settings(path: Path) -> Options:
    try:
        with open(path, encoding="utf-8") as fh:
            return Options.from_dict(json.load(fh))
    except (OSError, ValueError):
        return Options()


def save_settings(path: Path, options: Options) -> None:
    options.validate()
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(options.to_dict(), fh, indent=2)
    os.replace(tmp, path)


# -------------------------------------------------------------- command line

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="hush",
        description="Black out every screen while automations keep running. "
                    "A real click or key press wakes the screens; automation input doesn't. "
                    "With no options, opens the Hush window.",
    )
    p.add_argument("--now", action="store_true",
                   help="go dark right away, without the window or the confirm step")
    p.add_argument("--delay", metavar="TIME", help="wait this long before going dark, e.g. 5s")
    p.add_argument("--max", dest="max_duration", metavar="TIME",
                   help="wake by itself after this long, e.g. 2h; 'never' to turn off")
    p.add_argument("--hotkey", metavar="KEYS",
                   help="emergency exit hotkey (default ctrl+alt+shift+h)")
    p.add_argument("--grace", metavar="TIME",
                   help="ignore clicks and keys for this long after going dark (default 0.5s)")
    awake = p.add_mutually_exclusive_group()
    awake.add_argument("--keep-awake", dest="keep_awake", action="store_true", default=None,
                       help="stop the PC from sleeping while hushed (default)")
    awake.add_argument("--allow-sleep", dest="keep_awake", action="store_false",
                       help="let the PC sleep as usual")
    cap = p.add_mutually_exclusive_group()
    cap.add_argument("--hide-from-capture", dest="hide_from_capture", action="store_true", default=None,
                     help="leave the black screens out of screenshots and recordings (default)")
    cap.add_argument("--show-in-screenshots", dest="hide_from_capture", action="store_false",
                     help="let screenshots and recordings see the black screens")
    power = p.add_mutually_exclusive_group()
    power.add_argument("--monitors-off", dest="monitors_off", action="store_true", default=None,
                       help="put the monitors into standby while hushed, over DDC/CI (default)")
    power.add_argument("--keep-monitors-on", dest="monitors_off", action="store_false",
                       help="only show black; leave the monitors' power and brightness alone")
    p.add_argument("--list-monitors", action="store_true", help="list the monitors Hush will cover, then exit")
    p.add_argument("--log", metavar="FILE", help="also append the wake reason to this file")
    p.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    return p


def options_from_args(args, base: Options | None = None) -> Options:
    """Apply command-line values on top of base (the saved settings)."""
    opts = base or Options()
    changes = {}
    if args.delay is not None:
        changes["delay"] = parse_duration(args.delay)
    if args.max_duration is not None:
        changes["max_duration"] = parse_duration(args.max_duration, allow_never=True)
    if args.grace is not None:
        changes["grace"] = parse_duration(args.grace)
    if args.hotkey is not None:
        parse_hotkey(args.hotkey)
        changes["hotkey"] = args.hotkey.strip().lower()
    if args.keep_awake is not None:
        changes["keep_awake"] = args.keep_awake
    if args.hide_from_capture is not None:
        changes["hide_from_capture"] = args.hide_from_capture
    if args.monitors_off is not None:
        changes["monitors_off"] = args.monitors_off
    return replace(opts, **changes).validate()
