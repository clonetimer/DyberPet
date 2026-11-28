"""R1-B1: bounded, reversible desktop presence for the native Qt sprite window."""
from PySide6.QtCore import QObject, QPoint, QTimer, Qt, Signal


def set_flag_preserving_window(window, flag, enabled):
    """Qt may hide/recreate a top-level window when its flags change."""
    enabled = bool(enabled)
    if bool(window.windowFlags() & flag) == enabled:
        return
    visible = window.isVisible()
    position = window.pos()
    window.setWindowFlag(flag, enabled)
    if visible:
        window.show()
    window.move(position)


def bottom_right_position(area, size, margin=12):
    """Recall within the current screen's work area, including negative origins.

    Align the bottom to the work-area floor (no overlap with taskbar).
    If an oversized role cannot fit, preserve access to its top-left area.
    """
    margin = max(0, int(margin))
    x = max(area.x(), area.x() + area.width() - size.width() - margin)
    y = max(area.y(), area.y() + area.height() - size.height())
    return QPoint(x, y)


class DesktopPresence(QObject):
    """Only the pet window is input-transparent, never other applications.

    The user must have a visible system tray recovery path to enable the
    mode. Re-enable input on tray loss, and start every app session interactive.
    """
    changed = Signal(bool)

    def __init__(self, window, tray_available, supported):
        super().__init__(window)
        self._window = window
        self._tray_available = tray_available
        self._supported = supported
        self._enabled = False
        self._guard_timer = QTimer(self)
        self._guard_timer.setInterval(1000)
        self._guard_timer.timeout.connect(self.check_recovery)

    @property
    def enabled(self):
        return self._enabled

    def set_click_through(self, enabled):
        enabled = bool(enabled)
        if enabled and (not self._supported() or not self._tray_available()):
            if self._enabled:
                self.set_click_through(False)
            return False
        if enabled == self._enabled:
            return True
        set_flag_preserving_window(self._window, Qt.WindowTransparentForInput, enabled)
        self._enabled = enabled
        if enabled:
            self._guard_timer.start()
        else:
            self._guard_timer.stop()
        self.changed.emit(enabled)
        return True

    def check_recovery(self):
        if self._enabled and (not self._tray_available() or not self._supported()):
            self.set_click_through(False)


def compact_chat_position(area, pet, size, gap=8):
    """Prefer above the pet; otherwise use an adjacent position, clamped to work area."""
    width, height = size.width(), size.height()
    x = pet.center().x() - width // 2
    y = pet.top() - height - gap
    if y < area.top():
        y = pet.top()
        x = pet.left() - width - gap
        if x < area.left():
            x = pet.right() + 1 + gap
    x = max(area.x(), min(x, area.x() + area.width() - width))
    y = max(area.y(), min(y, area.y() + area.height() - height))
    return QPoint(x, y)


class FixedPerch(QObject):
    """Keep an opted-in native sprite window on a screen's work-area floor."""
    def __init__(self, window, work_area):
        super().__init__(window)
        self._window = window
        self._work_area = work_area
        self.enabled = False
        self._timer = QTimer(self)
        self._timer.setInterval(500)
        self._timer.timeout.connect(self._tick)

    def set_enabled(self, enabled):
        self.enabled = bool(enabled)
        if self.enabled:
            self.pin()
            self._timer.start()
        else:
            self._timer.stop()

    def _tick(self):
        if self._window.isVisible():
            self.pin()

    def pin(self):
        if not self.enabled:
            return
        area = self._work_area()
        if area is None or area.isEmpty():
            return
        pos = bottom_right_position(area, self._window.size())
        if self._window.pos() != pos:
            self._window.move(pos)


class FullscreenAvoidance(QObject):
    """Hide only a window that this controller actually hid; never reveal Doro."""
    changed = Signal(bool)

    def __init__(self, window, detect, eligible):
        super().__init__(window)
        self._window = window
        self._detect = detect
        self._eligible = eligible
        self.enabled = False
        self.hidden_by_us = False
        self._timer = QTimer(self)
        self._timer.setInterval(750)
        self._timer.timeout.connect(self.tick)

    def set_enabled(self, enabled):
        self.enabled = bool(enabled)
        if self.enabled:
            self._timer.start()
            self.tick()
        else:
            self._timer.stop()
            self._restore()

    def _restore(self):
        if not self.hidden_by_us:
            return
        self.hidden_by_us = False
        if self._eligible():
            old = self._window.testAttribute(Qt.WA_ShowWithoutActivating)
            self._window.setAttribute(Qt.WA_ShowWithoutActivating, True)
            self._window.show()
            self._window.setAttribute(Qt.WA_ShowWithoutActivating, old)
        self.changed.emit(False)

    def tick(self):
        if not self.enabled:
            return
        if not self._eligible():
            # Another engine or explicit owner has taken over the sprite.
            if self.hidden_by_us:
                self.hidden_by_us = False
                self.changed.emit(False)
            return
        active = self._detect()
        if active and self._window.isVisible() and not self.hidden_by_us:
            self.hidden_by_us = True
            self._window.hide()
            self.changed.emit(True)
        elif not active:
            self._restore()
