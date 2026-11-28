"""R1-D1: priority, role-scoped events, authored clip safety and real worker hook."""
import ast
from pathlib import Path
from types import SimpleNamespace as NS
import unittest

from DyberPet.assistant.autonomy import (
    LocalMood, Plan, can_apply, decide, eligible_clips,
)


def clip(move=False, frame=None, seconds=.1):
    return NS(images=[frame if frame is not None else object()],
              frame_refresh=seconds, act_num=1, need_move=move)


def fixture(name="睡觉", move=False):
    cfg = {name: {"act_type": "random_act", "unlocked": True, "in_playlist": True,
                  "special_act": False, "status_type": [1, 1]}}
    pet = NS(petname="Kitty", default=clip(), act_name=[name], act_sound=[[]],
             act_type=[[1, 1]], random_act=[[clip(move)]])
    return pet, cfg


class AutonomyTests(unittest.TestCase):
    def test_priorities_focus_hunger_manual_quiet(self):
        options = {"personality": "lively", "exploration": "ready", "recent_positive": True}
        self.assertEqual(decide("A", **options, hp_tier=1).mood, "饥饿")
        self.assertEqual(decide("A", **options, busy=True).behavior, "legacy")
        self.assertEqual(decide("A", **options, focus=True).mood, "专注")
        self.assertEqual(decide("A", **options, quiet=True).behavior, "idle")
        self.assertEqual(decide("A", **options, visible=False).mood, "暂歇")
        self.assertEqual(decide("A", focus=True, rest=True).behavior, "rest")

    def test_personalities_and_exploration_are_actual_plan_choices(self):
        self.assertEqual(decide("A").behavior, "legacy")
        self.assertEqual(decide("A", personality="quiet").behavior, "idle")
        self.assertEqual(decide("A", personality="lively").behavior, "curious")
        self.assertEqual(decide("A", exploration="active").mood, "好奇")
        self.assertEqual(decide("A", exploration="ready").behavior, "happy")
        self.assertEqual(decide("A", recent_positive=True).mood, "开心")

    def test_recent_events_expire_and_do_not_cross_roles(self):
        now = [100.]
        mood = LocalMood(lambda: now[0])
        mood.positive("A")
        self.assertFalse(mood.recently_positive("A"))
        mood.enabled = True
        mood.positive("A")
        self.assertTrue(mood.recently_positive("A"))
        self.assertFalse(mood.recently_positive("B"))
        self.assertEqual(mood.cycle("A"), "quiet")
        self.assertEqual(mood.personality("B"), "balanced")
        now[0] += 91
        self.assertFalse(mood.recently_positive("A"))

    def test_native_selection_fails_closed_for_locked_sound_special_and_missing(self):
        p, c = fixture()
        self.assertEqual(eligible_clips(p, c, "rest", 3, 2)[0], "睡觉")
        for key, bad in (("unlocked", False), ("in_playlist", False),
                         ("special_act", True), ("act_type", "accessory_act")):
            p, c = fixture()
            c["睡觉"][key] = bad
            self.assertIsNone(eligible_clips(p, c, "rest", 3, 2))
        p, c = fixture()
        p.act_sound = [["voice"]]
        self.assertIsNone(eligible_clips(p, c, "rest", 3, 2))
        p, c = fixture()
        self.assertIsNone(eligible_clips(p, c, "rest", 3, 0))
        self.assertIsNone(eligible_clips(p, c, "happy", 3, 2))
        p, c = fixture(move=True)
        self.assertIsNone(eligible_clips(p, c, "rest", 3, 2))
        p, c = fixture("左右行走", True)
        self.assertIsNotNone(eligible_clips(p, c, "curious", 3, 2))
        p.random_act[0] = [clip(True, seconds=31)]
        self.assertIsNone(eligible_clips(p, c, "curious", 3, 2))

    def test_native_guards_reject_stale_role_and_user_control(self):
        p = Plan("A", "好奇", "curious", "test")
        base = dict(role="A", hp_tier=3, focus=False, dragging=False, on_floor=True, manual=False)
        self.assertTrue(can_apply(p, **base))
        for key, value in (("role","B"), ("hp_tier",1), ("focus",True),
                           ("dragging",True), ("on_floor",False), ("manual",True),
                           ("paused",True), ("killed",True)):
            args = dict(base)
            args[key] = value
            self.assertFalse(can_apply(p, **args), key)
        args = dict(base, focus=True)
        self.assertTrue(can_apply(decide("A", rest=True, focus=True), **args))

    def test_real_worker_executes_safe_clip_at_boundary_then_idle(self):
        path = Path(__file__).resolve().parents[1] / "DyberPet" / "modules.py"
        cls = next(n for n in ast.parse(path.read_text(encoding="utf-8")).body
                   if isinstance(n, ast.ClassDef) and n.name == "Animation_worker")
        method = next(n for n in cls.body if isinstance(n, ast.FunctionDef)
                      and n.name == "_run_autonomous")
        pet, options = fixture("左右行走", True)
        now = [100.]
        data = NS(petname="Kitty", pet_data=NS(hp_tier=3, fv_lvl=2),
                  focus_timer_on=False, draging=0, onfloor=1, defaultAct={},
                  act_data=NS(allAct_params={"Kitty":options}))
        calls = []
        worker = NS(autonomy_plan=decide("Kitty", personality="lively"),
                    pet_conf=pet, is_paused=False, is_killed=False,
                    _autonomy_last_clip=float("-inf"),
                    _run_acts=lambda acts, accs: calls.append((acts, accs)))
        ns = dict(settings=data, time=NS(monotonic=lambda:now[0]),
                  can_apply=can_apply, eligible_clips=eligible_clips)
        exec(compile(ast.Module(body=[method], type_ignores=[]), str(path), "exec"), ns)
        run = ns["_run_autonomous"]
        self.assertTrue(run(worker))
        self.assertIs(calls[-1][0], pet.random_act[0])
        self.assertIsNone(calls[-1][1])
        self.assertTrue(run(worker))
        self.assertEqual(calls[-1][0], [pet.default])
        now[0] += 26
        self.assertTrue(run(worker))
        self.assertIs(calls[-1][0], pet.random_act[0])
        data.focus_timer_on = True
        self.assertFalse(run(worker))
        self.assertEqual(len(calls), 3)


if __name__ == "__main__":
    unittest.main()
