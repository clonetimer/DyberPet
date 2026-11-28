"""Actual assistant UI approval + scope boundary, no model requests."""
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
try:
    from PySide6.QtCore import QCoreApplication,QEvent
    from PySide6.QtWidgets import QApplication,QPlainTextEdit
except ImportError:
    QApplication = None


@unittest.skipIf(QApplication is None,"Qt optional; real Qt CI runs")
class DesktopActionsQtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from DyberPet.assistant.ui import PetAssistantDialog
        from DyberPet.assistant.preferences import defaults
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        with patch("DyberPet.assistant.ui.load_preferences",side_effect=defaults):
            self.dialog = PetAssistantDialog("PersonalGenshinXiao",root/"files",
                                             store_path=root/"history.sqlite3")
        self.addCleanup(self.dispose)

    def dispose(self):
        self.dialog.close()
        self.dialog.deleteLater()
        QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)

    def test_custom_role_launch_decline_then_approve_no_model(self):
        with patch("DyberPet.assistant.desktop_actions.available_apps",
                   return_value={"calculator":{"label":"计算器","path":"fixed"}}), patch(
                       "DyberPet.assistant.desktop_actions._resolve",return_value=("fixed",(1,2,3,4))), patch(
                       "DyberPet.assistant.desktop_actions.subprocess.Popen",
                       return_value=SimpleNamespace(pid=12)) as spawn, patch(
                       "PySide6.QtWidgets.QInputDialog.getItem",return_value=("计算器",True)), patch.object(
                       self.dialog,"_confirm_desktop_action",side_effect=[False,True]), patch(
                       "DyberPet.assistant.ui.stream_local_chat") as model:
            self.dialog.launch_app_button.click()
            spawn.assert_not_called()
            self.dialog.launch_app_button.click()
            self.assertEqual(spawn.call_count,1)
            self.assertIn("启动请求",self.dialog.status.text())
            model.assert_not_called()

    def test_switch_role_during_confirmation_revokes_desktop_approval(self):
        def switch(*args):
            self.dialog.set_character("PersonalGenshinNahida")
            return True
        with patch("DyberPet.assistant.desktop_actions._resolve",
                   return_value=("fixed",(1,2,3,4))), patch(
                       "DyberPet.assistant.desktop_actions.subprocess.Popen") as spawn, patch.object(
                       self.dialog,"_confirm_desktop_action",side_effect=switch):
            result = self.dialog._execute_user_approved_action("launch_application",
                        {"app_id":"calculator"},title="test")
            self.assertIsNone(result)
            spawn.assert_not_called()

    def test_readonly_file_window_never_adds_model_context(self):
        self.dialog.workspace.create("note.txt","PRIVATE-LOCAL")
        observed = []
        def inspect(window):
            view = window.findChild(QPlainTextEdit)
            observed.append((view.isReadOnly(),view.toPlainText()))
            return 0
        with patch("PySide6.QtWidgets.QInputDialog.getItem",return_value=("note.txt",True)), patch.object(
                self.dialog,"_confirm_desktop_action",return_value=True), patch(
                "PySide6.QtWidgets.QDialog.exec",new=inspect), patch(
                "DyberPet.assistant.ui.stream_local_chat") as model:
            self.dialog.view_text_button.click()
        self.assertEqual(observed,[(True,"PRIVATE-LOCAL")])
        self.assertIsNone(self.dialog._desktop_text_dialog)
        self.assertIsNone(self.dialog._pending_file_context)
        self.assertNotIn("PRIVATE-LOCAL",self.dialog.chat_log.toPlainText())
        self.assertNotIn("PRIVATE-LOCAL",repr(self.dialog._action_runtime.audit_log()))
        model.assert_not_called()


if __name__ == "__main__":
    unittest.main()
