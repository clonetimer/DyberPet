"""R1-G2 local room: cosmetic layout and references to earned collections."""
from copy import deepcopy
from time import time

from .exploration import ROUTES, ExplorationError, read_state as read_exploration, snapshot

KEY = "r1_room"
COLS, ROWS = 6, 3
THEMES = {
    "warm": ("暖木小屋", "#f5e8d8", "#dcbda2", "#d3a988", "#6a5247"),
    "forest": ("森林小屋", "#deebd9", "#b5c5a5", "#a2b596", "#415a49"),
    "night": ("星夜小屋", "#303b5b", "#52617b", "#414b68", "#e7e5ed"),
}
FURNITURE = {
    "sofa": "双人沙发", "desk": "书桌", "lamp": "落地灯",
    "plant": "绿植", "shelf": "收藏柜", "rug": "地毯",
}
MAX_DISPLAY = 3


class RoomError(ValueError):
    pass


def default_room():
    return {"version": 1, "theme": "warm",
            "furniture": {"shelf":[1,0], "plant":[4,0], "sofa":[2,1],
                          "desk":[0,2], "lamp":[5,1], "rug":[3,2]},
            "display": []}


def _role(value):
    return (isinstance(value,str) and bool(value.strip())
            and len(value)<=200 and value.isprintable())


def validate_room(value):
    if (not isinstance(value,dict) or set(value)!={"version","theme","furniture","display"}
            or type(value["version"]) is not int or value["version"]!=1
            or not isinstance(value["theme"],str) or value["theme"] not in THEMES
            or not isinstance(value["furniture"],dict)
            or not isinstance(value["display"],list) or len(value["display"])>MAX_DISPLAY):
        raise RoomError("房间存档无效；原数据保留")
    occupied = set()
    for item,pos in value["furniture"].items():
        if (item not in FURNITURE or not isinstance(pos,list) or len(pos)!=2
                or any(type(v) is not int for v in pos)
                or not 0<=pos[0]<COLS or not 0<=pos[1]<ROWS
                or tuple(pos) in occupied):
            raise RoomError("家具位置无效或发生重叠")
        occupied.add(tuple(pos))
    seen = set()
    for item in value["display"]:
        if (not isinstance(item,dict) or set(item)!={"role","route"}
                or not _role(item["role"]) or not isinstance(item["route"],str)
                or item["route"] not in ROUTES):
            raise RoomError("收藏展示记录无效")
        key = item["role"],item["route"]
        if key in seen:
            raise RoomError("相同收藏不可重复展示")
        seen.add(key)
    return deepcopy(value)


def read_room(data):
    return validate_room(data[KEY]) if KEY in data else default_room()


def place(room,item,col,row):
    value = validate_room(room)
    if item not in FURNITURE or type(col) is not int or type(row) is not int:
        raise RoomError("未知家具或位置")
    if not 0<=col<COLS or not 0<=row<ROWS:
        raise RoomError("请在房间网格内布置")
    previous = value["furniture"].get(item)
    for other,pos in tuple(value["furniture"].items()):
        if other!=item and pos==[col,row]:
            # Moving an already placed item swaps cells. A new item replaces
            # the occupied cell, leaving the old furniture in the catalogue.
            if previous is not None:
                value["furniture"][other] = previous
            else:
                value["furniture"].pop(other)
            break
    value["furniture"][item] = [col,row]
    return validate_room(value)


def remove_at(room,col,row):
    value = validate_room(room)
    for item,pos in tuple(value["furniture"].items()):
        if pos==[col,row]:
            value["furniture"].pop(item)
    return value


def owned_collectibles(data,roles):
    """No currency or copied rewards: query existing claimed collections."""
    state = read_exploration(data)
    allowed = set(roles)
    owned = {}
    now = int(time())
    for role,profile in state["profiles"].items():
        if role not in allowed or not profile["collected"]:
            continue
        info = snapshot(data,role,now)
        for route,count in info["collected"].items():
            owned[(role,route)] = count
    return owned


def set_display(room,role,route,owned):
    value = validate_room(room)
    if (role,route) not in owned:
        raise RoomError("只能展示已经领取的收藏")
    record = {"role":role,"route":route}
    if record in value["display"]:
        return value
    if len(value["display"])>=MAX_DISPLAY:
        raise RoomError("最多展示三项收藏；请先移除一项")
    value["display"].append(record)
    return validate_room(value)


def save_room(store,room,roles):
    value = validate_room(room)
    if value["display"]:
        owned = owned_collectibles(store.taskData,roles)
        if any((item["role"],item["route"]) not in owned for item in value["display"]):
            raise RoomError("部分展示收藏已不可用；请移除后保存")
    data = store.taskData
    # Refuse to silently replace a corrupt existing save.
    read_room(data)
    existed,old = KEY in data,data.get(KEY)
    data[KEY] = value
    try:
        store.save_data()
    except Exception:
        if existed:
            data[KEY] = old
        else:
            data.pop(KEY,None)
        raise
    return deepcopy(value)
