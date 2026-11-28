"""Pure policy coverage for the session presentation controls."""
import unittest

from DyberPet.assistant.presentation_policy import covers_monitor, show_bubble, show_toast


class PresentationPolicyTests(unittest.TestCase):
    def test_quiet_mode_keeps_user_timer_and_system_notices_silent(self):
        for kind in ("start_focus", "end_focus", "end_tomato", "system", "remind"):
            self.assertTrue(show_toast(kind, quiet=True))
        for kind in ("status_coin", "status_hp", "random", "feed_1"):
            self.assertFalse(show_toast(kind, quiet=True))
            self.assertTrue(show_toast(kind))

    def test_fullscreen_suppresses_new_toasts_but_preserves_bubble_game_semantics(self):
        self.assertFalse(show_toast("end_focus", fullscreen=True))
        self.assertFalse(show_bubble({"message": "hi"}, fullscreen=True))
        self.assertTrue(show_bubble({"message": "feed", "bubble_type": "feed_required"},
                                    fullscreen=True))
        self.assertTrue(show_bubble({"message": "timer", "countdown": 5}, quiet=True))
        self.assertFalse(show_bubble({"message": "random"}, quiet=True))

    def test_native_monitor_geometry_negative_origin_and_maximized_work_area(self):
        monitor = (-1920, 0, 0, 1080)
        self.assertTrue(covers_monitor(monitor, monitor))
        self.assertTrue(covers_monitor((-1921, 0, 1, 1080), monitor))
        self.assertFalse(covers_monitor((-1920, 0, 0, 1040), monitor))
        self.assertFalse(covers_monitor((0, 0, 1920, 1080), monitor))
        self.assertFalse(covers_monitor((0, 0, 0, 0), (0, 0, 0, 0)))


if __name__ == "__main__":
    unittest.main()
