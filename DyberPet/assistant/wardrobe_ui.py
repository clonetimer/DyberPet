"""Real frame preview and persistent outfit selection."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout,
                               QHBoxLayout, QLabel, QPushButton, QVBoxLayout)
from .wardrobe_state import (OPTIONS, PRESETS, WardrobeError, apply_outfit,
                             empty_outfit, profile_for)


class WardrobeDialog(QDialog):
    def __init__(self, store, role, renderer, parent=None):
        super().__init__(parent)
        self.setWindowTitle("角色装扮 · " + role)
        self._store, self._role, self._renderer = store, role, renderer
        self.applied = None
        self.calibration_requested = False
        layout = QVBoxLayout(self)
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setFixedSize(280, 240)
        self.preview.setStyleSheet("background: #e8edf3; border-radius: 10px;")
        layout.addWidget(self.preview, 0, Qt.AlignmentFlag.AlignHCenter)
        self.frame = QComboBox()
        for i, (action, frame, _) in enumerate(renderer.frames):
            self.frame.addItem("{} · 第 {} 帧".format(action, frame+1), i)
        layout.addWidget(self.frame)
        form = QFormLayout()
        self.slots = {}
        for slot, options in OPTIONS.items():
            control = QComboBox()
            for key, label in options.items():
                control.addItem(label, key)
            self.slots[slot] = control
            form.addRow({"head":"头饰", "neck":"颈饰", "body":"服饰"}[slot], control)
        self.preset = QComboBox()
        for key in PRESETS:
            self.preset.addItem("方案 " + key, key)
        form.addRow("装扮方案", self.preset)
        layout.addLayout(form)
        row = QHBoxLayout()
        self.load_button = QPushButton("载入方案")
        self.save_button = QPushButton("应用并保存方案")
        self.reset_button = QPushButton("恢复原装（预览）")
        for button in (self.load_button, self.save_button, self.reset_button):
            row.addWidget(button)
        layout.addLayout(row)
        self.fit_button = QPushButton("快速适配 / 编辑当前角色锚点")
        self.fit_button.clicked.connect(self._request_calibration)
        layout.addWidget(self.fit_button)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Apply |
                                   QDialogButtonBox.StandardButton.Cancel)
        self.apply_button = buttons.button(QDialogButtonBox.StandardButton.Apply)
        self.apply_button.setText("应用装扮")
        buttons.rejected.connect(self.reject)
        self.apply_button.clicked.connect(self._apply)
        layout.addWidget(buttons)
        self.frame.currentIndexChanged.connect(self.refresh)
        for control in self.slots.values():
            control.currentIndexChanged.connect(self.refresh)
        self.load_button.clicked.connect(self._load_preset)
        self.save_button.clicked.connect(self._save_preset)
        self.reset_button.clicked.connect(self._reset)
        try:
            profile = profile_for(self._store().taskData, role)
            self._set_outfit(profile["active"])
            if renderer.frames:
                self.status.setText("已标定 {} 帧；未标定动作保持原图。".format(len(renderer.frames)))
            else:
                self.status.setText(renderer.error or "该角色尚未适配，点击快速适配，在真实动画上预览后保存。")
                self._disable_apply()
        except (WardrobeError, OSError, ValueError, TypeError) as exc:
            self.status.setText(str(exc))
            self._disable_apply()
        self.refresh()

    def _request_calibration(self):
        self.calibration_requested = True
        self.accept()

    def _disable_apply(self):
        self.apply_button.setEnabled(False)
        self.save_button.setEnabled(False)

    def _outfit(self):
        return {slot: box.currentData() for slot, box in self.slots.items()}

    def _set_outfit(self, outfit):
        for slot, box in self.slots.items():
            box.setCurrentIndex(box.findData(outfit[slot]))

    def refresh(self, *_args):
        index = self.frame.currentData()
        if index is None:
            self.preview.setText("暂无已标定素材")
            return
        source = self._renderer.frames[index][2]
        picture = self._renderer.compose(source, self._outfit())
        self.preview.setPixmap(picture.scaled(256, 216, Qt.AspectRatioMode.KeepAspectRatio,
                                              Qt.TransformationMode.FastTransformation))

    def _load_preset(self):
        try:
            profile = profile_for(self._store().taskData, self._role)
            outfit = profile["presets"].get(self.preset.currentData())
            if outfit is None:
                self.status.setText("这个方案尚未保存。")
                return
            self._set_outfit(outfit)
            self.status.setText("已载入预览，点击应用才会改变桌宠。")
        except (WardrobeError, OSError, ValueError, TypeError) as exc:
            self.status.setText(str(exc))

    def _reset(self):
        self._set_outfit(empty_outfit())

    def _commit(self, preset=None):
        if not self._renderer.frames:
            return
        try:
            self.applied = apply_outfit(self._store(), self._role, self._outfit(), preset)
        except (WardrobeError, OSError, ValueError, TypeError) as exc:
            self.status.setText("装扮未保存：" + str(exc))
            return
        self.accept()

    def _apply(self):
        self._commit()

    def _save_preset(self):
        self._commit(self.preset.currentData())
