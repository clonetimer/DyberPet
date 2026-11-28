"""R1-C2: deterministic local expeditions and offline collection.

Activity credits come only from persisted focus XP, not OS usage monitoring.
Departure, recall and claim update the same task save as XP; no cross-file
wallet or separately issued reward exists.
"""
from copy import deepcopy
from dataclasses import dataclass
from uuid import uuid4

from .growth import GrowthError, summary

KEY = "r1_exploration"
RECENT_LIMIT = 10
XP_PER_ACTIVITY = 5
MAX_TIMESTAMP = 253402300799


class ExplorationError(ValueError):
    pass


@dataclass(frozen=True)
class Route:
    name: str
    cost: int
    seconds: int
    level: int
    collectible: str
    description: str


ROUTES = {
    "park": Route("林间散步", 5, 900, 1, "林间叶片", "在安静的小径拾起一片特别的叶子。"),
    "library": Route("星光图书馆", 10, 2700, 2, "星纹书签", "在书架之间寻找一枚星纹书签。"),
    "observatory": Route("山顶观星台", 20, 7200, 3, "观星纪念徽章", "在山顶看星空，带回一枚纪念徽章。"),
}


def _role(value):
    return isinstance(value, str) and bool(value.strip()) and len(value) <= 200


def _timestamp(value):
    if type(value) is not int or not 0 <= value <= MAX_TIMESTAMP:
        raise ExplorationError("本地时间无效")
    return value


def _trip(trip):
    if (not isinstance(trip, dict) or set(trip) != {"id", "route", "started_at"}
            or not isinstance(trip["id"], str) or len(trip["id"]) != 32
            or any(ch not in "0123456789abcdef" for ch in trip["id"])
            or not isinstance(trip["route"], str) or trip["route"] not in ROUTES):
        raise ExplorationError("探索记录无效；原存档保留")
    _timestamp(trip["started_at"])
    if trip["started_at"] > MAX_TIMESTAMP - ROUTES[trip["route"]].seconds:
        raise ExplorationError("探索开始时间超出范围")


def _new_profile():
    return {"active": None, "collected": {}, "recent": []}


def read_state(task_data):
    if KEY not in task_data:
        return {"version": 1, "profiles": {}}
    state = task_data[KEY]
    if (not isinstance(state, dict) or set(state) != {"version", "profiles"}
            or type(state["version"]) is not int or state["version"] != 1
            or not isinstance(state["profiles"], dict)):
        raise ExplorationError("探索存档版本或格式无效；原数据保留")
    ids = set()
    for role, profile in state["profiles"].items():
        if (not _role(role) or not isinstance(profile, dict)
                or set(profile) != {"active", "collected", "recent"}
                or not isinstance(profile["collected"], dict)
                or not isinstance(profile["recent"], list)
                or len(profile["recent"]) > RECENT_LIMIT):
            raise ExplorationError("角色探索存档无效")
        for route, count in profile["collected"].items():
            if route not in ROUTES or type(count) is not int or count < 1:
                raise ExplorationError("收藏记录无效")
        if profile["active"] is not None:
            _trip(profile["active"])
            if profile["active"]["id"] in ids:
                raise ExplorationError("探索编号重复")
            ids.add(profile["active"]["id"])
        observed = {}
        for entry in profile["recent"]:
            if (not isinstance(entry, dict) or set(entry) != {"trip", "claimed_at"}):
                raise ExplorationError("历史探索记录无效")
            trip = entry["trip"]
            _trip(trip)
            if trip["id"] in ids:
                raise ExplorationError("探索编号重复")
            ids.add(trip["id"])
            if _timestamp(entry["claimed_at"]) < trip["started_at"] + ROUTES[trip["route"]].seconds:
                raise ExplorationError("探索领取时间早于完成时间")
            observed[trip["route"]] = observed.get(trip["route"], 0) + 1
        if any(count > profile["collected"].get(route, 0) for route, count in observed.items()):
            raise ExplorationError("探索历史与收藏汇总不一致")
    return deepcopy(state)


