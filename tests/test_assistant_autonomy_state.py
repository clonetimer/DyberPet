"""R1-D2 durable role preference, bounded warmth and proactive reservation."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from DyberPet.assistant.autonomy import decide
from DyberPet.assistant.autonomy_state import (
    BASE_WARMTH, KEY, MoodError, PersistentMood, read_state,
)
from DyberPet.assistant.growth import atomic_save_task_data


class Store:
    def __init__(self, path, data=None):
        self.path = path
        self.taskData = data if data is not None else {"history": [], "goal": 180}
        self.writes = 0
    def save_data(self):
        atomic_save_task_data(self.path, self.taskData)
        self.writes += 1


class PersistentMoodTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "task_data.json"
        self.store = Store(self.path)
        self.wall = 1795840000
        self.mono = 100.
        self.mood = self.make_mood()
        self.mood.enabled = True

    def make_mood(self):
        return PersistentMood(lambda: self.store, clock=lambda: self.mono,
                              wall_clock=lambda: self.wall)

    def advance(self, seconds):
        self.wall += seconds
        self.mono += seconds

    def reload(self):
        self.store = Store(self.path, json.loads(self.path.read_text(encoding="utf-8")))
        self.mood = self.make_mood()

    def test_legacy_read_does_not_write_role_settings_persist(self):
        self.assertEqual(self.mood.profile("A")["warmth"], BASE_WARMTH)
        self.assertFalse(self.mood.profile("A")["proactive"])
        self.assertNotIn(KEY, self.store.taskData)
        self.assertEqual(self.mood.cycle("A"), "quiet")
        self.assertTrue(self.mood.toggle_proactive("A"))
        self.reload()
        self.assertFalse(self.mood.enabled)
        self.assertEqual(self.mood.personality("A"), "quiet")
        self.assertTrue(self.mood.profile("A")["proactive"])
        self.assertEqual(self.mood.personality("B"), "balanced")
        self.assertFalse(self.mood.profile("B")["proactive"])
        self.assertEqual(self.store.taskData["goal"], 180)

    def test_pats_throttled_warmth_accumulates_decays_and_never_punishes(self):
        self.assertTrue(self.mood.positive("A", "pat"))
        self.assertEqual(self.mood.profile("A")["warmth"], 42)
        writes = self.store.writes
        self.assertFalse(self.mood.positive("A", "pat"))
        self.assertEqual(self.store.writes, writes)
        self.assertTrue(self.mood.positive("A", "feed"))
        self.assertTrue(self.mood.positive("A", "focus"))
        self.assertEqual(self.mood.profile("A")["warmth"], 87)
        self.advance(120)
        self.assertEqual(self.mood.profile("A")["warmth"], 86)
        self.assertEqual(decide("A", warmth=86).mood, "开心")
        self.assertEqual(decide("A", warmth=86, focus=True).mood, "专注")
        self.assertEqual(self.mood.profile("B")["warmth"], BASE_WARMTH)
        self.reload()
        self.advance(10000)
        self.assertEqual(self.mood.profile("A")["warmth"], BASE_WARMTH)
        self.assertFalse(self.mood.positive("A", "feed"))
        self.assertEqual(self.store.writes, 0)

    def test_proactive_requires_independent_opt_in_and_local_idle_window(self):
        self.assertIsNone(self.mood.reserve_prompt("A", eligible=True, idle_allowed=True))
        self.advance(601)
        self.assertIsNone(self.mood.reserve_prompt("A", eligible=True, idle_allowed=True))
        self.mood.toggle_proactive("A")
        self.mood.observe("A", False)
        self.advance(300)
        self.assertIsNone(self.mood.reserve_prompt("A", eligible=False, idle_allowed=True))
        self.advance(300)
        self.assertIsNone(self.mood.reserve_prompt("A", eligible=True, idle_allowed=True))
        self.advance(301)
        self.assertIsNone(self.mood.reserve_prompt("A", eligible=True, idle_allowed=True))
        self.advance(299)
        self.assertIsNotNone(self.mood.reserve_prompt("A", eligible=True, idle_allowed=True))
        self.assertIsNone(self.mood.reserve_prompt("A", eligible=True, idle_allowed=True))

    def test_return_from_busy_starts_a_fresh_local_waiting_interval(self):
        self.mood.toggle_proactive("A")
        self.assertIsNone(self.mood.reserve_prompt("A", eligible=False, idle_allowed=True))
        self.advance(3600)
        self.assertIsNone(self.mood.reserve_prompt("A", eligible=True, idle_allowed=True))
        self.advance(599)
        self.assertIsNone(self.mood.reserve_prompt("A", eligible=True, idle_allowed=True))
        self.advance(1)
        self.assertIsNotNone(self.mood.reserve_prompt("A", eligible=True, idle_allowed=True))

    def test_trip_dedup_and_global_cooldown_survive_switch_and_restart(self):
        trip = "a" * 32
        self.mood.toggle_proactive("A")
        self.mood.toggle_proactive("B")
        self.assertIsNotNone(self.mood.reserve_prompt("A", eligible=True, ready_id=trip))
        self.assertIsNone(self.mood.reserve_prompt("B", eligible=True, ready_id="b"*32))
        self.reload()
        self.mood.enabled = True
        self.advance(901)
        self.assertIsNotNone(self.mood.reserve_prompt("B", eligible=True, ready_id="b"*32))
        self.advance(1801)
        self.assertIsNone(self.mood.reserve_prompt("A", eligible=True, ready_id=trip))
        self.assertIsNotNone(self.mood.reserve_prompt("A", eligible=True, ready_id="c"*32))

    def test_clock_rollback_blocks_mutating_warmth_and_prompt(self):
        self.mood.toggle_proactive("A")
        self.mood.positive("A", "feed")
        self.mood.reserve_prompt("A", eligible=True, ready_id="a"*32)
        self.wall -= 60
        self.assertEqual(self.mood.profile("A")["warmth"], 50)
        self.assertFalse(self.mood.positive("A", "feed"))
        self.assertIsNone(self.mood.reserve_prompt("A", eligible=True, ready_id="b"*32))

    def test_save_failure_keeps_old_data_no_unsaved_proactive_message(self):
        self.mood.toggle_proactive("A")
        old = self.path.read_bytes()
        with patch("DyberPet.assistant.growth.os.replace", side_effect=OSError("locked")):
            self.assertIsNone(self.mood.cycle("A"))
            self.assertIsNone(self.mood.reserve_prompt("A", eligible=True, ready_id="a"*32))
        self.assertEqual(self.path.read_bytes(), old)
        self.assertEqual(read_state(self.store.taskData)["last_prompt_at"], 0)
        self.assertEqual(self.mood.personality("A"), "balanced")
        self.assertIsNotNone(self.mood.reserve_prompt("A", eligible=True, ready_id="a"*32))

    def test_invalid_save_fails_closed_without_overwriting_original(self):
        self.store.taskData[KEY] = {"version": 99}
        self.mood.profile("A")
        self.assertTrue(self.mood.invalid)
        self.assertIsNone(self.mood.cycle("A"))
        self.assertIsNone(self.mood.reserve_prompt("A", eligible=True, ready_id="a"*32))
        self.assertEqual(self.store.taskData[KEY], {"version": 99})


if __name__ == "__main__":
    unittest.main()
