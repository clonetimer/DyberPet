"""Actual Qt growth card, no external assets or model."""
import os
import unittest
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtWidgets import QApplication
except ImportError:
    QApplication = None


@unittest.skipIf(QApplication is None, "PySide6 optional; runs in Qt CI")
class GrowthCardQtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_card_displays_saved_xp_and_role_switch_without_mutating_save(self):
        from DyberPet.assistant.growth import Completion, record_completion
        from DyberPet.assistant.growth_ui import GrowthPanel
        from types import SimpleNamespace
        role = ["Kitty"]
        store = SimpleNamespace(taskData={}, save_data=lambda: None)
        card = GrowthPanel(lambda: store.taskData, lambda: role[0])
        try:
            card.show()
            self.app.processEvents()
            self.assertIn("Lv.1", card.title.text())
            self.assertEqual(store.taskData, {})
            record_completion(store, Completion("first", "Kitty", "focus", 100, "2026-11-28"))
            card.report("Kitty 获得 100 XP")
            self.assertIn("Lv.2", card.title.text())
            self.assertIn("100 XP", card.totals.text())
            self.assertIn("100 XP", card.recent.text())
            self.assertEqual(card.progress.value(), 0)
            role[0] = "Doro"
            card.refresh()
            self.assertIn("Doro · Lv.1", card.title.text())
            self.assertIn("累计 0 XP", card.totals.text())
        finally:
            card.close()
            card.deleteLater()


if __name__ == "__main__":
    unittest.main()
