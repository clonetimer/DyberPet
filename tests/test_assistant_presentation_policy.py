"""Pure policy coverage for the session presentation controls."""
import ast
from pathlib import Path
import types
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

    def test_real_notification_mode_stops_sound_and_preserves_protected_bubbles(self):
        # Execute production DPNote methods without importing app settings,
        # copyrighted art or Qt audio into the cross-platform unit suite.
        path = Path(__file__).resolve().parents[1] / "DyberPet" / "Notification.py"
        tree = ast.parse(path.read_text(encoding="utf-8"))
        cls = next(node for node in tree.body
                   if isinstance(node, ast.ClassDef) and node.name == "DPNote")
        methods = [node for node in cls.body if isinstance(node, ast.FunctionDef)
                   and node.name in ("set_desktop_presentation", "play_audio")]
        ns = {}
        exec(compile(ast.Module(body=methods, type_ignores=[]), str(path), "exec"), ns)
        events = []
        player = types.SimpleNamespace(isPlaying=lambda: True,
                                       stop=lambda: events.append("stop"))
        def bubble(name, countdown=False):
            return types.SimpleNamespace(countdown=countdown,
                                         _closeit=lambda: events.append(name))
        pet = types.SimpleNamespace(
            sound_dict={"sound": {"sound": player}},
            note_dict={"toast": types.SimpleNamespace(
                _closeit=lambda reason: events.append(reason))},
            bubble_dict={"ordinary": bubble("ordinary"),
                         "feed": bubble("feed"), "timer": bubble("timer", True)},
            exist_bubble_types={"feed_required": "feed"})
        ns["set_desktop_presentation"](pet, False, True)
        # If native playback is not suppressed this call would hit an
        # absent icon dictionary, so it proves the actual early return.
        ns["play_audio"](pet, "system", "event")
        self.assertEqual(events, ["stop", "faded", "ordinary"])
        self.assertTrue(pet._desktop_fullscreen)

    def test_native_monitor_geometry_negative_origin_and_maximized_work_area(self):
        monitor = (-1920, 0, 0, 1080)
        self.assertTrue(covers_monitor(monitor, monitor))
        self.assertTrue(covers_monitor((-1921, 0, 1, 1080), monitor))
        self.assertFalse(covers_monitor((-1920, 0, 0, 1040), monitor))
        self.assertFalse(covers_monitor((0, 0, 1920, 1080), monitor))
        self.assertFalse(covers_monitor((0, 0, 0, 0), (0, 0, 0, 0)))


if __name__ == "__main__":
    unittest.main()
