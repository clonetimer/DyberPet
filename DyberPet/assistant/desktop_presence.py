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
