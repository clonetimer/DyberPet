"""R1-D1 local behavior policy, independent of LLMs and external activity.

A mood is a game presentation state, not an inference about a person's mood.
The GUI publishes an immutable plan; the animation worker consumes it only
at an ordinary animation boundary, and may always reject it for native guards.
"""
from dataclasses import dataclass
from math import isfinite
from time import monotonic

PERSONALITIES = {"balanced": "均衡", "quiet": "安静", "lively": "活泼"}
NEXT_PERSONALITY = {"balanced": "quiet", "quiet": "lively", "lively": "balanced"}

@dataclass(frozen=True)
class Plan:
    role: str
    mood: str
    behavior: str
    reason: str
    interval: int = 30


def decide(role, *, personality="balanced", hp_tier=3, focus=False,
           rest=False, busy=False, quiet=False, visible=True,
           exploration="none", recent_positive=False, warmth=30):
    if not visible:
        return Plan(role, "暂歇", "legacy", "主角色不可见")
    if hp_tier <= 1:
        return Plan(role, "饥饿", "legacy", "原有饱食度动作优先")
    if busy:
        return Plan(role, "互动中", "legacy", "用户操作或助手优先")
    if focus and not rest:
        return Plan(role, "专注", "legacy", "陪伴专注，保留原计时动作")
    if quiet:
        return Plan(role, "安静", "idle", "勿扰或极简模式")
    if rest:
        return Plan(role, "休息", "rest", "番茄休息阶段", 60)
    if exploration == "ready":
        return Plan(role, "期待", "happy", "探索已完成，等待领取", 90)
    if exploration == "active":
        return Plan(role, "好奇", "idle", "已派遣探索，等待结算")
    if recent_positive or warmth >= 55:
        return Plan(role, "开心", "happy",
                    "刚刚互动或完成专注" if recent_positive else "互动积累的愉悦度", 45)
    if personality == "quiet":
        return Plan(role, "平静", "idle", "安静性格")
    if personality == "lively":
        return Plan(role, "好奇", "curious", "活泼性格", 25)
    return Plan(role, "平静", "legacy", "均衡性格，保留原动作概率")


class LocalMood:
    """Session-only preferences and recent events, scoped to the named role."""
    def __init__(self, clock=monotonic):
        self.clock = clock
        self.enabled = False
        self.personalities = {}
        self.positive_until = {}

    def personality(self, role):
        return self.personalities.get(role, "balanced")

    def cycle(self, role):
        current = NEXT_PERSONALITY[self.personality(role)]
        self.personalities[role] = current
        return current

    def positive(self, role):
        if self.enabled and role:
            self.positive_until[role] = self.clock() + 90

    def recently_positive(self, role):
        return self.clock() < self.positive_until.get(role, 0)


# Exact semantic aliases only. No name-substring matching or invented assets.
_ALIASES = {
    "rest": ("sleep", "sleeping", "rest", "nap", "睡觉", "休息", "打盹"),
    "happy": ("happy", "joy", "cheer", "celebrate", "开心", "高兴", "庆祝", "欢呼"),
    "curious": ("lookaround", "curious", "walk", "walking", "左右行走", "四处看看", "散步", "行走"),
}


def _norm(value):
    return "".join(c for c in value.casefold().strip() if c not in "-_ \t")


def eligible_clips(pet_conf, config, behavior, hp_tier, fv_level):
    """Only loaded main-role random actions in the user's enabled playlist.

    No accessory, sounds, special/custom actions, unrenderable clips or long
    unbounded sequences. Rest/happy clips must be stationary; curious may walk.
    """
    aliases = _ALIASES.get(behavior, ())
    if not aliases or not isinstance(config, dict):
        return None
    names = getattr(pet_conf, "act_name", ())
    if not isinstance(names, (tuple, list)):
        return None
    for alias in aliases:
        for name in names:
            if not isinstance(name, str) or _norm(name) != alias or names.count(name) != 1:
                continue
            meta = config.get(name)
            if (not isinstance(meta, dict) or meta.get("act_type") != "random_act"
                    or meta.get("unlocked") is not True or meta.get("in_playlist") is not True
                    or meta.get("special_act")):
                continue
            try:
                hp, fv = meta["status_type"]
                index = names.index(name)
                sounds = pet_conf.act_sound[index]
                native_hp, native_fv = pet_conf.act_type[index]
                clips = pet_conf.random_act[index]
                if (any(type(v) is not int for v in (hp, fv, native_hp, native_fv))
                        or not 0 <= hp <= hp_tier or not 0 <= native_hp <= hp_tier
                        or not 0 <= fv <= fv_level or not 0 <= native_fv <= fv_level
                        or not isinstance(sounds, (tuple, list)) or sounds
                        or not isinstance(clips, (tuple, list)) or not clips):
                    continue
                duration = 0.0
                for clip in clips:
                    frames = getattr(clip, "images", None)
                    refresh = getattr(clip, "frame_refresh", None)
                    count = getattr(clip, "act_num", None)
                    if (not isinstance(frames, (tuple, list)) or not frames
                            or not isinstance(refresh, (int, float)) or isinstance(refresh, bool)
                            or not isfinite(refresh) or refresh <= 0
                            or type(count) is not int or count < 1
                            or (behavior != "curious" and getattr(clip, "need_move", True))
                            or any(frame is None or (callable(getattr(frame, "isNull", None))
                                   and frame.isNull()) for frame in frames)):
                        break
                    duration += len(frames) * count * refresh
                else:
                    if duration <= 30:
                        return name, clips
            except (AttributeError, IndexError, KeyError, TypeError, ValueError, RuntimeError):
                continue
    return None


def can_apply(plan, *, role, hp_tier, focus, dragging, on_floor, manual,
              paused=False, killed=False):
    return bool(plan and plan.role == role and plan.behavior != "legacy"
                and hp_tier > 1 and not dragging and on_floor and not manual
                and not paused and not killed
                and (not focus or plan.behavior == "rest"))
