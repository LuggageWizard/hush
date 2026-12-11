"""Monitor rectangles and how the black windows are laid over them.

Coordinates are in physical pixels on the virtual desktop. Monitors to the left
of or above the main one have negative coordinates.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, order=True)
class Rect:
    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top

    @property
    def area(self) -> int:
        return max(self.width, 0) * max(self.height, 0)

    def contains(self, other: "Rect") -> bool:
        return (self.left <= other.left and self.top <= other.top
                and self.right >= other.right and self.bottom >= other.bottom)

    def describe(self) -> str:
        return f"{self.width}x{self.height} at ({self.left}, {self.top})"


def overlay_rects(monitors) -> list[Rect]:
    """One black window per monitor: drop empty rectangles and duplicates
    (mirrored displays report the same area), ordered left to right."""
    return sorted({m for m in monitors if m.area > 0}, key=lambda r: (r.left, r.top, r.right, r.bottom))


def covers(overlays, monitors) -> bool:
    """True when every monitor sits fully inside one of the overlay windows."""
    return all(any(o.contains(m) for o in overlays) for m in monitors if m.area > 0)


def union_bounds(rects):
    rects = [r for r in rects if r.area > 0]
    if not rects:
        return None
    return Rect(min(r.left for r in rects), min(r.top for r in rects),
                max(r.right for r in rects), max(r.bottom for r in rects))


def layout_changed(before, after) -> bool:
    return overlay_rects(before) != overlay_rects(after)
