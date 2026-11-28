"""R1-C1 visible growth card; reuses existing task save, no new currency."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGroupBox, QLabel, QProgressBar, QVBoxLayout

from .growth import GrowthError, MILESTONES, summary


class GrowthPanel(QGroupBox):
    def __init__(self, task_data, role, parent=None):
        super().__init__("角色成长", parent)
        self._task_data = task_data
        self._role = role
        self.setObjectName("r1GrowthPanel")
        layout = QVBoxLayout(self)
        self.title = QLabel()
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.title.setStyleSheet("font-size: 16px; font-weight: 600;")
        layout.addWidget(self.title)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        layout.addWidget(self.progress)
        self.totals = self._label(layout)
        self.achievements = self._label(layout)
        self.recent = self._label(layout)
        self.feedback = self._label(layout)
        self.refresh()

    @staticmethod
    def _label(layout):
        label = QLabel()
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        layout.addWidget(label)
        return label

    def refresh(self, *_args):
        role = self._role()
        try:
            data = summary(self._task_data(), role)
        except GrowthError as exc:
            self.title.setText("成长记录暂不可用")
            self.progress.setValue(0)
            self.totals.setText(str(exc))
            self.achievements.clear()
            self.recent.clear()
            return
        self.title.setText("{} · Lv.{}".format(role, data["level"]))
        self.progress.setValue(data["progress"])
        self.progress.setFormat("{} / 100 XP".format(data["progress"]))
        self.totals.setText("累计 {} XP  ·  已完成 {} 次专注".format(
            data["xp"], data["sessions"]))
        unlocked = data["milestones"]
        remaining = next((m for m in MILESTONES if m not in unlocked), None)
        milestones = "、".join("{} XP".format(m) for m in unlocked) or "尚未解锁"
        self.achievements.setText("成长里程碑：" + milestones +
                                  (" · 下一目标 {} XP".format(remaining) if remaining else " · 全部达成"))
        self.recent.setText("最近完成\n" + ("\n".join(
            "{}  {}  +{} XP".format(e["day"], "番茄钟" if e["kind"] == "pomodoro" else "专注",
                                   e["minutes"]) for e in data["recent"])
            if data["recent"] else "完成一次专注计时即可获得经验。"))
        self.feedback.setText("1 分钟 = 1 XP；每 100 XP 升一级。原有金币奖励不变。")

    def report(self, message):
        self.refresh()
        self.feedback.setText(message)
