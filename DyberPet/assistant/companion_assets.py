"""Bounded, independent playback of installed native-role idle artwork.

No import of DyberPet.settings or the main animation worker. The secondaries
never acquire scheduler, inventory or model ownership. Reuse wardrobe frame
identity and original authored action timing without modifying source art.
"""
from dataclasses import dataclass
import json
from math import isfinite, sqrt
from pathlib import Path
import re
from types import SimpleNamespace

from PySide6.QtCore import QSize
from PySide6.QtGui import QImageReader, QPixmap

from .wardrobe_calibration import local_manifest
from .wardrobe_render import WardrobeRenderer
from .wardrobe_state import WardrobeError, empty_outfit, profile_for
from tools.native_sprite_canvas import NativeSpriteCanvas

MAX_IDLE_FRAMES = 1600
MAX_SOURCE_SIDE = 4096
MAX_SOURCE_BYTES = 180 * 1024 * 1024
MAX_FILE_BYTES = 4 * 1024 * 1024
MAX_DECODED_BYTES = 48 * 1024 * 1024
MAX_DISPLAY_SIDE = 240
_PREFIX = re.compile(r"[\w-]{1,100}")


class CompanionError(ValueError):
    pass


def _checked_json(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 1024*1024:
        raise CompanionError("角色配置缺失或超限")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data,dict):
        raise CompanionError("角色配置不是 JSON 对象")
    return data


def role_folder(root, role):
    if (not isinstance(role,str) or not role or role in (".","..","sys")
            or "/" in role or "\\" in role or "\x00" in role
            or len(role)>200 or not role.isprintable()):
        raise CompanionError("无效的本地角色目录")
    root = Path(root)
    folder = root/role
    if root.is_symlink() or folder.is_symlink() or not folder.is_dir():
        raise CompanionError("角色尚未安装或目录为链接")
    if folder.resolve().parent != root.resolve():
        raise CompanionError("角色目录越界")
    return folder


def installed_roles(root, names, main_role):
    result = []
    for name in names:
        if name == main_role or name in result:
            continue
        try:
            path = role_folder(root,name)
            if (path/"pet_conf.json").is_file() and (path/"act_conf.json").is_file():
                result.append(name)
        except (CompanionError,OSError,RuntimeError):
            continue
    return result


@dataclass
class IdleArt:
    role: str
    frames: tuple
    refresh: float
    canvas: object
    renderer: object
    outfit: dict
    width: int
    height: int
    note: str = ""


def load_idle(root, role, task_data):
    folder = role_folder(root,role)
    pet = _checked_json(folder/"pet_conf.json")
    actions = _checked_json(folder/"act_conf.json")
    name = pet.get("default")
    if not isinstance(name,str) or not isinstance(actions.get(name),dict):
        raise CompanionError("角色没有可用的原生默认动作")
    spec = actions[name]
    prefix = spec.get("images")
    if not isinstance(prefix,str) or not _PREFIX.fullmatch(prefix):
        raise CompanionError("默认动作素材前缀无效")
    action_dir = folder/"action"
    if action_dir.is_symlink() or not action_dir.is_dir():
        raise CompanionError("角色动作目录无效")
    pattern = re.compile(re.escape(prefix)+r"_(\d+)\.png")
    paths = []
    for path in action_dir.iterdir():
        match = pattern.fullmatch(path.name)
        if match:
            paths.append((int(match.group(1)),path))
            if len(paths)>MAX_IDLE_FRAMES:
                raise CompanionError("默认动作帧数超过 1600；可切换为主角色使用")
    paths.sort(key=lambda pair:pair[0])
    if not paths or len({n for n,_ in paths})!=len(paths):
        raise CompanionError("默认动作没有可用帧或编号重复")
    sizes = []
    bytes_used = 0
    for _,path in paths:
        if path.is_symlink() or not path.is_file():
            raise CompanionError("默认动作包含无效素材")
        size_bytes = path.stat().st_size
        bytes_used += size_bytes
        if size_bytes>MAX_FILE_BYTES or bytes_used>MAX_SOURCE_BYTES:
            raise CompanionError("陪伴角色素材超过读取上限")
        reader = QImageReader(str(path),b"png")
        size = reader.size()
        if (size.width()<1 or size.height()<1 or max(size.width(),size.height())>MAX_SOURCE_SIDE):
            raise CompanionError("默认动作图片尺寸无效或超限")
        sizes.append(size)
    largest = max(max(s.width(),s.height()) for s in sizes)
    # All frames use ONE scale, preserving authored changes in shape/position.
    # Cap decoded raster bytes for large idle loops rather than loading the
    # entire role's hundreds of special-action images.
    side = min(MAX_DISPLAY_SIDE,int(sqrt(MAX_DECODED_BYTES/(4*len(paths)))))
    factor = min(1.,side/largest)
    frames = []
    for (_,path),size in zip(paths,sizes):
        reader = QImageReader(str(path),b"png")
        target = QSize(max(1,round(size.width()*factor)),max(1,round(size.height()*factor)))
        reader.setScaledSize(target)
        image = reader.read()
        if image.isNull() or image.size()!=target:
            raise CompanionError("默认动作图片解码失败")
        frames.append(QPixmap.fromImage(image))
    refresh = float(spec.get("frame_refresh",.5))
    if not isfinite(refresh) or not .015<=refresh<=10:
        raise CompanionError("默认动作帧间隔无效")
    frames = tuple(frames)
    width = max(p.width() for p in frames)
    height = max(p.height() for p in frames)
    # Include only aliases of this exact prefix, never decode extra actions.
    cfg = SimpleNamespace(width=width,height=height,act_dict={
        key:SimpleNamespace(images=frames) for key,value in actions.items()
        if isinstance(value,dict) and value.get("images")==prefix
    })
    canvas = NativeSpriteCanvas(cfg)
    note = ""
    try:
        manifest = local_manifest(task_data,role)
        renderer = WardrobeRenderer(folder,cfg,manifest=manifest)
        outfit = profile_for(task_data,role)["active"]
        if renderer.error:
            note = "装扮标定异常，保留原图"
    except (WardrobeError,OSError,TypeError,ValueError):
        renderer = WardrobeRenderer(folder,cfg)
        outfit = empty_outfit()
        note = "装扮存档异常，保留原图"
    return IdleArt(role,frames,refresh,canvas,renderer,outfit,
                   canvas.width if canvas.enabled else width,
                   canvas.height if canvas.enabled else height,note)
