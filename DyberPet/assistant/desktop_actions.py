"""R1-F3: bounded desktop actions from a fixed native application catalogue.

No shell, arbitrary executable, association handler, URL, script or arguments
from the model. Resolution and process creation are separate approval stages.
A successfully submitted launch is not proof that a GUI window appeared.
"""
from __future__ import annotations

import hashlib
import os
import stat
import subprocess
import sys
from pathlib import Path

from .files import WorkspaceError

APP_NAMES = {"calculator": "计算器", "editor": "文本编辑器"}
MAX_TEXT_BYTES = 256 * 1024


def _win_directory(system):
    import ctypes as c
    from ctypes import wintypes as w
    kernel = c.WinDLL("kernel32", use_last_error=True)
    getter = kernel.GetSystemDirectoryW if system else kernel.GetWindowsDirectoryW
    getter.argtypes = (w.LPWSTR, w.UINT)
    getter.restype = w.UINT
    buffer = c.create_unicode_buffer(32768)
    count = getter(buffer, len(buffer))
    if not 0 < count < len(buffer):
        raise WorkspaceError("无法定位系统应用目录")
    return Path(buffer.value)


def _candidates(app_id):
    if app_id not in (*APP_NAMES, "workspace"):
        raise WorkspaceError("应用不在固定白名单中")
    if sys.platform == "win32":
        directory = _win_directory(app_id != "workspace")
        executable = {"calculator": "calc.exe", "editor": "notepad.exe",
                      "workspace": "explorer.exe"}[app_id]
        return (directory / executable,)
    if sys.platform.startswith("linux"):
        names = {
            "calculator": ("gnome-calculator", "kcalc", "galculator", "xcalc"),
            "editor": ("gedit", "mousepad", "kate", "xed", "leafpad"),
            "workspace": ("nautilus", "thunar", "dolphin", "pcmanfm"),
        }[app_id]
        return tuple(Path("/usr/bin") / name for name in names)
    return ()


def _reparse(info):
    return bool(getattr(info, "st_file_attributes", 0) & 0x400)


def _ordinary_path(path):
    # Reject linked/reparse-point components at approval and execution.
    for part in (path, *path.parents):
        info = part.lstat()
        if stat.S_ISLNK(info.st_mode) or _reparse(info):
            raise WorkspaceError("不允许符号链接或重解析点")
    return path.lstat()


def _fingerprint(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)


def _resolve(app_id):
    for path in _candidates(app_id):
        try:
            resolved = path.resolve(strict=True)
            info = _ordinary_path(resolved)
            if not stat.S_ISREG(info.st_mode):
                continue
            if sys.platform == "win32":
                # Only the OS-provided fixed system directory and filename.
                if resolved.parent != path.parent.resolve(strict=True) or resolved.suffix.lower() != ".exe":
                    continue
            else:
                if not resolved.is_relative_to(Path("/usr")) or not os.access(resolved, os.X_OK):
                    continue
                # Do not select user-writable executables or trusted-path parents.
                if any(p.stat().st_uid != 0 or p.stat().st_mode & 0o022
                       for p in (resolved,*resolved.parents)):
                    continue
            return str(resolved), _fingerprint(info)
        except (OSError, RuntimeError, WorkspaceError):
            continue
    raise WorkspaceError("本机未找到受支持的系统应用；请安装对应桌面应用后重试")


def available_apps():
    result = {}
    for app_id, label in APP_NAMES.items():
        try:
            path, _ = _resolve(app_id)
            result[app_id] = {"label": label, "path": path}
        except (OSError, RuntimeError, WorkspaceError):
            continue
    return result


def _workspace_identity(workspace):
    root = workspace.root
    info = _ordinary_path(root)
    if not stat.S_ISDIR(info.st_mode) or root.resolve(strict=True) != root:
        raise WorkspaceError("已授权工作区已变化")
    return (info.st_dev, info.st_ino)


def prepare_launch(app_id, workspace=None):
    path, identity = _resolve(app_id)
    ticket = {"app_id": app_id, "executable": path, "identity": identity}
    if app_id == "workspace":
        if workspace is None:
            raise WorkspaceError("缺少已授权工作区")
        ticket["directory"] = str(workspace.root)
        ticket["directory_identity"] = _workspace_identity(workspace)
    return ticket


def launch_approved(ticket, workspace=None):
    app_id = ticket["app_id"]
    path, identity = _resolve(app_id)
    if (path, identity) != (ticket["executable"], ticket["identity"]):
        raise WorkspaceError("系统应用在确认后发生变化，请重新批准")
    argv = [path]
    if app_id == "workspace":
        if (workspace is None or str(workspace.root) != ticket["directory"]
                or _workspace_identity(workspace) != ticket["directory_identity"]):
            raise WorkspaceError("已授权工作区发生变化，请重新批准")
        argv.append(ticket["directory"])
    # On Windows use a trusted cwd and do not permit arbitrary arguments.
    # On POSIX launch a separate session; the pet never owns or kills user apps.
    kwargs = {"shell": False, "cwd": str(Path(path).parent),
              "stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL,
              "stderr": subprocess.DEVNULL, "close_fds": True}
    if sys.platform.startswith("linux"):
        kwargs["start_new_session"] = True
    process = subprocess.Popen(argv, **kwargs)
    return {"app_id": app_id, "executable": path, "pid": process.pid,
            "launch_submitted": True}


def read_local_text(workspace, name):
    """Bounded, no-link UTF-8 snapshot; no external opener or model transmission."""
    name = workspace.validate_name(name)
    if not name.isprintable():
        raise WorkspaceError("文件名含不可见字符")
    root_id = _workspace_identity(workspace)
    path = workspace.root / name
    before = _ordinary_path(path)
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
        raise WorkspaceError("只允许工作区内普通单链接文本文件")
    if before.st_size > MAX_TEXT_BYTES:
        raise WorkspaceError("文件超过 256 KiB")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(str(path), flags)
    with os.fdopen(descriptor, "rb") as stream:
        opened = os.fstat(stream.fileno())
        if _fingerprint(opened) != _fingerprint(before) or not stat.S_ISREG(opened.st_mode):
            raise WorkspaceError("文件在读取前发生变化")
        content = stream.read(MAX_TEXT_BYTES + 1)
        after = os.fstat(stream.fileno())
        if (_fingerprint(opened) != _fingerprint(after) or len(content) > MAX_TEXT_BYTES
                or _fingerprint(_ordinary_path(path)) != _fingerprint(after)
                or _workspace_identity(workspace) != root_id):
            raise WorkspaceError("文件在读取期间发生变化")
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise WorkspaceError("仅支持 UTF-8 文本文件") from exc
    if "\0" in text:
        raise WorkspaceError("不支持二进制文件")
    return {"name": name, "path": str(path), "content": text,
            "sha256": hashlib.sha256(content).hexdigest(), "identity": _fingerprint(after)}
