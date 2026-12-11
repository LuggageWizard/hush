import struct
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import make_icon  # noqa: E402

ASSETS = ROOT / "hush" / "assets"


class IconTests(unittest.TestCase):
    def test_render_corners_transparent_centre_bright(self):
        rows = make_icon.render(32)
        self.assertEqual(len(rows), 32)
        self.assertEqual(rows[0][0][3], 0)  # transparent corner
        r, g, b, a = rows[int(0.43 * 32)][16]  # the glowing dot
        self.assertEqual(a, 255)
        self.assertGreater(r, 200)

    def test_png_signature_and_size(self):
        data = make_icon.png_bytes(make_icon.render(16))
        self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual(struct.unpack(">II", data[16:24]), (16, 16))

    def test_shipped_ico_has_all_sizes(self):
        data = (ASSETS / "hush.ico").read_bytes()
        reserved, kind, count = struct.unpack("<HHH", data[:6])
        self.assertEqual((reserved, kind), (0, 1))
        sizes = []
        for i in range(count):
            w, h, _, _, planes, bpp, size, offset = struct.unpack("<BBBBHHII", data[6 + 16 * i: 22 + 16 * i])
            self.assertEqual(bpp, 32)
            self.assertLessEqual(offset + size, len(data))
            sizes.append(w or 256)
        self.assertEqual(sorted(sizes), sorted(make_icon.ICO_SIZES))

    def test_svg_is_valid_xml(self):
        for path in (ASSETS / "hush.svg", ROOT / "docs" / "icon.svg"):
            root = ET.parse(path).getroot()
            self.assertTrue(root.tag.endswith("svg"), path)


if __name__ == "__main__":
    unittest.main()
