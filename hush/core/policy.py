"""Decides which input wakes the screens.

Rules:
  * Input that software injected (scripts, macros, remote tools) never wakes
    the screens and is always passed through untouched.
  * Moving the mouse or turning the wheel never wakes them.
  * A real key press or mouse-button press does, unless it arrives within the
    short grace period right after the screens went dark (so the click or the
    Enter key that started Hush can't end it at once).
  * The press that wakes the screens is swallowed, along with its release, so
    it doesn't also click or type into the app underneath. So are any other
    presses made while the hush is ending (the rest of a key chord).
  * A key that was already down for other apps when the screens went dark is
    never swallowed, so it can't get stuck down.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Kind(Enum):
    KEY_DOWN = "key_down"
    KEY_UP = "key_up"
    BUTTON_DOWN = "button_down"
    BUTTON_UP = "button_up"
    MOVE = "move"
    WHEEL = "wheel"


# Mouse button codes used in InputEvent.code for button events.
LEFT, RIGHT, MIDDLE, X1, X2 = 1, 2, 3, 4, 5
_BUTTON_NAMES = {LEFT: "left click", RIGHT: "right click", MIDDLE: "middle click",
                 X1: "side button click", X2: "side button click"}

_DOWN = {Kind.KEY_DOWN: "key", Kind.BUTTON_DOWN: "button"}
_UP = {Kind.KEY_UP: "key", Kind.BUTTON_UP: "button"}


@dataclass(frozen=True)
class InputEvent:
    kind: Kind
    time: float  # seconds on a monotonic clock
    injected: bool = False
    code: int = 0  # virtual key code for keys, LEFT/RIGHT/... for buttons

    def describe(self) -> str:
        if self.kind in (Kind.BUTTON_DOWN, Kind.BUTTON_UP):
            return _BUTTON_NAMES.get(self.code, "mouse click")
        if self.kind in (Kind.KEY_DOWN, Kind.KEY_UP):
            return "key press"
        return self.kind.value.replace("_", " ")


@dataclass(frozen=True)
class Decision:
    wake: bool = False     # end the hush
    swallow: bool = False  # keep this input from reaching other apps


PASS = Decision()


class WakePolicy:
    def __init__(self, started_at: float, grace: float = 0.5, swallow: bool = True,
                 release_timeout: float = 1.0):
        if grace < 0 or release_timeout < 0:
            raise ValueError("grace and release_timeout can't be negative")
        self.started_at = started_at
        self.grace = grace
        self.swallow = swallow
        self.release_timeout = release_timeout
        self.awake = False
        self.woke_at: float | None = None
        self.wake_event: InputEvent | None = None
        self._pending: set[tuple[str, int]] = set()  # swallowed presses awaiting release
        self._held: set[tuple[str, int]] = set()     # presses that reached apps, not yet released

    def decide(self, event: InputEvent) -> Decision:
        if event.injected:
            return PASS

        if event.kind in _UP:
            key = (_UP[event.kind], event.code)
            if key in self._pending:
                self._pending.discard(key)
                return Decision(swallow=True)
            self._held.discard(key)
            return PASS

        if event.kind not in _DOWN:
            return PASS  # mouse movement and the wheel never wake

        key = (_DOWN[event.kind], event.code)
        # A key that was already down for other apps (pressed before or during
        # the grace period) keeps passing through, repeat and release included,
        # so it can never be left stuck down.
        can_swallow = self.swallow and key not in self._held

        if self.awake:
            # Until the hush has fully ended, swallow every new press too, so the
            # rest of a key chord (e.g. the emergency hotkey) doesn't leak into apps.
            if key in self._pending or can_swallow:
                self._pending.add(key)
                return Decision(swallow=True)
            return PASS

        if event.time - self.started_at < self.grace:
            self._held.add(key)
            return PASS

        self.awake = True
        self.woke_at = event.time
        self.wake_event = event
        if can_swallow:
            self._pending.add(key)
        else:
            self._held.add(key)
        return Decision(wake=True, swallow=can_swallow)

    def finished(self, now: float) -> bool:
        """True once awake and the swallowed press was released (or we gave up waiting)."""
        if not self.awake:
            return False
        return not self._pending or now - self.woke_at >= self.release_timeout
