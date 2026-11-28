"""R1-C1: local character XP from completed native focus timer sessions.

The timer is evidence of a completed configured interval, not of actual
keyboard activity or human concentration. Existing coin rewards are untouched.
"""
from copy import deepcopy
from dataclasses import dataclass
from datetime import date
import json
import os
from pathlib import Path
import tempfile
from time import monotonic
from uuid import uuid4

KEY = "r1_growth"
HISTORY_LIMIT = 100
XP_PER_LEVEL = 100
MILESTONES = (25, 100, 300, 1000)


class GrowthError(ValueError):
    pass


@dataclass(frozen=True)
class Completion:
    id: str
    role: str
    kind: str
    minutes: int
    day: str


def _valid_minutes(value):
    return type(value) is int and 1 <= value <= 1440


def _valid_role(value):
    return isinstance(value, str) and bool(value.strip()) and len(value) <= 200


def _validate_event(event):
    if (not isinstance(event, dict) or set(event) != {"id", "role", "kind", "minutes", "day"}
            or not isinstance(event["id"], str) or not 1 <= len(event["id"]) <= 64
            or not _valid_role(event["role"]) or event["kind"] not in ("focus", "pomodoro")
            or not _valid_minutes(event["minutes"])
            or (event["kind"] == "pomodoro" and event["minutes"] != 25)
            or not isinstance(event["day"], str)):
        raise GrowthError("成长记录格式无效")
    try:
        if date.fromisoformat(event["day"]).isoformat() != event["day"]:
            raise ValueError("noncanonical date")
    except ValueError as exc:
        raise GrowthError("成长记录日期无效") from exc


def read_growth(task_data):
    if KEY not in task_data:
        return {"version": 1, "profiles": {}, "recent": []}
    state = task_data[KEY]
    if (not isinstance(state, dict) or set(state) != {"version", "profiles", "recent"}
            or type(state["version"]) is not int or state["version"] != 1
            or not isinstance(state["profiles"], dict)
            or not isinstance(state["recent"], list) or len(state["recent"]) > HISTORY_LIMIT):
        raise GrowthError("成长存档版本或格式无效；原数据保留")
    for role, values in state["profiles"].items():
        if (not _valid_role(role) or not isinstance(values, dict)
                or set(values) != {"xp", "sessions"}
                or any(type(v) is not int or v < 0 for v in values.values())
                or values["sessions"] > values["xp"]):
            raise GrowthError("角色成长存档无效；原数据保留")
    ids = set()
    recent_totals = {}
    for event in state["recent"]:
        _validate_event(event)
        if event["id"] in ids or event["role"] not in state["profiles"]:
            raise GrowthError("成长记录重复或角色缺失")
        ids.add(event["id"])
        totals = recent_totals.setdefault(event["role"], [0, 0])
        totals[0] += event["minutes"]
        totals[1] += 1
    for role, (xp, sessions) in recent_totals.items():
        values = state["profiles"][role]
        if xp > values["xp"] or sessions > values["sessions"]:
            raise GrowthError("成长汇总与历史不一致")
    return deepcopy(state)


def summary(task_data, role):
    state = read_growth(task_data)
    values = state["profiles"].get(role, {"xp": 0, "sessions": 0})
    xp = values["xp"]
    return {"xp": xp, "level": 1 + xp // XP_PER_LEVEL,
            "progress": xp % XP_PER_LEVEL, "sessions": values["sessions"],
            "milestones": [m for m in MILESTONES if xp >= m],
            "recent": [e for e in reversed(state["recent"]) if e["role"] == role][:5]}


def atomic_save_task_data(path, data):
    """Replace only after a complete JSON write; old save survives write failures."""
    path = Path(path)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=".task_data-", suffix=".tmp", delete=False) as file:
            tmp = Path(file.name)
            json.dump(data, file, ensure_ascii=False, indent=4)
            file.flush()
            os.fsync(file.fileno())
        os.replace(tmp, path)
    finally:
        if tmp is not None and tmp.exists():
            tmp.unlink()


def record_completion(task_store, completion):
    """Persist only XP and a bounded completion record, with rollback on save error."""
    event = {"id": completion.id, "role": completion.role, "kind": completion.kind,
             "minutes": completion.minutes, "day": completion.day}
    _validate_event(event)
    data = task_store.taskData
    state = read_growth(data)
    if any(e["id"] == event["id"] for e in state["recent"]):
        return False
    profile = state["profiles"].setdefault(event["role"], {"xp": 0, "sessions": 0})
    profile["xp"] += event["minutes"]
    profile["sessions"] += 1
    state["recent"] = (state["recent"] + [event])[-HISTORY_LIMIT:]
    had_key = KEY in data
    old = data.get(KEY)
    data[KEY] = state
    try:
        task_store.save_data()
    except Exception:
        if had_key:
            data[KEY] = old
        else:
            data.pop(KEY, None)
        raise
    return True


class FocusGrowthTracker:
    """Observe only native scheduler phases; each started work interval settles once."""
    def __init__(self, clock=monotonic, today=date.today):
        self._clock = clock
        self._today = today
        self._pending = None
        self.phase = "idle"

    def reset(self):
        self.phase = "idle"
        self._pending = None

    def transition(self, status, minutes, role):
        # Separate Live2D already has its own native settlement; do not
        # silently attribute those intervals to the hidden sprite.
        if role is None:
            self.reset()
            return None
        if status in ("focus_cancel", "tomato_cencel", "tomato_cancel"):
            if ((status == "focus_cancel" and self.phase == "focus") or
                    (status != "focus_cancel" and self.phase in ("pomodoro", "rest"))):
                self.reset()
            return None
        if status == "focus_start" and self.phase == "idle":
            if _valid_role(role) and _valid_minutes(minutes):
                self.phase = "focus"
                self._pending = (uuid4().hex, role, "focus", minutes, self._clock())
            return None
        if status == "tomato_start" and self.phase in ("idle", "rest"):
            if _valid_role(role) and minutes == 25 and type(minutes) is int:
                self.phase = "pomodoro"
                self._pending = (uuid4().hex, role, "pomodoro", 25, self._clock())
            return None
        if ((status == "focus_end" and self.phase == "focus") or
                (status in ("tomato_rest", "tomato_end") and self.phase == "pomodoro")):
            pending = self._pending
            self.reset()
            if status == "tomato_rest":
                self.phase = "rest"
            if pending is not None:
                event_id, start_role, kind, duration, started = pending
                # Scheduler starts its first phase about a second after
                # scheduling the end. Bound tolerance rather than rewarding
                # premature end events or wall-clock jumps.
                if self._clock() - started >= duration * 60 - 5:
                    return Completion(event_id, start_role, kind, duration,
                                      self._today().isoformat())
            return None
        if status == "tomato_end" and self.phase == "rest":
            self.reset()
        return None
