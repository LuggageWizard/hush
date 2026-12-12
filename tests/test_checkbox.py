import unittest

from hush.checkbox import checkbox_pixels, tk_rows

COLORS = dict(around="#181b24", fill="#ffc35c", border="#ffc35c", mark="#16130c")


def dark(color):
    return sum(int(color[i:i + 2], 16) for i in (1, 3, 5)) < 200


class CheckboxTests(unittest.TestCase):
    def test_picture_is_square(self):
        for size in (16, 20, 24, 32):
            rows = checkbox_pixels(size, True, **COLORS)
            self.assertEqual([len(row) for row in rows], [size] * size)

    def test_checked_is_a_checkmark_and_not_a_cross(self):
        size = 32
        rows = checkbox_pixels(size, True, **COLORS)

        def at(x, y):
            return dark(rows[int(y * size)][int(x * size)])

        self.assertTrue(at(0.43, 0.70))   # the low point of the checkmark
        self.assertTrue(at(0.27, 0.54))   # the end of its short arm
        self.assertTrue(at(0.75, 0.34))   # the end of its long arm
        self.assertFalse(at(0.27, 0.30))  # a cross would also reach these two corners
        self.assertFalse(at(0.75, 0.72))

    def test_unchecked_has_no_mark(self):
        rows = checkbox_pixels(32, False, **COLORS)
        self.assertEqual(rows[16][16], COLORS["fill"])
        self.assertFalse(any(dark(c) for row in rows[4:28] for c in row[4:28]))

    def test_tk_rows_format(self):
        self.assertEqual(tk_rows([["#000000", "#ffffff"], ["#111111", "#222222"]]),
                         "{#000000 #ffffff} {#111111 #222222}")


if __name__ == "__main__":
    unittest.main()
