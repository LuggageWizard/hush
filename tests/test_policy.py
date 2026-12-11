import unittest

from hush.core.policy import LEFT, RIGHT, X2, Decision, InputEvent, Kind, WakePolicy


def ev(kind, t, injected=False, code=0):
    return InputEvent(kind, t, injected, code)


class WakePolicyTests(unittest.TestCase):
    def setUp(self):
        self.p = WakePolicy(started_at=100.0, grace=0.5)

    def test_injected_click_and_key_never_wake_or_get_swallowed(self):
        for kind in (Kind.BUTTON_DOWN, Kind.BUTTON_UP, Kind.KEY_DOWN, Kind.KEY_UP):
            self.assertEqual(self.p.decide(ev(kind, 105, injected=True, code=LEFT)), Decision())
        self.assertFalse(self.p.awake)

    def test_mouse_move_and_wheel_never_wake(self):
        self.assertEqual(self.p.decide(ev(Kind.MOVE, 105)), Decision())
        self.assertEqual(self.p.decide(ev(Kind.WHEEL, 105)), Decision())
        self.assertFalse(self.p.awake)

    def test_real_click_wakes_and_is_swallowed(self):
        d = self.p.decide(ev(Kind.BUTTON_DOWN, 105, code=LEFT))
        self.assertEqual(d, Decision(wake=True, swallow=True))
        self.assertTrue(self.p.awake)
        self.assertEqual(self.p.wake_event.describe(), "left click")

    def test_real_key_wakes(self):
        d = self.p.decide(ev(Kind.KEY_DOWN, 101, code=0x41))
        self.assertTrue(d.wake)
        self.assertEqual(self.p.wake_event.describe(), "key press")

    def test_input_during_grace_period_is_ignored(self):
        self.assertEqual(self.p.decide(ev(Kind.KEY_DOWN, 100.2, code=13)), Decision())
        self.assertFalse(self.p.awake)
        self.assertTrue(self.p.decide(ev(Kind.KEY_DOWN, 100.5, code=13)).wake)

    def test_release_of_key_pressed_before_hush_passes_through(self):
        # e.g. the Enter key that confirmed the hush is released after it starts
        self.assertEqual(self.p.decide(ev(Kind.KEY_UP, 100.1, code=13)), Decision())

    def test_release_of_wake_press_is_swallowed_once(self):
        self.p.decide(ev(Kind.BUTTON_DOWN, 105, code=RIGHT))
        self.assertEqual(self.p.decide(ev(Kind.BUTTON_UP, 105.1, code=RIGHT)), Decision(swallow=True))
        self.assertEqual(self.p.decide(ev(Kind.BUTTON_UP, 105.2, code=RIGHT)), Decision())

    def test_release_of_a_different_button_is_not_swallowed(self):
        self.p.decide(ev(Kind.BUTTON_DOWN, 105, code=LEFT))
        self.assertEqual(self.p.decide(ev(Kind.BUTTON_UP, 105.1, code=RIGHT)), Decision())

    def test_key_autorepeat_after_wake_stays_swallowed(self):
        self.p.decide(ev(Kind.KEY_DOWN, 105, code=0x20))
        self.assertEqual(self.p.decide(ev(Kind.KEY_DOWN, 105.03, code=0x20)), Decision(swallow=True))
        # another new key pressed while the hush ends is swallowed as well
        self.assertEqual(self.p.decide(ev(Kind.KEY_DOWN, 105.05, code=0x21)), Decision(swallow=True))

    def test_finished_waits_for_release_or_timeout(self):
        self.assertFalse(self.p.finished(200))
        self.p.decide(ev(Kind.KEY_DOWN, 105, code=0x41))
        self.assertFalse(self.p.finished(105.2))
        self.assertTrue(self.p.finished(106.0))  # gave up waiting after 1 s
        p2 = WakePolicy(100.0)
        p2.decide(ev(Kind.KEY_DOWN, 105, code=0x41))
        p2.decide(ev(Kind.KEY_UP, 105.1, code=0x41))
        self.assertTrue(p2.finished(105.1))

    def test_rest_of_a_chord_is_swallowed_too(self):
        # pressing Ctrl+Alt+Shift+H: Ctrl wakes, the others mustn't reach apps
        ctrl, alt, shift, h = 0x11, 0x12, 0x10, 0x48
        self.assertTrue(self.p.decide(ev(Kind.KEY_DOWN, 105.00, code=ctrl)).wake)
        for t, k in ((105.02, alt), (105.04, shift), (105.06, h)):
            self.assertEqual(self.p.decide(ev(Kind.KEY_DOWN, t, code=k)), Decision(swallow=True))
        for t, k in ((105.1, h), (105.12, shift), (105.14, alt), (105.16, ctrl)):
            self.assertEqual(self.p.decide(ev(Kind.KEY_UP, t, code=k)), Decision(swallow=True))
        self.assertTrue(self.p.finished(105.16))

    def test_key_held_since_before_grace_never_sticks(self):
        shift = 0x10
        self.assertEqual(self.p.decide(ev(Kind.KEY_DOWN, 100.1, code=shift)), Decision())  # in grace
        d = self.p.decide(ev(Kind.KEY_DOWN, 100.9, code=shift))  # auto-repeat after grace
        self.assertEqual(d, Decision(wake=True, swallow=False))
        self.assertEqual(self.p.decide(ev(Kind.KEY_DOWN, 100.95, code=shift)), Decision())
        self.assertEqual(self.p.decide(ev(Kind.KEY_UP, 101.0, code=shift)), Decision())  # release reaches apps
        self.assertTrue(self.p.finished(101.0))

    def test_key_released_during_grace_can_wake_later(self):
        self.p.decide(ev(Kind.KEY_DOWN, 100.1, code=13))
        self.p.decide(ev(Kind.KEY_UP, 100.2, code=13))
        self.assertEqual(self.p.decide(ev(Kind.KEY_DOWN, 103, code=13)), Decision(wake=True, swallow=True))

    def test_swallow_can_be_turned_off(self):
        p = WakePolicy(0, grace=0, swallow=False)
        self.assertEqual(p.decide(ev(Kind.BUTTON_DOWN, 1, code=LEFT)), Decision(wake=True, swallow=False))
        self.assertTrue(p.finished(1))

    def test_side_button_description(self):
        self.assertEqual(ev(Kind.BUTTON_DOWN, 0, code=X2).describe(), "side button click")

    def test_negative_grace_rejected(self):
        with self.assertRaises(ValueError):
            WakePolicy(0, grace=-1)


if __name__ == "__main__":
    unittest.main()
