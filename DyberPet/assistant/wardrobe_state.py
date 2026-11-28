"""R1-E1: per-role wardrobe and three local outfits in the existing save."""
from copy import deepcopy

KEY = "r1_wardrobe"
OPTIONS = {
    "body": {"none": "无", "vest": "海蓝马甲", "coat": "松绿外套"},
    "neck": {"none": "无", "ribbon": "蓝色领结", "pendant": "碧绿吊坠"},
    "head": {"none": "无", "bow": "绯红蝴蝶结", "star": "金色星饰"},
}
PRESETS = ("1", "2", "3")


class WardrobeError(ValueError):
    pass


def empty_outfit():
    return {slot: "none" for slot in OPTIONS}


def validate_outfit(value):
    if (not isinstance(value, dict) or set(value) not in (set(OPTIONS), {"head", "neck"})
            or any(not isinstance(v, str) or v not in OPTIONS[k]
                   for k, v in value.items())):
        raise WardrobeError("装扮方案无效")
    # E1 outfits lack body: migrate in memory without overwriting the save on read.
    return {**empty_outfit(), **value}


def _valid_role(role):
    return isinstance(role, str) and bool(role.strip()) and len(role) <= 200


def read_state(data):
    if KEY not in data:
        return {"version": 1, "profiles": {}}
    state = data[KEY]
    if (not isinstance(state, dict) or set(state) != {"version", "profiles"}
            or type(state["version"]) is not int or state["version"] != 1
            or not isinstance(state["profiles"], dict) or len(state["profiles"]) > 512):
        raise WardrobeError("装扮存档无效；保留原数据")
    for role, profile in state["profiles"].items():
        if (not _valid_role(role) or not isinstance(profile, dict)
                or set(profile) != {"active", "presets"} or not isinstance(profile["presets"], dict)
                or any(k not in PRESETS for k in profile["presets"])):
            raise WardrobeError("角色装扮存档无效")
        validate_outfit(profile["active"])
        for outfit in profile["presets"].values():
            validate_outfit(outfit)
    normalized = deepcopy(state)
    for profile in normalized["profiles"].values():
        profile["active"] = validate_outfit(profile["active"])
        profile["presets"] = {k: validate_outfit(v) for k, v in profile["presets"].items()}
    return normalized


def profile_for(data, role):
    if not _valid_role(role):
        raise WardrobeError("角色标识无效")
    return read_state(data)["profiles"].get(role, {"active": empty_outfit(), "presets": {}})


def apply_outfit(store, role, outfit, preset=None):
    """Apply and optionally save a preset in one atomic task-data write."""
    outfit = validate_outfit(outfit)
    if not _valid_role(role) or (preset is not None and preset not in PRESETS):
        raise WardrobeError("角色或方案编号无效")
    data = store.taskData
    state = read_state(data)
    profile = state["profiles"].setdefault(role, {"active": empty_outfit(), "presets": {}})
    profile["active"] = outfit
    if preset is not None:
        profile["presets"][preset] = dict(outfit)
    read_state({KEY: state})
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
    return dict(outfit)
