"""Local, bounded frame calibration. No modification of role source directories."""
from copy import deepcopy
import json
from pathlib import Path
import re

from .wardrobe_state import OPTIONS, WardrobeError, _valid_role
from .wardrobe_render import (_anchor, _blob, _json, MAX_BYTES, MAX_FRAMES,
                              MAX_SIDE, MAX_MANIFEST_BYTES, _BLOB, _TOKEN)

KEY = "r1_wardrobe_calibration"
MAX_TOTAL = 8 * 1024 * 1024


def _action_name(value):
    # Action labels are JSON keys, not file paths. The native importer accepts
    # e.g. "Idle Pose"; only the PNG prefix needs the strict filename pattern.
    return (isinstance(value, str) and bool(value.strip()) and len(value) <= 200
            and all(ord(ch) >= 32 for ch in value))


def validate_manifest(value):
    if (not isinstance(value, dict) or set(value) != {"version", "actions"}
            or type(value["version"]) is not int or value["version"] != 1
            or not isinstance(value["actions"], dict)):
        raise WardrobeError("本地标定格式无效")
    count = 0
    prefixes = set()
    for action, spec in value["actions"].items():
        if (not _action_name(action)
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
    if len(json.dumps(value, ensure_ascii=False).encode("utf-8")) > MAX_MANIFEST_BYTES:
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
    conf = _json(root / "act_conf.json", 1024 * 1024)
    folder = root / "action"
    if folder.is_symlink() or not folder.is_dir() or not isinstance(conf, dict):
        raise WardrobeError("素材目录或动作配置无效")
    if previous is None:
        path = root / "wardrobe.json"
        previous = _json(path) if path.exists() or path.is_symlink() else {"version":1,"actions":{}}
    previous = validate_manifest(previous)
    old_by_prefix = {spec["prefix"]:spec["frames"] for spec in previous["actions"].values()}
    # A native role may name its default action differently (e.g. "idle").
    # Always prioritize actual configured default and direction aliases.
    essential = [getattr(getattr(config, field, None), "act_name", None)
                 for field in ("default", "left", "right", "up", "down")]
    ordered = list(previous["actions"]) + [x for x in essential if x is not None]
    ordered += ["default", "left_walk", "right_walk"] + sorted(config.act_dict)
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
    by_prefix = {}
    for file in names:
        m = re.fullmatch(r"(.+)_(\d+)\.png", file.name)
        if m:
            by_prefix.setdefault(m.group(1), []).append((int(m.group(2)), file))
    for action in ordered:
        if action in seen_actions:
            continue
        seen_actions.add(action)
        if action not in config.act_dict or not _action_name(action):
            continue
        spec = conf.get(action)
        prefix = spec.get("images") if isinstance(spec, dict) else None
        if not isinstance(prefix, str) or not _TOKEN.fullmatch(prefix) or prefix in used:
            continue
        images = config.act_dict[action].images
        if not images:
            continue
        matches = sorted(by_prefix.get(prefix, ()), key=lambda pair: pair[0])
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


def common_actions(config, draft):
    """Choose actual default/direction actions and explicit walk aliases only."""
    names = {getattr(getattr(config, field, None), "act_name", None)
             for field in ("default", "left", "right", "up", "down")}
    names.update(("default", "idle", "left_walk", "right_walk", "walk", "walking"))
    # An alias of the chosen default may be the canonical group in the draft.
    prefix_by_name = {name: spec["prefix"] for name, spec in draft["actions"].items()}
    return {name for name in prefix_by_name if name in names}


def silhouette_anchors(source, shape="human"):
    """Unverified geometric suggestions, never implicit runtime calibration.

    Use visible alpha bounds, not canvas dimensions or character name. Skip
    opaque/empty images instead of guessing where their actual body is.
    """
    from PySide6.QtGui import QRegion
    if source.isNull() or not source.hasAlphaChannel():
        return {}
    mask = source.mask()
    if mask.isNull():
        return {}
    rect = QRegion(mask).boundingRect()
    if rect.isEmpty() or rect.width() < 12 or rect.height() < 12:
        return {}
    ratios = ({"head":(.25,.32),"neck":(.47,.25),"body":(.69,.52)}
              if shape == "human" else
              {"head":(.24,.32),"neck":(.56,.25),"body":(.77,.52)})
    result = {}
    for slot, (vertical, relative_width) in ratios.items():
        w = min(.6, max(.04, rect.width() * relative_width/source.width()))
        x = (rect.x() + rect.width()/2)/source.width()
        x = max(w/2, min(1-w/2,x))
        y = (rect.y() + rect.height()*vertical)/source.height()
        result[slot] = [round(x,4), round(max(0,min(1,y)),4), round(w,4)]
        # Round-off at extreme edges must not produce invalid anchors.
        try:
            _anchor(result[slot])
        except WardrobeError:
            result.pop(slot)
    return result


def suggest_frames(frames, actions, shape="human"):
    """Fill only absent slots in selected actions; return count of changed frames."""
    changed = 0
    for action, _, source, entry in frames:
        if action not in actions:
            continue
        suggestions = silhouette_anchors(source, shape)
        missing = {slot: value for slot, value in suggestions.items() if slot not in entry}
        if missing:
            entry.update(missing)
            changed += 1
    return changed


def compact_manifest(draft):
    # Keep complete frame ordering within a calibrated group, but drop
    # unrelated groups. An empty override intentionally disables author layers.
    return validate_manifest({"version":1,"actions":{
        name: spec for name,spec in draft["actions"].items()
        if any(any(slot in entry for slot in OPTIONS) for entry in spec["frames"])
    }})
