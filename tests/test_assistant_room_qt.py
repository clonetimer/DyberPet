"""Room editor uses real installed native animation and Qt painter."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
try:
    from PySide6.QtCore import Qt,QPoint,QCoreApplication,QEvent
    from PySide6.QtGui import QPixmap,QPainter,QColor
    from PySide6.QtWidgets import QApplication
    from PySide6.QtTest import QTest
except ImportError:
    QApplication=None


@unittest.skipIf(QApplication is None,"Qt optional; real Qt CI runs")
class RoomQtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        from tools.install_native_role import install_native_folder
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root=Path(self.temp.name)
        self.roles=root/"roles"
        self.role="PersonalGenshinXiao"
        source=root/"native"
        (source/"action").mkdir(parents=True)
        for i in range(3):
            p=QPixmap(100,120)
            p.fill(Qt.GlobalColor.transparent)
            painter=QPainter(p)
            painter.fillRect(18+i*4,8,64,102,QColor("#e343a1"))
            painter.end()
            self.assertTrue(p.save(str(source/"action"/f"stand_{i}.png")))
        (source/"pet_conf.json").write_text(json.dumps({
            "default":"idle","drag":"idle","fall":"idle","random_act":[]}),encoding="utf8")
        (source/"act_conf.json").write_text(json.dumps({
            "idle":{"images":"stand","frame_refresh":.2}}),encoding="utf8")
        install_native_folder(source,self.roles,role_folder=self.role)
        self.data={"history":[]}
        self.store=SimpleNamespace(taskData=self.data,save_data=lambda:None)

    def dialog(self):
        from DyberPet.assistant.room_ui import RoomDialog
        dialog=RoomDialog(lambda:self.store,self.roles,[self.role])
        self.addCleanup(self.dispose,dialog)
        return dialog

    @staticmethod
    def dispose(dialog):
        dialog.reject()
        dialog.deleteLater()
        QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)

    def test_actual_room_render_and_click_placement_save(self):
        from DyberPet.assistant.room_state import KEY,read_room
        dialog=self.dialog()
        dialog.show()
        QTest.qWait(60)
        self.assertTrue(dialog.canvas._timer.isActive())
        self.assertEqual(dialog.canvas.arts[0].role,self.role)
        picture=dialog.canvas.grab().toImage()
        self.assertFalse(picture.isNull())
        self.assertIn(self.role,dialog.canvas._frames)
        dialog.theme.setCurrentIndex(dialog.theme.findData("forest"))
        dialog.furniture.setCurrentIndex(dialog.furniture.findData("plant"))
        x,y,s=dialog.canvas._viewport()
        point=QPoint(round(x+(36+54)*s),round(y+(132+30)*s))
        QTest.mouseClick(dialog.canvas,Qt.MouseButton.LeftButton,pos=point)
        self.assertEqual(dialog.room["furniture"]["plant"],[0,0])
        self.assertNotIn(KEY,self.data)
        dialog.save_button.click()
        self.assertTrue(dialog.saved)
        self.assertEqual(read_room(self.data)["theme"],"forest")
        self.assertEqual(read_room(self.data)["furniture"]["plant"],[0,0])
        self.assertFalse(dialog.canvas._timer.isActive())
        self.assertEqual(dialog.canvas.arts,())

    def test_cancel_preview_keeps_room_and_no_timer(self):
        from DyberPet.assistant.room_state import KEY
        dialog=self.dialog()
        dialog.show()
        dialog._place(0,0)
        dialog.theme.setCurrentIndex(dialog.theme.findData("night"))
        dialog.reject()
        self.assertNotIn(KEY,self.data)
        self.assertFalse(dialog.canvas._timer.isActive())

    def social_dialog(self,available=lambda:True):
        from tools.install_native_role import install_native_folder
        from DyberPet.assistant.room_ui import RoomDialog
        other="PersonalGenshinNahida"
        install_native_folder(Path(self.temp.name)/"native",self.roles,role_folder=other)
        clock=[100.]
        wall=[1795840000]
        dialog=RoomDialog(lambda:self.store,self.roles,[self.role,other],
                          social_available=available,clock=lambda:clock[0],
                          wall_clock=lambda:wall[0])
        self.addCleanup(self.dispose,dialog)
        dialog.show()
        QTest.qWait(50)
        dialog.preview_button.setChecked(True)
        return dialog,clock,wall,other

    def test_real_room_interaction_completes_and_persists_only_relationship(self):
        from DyberPet.assistant.social_state import KEY,relationship
        dialog,clock,wall,other=self.social_dialog()
        self.assertFalse(dialog.auto_social.isChecked())
        self.assertTrue(dialog.interact_button.isEnabled())
        dialog.activity.setCurrentIndex(dialog.activity.findData("greet"))
        dialog.interact_button.click()
        self.assertIsNotNone(dialog.canvas.social_event)
        self.assertFalse(dialog.save_button.isEnabled())
        self.assertNotIn(KEY,self.data)
        self.assertFalse(dialog.canvas.grab().isNull())
        clock[0]+=6.1
        wall[0]+=7
        dialog._social_tick()
        self.assertIsNone(dialog.canvas.social_event)
        self.assertEqual(relationship(self.data,self.role,other)["points"],2)
        self.assertEqual(relationship(self.data,self.role,other)["events"],1)
        self.assertNotIn("r1_growth",self.data)
        self.assertNotIn("r1_room",self.data)
        self.assertTrue(dialog.save_button.isEnabled())

    def test_busy_and_close_cancel_without_relationship_write(self):
        from DyberPet.assistant.social_state import KEY
        available=[True]
        dialog,clock,wall,_=self.social_dialog(lambda:available[0])
        dialog.interact_button.click()
        self.assertIsNotNone(dialog._social_event)
        available[0]=False
        clock[0]+=7
        dialog._social_tick()
        self.assertIsNone(dialog._social_event)
        self.assertNotIn(KEY,self.data)
        available[0]=True
        dialog._social_tick()
        dialog.interact_button.click()
        self.assertIsNotNone(dialog._social_event)
        dialog.reject()
        self.assertFalse(dialog._social_timer.isActive())
        self.assertIsNone(dialog.canvas.social_event)
        self.assertNotIn(KEY,self.data)

    def test_auto_opt_in_waits_in_observation_mode_and_records_once(self):
        from DyberPet.assistant.social_state import KEY,relationship
        dialog,clock,wall,other=self.social_dialog()
        clock[0]+=120
        wall[0]+=120
        dialog._social_tick()
        self.assertIsNone(dialog._social_event)
        dialog.auto_social.setChecked(True)
        clock[0]+=59
        wall[0]+=59
        dialog._social_tick()
        self.assertIsNone(dialog._social_event)
        clock[0]+=1
        wall[0]+=1
        dialog._social_tick()
        self.assertIsNotNone(dialog._social_event)
        self.assertTrue(dialog._social_event.auto)
        self.assertNotIn(KEY,self.data)
        clock[0]+=7
        wall[0]+=7
        dialog._social_tick()
        self.assertEqual(relationship(self.data,self.role,other)["events"],1)
        clock[0]+=60
        wall[0]+=60
        dialog._social_tick()
        self.assertIsNone(dialog._social_event)
        self.assertEqual(relationship(self.data,self.role,other)["events"],1)

    def test_saved_collectible_survives_visitor_change(self):
        from tools.install_native_role import install_native_folder
        from DyberPet.assistant.room_ui import RoomDialog
        from DyberPet.assistant.growth import Completion,record_completion
        from DyberPet.assistant.exploration import depart,claim
        other="PersonalGenshinNahida"
        install_native_folder(Path(self.temp.name)/"native",self.roles,role_folder=other)
        now=1795840000
        record_completion(self.store,Completion("xp",other,"focus",25,"2026-11-28"))
        trip=depart(self.store,other,"park",now)
        claim(self.store,other,trip["id"],now+900)
        dialog=RoomDialog(lambda:self.store,self.roles,[self.role],
                          collection_roles=[self.role,other])
        self.addCleanup(self.dispose,dialog)
        self.assertEqual(dialog.collection.count(),1)
        self.assertEqual([a.role for a in dialog.canvas.arts],[self.role])
        dialog.add_display.click()
        dialog.save_button.click()
        self.assertTrue(dialog.saved)
        reopened=RoomDialog(lambda:self.store,self.roles,[other],
                            collection_roles=[self.role,other])
        self.addCleanup(self.dispose,reopened)
        self.assertEqual(reopened.display.count(),1)
        self.assertIn(other,reopened.display.item(0).text())
        self.assertNotIn("不可用",reopened.display.item(0).text())
        reopened.save_button.click()
        self.assertTrue(reopened.saved)

    def test_render_real_bundled_role_social_event_evidence(self):
        from time import monotonic
        from DyberPet.assistant.room_ui import RoomDialog
        root=Path(__file__).resolve().parents[1]/"res"/"role"
        dialog=RoomDialog(lambda:self.store,root,["Kitty","ChrisKitty"])
        self.addCleanup(self.dispose,dialog)
        dialog.show()
        QTest.qWait(60)
        dialog.preview_button.setChecked(True)
        dialog.activity.setCurrentIndex(dialog.activity.findData("rest"))
        dialog.interact_button.click()
        self.assertIsNotNone(dialog.canvas.social_event)
        self.assertEqual(dialog.canvas.social_event.kind,"rest")
        # Render the middle of the genuine scene, without recording a
        # synthetic completion or modifying real user saves.
        dialog.canvas.social_started=monotonic()-2.5
        dialog.canvas.repaint()
        pixmap=dialog.grab()
        self.assertFalse(pixmap.isNull())
        target=os.environ.get("DYBERPET_SOCIAL_EVIDENCE")
        if target:
            path=Path(target)
            path.parent.mkdir(parents=True,exist_ok=True)
            self.assertTrue(pixmap.save(str(path),"PNG"))
        dialog.reject()
        self.assertNotIn("r1_social",self.data)

    def test_render_bundled_native_roles_room_evidence(self):
        from DyberPet.assistant.room_ui import RoomDialog
        root=Path(__file__).resolve().parents[1]/"res"/"role"
        dialog=RoomDialog(lambda:self.store,root,["Kitty","ChrisKitty"])
        self.addCleanup(self.dispose,dialog)
        self.assertEqual([art.role for art in dialog.canvas.arts],["Kitty","ChrisKitty"])
        dialog.show()
        QTest.qWait(120)
        pixmap=dialog.grab()
        self.assertFalse(pixmap.isNull())
        self.assertEqual(set(dialog.canvas._frames),{"Kitty","ChrisKitty"})
        target=os.environ.get("DYBERPET_ROOM_EVIDENCE")
        if target:
            path=Path(target)
            path.parent.mkdir(parents=True,exist_ok=True)
            self.assertTrue(pixmap.save(str(path),"PNG"))

    def test_display_only_real_claimed_item_and_restore(self):
        from DyberPet.assistant.growth import Completion,record_completion
        from DyberPet.assistant.exploration import depart,claim
        record_completion(self.store,Completion("xp",self.role,"focus",25,"2026-11-28"))
        now=1795840000
        trip=depart(self.store,self.role,"park",now)
        claim(self.store,self.role,trip["id"],now+900)
        dialog=self.dialog()
        self.assertEqual(dialog.collection.count(),1)
        dialog.add_display.click()
        self.assertEqual(dialog.display.count(),1)
        self.assertIn("林间叶片",dialog.display.item(0).text())
        self.assertEqual(dialog.room["display"],[{"role":self.role,"route":"park"}])
        dialog.save_button.click()
        restored=self.dialog()
        self.assertEqual(restored.display.count(),1)
        self.assertEqual(restored.room["display"],dialog.room["display"])


if __name__=="__main__":
    unittest.main()
