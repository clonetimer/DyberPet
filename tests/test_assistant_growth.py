"""R1-C1: completion provenance, persistence and backward compatibility."""
from datetime import date
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from DyberPet.assistant.growth import (
    Completion, FocusGrowthTracker, GrowthError, KEY, atomic_save_task_data,
    record_completion, summary,
)


class Store:
    def __init__(self, path):
        self.path = path
        self.taskData = {"history": [["2026-11-28", 30]], "goal": 180,
                         "tasks_todo": {"a": "legacy"}, "n_tasks": 1}
    def save_data(self):
        atomic_save_task_data(self.path, self.taskData)


class GrowthTests(unittest.TestCase):
    def setUp(self):
        self.now = 100.
        self.tracker = FocusGrowthTracker(lambda: self.now, lambda: date(2026, 11, 28))

    def transition(self, status, minutes=0, role="Kitty"):
        return self.tracker.transition(status, minutes, role)

    def test_real_work_intervals_only_and_start_role(self):
        self.assertIsNone(self.transition("focus_end"))
        self.transition("focus_start", 10)
        self.transition("focus_start", 20, "Doro")
        self.now += 600
        event = self.transition("focus_end", role="Doro")
        self.assertEqual((event.role, event.minutes, event.kind), ("Kitty", 10, "focus"))
        self.assertIsNone(self.transition("focus_end"))
        self.transition("tomato_start", 25)
        self.now += 1500
        first = self.transition("tomato_rest", 5)
        self.assertEqual(first.minutes, 25)
        self.assertIsNone(self.transition("tomato_rest", 5))
        self.now += 300
        self.transition("tomato_start", 25)
        self.now += 1500
        second = self.transition("tomato_end")
        self.assertEqual(second.minutes, 25)
        self.assertNotEqual(first.id, second.id)
        self.assertIsNone(self.transition("tomato_end"))

    def test_cancellation_premature_end_and_inactive_sprite_no_credit(self):
        self.transition("focus_start", 5)
        self.transition("focus_cancel")
        self.now += 500
        self.assertIsNone(self.transition("focus_end"))
        self.transition("focus_start", 5)
        self.now += 20
        self.assertIsNone(self.transition("focus_end"))
        self.transition("tomato_start", 25)
        self.now += 1500
        self.assertIsNone(self.transition("tomato_end", role=None))
        self.assertIsNone(self.transition("tomato_end"))
        self.transition("tomato_start", 25)
        self.transition("tomato_cencel")
        self.now += 1500
        self.assertIsNone(self.transition("tomato_end"))

    def test_old_save_roundtrip_per_role_milestones_and_duplicate_guard(self):
        with tempfile.TemporaryDirectory() as root:
            store = Store(Path(root) / "task_data.json")
            store.save_data()
            self.assertEqual(summary(store.taskData, "Kitty")["level"], 1)
            self.assertNotIn(KEY, store.taskData)
            for i in range(4):
                self.assertTrue(record_completion(store, Completion(str(i), "Kitty",
                    "pomodoro", 25, "2026-11-28")))
            self.assertFalse(record_completion(store, Completion("3", "Kitty",
                "pomodoro", 25, "2026-11-28")))
            self.assertTrue(record_completion(store, Completion("other", "Doro",
                "focus", 10, "2026-11-28")))
            loaded = json.loads(store.path.read_text(encoding="utf-8"))
            kitty = summary(loaded, "Kitty")
            self.assertEqual((kitty["xp"], kitty["level"], kitty["sessions"]), (100, 2, 4))
            self.assertEqual(kitty["milestones"], [25, 100])
            self.assertEqual(summary(loaded, "Doro")["xp"], 10)
            self.assertEqual(loaded["tasks_todo"], {"a": "legacy"})
            self.assertEqual(loaded["history"], [["2026-11-28", 30]])

    def test_atomic_failure_keeps_disk_and_memory_and_malformed_state(self):
        with tempfile.TemporaryDirectory() as root:
            store = Store(Path(root) / "task_data.json")
            store.save_data()
            old = store.path.read_bytes()
            event = Completion("one", "Kitty", "focus", 10, "2026-11-28")
            with patch("DyberPet.assistant.growth.os.replace", side_effect=OSError("locked")):
                with self.assertRaises(OSError):
                    record_completion(store, event)
            self.assertEqual(old, store.path.read_bytes())
            self.assertNotIn(KEY, store.taskData)
            self.assertEqual(list(Path(root).iterdir()), [store.path])
            store.taskData[KEY] = {"version": 9}
            with self.assertRaises(GrowthError):
                record_completion(store, event)
            self.assertEqual(store.taskData[KEY], {"version": 9})

    def test_bounded_history_does_not_reduce_lifetime_totals(self):
        with tempfile.TemporaryDirectory() as root:
            store = Store(Path(root) / "task_data.json")
            # In-memory store is enough for this capacity test; disk failure
            # and round trip are verified separately.
            store.save_data = lambda: None
            for i in range(110):
                record_completion(store, Completion(str(i), "Kitty", "focus", 1, "2026-11-28"))
            self.assertEqual(len(store.taskData[KEY]["recent"]), 100)
            self.assertEqual(summary(store.taskData, "Kitty")["xp"], 110)


if __name__ == "__main__":
    unittest.main()
