"""Model routes: old settings compatibility and explicit local-only override."""
import json
from pathlib import Path
import tempfile
import unittest

from DyberPet.assistant.model_routing import ModelRouting, validate_model_profiles, LOCAL_PRESETS
from DyberPet.assistant.preferences import defaults, load, save, validate


class ModelRoutingTests(unittest.TestCase):
    def test_legacy_uses_same_global_route_and_independent_save_is_isolated(self):
        prefs = validate({"schema_version":1,"llm_url":"http://127.0.0.1:1234","llm_model":"shared"})
        self.assertEqual(prefs["model_profiles"], {})
        routing = ModelRouting(prefs)
        self.assertEqual(routing.route_for("纳西妲")["llm_model"],"shared")
        private = {"llm_url":"http://localhost:11434","llm_model":"local-nahida"}
        new = {**prefs, **routing.saved_values(prefs,"纳西妲",True,private)}
        self.assertEqual(new["llm_model"],"shared")
        self.assertFalse(routing.independent("纳西妲"))
        routing.committed(new,True)
        self.assertEqual(routing.route_for("纳西妲"),private)
        self.assertEqual(routing.route_for("魈")["llm_model"],"shared")
        routing.remember_global({"llm_url":"http://127.0.0.1:8080","llm_model":"draft"})
        self.assertEqual(routing.route_for("魈")["llm_model"],"draft")
        self.assertEqual(routing.route_for("纳西妲"),private)

    def test_explicit_shared_save_removes_only_current_override(self):
        prefs = defaults()
        prefs["model_profiles"] = {
            "A":{"llm_url":"http://localhost:1234","llm_model":"a"},
            "B":{"llm_url":"http://localhost:1234","llm_model":"b"},
        }
        routing = ModelRouting(prefs)
        values = routing.saved_values(prefs,"A",False,
                                      {"llm_url":"http://localhost:8080","llm_model":"shared"})
        self.assertEqual(set(values["model_profiles"]),{"B"})
        self.assertEqual(values["llm_model"],"shared")
        self.assertIn("A",prefs["model_profiles"])

    def test_invalid_private_endpoint_and_model_never_replace_saved_file(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td)/"assistant.json"
            save(defaults(),path)
            old = path.read_bytes()
            for endpoint, model in (("https://example.com","m"),("http://localhost:1234/v1","m"),
                                    ("http://localhost:1234","bad\nmodel"),
                                    ("http://localhost:1234","x"*121)):
                data = defaults()
                data["model_profiles"] = {"自定义角色":{"llm_url":endpoint,"llm_model":model}}
                with self.subTest(endpoint=endpoint,model=model):
                    with self.assertRaises(ValueError):
                        save(data,path)
                    self.assertEqual(path.read_bytes(),old)

    def test_role_profiles_roundtrip_and_drop_unknown_sensitive_fields(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td)/"assistant.json"
            data = defaults()
            data["model_profiles"] = {
                "PersonalGenshinXiao":{"llm_url":"http://127.0.0.1:8080",
                                      "llm_model":"local-xiao", "api_key":"secret"},
                "流浪者":{"llm_url":"http://[::1]:11434/","llm_model":"中文模型"},
            }
            save(data,path)
            loaded = load(path)
            self.assertEqual(loaded["model_profiles"]["流浪者"]["llm_url"],"http://[::1]:11434")
            self.assertNotIn("secret",path.read_text("utf8"))
            self.assertEqual(len(loaded["model_profiles"]),2)
            for _, address in LOCAL_PRESETS[1:]:
                validate_model_profiles({"A":{"llm_url":address,"llm_model":""}})


if __name__ == "__main__":
    unittest.main()
