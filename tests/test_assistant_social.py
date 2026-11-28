"""Pure social rules, saved relationships and no extra economy."""
import json
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from DyberPet.assistant.social_state import (
    KEY,SocialError,Interaction,read_social,relationship,plan,next_auto,complete,
    scene_positions,scene_transition,relationship_label)
from DyberPet.assistant.room_state import default_room
from DyberPet.assistant.growth import Completion,record_completion,atomic_save_task_data
from DyberPet.assistant.exploration import depart,claim
from DyberPet.assistant.autonomy_state import PersistentMood


class SocialTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/"task_data.json"
        self.data={"history":[],"goal":180}
        self.store=SimpleNamespace(taskData=self.data,
                                    save_data=lambda:atomic_save_task_data(self.path,self.data))
        self.roles=("PersonalGenshinNahida","PersonalGenshinXiao","CustomRole")
        self.a,self.b,self.c=self.roles
        self.room=default_room()
        self.now=1795840000

    def test_role_pair_symmetry_and_no_legacy_write(self):
        self.assertEqual(relationship(self.data,self.a,self.b)["points"],0)
        event=plan(self.data,self.room,(self.b,self.a),self.roles,self.now,"greet")
        self.assertEqual(event.roles,tuple(sorted((self.a,self.b))))
        self.assertNotIn(KEY,self.data)
        self.assertFalse(self.path.exists())
        row=complete(self.store,self.room,event,self.roles,self.now+6)
        self.assertEqual(row["points"],2)
        self.assertEqual(relationship(self.data,self.b,self.a),row)
        self.assertEqual(relationship(self.data,self.a,self.c)["points"],0)
        self.assertEqual(read_social(json.loads(self.path.read_text("utf8"))),read_social(self.data))
        self.assertEqual(self.data["goal"],180)
        self.assertEqual(relationship_label(2),"初识")

    def test_personality_warmth_furniture_and_claimed_collection(self):
        self.assertEqual(plan(self.data,self.room,(self.a,self.b),self.roles,self.now).kind,"rest")
        mood=PersistentMood(lambda:self.store,wall_clock=lambda:self.now)
        mood.enabled=True
        for role in (self.a,self.b):
            mood.positive(role,"feed")
            mood.positive(role,"focus")
        self.assertEqual(plan(self.data,self.room,(self.a,self.b),self.roles,self.now).kind,"study")
        record_completion(self.store,Completion("xp",self.a,"focus",25,"2026-11-28"))
        trip=depart(self.store,self.a,"park",self.now)
        with self.assertRaises(SocialError):
            plan(self.data,self.room,(self.a,self.b),self.roles,self.now,"collection")
        claim(self.store,self.a,trip["id"],self.now+900)
        self.now+=900
        self.assertEqual(plan(self.data,self.room,(self.a,self.b),self.roles,self.now).kind,"collection")
        mood.cycle(self.b)
        self.assertEqual(plan(self.data,self.room,(self.a,self.b),self.roles,self.now).kind,"rest")
        self.room["furniture"].pop("sofa")
        with self.assertRaises(SocialError):
            plan(self.data,self.room,(self.a,self.b),self.roles,self.now,"rest")

    def test_cooldown_restart_role_switch_and_clock_rollback(self):
        event=plan(self.data,self.room,(self.a,self.b),self.roles,self.now,"greet")
        complete(self.store,self.room,event,self.roles,self.now)
        restored=json.loads(self.path.read_text("utf8"))
        for when in (self.now-1,self.now+14,self.now+44):
            with self.assertRaises(SocialError):
                plan(restored,self.room,(self.a,self.b),self.roles,when,"greet")
        self.assertIsNone(next_auto(restored,self.room,self.roles,self.now+179))
        chosen=next_auto(restored,self.room,self.roles,self.now+180)
        self.assertIsNotNone(chosen)
        self.assertTrue(chosen.auto)
        self.assertNotEqual(chosen.roles,event.roles)
        with self.assertRaises(SocialError):
            complete(self.store,self.room,chosen,(self.a,),self.now+180)

    def test_completion_rechecks_exploration_and_no_reward_or_mood_mutation(self):
        record_completion(self.store,Completion("focus",self.a,"focus",100,"2026-11-28"))
        event=plan(self.data,self.room,(self.a,self.b),self.roles,self.now,"greet")
        trip=depart(self.store,self.a,"park",self.now)
        with self.assertRaises(SocialError):
            complete(self.store,self.room,event,self.roles,self.now+6)
        self.assertNotIn(KEY,self.data)
        claim(self.store,self.a,trip["id"],self.now+900)
        before=json.dumps(self.data,sort_keys=True)
        event=plan(self.data,self.room,(self.a,self.b),self.roles,self.now+901,"collection")
        complete(self.store,self.room,event,self.roles,self.now+907)
        without={k:v for k,v in self.data.items() if k!=KEY}
        self.assertEqual(json.dumps(without,sort_keys=True),before)

    def test_three_role_scene_transitions_do_not_cross_or_overlap(self):
        # Check each pair, furniture column and scene phase. Native role
        # sprite widths are capped at 106 logical pixels in RoomCanvas.
        from itertools import combinations
        for pair in combinations(self.roles,2):
            event=Interaction(tuple(sorted(pair)),"rest")
            for col in range(6):
                self.room["furniture"]={"sofa":[col,0]}
                for step in range(61):
                    positions,opacity,progress=scene_transition(
                        self.roles,self.room,event,step/10)
                    xs=sorted(positions.values())
                    self.assertTrue(0<=opacity<=1)
                    self.assertTrue(0<=progress<=1)
                    self.assertTrue(all(50<=x<=670 for x in xs))
                    self.assertTrue(all(b-a>=106 for a,b in zip(xs,xs[1:])))

    def test_atomic_failure_corruption_and_bounded_scene(self):
        event=plan(self.data,self.room,(self.a,self.b),self.roles,self.now,"rest")
        with patch("DyberPet.assistant.growth.os.replace",side_effect=OSError("locked")):
            with self.assertRaises(OSError):
                complete(self.store,self.room,event,self.roles,self.now)
        self.assertNotIn(KEY,self.data)
        self.data[KEY]={"version":99}
        with self.assertRaises(SocialError):
            plan(self.data,self.room,(self.a,self.b),self.roles,self.now,"rest")
        self.assertEqual(self.data[KEY],{"version":99})
        for col in range(6):
            self.room["furniture"]={"sofa":[col,0]}
            positions=scene_positions(self.roles,self.room,event)
            xs=sorted(positions.values())
            self.assertEqual(set(positions),set(self.roles))
            self.assertTrue(all(50<=x<=670 for x in xs))
            self.assertTrue(all(b-a>=116 for a,b in zip(xs,xs[1:])))


if __name__=="__main__":
    unittest.main()
