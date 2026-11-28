"""R1-G3 local partner relationships, not another reward system.

Only a completed, visible room event writes one relationship record. Selection
uses existing virtual mood/traits and the actual earned collections. No network,
model, external activity sampling, XP, FV, currency, or offline accumulation.
"""
from copy import deepcopy
from dataclasses import dataclass
from itertools import combinations

from .autonomy_state import read_state as read_mood, warmth_at, MoodError
from .exploration import snapshot, ExplorationError
from .room_state import validate_room, owned_collectibles

KEY = "r1_social"
MAX_PAIRS = 512
MAX_RECENT = 24
MAX_TIMESTAMP = 253402300799
MAX_EVENTS = 1000000000
MANUAL_INTERVAL = 15
PAIR_INTERVAL = 45
AUTO_INTERVAL = 180
AUTO_WAIT = 60
EVENT_SECONDS = 6.0
KINDS = {
    "greet": ("伙伴问候", None, 2),
    "rest": ("一起休息", "sofa", 3),
    "study": ("一起陪读", "desk", 3),
    "collection": ("欣赏收藏", "shelf", 4),
}


class SocialError(ValueError):
    pass


def _role(value):
    return isinstance(value,str) and bool(value.strip()) and len(value)<=200 and value.isprintable()


def pair_key(a,b):
    if not _role(a) or not _role(b) or a==b:
        raise SocialError("请选择两位不同角色")
    return tuple(sorted((a,b)))


def _time(value):
    if type(value) is not int or not 0<value<=MAX_TIMESTAMP:
        raise SocialError("本地时间无效")
    return value


def blank():
    return {"version":1,"pairs":[],"recent":[],"last_at":0}


def read_social(data):
    if KEY not in data:
        return blank()
    value=data[KEY]
    if (not isinstance(value,dict) or set(value)!={"version","pairs","recent","last_at"}
            or type(value["version"]) is not int or value["version"]!=1
            or type(value["last_at"]) is not int or not 0<=value["last_at"]<=MAX_TIMESTAMP
            or not isinstance(value["pairs"],list) or len(value["pairs"])>MAX_PAIRS
            or not isinstance(value["recent"],list) or len(value["recent"])>MAX_RECENT):
        raise SocialError("伙伴关系存档无效；保留原数据")
    pairs={}
    for row in value["pairs"]:
        if (not isinstance(row,dict) or set(row)!={"roles","points","events","last_at"}
                or not isinstance(row["roles"],list) or len(row["roles"])!=2
                or tuple(row["roles"])!=pair_key(*row["roles"])
                or type(row["points"]) is not int or not 0<=row["points"]<=100
                or type(row["events"]) is not int or not 1<=row["events"]<=MAX_EVENTS
                or type(row["last_at"]) is not int or not 0<row["last_at"]<=value["last_at"]):
            raise SocialError("伙伴关系记录无效")
        key=tuple(row["roles"])
        if key in pairs:
            raise SocialError("重复伙伴关系")
        pairs[key]=row
    last=0
    for event in value["recent"]:
        if (not isinstance(event,dict) or set(event)!={"roles","kind","at","auto"}
                or not isinstance(event["roles"],list) or len(event["roles"])!=2
                or tuple(event["roles"]) not in pairs
                or not isinstance(event["kind"],str) or event["kind"] not in KINDS
                or type(event["auto"]) is not bool or type(event["at"]) is not int
                or not last<event["at"]<=pairs[tuple(event["roles"])]["last_at"]):
            raise SocialError("伙伴互动历史无效")
        last=event["at"]
    if value["pairs"]:
        if max(row["last_at"] for row in value["pairs"])!=value["last_at"]:
            raise SocialError("伙伴互动时间不一致")
    elif value["last_at"] or value["recent"]:
        raise SocialError("伙伴互动历史缺少关系记录")
    if value["recent"] and last!=value["last_at"]:
        raise SocialError("伙伴互动历史时间不一致")
    return deepcopy(value)


def relationship(data,a,b):
    pair=pair_key(a,b)
    return next((row for row in read_social(data)["pairs"] if tuple(row["roles"])==pair),
                {"roles":list(pair),"points":0,"events":0,"last_at":0})


def relationship_label(points):
    return "默契伙伴" if points>=80 else ("好朋友" if points>=40 else
           ("熟悉" if points>=15 else "初识"))


@dataclass(frozen=True)
class Interaction:
    roles: tuple
    kind: str
    auto: bool = False


def eligible_roles(data,roles,now):
    _time(now)
    result=[]
    for role in dict.fromkeys(roles):
        if _role(role) and snapshot(data,role,now)["active"] is None:
            result.append(role)
    return tuple(result)


def available_kinds(data,room,pair):
    room=validate_room(room)
    result=["greet"]
    for kind in ("rest","study"):
        if KINDS[kind][1] in room["furniture"]:
            result.append(kind)
    if "shelf" in room["furniture"] and owned_collectibles(data,pair):
        result.append("collection")
    return tuple(result)


