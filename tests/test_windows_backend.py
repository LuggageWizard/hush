"""Checks for the Windows backend that don't put anything on screen."""

import ctypes
import sys
import unittest

from hush.core.options import parse_hotkey
from hush.core.policy import LEFT, MIDDLE, RIGHT, X1, X2, Kind

if sys.platform == "win32":
    from hush.platforms import windows as w
    from hush.platforms import windows_ddc as ddc


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class TranslateTests(unittest.TestCase):
    def test_struct_sizes_match_win32(self):
        ptr = ctypes.sizeof(ctypes.c_void_p)
        self.assertEqual(ctypes.sizeof(w.KBDLLHOOKSTRUCT), 24 if ptr == 8 else 20)
        self.assertEqual(ctypes.sizeof(w.MSLLHOOKSTRUCT), 32 if ptr == 8 else 24)
        self.assertEqual(ctypes.sizeof(ddc.PHYSICAL_MONITOR), ptr + 256)
        self.assertEqual(ctypes.sizeof(ddc.MONITORINFOEXW), 104)

    def test_real_and_injected_keys(self):
        real = w.keyboard_event(w.WM_KEYDOWN, 0x41, 0, 1.0)
        self.assertEqual((real.kind, real.injected, real.code), (Kind.KEY_DOWN, False, 0x41))
        self.assertTrue(w.keyboard_event(w.WM_KEYDOWN, 0x41, w.LLKHF_INJECTED, 1.0).injected)
        self.assertTrue(w.keyboard_event(w.WM_KEYUP, 0x41, w.LLKHF_LOWER_IL_INJECTED, 1.0).injected)
        self.assertEqual(w.keyboard_event(w.WM_SYSKEYUP, 0x12, 0, 1.0).kind, Kind.KEY_UP)
        self.assertIsNone(w.keyboard_event(0x9999, 0, 0, 1.0))

    def test_real_and_injected_mouse(self):
        cases = {w.WM_LBUTTONDOWN: (Kind.BUTTON_DOWN, LEFT), w.WM_RBUTTONUP: (Kind.BUTTON_UP, RIGHT),
                 w.WM_MBUTTONDOWN: (Kind.BUTTON_DOWN, MIDDLE), w.WM_MOUSEMOVE: (Kind.MOVE, 0),
                 w.WM_MOUSEWHEEL: (Kind.WHEEL, 0)}
        for msg, (kind, code) in cases.items():
            e = w.mouse_event(msg, 0, 0, 2.0)
            self.assertEqual((e.kind, e.code, e.injected), (kind, code, False))
        self.assertTrue(w.mouse_event(w.WM_LBUTTONDOWN, w.LLMHF_INJECTED, 0, 2.0).injected)
        self.assertTrue(w.mouse_event(w.WM_LBUTTONDOWN, w.LLMHF_LOWER_IL_INJECTED, 0, 2.0).injected)
        self.assertEqual(w.mouse_event(w.WM_XBUTTONDOWN, 0, 1 << 16, 2.0).code, X1)
        self.assertEqual(w.mouse_event(w.WM_XBUTTONDOWN, 0, 2 << 16, 2.0).code, X2)

    def test_hotkey_codes(self):
        mods, vk = w.hotkey_codes(parse_hotkey("ctrl+alt+shift+h"))
        self.assertEqual(mods, w.MOD_CONTROL | w.MOD_ALT | w.MOD_SHIFT | w.MOD_NOREPEAT)
        self.assertEqual(vk, ord("H"))
        self.assertEqual(w.hotkey_codes(parse_hotkey("win+f12"))[1], 0x7B)
        self.assertEqual(w.hotkey_codes(parse_hotkey("alt+pause"))[1], 0x13)
        self.assertEqual(w.hotkey_codes(parse_hotkey("ctrl+7"))[1], ord("7"))

    def test_list_monitors_returns_real_rects(self):
        rects = w.WindowsBackend().list_monitors()
        self.assertTrue(rects)
        for r in rects:
            self.assertGreater(r.width, 0)
            self.assertGreater(r.height, 0)

    def test_open_displays_only_looks(self):
        displays = ddc.open_displays()  # may be empty, e.g. on a virtual machine
        self.assertEqual(len({d.key for d in displays}), len(displays))
        for d in displays:
            d.close()
            d.close()  # twice is fine


if __name__ == "__main__":
    unittest.main()
