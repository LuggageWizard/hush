"""State of one hush, from going dark to waking up.

Platform backends feed it input events, hotkey presses and clock ticks, and do
what the returned Tick says. Keeping this here means the timing rules are the
same on every platform and are covered by plain unit tests.
"""

from __future__ import annotations

import datetime as _dt
from dataclasses import dataclass, field

from hush.core.options import Options, format_duration
from hush.core.policy import Decision, InputEvent, WakePolicy

# Reasons a hush ends.
INPUT, HOTKEY, TIMEOUT, ERROR = "input", "hotkey", "timeout", "error"


@dataclass
class WakeResult:
    reason: str
    detail: str = ""
    seconds: float = 0.0
    screens: int = 0
    warnings: list = field(default_factory=list)

    def summary(self) -> str:
        took = format_duration(round(self.seconds)) if self.seconds >= 1 else "under a second"
        if self.reason == INPUT:
            return f"Woke after {took}: {self.detail or 'real input'}."
        if self.reason == HOTKEY:
            return f"Woke after {took}: emergency exit hotkey."
        if self.reason == TIMEOUT:
            return f"Woke by itself after {took} (auto-wake)."
        return f"Stopped: {self.detail or 'unknown error'}."


@dataclass(frozen=True)
class Tick:
    hide: bool = False             # take the black windows down
    quit: bool = False             # the hush is over; clean up and return
    rehook: bool = False           # reinstall the input hooks
    check_monitors: bool = False   # look for monitors being added or removed
    raise_windows: bool = False    # put the black windows back on top


class Session:
    def __init__(self, options: Options, now: float, rehook_every: float = 5.0,
                 monitors_every: float = 2.0, raise_every: float = 1.0):
        self.options = options
        self.started_at = now
        self.policy = WakePolicy(now, grace=options.grace)
        self.reason: str | None = None
        self.detail = ""
        self.ended_at: float | None = None
        self._every = {"rehook": rehook_every, "check_monitors": monitors_every,
                       "raise_windows": raise_every}
        self._last = {k: now for k in self._every}

    @property
    def over(self) -> bool:
        return self.reason is not None

    def _end(self, reason: str, now: float, detail: str = "") -> None:
        if self.reason is None:
            self.reason, self.detail, self.ended_at = reason, detail, now

    def on_input(self, event: InputEvent) -> Decision:
        decision = self.policy.decide(event)
        if decision.wake:
            self._end(INPUT, event.time, event.describe())
        return decision

    def on_hotkey(self, now: float) -> None:
        self._end(HOTKEY, now)

    def on_error(self, now: float, detail: str) -> None:
        self._end(ERROR, now, detail)

    def tick(self, now: float) -> Tick:
        limit = self.options.max_duration
        if not self.over and limit is not None and now - self.started_at >= limit:
            self._end(TIMEOUT, now)

        if self.over:
            done = self.reason != INPUT or self.policy.finished(now)
            return Tick(hide=True, quit=done)

        due = {}
        for name, every in self._every.items():
            due[name] = now - self._last[name] >= every
            if due[name]:
                self._last[name] = now
        return Tick(**due)

    def result(self, now: float, screens: int = 0, warnings=None) -> WakeResult:
        end = self.ended_at if self.ended_at is not None else now
        return WakeResult(self.reason or ERROR, self.detail, max(end - self.started_at, 0.0),
                          screens, list(warnings or []))


def log_line(result: WakeResult, when: _dt.datetime | None = None) -> str:
    when = when or _dt.datetime.now()
    return f"{when:%Y-%m-%d %H:%M:%S}  {result.summary()}" + (
        f"  Warnings: {'; '.join(result.warnings)}" if result.warnings else "")


def append_log(path, line: str, keep: int = 500) -> None:
    """Add one line to Hush's own small log, keeping only the newest `keep` lines.

    Only for Hush's log in its settings folder: it rewrites the file (atomically).
    Use append_line for a file the user named.
    """
    import os
    from pathlib import Path
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        lines = []
    lines = (lines + [line])[-keep:]
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def append_line(path, line: str) -> None:
    """Append one line to a file without touching what is already there."""
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(line + "\n")