def _check(data,room,event,roles,now):
    _time(now)
    if (type(event) is not Interaction or type(event.auto) is not bool
            or type(event.roles) is not tuple or len(event.roles)!=2
            or event.roles!=pair_key(*event.roles) or not isinstance(event.kind,str)
            or event.kind not in KINDS):
        raise SocialError("伙伴互动参数无效")
    if not set(event.roles).issubset(eligible_roles(data,roles,now)):
        raise SocialError("角色不在房间或仍有探索任务")
    if event.kind not in available_kinds(data,room,event.roles):
        raise SocialError("缺少此活动需要的家具或已领取收藏")
    state=read_social(data)
    interval=AUTO_INTERVAL if event.auto else MANUAL_INTERVAL
    if state["last_at"] and now-state["last_at"]<interval:
        raise SocialError("伙伴互动需要休息间隔；请稍后再试")
    row=next((row for row in state["pairs"] if tuple(row["roles"])==event.roles),None)
    if row is not None and now-row["last_at"]<PAIR_INTERVAL:
        raise SocialError("这对伙伴正在休息；请稍后再试")
    if row is None and len(state["pairs"])>=MAX_PAIRS:
        raise SocialError("伙伴关系数量已达上限")
    return state,row


def plan(data,room,pair,roles,now,kind=None,auto=False):
    pair=pair_key(*pair)
    choices=available_kinds(data,room,pair)
    if kind is None:
        profiles=read_mood(data)["profiles"]
        personalities=[profiles.get(role,{}).get("personality","balanced") for role in pair]
        warmth=[warmth_at(profiles[role],now) if role in profiles else 30 for role in pair]
        # A quiet pair prefers the sofa. Higher warmth/lively character can
        # greet or share earned collectibles; no invented character lore.
        if "rest" in choices and ("quiet" in personalities or min(warmth)<35):
            kind="rest"
        elif "collection" in choices and max(warmth)>=55:
            kind="collection"
        elif "study" in choices and "lively" not in personalities:
            kind="study"
        else:
            kind="greet"
    event=Interaction(pair,kind,auto)
    _check(data,room,event,roles,now)
    return event


def next_auto(data,room,roles,now):
    ready=eligible_roles(data,roles,now)
    pairs=list(combinations(ready,2))
    pairs.sort(key=lambda pair:(relationship(data,*pair)["last_at"],pair_key(*pair)))
    for pair in pairs:
        try:
            return plan(data,room,pair,ready,now,auto=True)
        except SocialError:
            continue
    return None


def complete(store,room,event,roles,now):
    """Re-check real state at completion and write exactly one atomic record."""
    data=store.taskData
    state,row=_check(data,room,event,roles,now)
    if row is None:
        row={"roles":list(event.roles),"points":0,"events":0,"last_at":0}
        state["pairs"].append(row)
    row["points"]=min(100,row["points"]+KINDS[event.kind][2])
    row["events"]=min(MAX_EVENTS,row["events"]+1)
    row["last_at"]=now
    state["last_at"]=now
    state["recent"].append({"roles":list(event.roles),"kind":event.kind,"at":now,"auto":event.auto})
    state["recent"]=state["recent"][-MAX_RECENT:]
    read_social({KEY:state})
    existed,old=KEY in data,data.get(KEY)
    data[KEY]=state
    try:
        store.save_data()
    except Exception:
        if existed:
            data[KEY]=old
        else:
            data.pop(KEY,None)
        raise
    return deepcopy(row)


def scene_positions(roles,room,event=None):
    """Presentation slots, not a physics/pathfinding or invented walk cycle.

    For a completed scene the two actors occupy distinct foreground slots
    near the selected furniture's horizontal position; the third stays apart.
    """
    roles=tuple(roles)
    baseline={role:720*(i+1)/(len(roles)+1) for i,role in enumerate(roles)}
    if event is None or not set(event.roles).issubset(baseline):
        return baseline
    furniture=KINDS[event.kind][1]
    cell=room["furniture"].get(furniture)
    center=36+(cell[0]+.5)*108 if cell is not None else sum(baseline[r] for r in event.roles)/2
    center=max(156,min(564,center))
    left,right=center-66,center+66
    pair=sorted(event.roles,key=lambda role:baseline[role])
    result={pair[0]:left,pair[1]:right}
    for role in roles:
        if role not in result:
            choices=[x for x in (64.,656.) if min(abs(x-left),abs(x-right))>=116]
            result[role]=min(choices,key=lambda x:abs(x-baseline[role])) if choices else baseline[role]
    return result


def scene_transition(roles,room,event,elapsed):
    """Smooth same-order slot motion; fade/reposition for changing order.

    Never interpolate two sprites through each other. The scene is a
    presentation transition, not an animation or navigation solver.
    """
    initial=scene_positions(roles,room)
    target=scene_positions(roles,room,event)
    t=max(0.,min(1.,elapsed/1.2,(EVENT_SECONDS-elapsed)/1.2))
    if sorted(initial,key=initial.get)!=sorted(target,key=target.get):
        if t<.5:
            return initial,1.-2*t,t
        return target,2*t-1.,t
    eased=t*t*(3-2*t)
    return {r:x+(target[r]-x)*eased for r,x in initial.items()},1.,t
