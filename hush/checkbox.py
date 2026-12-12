"""Checkbox pictures for the options window: a checkmark when on, an empty box when off.

Tk's "clam" theme marks a ticked box with a cross, which reads as "off". These
pictures are worked out pixel by pixel, so no image files or extra packages are needed.
"""

from __future__ import annotations

# The checkmark's corners, as fractions of the box size.
TICK = ((0.24, 0.52), (0.43, 0.71), (0.77, 0.31))


def _rgb(color: str) -> tuple[int, int, int]:
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))


def _blend(under, over, amount: float):
    return tuple(round(u + (o - u) * amount) for u, o in zip(under, over))


def _cover(distance: float) -> float:
    """How much of a pixel a shape covers, from the signed distance to its edge."""
    return min(1.0, max(0.0, 0.5 - distance))


def _box_distance(x, y, size, inset, radius) -> float:
    half = size / 2 - inset
    dx = abs(x - size / 2) - half + radius
    dy = abs(y - size / 2) - half + radius
    return (max(dx, 0) ** 2 + max(dy, 0) ** 2) ** 0.5 + min(max(dx, dy), 0) - radius


def _line_distance(x, y, a, b) -> float:
    (ax, ay), (bx, by) = a, b
    along = ((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / ((bx - ax) ** 2 + (by - ay) ** 2)
    along = min(1.0, max(0.0, along))
    return ((x - ax - along * (bx - ax)) ** 2 + (y - ay - along * (by - ay)) ** 2) ** 0.5


def checkbox_pixels(size: int, checked: bool, *, around: str, fill: str, border: str,
                    mark: str) -> list[list[str]]:
    """Rows of "#rrggbb" colors for one checkbox picture."""
    around_c, fill_c, border_c, mark_c = map(_rgb, (around, fill, border, mark))
    radius, edge, stroke = size * 0.2, max(1.0, size / 14), size * 0.07
    points = [(px * size, py * size) for px, py in TICK]
    rows = []
    for row in range(size):
        line = []
        for col in range(size):
            x, y = col + 0.5, row + 0.5
            color = _blend(around_c, border_c, _cover(_box_distance(x, y, size, 0, radius)))
            color = _blend(color, fill_c,
                           _cover(_box_distance(x, y, size, edge, max(0.0, radius - edge))))
            if checked:
                near = min(_line_distance(x, y, points[0], points[1]),
                           _line_distance(x, y, points[1], points[2]))
                color = _blend(color, mark_c, _cover(near - stroke))
            line.append("#%02x%02x%02x" % color)
        rows.append(line)
    return rows


def tk_rows(rows: list[list[str]]) -> str:
    """The same picture in the form tkinter's PhotoImage.put() takes."""
    return " ".join("{" + " ".join(row) + "}" for row in rows)
