"""R1-B1 tests exercise the actual Qt window-flag and geometry helper."""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtCore import QPoint, QRect, QSize, Qt
    from PySide6.QtWidgets import QApplication, QWidget
except ImportError:
    QApplication = None


@unittest.skipIf(QApplication is None, "PySide6 optional; runs in Qt CI")
class DesktopPresenceQtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from DyberPet.assistant.desktop_presence import DesktopPresence
        self.window = QWidget(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.window.resize(180, 140)
        self.window.move(60, 70)
        self.window.show()
        self.app.processEvents()
        self.tray_available = True
        self.supported = True
        self.presence = DesktopPresence(
            self.window, lambda: self.tray_available, lambda: self.supported)
        self.changes = []
        self.presence.changed.connect(self.changes.append)
        self.addCleanup(self.dispose)

    def dispose(self):
        self.presence.set_click_through(False)
        self.window.close()
        self.window.deleteLater()
        self.app.processEvents()

    def test_opt_in_and_reversible_without_losing_topmost_or_visibility(self):
        from DyberPet.assistant.desktop_presence import set_flag_preserving_window
        position = self.window.pos()
        self.assertFalse(self.presence.enabled)
        self.assertTrue(self.presence.set_click_through(True))
        self.assertTrue(bool(self.window.windowFlags() & Qt.WindowTransparentForInput))
        self.assertTrue(bool(self.window.windowFlags() & Qt.WindowStaysOnTopHint))
        self.assertTrue(self.window.isVisible())
        self.assertEqual(self.window.pos(), position)
        self.assertTrue(self.presence._guard_timer.isActive())
        set_flag_preserving_window(self.window, Qt.WindowStaysOnTopHint, False)
        self.assertTrue(bool(self.window.windowFlags() & Qt.WindowTransparentForInput))
        self.assertTrue(self.presence.set_click_through(False))
        self.assertFalse(bool(self.window.windowFlags() & Qt.WindowTransparentForInput))
        self.assertFalse(self.presence._guard_timer.isActive())
        self.assertTrue(self.window.isVisible())
        self.assertEqual(self.changes, [True, False])

    def test_no_tray_or_unsupported_backend_refuses_opt_in(self):
        self.tray_available = False
        self.assertFalse(self.presence.set_click_through(True))
        self.tray_available = True
        self.supported = False
        self.assertFalse(self.presence.set_click_through(True))
        self.assertFalse(self.presence.enabled)
        self.assertEqual(self.changes, [])

    def test_tray_loss_restores_input(self):
        self.assertTrue(self.presence.set_click_through(True))
        self.tray_available = False
        self.presence.check_recovery()
        self.assertFalse(self.presence.enabled)
        self.assertFalse(bool(self.window.windowFlags() & Qt.WindowTransparentForInput))
        self.assertFalse(self.presence._guard_timer.isActive())

    def test_hidden_window_stays_hidden_when_flags_change(self):
        from DyberPet.assistant.desktop_presence import set_flag_preserving_window
        self.window.hide()
        set_flag_preserving_window(self.window, Qt.WindowStaysOnTopHint, False)
        self.assertFalse(self.window.isVisible())

    def test_fullscreen_only_restores_its_own_hide_and_can_be_disabled(self):
        from DyberPet.assistant.desktop_presence import FullscreenAvoidance
        state = {"active": True, "eligible": True}
        controller = FullscreenAvoidance(
            self.window, lambda: state["active"], lambda: state["eligible"])
        self.addCleanup(controller.set_enabled, False)
        transitions = []
        controller.changed.connect(transitions.append)
        controller.set_enabled(True)
        self.assertTrue(controller.hidden_by_us)
        self.assertFalse(self.window.isVisible())
        state["active"] = False
        controller.tick()
        self.assertTrue(self.window.isVisible())
        self.assertEqual(transitions, [True, False])
        self.window.hide()
        state["active"] = True
        controller.tick()
        controller.set_enabled(False)
        self.assertFalse(self.window.isVisible())
        self.assertEqual(transitions, [True, False])

    def test_fullscreen_never_reveals_alternate_engine(self):
        from DyberPet.assistant.desktop_presence import FullscreenAvoidance
        eligible = [True]
        controller = FullscreenAvoidance(self.window, lambda: True, lambda: eligible[0])
        self.addCleanup(controller.set_enabled, False)
        controller.set_enabled(True)
        eligible[0] = False
        controller.tick()
        controller.set_enabled(False)
        self.assertFalse(self.window.isVisible())

    def test_fixed_perch_pins_after_movement_and_work_area_change(self):
        from DyberPet.assistant.desktop_presence import FixedPerch, bottom_right_position
        area = QRect(-900, 20, 900, 700)
        perch = FixedPerch(self.window, lambda: area)
        self.addCleanup(perch.set_enabled, False)
        perch.set_enabled(True)
        self.assertEqual(self.window.pos(), bottom_right_position(area, self.window.size()))
        self.window.move(-700, 50)
        perch.pin()
        self.assertEqual(self.window.pos(), bottom_right_position(area, self.window.size()))
        area = QRect(100, 50, 800, 600)
        perch.pin()
        self.assertEqual(self.window.pos(), bottom_right_position(area, self.window.size()))
        perch.set_enabled(False)
        self.window.move(200, 200)
        perch.pin()
        self.assertEqual(self.window.pos(), QPoint(200, 200))
        self.assertFalse(perch._timer.isActive())

    def test_compact_chat_position_stays_inside_work_area(self):
        from DyberPet.assistant.desktop_presence import compact_chat_position
        area = QRect(-1000, 40, 1000, 700)
        size = QSize(360, 290)
        for pet in (QRect(-170, 600, 170, 140), QRect(-970, 40, 140, 120),
                    QRect(-170, 40, 170, 120)):
            pos = compact_chat_position(area, pet, size)
            self.assertTrue(area.contains(QRect(pos, size)))

    def test_recall_geometry_respects_work_area_and_negative_screen_origin(self):
        from DyberPet.assistant.desktop_presence import bottom_right_position
        area = QRect(-1920, 40, 1920, 1000)
        size = QSize(180, 140)
        pos = bottom_right_position(area, size)
        self.assertEqual(pos, QPoint(-192, 900))
        self.assertTrue(area.contains(QRect(pos, size)))
        self.assertEqual(bottom_right_position(area, QSize(2500, 1500)), area.topLeft())


if __name__ == "__main__":
    unittest.main()
