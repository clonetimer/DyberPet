"""Local, bounded frame calibration. No modification of role source directories."""
from copy import deepcopy
import json
from pathlib import Path
import re

from .wardrobe_state import OPTIONS, WardrobeError, _valid_role
from .wardrobe_render import _anchor, _blob, _json, MAX_BYTES, MAX_FRAMES, MAX_SIDE, _BLOB, _TOKEN

KEY = "r1_wardrobe_calibration"
MAX_TOTAL = 256 * 1024


def validate_manifest(value):
    if (not isinstance(value, dict) or set(value) != {"version", "actions"}
            or type(value["version"]) is not int or value["version"] != 1
            or not isinstance(value["actions"], dict)):
        raise WardrobeError("本地标定格式无效")
    count = 0
    prefixes = set()
    for action, spec in value["actions"].items():
        if (not isinstance(action, str) or not _TOKEN.fullmatch(action)
                or not isinstance(spec, dict) or set(spec) != {"prefix", "frames"}
                or not isinstance(spec["prefix"], str) or not _TOKEN.fullmatch(spec["prefix"])
                or spec["prefix"] in prefixes or not isinstance(spec["frames"], list)
                or not spec["frames"]):
            raise WardrobeError("本地动作标定无效")
        prefixes.add(spec["prefix"])
        count += len(spec["frames"])
        if count > MAX_FRAMES:
            raise WardrobeError("本地标定帧超过上限")
        for entry in spec["frames"]:
            if (not isinstance(entry, dict) or set(entry) - {"blob", *OPTIONS}
                    or not isinstance(entry.get("blob"), str) or not _BLOB.fullmatch(entry["blob"])):
                raise WardrobeError("本地帧标定无效")
            for slot in OPTIONS:
                if slot in entry:
                    _anchor(entry[slot])
    if len(json.dumps(value, ensure_ascii=False).encode("utf-8")) > 65536:
        raise WardrobeError("本地标定过大")
    return deepcopy(value)


def _read(data):
    if KEY not in data:
        return {"version": 1, "roles": {}}
    state = data[KEY]
    if (not isinstance(state, dict) or set(state) != {"version", "roles"}
            or type(state["version"]) is not int or state["version"] != 1
            or not isinstance(state["roles"], dict) or len(state["roles"]) > 64):
        raise WardrobeError("本地标定存档无效；原数据保留")
    for role, manifest in state["roles"].items():
        if not _valid_role(role):
            raise WardrobeError("角色标定标识无效")
        validate_manifest(manifest)
    if len(json.dumps(state, ensure_ascii=False).encode("utf-8")) > MAX_TOTAL:
        raise WardrobeError("本地标定总大小超限")
    return deepcopy(state)


def local_manifest(data, role):
    return _read(data)["roles"].get(role)


def save_manifest(store, role, manifest):
    if not _valid_role(role):
        raise WardrobeError("角色标识无效")
    data = store.taskData
    state = _read(data)
    if manifest is None:
        state["roles"].pop(role, None)
    else:
        state["roles"][role] = validate_manifest(manifest)
    _read({KEY: state})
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


def build_draft(root, config, previous=None):
    """Enumerate actual loaded native frames, only whole actions within limits."""
    root = Path(root)
    conf = _json(root / "act_conf.json")
    folder = root / "action"
    if folder.is_symlink() or not folder.is_dir() or not isinstance(conf, dict):
        raise WardrobeError("素材目录或动作配置无效")
    if previous is None:
        path = root / "wardrobe.json"
        previous = _json(path) if path.exists() or path.is_symlink() else {"version":1,"actions":{}}
    previous = validate_manifest(previous)
    old_by_prefix = {spec["prefix"]:spec["frames"] for spec in previous["actions"].values()}
    ordered = list(previous["actions"]) + ["default"] + sorted(config.act_dict)
    draft = {"version": 1, "actions": {}}
    frames = []
    used = set()
    seen_actions = set()
    bytes_used = 0
    skipped = 0
    # Directory enumeration once, and no untrusted paths supplied by a manifest.
    names = list(folder.iterdir())
    if len(names) > 20000:
        raise WardrobeError("角色素材目录过大")
    for action in ordered:
        if action in seen_actions:
            continue
        seen_actions.add(action)
        if action not in config.act_dict or not isinstance(action, str) or not _TOKEN.fullmatch(action):
            continue
        spec = conf.get(action)
        prefix = spec.get("images") if isinstance(spec, dict) else None
        if not isinstance(prefix, str) or not _TOKEN.fullmatch(prefix) or prefix in used:
            continue
        images = config.act_dict[action].images
        if not images:
            continue
        pattern = re.compile(r"^" + re.escape(prefix) + r"_(\d+)\.png$")
        matches = [(int(m.group(1)), file) for file in names if (m := pattern.fullmatch(file.name))]
        matches.sort(key=lambda pair: pair[0])
        if (len(matches) != len(images) or len({n for n, _ in matches}) != len(matches)
                or len(frames) + len(images) > MAX_FRAMES):
            skipped += 1
            continue
        entries = []
        size = 0
        try:
            for i, ((_, file), source) in enumerate(zip(matches, images)):
                digest, nbytes = _blob(file)
                size += nbytes
                if (bytes_used + size > MAX_BYTES or source.isNull()
                        or max(source.width(), source.height()) > MAX_SIDE):
                    raise WardrobeError("素材超出标定限制")
                entry = {"blob": digest}
                previous_frames = old_by_prefix.get(prefix, [])
                if i < len(previous_frames) and previous_frames[i]["blob"] == digest:
                    entry.update(deepcopy(previous_frames[i]))
                entries.append(entry)
        except (WardrobeError, OSError, ValueError, TypeError):
            skipped += 1
            continue
        used.add(prefix)
        bytes_used += size
        draft["actions"][action] = {"prefix": prefix, "frames": entries}
        frames.extend((action, i, source, entry) for i, (source, entry) in enumerate(zip(images, entries)))
    validate_manifest(draft)
    return draft, frames, skipped
