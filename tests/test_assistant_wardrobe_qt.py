"""Qt renderer and preview use real Kitty frame assets, plus synthetic guards."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QPixmap, QColor
except ImportError:
    QApplication = None


@unittest.skipIf(QApplication is None, "Qt optional; real Qt CI executes")
class WardrobeQtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_real_kitty_frames_compose_and_original_pixels_stay_unchanged(self):
        from DyberPet.assistant.wardrobe_render import WardrobeRenderer
        from DyberPet.assistant.wardrobe_state import empty_outfit
        root = Path(__file__).resolve().parents[1] / "res" / "role" / "Kitty"
        manifest = json.loads((root / "wardrobe.json").read_text(encoding="utf-8"))
        actions = {}
        for name, spec in manifest["actions"].items():
            images = [QPixmap(str(path)) for path in sorted((root/"action").glob(spec["prefix"]+"_*.png"))]
            actions[name] = NS(images=images)
        renderer = WardrobeRenderer(root, NS(act_dict=actions))
        self.assertEqual(len(renderer.frames), 13, renderer.error)
        outfit = {"head":"bow","neck":"pendant"}
        for action, index, source in renderer.frames:
            original = source.toImage().copy()
            result = renderer.compose(source, outfit)
            self.assertEqual(result.size(), source.size())
            self.assertNotEqual(result.toImage(), original)
            self.assertEqual(source.toImage(), original)
            self.assertEqual(renderer.compose(source, empty_outfit()).cacheKey(), source.cacheKey())
        self.assertLessEqual(len(renderer._cache), 8)
        missing = QPixmap(90, 90)
        missing.fill(QColor("red"))
        self.assertEqual(renderer.compose(missing, outfit).cacheKey(), missing.cacheKey())

    def test_imported_large_role_quick_fit_and_scaled_aliases(self):
        # Synthetic geometry only: mirrors a real Genshin native MOD's naming
        # and >160-frame inventory without bundling third-party character art.
        from DyberPet.assistant.wardrobe_calibration import (
            build_draft, common_actions, compact_manifest, suggest_frames, local_manifest,
        )
        from DyberPet.assistant.wardrobe_calibration_ui import CalibrationDialog
        from DyberPet.assistant.wardrobe_render import WardrobeRenderer
        from PySide6.QtGui import QPainter
        from PySide6.QtCore import Qt
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "自定义原神角色"
            (root/"action").mkdir(parents=True)
            base = QPixmap(96,104)
            base.fill(Qt.GlobalColor.transparent)
            painter = QPainter(base)
            painter.fillRect(24,12,48,80,QColor("purple"))
            painter.end()
            actions = {}
            conf = {}
            for name, prefix, count in (("idle","hx",48),("left_walk","walk",48),
                                       ("right_walk","walk2",48),("special","eend",48)):
                conf[name] = {"images":prefix}
                frames = []
                for i in range(count):
                    file = root/"action"/("{}_{}.png".format(prefix,i))
                    self.assertTrue(base.save(str(file)))
                    frames.append(QPixmap(str(file)))
                actions[name] = NS(images=frames,act_name=name)
            conf["left"] = {"images":"hx"}
            actions["left"] = NS(images=[p.copy() for p in actions["idle"].images],act_name="left")
            (root/"act_conf.json").write_text(json.dumps(conf),encoding="utf8")
            config = NS(act_dict=actions,default=actions["idle"],left=actions["left"])
            draft,frames,skipped = build_draft(root,config)
            self.assertEqual(len(frames),192)
            self.assertEqual(skipped,0)
            self.assertIn("idle",common_actions(config,draft))
            self.assertEqual(suggest_frames(frames,common_actions(config,draft)),144)
            self.assertEqual(suggest_frames(frames,common_actions(config,draft)),0)
            self.assertNotIn("special",compact_manifest(draft)["actions"])
            store = NS(taskData={},save_data=lambda:None)
            dialog = CalibrationDialog(lambda:store,"自定义原神角色",root,config)
            try:
                dialog.suggest_common_button.click()
                self.assertFalse(dialog.save_button.isEnabled())
                self.assertEqual(store.taskData,{})
                dialog.reviewed.setChecked(True)
                dialog.save_button.click()
                self.assertTrue(dialog.saved)
                manifest = local_manifest(store.taskData,"自定义原神角色")
                renderer = WardrobeRenderer(root,config,manifest=manifest)
                self.assertEqual(len(renderer.frames),144,renderer.error)
                alias = actions["left"].images[0]
                outfit = {"head":"bow","neck":"ribbon","body":"coat"}
                self.assertNotEqual(renderer.compose(alias,outfit).toImage(),alias.toImage())
                special = actions["special"].images[0]
                self.assertEqual(renderer.compose(special,outfit).cacheKey(),special.cacheKey())
                self.assertFalse((root/"wardrobe.json").exists())
            finally:
                dialog.close()
                dialog.deleteLater()

    def test_unadapted_role_can_open_calibration_from_wardrobe(self):
        from DyberPet.assistant.wardrobe_ui import WardrobeDialog
        with tempfile.TemporaryDirectory() as td:
            from DyberPet.assistant.wardrobe_render import WardrobeRenderer
            renderer = WardrobeRenderer(Path(td),NS(act_dict={}))
            store = NS(taskData={},save_data=lambda:None)
            dialog = WardrobeDialog(lambda:store,"自定义角色",renderer)
            try:
                self.assertFalse(dialog.apply_button.isEnabled())
                dialog.fit_button.click()
                self.assertTrue(dialog.calibration_requested)
                self.assertEqual(store.taskData,{})
            finally:
                dialog.close()
                dialog.deleteLater()

    def test_real_garment_layers_both_bundled_roles_preserve_source(self):
        from DyberPet.assistant.wardrobe_render import WardrobeRenderer
        for role, count in (("Kitty",13),("ChrisKitty",5)):
            root = Path(__file__).resolve().parents[1] / "res" / "role" / role
            manifest = json.loads((root/"wardrobe.json").read_text(encoding="utf8"))
            actions = {name:NS(images=[QPixmap(str(p)) for p in
                       sorted((root/"action").glob(spec["prefix"]+"_*.png"))])
                       for name,spec in manifest["actions"].items()}
            r = WardrobeRenderer(root,NS(act_dict=actions))
            self.assertEqual(len(r.frames), count, r.error)
            for _,_,source in r.frames:
                before = source.toImage()
                vest = r.compose(source,{"body":"vest","head":"none","neck":"none"}).toImage()
                coat = r.compose(source,{"body":"coat","head":"none","neck":"none"}).toImage()
                self.assertNotEqual(vest,before)
                self.assertNotEqual(vest,coat)
                self.assertEqual(source.toImage(),before)
                for y in range(source.height()):
                    for x in range(source.width()):
                        if before.pixelColor(x,y).alpha() == 0:
                            self.assertEqual(vest.pixelColor(x,y).alpha(),0)

    def test_local_calibration_uses_actual_frames_and_persists_without_mod_write(self):
        from DyberPet.assistant.wardrobe_calibration import local_manifest, save_manifest
        from DyberPet.assistant.wardrobe_calibration_ui import CalibrationDialog
        from DyberPet.assistant.wardrobe_render import WardrobeRenderer
        from DyberPet.assistant.wardrobe_state import WardrobeError
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root/"action").mkdir()
            source = QPixmap(80,80)
            source.fill(QColor("red"))
            path = root/"action"/"stand_0.png"
            self.assertTrue(source.save(str(path)))
            original = path.read_bytes()
            (root/"act_conf.json").write_text(json.dumps({"default":{"images":"stand"}}))
            config = NS(act_dict={"default":NS(images=[source])})
            store = NS(taskData={},save_data=lambda:None)
            dialog = CalibrationDialog(lambda:store,"Legacy",root,config)
            try:
                self.assertEqual(len(dialog.frames),1)
                dialog.slot.setCurrentIndex(dialog.slot.findData("body"))
                dialog._click(.4,.7)
                self.assertEqual(store.taskData,{})
                self.assertEqual(dialog.frames[0][3]["body"],[.4,.7,.25])
                dialog.save_button.click()
                manifest = local_manifest(store.taskData,"Legacy")
                self.assertTrue(dialog.saved)
                self.assertFalse((root/"wardrobe.json").exists())
                self.assertEqual(path.read_bytes(),original)
                r = WardrobeRenderer(root,config,manifest=manifest)
                self.assertEqual(len(r.frames),1)
                self.assertNotEqual(r.compose(source,{"body":"vest","head":"none","neck":"none"}).toImage(),
                                    source.toImage())
                with patch.object(store,"save_data",side_effect=OSError("locked")):
                    with self.assertRaises(OSError):
                        save_manifest(store,"Legacy",None)
                self.assertEqual(local_manifest(store.taskData,"Legacy"),manifest)
                save_manifest(store,"Legacy",None)
                self.assertIsNone(local_manifest(store.taskData,"Legacy"))
            finally:
                dialog.close()
                dialog.deleteLater()

    def test_changed_frame_digest_falls_back_and_native_canvas_keeps_source_anchor(self):
        from DyberPet.assistant.wardrobe_render import WardrobeRenderer
        from tools.native_sprite_canvas import NativeSpriteCanvas
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "action").mkdir()
            a = QPixmap(90, 90)
            a.fill(QColor("blue"))
            path = root / "action" / "stand_0.png"
            self.assertTrue(a.save(str(path)))
            raw = path.read_bytes()
            digest = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
            (root / "act_conf.json").write_text(json.dumps({"idle":{"images":"stand"}}))
            spec = {"version":1,"actions":{"idle":{"prefix":"stand","frames":[
                {"blob":digest,"head":[.5,.25,.3]}]}}}
            (root / "wardrobe.json").write_text(json.dumps(spec))
            b = QPixmap(100, 120)
            b.fill(QColor("red"))
            config = NS(width=100,height=120,act_dict={"idle":NS(images=[a]), "other":NS(images=[b])})
            r = WardrobeRenderer(root, config)
            painted = r.compose(a, {"head":"star","neck":"none"})
            canvas = NativeSpriteCanvas(config)
            base = canvas.render(a, 1)
            dressed = canvas.render(a, 1, painted=painted)
            self.assertEqual(base.size(), dressed.size())
            self.assertNotEqual(base.toImage(), dressed.toImage())
            self.assertEqual(canvas.render(a,1).toImage(), base.toImage())
            spec["actions"]["idle"]["frames"][0]["blob"] = "0"*40
            (root / "wardrobe.json").write_text(json.dumps(spec))
            r = WardrobeRenderer(root, config)
            self.assertEqual(r.frames, [])
            self.assertEqual(r.compose(a,{"head":"star","neck":"none"}).cacheKey(), a.cacheKey())

    def test_dialog_preview_cancel_and_apply_preset(self):
        from DyberPet.assistant.wardrobe_render import WardrobeRenderer
        from DyberPet.assistant.wardrobe_ui import WardrobeDialog
        from DyberPet.assistant.wardrobe_state import profile_for
        root = Path(__file__).resolve().parents[1] / "res" / "role" / "Kitty"
        actions = {"default":NS(images=[QPixmap(str(p)) for p in sorted((root/"action").glob("stand_*.png"))])}
        renderer = WardrobeRenderer(root, NS(act_dict=actions))
        store = NS(taskData={},save_data=lambda:None)
        dialog = WardrobeDialog(lambda:store, "Kitty", renderer)
        try:
            self.assertTrue(dialog.apply_button.isEnabled())
            box = dialog.slots["head"]
            box.setCurrentIndex(box.findData("star"))
            self.assertEqual(store.taskData, {})
            dialog.reject()
            self.assertEqual(store.taskData, {})
            dialog.save_button.click()
            self.assertEqual(profile_for(store.taskData,"Kitty")["presets"]["1"]["head"],"star")
            self.assertEqual(dialog.applied["head"],"star")
        finally:
            dialog.close()
            dialog.deleteLater()


if __name__ == "__main__":
    unittest.main()
