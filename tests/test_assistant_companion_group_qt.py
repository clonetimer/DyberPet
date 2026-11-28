"""R1-G1 actual Qt multi-role windows; synthetic imported artwork only."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
try:
    from PySide6.QtCore import Qt,QRect,QSize,QCoreApplication,QEvent
    from PySide6.QtGui import QPixmap,QColor,QPainter
    from PySide6.QtWidgets import QApplication,QWidget
except ImportError:
    QApplication = None


@unittest.skipIf(QApplication is None,"Qt optional; real Qt CI runs")
class CompanionGroupQtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        from DyberPet.assistant.companion_group import CompanionGroup,GroupView
        from tools.install_native_role import install_native_folder
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.role_root=self.root/"res"/"role"
        self.roles=["PersonalGenshinNahida","PersonalGenshinXiao","CustomRole","OtherRole"]
        self.data={"history":[]}
        for i,role in enumerate(self.roles):
            source=self.root/("source-"+role)
            (source/"action").mkdir(parents=True)
            prefix="hx" if i==0 else "stand"
            for index in range(3):
                p=QPixmap(100+i*15,120)
                p.fill(Qt.GlobalColor.transparent)
                painter=QPainter(p)
                painter.fillRect(22+index*3,12,54,98,QColor("#9a618f"))
                painter.end()
                self.assertTrue(p.save(str(source/"action"/f"{prefix}_{index}.png")))
            (source/"pet_conf.json").write_text(json.dumps({
                "default":"Idle Pose","drag":"Idle Pose","fall":"Idle Pose",
                "width":100+i*15,"height":120,"random_act":[]}),encoding="utf8")
            (source/"act_conf.json").write_text(json.dumps({
                "Idle Pose":{"images":prefix,"frame_refresh":.2},
                "Left Alias":{"images":prefix}}),encoding="utf8")
            install_native_folder(source,self.role_root,role_folder=role)
        self.owner=QWidget()
        self.state={"main":self.roles[0],"area":QRect(-1000,20,1000,600),
                    "occupied":QRect(-200,460,100,160),"visible":True,
                    "topmost":True,"passthrough":False,"minimal":False}
        self.group=CompanionGroup(self.owner,self.role_root,lambda:self.roles,
                                  lambda:self.data,lambda:GroupView(**self.state))
        self.addCleanup(self.dispose)

    def dispose(self):
        self.group.clear()
        self.owner.close()
        self.owner.deleteLater()
        QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)

    def test_actual_installed_roles_show_distinct_windows_and_enforce_limit(self):
        from DyberPet.assistant.companion_assets import CompanionError
        from DyberPet.assistant.growth import Completion,record_completion
        store=SimpleNamespace(taskData=self.data,save_data=lambda:None)
        record_completion(store,Completion("focus",self.roles[1],"focus",100,"2026-11-28"))
        self.group.add(self.roles[1])
        self.group.add(self.roles[2])
        a,b=[self.group.windows[k] for k in self.roles[1:3]]
        self.assertTrue(a.isVisible())
        self.assertTrue(b.isVisible())
        self.assertEqual(len(a.art.frames),3)
        self.assertIn("Lv.2",a.name_label.text())
        self.assertIn("Lv.1",b.name_label.text())
        self.assertNotEqual(a.art.frames[0].size(),b.art.frames[0].size())
        self.assertFalse(a.geometry().intersects(b.geometry()))
        self.assertTrue(self.state["area"].contains(a.geometry()))
        with self.assertRaises(CompanionError):
            self.group.add(self.roles[3])
        with self.assertRaises(CompanionError):
            self.group.add(self.roles[0])
        with self.assertRaises(CompanionError):
            self.group.add(self.roles[1])
        self.group.clear()
        self.assertFalse(self.group._timer.isActive())

    def test_promotion_swaps_primary_and_retains_other_member_without_xp_mutation(self):
        self.group.add(self.roles[1])
        self.group.add(self.roles[2])
        requests=[]
        self.group.promote_requested.connect(requests.append)
        self.group.windows[self.roles[1]].activate_role.emit(self.roles[1])
        self.assertEqual(requests,[self.roles[1]])
        self.state["main"]=self.roles[1]
        self.group.main_changed(self.roles[0],self.roles[1])
        self.assertEqual(set(self.group.windows),{self.roles[0],self.roles[2]})
        self.assertNotIn(self.roles[1],self.group.windows)
        self.assertEqual(self.data,{"history":[]})

    def test_visibility_clickthrough_minimal_and_screen_changes(self):
        self.group.add(self.roles[1])
        a=self.group.windows[self.roles[1]]
        self.state["passthrough"]=True
        self.state["minimal"]=True
        self.group.tick()
        self.assertTrue(bool(a.windowFlags() & Qt.WindowType.WindowTransparentForInput))
        self.assertTrue(a.name_label.isHidden())
        self.state["visible"]=False
        self.group.tick()
        self.assertFalse(a.isVisible())
        self.assertEqual(self.group._timer.interval(),500)
        self.state.update(visible=True,passthrough=False,minimal=False,
                          area=QRect(100,40,800,600))
        self.group.tick()
        self.assertTrue(a.isVisible())
        self.assertFalse(bool(a.windowFlags() & Qt.WindowType.WindowTransparentForInput))
        self.assertFalse(a.name_label.isHidden())
        self.assertTrue(self.state["area"].contains(a.geometry()))
        self.group.remove(self.roles[1])
        self.assertFalse(self.group._timer.isActive())

    def test_same_wardrobe_pipeline_and_distinct_actual_idle_frames(self):
        from DyberPet.assistant.companion_assets import load_idle
        from DyberPet.assistant.wardrobe_calibration import (
            build_draft,common_actions,compact_manifest,suggest_frames,save_manifest)
        from DyberPet.assistant.wardrobe_state import apply_outfit
        role=self.roles[1]
        root=self.role_root/role
        source=load_idle(self.role_root,role,self.data)
        cfg=SimpleNamespace(default=SimpleNamespace(act_name="Idle Pose"),
                             act_dict={"Idle Pose":SimpleNamespace(images=source.frames)})
        draft,frames,_=build_draft(root,cfg)
        self.assertEqual(suggest_frames(frames,common_actions(cfg,draft)),3)
        store=SimpleNamespace(taskData=self.data,save_data=lambda:None)
        save_manifest(store,role,compact_manifest(draft))
        outfit={"body":"coat","neck":"ribbon","head":"star"}
        apply_outfit(store,role,outfit,"1")
        self.group.add(role)
        window=self.group.windows[role]
        self.assertEqual(window.art.outfit,outfit)
        self.assertNotEqual(window.sprite.pixmap().toImage(),window.art.frames[0].toImage())
        first=window.sprite.pixmap().toImage()
        window.draw(1)
        self.assertNotEqual(window.sprite.pixmap().toImage(),first)
        self.assertFalse((root/"wardrobe.json").exists())

    def test_layout_rejects_no_space_and_large_frame_without_overlap(self):
        from DyberPet.assistant.companion_group import companion_positions
        area=QRect(-100,0,100,100)
        self.assertEqual(companion_positions(area,[QSize(101,90)]),[None])
        self.assertEqual(companion_positions(area,[QSize(100,100)],(area,)),[None])


if __name__=="__main__":
    unittest.main()
