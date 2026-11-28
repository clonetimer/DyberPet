"""R1-E1 outfit save isolation, rollback and malformed-state behavior."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from DyberPet.assistant.growth import atomic_save_task_data
from DyberPet.assistant.wardrobe_state import (
    KEY, WardrobeError, apply_outfit, empty_outfit, profile_for,
)


class WardrobeStateTests(unittest.TestCase):
    def test_legacy_read_and_preset_role_isolation(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "task_data.json"
            data = {"history": [], "r1_growth": {"version": 1}}
            store = SimpleNamespace(taskData=data,
                                    save_data=lambda: atomic_save_task_data(path, data))
            self.assertEqual(profile_for(data, "Kitty")["active"], empty_outfit())
            self.assertNotIn(KEY, data)
            outfit = {"head": "bow", "neck": "pendant"}
            apply_outfit(store, "Kitty", outfit, "1")
            apply_outfit(store, "Kitty", empty_outfit())
            restored = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(profile_for(restored, "Kitty")["presets"]["1"],
                             {**outfit, "body": "none"})
            self.assertEqual(profile_for(restored, "Kitty")["active"], empty_outfit())
            self.assertEqual(profile_for(restored, "Other")["presets"], {})
            self.assertEqual(restored["r1_growth"], {"version": 1})

    def test_e1_saved_outfit_migrates_on_read_without_mutating_legacy(self):
        legacy = {"version":1,"profiles":{"Kitty":{"active":{"head":"bow","neck":"ribbon"},
                   "presets":{"1":{"head":"star","neck":"none"}}}}}
        data = {KEY:legacy}
        before = json.dumps(data)
        p = profile_for(data, "Kitty")
        self.assertEqual(p["active"]["body"], "none")
        self.assertEqual(p["presets"]["1"]["body"], "none")
        self.assertEqual(json.dumps(data), before)
        store = SimpleNamespace(taskData=data, save_data=lambda: None)
        apply_outfit(store,"Kitty",{"head":"none","neck":"none","body":"coat"}, "2")
        self.assertEqual(profile_for(data,"Kitty")["active"]["body"],"coat")

    def test_invalid_and_failed_save_keep_data(self):
        data = {"goal": 180}
        store = SimpleNamespace(taskData=data, save_data=lambda: None)
        apply_outfit(store, "Kitty", {"head":"star","neck":"none"}, "2")
        old = json.dumps(data)
        with patch.object(store, "save_data", side_effect=OSError("locked")):
            with self.assertRaises(OSError):
                apply_outfit(store, "Kitty", empty_outfit(), "1")
        self.assertEqual(json.dumps(data), old)
        with self.assertRaises(WardrobeError):
            apply_outfit(store, "Kitty", {"head":"../../file","neck":"none"})
        data[KEY] = {"version": 9}
        with self.assertRaises(WardrobeError):
            apply_outfit(store, "Kitty", empty_outfit())
        self.assertEqual(data[KEY], {"version": 9})


if __name__ == "__main__":
    unittest.main()
