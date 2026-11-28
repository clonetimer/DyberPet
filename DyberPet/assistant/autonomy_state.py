"""R1-D2 role mood persistence and opt-in proactive, rate-limited messages.

The score is a virtual character property, not a measurement of the user.
No background monitoring, model requests, automatic rewards or periodic writes.
"""
from copy import deepcopy
from time import monotonic, time

from .autonomy import LocalMood, NEXT_PERSONALITY, PERSONALITIES

KEY = "r1_mood"
BASE_WARMTH = 30
DECAY_SECONDS = 120
PAT_COOLDOWN = 30
GLOBAL_PROMPT_COOLDOWN = 900
ROLE_PROMPT_COOLDOWN = 1800
IDLE_PROMPT_AFTER = 600
MAX_TIMESTAMP = 253402300799
EVENT_GAIN = {"pat": 12, "feed": 20, "focus": 25}


class MoodError(ValueError):
    pass


def _role(role):
    return isinstance(role, str) and bool(role.strip()) and len(role) <= 200


def _stamp(value):
    return type(value) is int and 0 <= value <= MAX_TIMESTAMP


def _trip_id(value):
    return (isinstance(value, str) and len(value) == 32
            and all(c in "0123456789abcdef" for c in value))


def _blank_profile():
    return {"personality": "balanced", "proactive": False,
            "warmth": BASE_WARMTH, "updated_at": 0, "last_pat_at": 0,
            "last_prompt_at": 0, "notified_trip": ""}


def read_state(task_data):
    if KEY not in task_data:
        return {"version": 1, "last_prompt_at": 0, "profiles": {}}
    state = task_data[KEY]
    if (not isinstance(state, dict) or set(state) != {"version", "last_prompt_at", "profiles"}
            or type(state["version"]) is not int or state["version"] != 1
            or not _stamp(state["last_prompt_at"])
            or not isinstance(state["profiles"], dict) or len(state["profiles"]) > 512):
        raise MoodError("角色情绪存档格式无效；原数据保留")
    for role, profile in state["profiles"].items():
        if (not _role(role) or not isinstance(profile, dict)
                or set(profile) != set(_blank_profile())
                or not isinstance(profile["personality"], str)
                or profile["personality"] not in PERSONALITIES
                or type(profile["proactive"]) is not bool
                or type(profile["warmth"]) is not int
                or not BASE_WARMTH <= profile["warmth"] <= 100
                or any(not _stamp(profile[k]) for k in
                       ("updated_at", "last_pat_at", "last_prompt_at"))
                or profile["last_pat_at"] > profile["updated_at"]
                or profile["last_prompt_at"] > state["last_prompt_at"]
                or (profile["notified_trip"] != "" and not _trip_id(profile["notified_trip"]))):
            raise MoodError("角色情绪记录无效；原数据保留")
    return deepcopy(state)


