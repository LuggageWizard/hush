"""What every platform backend provides. Mac and Linux backends implement this too."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Callable

from hush.core.layout import Rect
from hush.core.options import Hotkey, Options
from hush.core.session import WakeResult


class UnsupportedPlatformError(RuntimeError):
    pass


class Backend(ABC):
    name = "base"

    @abstractmethod
    def list_monitors(self) -> list[Rect]:
        """The monitors to cover, in physical pixels."""

    @abstractmethod
    def hotkey_available(self, hotkey: Hotkey) -> bool:
        """True if the emergency hotkey can be registered right now."""

    @abstractmethod
    def run_overlay(self, options: Options,
                    on_ready: Callable[[list[Rect]], None] | None = None) -> WakeResult:
        """Black out every monitor and block until the hush ends.

        Must always tear everything down (windows, hooks, hotkey, keep-awake)
        before returning, even when something goes wrong.
        """
