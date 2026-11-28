"""Real Qt capture/approval controls and actual assistant job boundary."""
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
try:
    from PySide6.QtCore import Qt,QRectF,QCoreApplication,QEvent
    from PySide6.QtGui import QImage,QColor
    from PySide6.QtWidgets import QApplication,QWidget
    from PySide6.QtTest import QTest
except ImportError:
    QApplication = None


@unittest.skipIf(QApplication is None,"Qt optional; actual GUI CI runs tests")
class ScreenQtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_explicit_capture_crop_preview_approval_and_cancel(self):
        from DyberPet.assistant.screen_ui import ScreenCaptureDialog
        from DyberPet.assistant.screen_context import png_dimensions
        scope = ("PersonalGenshinNahida",2,"http://127.0.0.1:1234","vision")
        image = QImage(400,200,QImage.Format.Format_RGB888)
        image.fill(QColor("#38a27a"))
        dialog = ScreenCaptureDialog(scope)
        try:
            with patch("DyberPet.assistant.screen_ui.capture_monitor",return_value=image) as grab:
                self.assertFalse(dialog.approve_button.isEnabled())
                grab.assert_not_called()
                dialog.capture_button.click()
                grab.assert_called_once()
                self.assertFalse(dialog.approve_button.isEnabled())
                dialog.crop(QRectF(.25,.25,.5,.5))
                self.assertEqual(png_dimensions(dialog._png),(200,100))
                expected = dialog._png
                dialog.question.setText("分析此区域")
                self.assertTrue(dialog.approve_button.isEnabled())
                dialog.approve_button.click()
                approval = dialog.take_approval()
                approval.check(scope)
                self.assertEqual(approval.png,expected)
                self.assertIsNone(dialog._png)
                self.assertIsNone(dialog.take_approval())
                dialog.capture_button.click()
                dialog.reject()
                self.assertIsNone(dialog.take_approval())
                self.assertIsNone(dialog._full_png)
        finally:
            dialog.close()
            dialog.deleteLater()
            QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)

    def test_actual_virtual_x11_screen_capture(self):
        if QApplication.platformName().lower() != "xcb":
            self.skipTest("Real screen capture tested under X11, not Qt offscreen")
        from DyberPet.assistant.screen_ui import capture_monitor,screen_key,encode_capture
        from DyberPet.assistant.screen_context import png_dimensions
        screen = QApplication.primaryScreen()
        widget = QWidget()
        widget.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        widget.setStyleSheet("background: rgb(231,17,83);")
        widget.setGeometry(screen.geometry().x()+60,screen.geometry().y()+60,140,100)
        try:
            widget.show()
            widget.raise_()
            QTest.qWait(150)
            image = capture_monitor(screen_key(screen))
            self.assertFalse(image.isNull())
            # Verify an actual rendered virtual-desktop marker, not a mock grab.
            point = widget.mapToGlobal(widget.rect().center())-screen.geometry().topLeft()
            ratio = image.devicePixelRatio()
            color = image.pixelColor(round(point.x()*ratio),round(point.y()*ratio))
            self.assertGreater(color.red(),180)
            self.assertLess(color.green(),70)
            self.assertLess(color.blue(),130)
            self.assertGreater(png_dimensions(encode_capture(image))[0],0)
        finally:
            widget.close()
            widget.deleteLater()
            QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)

    def test_close_result_stops_actual_inflight_screenshot_and_discards_late_text(self):
        from DyberPet.assistant.ui import PetAssistantDialog
        from DyberPet.assistant.preferences import defaults
        from DyberPet.assistant.screen_ui import encode_capture
        from DyberPet.assistant.screen_context import ScreenApproval
        arrived, disconnected = threading.Event(), threading.Event()
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                self.send_response(200)
                self.send_header("Content-Type","text/event-stream")
                self.end_headers()
                self.wfile.write(b'data: {"choices":[{"delta":{"content":"PRIVATE-SCREEN"}}]}\n\n')
                self.wfile.flush()
                arrived.set()
                self.connection.settimeout(3)
                try:
                    if self.connection.recv(1) == b"":
                        disconnected.set()
                except ConnectionResetError:
                    disconnected.set()
                except OSError:
                    pass
            def log_message(self,*args):
                pass
        server = ThreadingHTTPServer(("127.0.0.1",0),Handler)
        worker = threading.Thread(target=lambda:server.serve_forever(poll_interval=.01),daemon=True)
        worker.start()
        try:
            with tempfile.TemporaryDirectory() as td, patch(
                    "DyberPet.assistant.ui.load_preferences",side_effect=defaults):
                root = Path(td)
                dialog = PetAssistantDialog("CustomRole",root/"files",store_path=root/"history.sqlite3")
                try:
                    dialog.llm_endpoint.setText("http://127.0.0.1:"+str(server.server_port))
                    dialog.llm_model.setText("vision")
                    image = QImage(50,40,QImage.Format.Format_RGB888)
                    image.fill(QColor("blue"))
                    approval = ScreenApproval.create(dialog._screen_scope(),"test",encode_capture(image))
                    self.assertTrue(dialog._start_screen_analysis(approval))
                    for _ in range(300):
                        if (arrived.is_set() and dialog._screen_result_dialog is not None
                                and "PRIVATE-SCREEN" in dialog._screen_result_dialog.result.toPlainText()):
                            break
                        QTest.qWait(10)
                    self.assertTrue(arrived.is_set())
                    self.assertIn("PRIVATE-SCREEN",dialog._screen_result_dialog.result.toPlainText())
                    dialog._screen_result_dialog.reject()
                    for _ in range(300):
                        if dialog._job is None and disconnected.is_set():
                            break
                        QTest.qWait(10)
                    self.assertIsNone(dialog._screen_result_dialog)
                    self.assertIsNone(dialog._job)
                    self.assertTrue(disconnected.is_set())
                    self.assertNotIn("PRIVATE-SCREEN",dialog.chat_log.toPlainText())
                    self.assertEqual(dialog._conversation_store.recent_messages("CustomRole"),[])
                finally:
                    dialog.close()
                    if dialog._job is not None:
                        dialog._job.wait(3000)
                        QTest.qWait(20)
                    dialog.deleteLater()
                    QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
        finally:
            server.shutdown()
            server.server_close()
            worker.join(timeout=2)

    def test_actual_assistant_screen_reply_is_temporary_and_role_bound(self):
        from DyberPet.assistant.ui import PetAssistantDialog
        from DyberPet.assistant.preferences import defaults
        from DyberPet.assistant.screen_ui import encode_capture
        from DyberPet.assistant.screen_context import ScreenApproval
        requests = []
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                body = b'data: {"choices":[{"delta":{"content":"screen-result"}}]}\n\ndata: [DONE]\n\n'
                self.send_response(200)
                self.send_header("Content-Type","text/event-stream")
                self.send_header("Content-Length",str(len(body)))
                self.send_header("Connection","close")
                self.end_headers()
                self.wfile.write(body)
            def log_message(self,*args):
                pass
        server = ThreadingHTTPServer(("127.0.0.1",0),Handler)
        worker = threading.Thread(target=lambda:server.serve_forever(poll_interval=.01),daemon=True)
        worker.start()
        try:
            with tempfile.TemporaryDirectory() as td, patch(
                    "DyberPet.assistant.ui.load_preferences",side_effect=defaults):
                root = Path(td)
                dialog = PetAssistantDialog("PersonalGenshinXiao",root/"files",
                                             store_path=root/"history.sqlite3")
                try:
                    dialog.llm_endpoint.setText("http://127.0.0.1:"+str(server.server_port))
                    dialog.llm_model.setText("vision")
                    dialog._conversation_store.append_turn(dialog.character_name,"PRIVATE-HISTORY","old-answer")
                    dialog._pending_file_context = {"name":"private.txt","content":"PRIVATE-FILE"}
                    image = QImage(100,80,QImage.Format.Format_RGB888)
                    image.fill(QColor("green"))
                    approval = ScreenApproval.create(dialog._screen_scope(),"question",encode_capture(image))
                    self.assertTrue(dialog._start_screen_analysis(approval))
                    for _ in range(300):
                        if dialog._job is None:
                            break
                        QTest.qWait(10)
                    self.assertIsNone(dialog._job)
                    self.assertEqual(len(requests),1)
                    self.assertNotIn("PRIVATE-HISTORY",str(requests))
                    self.assertNotIn("PRIVATE-FILE",str(requests))
                    self.assertEqual(dialog._screen_result_dialog.result.toPlainText(),"screen-result")
                    self.assertNotIn("screen-result",dialog.chat_log.toPlainText())
                    self.assertEqual(len(dialog._conversation_store.recent_messages(dialog.character_name)),2)
                    self.assertEqual(dialog._pending_file_context["content"],"PRIVATE-FILE")
                    dialog.set_character("PersonalGenshinNahida")
                    self.assertIsNone(dialog._screen_result_dialog)
                    self.assertFalse(dialog._start_screen_analysis(approval))
                    self.assertEqual(len(requests),1)
                finally:
                    dialog.close()
                    if dialog._job is not None:
                        dialog._job.wait(3000)
                        QTest.qWait(20)
                    dialog.deleteLater()
                    QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
        finally:
            server.shutdown()
            server.server_close()
            worker.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
