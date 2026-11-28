"""R1-C2 route selection, countdown, collection and durable claim UI."""
from time import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox, QGroupBox, QHBoxLayout, QLabel, QProgressBar, QPushButton,
    QVBoxLayout,
)

from .exploration import ROUTES, ExplorationError, claim, depart, recall, snapshot


class ExplorationPanel(QGroupBox):
    def __init__(self, store, role, parent=None, clock=time):
        super().__init__("自主探索 · 收藏图鉴", parent)
        self.setObjectName("r1ExplorationPanel")
        self._store = store
        self._role = role
        self._clock = clock
        self._rendered_role = None
        self._active_id = None
        layout = QVBoxLayout(self)
        self.balance = self._label(layout)
        self.route = QComboBox()
        for key, route in ROUTES.items():
            self.route.addItem("{} · {} 分钟 · {} 活跃值".format(
                route.name, route.seconds // 60, route.cost), key)
        layout.addWidget(self.route)
        self.route_detail = self._label(layout)
        self.status = self._label(layout)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        layout.addWidget(self.progress)
        row = QHBoxLayout()
        self.depart_button = QPushButton("派遣探索")
        self.claim_button = QPushButton("领取收藏")
        self.recall_button = QPushButton("提前召回（返还活跃值）")
        for button in (self.depart_button, self.claim_button, self.recall_button):
            row.addWidget(button)
        layout.addLayout(row)
        self.collection = self._label(layout)
        self.history = self._label(layout)
        self.feedback = self._label(layout)
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self.refresh)
        self.route.currentIndexChanged.connect(self.refresh)
        self.depart_button.clicked.connect(self._depart)
        self.claim_button.clicked.connect(self._claim)
        self.recall_button.clicked.connect(self._recall)
        self.refresh()

    @staticmethod
    def _label(layout):
        label = QLabel()
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        layout.addWidget(label)
        return label

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()
        self._timer.start()

    def hideEvent(self, event):
        self._timer.stop()
        super().hideEvent(event)

    def refresh(self, *_args):
        role = self._role()
        if self._rendered_role != role:
            self.feedback.clear()
        self._rendered_role = role
        self._active_id = None
        for button in (self.depart_button, self.claim_button, self.recall_button):
            button.setEnabled(False)
        try:
            info = snapshot(self._store().taskData, role, int(self._clock()))
        except (ExplorationError, OSError, TypeError, ValueError) as exc:
            self.balance.setText("{} · 活跃值暂不可用".format(role))
            self.status.setText(str(exc))
            self.progress.setValue(0)
            self.progress.setFormat("不可用")
            self.route.setEnabled(False)
            self.route_detail.clear()
            self.collection.clear()
            self.history.clear()
            return
        self.balance.setText("{} · 可用 {} 活跃值（累计获得 {}）".format(
            role, info["available"], info["earned"]))
        active = info["active"]
        if active and self.route.currentData() != active["route"]:
            # The persisted trip, not a default selection, owns the display
            # after restart or switching back to another character.
            old = self.route.blockSignals(True)
            try:
                self.route.setCurrentIndex(self.route.findData(active["route"]))
            finally:
                self.route.blockSignals(old)
        selected = ROUTES[self.route.currentData()]
        self.route_detail.setText("{}\nLv.{} 解锁 · 固定收藏：{}".format(
            selected.description, selected.level, selected.collectible))
        if active:
            self._active_id = active["id"]
            route = ROUTES[active["route"]]
            self.route.setEnabled(False)
            elapsed = max(0, min(route.seconds, route.seconds - info["remaining"]))
            self.progress.setValue(100 if info["ready"] else elapsed * 100 // route.seconds)
            self.progress.setFormat("%p%")
            if info["clock_rollback"]:
                self.status.setText("本地时间异常，请校正后再操作。")
            elif info["ready"]:
                self.status.setText(route.name + " · 探索完成，等待领取")
                self.claim_button.setEnabled(True)
            else:
                minutes, seconds = divmod(info["remaining"], 60)
                self.status.setText("{} · 剩余 {} 分 {:02d} 秒（可关闭软件）".format(
                    route.name, minutes, seconds))
                self.recall_button.setEnabled(True)
        else:
            self.route.setEnabled(True)
            self.progress.setValue(0)
            self.progress.setFormat("未出发")
            if info["level"] < selected.level:
                self.status.setText("路线尚未解锁，继续积累角色经验。")
            elif info["available"] < selected.cost:
                self.status.setText("活跃值不足：每累计完成 5 分钟专注获得 1 点。")
            else:
                self.status.setText("准备就绪 · 派遣后可离线完成。")
                self.depart_button.setEnabled(True)
        self.collection.setText("收藏图鉴\n" + "\n".join(
            "{}：{}".format(route.collectible,
                           "×{}".format(info["collected"][key]) if key in info["collected"] else "未发现")
            for key, route in ROUTES.items()))
        self.history.setText("最近探索：" + ("、".join(
            ROUTES[entry["trip"]["route"]].name for entry in info["recent"][:5])
            if info["recent"] else "暂无"))

    def _act(self, operation):
        role = self._role()
        if role != self._rendered_role:
            self.refresh()
            self.feedback.setText("角色已切换，请确认当前角色后重新操作。")
            return
        try:
            now = int(self._clock())
            if operation == "depart":
                trip = depart(self._store(), role, self.route.currentData(), now)
                result = ROUTES[trip["route"]].name + " · 已出发"
            elif operation == "claim":
                result = "已收入图鉴：" + claim(self._store(), role, self._active_id, now)
            else:
                result = "已召回，返还 {} 活跃值；本次无收藏".format(
                    recall(self._store(), role, self._active_id, now))
        except (ExplorationError, OSError, TypeError, ValueError) as exc:
            result = "操作未完成：" + str(exc)
        self.refresh()
        self.feedback.setText(result)

    def _depart(self):
        self._act("depart")

    def _claim(self):
        self._act("claim")

    def _recall(self):
        self._act("recall")
