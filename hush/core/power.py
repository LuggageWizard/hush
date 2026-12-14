"""Puts the monitors themselves into standby during a hush, and brings them back.

A black window still lets light through, because an LCD's backlight stays on. So
each monitor is told to go into standby over DDC/CI, the control channel in the
video cable. A monitor that won't take that command gets its brightness set to 0
instead, and its old brightness back on wake.

This module holds the rules; a platform supplies the displays (see Display). DDC/CI
is slow and can stall, so everything runs on a worker thread, never on the thread
that answers the input hooks.
"""

from __future__ import annotations

import threading
import time

POWER_MODE, BRIGHTNESS = 0xD6, 0x10  # VCP codes
POWER_ON, POWER_STANDBY = 1, 4

READ_TRIES = 3          # DDC/CI reads fail now and then
CHECK_EVERY = 0.7       # seconds between looks at whether a monitor obeyed
CHECKS = 4
WAKE_SETTLE = 3.0       # a monitor still shutting down can miss "on", so keep at it this long
WAKE_RETRY_EVERY = 0.5
WAKE_LIMIT = 12.0       # then give up and say so

HELP = "turn on DDC/CI in the monitor's own menu, or switch off \"Turn the monitors off\" in Hush"


class Display:
    """One monitor that can be controlled. Platforms subclass this; no method may raise."""

    key = ""   # stays the same when the display is opened again
    name = ""  # shown in warnings

    def read(self, code: int) -> int | None:
        """The current value of a VCP code, or None if the monitor didn't answer."""
        raise NotImplementedError

    def write(self, code: int, value: int) -> bool:
        """Set a VCP code. True only means the command was sent."""
        raise NotImplementedError

    def close(self) -> None:
        pass


class _Change:
    """What was done to one display, so it can be undone."""

    def __init__(self, display: Display):
        self.display = display
        self.powered_off_at: float | None = None
        self.brightness: int | None = None  # the original, if it was changed


class MonitorPower:
    """Monitors off on start(), back on after wake(). finish() waits for that."""

    def __init__(self, open_displays, clock=time.monotonic, wait=None, sleep=time.sleep):
        self._open = open_displays
        self._clock, self._sleep = clock, sleep
        self._woken = threading.Event()
        self._wait = wait or self._woken.wait  # sleeps, but returns True at once on wake
        self._changes: list[_Change] = []
        self._opened: list[Display] = []
        self._thread: threading.Thread | None = None
        self.warnings: list[str] = []

    def start(self) -> None:
        # Not a daemon thread: Python must not exit before the monitors are back on.
        self._thread = threading.Thread(target=self._run, name="hush-monitor-power")
        self._thread.start()

    def wake(self) -> None:
        """Start turning the monitors back on. Returns at once; safe to call again."""
        self._woken.set()

    def finish(self, timeout: float = 30.0) -> list[str]:
        """Wake, wait until the monitors are back on, and return any warnings."""
        self.wake()
        if self._thread:
            self._thread.join(timeout)
            if self._thread.is_alive():
                return self.warnings + ["a monitor is slow to turn back on; if it stays dark, "
                                        "press its power button"]
        return list(self.warnings)

    # ---- worker thread

    def _run(self) -> None:
        try:
            try:
                self.turn_off()
            except Exception as exc:
                self.warnings.append(f"couldn't turn the monitors off ({type(exc).__name__}: {exc})")
            self._woken.wait()
            self.turn_on()
        except Exception as exc:
            self.warnings.append(f"couldn't turn the monitors back on ({type(exc).__name__}: {exc}); "
                                 "press the power button on any that stay dark")
        finally:
            for display in self._opened:
                display.close()

    def _open_displays(self) -> list[Display]:
        found = list(self._open())
        self._opened += found
        return found

    def _read(self, display: Display, code: int) -> int | None:
        for _ in range(READ_TRIES):
            value = display.read(code)
            if value is not None:
                return value
        return None

    def turn_off(self) -> None:
        checking, dim = [], []
        for display in self._open_displays():
            if self._woken.is_set():
                return
            change = _Change(display)
            self._changes.append(change)
            mode = self._read(display, POWER_MODE)
            if mode is not None:
                change.powered_off_at = self._clock()  # set first: assume it worked unless shown otherwise
                if display.write(POWER_MODE, POWER_STANDBY):
                    checking.append(change)
                    continue
            dim.append(change)

        # A monitor can accept the command and ignore it, so look again. One that
        # stops answering has gone to sleep.
        for _ in range(CHECKS):
            if not checking or self._wait(CHECK_EVERY):
                break
            checking = [c for c in checking if c.display.read(POWER_MODE) == POWER_ON]
        if self._woken.is_set():
            return
        for change in dim + checking:
            self._dim(change)

    def _dim(self, change: _Change) -> None:
        display = change.display
        level = self._read(display, BRIGHTNESS)
        if level == 0:
            return
        if level is not None:
            change.brightness = level  # kept even if the write fails, so wake always restores it
            if display.write(BRIGHTNESS, 0):
                return
        self.warnings.append(f"{display.name} doesn't take power or brightness commands, so its "
                             f"backlight stayed on; {HELP}")

    def turn_on(self) -> None:
        pending = [c for c in self._changes if c.powered_off_at is not None or c.brightness is not None]
        deadline = self._clock() + WAKE_LIMIT
        while pending:
            pending = [c for c in pending if not self._restore(c)]
            if not pending or self._clock() >= deadline:
                break
            self._sleep(WAKE_RETRY_EVERY)
            self._reopen(pending)
        for change in pending:
            if change.powered_off_at is not None:
                self.warnings.append(f"{change.display.name} didn't confirm that it turned back on; "
                                     "if it's dark, press its power button")
            else:
                self.warnings.append(f"couldn't restore the brightness of {change.display.name}; "
                                     f"it was {change.brightness}")

    def _restore(self, change: _Change) -> bool:
        """One attempt to undo a change. True once the monitor confirms it."""
        display = change.display
        if change.powered_off_at is not None:
            sent = display.write(POWER_MODE, POWER_ON)
            if not sent or display.read(POWER_MODE) != POWER_ON:
                return False
            if self._clock() - change.powered_off_at < WAKE_SETTLE:
                return False
            change.powered_off_at = None
        if change.brightness is not None:
            display.write(BRIGHTNESS, change.brightness)
            if display.read(BRIGHTNESS) != change.brightness:
                return False
            change.brightness = None
        return True

    def _reopen(self, changes: list[_Change]) -> None:
        """Get fresh handles for displays that stopped answering.

        Some monitors drop off the video cable in standby, and Windows then
        forgets the old handle.
        """
        lost = [c for c in changes if c.display.read(POWER_MODE) is None
                and c.display.read(BRIGHTNESS) is None]
        if not lost:
            return
        fresh = {d.key: d for d in self._open_displays()}
        for change in lost:
            change.display = fresh.get(change.display.key, change.display)
