"""R1-C2: offline expedition persistence, credit and collection invariants."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from DyberPet.assistant.exploration import (
    KEY, ROUTES, ExplorationError, claim, depart, recall, snapshot,
)
from DyberPet.assistant.growth import Completion, atomic_save_task_data, record_completion


class Store:
    def __init__(self, path, data=None):
        self.path = path
        self.taskData = data if data is not None else {"history": [], "goal": 180}
    def save_data(self):
        atomic_save_task_data(self.path, self.taskData)


class ExplorationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "task_data.json"
        self.store = Store(self.path)
        self.now = 1795840000

    def earn(self, role, xp):
        record_completion(self.store, Completion("focus-" + role + str(xp), role, "focus", xp, "2026-11-28"))

    def info(self, role="Kitty", now=None):
        return snapshot(self.store.taskData, role, self.now if now is None else now)

    def test_old_save_and_locking(self):
        self.assertEqual(self.info()["available"], 0)
        self.assertNotIn(KEY, self.store.taskData)
        with self.assertRaises(ExplorationError):
            depart(self.store, "Kitty", "park", self.now)
        self.earn("Kitty", 50)
        with self.assertRaises(ExplorationError):
            depart(self.store, "Kitty", "library", self.now)
        trip = depart(self.store, "Kitty", "park", self.now)
        self.assertEqual(self.info()["available"], 5)
        self.assertEqual(self.info()["active"], trip)
        with self.assertRaises(ExplorationError):
            depart(self.store, "Kitty", "park", self.now)
        self.assertEqual(self.info("Other")["available"], 0)

    def test_offline_restart_and_claim_once(self):
        self.earn("Kitty", 25)
        trip = depart(self.store, "Kitty", "park", self.now)
        self.store = Store(self.path, json.loads(self.path.read_text(encoding="utf-8")))
        end = self.now + ROUTES["park"].seconds
        self.assertFalse(self.info(now=end-1)["ready"])
        with self.assertRaises(ExplorationError):
            claim(self.store, "Kitty", trip["id"], end-1)
        self.assertTrue(self.info(now=end+86400)["ready"])
        self.assertEqual(claim(self.store, "Kitty", trip["id"], end+86400), "林间叶片")
        self.store = Store(self.path, json.loads(self.path.read_text(encoding="utf-8")))
        self.assertEqual(self.info(now=end+86400)["collected"], {"park": 1})
        self.assertEqual(self.info(now=end+86400)["available"], 0)
        with self.assertRaises(ExplorationError):
            claim(self.store, "Kitty", trip["id"], end+86400)
        self.assertIsNone(self.info(now=end+86400)["active"])

    def test_role_switch_and_stale_id(self):
        self.earn("Kitty", 100)
        self.earn("Doro", 25)
        trip = depart(self.store, "Kitty", "library", self.now)
        other = depart(self.store, "Doro", "park", self.now)
        end = self.now + 2700
        with self.assertRaises(ExplorationError):
            claim(self.store, "Doro", trip["id"], end)
        claim(self.store, "Kitty", trip["id"], end)
        self.assertEqual(self.info("Doro", end)["active"], other)
        self.assertEqual(self.info("Kitty", end)["collected"], {"library": 1})

    def test_recall_refunds_once_no_collectible_and_clock_rollback(self):
        self.earn("Kitty", 25)
        trip = depart(self.store, "Kitty", "park", self.now)
        self.assertTrue(self.info(now=self.now-1)["clock_rollback"])
        with self.assertRaises(ExplorationError):
            recall(self.store, "Kitty", trip["id"], self.now-1)
        self.assertEqual(recall(self.store, "Kitty", trip["id"], self.now+10), 5)
        self.assertEqual(self.info()["available"], 5)
        self.assertEqual(self.info()["collected"], {})
        with self.assertRaises(ExplorationError):
            recall(self.store, "Kitty", trip["id"], self.now+10)
        newer = depart(self.store, "Kitty", "park", self.now+10)
        with self.assertRaises(ExplorationError):
            claim(self.store, "Kitty", trip["id"], self.now+910)
        with self.assertRaises(ExplorationError):
            recall(self.store, "Kitty", newer["id"], self.now+910)
        self.assertTrue(self.info(now=self.now+910)["ready"])

    def test_failed_atomic_claim_preserves_active_and_balance(self):
        self.earn("Kitty", 25)
        trip = depart(self.store, "Kitty", "park", self.now)
        disk = self.path.read_bytes()
        with patch("DyberPet.assistant.growth.os.replace", side_effect=OSError("locked")):
            with self.assertRaises(OSError):
                claim(self.store, "Kitty", trip["id"], self.now+900)
        self.assertEqual(self.path.read_bytes(), disk)
        self.assertEqual(self.info()["active"], trip)
        self.assertEqual(self.info()["collected"], {})
        claim(self.store, "Kitty", trip["id"], self.now+900)
        self.assertEqual(self.info(now=self.now+900)["collected"], {"park": 1})

    def test_backup_restore_is_same_snapshot_and_never_duplicates_external_wallet(self):
        self.earn("Kitty", 25)
        trip = depart(self.store, "Kitty", "park", self.now)
        backup = self.path.read_bytes()
        claim(self.store, "Kitty", trip["id"], self.now+900)
        # Restore the entire earlier task save. The first reward is rolled back
        # along with the trip state, not held in another file/currency.
        self.path.write_bytes(backup)
        self.store = Store(self.path, json.loads(self.path.read_text(encoding="utf-8")))
        self.assertEqual(self.info(now=self.now+900)["collected"], {})
        claim(self.store, "Kitty", trip["id"], self.now+900)
        self.assertEqual(self.info(now=self.now+900)["collected"], {"park": 1})
        self.assertEqual(self.info(now=self.now+900)["available"], 0)

    def test_bounded_history_keeps_collection_totals_and_cost(self):
        self.earn("Kitty", 400)
        for i in range(12):
            trip = depart(self.store, "Kitty", "park", self.now)
            self.now += 900
            claim(self.store, "Kitty", trip["id"], self.now)
        info = self.info()
        self.assertEqual(info["collected"], {"park": 12})
        self.assertEqual(len(info["recent"]), 10)
        self.assertEqual(info["available"], 20)

    def test_corrupt_save_not_overwritten(self):
        self.earn("Kitty", 25)
        self.store.taskData[KEY] = {"version": 99}
        with self.assertRaises(ExplorationError):
            depart(self.store, "Kitty", "park", self.now)
        self.assertEqual(self.store.taskData[KEY], {"version": 99})


if __name__ == "__main__":
    unittest.main()
