"""R1-B3: presentation policy; no application content or user input collection."""

# Explicit user timers remain visible (but silent) in manual quiet mode.
_TIMER_NOTES = frozenset(("start_tomato", "end_tomato", "cancel_tomato",
                         "start_focus", "end_focus", "cancel_focus", "remind",
                         "reminder"))


def show_toast(note_type, quiet=False, fullscreen=False):
    if fullscreen:
        return False
    return not quiet or note_type == "system" or note_type in _TIMER_NOTES


def show_bubble(data, quiet=False, fullscreen=False):
    # Countdown and feed-request bubbles have game semantics; do not drop
    # their creation simply because a presentation mode is enabled.
    if data.get("countdown") or data.get("bubble_type") == "feed_required":
        return True
    return not (quiet or fullscreen)


def covers_monitor(window_rect, monitor_rect, tolerance=2):
    """Screen and window rectangles in the SAME native coordinate system."""
    if len(window_rect) != 4 or len(monitor_rect) != 4:
        return False
    if monitor_rect[2] <= monitor_rect[0] or monitor_rect[3] <= monitor_rect[1]:
        return False
    return all(abs(a-b) <= tolerance for a, b in zip(window_rect, monitor_rect))


def windows_fullscreen_on_monitor(pet_hwnd):
    """Conservative Win32 foreground check. No titles, screenshots or history.

    Only the current external foreground window on the pet's native monitor
    is inspected. Framed maximized apps and the desktop shell are excluded.
    """
    import sys
    if sys.platform != "win32" or not pet_hwnd:
        return False
    import ctypes as c
    from ctypes import wintypes as w

    class MonitorInfo(c.Structure):
        _fields_ = [("cbSize", w.DWORD), ("rcMonitor", w.RECT),
                    ("rcWork", w.RECT), ("dwFlags", w.DWORD)]

    try:
        user = c.WinDLL("user32", use_last_error=True)
        user.GetForegroundWindow.restype = w.HWND
        user.GetShellWindow.restype = w.HWND
        user.GetWindowThreadProcessId.argtypes = (w.HWND, c.POINTER(w.DWORD))
        user.GetWindowThreadProcessId.restype = w.DWORD
        user.IsWindowVisible.argtypes = (w.HWND,)
        user.IsWindowVisible.restype = w.BOOL
        user.IsIconic.argtypes = (w.HWND,)
        user.IsIconic.restype = w.BOOL
        user.GetWindowLongW.argtypes = (w.HWND, c.c_int)
        user.GetWindowLongW.restype = w.LONG
        user.GetWindowRect.argtypes = (w.HWND, c.POINTER(w.RECT))
        user.GetWindowRect.restype = w.BOOL
        user.MonitorFromWindow.argtypes = (w.HWND, w.DWORD)
        user.MonitorFromWindow.restype = w.HMONITOR
        user.GetMonitorInfoW.argtypes = (w.HMONITOR, c.POINTER(MonitorInfo))
        user.GetMonitorInfoW.restype = w.BOOL

        hwnd = user.GetForegroundWindow()
        if not hwnd or hwnd == user.GetShellWindow() or not user.IsWindowVisible(hwnd) or user.IsIconic(hwnd):
            return False
        import os
        pid = w.DWORD()
        if not user.GetWindowThreadProcessId(hwnd, c.byref(pid)) or pid.value == os.getpid():
            return False
        if (user.GetWindowLongW(hwnd, -16) & 0x00C00000) == 0x00C00000:
            return False  # WS_CAPTION: ordinary framed maximized window
        monitor = user.MonitorFromWindow(hwnd, 0)
        pet_monitor = user.MonitorFromWindow(w.HWND(int(pet_hwnd)), 2)
        if not monitor or monitor != pet_monitor:
            return False
        info = MonitorInfo()
        info.cbSize = c.sizeof(info)
        rect = w.RECT()
        if not user.GetMonitorInfoW(monitor, c.byref(info)) or not user.GetWindowRect(hwnd, c.byref(rect)):
            return False
        def coords(r):
            return r.left, r.top, r.right, r.bottom
        return covers_monitor(coords(rect), coords(info.rcMonitor))
    except (OSError, ValueError, AttributeError, TypeError):
        return False
