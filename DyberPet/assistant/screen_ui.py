"""Explicit screen capture, crop and one-turn approval. No screenshot files."""
from PySide6.QtCore import Qt, QRect, QRectF, Signal, QByteArray, QBuffer, QIODevice
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QLabel, QLineEdit,
                               QPlainTextEdit, QPushButton, QHBoxLayout, QVBoxLayout,
                               QRubberBand)

from .screen_context import ScreenApproval, MAX_PNG_BYTES, MAX_SIDE, png_dimensions


def screen_key(screen):
    area = screen.geometry()
    return (screen.name(), area.x(), area.y(), area.width(), area.height())


def capture_monitor(key):
    # Resolve at the moment of an explicit click, not a cached QScreen wrapper.
    if QApplication.platformName().lower() not in ("windows", "xcb"):
        raise ValueError("当前只支持 Windows / X11 主屏幕抓取；此平台未启用截图")
    matches = [screen for screen in QApplication.screens() if screen_key(screen) == key]
    if len(matches) != 1:
        raise ValueError("显示器已变化，请关闭窗口重新选择")
    return matches[0].grabWindow(0).toImage()


def encode_capture(image):
    if (image.isNull() or image.width() < 1 or image.height() < 1
            or image.width()*image.height() > 64*1024*1024):
        raise ValueError("未取得有效截图或显示器分辨率超限")
    image = image.convertToFormat(QImage.Format.Format_RGB888)
    image.setDevicePixelRatio(1)
    if max(image.width(),image.height()) > MAX_SIDE:
        image = image.scaled(MAX_SIDE,MAX_SIDE,Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
    for _ in range(8):
        array = QByteArray()
        buffer = QBuffer(array)
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        ok = image.save(buffer,"PNG")
        buffer.close()
        if not ok:
            raise ValueError("无法编码截图")
        png = bytes(array)
        if len(png) <= MAX_PNG_BYTES:
            png_dimensions(png)
            return png
        image = image.scaled(max(1,int(image.width()*.75)),
                             max(1,int(image.height()*.75)),
                             Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
    raise ValueError("截图过大，请降低分辨率后重新抓取")


class CropPreview(QLabel):
    region = Signal(object)

    def __init__(self):
        super().__init__()
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumSize(400,260)
        self.setFixedSize(460,300)
        self.setStyleSheet("background:#e5ebf1; border:1px solid #b9c6d2;")
        self._start = None
        self._band = QRubberBand(QRubberBand.Shape.Rectangle,self)

    def _picture_rect(self):
        picture = self.pixmap()
        if picture is None or picture.isNull():
            return QRect()
        return QRect((self.width()-picture.width())//2,
                     (self.height()-picture.height())//2,picture.width(),picture.height())

    def mousePressEvent(self,event):
        if event.button() == Qt.MouseButton.LeftButton and self._picture_rect().contains(event.position().toPoint()):
            self._start = event.position().toPoint()
            self._band.setGeometry(QRect(self._start,self._start))
            self._band.show()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self,event):
        if self._start is not None:
            self._band.setGeometry(QRect(self._start,event.position().toPoint()).normalized()
                                   .intersected(self._picture_rect()))
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self,event):
        if self._start is not None:
            rect = QRect(self._start,event.position().toPoint()).normalized()
            self._start = None
            self._band.hide()
            picture = self._picture_rect()
            rect = rect.intersected(picture)
            if rect.width() >= 8 and rect.height() >= 8:
                self.region.emit(QRectF((rect.x()-picture.x())/picture.width(),
                                        (rect.y()-picture.y())/picture.height(),
                                        rect.width()/picture.width(),
                                        rect.height()/picture.height()))
            event.accept()
            return
        super().mouseReleaseEvent(event)


class ScreenCaptureDialog(QDialog):
    def __init__(self, scope, parent=None):
        super().__init__(parent)
        self.setWindowTitle("单次屏幕分析 · " + scope[0])
        self.scope = tuple(scope)
        self.approved = None
        self._full_png = self._png = None
        self._keys = []
        layout = QVBoxLayout(self)
        info = QLabel("仅在点击抓取时读取所选屏幕。拖拽预览可裁剪；请确认没有密码或隐私信息。"
                      "\n本次只发送预览区域和问题，不附带聊天历史/记忆；本地服务可能自行记录或转发请求。")
        info.setTextFormat(Qt.TextFormat.PlainText)
        info.setWordWrap(True)
        layout.addWidget(info)
        target = QLabel("接收方：" + scope[2] + "\n视觉模型：" + scope[3])
        target.setTextFormat(Qt.TextFormat.PlainText)
        target.setWordWrap(True)
        layout.addWidget(target)
        row = QHBoxLayout()
        self.monitor = QComboBox()
        for screen in QApplication.screens():
            key = screen_key(screen)
            self._keys.append(key)
            self.monitor.addItem("{} · {}×{}".format(key[0] or "显示器",key[3],key[4]))
        row.addWidget(self.monitor,1)
        self.capture_button = QPushButton("抓取所选屏幕")
        self.capture_button.clicked.connect(self.capture)
        row.addWidget(self.capture_button)
        layout.addLayout(row)
        self.preview = CropPreview()
        self.preview.setText("尚未截图")
        self.preview.region.connect(self.crop)
        layout.addWidget(self.preview,0,Qt.AlignmentFlag.AlignHCenter)
        self.reset_button = QPushButton("恢复本次完整截图")
        self.reset_button.setEnabled(False)
        self.reset_button.clicked.connect(self.reset_crop)
        layout.addWidget(self.reset_button)
        self.question = QLineEdit()
        self.question.setMaxLength(2000)
        self.question.setPlaceholderText("输入对当前截图的问题")
        self.question.textChanged.connect(self._sync_approve)
        layout.addWidget(self.question)
        self.status = QLabel("请先抓取；截图可能包含本程序窗口，可移动窗口或裁剪。")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        row = QHBoxLayout()
        self.approve_button = QPushButton("确认将此图发送给当前本地模型")
        self.approve_button.setAutoDefault(False)
        self.approve_button.clicked.connect(self.approve)
        self.approve_button.setEnabled(False)
        cancel = QPushButton("取消")
        cancel.setAutoDefault(False)
        cancel.clicked.connect(self.reject)
        row.addWidget(self.approve_button)
        row.addWidget(cancel)
        layout.addLayout(row)
        self.monitor.currentIndexChanged.connect(self._clear_capture)

    def _sync_approve(self,*_args):
        self.approve_button.setEnabled(bool(self._png and self.question.text().strip()))

    def _clear_capture(self,*_args):
        self._full_png = self._png = None
        self.preview.clear()
        self.preview.setText("尚未截图")
        self.reset_button.setEnabled(False)
        self._sync_approve()

    def capture(self):
        self._clear_capture()
        try:
            index = self.monitor.currentIndex()
            if not 0 <= index < len(self._keys):
                raise ValueError("没有可选显示器")
            self._full_png = self._png = encode_capture(capture_monitor(self._keys[index]))
            self._show_png()
        except (OSError, RuntimeError, ValueError) as exc:
            self._clear_capture()
            self.status.setText("抓取失败：" + str(exc))

    def _show_png(self):
        width,height = png_dimensions(self._png)
        picture = QPixmap()
        if not picture.loadFromData(self._png,"PNG"):
            raise ValueError("无法预览本次截图")
        self.preview.setPixmap(picture.scaled(self.preview.size(),Qt.AspectRatioMode.KeepAspectRatio,
                                              Qt.TransformationMode.SmoothTransformation))
        self.status.setText("待发送区域：{}×{}，{} KiB；拖拽可继续裁剪。".format(
            width,height,(len(self._png)+1023)//1024))
        self.reset_button.setEnabled(True)
        self._sync_approve()

    def crop(self, rect):
        if not self._png:
            return
        image = QImage.fromData(self._png,"PNG")
        bounds = QRect(round(rect.x()*image.width()),round(rect.y()*image.height()),
                       round(rect.width()*image.width()),round(rect.height()*image.height()))
        bounds = bounds.intersected(image.rect())
        if bounds.width() < 2 or bounds.height() < 2:
            return
        try:
            self._png = encode_capture(image.copy(bounds))
            self._show_png()
        except ValueError as exc:
            self.status.setText("裁剪失败：" + str(exc))

    def reset_crop(self):
        if self._full_png:
            self._png = self._full_png
            self._show_png()

    def approve(self):
        if not self.approve_button.isEnabled():
            return
        try:
            self.approved = ScreenApproval.create(self.scope,self.question.text(),self._png)
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        self.accept()

    def done(self,code):
        if code != QDialog.DialogCode.Accepted:
            self.approved = None
        self._clear_capture()
        self.question.clear()
        super().done(code)

    def take_approval(self):
        approval = self.approved
        self.approved = None
        return approval


class ScreenResultDialog(QDialog):
    stop_requested = Signal()

    def __init__(self, role, parent=None):
        super().__init__(parent)
        self.setWindowTitle("临时屏幕分析 · " + role)
        self.resize(480,320)
        layout = QVBoxLayout(self)
        self.status = QLabel("正在等待本地视觉模型…")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.result = QPlainTextEdit()
        self.result.setReadOnly(True)
        layout.addWidget(self.result,1)
        row = QHBoxLayout()
        self.stop = QPushButton("停止分析")
        self.stop.clicked.connect(self.stop_requested.emit)
        row.addWidget(self.stop)
        close = QPushButton("关闭并清除")
        close.clicked.connect(self.reject)
        row.addWidget(close)
        layout.addLayout(row)

    def done(self,code):
        self.result.clear()
        super().done(code)
