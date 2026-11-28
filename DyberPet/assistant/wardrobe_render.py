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

# Cover the pinned large native Genshin role families (up to 1172 frames)
# without removing importer/renderer resource bounds.
MAX_FRAMES = 1600
MAX_BYTES = 180 * 1024 * 1024
MAX_MANIFEST_BYTES = 512 * 1024
MAX_CACHE = 8
MAX_SIDE = 1024
_TOKEN = re.compile(r"^[\w-]{1,100}$")
_BLOB = re.compile(r"^[0-9a-f]{40}$")


def _json(path, limit=MAX_MANIFEST_BYTES):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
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
    def __init__(self, role_root, config, *, manifest=None):
        self._anchors = {}
        self.frames = []
        self._cache = OrderedDict()
        self.error = ""
        role_root = Path(role_root)
        path = role_root / "wardrobe.json"
        if manifest is None and not path.exists() and not path.is_symlink():
            return
        try:
            self._load(role_root, config, manifest)
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            self._anchors.clear()
            self.frames.clear()
            self.error = str(exc)

    def _load(self, root, config, manifest=None):
        raw = _json(root / "wardrobe.json") if manifest is None else manifest
        source_conf = _json(root / "act_conf.json", 1024 * 1024)
        if (not isinstance(raw, dict) or set(raw) != {"version", "actions"}
                or type(raw["version"]) is not int or raw["version"] != 1
                or not isinstance(raw["actions"], dict)):
            raise WardrobeError("装扮锚点版本无效")
        action_dir = root / "action"
        if action_dir.is_symlink() or not action_dir.is_dir():
            raise WardrobeError("素材目录无效")
        total = count = 0
        ambiguous = set()
        files_by_prefix = {}
        for file in action_dir.iterdir():
            m = re.fullmatch(r"(.+)_(\d+)\.png", file.name)
            if m:
                files_by_prefix.setdefault(m.group(1), []).append((int(m.group(2)), file))
        if sum(len(items) for items in files_by_prefix.values()) > 20000:
            raise WardrobeError("角色素材目录过大")
        aliases_by_prefix = {}
        for name, spec in source_conf.items():
            if isinstance(spec, dict) and isinstance(spec.get("images"), str) and name in config.act_dict:
                aliases_by_prefix.setdefault(spec["images"], []).append(name)
        for action, spec in raw["actions"].items():
            if (not isinstance(spec, dict) or set(spec) != {"prefix", "frames"}
                    or not isinstance(spec["prefix"], str) or not _TOKEN.fullmatch(spec["prefix"])
                    or not isinstance(spec["frames"], list) or not spec["frames"]):
                raise WardrobeError("动作帧锚点无效")
            prefix = spec["prefix"]
            if source_conf.get(action, {}).get("images") != prefix or action not in config.act_dict:
                continue  # old/changed MOD action: do not guess
            matches = sorted(files_by_prefix.get(prefix, ()), key=lambda pair: pair[0])
            if len({number for number, _ in matches}) != len(matches):
                continue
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
                anchors = {slot: _anchor(entry[slot]) for slot in OPTIONS if slot in entry}
                if not anchors:
                    continue
                digest, size = _blob(file)
                total += size
                if total > MAX_BYTES:
                    raise WardrobeError("装扮素材读取超过上限")
                if digest != entry["blob"] or image.isNull() or max(image.width(), image.height()) > MAX_SIDE:
                    continue
                # Native Act.init_act may create separate scaled QPixmaps
                # for two action names sharing the same source PNG prefix.
                # Associate only exact configured aliases, at the same index
                # and loaded size; never infer identity from a display name.
                for alias in aliases_by_prefix.get(prefix, (action,)):
                    alias_images = config.act_dict[alias].images
                    if len(alias_images) != len(images):
                        continue
                    candidate = alias_images[i]
                    if candidate.isNull() or candidate.size() != image.size():
                        continue
                    key = candidate.cacheKey()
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
        out = self.preview(source, outfit, anchors)
        self._cache[key] = out
        if len(self._cache) > MAX_CACHE:
            self._cache.popitem(last=False)
        return out

    @classmethod
    def preview(cls, source, outfit, anchors):
        """Uncached composition shared by the calibration preview and runtime."""
        outfit = validate_outfit(outfit)
        layers = [(slot, outfit[slot]) for slot in OPTIONS
                  if slot in anchors and outfit[slot] != "none"]
        if not layers or source.isNull():
            return source
        out = QPixmap(source)
        for slot, name in layers:
            # Garment is its own transparent layer. Clip it to the authored
            # silhouette; head/neck accessories may extend within the canvas.
            layer = QPixmap(source.size())
            layer.fill(Qt.GlobalColor.transparent)
            painter = QPainter(layer)
            try:
                painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                x, y, width = _anchor(list(anchors[slot]))
                painter.save()
                painter.translate(x * source.width(), y * source.height())
                scale = width * source.width()
                painter.scale(scale, scale)
                cls._draw(painter, name)
                painter.restore()
                if slot == "body":
                    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
                    painter.drawPixmap(0, 0, source)
            finally:
                painter.end()
            painter = QPainter(out)
            try:
                painter.drawPixmap(0, 0, layer)
            finally:
                painter.end()
        return out

    @staticmethod
    def _draw(painter, name):
        def polygon(points, color, outline):
            painter.setPen(QPen(QColor(outline), .045))
            painter.setBrush(QColor(color))
            painter.drawPolygon(QPolygonF([QPointF(x, y) for x, y in points]))
        if name in ("vest", "coat"):
            color, dark, light = (("#397ac2", "#254a7d", "#87b9eb") if name == "vest"
                                  else ("#397c68", "#215044", "#a2c9a6"))
            polygon([(-.47,-.28),(-.22,-.40),(-.08,-.18),
                     (0,-.09),(.08,-.18),(.22,-.40),(.47,-.28),
                     (.48,.34),(-.48,.34)], color, dark)
            polygon([(-.22,-.39),(-.02,-.08),(-.19,.02),(-.30,-.23)], light, dark)
            polygon([(.22,-.39),(.02,-.08),(.19,.02),(.30,-.23)], light, dark)
            painter.setPen(QPen(QColor(dark), .035))
            painter.drawLine(QPointF(0,-.08), QPointF(0,.34))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#f8dfa2"))
            for y in (.04, .18):
                painter.drawEllipse(QRectF(.055,y,.065,.065))
        elif name in ("bow", "ribbon"):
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