def _growth(task_data, role):
    if not _role(role):
        raise ExplorationError("请先选择角色")
    try:
        return summary(task_data, role)
    except GrowthError as exc:
        raise ExplorationError(str(exc)) from exc


def _balance(growth, profile):
    earned = growth["xp"] // XP_PER_ACTIVITY
    spent = sum(ROUTES[k].cost * n for k, n in profile["collected"].items())
    if profile["active"] is not None:
        spent += ROUTES[profile["active"]["route"]].cost
    if spent > earned:
        raise ExplorationError("活跃值与成长存档不一致；暂停探索，原存档保留")
    return earned, spent


def snapshot(task_data, role, now):
    now = _timestamp(now)
    growth = _growth(task_data, role)
    profile = read_state(task_data)["profiles"].get(role, _new_profile())
    earned, spent = _balance(growth, profile)
    active = profile["active"]
    remaining = 0
    clock_rollback = False
    if active:
        route = ROUTES[active["route"]]
        clock_rollback = now < active["started_at"]
        remaining = max(0, active["started_at"] + route.seconds - now)
    return {"level": growth["level"], "earned": earned, "spent": spent,
            "available": earned - spent, "active": active,
            "remaining": remaining, "clock_rollback": clock_rollback,
            "ready": bool(active and not clock_rollback and remaining == 0),
            "collected": profile["collected"], "recent": list(reversed(profile["recent"]))}


def _save(store, state):
    data = store.taskData
    existed = KEY in data
    old = data.get(KEY)
    data[KEY] = state
    try:
        store.save_data()
    except Exception:
        if existed:
            data[KEY] = old
        else:
            data.pop(KEY, None)
        raise


def depart(store, role, route_id, now):
    now = _timestamp(now)
    if not isinstance(route_id, str) or route_id not in ROUTES:
        raise ExplorationError("未知探索路线")
    info = snapshot(store.taskData, role, now)
    route = ROUTES[route_id]
    if info["active"] is not None:
        raise ExplorationError("该角色已有探索，请先领取或召回")
    if info["level"] < route.level:
        raise ExplorationError("角色等级尚未解锁该路线")
    if info["available"] < route.cost:
        raise ExplorationError("活跃值不足，先完成专注")
    trip = {"id": uuid4().hex, "route": route_id, "started_at": now}
    _trip(trip)
    state = read_state(store.taskData)
    state["profiles"].setdefault(role, _new_profile())["active"] = trip
    _save(store, state)
    return deepcopy(trip)


def _current(store, role, trip_id, now):
    info = snapshot(store.taskData, role, now)
    active = info["active"]
    if not active or active["id"] != trip_id:
        raise ExplorationError("探索状态已变化，请刷新后操作")
    if info["clock_rollback"]:
        raise ExplorationError("本地时间早于出发时间；请校正时间后重试")
    return info


def claim(store, role, trip_id, now):
    info = _current(store, role, trip_id, now)
    if not info["ready"]:
        raise ExplorationError("探索尚未完成")
    state = read_state(store.taskData)
    profile = state["profiles"][role]
    trip = profile["active"]
    route_id = trip["route"]
    profile["collected"][route_id] = profile["collected"].get(route_id, 0) + 1
    profile["recent"] = (profile["recent"] + [
        {"trip": trip, "claimed_at": now}])[-RECENT_LIMIT:]
    profile["active"] = None
    _save(store, state)
    return ROUTES[route_id].collectible


def recall(store, role, trip_id, now):
    info = _current(store, role, trip_id, now)
    if info["ready"]:
        raise ExplorationError("探索已完成，请领取收藏")
    state = read_state(store.taskData)
    state["profiles"][role]["active"] = None
    _save(store, state)
    return ROUTES[info["active"]["route"]].cost
