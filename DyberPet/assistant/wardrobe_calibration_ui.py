"""Visual per-frame anchor editor for the currently installed MOD."""
from PySide6.QtCore import Qt, Signal, QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                               QFormLayout, QLabel, QPushButton, QSpinBox, QVBoxLayout)

from .wardrobe_calibration import (build_draft, local_manifest, save_manifest,
                                    common_actions, suggest_frames, compact_manifest)
from .wardrobe_render import WardrobeRenderer
from .wardrobe_state import OPTIONS, WardrobeError, empty_outfit


class ClickPreview(QLabel):
    anchor_clicked = Signal(float, float)

    def mousePressEvent(self, event):
        picture = self.pixmap()
        if picture is not None and not picture.isNull() and event.button() == Qt.MouseButton.LeftButton:
            x = event.position().x() - (self.width()-picture.width())/2
            y = event.position().y() - (self.height()-picture.height())/2
            if 0 <= x <= picture.width() and 0 <= y <= picture.height():
                self.anchor_clicked.emit(x/picture.width(), y/picture.height())
        super().mousePressEvent(event)


class CalibrationDialog(QDialog):
    def __init__(self, store, role, root, config, parent=None):
        super().__init__(parent)
        self.setWindowTitle("装扮锚点编辑 · " + role)
        self._store, self._role, self._config = store, role, config
        self.saved = False
        self._has_suggestions = False
        self.draft = None
        self.frames = []
        self._syncing = False
        layout = QVBoxLayout(self)
        self.frame = QComboBox()
        layout.addWidget(self.frame)
        self.shape = QComboBox()
        self.shape.addItem("Q版人形（原神等）", "human")
        self.shape.addItem("动物 / 团子角色", "animal")
        layout.addWidget(self.shape)
        self.suggest_common_button = QPushButton("生成常用动作建议（待预览确认）")
        self.suggest_current_button = QPushButton("生成当前动作全部帧建议")
        self.play_button = QPushButton("播放当前动作预览")
        for button in (self.suggest_common_button, self.suggest_current_button, self.play_button):
            layout.addWidget(button)
        self._preview_timer = QTimer(self)
        self._preview_timer.setInterval(120)
        self._preview_timer.timeout.connect(self._advance_preview)
        self._preview_action = None
        self.suggest_common_button.clicked.connect(self._suggest_common)
        self.suggest_current_button.clicked.connect(self._suggest_current)
        self.play_button.clicked.connect(self._toggle_preview)
        self.preview = ClickPreview()
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setFixedSize(320, 260)
        self.preview.setStyleSheet("background:#e7edf4; border-radius:8px;")
        layout.addWidget(self.preview, 0, Qt.AlignmentFlag.AlignHCenter)
        form = QFormLayout()
        self.slot = QComboBox()
        for slot, label in (("body","服饰"),("neck","颈饰"),("head","头饰")):
            self.slot.addItem(label, slot)
        form.addRow("编辑图层", self.slot)
        self.enabled = QCheckBox("启用当前帧的此图层")
        form.addRow(self.enabled)
        self.x, self.y, self.width_control = QSpinBox(), QSpinBox(), QSpinBox()
        for control, label, low, high in ((self.x,"中心 X",0,100),
                                          (self.y,"中心 Y",0,100),
                                          (self.width_control,"宽度",4,60)):
            control.setRange(low, high)
            control.setSuffix(" %")
            form.addRow(label, control)
        layout.addLayout(form)
        self.info = QLabel("点击预览图定位中心，微调百分比。只编辑当前帧，不推测其他动作。")
        self.info.setTextFormat(Qt.TextFormat.PlainText)
        self.info.setWordWrap(True)
        layout.addWidget(self.info)
        self.reviewed = QCheckBox("已预览候选动作，确认将建议作为本地标定")
        self.reviewed.setVisible(False)
        layout.addWidget(self.reviewed)
        self.reset_button = QPushButton("恢复 MOD 原始标定")
        layout.addWidget(self.reset_button)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save |
                                   QDialogButtonBox.StandardButton.Cancel)
        self.save_button = buttons.button(QDialogButtonBox.StandardButton.Save)
        self.save_button.setText("保存本地标定")
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.reset_button.clicked.connect(self._reset)
        self.frame.currentIndexChanged.connect(self._load_frame)
        self.slot.currentIndexChanged.connect(self._load_frame)
        self.enabled.toggled.connect(self._edit)
        for control in (self.x, self.y, self.width_control):
            control.valueChanged.connect(self._edit)
        self.preview.anchor_clicked.connect(self._click)
        try:
            previous = local_manifest(store().taskData, role)
            self.draft, self.frames, skipped = build_draft(root, config, previous)
            self.frame.blockSignals(True)
            for i, (action, frame, _, _) in enumerate(self.frames):
                self.frame.addItem("{} · 第 {} 帧".format(action, frame+1), i)
            self.frame.blockSignals(False)
            self.info.setText("已加载 {} 帧，跳过 {} 个动作；点击定位，仅保存本地标定。".format(
                len(self.frames), skipped))
        except (WardrobeError, OSError, ValueError, TypeError, AttributeError) as exc:
            self.info.setText(str(exc))
            self.reset_button.setEnabled(False)
        self.reviewed.toggled.connect(self._sync_save)
        for button in (self.suggest_common_button, self.suggest_current_button, self.play_button):
            button.setEnabled(bool(self.frames))
        self._sync_save()
        self._load_frame()

    def _sync_save(self, *_args):
        self.save_button.setEnabled(bool(self.frames) and
                                    (not self._has_suggestions or self.reviewed.isChecked()))

    def _suggest(self, actions):
        changed = suggest_frames(self.frames, actions, self.shape.currentData())
        if changed:
            self._has_suggestions = True
            self.reviewed.setVisible(True)
            self.reviewed.setChecked(False)
            self._sync_save()
        self.info.setText("生成 {} 帧候选；已有锚点不覆盖。请播放并调整，确认后才能保存。".format(changed))
        self._load_frame()

    def _suggest_common(self):
        if self.draft is not None:
            self._suggest(common_actions(self._config, self.draft))

    def _suggest_current(self):
        item = self._current()
        if item is not None:
            self._suggest({item[0]})

    def _toggle_preview(self):
        if self._preview_timer.isActive():
            self._preview_timer.stop()
            self.play_button.setText("播放当前动作预览")
            return
        item = self._current()
        if item is not None:
            self._preview_action = item[0]
            self._preview_timer.start()
            self.play_button.setText("暂停预览")

    def _advance_preview(self):
        indices = [i for i, item in enumerate(self.frames) if item[0] == self._preview_action]
        if not indices:
            self._preview_timer.stop()
            return
        current = self.frame.currentIndex()
        self.frame.setCurrentIndex(indices[(indices.index(current)+1) % len(indices)]
                                   if current in indices else indices[0])

    def done(self, code):
        self._preview_timer.stop()
        super().done(code)

    def _current(self):
        index = self.frame.currentData()
        return self.frames[index] if index is not None else None

    def _load_frame(self, *_args):
        item = self._current()
        if item is None:
            self.preview.setText("暂无可标定帧")
            return
        self._syncing = True
        try:
            anchor = item[3].get(self.slot.currentData())
            self.enabled.setChecked(anchor is not None)
            x,y,w = anchor or (.5,.5,.25)
            self.x.setValue(round(x*100))
            self.y.setValue(round(y*100))
            self.width_control.setValue(round(w*100))
        finally:
            self._syncing = False
        self._render()

    def _edit(self, *_args):
        item = self._current()
        if self._syncing or item is None:
            return
        slot = self.slot.currentData()
        if not self.enabled.isChecked():
            item[3].pop(slot, None)
        else:
            w = self.width_control.value()
            # Clamp horizontal center so the layer fits its native frame.
            low = (w+1)//2
            x = max(low, min(100-low, self.x.value()))
            self._syncing = True
            try:
                self.x.setValue(x)
            finally:
                self._syncing = False
            item[3][slot] = [x/100, self.y.value()/100, w/100]
        self._render()

    def _click(self, x, y):
        if self._current() is None:
            return
        self._syncing = True
        try:
            self.enabled.setChecked(True)
            self.x.setValue(round(x*100))
            self.y.setValue(round(y*100))
        finally:
            self._syncing = False
        self._edit()

    def _render(self):
        item = self._current()
        if item is None:
            return
        source, entry = item[2], item[3]
        outfit = empty_outfit()
        outfit.update({"body":"vest", "neck":"ribbon", "head":"bow"})
        anchors = {slot:entry[slot] for slot in OPTIONS if slot in entry}
        picture = WardrobeRenderer.preview(source, outfit, anchors)
        self.preview.setPixmap(picture.scaled(300,240,Qt.AspectRatioMode.KeepAspectRatio,
                                              Qt.TransformationMode.FastTransformation))

    def _save(self):
        if (self.draft is None or not self.frames or
                (self._has_suggestions and not self.reviewed.isChecked())):
            return
        try:
            save_manifest(self._store(), self._role, compact_manifest(self.draft))
        except (WardrobeError, OSError, ValueError, TypeError) as exc:
            self.info.setText("保存失败：" + str(exc))
            return
        self.saved = True
        self.accept()

    def _reset(self):
        # This explicit operation removes only the user's override, never MOD files.
        try:
            save_manifest(self._store(), self._role, None)
        except (WardrobeError, OSError, ValueError, TypeError) as exc:
            self.info.setText("恢复失败：" + str(exc))
            return
        self.saved = True
        self.accept()
