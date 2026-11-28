"""Real Qt exploration card, driven by a controlled wall-clock fixture."""
import os
import unittest
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtWidgets import QApplication
except ImportError:
    QApplication = None


@unittest.skipIf(QApplication is None, "PySide6 optional; runs in Qt CI")
class ExplorationQtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_reopened_card_shows_persisted_route_and_not_default_route(self):
        from DyberPet.assistant.growth import Completion, record_completion
        from DyberPet.assistant.exploration import depart
        from DyberPet.assistant.exploration_ui import ExplorationPanel
        store = SimpleNamespace(taskData={}, save_data=lambda: None)
        record_completion(store, Completion("library-xp", "Kitty", "focus", 100, "2026-11-28"))
        depart(store, "Kitty", "library", 1795840000)
        card = ExplorationPanel(lambda: store, lambda: "Kitty",
                                clock=lambda: 1795840001)
        try:
            self.assertEqual(card.route.currentData(), "library")
            self.assertFalse(card.route.isEnabled())
            self.assertIn("星纹书签", card.route_detail.text())
            self.assertIn("星光图书馆", card.status.text())
        finally:
            card.close()
            card.deleteLater()

    def test_depart_offline_claim_switch_role_and_hide_timer(self):
        from DyberPet.assistant.growth import Completion, record_completion
        from DyberPet.assistant.exploration_ui import ExplorationPanel
        role = ["Kitty"]
        clock = [1795840000]
        store = SimpleNamespace(taskData={}, save_data=lambda: None)
        record_completion(store, Completion("first", "Kitty", "focus", 25, "2026-11-28"))
        card = ExplorationPanel(lambda: store, lambda: role[0], clock=lambda: clock[0])
        try:
            card.show()
            self.app.processEvents()
            self.assertTrue(card._timer.isActive())
            self.assertTrue(card.depart_button.isEnabled())
            card.depart_button.click()
            self.assertIn("剩余", card.status.text())
            self.assertFalse(card.claim_button.isEnabled())
            clock[0] += 900
            card.refresh()
            self.assertTrue(card.claim_button.isEnabled())
            card.claim_button.click()
            self.assertIn("林间叶片：×1", card.collection.text())
            self.assertIn("可用 0 活跃值", card.balance.text())
            self.assertFalse(card.claim_button.isEnabled())
            role[0] = "Doro"
            card.refresh()
            self.assertIn("Doro", card.balance.text())
            self.assertNotIn("×1", card.collection.text())
            card.hide()
            self.app.processEvents()
            self.assertFalse(card._timer.isActive())
        finally:
            card.close()
            card.deleteLater()


if __name__ == "__main__":
    unittest.main()
