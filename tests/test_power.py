import unittest

from hush.core import power
from hush.core.power import BRIGHTNESS, POWER_MODE, POWER_ON, POWER_STANDBY, Display, MonitorPower


class FakeDisplay(Display):
    """A pretend monitor: what it supports, and what it was told."""

    def __init__(self, key="A", power_ok=True, obeys=True, brightness=45, dead=False, deaf_for=0):
        self.key, self.name = key, f"monitor {key}"
        self.values = {POWER_MODE: POWER_ON if power_ok else None, BRIGHTNESS: brightness}
        self.obeys, self.dead, self.deaf_for = obeys, dead, deaf_for
        self.writes, self.closed = [], False

    def read(self, code):
        return None if self.dead else self.values[code]

    def write(self, code, value):
        if self.dead or self.values[code] is None:
            return False
        self.writes.append((code, value))
        if code == POWER_MODE and value == POWER_ON and self.deaf_for:
            self.deaf_for -= 1  # still shutting down: accepted, then missed
        elif code != POWER_MODE or self.obeys:
            self.values[code] = value
        return True

    def close(self):
        self.closed = True


class PowerTests(unittest.TestCase):
    def setUp(self):
        self.now = 0.0

    def make(self, *displays, opener=None):
        def wait(seconds):
            self.now += seconds
            return p._woken.is_set()

        def sleep(seconds):
            self.now += seconds

        p = MonitorPower(opener or (lambda: displays), clock=lambda: self.now, wait=wait, sleep=sleep)
        return p

    def test_standby_then_on_and_brightness_untouched(self):
        a, b = FakeDisplay("A"), FakeDisplay("B")
        p = self.make(a, b)
        p.turn_off()
        for d in (a, b):
            self.assertEqual(d.writes, [(POWER_MODE, POWER_STANDBY)])
        self.now += 3600
        p.turn_on()
        for d in (a, b):
            self.assertEqual(d.writes[1:], [(POWER_MODE, POWER_ON)])
            self.assertEqual(d.values[BRIGHTNESS], 45)
        self.assertEqual(p.warnings, [])

    def test_no_power_control_dims_and_restores(self):
        d = FakeDisplay(power_ok=False, brightness=72)
        p = self.make(d)
        p.turn_off()
        self.assertEqual(d.values[BRIGHTNESS], 0)
        p.turn_on()
        self.assertEqual(d.writes, [(BRIGHTNESS, 0), (BRIGHTNESS, 72)])
        self.assertEqual(p.warnings, [])

    def test_power_command_ignored_dims_and_restores(self):
        d = FakeDisplay(obeys=False)
        p = self.make(d)
        p.turn_off()
        self.assertEqual(d.writes, [(POWER_MODE, POWER_STANDBY), (BRIGHTNESS, 0)])
        self.now += 60
        p.turn_on()
        self.assertEqual(d.values, {POWER_MODE: POWER_ON, BRIGHTNESS: 45})

    def test_a_monitor_already_at_zero_is_left_alone(self):
        d = FakeDisplay(power_ok=False, brightness=0)
        p = self.make(d)
        p.turn_off()
        p.turn_on()
        self.assertEqual((d.writes, p.warnings), ([], []))

    def test_no_ddc_at_all_warns_with_the_fix(self):
        dead, fine = FakeDisplay("A", dead=True), FakeDisplay("B")
        p = self.make(dead, fine)
        p.turn_off()
        p.turn_on()
        self.assertEqual(fine.values[POWER_MODE], POWER_ON)
        self.assertEqual(len(p.warnings), 1)
        self.assertIn("monitor A", p.warnings[0])
        self.assertIn("DDC/CI in the monitor's own menu", p.warnings[0])

    def test_quick_wake_keeps_sending_on_until_the_monitor_settles(self):
        d = FakeDisplay(deaf_for=2)
        p = self.make(d)
        p.turn_off()
        off_at = 0.0
        p.turn_on()
        self.assertEqual(d.values[POWER_MODE], POWER_ON)
        self.assertGreaterEqual(self.now - off_at, power.WAKE_SETTLE)
        self.assertEqual(p.warnings, [])

    def test_wake_before_anything_happened_changes_nothing(self):
        d = FakeDisplay()
        p = self.make(d)
        p.wake()
        p.turn_off()
        p.turn_on()
        self.assertEqual(d.writes, [])

    def test_lost_handle_is_reopened_on_wake(self):
        old, new = FakeDisplay("A"), FakeDisplay("A")
        opened = iter([[old], [new]])
        p = self.make(opener=lambda: next(opened))
        p.turn_off()
        old.dead = True
        new.values[POWER_MODE] = POWER_STANDBY
        self.now += 60
        p.turn_on()
        self.assertEqual(new.values[POWER_MODE], POWER_ON)
        self.assertEqual(p.warnings, [])

    def test_monitor_that_never_comes_back_warns_and_gives_up(self):
        d = FakeDisplay()
        p = self.make(d)
        p.turn_off()
        d.dead = True
        p.turn_on()
        self.assertLess(self.now, 60)
        self.assertIn("press its power button", p.warnings[0])


class ThreadTests(unittest.TestCase):
    def test_start_then_finish_restores_and_closes(self):
        d = FakeDisplay()
        p = MonitorPower(lambda: [d], sleep=lambda s: None)
        old, power.WAKE_SETTLE = power.WAKE_SETTLE, 0
        try:
            p.start()
            self.assertEqual(p.finish(), [])
        finally:
            power.WAKE_SETTLE = old
        self.assertEqual(d.values[POWER_MODE], POWER_ON)
        self.assertTrue(d.closed)

    def test_errors_become_warnings(self):
        def boom():
            raise OSError("no displays")
        p = MonitorPower(boom)
        p.start()
        self.assertIn("no displays", p.finish()[0])


if __name__ == "__main__":
    unittest.main()
