"""R1-F1: explicit local model routes, with global fallback and role overrides.

A server preset is a suggested local address, not an assertion that a service
is running or supports chat. Never probe multiple servers or fall back silently.
"""
from .persona import DEFAULT_CHAT_URL, _local_base, AssistantServiceError

LOCAL_PRESETS = (
    ("自定义地址", ""),
    ("LM Studio（示例端口 1234）", "http://127.0.0.1:1234"),
    ("Ollama（示例端口 11434）", "http://127.0.0.1:11434"),
    ("llama.cpp（示例端口 8080）", "http://127.0.0.1:8080"),
    ("vLLM（示例端口 8000）", "http://127.0.0.1:8000"),
)
MAX_PROFILES = 512


def validate_route(value):
    if not isinstance(value, dict):
        raise ValueError("角色模型配置格式无效")
    url, model = value.get("llm_url"), value.get("llm_model")
    if (not isinstance(url, str) or len(url) > 128
            or not isinstance(model, str) or len(model) > 120
            or (model and not model.isprintable())):
        raise ValueError("角色模型地址或 ID 无效")
    try:
        _local_base(url)
    except AssistantServiceError as exc:
        raise ValueError("角色模型只能连接本机 HTTP 服务") from exc
    return {"llm_url": url.strip().rstrip("/"), "llm_model": model.strip()}


def validate_model_profiles(raw):
    if not isinstance(raw, dict) or len(raw) > MAX_PROFILES:
        raise ValueError("角色模型配置数量或格式无效")
    result = {}
    for name, route in raw.items():
        if (not isinstance(name, str) or not name.strip() or len(name) > 200
                or not name.isprintable()):
            raise ValueError("角色模型配置标识无效")
        result[name] = validate_route(route)
    return result


class ModelRouting:
    """Track the shared session draft separately from explicitly saved overrides.

    Unsaved private overrides do not leak to another character. Switching roles
    discards private unsaved edits; saved overrides and shared draft remain.
    """
    def __init__(self, preferences):
        self.global_draft = {"llm_url": preferences.get("llm_url", DEFAULT_CHAT_URL),
                             "llm_model": preferences.get("llm_model", "")}
        self.profiles = validate_model_profiles(preferences.get("model_profiles", {}))

    def route_for(self, role):
        return dict(self.profiles.get(role, self.global_draft))

    def independent(self, role):
        return role in self.profiles

    def remember_global(self, route):
        # UI draft may temporarily contain incomplete text; validate only on save.
        self.global_draft = dict(route)

    def saved_values(self, preferences, role, independent, current):
        """Return a new preference snapshot; do not mutate on failed save."""
        current = validate_route(current)
        profiles = dict(self.profiles)
        global_route = {k: preferences[k] for k in ("llm_url", "llm_model")}
        if independent:
            profiles[role] = current
        else:
            profiles.pop(role, None)
            global_route = current
        return {**global_route, "model_profiles": validate_model_profiles(profiles)}

    def committed(self, preferences, independent):
        self.profiles = validate_model_profiles(preferences.get("model_profiles", {}))
        if not independent:
            self.global_draft = {k: preferences[k] for k in ("llm_url", "llm_model")}