def warmth_at(profile, now):
    # Clock rollback cannot raise warmth above the last saved score.
    # Offline passage returns the virtual state to its neutral baseline.
    elapsed = max(0, now - profile["updated_at"])
    return max(BASE_WARMTH, profile["warmth"] - elapsed // DECAY_SECONDS)


def _save(store, value):
    # Validate before mutating the actual shared task data; keep all legacy keys.
    read_state({KEY: value})
    data = store.taskData
    existed = KEY in data
    old = data.get(KEY)
    data[KEY] = value
    try:
        store.save_data()
    except Exception:
        if existed:
            data[KEY] = old
        else:
            data.pop(KEY, None)
        raise


class PersistentMood(LocalMood):
    def __init__(self, store, clock=monotonic, wall_clock=time):
        super().__init__(clock)
        self._store = store
        self.wall_clock = wall_clock
        self.last_error = ""
        self.invalid = False
        self._idle_role = None
        self._idle_since = None
        self._idle_eligible = False

    def _now(self):
        now = int(self.wall_clock())
        if not _stamp(now) or now == 0:
            raise MoodError("本地时间无效")
        return now

    def profile(self, role):
        try:
            if not _role(role):
                raise MoodError("角色标识无效")
            now = self._now()
            data = read_state(self._store().taskData)
            profile = data["profiles"].get(role, _blank_profile())
            profile["warmth"] = warmth_at(profile, now)
            self.invalid = False
            return profile
        except (MoodError, OSError, TypeError, ValueError, OverflowError) as exc:
            self.last_error = str(exc)
            self.invalid = True
            return _blank_profile()

    def personality(self, role):
        return self.profile(role)["personality"]

    def _mutate(self, role, change):
        try:
            if not _role(role):
                raise MoodError("角色标识无效")
            store = self._store()
            state = read_state(store.taskData)
            now = self._now()
            profile = state["profiles"].setdefault(role, _blank_profile())
            result = change(state, profile, now)
            if result is None:
                return None
            _save(store, state)
            self.invalid = False
            self.last_error = ""
            return result
        except (MoodError, OSError, TypeError, ValueError, OverflowError) as exc:
            self.last_error = str(exc)
            return None

    def cycle(self, role):
        def change(state, profile, now):
            profile["personality"] = NEXT_PERSONALITY[profile["personality"]]
            return profile["personality"]
        return self._mutate(role, change)

    def toggle_proactive(self, role):
        def change(state, profile, now):
            profile["proactive"] = not profile["proactive"]
            return profile["proactive"]
        return self._mutate(role, change)

    def reset_session(self):
        self.positive_until.clear()
        self._idle_role = None
        self._idle_since = None
        self._idle_eligible = False

    def positive(self, role, kind="pat"):
        if not self.enabled or not _role(role) or kind not in EVENT_GAIN:
            return False
        # Immediate presentation feedback remains short-lived; durable warmth
        # is bounded and only written for an actual explicit interaction.
        super().positive(role)
        if self._idle_role == role:
            self._idle_since = self.clock()
        def change(state, profile, now):
            if now < profile["updated_at"]:
                return None
            if (kind == "pat" and profile["last_pat_at"]
                    and now - profile["last_pat_at"] < PAT_COOLDOWN):
                return None
            profile["warmth"] = min(100, warmth_at(profile, now) + EVENT_GAIN[kind])
            profile["updated_at"] = now
            if kind == "pat":
                profile["last_pat_at"] = now
            return True
        return self._mutate(role, change) is True

    def observe(self, role, eligible):
        """Observe only this pet's explicit availability, never OS idle time."""
        now = self.clock()
        if (not eligible or not self._idle_eligible or self._idle_role != role
                or self._idle_since is None):
            self._idle_role = role
            self._idle_since = now
        self._idle_eligible = bool(eligible)
        return max(0., now - self._idle_since)

    def reserve_prompt(self, role, *, eligible, ready_id=None, idle_allowed=False):
        """Persist a prompt reservation before UI delivery; failed writes stay quiet."""
        eligible = bool(self.enabled and eligible and _role(role))
        idle_age = self.observe(role, eligible)
        if not eligible:
            return None
        ready = _trip_id(ready_id)
        if not ready and (not idle_allowed or idle_age < IDLE_PROMPT_AFTER):
            return None
        def change(state, profile, now):
            if not profile["proactive"]:
                return None
            for last, cooldown in ((state["last_prompt_at"], GLOBAL_PROMPT_COOLDOWN),
                                   (profile["last_prompt_at"], ROLE_PROMPT_COOLDOWN)):
                if last and now - last < cooldown:
                    return None
            if ready:
                if profile["notified_trip"] == ready_id:
                    return None
                text = "探索完成啦！可以在收藏图鉴领取奖励。"
                profile["notified_trip"] = ready_id
            elif idle_allowed:
                text = ("要不要开启一段专注计时？" if profile["personality"] == "lively"
                        else "需要时，可以和我聊聊天。")
            else:
                return None
            state["last_prompt_at"] = now
            profile["last_prompt_at"] = now
            return text
        result = self._mutate(role, change)
        if result is not None:
            self._idle_since = self.clock()
        return result
