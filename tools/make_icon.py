"""Draw the Hush icon (a dark screen with a small glowing dot) and write it as
.ico and .png files. Pure Python, no image libraries needed.

    python tools/make_icon.py            # writes hush/assets/hush.ico, hush-48.png, hush-256.png
"""

from __future__ import annotations

import math
import struct
import sys
import zlib
from pathlib import Path

ICO_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)

BEZEL = (58, 64, 79)
STAND = (46, 51, 64)
SCREEN = (7, 9, 14)
GLOW = (255, 190, 92)
DOT = (255, 228, 160)


def _clamp(v: float) -> float:
    return 0.0 if v < 0 else 1.0 if v > 1 else v


def _round_rect_sdf(x, y, cx, cy, hw, hh, r):
    qx, qy = abs(x - cx) - hw + r, abs(y - cy) - hh + r
    outside = math.hypot(max(qx, 0.0), max(qy, 0.0))
    return outside + min(max(qx, qy), 0.0) - r


def _over(dst, color, alpha):
    """Paint `color` at `alpha` over the straight-alpha RGBA pixel dst."""
    if alpha <= 0:
        return dst
    r, g, b, a = dst
    out_a = alpha + a * (1 - alpha)
    if out_a <= 0:
        return (0.0, 0.0, 0.0, 0.0)
    mix = lambda c, d: (c * alpha + d * a * (1 - alpha)) / out_a
    return (mix(color[0], r), mix(color[1], g), mix(color[2], b), out_a)


def render(size: int) -> list[list[tuple[int, int, int, int]]]:
    """RGBA rows for a square icon of `size` pixels."""
    px = 1.0 / size                          # one pixel in unit coordinates
    bezel = max(0.045, 1.0 * px)             # at least one pixel of frame
    dot_r = max(0.05, 0.9 * px)
    glow_r = max(0.11, 2.2 * px)
    cx, cy = 0.5, 0.43                       # screen centre
    hw, hh = 0.45, 0.32                      # screen half size (with frame)
    rows = []
    for j in range(size):
        y = (j + 0.5) * px
        row = []
        for i in range(size):
            x = (i + 0.5) * px
            p = (0.0, 0.0, 0.0, 0.0)
            # stand: neck and foot
            neck = _round_rect_sdf(x, y, 0.5, 0.80, 0.055, 0.06, 0.0)
            foot = _round_rect_sdf(x, y, 0.5, 0.875, 0.21, 0.03, 0.03)
            p = _over(p, STAND, _clamp(0.5 - min(neck, foot) / px))
            # frame, then the dark screen inside it
            p = _over(p, BEZEL, _clamp(0.5 - _round_rect_sdf(x, y, cx, cy, hw, hh, 0.07) / px))
            inner = _clamp(0.5 - _round_rect_sdf(x, y, cx, cy, hw - bezel, hh - bezel, 0.045) / px)
            p = _over(p, SCREEN, inner)
            # soft glow and the bright dot, only on the screen
            d = math.hypot(x - cx, y - cy)
            p = _over(p, GLOW, inner * 0.55 * math.exp(-(d / glow_r) ** 2))
            p = _over(p, DOT, inner * _clamp(0.5 - (d - dot_r) / px))
            row.append(tuple(int(round(c)) for c in p[:3]) + (int(round(p[3] * 255)),))
        rows.append(row)
    return rows


def png_bytes(rows) -> bytes:
    h, w = len(rows), len(rows[0])
    raw = b"".join(b"\x00" + bytes(v for px in row for v in px) for row in rows)

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def _dib_bytes(rows) -> bytes:
    """Classic 32-bit icon image (BGRA, bottom-up, plus an empty AND mask)."""
    h, w = len(rows), len(rows[0])
    header = struct.pack("<IiiHHIIiiII", 40, w, h * 2, 1, 32, 0, 0, 0, 0, 0, 0)
    pixels = b"".join(bytes((b, g, r, a)) for row in reversed(rows) for (r, g, b, a) in row)
    mask_row = ((w + 31) // 32) * 4
    return header + pixels + b"\x00" * (mask_row * h)


def ico_bytes(sizes=ICO_SIZES) -> bytes:
    images = []
    for s in sizes:
        rows = render(s)
        images.append((s, png_bytes(rows) if s >= 256 else _dib_bytes(rows)))
    out = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    for s, data in images:
        out += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    return out + b"".join(data for _, data in images)


def main(out_dir=None) -> int:
    out = Path(out_dir) if out_dir else Path(__file__).resolve().parent.parent / "hush" / "assets"
    out.mkdir(parents=True, exist_ok=True)
    (out / "hush.ico").write_bytes(ico_bytes())
    (out / "hush-48.png").write_bytes(png_bytes(render(48)))
    (out / "hush-256.png").write_bytes(png_bytes(render(256)))
    print(f"Wrote hush.ico, hush-48.png and hush-256.png to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else None))
