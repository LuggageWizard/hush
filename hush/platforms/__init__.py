"""Platform backends. Only Windows exists so far; see hush.platforms.base for the interface."""

from __future__ import annotations

import sys

from hush.platforms.base import Backend, UnsupportedPlatformError


def get_backend(platform: str | None = None) -> Backend:
    platform = sys.platform if platform is None else platform
    if platform == "win32":
        from hush.platforms.windows import WindowsBackend
        return WindowsBackend()
    raise UnsupportedPlatformError(
        "Hush runs on Windows for now. Mac and Linux support is planned: "
        "a backend only needs to implement hush.platforms.base.Backend."
    )


__all__ = ["Backend", "UnsupportedPlatformError", "get_backend"]
