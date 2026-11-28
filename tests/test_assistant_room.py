"""R1-G2 cosmetic room state; no new reward or wallet."""
import json
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from DyberPet.assistant.room_state import (
    KEY,RoomError,default_room,read_room,place,remove_at,
    owned_collectibles,set_display,save_room,validate_room)
from DyberPet.assistant.growth import Completion,record_completion,atomic_save_task_data
from DyberPet.assistant.exploration import depart,claim


class RoomTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/"task_data.json"
        self.data={"history":[],"goal":180}
        self.store=SimpleNamespace(taskData=self.data,
                                    save_data=lambda:atomic_save_task_data(self.path,self.data))

    def test_old_save_read_default_no_write_and_swap(self):
        before=json.dumps(self.data)
        room=read_room(self.data)
        moved=place(room,"plant",1,0)
        self.assertEqual(moved["furniture"]["plant"],[1,0])
        self.assertEqual(moved["furniture"]["shelf"],[4,0])
        self.assertEqual(room["furniture"]["plant"],[4,0])
        self.assertEqual(json.dumps(self.data),before)
        self.assertFalse(self.path.exists())
        self.assertNotIn("plant",remove_at(moved,1,0)["furniture"])

    def test_theme_furniture_roundtrip_and_legacy_preserved(self):
        room=place(default_room(),"sofa",5,2)
        room["theme"]="night"
        save_room(self.store,room,["CustomRole"])
        restored=json.loads(self.path.read_text("utf8"))
        self.assertEqual(read_room(restored),room)
        self.assertEqual(restored["goal"],180)

    def test_collection_display_only_existing_claim_and_never_awards(self):
        role="PersonalGenshinNahida"
        now=1795840000
        record_completion(self.store,Completion("focus",role,"focus",25,"2026-11-28"))
        trip=depart(self.store,role,"park",now)
        with self.assertRaises(RoomError):
            set_display(default_room(),role,"park",owned_collectibles(self.data,[role]))
        claim(self.store,role,trip["id"],now+900)
        owned=owned_collectibles(self.data,[role])
        self.assertEqual(owned,{(role,"park"):1})
        original=json.dumps(self.data["r1_exploration"])
        room=set_display(default_room(),role,"park",owned)
        self.assertEqual(set_display(room,role,"park",owned),room)
        save_room(self.store,room,[role])
        self.assertEqual(json.dumps(self.data["r1_exploration"]),original)
        with self.assertRaises(RoomError):
            save_room(self.store,room,["Other"])
        self.assertEqual(read_room(self.data),room)

    def test_corrupt_or_failed_save_does_not_replace_data(self):
        save_room(self.store,default_room(),[])
        old=self.path.read_bytes()
        room=default_room()
        room["theme"]="forest"
        with patch("DyberPet.assistant.growth.os.replace",side_effect=OSError("locked")):
            with self.assertRaises(OSError):
                save_room(self.store,room,[])
        self.assertEqual(self.path.read_bytes(),old)
        self.assertEqual(read_room(self.data),default_room())
        self.data[KEY]={"version":99}
        with self.assertRaises(RoomError):
            save_room(self.store,room,[])
        self.assertEqual(self.data[KEY],{"version":99})

    def test_reject_overlaps_bad_theme_and_duplicate_display(self):
        for kind in ("overlap","theme","display","bool"):
            room=default_room()
            if kind=="overlap":
                room["furniture"]["plant"]=room["furniture"]["shelf"]
            elif kind=="theme":
                room["theme"]="invalid"
            elif kind=="display":
                room["display"]=[{"role":"A","route":"park"}]*2
            else:
                room["furniture"]["plant"]=[True,0]
            with self.subTest(kind=kind),self.assertRaises(RoomError):
                validate_room(room)


if __name__=="__main__":
    unittest.main()
