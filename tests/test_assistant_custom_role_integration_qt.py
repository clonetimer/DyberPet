"""Actual native importer + PetConfig loader + shared R1 per-role save.
Synthetic frame fixtures intentionally contain no third-party art."""
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QPixmap, QPainter, QColor
    from PySide6.QtCore import Qt
except ImportError:
    QApplication = None


@unittest.skipIf(QApplication is None, "Qt optional; actual Qt CI runs this test")
class CustomRoleR1IntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_two_installed_native_roles_use_same_runtime_and_isolated_r1_state(self):
        from DyberPet import conf
        from tools.install_native_role import install_native_folder, validate_native_role
        from DyberPet.assistant.growth import Completion, record_completion, summary
        from DyberPet.assistant.exploration import depart, claim, snapshot
        from DyberPet.assistant.autonomy_state import PersistentMood
        from DyberPet.assistant.autonomy import decide
        from DyberPet.assistant.wardrobe_calibration import (
            build_draft, common_actions, compact_manifest, suggest_frames, save_manifest,
            local_manifest,
        )
        from DyberPet.assistant.wardrobe_render import WardrobeRenderer
        from DyberPet.assistant.wardrobe_state import apply_outfit, profile_for, empty_outfit
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            role_root = base / "res" / "role"
            installed = []
            for name, prefix, size, scale in (("PersonalGenshinNahida","hx",(100,140),.8),
                                               ("PersonalGenshinXiao","stand",(160,120),1.0)):
                source = base / ("source-" + name)
                (source / "action").mkdir(parents=True)
                for i in range(3):
                    image = QPixmap(*size)
                    image.fill(Qt.GlobalColor.transparent)
                    painter = QPainter(image)
                    painter.fillRect(size[0]//4+i, size[1]//8,
                                     size[0]//2, size[1]*3//4, QColor("#795fa0"))
                    painter.end()
                    self.assertTrue(image.save(str(source/"action"/f"{prefix}_{i}.png")))
                (source/"pet_conf.json").write_text(json.dumps({
                    "default":"Idle Pose", "left":"Left Alias", "right":"Left Alias",
                    "drag":"Idle Pose", "fall":"Idle Pose", "focus":"Idle Pose",
                    "width":size[0],"height":size[1],"scale":scale,
                    "random_act":[{"name":"站立","act_list":["Idle Pose"],"act_type":[2,0]}]
                },ensure_ascii=False),encoding="utf8")
                (source/"act_conf.json").write_text(json.dumps({
                    "Idle Pose":{"images":prefix}, "Left Alias":{"images":prefix}
                }),encoding="utf8")
                role = install_native_folder(source, role_root, role_folder=name)
                self.assertEqual(validate_native_role(role)["actions"],2)
                self.assertFalse((role/"wardrobe.json").exists())
                installed.append(role)
            a,b = [r.name for r in installed]
            store = SimpleNamespace(taskData={"history":[]},save_data=lambda:None)
            clock = [1795840000]
            mood = PersistentMood(lambda:store,clock=lambda:clock[0],
                                  wall_clock=lambda:clock[0])
            mood.enabled = True
            for role in installed:
                # Use the product's actual loader, including independently
                # scaled action aliases. Only the resource root is temporary.
                with patch.object(conf,"basedir",str(base)):
                    pixmaps = {p.stem:QPixmap(str(p)) for p in (role/"action").glob("*.png")}
                    cfg = conf.PetConfig.init_config(role.name,pixmaps)
                self.assertEqual(cfg.petname,role.name)
                draft,frames,_ = build_draft(role,cfg)
                self.assertEqual(len(frames),3)
                self.assertIn("Idle Pose",common_actions(cfg,draft))
                self.assertEqual(suggest_frames(frames,common_actions(cfg,draft)),3)
                save_manifest(store,role.name,compact_manifest(draft))
                renderer = WardrobeRenderer(role,cfg,manifest=local_manifest(store.taskData,role.name))
                outfit = {"body":"coat","neck":"pendant","head":"star"}
                apply_outfit(store,role.name,outfit,"1")
                self.assertNotEqual(renderer.compose(cfg.left.images[0],outfit).toImage(),
                                    cfg.left.images[0].toImage())
                self.assertFalse((role/"wardrobe.json").exists())
                self.assertEqual(profile_for(store.taskData,role.name)["active"],outfit)
            record_completion(store,Completion("custom-focus",a,"focus",100,"2026-11-28"))
            trip = depart(store,a,"library",clock[0])
            mood.cycle(a)
            mood.positive(a,"feed")
            self.assertEqual(summary(store.taskData,a)["xp"],100)
            self.assertEqual(summary(store.taskData,b)["xp"],0)
            self.assertEqual(snapshot(store.taskData,b,clock[0])["available"],0)
            self.assertIsNone(snapshot(store.taskData,b,clock[0])["active"])
            clock[0] += 2700
            self.assertEqual(claim(store,a,trip["id"],clock[0]),"星纹书签")
            self.assertEqual(snapshot(store.taskData,b,clock[0])["collected"],{})
            self.assertEqual(mood.personality(a),"quiet")
            self.assertEqual(mood.personality(b),"balanced")
            self.assertEqual(decide(a,personality=mood.personality(a)).behavior,"idle")
            apply_outfit(store,b,empty_outfit())
            self.assertEqual(profile_for(store.taskData,a)["active"]["body"],"coat")
            self.assertEqual(profile_for(store.taskData,b)["active"],empty_outfit())
            self.assertNotIn("Kitty",store.taskData["r1_wardrobe"]["profiles"])


if __name__ == "__main__":
    unittest.main()
