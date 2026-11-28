"""R1-G1: one primary role plus up to two independent desktop companions.

Companions are real native idle windows, not additional main PetWidget
instances. Only the primary owns legacy global state. Explicit promotion
uses the existing full role-switch path.
"""
from dataclasses import dataclass
from time import monotonic

from PySide6.QtCore import QObject,QPoint,QRect,QSize,QTimer,Qt,Signal
from PySide6.QtGui import QPainter,QPixmap
from PySide6.QtWidgets import QApplication,QLabel,QMenu,QVBoxLayout,QWidget

from .companion_assets import CompanionError,installed_roles,load_idle
from .desktop_presence import set_flag_preserving_window
from .growth import GrowthError,summary
from .exploration import ExplorationError,snapshot

MAX_COMPANIONS = 2


@dataclass(frozen=True)
class GroupView:
    main: str
    area: QRect
    occupied: QRect
    visible: bool
    topmost: bool
    passthrough: bool
    minimal: bool


def companion_positions(area,sizes,occupied=()):
    """Bottom-up bounded layout, never knowingly place overlapping windows."""
    used = list(occupied)
    result = []
    for size in sizes:
        w,h = size.width(),size.height()
        chosen = None
        if w<=area.width() and h<=area.height():
            attempts = 0
            y = area.y()+area.height()-h
            while y>=area.y() and chosen is None and attempts<64:
                x = area.x()
                while x+w<=area.x()+area.width() and attempts<64:
                    attempts += 1
                    rect = QRect(x,y,w,h)
                    if not any(rect.intersects(r.adjusted(-6,-6,6,6)) for r in used):
                        chosen = rect
                        break
                    x += w+12
                y -= h+12
            if chosen is not None:
                used.append(chosen)
        result.append(chosen.topLeft() if chosen is not None else None)
    return result


class CompanionWindow(QWidget):
    activate_role = Signal(str)
    remove_role = Signal(str)

    def __init__(self,art,level_text):
        super().__init__(None,Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint)
        self.art = art
        self.role = art.role
        self.setWindowTitle("陪伴角色 · "+self.role)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground,True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating,True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._minimal = False
        self._last_index = None
        self._start = monotonic()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(2)
        self.name_label = QLabel(level_text)
        self.name_label.setTextFormat(Qt.TextFormat.PlainText)
        self.name_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.name_label.setStyleSheet("background:rgba(33,48,64,190);color:white;border-radius:7px;padding:3px;")
        self.name_label.setFixedHeight(24)
        self.name_label.setFixedWidth(max(88,art.width))
        layout.addWidget(self.name_label,0,Qt.AlignmentFlag.AlignHCenter)
        self.sprite = QLabel()
        self.sprite.setAlignment(Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignHCenter)
        self.sprite.setFixedSize(art.width,art.height)
        self.sprite.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents,True)
        layout.addWidget(self.sprite,0,Qt.AlignmentFlag.AlignHCenter)
        self.setToolTip("双击切换为主角色；右键管理。"+(" "+art.note if art.note else ""))
        self._size_window()
        self.draw(0)

    def _size_window(self):
        self.setFixedSize(max(88,self.art.width),
                          self.art.height+(0 if self._minimal else 26))

    def set_minimal(self,value):
        if self._minimal == bool(value):
            return
        self._minimal = bool(value)
        self.name_label.setVisible(not self._minimal)
        self._size_window()

    def draw(self,index):
        index %= len(self.art.frames)
        if index == self._last_index:
            return
        source = self.art.frames[index]
        painted = self.art.renderer.compose(source,self.art.outfit)
        picture = self.art.canvas.render(source,1,painted=painted)
        self.sprite.setPixmap(picture)
        self._last_index = index

    def advance(self,now):
        self.draw(int(max(0.,now-self._start)/self.art.refresh))

    def mouseDoubleClickEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton:
            self.activate_role.emit(self.role)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self,event):
        menu = QMenu(self)
        promote = menu.addAction("设为主角色（使用完整功能）")
        remove = menu.addAction("移出陪伴小队")
        selected = menu.exec(event.globalPos())
        if selected is promote:
            self.activate_role.emit(self.role)
        elif selected is remove:
            self.remove_role.emit(self.role)

    def closeEvent(self,event):
        self.remove_role.emit(self.role)
        event.accept()


