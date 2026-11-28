"""Explicit frame anchors + original vector accessories; never modify source art."""
from collections import OrderedDict
import hashlib
import json
from math import isfinite
from pathlib import Path
import re

from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF, QPixmap

from .wardrobe_state import OPTIONS, WardrobeError, validate_outfit

MAX_FRAMES = 160
MAX_BYTES = 32 * 1024 * 1024
MAX_CACHE = 8
MAX_SIDE = 1024
_TOKEN = re.compile(r"^[\w-]{1,100}$")
_BLOB = re.compile(r"^[0-9a-f]{40}$")


def _json(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 65536:
        raise WardrobeError("装扮锚点文件无效或过大")
    return json.loads(path.read_text(encoding="utf-8"))


def _anchor(value):
    if (not isinstance(value, list) or len(value) != 3
            or any(not isinstance(v, (float, int)) or isinstance(v, bool) or not isfinite(v)
                   for v in value)):
        raise WardrobeError("配件锚点无效")
    x, y, width = value
    if not (0 <= x <= 1 and 0 <= y <= 1 and .04 <= width <= .6
            and width/2 <= x <= 1-width/2):
        raise WardrobeError("配件锚点超出画布")
    return tuple(float(v) for v in value)


def _blob(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 4 * 1024 * 1024:
        raise WardrobeError("锚点源图片无效")
    payload = path.read_bytes()
    return hashlib.sha1(b"blob " + str(len(payload)).encode("ascii") + b"\0" + payload).hexdigest(), len(payload)


class WardrobeRenderer:
    def __init__(self, role_root, config):
        self._anchors = {}
        self.frames = []
        self._cache = OrderedDict()
        self.error = ""
        role_root = Path(role_root)
        path = role_root / "wardrobe.json"
        if not path.exists() and not path.is_symlink():
            return
        try:
            self._load(role_root, config)
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            self._anchors.clear()
            self.frames.clear()
            self.error = str(exc)

    def _load(self, root, config):
        raw = _json(root / "wardrobe.json")
        source_conf = _json(root / "act_conf.json")
        if (not isinstance(raw, dict) or set(raw) != {"version", "actions"}
                or type(raw["version"]) is not int or raw["version"] != 1
                or not isinstance(raw["actions"], dict)):
            raise WardrobeError("装扮锚点版本无效")
        action_dir = root / "action"
        if action_dir.is_symlink() or not action_dir.is_dir():
            raise WardrobeError("素材目录无效")
        total = count = 0
        ambiguous = set()
        for action, spec in raw["actions"].items():
            if (not isinstance(spec, dict) or set(spec) != {"prefix", "frames"}
                    or not isinstance(spec["prefix"], str) or not _TOKEN.fullmatch(spec["prefix"])
                    or not isinstance(spec["frames"], list) or not spec["frames"]):
                raise WardrobeError("动作帧锚点无效")
            prefix = spec["prefix"]
            if source_conf.get(action, {}).get("images") != prefix or action not in config.act_dict:
                continue  # old/changed MOD action: do not guess
            matches = []
            pattern = re.compile(r"^" + re.escape(prefix) + r"_(\d+)\.png$")
            for file in action_dir.iterdir():
                m = pattern.fullmatch(file.name)
                if m:
                    matches.append((int(m.group(1)), file))
            matches.sort(key=lambda pair: pair[0])
            images = config.act_dict[action].images
            if len(matches) != len(images) or len(images) != len(spec["frames"]):
                continue
            for i, ((_, file), image, entry) in enumerate(zip(matches, images, spec["frames"])):
                count += 1
                if count > MAX_FRAMES:
                    raise WardrobeError("装扮标定帧超过上限")
                if (not isinstance(entry, dict) or set(entry) - {"blob", *OPTIONS}
                        or not isinstance(entry.get("blob"), str) or not _BLOB.fullmatch(entry["blob"])):
                    raise WardrobeError("帧校验或配件锚点无效")
                digest, size = _blob(file)
                total += size
                if total > MAX_BYTES:
                    raise WardrobeError("装扮素材读取超过上限")
                if digest != entry["blob"] or image.isNull() or max(image.width(), image.height()) > MAX_SIDE:
                    continue
                anchors = {slot: _anchor(entry[slot]) for slot in OPTIONS if slot in entry}
                if not anchors:
                    continue
                key = image.cacheKey()
                if key in self._anchors and self._anchors[key] != anchors:
                    ambiguous.add(key)
                self._anchors[key] = anchors
                self.frames.append((action, i, image))
        for key in ambiguous:
            self._anchors.pop(key, None)
        self.frames = [entry for entry in self.frames if entry[2].cacheKey() in self._anchors]

    def compose(self, source, outfit):
        """Return source unchanged for unsupported frames or empty outfit."""
        anchors = self._anchors.get(source.cacheKey())
        if not anchors or not outfit or all(outfit.get(k) == "none" for k in OPTIONS):
            return source
        try:
            outfit = validate_outfit(outfit)
        except WardrobeError:
            return source
        layers = tuple((slot, outfit[slot]) for slot in OPTIONS
                       if slot in anchors and outfit[slot] != "none")
        if not layers:
            return source
        key = (source.cacheKey(), layers)
        if key in self._cache:
            self._cache.move_to_end(key)
            return self._cache[key]
        out = QPixmap(source)
        painter = QPainter(out)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            for slot, name in layers:
                x, y, width = anchors[slot]
                painter.save()
                painter.translate(x * source.width(), y * source.height())
                scale = width * source.width()
                painter.scale(scale, scale)
                self._draw(painter, name)
                painter.restore()
        finally:
            painter.end()
        self._cache[key] = out
        if len(self._cache) > MAX_CACHE:
            self._cache.popitem(last=False)
        return out

    @staticmethod
    def _draw(painter, name):
        def polygon(points, color, outline):
            painter.setPen(QPen(QColor(outline), .045))
            painter.setBrush(QColor(color))
            painter.drawPolygon(QPolygonF([QPointF(x, y) for x, y in points]))
        if name in ("bow", "ribbon"):
            color, outline = ("#e76583", "#87304c") if name == "bow" else ("#5aa9ed", "#24588e")
            polygon([(-.5,-.25),(-.08,-.09),(-.08,.09),(-.5,.25)], color, outline)
            polygon([(.5,-.25),(.08,-.09),(.08,.09),(.5,.25)], color, outline)
            painter.setPen(QPen(QColor(outline), .045))
            painter.setBrush(QColor(color).lighter(125))
            painter.drawEllipse(QRectF(-.12,-.12,.24,.24))
        elif name == "star":
            import math
            points = []
            for i in range(10):
                angle = -math.pi/2 + i*math.pi/5
                radius = .46 if i % 2 == 0 else .21
                points.append((math.cos(angle)*radius, math.sin(angle)*radius))
            polygon(points, "#ffd35c", "#9a681d")
        elif name == "pendant":
            polygon([(0,-.39),(.33,0),(0,.39),(-.33,0)], "#52d6b4", "#16796b")
            polygon([(0,-.24),(.18,0),(0,.22),(-.18,0)], "#b3f6df", "#318f7c")