class CompanionGroup(QObject):
    promote_requested = Signal(str)
    warning = Signal(str)
    changed = Signal()

    def __init__(self,owner,root,names,data,view):
        super().__init__(owner)
        self.root = root
        self._names,self._data,self._view = names,data,view
        self.windows = {}
        self._placement_key = None
        self._positions = {}
        self._last_status = None
        self._timer = QTimer(self)
        self._timer.setInterval(100)
        self._timer.timeout.connect(self.tick)

    def candidates(self):
        return [name for name in installed_roles(self.root,self._names(),self._view().main)
                if name not in self.windows]

    def _level_text(self,role):
        try:
            from time import time
            growth = summary(self._data(),role)
            info = snapshot(self._data(),role,int(time()))
            marker = " · 可领取" if info["ready"] else (" · 探索中" if info["active"] else "")
            return "{} · Lv.{}{}".format(role,growth["level"],marker)
        except (GrowthError,ExplorationError,OSError,TypeError,ValueError):
            return role

    def add(self,role):
        if role in self.windows or role not in self.candidates():
            raise CompanionError("角色未安装、已在小队或是当前主角色")
        if len(self.windows)>=MAX_COMPANIONS:
            raise CompanionError("最多同时添加两位陪伴角色")
        art = load_idle(self.root,role,self._data())
        window = CompanionWindow(art,self._level_text(role))
        window.activate_role.connect(self.promote_requested.emit)
        window.remove_role.connect(self.remove)
        self.windows[role] = window
        self._placement_key = None
        self._timer.start()
        self.tick()
        self.changed.emit()

    def remove(self,role):
        window = self.windows.pop(role,None)
        if window is None:
            return
        window.hide()
        window.deleteLater()
        self._placement_key = None
        if not self.windows:
            self._timer.stop()
            self._positions.clear()
        else:
            self.tick()
        self.changed.emit()

    def clear(self):
        self._timer.stop()
        for window in self.windows.values():
            window.hide()
            window.deleteLater()
        self.windows.clear()
        self._positions.clear()
        self._placement_key = None
        self.changed.emit()

    def rearrange(self):
        self._placement_key = None
        self.tick()

    def main_changed(self,old,new):
        # Preserve the ensemble by swapping the old primary into the vacated
        # companion slot; if asset loading fails, keep the new primary usable.
        promoted = new in self.windows
        if promoted:
            self.remove(new)
            if old != new:
                try:
                    self.add(old)
                except (CompanionError,OSError,RuntimeError,ValueError,TypeError) as exc:
                    self.warning.emit("原主角色未能加入小队："+str(exc))
        self.rearrange()

    def reload(self):
        # Save restoration can change wardrobe/mood/level for every role.
        names = tuple(self.windows)
        self.clear()
        for role in names:
            try:
                self.add(role)
            except (CompanionError,OSError,RuntimeError,ValueError,TypeError) as exc:
                self.warning.emit("陪伴角色恢复失败："+str(exc))

    def tick(self):
        if not self.windows:
            self._timer.stop()
            return
        state = self._view()
        now = monotonic()
        if not state.visible or state.area.isEmpty():
            for window in self.windows.values():
                window.hide()
            if self._timer.interval()!=500:
                self._timer.setInterval(500)
            return
        if self._timer.interval()!=100:
            self._timer.setInterval(100)
        # Keep layout stable while the primary roams. Reflow only for changes
        # to work area, role membership, minimal mode or explicit recall.
        for window in self.windows.values():
            window.set_minimal(state.minimal)
        key = (state.area.x(),state.area.y(),state.area.width(),state.area.height(),
               tuple((role,w.width(),w.height()) for role,w in self.windows.items()))
        if key != self._placement_key:
            positions = companion_positions(state.area,[w.size() for w in self.windows.values()],
                                            (state.occupied,))
            self._positions = dict(zip(self.windows,positions))
            self._placement_key = key
        refresh_status = self._last_status is None or now-self._last_status>=5
        if refresh_status:
            self._last_status = now
        for role,window in self.windows.items():
            pos = self._positions.get(role)
            if role == state.main or pos is None:
                window.hide()
                continue
            set_flag_preserving_window(window,Qt.WindowType.WindowStaysOnTopHint,state.topmost)
            set_flag_preserving_window(window,Qt.WindowType.WindowTransparentForInput,state.passthrough)
            if window.pos()!=pos:
                window.move(pos)
            if not window.isVisible():
                window.show()
            if refresh_status:
                text = self._level_text(role)
                if text != window.name_label.text():
                    window.name_label.setText(text)
            window.advance(now)
