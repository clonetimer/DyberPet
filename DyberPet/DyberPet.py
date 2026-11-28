import sys
from sys import platform
import time
import math
import types
import random
import inspect
import webbrowser
from typing import List
from pathlib import Path
import pynput.mouse as mouse

from PySide6.QtWidgets import *
from PySide6.QtCore import Qt, QTimer, QObject, QPoint, QEvent, QElapsedTimer
from PySide6.QtCore import QObject, QThread, Signal, QRectF, QRect, QSize, QPropertyAnimation, QAbstractAnimation
from PySide6.QtGui import QImage, QPixmap, QIcon, QCursor, QPainter, QFont, QFontMetrics, QAction, QBrush, QPen, QColor, QFontDatabase, QPainterPath, QRegion, QIntValidator, QDoubleValidator

from qfluentwidgets import CaptionLabel, setFont, Action #,RoundMenu
from qfluentwidgets import FluentIcon as FIF
from DyberPet.custom_widgets import SystemTray
from .custom_roundmenu import RoundMenu

from DyberPet.conf import *
from DyberPet.utils import *
from DyberPet.modules import *
from DyberPet.Accessory import MouseMoveManager
from DyberPet.custom_widgets import RoundBarBase, LevelBadge
from DyberPet.bubbleManager import BubbleManager
from DyberPet.assistant.character_motion import style_for, GROUND
from DyberPet.assistant.speech_sync import available_talk_action
from DyberPet.assistant.interaction_sync import available_interaction_action
from DyberPet.assistant.preferences import load as load_assistant_preferences
from DyberPet.assistant.desktop_presence import (
    DesktopPresence, FixedPerch, FullscreenAvoidance, bottom_right_position,
    compact_chat_position, set_flag_preserving_window,
)

from DyberPet.assistant.presentation_policy import windows_fullscreen_on_monitor
from DyberPet.assistant.growth import FocusGrowthTracker, GrowthError, record_completion
from DyberPet.assistant.autonomy import PERSONALITIES, decide
from DyberPet.assistant.autonomy_state import PersistentMood
from DyberPet.assistant.exploration import ExplorationError, snapshot as exploration_snapshot
from DyberPet.assistant.companion_group import CompanionGroup, GroupView, MAX_COMPANIONS
from DyberPet.assistant.companion_assets import CompanionError

# initialize settings
import DyberPet.settings as settings
settings.init()

basedir = settings.BASEDIR
configdir = settings.CONFIGDIR


# version
dyberpet_version = settings.VERSION
vf = open(os.path.join(configdir,'data/version'), 'w')
vf.write(dyberpet_version)
vf.close()

# some UI size parameters
status_margin = int(3)
statbar_h = int(20)
icons_wh = 20

# system config
sys_hp_tiers = settings.HP_TIERS 
sys_hp_interval = settings.HP_INTERVAL
sys_lvl_bar = settings.LVL_BAR
sys_pp_heart = settings.PP_HEART
sys_pp_item = settings.PP_ITEM
sys_pp_audio = settings.PP_AUDIO


# Pet HP progress bar
class DP_HpBar(QProgressBar):
    hptier_changed = Signal(int, str, name='hptier_changed')
    hp_updated = Signal(int, name='hp_updated')

    def __init__(self, *args, **kwargs):

        super(DP_HpBar, self).__init__(*args, **kwargs)

        self.setFormat('0/100')
        self.setValue(0)
        self.setAlignment(Qt.AlignCenter)
        self.hp_tiers = sys_hp_tiers #[0,50,80,100]

        self.hp_max = 100
        self.interval = 1
        self.hp_inner = 0
        self.hp_perct = 0

        # Custom colors and sizes
        self.bar_color = QColor("#FAC486")  # Fill color
        self.border_color = QColor(0, 0, 0) # Border color
        self.border_width = 1               # Border width in pixels
    
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        # Full widget rect minus border width to avoid overlap
        full_rect = QRectF(self.border_width / 2.0, self.border_width / 2.0,
                           self.width() - self.border_width, self.height() - self.border_width)
        radius = (self.height() - self.border_width) / 2.0

        # Draw the background rounded rectangle
        painter.setBrush(QBrush(QColor(240, 240, 240)))  # Light gray background
        painter.setPen(QPen(self.border_color, self.border_width))
        painter.drawRoundedRect(full_rect, radius, radius)

        # Create a clipping path for the filled progress that is inset by the border width
        clip_path = QPainterPath()
        inner_rect = full_rect.adjusted(self.border_width, self.border_width, -self.border_width, -self.border_width)
        clip_path.addRoundedRect(inner_rect, radius - self.border_width, radius - self.border_width)
        painter.setClipPath(clip_path)

        # Calculate progress rect and draw it within the clipping region
        progress_width = (self.width() - 2 * self.border_width) * self.value() / self.maximum()
        progress_rect = QRectF(self.border_width, self.border_width,
                               progress_width, self.height() - 2 * self.border_width)

        painter.setBrush(QBrush(self.bar_color))
        painter.setPen(Qt.NoPen)
        painter.drawRect(progress_rect)
        
        # Text drawing
        painter.setClipping(False)  # Disable clipping to draw text over entire bar
        text = self.format()  # Use the format string directly
        painter.setPen(QColor(0, 0, 0))  # Set text color
        font = QFont("Segoe UI", 9, QFont.Normal)
        painter.setFont(font)
        #painter.drawText(full_rect, Qt.AlignCenter, text)
        font_metrics = QFontMetrics(font)
        text_height = font_metrics.height()
        # Draw text in the calculated position
        painter.drawText(full_rect.adjusted(0, -font_metrics.descent()//2, 0, 0), Qt.AlignCenter, text)

    def init_HP(self, change_value, interval_time):
        self.hp_max = int(100*interval_time)
        self.interval = interval_time
        if change_value == -1:
            self.hp_inner = self.hp_max
            settings.pet_data.change_hp(self.hp_inner)
        else:
            self.hp_inner = change_value
        self.hp_perct = math.ceil(round(self.hp_inner/self.interval, 1))
        self.setFormat('%i/100'%self.hp_perct)
        self.setValue(self.hp_perct)
        self._onTierChanged()
        self.hp_updated.emit(self.hp_perct)

    def updateValue(self, change_value, from_mod):

        before_value = self.value()

        if from_mod == 'Scheduler':
            if settings.HP_stop:
                return
            new_hp_inner = max(self.hp_inner + change_value, 0)

        else:

            if change_value > 0:
                new_hp_inner = min(self.hp_inner + change_value*self.interval, self.hp_max)

            elif change_value < 0:
                new_hp_inner = max(self.hp_inner + change_value*self.interval, 0)

            else:
                return 0


        if new_hp_inner == self.hp_inner:
            return 0
        else:
            self.hp_inner = new_hp_inner

        new_hp_perct = math.ceil(round(self.hp_inner/self.interval, 1))
            
        if new_hp_perct == self.hp_perct:
            settings.pet_data.change_hp(self.hp_inner)
            return 0
        else:
            self.hp_perct = new_hp_perct
            self.setFormat('%i/100'%self.hp_perct)
            self.setValue(self.hp_perct)
        
        after_value = self.value()

        hp_tier = sum([int(after_value>i) for i in self.hp_tiers])

        #告知动画模块、通知模块
        if hp_tier > settings.pet_data.hp_tier:
            self.hptier_changed.emit(hp_tier,'up')
            settings.pet_data.change_hp(self.hp_inner, hp_tier)
            self._onTierChanged()

        elif hp_tier < settings.pet_data.hp_tier:
            self.hptier_changed.emit(hp_tier,'down')
            settings.pet_data.change_hp(self.hp_inner, hp_tier)
            self._onTierChanged()
            
        else:
            settings.pet_data.change_hp(self.hp_inner) #.hp = current_value

        self.hp_updated.emit(self.hp_perct)
        return int(after_value - before_value)

    def _onTierChanged(self):
        colors = ["#f8595f", "#f8595f", "#FAC486", "#abf1b7"]
        self.bar_color = QColor(colors[settings.pet_data.hp_tier])  # Fill color
        self.update()
        



# Favorability Progress Bar
class DP_FvBar(QProgressBar):
    fvlvl_changed = Signal(int, name='fvlvl_changed')
    fv_updated = Signal(int, int, name='fv_updated')

    def __init__(self, *args, **kwargs):

        super(DP_FvBar, self).__init__(*args, **kwargs)

        # Custom colors and sizes
        self.bar_color = QColor("#F4665C")  # Fill color
        self.border_color = QColor(0, 0, 0) # Border color
        self.border_width = 1               # Border width in pixels

        self.fvlvl = 0
        self.lvl_bar = sys_lvl_bar #[20, 120, 300, 600, 1200]
        self.points_to_lvlup = self.lvl_bar[self.fvlvl]
        self.setMinimum(0)
        self.setMaximum(self.points_to_lvlup)
        self.setFormat('lv%s: 0/%s'%(int(self.fvlvl), self.points_to_lvlup))
        self.setValue(0)
        self.setAlignment(Qt.AlignCenter)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        # Full widget rect minus border width to avoid overlap
        full_rect = QRectF(self.border_width / 2.0, self.border_width / 2.0,
                           self.width() - self.border_width, self.height() - self.border_width)
        radius = (self.height() - self.border_width) / 2.0

        # Draw the background rounded rectangle
        painter.setBrush(QBrush(QColor(240, 240, 240)))  # Light gray background
        painter.setPen(QPen(self.border_color, self.border_width))
        painter.drawRoundedRect(full_rect, radius, radius)

        # Create a clipping path for the filled progress that is inset by the border width
        clip_path = QPainterPath()
        inner_rect = full_rect.adjusted(self.border_width, self.border_width, -self.border_width, -self.border_width)
        clip_path.addRoundedRect(inner_rect, radius - self.border_width, radius - self.border_width)
        painter.setClipPath(clip_path)

        # Calculate progress rect and draw it within the clipping region
        progress_width = (self.width() - 2 * self.border_width) * self.value() / self.maximum()
        progress_rect = QRectF(self.border_width, self.border_width,
                               progress_width, self.height() - 2 * self.border_width)

        painter.setBrush(QBrush(self.bar_color))
        painter.setPen(Qt.NoPen)
        painter.drawRect(progress_rect)
        
        # Text drawing
        painter.setClipping(False)  # Disable clipping to draw text over entire bar
        text = self.format()  # Use the format string directly
        painter.setPen(QColor(0, 0, 0))  # Set text color
        font = QFont("Segoe UI", 9, QFont.Normal)
        painter.setFont(font)
        #painter.drawText(full_rect, Qt.AlignCenter, text)
        font_metrics = QFontMetrics(font)
        text_height = font_metrics.height()
        # Draw text in the calculated position
        painter.drawText(full_rect.adjusted(0, -font_metrics.descent()//2, 0, 0), Qt.AlignCenter, text)

    def init_FV(self, fv_value, fv_lvl):
        self.fvlvl = fv_lvl
        self.points_to_lvlup = self.lvl_bar[self.fvlvl]
        self.setMinimum(0)
        self.setMaximum(self.points_to_lvlup)
        self.setFormat('lv%s: %i/%s'%(int(self.fvlvl), fv_value, self.points_to_lvlup))
        self.setValue(fv_value)
        self.fv_updated.emit(self.value(), self.fvlvl)

    def updateValue(self, change_value, from_mod):

        before_value = self.value()

        if from_mod == 'Scheduler':
            if settings.pet_data.hp_tier > 1:
                prev_value = self.value()
                current_value = self.value() + change_value #, self.maximum())
            elif settings.pet_data.hp_tier == 0 and not settings.FV_stop:
                prev_value = self.value()
                current_value = self.value() - 1
            else:
                return 0

        elif change_value != 0:
            prev_value = self.value()
            current_value = self.value() + change_value

        else:
            return 0


        if current_value < self.maximum():
            self.setValue(current_value)

            current_value = self.value()
            if current_value == prev_value:
                return 0
            else:
                self.setFormat('lv%s: %s/%s'%(int(self.fvlvl), int(current_value), int(self.maximum())))
                settings.pet_data.change_fv(current_value)
            after_value = self.value()

            self.fv_updated.emit(self.value(), self.fvlvl)
            return int(after_value - before_value)

        else: #好感度升级
            addedValue = self._level_up(current_value, prev_value)
            self.fv_updated.emit(self.value(), self.fvlvl)
            return addedValue

    def _level_up(self, newValue, oldValue, added=0):
        if self.fvlvl == (len(self.lvl_bar)-1):
            current_value = self.maximum()
            if current_value == oldValue:
                return 0
            self.setFormat('lv%s: %s/%s'%(int(self.fvlvl),int(current_value),self.points_to_lvlup))
            self.setValue(current_value)
            settings.pet_data.change_fv(current_value, self.fvlvl)
            #告知动画模块、通知模块
            self.fvlvl_changed.emit(-1)
            return current_value - oldValue + added

        else:
            #after_value = newValue
            added_tmp = self.maximum() - oldValue
            newValue -= self.maximum()
            self.fvlvl += 1
            self.points_to_lvlup = self.lvl_bar[self.fvlvl]
            self.setMinimum(0)
            self.setMaximum(self.points_to_lvlup)
            self.setFormat('lv%s: %s/%s'%(int(self.fvlvl),int(newValue),self.points_to_lvlup))
            self.setValue(newValue)
            settings.pet_data.change_fv(newValue, self.fvlvl)
            #告知动画模块、通知模块
            self.fvlvl_changed.emit(self.fvlvl)

            if newValue < self.maximum():
                return newValue + added_tmp + added
            else:
                return self._level_up(newValue, 0, added_tmp)




# Pet Object
class PetWidget(QWidget):
    setup_notification = Signal(str, str, name='setup_notification')
    setup_bubbleText = Signal(dict, int, int, name="setup_bubbleText")
    close_bubble = Signal(str, name="close_bubble")
    desktop_presentation_changed = Signal(bool, bool, name="desktop_presentation_changed")
    addItem_toInven = Signal(int, list, name='addItem_toInven')
    fvlvl_changed_main_note = Signal(int, name='fvlvl_changed_main_note')
    fvlvl_changed_main_inve = Signal(int, name='fvlvl_changed_main_inve')
    hptier_changed_main_note = Signal(int, str, name='hptier_changed_main_note')

    setup_acc = Signal(dict, int, int, name='setup_acc')
    change_note = Signal(name='change_note')
    close_all_accs = Signal(name='close_all_accs')

    move_sig = Signal(int, int, name='move_sig')
    #acc_withdrawed = Signal(str, name='acc_withdrawed')
    send_positions = Signal(list, list, name='send_positions')

    lang_changed = Signal(name='lang_changed')
    show_controlPanel = Signal(name='show_controlPanel')

    show_dashboard = Signal(name='show_dashboard')
    hp_updated = Signal(int, name='hp_updated')
    fv_updated = Signal(int, int, name='fv_updated')

    compensate_rewards = Signal(name="compensate_rewards")
    refresh_bag = Signal(name="refresh_bag")
    addCoins = Signal(int, name='addCoins')
    autofeed = Signal(name='autofeed')

    stopAllThread = Signal(name='stopAllThread')

    taskUI_Timer_update = Signal(name="taskUI_Timer_update")
    taskUI_task_end = Signal(name="taskUI_task_end")
    single_pomo_done = Signal(name="single_pomo_done")
    # Status provenance for Doro; original completion signals remain intact.
    task_phase_changed = Signal(str, name="task_phase_changed")
    growth_feedback = Signal(str)
    show_growth = Signal()
    show_exploration = Signal()

    refresh_acts = Signal(name='refresh_acts')

    def __init__(self, parent=None, curr_pet_name=None, pets=(), screens=[]):
        """
        宠物组件
        :param parent: 父窗口
        :param curr_pet_name: 当前宠物名称
        :param pets: 全部宠物列表
        """
        super(PetWidget, self).__init__(parent) #, flags=Qt.WindowFlags())
        self.pets = settings.pets
        self._doro_live2d_active = False
        self._growth_tracker = FocusGrowthTracker()
        self._local_mood = PersistentMood(lambda: settings.task_data)
        self._mood_status_action = None
        self._mood_toggle_action = None
        self._mood_personality_action = None
        self._mood_proactive_action = None
        self._mood_warmth_action = None
        self._autonomy_timer = QTimer(self)
        self._autonomy_timer.setInterval(5000)
        self._autonomy_timer.timeout.connect(self._refresh_autonomy)
        if curr_pet_name is None:
            self.curr_pet_name = settings.default_pet
        else:
            self.curr_pet_name = curr_pet_name
        #self.pet_conf = PetConfig()

        self.image = None
        self.tray = None
        # Presence is session-only; users must never restart into a locked-out pet.
        self._desktop_presence = DesktopPresence(
            self, self._presence_tray_available,
            lambda: QApplication.platformName().lower() in ("windows", "xcb"))
        self._desktop_presence.changed.connect(self._sync_presence_action)
        self._click_through_action = None
        self._perch_action = None
        self._perch_screen_name = None
        self._perch = FixedPerch(self, self._perch_work_area)
        self._minimal_desktop = False
        self._quiet_desktop = False
        self._minimal_action = None
        self._quiet_action = None
        self._fullscreen_action = None
        self._fullscreen = FullscreenAvoidance(
            self, self._detect_fullscreen, self._native_sprite_eligible)
        self._fullscreen.changed.connect(self._emit_presentation)
        self._companion_group = CompanionGroup(
            self, Path(basedir)/"res"/"role", self._companion_names,
            self._companion_data, self._companion_view)
        self._companion_group.promote_requested.connect(self._promote_companion)
        self._companion_group.warning.connect(self._companion_warning)
        self._room_dialog = None
        self._companion_group.changed.connect(self._close_companion_room)

        # 鼠标拖拽初始属性
        self.is_follow_mouse = False
        self.mouse_moving = False
        self.mouse_drag_pos = self.pos()
        self._drag_press_global = None
        self.mouse_pos = [0, 0]

        # Record too frequent mouse clicking
        self.click_timer = QElapsedTimer()
        self.click_interval = 1000  # Max interval in ms to consider consecutive clicks
        self.click_count = 0

        # Screen info
        settings.screens = screens #[i.geometry() for i in screens]
        self.current_screen = settings.screens[0].availableGeometry() #geometry()
        settings.current_screen = settings.screens[0]
        #self.screen_geo = QDesktopWidget().availableGeometry() #screenGeometry()
        self.screen_width = self.current_screen.width() #self.screen_geo.width()
        self.screen_height = self.current_screen.height() #self.screen_geo.height()

        self._init_ui()
        self._init_widget()
        self.init_conf(self.curr_pet_name) # if curr_pet_name else self.pets[0])

        #self._set_menu(pets)
        #self._set_tray()
        self.show()

        self._setup_ui()
        self._motion_timer = QTimer(self)
        self._motion_timer.setInterval(80)
        self._motion_timer.timeout.connect(self._hover_motion_tick)
        self._motion_elapsed = QElapsedTimer()
        self._hover_offset = 0
        try:
            self._motion_enabled = load_assistant_preferences()["motion_enabled"]
        except (OSError, ValueError, KeyError):
            self._motion_enabled = True
        self._configure_character_motion()

        # 开始动画模块和交互模块
        self.threads = {}
        self.workers = {}
        self.runAnimation()
        self.runInteraction()
        self.runScheduler()
        

        # 初始化重复提醒任务 - feature deleted
        #self.remind_window.initial_task()

        # 启动完毕10s后检查好感度等级奖励补偿
        self.compensate_timer = None
        self._setup_compensate()

    def _setup_compensate(self):
        self._stop_compensate()
        self.compensate_timer = QTimer(singleShot=True, timeout=self._compensate_rewards)
        self.compensate_timer.start(10000)

    def _stop_compensate(self):
        if self.compensate_timer:
            self.compensate_timer.stop()

    def moveEvent(self, event):
        self.move_sig.emit(self.pos().x()+self.width()//2, self.pos().y()+self.height())
        self._position_compact_assistant()

    def enterEvent(self, event):
        # Change the cursor when it enters the window
        self.setCursor(self.cursor_default)
        super().enterEvent(event)

    def leaveEvent(self, event):
        # Restore the original cursor when it leaves the window
        self.setCursor(self.cursor_user)
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        """
        鼠标点击事件
        :param event: 事件
        :return:
        """
        
        if event.button() == Qt.RightButton:
            # 打开右键菜单
            if settings.draging:
                return
            #self.setContextMenuPolicy(Qt.CustomContextMenu)
            #self.customContextMenuRequested.connect(self._show_Staus_menu)
            self._show_Staus_menu()
            
        if event.button() == Qt.LeftButton:
            # A press or 1px jitter is petting, not a native drag. Defer
            # all image/physics changes until the user's real mouse movement.
            self.is_follow_mouse = True
            self.mouse_moving = False
            self._drag_press_global = event.globalPos()
            self.mouse_drag_pos = event.globalPos() - self.pos()

            # Record click
            if self.click_timer.isValid() and self.click_timer.elapsed() <= self.click_interval:
                self.click_count += 1
            else:
                self.click_count = 1
                self.click_timer.restart()
                
            event.accept()
            #self.setCursor(QCursor(Qt.ArrowCursor))
            self.setCursor(self.cursor_clicked)

    def mouseMoveEvent(self, event):
        """
        鼠标移动事件, 左键且绑定跟随, 移动窗体
        :param event:
        :return:
        """
        
        if self._perch.enabled:
            # Retain clicks/petting without starting a native drag.
            event.accept()
            return
        if not self.is_follow_mouse or not (event.buttons() & Qt.LeftButton):
            return
        if not self.mouse_moving:
            from tools.pet_pointer_gestures import deliberate_drag
            start = getattr(self, "_drag_press_global", None)
            if start is None or not deliberate_drag(
                    start.x(), start.y(),
                    event.globalPos().x(), event.globalPos().y(),
                    QApplication.startDragDistance()):
                event.accept()
                return
            self.mouse_moving = True
            if settings.set_fall:
                settings.onfloor = 0
            settings.draging = 1
            self.workers['Animation'].pause()
            self.workers['Interaction'].start_interact('mousedrag')

        if self.mouse_moving:
            self.move(event.globalPos() - self.mouse_drag_pos)
            self.setCursor(self.cursor_dragged)

            if settings.mouseposx3 == 0:
                
                settings.mouseposx1=QCursor.pos().x()
                settings.mouseposx2=settings.mouseposx1
                settings.mouseposx3=settings.mouseposx2
                settings.mouseposx4=settings.mouseposx3

                settings.mouseposy1=QCursor.pos().y()
                settings.mouseposy2=settings.mouseposy1
                settings.mouseposy3=settings.mouseposy2
                settings.mouseposy4=settings.mouseposy3
            else:
                #mouseposx5=mouseposx4
                settings.mouseposx4=settings.mouseposx3
                settings.mouseposx3=settings.mouseposx2
                settings.mouseposx2=settings.mouseposx1
                settings.mouseposx1=QCursor.pos().x()
                #mouseposy5=mouseposy4
                settings.mouseposy4=settings.mouseposy3
                settings.mouseposy3=settings.mouseposy2
                settings.mouseposy2=settings.mouseposy1
                settings.mouseposy1=QCursor.pos().y()

            event.accept()
            #print(self.pos().x(), self.pos().y())

    def mouseReleaseEvent(self, event):
        """
        松开鼠标操作
        :param event:
        :return:
        """
        if event.button()==Qt.LeftButton:

            self.is_follow_mouse = False
            #self.setCursor(QCursor(Qt.ArrowCursor))
            self.setCursor(self.cursor_default)

            #print(self.mouse_moving, settings.onfloor)
            if settings.onfloor == 1 and not self.mouse_moving:
                self.patpat()

            else:

                anim_area = QRect(self.pos() + QPoint(self.width()//2-self.label.width()//2, 
                                                      self.height()-self.label.height()), 
                                  QSize(self.label.width(), self.label.height()))
                intersected = self.current_screen.intersected(anim_area)
                area = intersected.width() * intersected.height() / self.label.width() / self.label.height()
                if area > 0.5:
                    pass
                else:
                    for screen in settings.screens:
                        if screen.geometry() == self.current_screen:
                            continue
                        intersected = screen.geometry().intersected(anim_area)
                        area_tmp = intersected.width() * intersected.height() / self.label.width() / self.label.height()
                        if area_tmp > 0.5:
                            self.switch_screen(screen)
                    

                if settings.set_fall:
                    settings.onfloor=0
                    settings.draging=0
                    settings.prefall=1

                    settings.dragspeedx=(settings.mouseposx1-settings.mouseposx3)/2*settings.fixdragspeedx
                    settings.dragspeedy=(settings.mouseposy1-settings.mouseposy3)/2*settings.fixdragspeedy
                    settings.mouseposx1=settings.mouseposx3=0
                    settings.mouseposy1=settings.mouseposy3=0

                    if settings.dragspeedx > 0:
                        settings.fall_right = True
                    else:
                        settings.fall_right = False

                else:
                    settings.draging=0
                    self._move_customized(0,0)
                    settings.current_img = self.pet_conf.default.images[0]
                    self.set_img()
                    self.workers['Animation'].resume()
            self.mouse_moving = False
            self._drag_press_global = None


    def _init_widget(self) -> None:
        """
        初始化窗体, 无边框半透明窗口
        :return:
        """
        if settings.on_top_hint:
            if platform == 'win32':
                self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.SubWindow | Qt.NoDropShadowWindowHint)
            else:
                # SubWindow not work in MacOS
                self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.NoDropShadowWindowHint)
        else:
            if platform == 'win32':
                self.setWindowFlags(Qt.FramelessWindowHint | Qt.SubWindow | Qt.NoDropShadowWindowHint)
            else:
                # SubWindow not work in MacOS
                self.setWindowFlags(Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)

        self.setAutoFillBackground(False)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.repaint()
        # 是否跟随鼠标
        self.is_follow_mouse = False
        self.mouse_drag_pos = self.pos()

    def ontop_update(self):
        # Changing only the top-most flag preserves input transparency and
        # must not reveal a deliberately hidden window (e.g. alternate engine).
        set_flag_preserving_window(self, Qt.WindowStaysOnTopHint,
                                   bool(settings.on_top_hint))
        self.setAutoFillBackground(False)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        if getattr(self,"_companion_group",None) is not None:
            self._companion_group.tick()

    def _presence_tray_available(self):
        return bool(self.tray is not None and self.tray.isVisible()
                    and QSystemTrayIcon.isSystemTrayAvailable())

    def _sync_presence_action(self, enabled):
        if self._click_through_action is not None:
            self._click_through_action.setChecked(enabled)
            # RoundMenu uses a plain list delegate, so make the state visible
            # even on themes that do not draw QAction check marks.
            self._click_through_action.setText(
                self.tr("关闭鼠标穿透（恢复互动）") if enabled
                else self.tr("开启鼠标穿透（托盘恢复）"))
        if getattr(self,"_companion_group",None) is not None:
            self._companion_group.tick()

    def _toggle_desktop_click_through(self, checked):
        if checked and (self.is_follow_mouse or settings.draging):
            self._sync_presence_action(self._desktop_presence.enabled)
            return
        accepted = self._desktop_presence.set_click_through(checked)
        self._sync_presence_action(self._desktop_presence.enabled)
        if checked and not accepted:
            QMessageBox.information(
                self, self.tr("桌面陪伴"),
                self.tr("鼠标穿透需要 Windows/X11 和可用的系统托盘，以便恢复互动。"))

    def _presence_tray_activated(self, reason):
        if reason == QSystemTrayIcon.DoubleClick:
            if self._desktop_presence.enabled:
                self._desktop_presence.set_click_through(False)
            if self._fullscreen.hidden_by_us:
                self._fullscreen.set_enabled(False)
                self._sync_presentation_actions()

    def _return_to_desktop_corner(self):
        """One-shot recall, or re-pin the current fixed perch."""
        if self.is_follow_mouse or settings.draging:
            return
        if self._perch.enabled:
            self._perch.pin()
            return
        screen = (QApplication.screenAt(self.frameGeometry().center())
                  or self.screen() or QApplication.primaryScreen())
        if screen is None:
            return
        area = screen.availableGeometry()
        if area.isEmpty():
            return
        self.current_screen = area
        settings.current_screen = screen
        self.screen_geo = area
        self.screen_width, self.screen_height = area.width(), area.height()
        self.floor_pos = area.y() + area.height() - self.height()
        self.move(bottom_right_position(area, self.size()))

    def _perch_work_area(self):
        # Look up a live QScreen on every infrequent pin; a removed screen
        # may have invalidated its previous QScreen wrapper.
        screen = next((s for s in QApplication.screens()
                       if s.name() == self._perch_screen_name), None)
        if screen is None:
            screen = QApplication.primaryScreen()
        if screen is None:
            return None
        area = screen.availableGeometry()
        self.current_screen = area
        settings.current_screen = screen
        self.screen_geo = area
        self.screen_width, self.screen_height = area.width(), area.height()
        self.floor_pos = area.y() + area.height() - self.height()
        return area

    def _sync_perch_action(self):
        if self._perch_action is not None:
            self._perch_action.setText(
                self.tr("退出固定栖息") if self._perch.enabled
                else self.tr("固定栖息于屏幕右下角"))

    def _toggle_perch(self):
        if self.is_follow_mouse or settings.draging:
            return
        enabled = not self._perch.enabled
        if enabled:
            screen = (QApplication.screenAt(self.frameGeometry().center())
                      or self.screen() or QApplication.primaryScreen())
            if screen is None:
                return
            self._perch_screen_name = screen.name()
            # Stop a pending fall without replacing the native frame workers.
            settings.onfloor = 1
            settings.prefall = 0
            settings.dragspeedx = settings.dragspeedy = 0
        self._perch.set_enabled(enabled)
        self._perch_base.setVisible(enabled and not self._minimal_desktop)
        self.reset_size()
        self._configure_character_motion()
        self._perch.pin()
        self._sync_perch_action()

    def _native_sprite_eligible(self):
        return not self._doro_live2d_active

    def _detect_fullscreen(self):
        assistant = getattr(self, "_pet_assistant", None)
        # Do not hide a parent while a user is interacting with its assistant.
        if assistant is not None and assistant.isVisible():
            return False
        return (self._presence_tray_available()
                and not self.is_follow_mouse and not settings.draging
                and windows_fullscreen_on_monitor(int(self.winId())))

    def _emit_presentation(self, *_args):
        self.desktop_presentation_changed.emit(
            self._quiet_desktop, self._fullscreen.hidden_by_us)
        if getattr(self,"_companion_group",None) is not None:
            self._companion_group.tick()

    def _sync_presentation_actions(self):
        for action, enabled, on, off in (
                (self._minimal_action, self._minimal_desktop,
                 "开启极简桌面", "退出极简桌面"),
                (self._quiet_action, self._quiet_desktop,
                 "开启安静陪伴", "退出安静陪伴"),
                (self._fullscreen_action, self._fullscreen.enabled,
                 "开启全屏避让（Windows）", "关闭全屏避让")):
            if action is not None:
                action.setText(self.tr(off if enabled else on))

    def _toggle_minimal_desktop(self):
        if self.is_follow_mouse or settings.draging:
            return
        self._minimal_desktop = not self._minimal_desktop
        self.status_frame.setVisible(not self._minimal_desktop)
        self._perch_base.setVisible(self._perch.enabled and not self._minimal_desktop)
        self.reset_size()
        self._sync_presentation_actions()
        self._companion_group.rearrange()

    def _toggle_quiet_desktop(self):
        self._quiet_desktop = not self._quiet_desktop
        self._emit_presentation()
        self._sync_presentation_actions()

    def _toggle_fullscreen_avoidance(self):
        enabled = not self._fullscreen.enabled
        if enabled and (platform != "win32" or not self._presence_tray_available()):
            QMessageBox.information(self, self.tr("全屏避让"),
                                    self.tr("当前仅 Windows 原生桌宠且系统托盘可用时支持。"))
            return
        self._fullscreen.set_enabled(enabled)
        self._sync_presentation_actions()

    def _position_compact_assistant(self):
        assistant = getattr(self, "_pet_assistant", None)
        if assistant is None or not assistant.compact_mode or not assistant.isVisible():
            return
        screen = (QApplication.screenAt(self.frameGeometry().center())
                  or self.screen() or QApplication.primaryScreen())
        if screen is None:
            return
        pos = compact_chat_position(screen.availableGeometry(),
                                    self.frameGeometry(), assistant.frameSize())
        if assistant.pos() != pos:
            assistant.move(pos)

    def _init_ui(self):
        # The Character ----------------------------------------------------------------------------
        self.label = QLabel(self)
        self.label.setScaledContents(True)
        self.label.setAlignment(Qt.AlignBottom | Qt.AlignHCenter)
        self.label.installEventFilter(self)
        #self.label.setStyleSheet("border : 2px solid blue")

        # system animations
        self.sys_src = _load_all_pic('sys')
        self.sys_conf = PetConfig.init_sys(self.sys_src) 
        # ------------------------------------------------------------------------------------------

        # Hover Timer --------------------------------------------------------
        self.status_frame = QFrame()
        vbox = QVBoxLayout()
        vbox.setContentsMargins(0,0,0,0)
        vbox.setSpacing(0)

        # 番茄时钟
        h_box3 = QHBoxLayout()
        h_box3.setContentsMargins(0,0,0,0)
        h_box3.setAlignment(Qt.AlignBottom | Qt.AlignHCenter)
        self.tomatoicon = QLabel(self)
        self.tomatoicon.setFixedSize(statbar_h,statbar_h)
        image = QPixmap()
        image.load(os.path.join(basedir, 'res/icons/Tomato_icon.png'))
        self.tomatoicon.setScaledContents(True)
        self.tomatoicon.setPixmap(image)
        self.tomatoicon.setAlignment(Qt.AlignBottom | Qt.AlignRight)
        h_box3.addWidget(self.tomatoicon)
        self.tomato_time = RoundBarBase(fill_color="#ef4e50", parent=self) #QProgressBar(self, minimum=0, maximum=25, objectName='PetTM')
        self.tomato_time.setFormat('')
        self.tomato_time.setValue(25)
        self.tomato_time.setAlignment(Qt.AlignCenter)
        self.tomato_time.hide()
        self.tomatoicon.hide()
        h_box3.addWidget(self.tomato_time)

        # 专注时间
        h_box4 = QHBoxLayout()
        h_box4.setContentsMargins(0,status_margin,0,0)
        h_box4.setAlignment(Qt.AlignBottom | Qt.AlignHCenter)
        self.focusicon = QLabel(self)
        self.focusicon.setFixedSize(statbar_h,statbar_h)
        image = QPixmap()
        image.load(os.path.join(basedir, 'res/icons/Timer_icon.png'))
        self.focusicon.setScaledContents(True)
        self.focusicon.setPixmap(image)
        self.focusicon.setAlignment(Qt.AlignBottom | Qt.AlignRight)
        h_box4.addWidget(self.focusicon)
        self.focus_time = RoundBarBase(fill_color="#47c0d2", parent=self) #QProgressBar(self, minimum=0, maximum=0, objectName='PetFC')
        self.focus_time.setFormat('')
        self.focus_time.setValue(0)
        self.focus_time.setAlignment(Qt.AlignCenter)
        self.focus_time.hide()
        self.focusicon.hide()
        h_box4.addWidget(self.focus_time)

        vbox.addStretch()
        vbox.addLayout(h_box3)
        vbox.addLayout(h_box4)

        self.status_frame.setLayout(vbox)
        #self.status_frame.setStyleSheet("border : 2px solid blue")
        self.status_frame.setContentsMargins(0,0,0,0)
        #self.status_box.addWidget(self.status_frame)
        #self.status_frame.hide()
        # ------------------------------------------------------------

        #Layout_1 ----------------------------------------------------
        self.layout = QVBoxLayout()
        self.layout.setContentsMargins(0,0,0,0)

        self.petlayout = QVBoxLayout()
        self.petlayout.addWidget(self.status_frame)

        image_hbox = QHBoxLayout()
        image_hbox.setContentsMargins(0,0,0,0)
        image_hbox.addStretch()
        image_hbox.addWidget(self.label, Qt.AlignBottom | Qt.AlignHCenter)
        image_hbox.addStretch()

        self.petlayout.addLayout(image_hbox, Qt.AlignBottom | Qt.AlignHCenter)
        self._perch_base = QFrame(self)
        self._perch_base.setObjectName("desktopPerchBase")
        self._perch_base.setFixedSize(96, 8)
        self._perch_base.setStyleSheet(
            "QFrame#desktopPerchBase { background: rgba(93, 114, 139, 170); "
            "border: 1px solid rgba(230, 240, 250, 180); border-radius: 4px; }")
        self.petlayout.addWidget(self._perch_base, 0, Qt.AlignHCenter)
        self._perch_base.hide()
        self.petlayout.setAlignment(Qt.AlignBottom | Qt.AlignHCenter)
        self.petlayout.setContentsMargins(0,0,0,0)
        self.layout.addLayout(self.petlayout, Qt.AlignBottom | Qt.AlignHCenter)
        # ------------------------------------------------------------

        self.setLayout(self.layout)
        # ------------------------------------------------------------


        # 初始化背包
        #self.items_data = ItemData(HUNGERSTR=settings.HUNGERSTR, FAVORSTR=settings.FAVORSTR)
        settings.items_data = ItemData(HUNGERSTR=settings.HUNGERSTR, FAVORSTR=settings.FAVORSTR)
        #self._init_Inventory()
        #self.showing_comp = 0

        # 客制化光标
        self.cursor_user = self.cursor()
        system_cursor_size = 32
        if os.path.exists(os.path.join(basedir, 'res/icons/cursor_default.png')):
            self.cursor_default = QCursor(QPixmap("res/icons/cursor_default.png").scaled(system_cursor_size, system_cursor_size, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        else:
            self.cursor_default = self.cursor_user
        if os.path.exists(os.path.join(basedir, 'res/icons/cursor_clicked.png')):
            self.cursor_clicked = QCursor(QPixmap("res/icons/cursor_clicked.png").scaled(system_cursor_size, system_cursor_size, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        else:
            self.cursor_clicked = self.cursor_user
        if os.path.exists(os.path.join(basedir, 'res/icons/cursor_dragged.png')):
            self.cursor_dragged = QCursor(QPixmap("res/icons/cursor_dragged.png").scaled(system_cursor_size, system_cursor_size, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        else:
            self.cursor_dragged = self.cursor_user

    '''
    def _init_Inventory(self):
        self.items_data = ItemData(HUNGERSTR=settings.HUNGERSTR, FAVORSTR=settings.FAVORSTR)
        self.inventory_window = Inventory(self.items_data)
        self.inventory_window.close_inventory.connect(self.show_inventory)
        self.inventory_window.use_item_inven.connect(self.use_item)
        self.inventory_window.item_note.connect(self.register_notification)
        self.inventory_window.item_anim.connect(self.item_drop_anim)
        self.addItem_toInven.connect(self.inventory_window.add_items)
        self.acc_withdrawed.connect(self.inventory_window.acc_withdrawed)
        self.fvlvl_changed_main_inve.connect(self.inventory_window.fvchange)
    '''


    def _set_menu(self, pets=()):
        """
        Option Menu
        """
        #menu = RoundMenu(self.tr("More Options"), self)
        #menu.setIcon(FIF.MENU)

        # Select action
        self.act_menu = RoundMenu(self.tr("Select Action"))
        self.act_menu.setIcon(QIcon(os.path.join(basedir,'res/icons/jump.svg')))

        if platform == 'win32':
            self.start_follow_mouse = Action(QIcon(os.path.join(basedir,'res/icons/cursor.svg')),
                                            self.tr('Follow Cursor'),
                                            triggered = self.follow_mouse_act)
            self.act_menu.addAction(self.start_follow_mouse)
            self.act_menu.addSeparator()

        acts_config = settings.act_data.allAct_params[settings.petname]
        self.select_acts = [ _build_act(k, self.act_menu, self._show_act) for k,v in acts_config.items() if v['unlocked']]
        if self.select_acts:
            self.act_menu.addActions(self.select_acts)

        # These are the artist's *real* decoded frames, but not necessarily
        # included in random_act. Let the owner play them on the desktop pet
        # instead of requiring another asset installation.
        from tools.native_gesture_catalog import native_gesture_catalog
        self.native_gesture_names = native_gesture_catalog(self.pet_conf)
        if self.native_gesture_names:
            self.native_gesture_action = Action(
                self.tr("原画专属动作…"), self.act_menu)
            self.native_gesture_action.triggered.connect(
                self._show_native_gesture_picker)
            self.act_menu.addSeparator()
            self.act_menu.addAction(self.native_gesture_action)

        #menu.addMenu(self.act_menu)


        # Launch pet/partner
        self.companion_menu = RoundMenu(self.tr("Call Partner"))
        self.companion_menu.setIcon(QIcon(os.path.join(basedir,'res/icons/partner.svg')))

        add_acts = [_build_act(name, self.companion_menu, self._add_pet) for name in pets]
        self.companion_menu.addActions(add_acts)

        #menu.addMenu(self.companion_menu)
        #menu.addSeparator()

        # Change Character
        self.change_menu = RoundMenu(self.tr("Change Character"))
        self.change_menu.setIcon(QIcon(os.path.join(basedir,'res/icons/system/character.svg')))
        change_acts = [_build_act(name, self.change_menu, self._change_pet) for name in pets]
        self.change_menu.addActions(change_acts)
        #menu.addMenu(self.change_menu)

        # Drop on/off
        '''
        if settings.set_fall == 1:
            self.switch_fall = Action(QIcon(os.path.join(basedir,'res/icons/on.svg')),
                                      self.tr('Allow Drop'), menu)
        else:
            self.switch_fall = Action(QIcon(os.path.join(basedir,'res/icons/off.svg')),
                                      self.tr("Don't Drop"), menu)
        self.switch_fall.triggered.connect(self.fall_onoff)
        '''
        #menu.addAction(self.switch_fall)

        
        # Visit website - feature deprecated
        '''
        web_file = os.path.join(basedir, 'res/role/sys/webs.json')
        if os.path.isfile(web_file):
            web_dict = json.load(open(web_file, 'r', encoding='UTF-8'))

            self.web_menu = RoundMenu(self.tr("Website"), menu)
            self.web_menu.setIcon(QIcon(os.path.join(basedir,'res/icons/website.svg')))

            web_acts = [_build_act_param(name, web_dict[name], self.web_menu, self.open_web) for name in web_dict]
            self.web_menu.addActions(web_acts)
            menu.addMenu(self.web_menu)
        '''
            
        #menu.addSeparator()
        #self.menu = menu
        #self.menu.addAction(Action(FIF.POWER_BUTTON, self.tr('Exit'), triggered=self.quit))


    def _update_fvlock(self):

        # Update selectable animations
        acts_config = settings.act_data.allAct_params[settings.petname]
        for act_name, act_conf in acts_config.items():
            if act_conf['unlocked']:
                if act_name not in [acti.text() for acti in self.select_acts]:
                    new_act = _build_act(act_name, self.act_menu, self._show_act)
                    self.act_menu.addAction(new_act)
                    self.select_acts.append(new_act)
            else:
                if act_name in [acti.text() for acti in self.select_acts]:
                    act_index = [acti.text() for acti in self.select_acts].index(act_name)
                    self.act_menu.removeAction(self.select_acts[act_index])
                    self.select_acts.remove(self.select_acts[act_index])


    def _set_Statusmenu(self):

        # Character Name
        self.statusTitle = QWidget()
        hboxTitle = QHBoxLayout(self.statusTitle)
        hboxTitle.setContentsMargins(0,0,0,0)
        self.nameLabel = CaptionLabel(self.curr_pet_name, self)
        setFont(self.nameLabel, 14, QFont.DemiBold)
        #self.nameLabel.setFixedWidth(75)

        daysText = self.tr(" (Fed for ") + str(settings.pet_data.days) +\
                   self.tr(" days)")
        self.daysLabel = CaptionLabel(daysText, self)
        setFont(self.daysLabel, 14, QFont.Normal)

        hboxTitle.addStretch(1)
        hboxTitle.addWidget(self.nameLabel, Qt.AlignLeft | Qt.AlignVCenter)
        hboxTitle.addStretch(1)
        hboxTitle.addWidget(self.daysLabel, Qt.AlignRight | Qt.AlignVCenter)
        #hboxTitle.addStretch(1)
        self.statusTitle.setFixedSize(225, 25)

        # # Status Title
        # hp_tier = settings.pet_data.hp_tier
        # statusText = self.tr("Status: ") + f"{settings.TIER_NAMES[hp_tier]}"
        # self.statLabel = CaptionLabel(statusText, self)
        # setFont(self.statLabel, 14, QFont.Normal)

        # Level Badge
        lvlWidget = QWidget()
        h_box0 = QHBoxLayout(lvlWidget)
        h_box0.setContentsMargins(0,0,0,0)
        h_box0.setSpacing(5)
        h_box0.setAlignment(Qt.AlignCenter)
        lvlLable = CaptionLabel(self.tr("Level"))
        setFont(lvlLable, 13, QFont.Normal)
        lvlLable.adjustSize()
        lvlLable.setFixedSize(43, lvlLable.height())
        self.lvl_badge = LevelBadge(settings.pet_data.fv_lvl)
        h_box0.addWidget(lvlLable)
        #h_box0.addStretch(1)
        h_box0.addWidget(self.lvl_badge)
        h_box0.addStretch(1)
        lvlWidget.setFixedSize(250, 25)

        # Hunger status
        hpWidget = QWidget()
        h_box1 = QHBoxLayout(hpWidget)
        h_box1.setContentsMargins(0,0,0,0) #status_margin,0,0)
        h_box1.setSpacing(5)
        h_box1.setAlignment(Qt.AlignCenter) #AlignBottom | Qt.AlignHCenter)
        hpLable = CaptionLabel(self.tr("Satiety"))
        setFont(hpLable, 13, QFont.Normal)
        hpLable.adjustSize()
        hpLable.setFixedSize(43, hpLable.height())
        self.hpicon = QLabel(self)
        self.hpicon.setFixedSize(icons_wh,icons_wh)
        image = QPixmap()
        image.load(os.path.join(basedir, 'res/icons/HP_icon.png'))
        self.hpicon.setScaledContents(True)
        self.hpicon.setPixmap(image)
        self.hpicon.setAlignment(Qt.AlignCenter) #AlignBottom | Qt.AlignRight)
        h_box1.addWidget(hpLable)
        h_box1.addStretch(1)
        h_box1.addWidget(self.hpicon)
        #h_box1.addStretch(1)
        self.pet_hp = DP_HpBar(self, minimum=0, maximum=100, objectName='PetHP')
        self.pet_hp.hp_updated.connect(self._hp_updated)
        h_box1.addWidget(self.pet_hp)
        h_box1.addStretch(1)

        # favor status
        fvWidget = QWidget()
        h_box2 = QHBoxLayout(fvWidget)
        h_box2.setContentsMargins(0,0,0,0) #status_margin,0,0)
        h_box2.setSpacing(5)
        h_box2.setAlignment(Qt.AlignCenter) #Qt.AlignBottom | Qt.AlignHCenter)
        fvLable = CaptionLabel(self.tr("Favor"))
        setFont(fvLable, 13, QFont.Normal)
        fvLable.adjustSize()
        fvLable.setFixedSize(43, fvLable.height())
        self.emicon = QLabel(self)
        self.emicon.setFixedSize(icons_wh,icons_wh)
        image = QPixmap()
        image.load(os.path.join(basedir, 'res/icons/Fv_icon.png'))
        self.emicon.setScaledContents(True)
        self.emicon.setPixmap(image)
        #self.emicon.setAlignment(Qt.AlignBottom | Qt.AlignRight)
        h_box2.addWidget(fvLable, Qt.AlignHCenter | Qt.AlignTop)
        h_box2.addStretch(1)
        h_box2.addWidget(self.emicon)
        self.pet_fv = DP_FvBar(self, minimum=0, maximum=100, objectName='PetEM')
        self.pet_fv.fv_updated.connect(self._fv_updated)

        self.pet_hp.hptier_changed.connect(self.hpchange)
        self.pet_fv.fvlvl_changed.connect(self.fvchange)
        h_box2.addWidget(self.pet_fv)
        h_box2.addStretch(1)

        self.pet_hp.init_HP(settings.pet_data.hp, sys_hp_interval) #2)
        self.pet_fv.init_FV(settings.pet_data.fv, settings.pet_data.fv_lvl)
        self.pet_hp.setFixedSize(145, 15)
        self.pet_fv.setFixedSize(145, 15)

        # Status Widget
        self.statusWidget = QWidget()
        StatVbox = QVBoxLayout(self.statusWidget)
        StatVbox.setContentsMargins(0,5,30,10)
        StatVbox.setSpacing(5)
        
        #StatVbox.addWidget(self.statusTitle, Qt.AlignVCenter)
        StatVbox.addStretch(1)
        #StatVbox.addWidget(self.daysLabel)
        StatVbox.addWidget(hpWidget, Qt.AlignLeft | Qt.AlignVCenter)
        StatVbox.addWidget(fvWidget, Qt.AlignLeft | Qt.AlignVCenter)
        StatVbox.addStretch(1)
        #statusWidget.setLayout(StatVbox)
        #statusWidget.setContentsMargins(0,0,0,0)
        self.statusWidget.setFixedSize(250, 70)
        
        self.StatMenu = RoundMenu(parent=self)
        self.StatMenu.addWidget(self.statusTitle, selectable=False)
        self.StatMenu.addSeparator()
        #self.StatMenu.addWidget(self.statLabel, selectable=False)
        self.StatMenu.addWidget(lvlWidget, selectable=False)
        self.StatMenu.addWidget(self.statusWidget, selectable=False)
        #self.StatMenu.addWidget(fvbar, selectable=False)
        self.StatMenu.addSeparator()

        #self.StatMenu.addMenu(self.menu)
        self.StatMenu.addActions([
            #Action(FIF.MENU, self.tr('More Options'), triggered=self._show_right_menu),
            Action(QIcon(os.path.join(basedir,'res/icons/dashboard.svg')), self.tr('Dashboard'), triggered=self._show_dashboard),
            Action(QIcon(os.path.join(basedir,'res/icons/SystemPanel.png')), self.tr('System'), triggered=self._show_controlPanel),
            Action(FIF.EDIT, self.tr('Desktop Pet Assistant (Files / Voice / Persona)'), triggered=self._show_pet_assistant),
        ])
        self.StatMenu.addSeparator()

        self._click_through_action = Action(QIcon(), self.tr("开启鼠标穿透（托盘恢复）"))
        self._click_through_action.setCheckable(True)
        self._sync_presence_action(self._desktop_presence.enabled)
        self._click_through_action.triggered.connect(self._toggle_desktop_click_through)
        self._perch_action = Action(QIcon(), self.tr("固定栖息于屏幕右下角"),
                                    triggered=self._toggle_perch)
        self._sync_perch_action()
        self._minimal_action = Action(QIcon(), self.tr("开启极简桌面"),
                                      triggered=self._toggle_minimal_desktop)
        self._quiet_action = Action(QIcon(), self.tr("开启安静陪伴"),
                                    triggered=self._toggle_quiet_desktop)
        self._fullscreen_action = Action(QIcon(), self.tr("开启全屏避让（Windows）"),
                                         triggered=self._toggle_fullscreen_avoidance)
        self._fullscreen_action.setEnabled(platform == "win32")
        self._sync_presentation_actions()
        self.StatMenu.addActions([
            Action(FIF.EDIT, self.tr("与角色快速聊天"), triggered=self._show_quick_chat),
            Action(QIcon(), self.tr("角色成长记录"), triggered=self._show_growth_panel),
            Action(QIcon(), self.tr("自主探索与收藏"), triggered=self._show_exploration_panel),
            Action(QIcon(), self.tr("角色装扮"), triggered=self._show_wardrobe),
            Action(QIcon(), self.tr("装扮锚点编辑"), triggered=self._show_wardrobe_calibration),
            self._click_through_action,
            self._perch_action,
            Action(QIcon(), self.tr("回到桌面右下角"), triggered=self._return_to_desktop_corner),
            self._minimal_action, self._quiet_action, self._fullscreen_action,
        ])
        self.mood_menu = RoundMenu(self.tr("角色情绪与行为"), self.StatMenu)
        self._mood_status_action = Action(QIcon(), self.tr("当前：自主行为未开启"))
        self._mood_status_action.setEnabled(False)
        self._mood_toggle_action = Action(QIcon(), self.tr("开启自主行为"),
                                         triggered=self._toggle_autonomy)
        self._mood_personality_action = Action(QIcon(), self.tr("性格：均衡（点击切换）"),
                                              triggered=self._cycle_autonomy_personality)
        self._mood_warmth_action = Action(QIcon(), self.tr("愉悦度：30 / 100"))
        self._mood_warmth_action.setEnabled(False)
        self._mood_proactive_action = Action(QIcon(), self.tr("开启主动问候"),
                                             triggered=self._toggle_proactive_companion)
        self.mood_menu.addActions([self._mood_status_action, self._mood_warmth_action,
                                   self._mood_toggle_action, self._mood_personality_action,
                                   self._mood_proactive_action])
        self.StatMenu.addMenu(self.mood_menu)
        self._sync_mood_menu()
        self.group_menu = RoundMenu(self.tr("多角色陪伴"),self.StatMenu)
        self.group_menu.addActions([
            Action(QIcon(),self.tr("我的房间…"),triggered=self._show_companion_room),
            Action(QIcon(),self.tr("添加陪伴角色…"),triggered=self._add_companion_role),
            Action(QIcon(),self.tr("选择主角色…"),triggered=self._choose_primary_companion),
            Action(QIcon(),self.tr("移出陪伴角色…"),triggered=self._remove_companion_role),
            Action(QIcon(),self.tr("重新排列小队"),triggered=self._companion_group.rearrange),
            Action(QIcon(),self.tr("关闭全部陪伴角色"),triggered=self._companion_group.clear),
        ])
        self.StatMenu.addMenu(self.group_menu)
        self.StatMenu.addSeparator()
        self.StatMenu.addMenu(self.act_menu)
        self.StatMenu.addMenu(self.companion_menu)
        self.StatMenu.addMenu(self.change_menu)
        self.StatMenu.addSeparator()
        
        self.StatMenu.addActions([
            Action(FIF.POWER_BUTTON, self.tr('Exit'), triggered=self.quit),
        ])


    # def _update_statusTitle(self, hp_tier):
    #     statusText = self.tr("Status: ") + f"{settings.TIER_NAMES[hp_tier]}"
    #     self.statLabel.setText(statusText)


    def _sync_mood_menu(self, plan=None):
        if self._mood_status_action is None:
            return
        self._mood_toggle_action.setText(
            self.tr("关闭自主行为") if self._local_mood.enabled else self.tr("开启自主行为"))
        profile = self._local_mood.profile(self.curr_pet_name)
        personality = PERSONALITIES[profile["personality"]]
        self._mood_personality_action.setText("性格：{}（点击切换）".format(personality))
        self._mood_warmth_action.setText("愉悦度：{} / 100".format(profile["warmth"]))
        self._mood_proactive_action.setText(
            self.tr("关闭主动问候") if profile["proactive"] else self.tr("开启主动问候"))
        self._mood_personality_action.setEnabled(not self._local_mood.invalid)
        self._mood_proactive_action.setEnabled(not self._local_mood.invalid)
        if self._local_mood.last_error:
            status = "当前：情绪存档读取或保存异常"
            self._mood_status_action.setToolTip(self._local_mood.last_error)
        elif plan is None:
            status = "当前：自主行为未开启" if not self._local_mood.enabled else "当前：等待更新"
            self._mood_status_action.setToolTip("")
        else:
            status = "当前：{} · {}".format(plan.mood, plan.reason)
            self._mood_status_action.setToolTip("")
        if self._mood_status_action.text() != status:
            self._mood_status_action.setText(status)

    def _toggle_autonomy(self):
        self._local_mood.enabled = not self._local_mood.enabled
        if self._local_mood.enabled:
            self._autonomy_timer.start()
        else:
            self._autonomy_timer.stop()
            self._local_mood.reset_session()
        self._refresh_autonomy()

    def _cycle_autonomy_personality(self):
        self._local_mood.cycle(self.curr_pet_name)
        self._refresh_autonomy()

    def _toggle_proactive_companion(self):
        self._local_mood.toggle_proactive(self.curr_pet_name)
        self._local_mood.observe(self.curr_pet_name, False)
        self._refresh_autonomy()

    def _refresh_autonomy(self):
        worker = getattr(self, "workers", {}).get("Animation")
        if not self._local_mood.enabled:
            if worker is not None:
                worker.autonomy_plan = None
            self._sync_mood_menu()
            return
        role = self.curr_pet_name
        profile = self._local_mood.profile(role)
        if self._local_mood.invalid:
            if worker is not None:
                worker.autonomy_plan = None
            self._local_mood.observe(role, False)
            self._sync_mood_menu()
            return
        interaction = getattr(self, "workers", {}).get("Interaction")
        phase = getattr(self, "_assistant_interaction_state", None)
        busy = (self.is_follow_mouse or settings.draging or not settings.onfloor
                or bool(settings.defaultAct.get(role))
                or getattr(interaction, "interact", None) is not None
                or (phase is not None and phase[0] == role and phase[1] != "idle")
                or getattr(self, "_assistant_voice_active", False))
        visible = self.isVisible() and not self._doro_live2d_active
        quiet = self._quiet_desktop or self._minimal_desktop
        exploration = "none"
        ready_id = None
        if visible and not busy and not settings.focus_timer_on:
            try:
                info = exploration_snapshot(settings.task_data.taskData, role, int(time.time()))
                if info["active"] and not info["clock_rollback"]:
                    exploration = "ready" if info["ready"] else "active"
                    if info["ready"]:
                        ready_id = info["active"]["id"]
            except (ExplorationError, OSError, TypeError, ValueError):
                pass
        plan = decide(role, personality=profile["personality"],
                      hp_tier=settings.pet_data.hp_tier,
                      focus=bool(settings.focus_timer_on),
                      rest=self._growth_tracker.phase == "rest",
                      busy=bool(busy), quiet=quiet, visible=visible,
                      exploration=exploration,
                      recent_positive=self._local_mood.recently_positive(role),
                      warmth=profile["warmth"])
        if worker is not None:
            worker.autonomy_plan = plan
        self._sync_mood_menu(plan)
        # Never infer user inactivity from keyboard, screen or applications.
        # Only this pet's visible/available state and explicit interactions
        # control the local, separately opted-in proactive feature.
        assistant = getattr(self, "_pet_assistant", None)
        active_window = QApplication.activeWindow()
        eligible = (profile["proactive"] and visible and not busy and not quiet
                    and settings.pet_data.hp_tier > 1 and not settings.focus_timer_on
                    and settings.bubble_on
                    and (assistant is None or not assistant.isVisible())
                    and (active_window is None or active_window is self)
                    and QApplication.activePopupWidget() is None
                    and QApplication.activeModalWidget() is None)
        text = self._local_mood.reserve_prompt(
            role, eligible=eligible,
            ready_id=ready_id if plan.mood == "期待" else None,
            idle_allowed=exploration == "none")
        if text:
            self.register_bubbleText({"message": text, "timeout": 5})
        if self._local_mood.last_error:
            self._sync_mood_menu(plan)

    def _close_companion_room(self):
        dialog = getattr(self,"_room_dialog",None)
        if dialog is not None:
            dialog.reject()

    def _room_social_available(self):
        assistant = getattr(self,"_pet_assistant",None)
        phase = getattr(self,"_assistant_interaction_state",None)
        return (self.isVisible() and not self._doro_live2d_active
                and not self._quiet_desktop and not self._minimal_desktop
                and not settings.focus_timer_on and not settings.draging
                and not self.is_follow_mouse and settings.pet_data.hp_tier>1
                and (phase is None or phase[1]=="idle")
                and not getattr(self,"_assistant_voice_active",False)
                and (assistant is None or not assistant.isVisible()))

    def _show_companion_room(self):
        from DyberPet.assistant.room_ui import RoomDialog
        if self._doro_live2d_active:
            self._companion_warning("独立 Live2D 暂不支持原生逐帧房间。")
            return
        if self._room_dialog is not None:
            self._room_dialog.raise_()
            return
        members = (self.curr_pet_name,*self._companion_group.windows)
        art = tuple(window.art for window in self._companion_group.windows.values())
        dialog = RoomDialog(lambda:settings.task_data,Path(basedir)/"res"/"role",
                            members,art,self,collection_roles=tuple(self.pets),
                            social_available=self._room_social_available)
        self._room_dialog = dialog
        try:
            dialog.exec()
        finally:
            self._room_dialog = None
            dialog.deleteLater()

    def _companion_names(self):
        return tuple(self.pets)

    def _companion_data(self):
        return settings.task_data.taskData

    def _companion_view(self):
        screen = (QApplication.screenAt(self.frameGeometry().center())
                  or self.screen() or QApplication.primaryScreen())
        area = screen.availableGeometry() if screen is not None else QRect()
        return GroupView(self.curr_pet_name,area,self.frameGeometry(),
                         self.isVisible() and not self._doro_live2d_active,
                         bool(settings.on_top_hint),self._desktop_presence.enabled,
                         self._minimal_desktop)

    def _companion_warning(self,text):
        QMessageBox.information(self,self.tr("多角色陪伴"),text)

    def _add_companion_role(self):
        if self._doro_live2d_active:
            self._companion_warning("当前独立 Live2D 运行时暂不支持原生小队。")
            return
        if len(self._companion_group.windows)>=MAX_COMPANIONS:
            self._companion_warning("最多两位陪伴角色；请先移出一位。")
            return
        names = self._companion_group.candidates()
        if not names:
            self._companion_warning("没有其他已安装的主桌宠角色；可在角色管理中添加。")
            return
        name,ok = QInputDialog.getItem(self,"添加陪伴角色",
                                       "从已安装原生角色中选择：",names,0,False)
        if ok and not self._doro_live2d_active:
            try:
                self._companion_group.add(name)
            except (CompanionError,OSError,RuntimeError,ValueError,TypeError) as exc:
                self._companion_warning("无法添加："+str(exc))

    def _promote_companion(self,name):
        if (self._doro_live2d_active or self.is_follow_mouse or settings.draging
                or name not in self._companion_group.windows):
            return
        self._change_pet(name)

    def _choose_primary_companion(self):
        names = list(self._companion_group.windows)
        if not names:
            self._companion_warning("请先添加陪伴角色。")
            return
        name,ok = QInputDialog.getItem(self,"选择主角色",
                                       "切换后可使用该角色完整养成、聊天与装扮：",names,0,False)
        if ok:
            self._promote_companion(name)

    def _remove_companion_role(self):
        names = list(self._companion_group.windows)
        if not names:
            return
        name,ok = QInputDialog.getItem(self,"移出陪伴角色","选择角色：",names,0,False)
        if ok:
            self._companion_group.remove(name)

    def _show_pet_assistant(self):
        self._open_pet_assistant(compact=False)

    def _load_wardrobe_selection(self):
        from DyberPet.assistant.wardrobe_state import profile_for, empty_outfit, WardrobeError
        try:
            self._wardrobe_outfit = profile_for(settings.task_data.taskData,
                                                self.curr_pet_name)["active"]
        except (WardrobeError, OSError, ValueError, TypeError):
            self._wardrobe_outfit = empty_outfit()

    def _load_wardrobe_renderer(self):
        from DyberPet.assistant.wardrobe_render import WardrobeRenderer
        from DyberPet.assistant.wardrobe_calibration import local_manifest
        from DyberPet.assistant.wardrobe_state import WardrobeError
        root = Path(basedir) / "res" / "role" / self.curr_pet_name
        try:
            manifest = local_manifest(settings.task_data.taskData, self.curr_pet_name)
            self._wardrobe_renderer = WardrobeRenderer(root, self.pet_conf, manifest=manifest)
        except (WardrobeError, OSError, ValueError, TypeError) as exc:
            # A corrupt local override does not replace the user's save.
            self._wardrobe_renderer = WardrobeRenderer(root, self.pet_conf)
            self._wardrobe_renderer.error = str(exc)

    def _show_wardrobe_calibration(self):
        from DyberPet.assistant.wardrobe_calibration_ui import CalibrationDialog
        if self._doro_live2d_active:
            QMessageBox.information(self, "装扮锚点编辑", "独立 Live2D 角色不适用逐帧标定。")
            return
        role = self.curr_pet_name
        root = Path(basedir) / "res" / "role" / role
        dialog = CalibrationDialog(lambda: settings.task_data, role, root, self.pet_conf, self)
        if dialog.exec() and dialog.saved and self.curr_pet_name == role:
            self._load_wardrobe_renderer()
            self.set_img(reposition=False)
            return True
        return False

    def _show_wardrobe(self):
        from DyberPet.assistant.wardrobe_ui import WardrobeDialog
        if self._doro_live2d_active:
            QMessageBox.information(self, "角色装扮", "独立 Live2D 角色暂不支持逐帧配件。")
            return
        role = self.curr_pet_name
        while self.curr_pet_name == role and not self._doro_live2d_active:
            dialog = WardrobeDialog(lambda: settings.task_data, role,
                                    self._wardrobe_renderer, self)
            accepted = dialog.exec()
            requested = dialog.calibration_requested
            applied = dialog.applied
            dialog.deleteLater()
            if not accepted or self.curr_pet_name != role:
                return
            if requested:
                if self._show_wardrobe_calibration():
                    continue
                return
            if applied is not None:
                self._wardrobe_outfit = applied
                self.set_img(reposition=False)
            return

    def _show_growth_panel(self):
        self.show_growth.emit()

    def _show_exploration_panel(self):
        self.show_exploration.emit()

    def _show_quick_chat(self):
        self._open_pet_assistant(compact=True)

    def _open_pet_assistant(self, compact=False):
        """Both views share one dialogue, history, model and worker lifecycle."""
        from DyberPet.assistant.ui import PetAssistantDialog
        from pathlib import Path
        if not hasattr(self, "_pet_assistant") or self._pet_assistant is None:
            workspace = Path.home() / "Documents" / "DyberPetAssistant"
            self._pet_assistant = PetAssistantDialog(
                self.curr_pet_name, workspace, self,
                role_root=Path(basedir) / "res" / "role")
            self._pet_assistant.reply_ready.connect(self._assistant_reply_bubble)
            self._pet_assistant.action_notice.connect(self._assistant_notice_bubble)
            self._pet_assistant.action_requested.connect(self._assistant_play_action)
            self._pet_assistant.motion_toggled.connect(self._set_character_motion_enabled)
            self._pet_assistant.speech_started.connect(self._assistant_speech_started)
            self._pet_assistant.speech_finished.connect(self._assistant_speech_finished)
            self._pet_assistant.interaction_changed.connect(
                self._assistant_interaction_changed)
        else:
            self._pet_assistant.set_character(self.curr_pet_name)
        self._sync_assistant_actions()
        self._set_character_motion_enabled(
            self._pet_assistant.motion_enabled.isChecked())
        self._pet_assistant.set_compact_mode(compact)
        self._pet_assistant.show()
        self._position_compact_assistant()
        self._pet_assistant.raise_()
        self._pet_assistant.activateWindow()
        if self._pet_assistant.compact_mode:
            self._pet_assistant.message.setFocus()

    def _sync_assistant_actions(self):
        try:
            options = settings.act_data.allAct_params.get(self.curr_pet_name, {})
            unlocked = [key for key, value in options.items()
                        if isinstance(value, dict) and value.get("unlocked")]
            self._pet_assistant.set_actions(unlocked)
        except (AttributeError, KeyError):
            self._pet_assistant.set_actions([])

    def _assistant_play_action(self, name):
        """Never trigger a locked or nonexistent animation."""
        available = settings.act_data.allAct_params.get(self.curr_pet_name, {})
        if (name in available and isinstance(available[name], dict)
                and available[name].get("unlocked")):
            self._show_act(name)

    def _assistant_speech_started(self, character, message):
        """React to local TTS playback, never to arbitrary model tool calls."""
        if character != self.curr_pet_name:
            return
        self._assistant_voice_active = True
        assistant = getattr(self, "_pet_assistant", None)
        # Bubble visibility is independent from speech state and native actions.
        # Legacy callers without a dialog keep the global bubble preference.
        if assistant is None or assistant.bubble_enabled.isChecked():
            self._assistant_reply_bubble(message)
        options = settings.act_data.allAct_params.get(self.curr_pet_name, {})
        talk = available_talk_action(options)
        if talk is not None:
            self._assistant_play_action(talk)

    def _assistant_interaction_changed(self, character, phase):
        """Acknowledge voice phases once, while native user interaction wins."""
        if (character != self.curr_pet_name
                or phase not in ("idle", "listening", "thinking", "speaking", "stopping")):
            return
        state = (character, phase)
        if getattr(self, "_assistant_interaction_state", None) == state:
            return
        self._assistant_interaction_state = state
        # Speech keeps its existing started/finished channel. Ending a phase
        # never stops native animation, including one the user has since chosen.
        if phase not in ("listening", "thinking"):
            return

        workers = getattr(self, "workers", {})
        interaction = workers.get("Interaction")
        animation = workers.get("Animation")
        pet_conf = getattr(self, "pet_conf", None)
        available = settings.act_data.allAct_params.get(character, {})
        if (interaction is not None and animation is not None
                and getattr(interaction, "pet_conf", None) is pet_conf
                and getattr(pet_conf, "petname", None) == character
                and settings.petname == character
                and getattr(interaction, "interact", "unknown") is None
                and not getattr(interaction, "is_killed", True)
                and not getattr(interaction, "is_paused", True)
                and not getattr(animation, "is_killed", True)
                and not getattr(animation, "is_paused", True)
                and not settings.draging and settings.onfloor != 0
                and not self.is_follow_mouse and not settings.focus_timer_on
                and not settings.defaultAct.get(character)):
            action = available_interaction_action(
                available, pet_conf, phase, hp_tier=settings.pet_data.hp_tier)
            if action is not None:
                self._assistant_play_action(action)
                return

        assistant = getattr(self, "_pet_assistant", None)
        if assistant is None or assistant.bubble_enabled.isChecked():
            self._assistant_notice_bubble(
                "正在听你说话…" if phase == "listening" else "正在思考…")

    def _assistant_speech_finished(self, character):
        if character == self.curr_pet_name:
            # Native actions finish normally through Interaction_worker.
            # Do not interrupt another user-selected animation here.
            self._assistant_voice_active = False

    def _assistant_reply_bubble(self, message):
        """Use the existing DPNote bubble path; do not create a new overlay."""
        if settings.bubble_on and message:
            self.register_bubbleText({"message": str(message)[:120], "timeout": 6})

    def _assistant_notice_bubble(self, message):
        if settings.bubble_on and message:
            self.register_bubbleText({"message": str(message)[:120], "timeout": 4})

    def _show_Staus_menu(self):
        """
        展示右键菜单
        :return:
        """
        # 光标位置弹出菜单
        self.StatMenu.popup(QCursor.pos()-QPoint(0, self.StatMenu.height()-20))

    def _add_pet(self, pet_name: str):
        pet_acc = {'name':'pet', 'pet_name':pet_name}
        #self.setup_acc.emit(pet_acc, int(self.current_screen.topLeft().x() + random.uniform(0.4,0.7)*self.screen_width), self.pos().y())
        # To accomodate any subpet that always follows main, change the position to top middle pos of pet
        self.setup_acc.emit(pet_acc, int( self.pos().x() + self.width()/2 ), self.pos().y())

    def open_web(self, web_address):
        try:
            webbrowser.open(web_address)
        except:
            return
    '''
    def freeze_pet(self):
        """stop all thread, function for save import"""
        self.stop_thread('Animation')
        self.stop_thread('Interaction')
        self.stop_thread('Scheduler')
        #del self.threads, self.workers
    '''
    
    def refresh_pet(self):
        self._close_companion_room()
        self._load_wardrobe_selection()
        self._load_wardrobe_renderer()
        # stop animation thread and start again
        self.stop_thread('Animation')
        self.stop_thread('Interaction')

        # Change status
        self.pet_hp.init_HP(settings.pet_data.hp, sys_hp_interval) #2)
        self.pet_fv.init_FV(settings.pet_data.fv, settings.pet_data.fv_lvl)

        # Change status related behavior
        #self.workers['Animation'].hpchange(settings.pet_data.hp_tier, None)
        #self.workers['Animation'].fvchange(settings.pet_data.fv_lvl)

        # Animation config data update
        settings.act_data._pet_refreshed(settings.pet_data.fv_lvl)
        self.refresh_acts.emit()

        # cancel default animation if any
        '''
        defaul_act = settings.defaultAct[self.curr_pet_name]
        if defaul_act is not None:
            self._set_defaultAct(self, defaul_act)
        self._update_fvlock()
        # add default animation back
        if defaul_act in [acti.text() for acti in self.defaultAct_menu.actions()]:
            self._set_defaultAct(self, defaul_act)
        '''

        # Update BackPack
        #self._init_Inventory()
        self.refresh_bag.emit()
        self._set_menu(self.pets)
        self._set_Statusmenu()
        self._set_tray()

        # restart animation and interaction
        self.runAnimation()
        self.runInteraction()
        self._refresh_autonomy()
        
        # restore data system
        settings.pet_data.frozen_data = False

        # Compensate items if any
        self._setup_compensate()
        self._companion_group.reload()
    

    def _change_pet(self, pet_name: str) -> None:
        """
        改变宠物
        :param pet_name: 宠物名称
        :return:
        """
        if self.curr_pet_name == pet_name:
            return
        old_role = self.curr_pet_name
        self._close_companion_room()
        
        # close all accessory widgets (subpet, accessory animation, etc.)
        self.close_all_accs.emit()

        # stop animation thread and start again
        self.stop_thread('Animation')
        self.stop_thread('Interaction')

        # reload pet data
        settings.pet_data._change_pet(pet_name)

        # reload new pet
        self.init_conf(pet_name)
        if getattr(self, "_pet_assistant", None) is not None:
            self._pet_assistant.set_character(pet_name)
            self._sync_assistant_actions()

        # Change status
        self.pet_hp.init_HP(settings.pet_data.hp, sys_hp_interval) #2)
        self.pet_fv.init_FV(settings.pet_data.fv, settings.pet_data.fv_lvl)

        # Change status related behavior
        #self.workers['Animation'].hpchange(settings.pet_data.hp_tier, None)
        #self.workers['Animation'].fvchange(settings.pet_data.fv_lvl)

        # Update Backpack
        #self._init_Inventory()
        self.refresh_bag.emit()
        self.refresh_acts.emit()

        self.change_note.emit()
        self.repaint()
        self._setup_ui()
        self._configure_character_motion()

        self.runAnimation()
        self.runInteraction()
        self._refresh_autonomy()

        self.workers['Scheduler'].send_greeting()
        # Compensate items if any
        self._setup_compensate()
        self._perch.pin()
        if getattr(self,"_companion_group",None) is not None:
            self._companion_group.main_changed(old_role,pet_name)
        # Due to Qt internal behavior, sometimes has to manually correct the position back
        pos_x, pos_y = self.pos().x(), self.pos().y()
        QTimer.singleShot(10, lambda: self.move(pos_x, pos_y))

    def init_conf(self, pet_name: str) -> None:
        """
        初始化宠物窗口配置
        :param pet_name: 宠物名称
        :return:
        """
        self.curr_pet_name = pet_name
        self._assistant_interaction_state = None
        settings.petname = pet_name
        settings.tunable_scale = settings.scale_dict.get(pet_name, 1.0)
        pic_dict = _load_all_pic(pet_name)
        self.pet_conf = PetConfig.init_config(self.curr_pet_name, pic_dict) #settings.size_factor)
        # Live R47 normalization is limited to real original actions whose
        # source PNG canvas sizes vary. Consistent author art is left alone.
        from tools.native_sprite_canvas import NativeSpriteCanvas
        self._sprite_canvas = NativeSpriteCanvas(self.pet_conf)
        self._load_wardrobe_renderer()
        self._load_wardrobe_selection()
        
        self.margin_value = 0 #0.1 * max(self.pet_conf.width, self.pet_conf.height) # 用于将widgets调整到合适的大小
        # Add customized animation
        settings.act_data.init_actData(pet_name, settings.pet_data.hp_tier, settings.pet_data.fv_lvl)
        self._load_custom_anim()
        settings.pet_conf = self.pet_conf

        # Update coin name and image according to the pet config
        if self.pet_conf.coin_config:
            coin_config = self.pet_conf.coin_config.copy()
            if not coin_config['image']:
                coin_config['image'] = settings.items_data.default_coin['image']
            settings.items_data.coin = coin_config
        else:
            settings.items_data.coin = settings.items_data.default_coin.copy()

        # Init bubble behavior manager
        self.bubble_manager = BubbleManager()
        self.bubble_manager.register_bubble.connect(self.register_bubbleText)

        self._set_menu(self.pets)
        self._set_Statusmenu()
        self._set_tray()


    def _load_custom_anim(self):
        acts_conf = settings.act_data.allAct_params[settings.petname]
        for act_name, act_conf in acts_conf.items():
            if act_conf['act_type'] == 'customized' and act_name not in self.pet_conf.custom_act:
                # generate new Act objects for cutomized animation
                acts = []
                for act in act_conf.get('act_list', []):
                    acts.append(self._prepare_act_obj(act))
                accs = []
                for act in act_conf.get('acc_list', []):
                    accs.append(self._prepare_act_obj(act))
                # save the new animation config with same format as self.pet_conf.accessory_act
                self.pet_conf.custom_act[act_name] = {"act_list": acts,
                                                      "acc_list": accs,
                                                      "anchor": act_conf.get('anchor_list',[]),
                                                      "act_type": act_conf['status_type']}

    def _prepare_act_obj(self, actobj):
        
        # if this act is a skipping act e.g. [60, 20]
        if len(actobj) == 2:
            return actobj
        else:
            act_conf_name = actobj[0]
            act_idx_start = actobj[1]
            act_idx_end = actobj[2]+1
            act_repeat_num = actobj[3]
            new_actobj = self.pet_conf.act_dict[act_conf_name].customized_copy(act_idx_start, act_idx_end, act_repeat_num)
            return new_actobj

    def updateList(self):
        self.workers['Animation'].update_prob()

    def _addNewAct(self, act_name):
        acts_config = settings.act_data.allAct_params[settings.petname]
        act_conf = acts_config[act_name]

        # Add to pet_conf
        acts = []
        for act in act_conf.get('act_list', []):
            acts.append(self._prepare_act_obj(act))
        accs = []
        for act in act_conf.get('acc_list', []):
            accs.append(self._prepare_act_obj(act))
        self.pet_conf.custom_act[act_name] = {"act_list": acts,
                                                "acc_list": accs,
                                                "anchor": act_conf.get('anchor_list',[]),
                                                "act_type": act_conf['status_type']}
        # update random action prob
        self.updateList()
        # Add to menu
        if act_conf['unlocked']:
            select_act = _build_act(act_name, self.act_menu, self._show_act)
            self.select_acts.append(select_act)
            self.act_menu.addAction(select_act)
    
    def _deleteAct(self, act_name):
        # delete from self.pet_config
        self.pet_conf.custom_act.pop(act_name)
        # update random action prob
        self.updateList()

        # delete from menu
        act_index = [acti.text() for acti in self.select_acts].index(act_name)
        self.act_menu.removeAction(self.select_acts[act_index])
        self.select_acts.remove(self.select_acts[act_index])


    def _setup_ui(self):

        #bar_width = int(max(100*settings.size_factor, 0.5*self.pet_conf.width))
        bar_width = int(max(100, 0.5*self.pet_conf.width))
        bar_width = int(min(200, bar_width))
        self.tomato_time.setFixedSize(bar_width, statbar_h-5)
        self.focus_time.setFixedSize(bar_width, statbar_h-5)

        self.reset_size(setImg=False)

        settings.previous_img = settings.current_img
        settings.current_img = self.pet_conf.default.images[0] #list(pic_dict.values())[0]
        settings.previous_anchor = [0, 0] #settings.current_anchor
        settings.current_anchor = [int(i*settings.tunable_scale) for i in self.pet_conf.default.anchor]
        self.set_img()
        self.border = self.pet_conf.width/2

        
        # 初始位置
        #screen_geo = QDesktopWidget().availableGeometry() #QDesktopWidget().screenGeometry()
        screen_width = self.screen_width #screen_geo.width()
        work_height = self.screen_height #screen_geo.height()
        x = self.current_screen.topLeft().x() + int(screen_width*0.8) - self.width()//2
        y = self.current_screen.topLeft().y() + work_height - self.height()
        self.move(x,y)
        if settings.previous_anchor != settings.current_anchor:
            self.move(self.pos().x() - settings.previous_anchor[0] + settings.current_anchor[0],
                      self.pos().y() - settings.previous_anchor[1] + settings.current_anchor[1])
            #self.move(self.pos().x()-settings.previous_anchor[0]*settings.tunable_scale+settings.current_anchor[0]*settings.tunable_scale,
            #          self.pos().y()-settings.previous_anchor[1]*settings.tunable_scale+settings.current_anchor[1]*settings.tunable_scale)

    '''
    def eventFilter(self, object, event):
        return
    
        if event.type() == QEvent.Enter:
            self.status_frame.show()
            return True
        elif event.type() == QEvent.Leave:
            self.status_frame.hide()
        return False
    '''

    def _set_tray(self) -> None:
        """
        设置最小化托盘
        :return:
        """
        if self.tray is None:
            self.tray = SystemTray(self.StatMenu, self) #QSystemTrayIcon(self)
            self.tray.activated.connect(self._presence_tray_activated)
            self.tray.setIcon(QIcon(os.path.join(basedir, 'res/icons/icon.png')))
            self.tray.show()
        else:
            self.tray.setMenu(self.StatMenu)
            self.tray.show()

    def reset_size(self, setImg=True):
        #self.setFixedSize((max(self.pet_hp.width()+statbar_h,self.pet_conf.width)+self.margin_value)*max(1.0,settings.tunable_scale),
        #                  (self.margin_value+4*statbar_h+self.pet_conf.height)*max(1.0, settings.tunable_scale))
        canvas = getattr(self, "_sprite_canvas", None)
        canvas_w = canvas.width if canvas is not None and canvas.enabled else self.pet_conf.width
        canvas_h = canvas.height if canvas is not None and canvas.enabled else self.pet_conf.height
        base_extra = 0
        if self._perch.enabled and not self._minimal_desktop:
            base_extra = self._perch_base.height() + max(0, self.petlayout.spacing())
        status_extra = 0 if self._minimal_desktop else 2*statbar_h
        self.setFixedSize( max(1, int(max(self.tomato_time.width()+statbar_h,canvas_w*settings.tunable_scale))),
                           max(1, int(status_extra+canvas_h*settings.tunable_scale) + base_extra)
                         )
        self._perch_base.setFixedWidth(min(96, max(1, self.width()-12)))

        #self.label.setFixedWidth(self.width())

        # 初始位置
        #screen_geo = QDesktopWidget().availableGeometry() #QDesktopWidget().screenGeometry()
        screen_width = self.screen_width #screen_geo.width()
        work_height = self.screen_height #screen_geo.height()
        x = self.pos().x() + settings.current_anchor[0]
        if settings.set_fall:
            y = self.current_screen.topLeft().y() + work_height-self.height()+settings.current_anchor[1]
        else:
            y = self.pos().y() + settings.current_anchor[1]
        # make sure that for all stand png, png bottom is the ground
        #self.floor_pos = work_height-self.height()
        self.floor_pos = self.current_screen.topLeft().y() + work_height - self.height()
        self.move(x,y)
        self.move_sig.emit(self.pos().x()+self.width()//2, self.pos().y()+self.height())

        if setImg:
            self.set_img()
        self._perch.pin()
        self._position_compact_assistant()

    def set_img(self, *, reposition=True): #, img: QImage) -> None:
        """
        为窗体设置图片
        :param img: 图片
        :return:
        """
        # A docked sprite retains its fixed position through native action frames.
        if (reposition and not getattr(getattr(self, "_perch", None), "enabled", False)
                and settings.previous_anchor != settings.current_anchor):
            self.move(self.pos().x()-settings.previous_anchor[0]+settings.current_anchor[0],
                      self.pos().y()-settings.previous_anchor[1]+settings.current_anchor[1])

        source = settings.current_img
        wardrobe = getattr(self, "_wardrobe_renderer", None)
        painted = (wardrobe.compose(source, getattr(self, "_wardrobe_outfit", None))
                   if wardrobe is not None else source)
        canvas = getattr(self, "_sprite_canvas", None)
        if canvas is not None and canvas.enabled:
            # This runs on the *actual desktop pet*, not only R43 QA viewer.
            # All source QPixmaps remain unmodified, and the label has a
            # fixed canvas throughout every native action transition.
            drawn = canvas.render(source, settings.tunable_scale, painted=painted)
            self.label.setFixedSize(drawn.width(), drawn.height())
            self.label.setScaledContents(False)
            self.label.setPixmap(drawn)
        else:
            width_tmp = int(settings.current_img.width()*settings.tunable_scale)
            height_tmp = int(settings.current_img.height()*settings.tunable_scale)
            self.label.setFixedSize(width_tmp, height_tmp)
            self.label.setScaledContents(True)
            self.label.setPixmap(painted)
        # previous scaling soluton
        #self.label.resize(width_tmp, height_tmp)
        #self.label.setPixmap(QPixmap.fromImage(settings.current_img.scaled(width_tmp, height_tmp,
        #                                                                 aspectMode=Qt.KeepAspectRatio,
        #                                                                 mode=Qt.SmoothTransformation)))
        self.image = settings.current_img

    def _compensate_rewards(self):
        self.compensate_rewards.emit()
        # Note user if App updates available
        if settings.UPDATE_NEEDED:
            self.register_notification("system",
                                       self.tr("App update available! Please check System - Settings - Check Updates for detail."))

    def register_notification(self, note_type, message):
        self.setup_notification.emit(note_type, message)


    def register_bubbleText(self, bubble_dict:dict):
        self.setup_bubbleText.emit(bubble_dict, self.pos().x()+self.width()//2, self.pos().y()+self.height())

    def _process_greeting_mssg(self, bubble_dict:dict):
        self.bubble_manager.add_usertag(bubble_dict, 'end', send=True)

    def register_accessory(self, accs):
        self.setup_acc.emit(accs, self.pos().x()+self.width()//2, self.pos().y()+self.height())


    def _change_status(self, status, change_value, from_mod='Scheduler', send_note=False):
        # Inactive sprite roles must not collect scheduler HP/FV while a
        # Doro model is the visible pet. Explicit inventory interactions
        # still use the legacy sprite system until fully migrated.
        if from_mod == 'Scheduler' and self._doro_live2d_active:
            return
        # Check system status
        if from_mod == 'Scheduler' and is_system_locked() and settings.auto_lock:
            print("System locked, skip HP and FV changes")
            return
        if status not in ['hp','fv']:
            return
        elif status == 'hp':
            
            diff = self.pet_hp.updateValue(change_value, from_mod)

        elif status == 'fv':
            
            diff = self.pet_fv.updateValue(change_value, from_mod)

        if status == 'hp' and from_mod == 'inventory' and diff > 0:
            self._local_mood.positive(self.curr_pet_name, "feed")

        if send_note:

            if diff > 0:
                diff = '+%s'%diff
            elif diff < 0:
                diff = str(diff)
            else:
                return
            if status == 'hp':
                message = self.tr('Satiety') + " " f'{diff}'
            else:
                message = self.tr('Favorability') + " " f'{diff}' #'好感度 %s'%diff
            self.register_notification('status_%s'%status, message)
        
        # Periodically triggered events
        if status == 'hp' and from_mod == 'Scheduler': # avoid being called in both hp and fv
            # Random Bubble
            if random.uniform(0, 1) < settings.PP_BUBBLE:
                self.bubble_manager.trigger_scheduled()

            # Auto-Feed
            if settings.pet_data.hp <= settings.AUTOFEED_THRESHOLD*settings.HP_INTERVAL:
                self.autofeed.emit()

    def _hp_updated(self, hp):
        self.hp_updated.emit(hp)

    def _fv_updated(self, fv, fv_lvl):
        self.fv_updated.emit(fv, fv_lvl)


    def _record_growth_phase(self, status, timeleft):
        role = None if self._doro_live2d_active else self.curr_pet_name
        completed = self._growth_tracker.transition(status, timeleft, role)
        if completed is None:
            return
        try:
            if record_completion(settings.task_data, completed):
                self._local_mood.positive(completed.role, "focus")
                self.growth_feedback.emit(
                    "{} 获得 {} XP（完成计时）".format(completed.role, completed.minutes))
        except (OSError, GrowthError, TypeError, ValueError) as exc:
            self.growth_feedback.emit("成长记录未保存：" + str(exc))

    def _change_time(self, status, timeleft):
        self._record_growth_phase(status, timeleft)
        if status in ('tomato_start', 'tomato_rest', 'tomato_end',
                      'tomato_cencel', 'focus_start', 'focus_end',
                      'focus_cancel'):
            self.task_phase_changed.emit(status)
        if status not in ['tomato','tomato_start','tomato_rest','tomato_end',
                          'focus_start','focus','focus_end','tomato_cencel','focus_cancel']:
            return

        if status in ['tomato','tomato_rest','tomato_end','focus','focus_end']:
            self.taskUI_Timer_update.emit()

        if status == 'tomato_start':
            self.tomato_time.setMaximum(25)
            self.tomato_time.setValue(timeleft)
            self.tomato_time.setFormat('%s min'%(int(timeleft)))
            #self.tomato_window.newTomato()
        elif status == 'tomato_rest':
            self.tomato_time.setMaximum(5)
            self.tomato_time.setValue(timeleft)
            self.tomato_time.setFormat('%s min'%(int(timeleft)))
            self.single_pomo_done.emit()
        elif status == 'tomato':
            self.tomato_time.setValue(timeleft)
            self.tomato_time.setFormat('%s min'%(int(timeleft)))
        elif status == 'tomato_end':
            self.tomato_time.setValue(0)
            self.tomato_time.setFormat('')
            #self.tomato_window.endTomato()
            self.taskUI_task_end.emit()
        elif status == 'tomato_cencel':
            self.tomato_time.setValue(0)
            self.tomato_time.setFormat('')

        elif status == 'focus_start':
            if timeleft == 0:
                self.focus_time.setMaximum(1)
                self.focus_time.setValue(0)
                self.focus_time.setFormat('%s min'%(int(timeleft)))
            else:
                self.focus_time.setMaximum(timeleft)
                self.focus_time.setValue(timeleft)
                self.focus_time.setFormat('%s min'%(int(timeleft)))
        elif status == 'focus':
            self.focus_time.setValue(timeleft)
            self.focus_time.setFormat('%s min'%(int(timeleft)))
        elif status == 'focus_end':
            self.focus_time.setValue(0)
            self.focus_time.setMaximum(0)
            self.focus_time.setFormat('')
            #self.focus_window.endFocus()
            self.taskUI_task_end.emit()
        elif status == 'focus_cancel':
            self.focus_time.setValue(0)
            self.focus_time.setMaximum(0)
            self.focus_time.setFormat('')
        # Update on a real phase transition as well as on the low-frequency
        # timer, so a rest plan cannot linger into the next focus interval.
        if status not in ("focus", "tomato"):
            self._refresh_autonomy()

    def use_item(self, item_name):
        # Check if it's pet-required item
        if item_name == settings.required_item:
            reward_factor = settings.FACTOR_FEED_REQ
            self.close_bubble.emit('feed_required')
        else:
            reward_factor = 1

        # 食物
        if settings.items_data.item_dict[item_name]['item_type']=='consumable':
            self.workers['Animation'].pause()
            self.workers['Interaction'].start_interact('use_item', item_name)
            self.bubble_manager.trigger_bubble('feed_done')

        # 附件物品
        elif item_name in self.pet_conf.act_name or item_name in self.pet_conf.acc_name:
            self.workers['Animation'].pause()
            self.workers['Interaction'].start_interact('use_clct', item_name)

        # 对话物品
        elif settings.items_data.item_dict[item_name]['item_type']=='dialogue':
            if item_name in self.pet_conf.msg_dict:
                accs = {'name':'dialogue', 'msg_dict':self.pet_conf.msg_dict[item_name]}
                x = self.pos().x() #+self.width()//2
                y = self.pos().y() #+self.height()
                self.setup_acc.emit(accs, x, y)
                return

        # 系统附件物品
        elif item_name in self.sys_conf.acc_name:
            accs = self.sys_conf.accessory_act[item_name]
            x = self.pos().x()+self.width()//2
            y = self.pos().y()+self.height()
            self.setup_acc.emit(accs, x, y)
        
        # Subpet
        elif settings.items_data.item_dict[item_name]['item_type']=='subpet':
            pet_acc = {'name':'subpet', 'pet_name':item_name}
            x = self.pos().x()+self.width()//2
            y = self.pos().y()+self.height()
            self.setup_acc.emit(pet_acc, x, y)
            return

        else:
            pass

        # 鼠标挂件 - currently gave up :(
        '''
        elif item_name in self.sys_conf.mouseDecor:
            accs = {'name':'mouseDecor', 'config':self.sys_conf.mouseDecor[item_name]}
            x = self.pos().x()+self.width()//2
            y = self.pos().y()+self.height()
            self.setup_acc.emit(accs, x, y)
        '''
        
        # 使用物品 改变数值
        self._change_status('hp', 
                            int(settings.items_data.item_dict[item_name]['effect_HP']*reward_factor),
                            from_mod='inventory', send_note=True)
        
        if item_name in self.pet_conf.item_favorite:
            self._change_status('fv',
                                int(settings.items_data.item_dict[item_name]['effect_FV']*self.pet_conf.item_favorite[item_name]*reward_factor),
                                from_mod='inventory', send_note=True)

        elif item_name in self.pet_conf.item_dislike:
            self._change_status('fv', 
                                int(settings.items_data.item_dict[item_name]['effect_FV']*self.pet_conf.item_dislike[item_name]*reward_factor),
                                from_mod='inventory', send_note=True)

        else:
            self._change_status('fv', 
                                int(settings.items_data.item_dict[item_name]['effect_FV']*reward_factor),
                                from_mod='inventory', send_note=True)

    def _add_item_from_scheduler(self, n_items):
        # Scheduler's random rewards follow the VISIBLE pet. While Doro is
        # active its dedicated reward is the already persisted task coins,
        # not an extra random drop for a hidden legacy sprite character.
        if not self._doro_live2d_active:
            self.add_item(n_items)

    def add_item(self, n_items, item_names=[]):
        self.addItem_toInven.emit(n_items, item_names)

    def patpat(self):
        if self.click_count < 7:
            self._local_mood.positive(self.curr_pet_name, "pat")
        # 摸摸动画
        if self.click_count >= 7:
            self.bubble_manager.trigger_bubble("pat_frequent")
        elif self.workers['Interaction'].interact != 'patpat':
            if settings.focus_timer_on:
                self.bubble_manager.trigger_bubble("pat_focus")
            else:
                self.workers['Animation'].pause()
                self.workers['Interaction'].start_interact('patpat')

        # 概率触发浮动的心心
        prob_num_0 = random.uniform(0, 1)
        if prob_num_0 < sys_pp_heart:
            try:
                accs = self.sys_conf.accessory_act['heart']
            except:
                return
            x = QCursor.pos().x() #self.pos().x()+self.width()//2 + random.uniform(-0.25, 0.25) * self.label.width()
            y = QCursor.pos().y() #self.pos().y()+self.height()-0.8*self.label.height() + random.uniform(0, 1) * 10
            self.setup_acc.emit(accs, x, y)

        elif prob_num_0 < settings.PP_COIN:
            # Drop random amount of coins
            self.addCoins.emit(0)

        elif prob_num_0 > sys_pp_item:
            self.addItem_toInven.emit(1, [])
            #print('物品掉落！')

        if prob_num_0 > sys_pp_audio:
            #随机语音
            if random.uniform(0, 1) > 0.5:
                # This will be deprecated soon
                self.register_notification('random', '')
            else:
                self.bubble_manager.trigger_patpat_random()

    def item_drop_anim(self, item_name):
        if item_name == 'coin':
            accs = {"name":"item_drop", "item_image":[settings.items_data.coin['image']]}
        else:
            item = settings.items_data.item_dict[item_name]
            accs = {"name":"item_drop", "item_image":[item['image']]}
        x = self.pos().x()+self.width()//2 + random.uniform(-0.25, 0.25) * self.label.width()
        y = self.pos().y()+self.height()-self.label.height()
        self.setup_acc.emit(accs, x, y)



    def quit(self) -> None:
        """
        关闭窗口, 系统退出
        :return:
        """
        self._autonomy_timer.stop()
        self._close_companion_room()
        self._companion_group.clear()
        settings.pet_data.save_data()
        settings.pet_data.frozen()
        self.stop_thread('Animation')
        self.stop_thread('Interaction')
        self.stop_thread("Scheduler")
        self.stopAllThread.emit()
        self.close()
        sys.exit()

    def stop_thread(self, module_name):
        self.workers[module_name].kill()
        self.threads[module_name].terminate()
        self.threads[module_name].wait()
        #self.threads[module_name].wait()

    def follow_mouse_act(self):
        sender = self.sender()
        if settings.onfloor == 0:
            return
        if sender.text()==self.tr("Follow Cursor"):
            sender.setText(self.tr("Stop Follow"))
            self.MouseTracker = MouseMoveManager()
            self.MouseTracker.moved.connect(self.update_mouse_position)
            self.get_positions('mouse')
            self.workers['Animation'].pause()
            self.workers['Interaction'].start_interact('followTarget', 'mouse')
        else:
            sender.setText(self.tr("Follow Cursor"))
            self.MouseTracker._listener.stop()
            self.workers['Interaction'].stop_interact()

    def get_positions(self, object_name):

        main_pos = [int(self.pos().x() + self.width()//2), int(self.pos().y() + self.height() - self.label.height())]

        if object_name == 'mouse':
            self.send_positions.emit(main_pos, self.mouse_pos)

    def update_mouse_position(self, x, y):
        self.mouse_pos = [x, y]

    def stop_trackMouse(self):
        self.start_follow_mouse.setText(self.tr("Follow Cursor"))
        self.MouseTracker._listener.stop()

    '''
    def fall_onoff(self):
        #global set_fall
        sender = self.sender()
        if settings.set_fall==1:
            sender.setText(self.tr("Don't Drop"))
            sender.setIcon(QIcon(os.path.join(basedir,'res/icons/off.svg')))
            settings.set_fall=0
        else:
            sender.setText(self.tr("Allow Drop"))
            sender.setIcon(QIcon(os.path.join(basedir,'res/icons/on.svg')))
            settings.set_fall=1
    '''

    def _show_controlPanel(self):
        self.show_controlPanel.emit()

    def _show_dashboard(self):
        self.show_dashboard.emit()

    '''
    def show_compday(self):
        sender = self.sender()
        if sender.text()=="显示陪伴天数":
            acc = {'name':'compdays', 
                   'height':self.label.height(),
                   'message': "这是%s陪伴你的第 %i 天"%(settings.petname,settings.pet_data.days)}
            sender.setText("关闭陪伴天数")
            x = self.pos().x() + self.width()//2
            y = self.pos().y() + self.height() - self.label.height() - 20 #*settings.size_factor
            self.setup_acc.emit(acc, x, y)
            self.showing_comp = 1
        else:
            sender.setText("显示陪伴天数")
            self.setup_acc.emit({'name':'compdays'}, 0, 0)
            self.showing_comp = 0
    '''

    def show_tomato(self):
        if self.tomato_window.isVisible():
            self.tomato_window.hide()

        else:
            self.tomato_window.move(max(self.current_screen.topLeft().y(),self.pos().x()-self.tomato_window.width()//2),
                                    max(self.current_screen.topLeft().y(),self.pos().y()-self.tomato_window.height()))
            self.tomato_window.show()

        '''
        elif self.tomato_clock.text()=="取消番茄时钟":
            self.tomato_clock.setText("番茄时钟")
            self.workers['Scheduler'].cancel_tomato()
            self.tomatoicon.hide()
            self.tomato_time.hide()
        '''

    def run_tomato(self, nt):
        self.workers['Scheduler'].add_tomato(n_tomato=int(nt))
        self.tomatoicon.show()
        self.tomato_time.show()
        settings.focus_timer_on = True

    def cancel_tomato(self):
        self.workers['Scheduler'].cancel_tomato()

    def change_tomato_menu(self):
        self.tomatoicon.hide()
        self.tomato_time.hide()
        settings.focus_timer_on = False

    
    def show_focus(self):
        if self.focus_window.isVisible():
            self.focus_window.hide()
        
        else:
            self.focus_window.move(max(self.current_screen.topLeft().y(),self.pos().x()-self.focus_window.width()//2),
                                   max(self.current_screen.topLeft().y(),self.pos().y()-self.focus_window.height()))
            self.focus_window.show()


    def run_focus(self, task, hs, ms):
        if task == 'range':
            if hs<=0 and ms<=0:
                return
            self.workers['Scheduler'].add_focus(time_range=[hs,ms])
        elif task == 'point':
            self.workers['Scheduler'].add_focus(time_point=[hs,ms])
        self.focusicon.show()
        self.focus_time.show()
        settings.focus_timer_on = True

    def pause_focus(self, state):
        if state: # 暂停
            self.workers['Scheduler'].pause_focus()
        else: # 继续
            self.workers['Scheduler'].resume_focus(int(self.focus_time.value()), int(self.focus_time.maximum()))


    def cancel_focus(self):
        self.workers['Scheduler'].cancel_focus(int(self.focus_time.maximum()-self.focus_time.value()))

    def change_focus_menu(self):
        self.focusicon.hide()
        self.focus_time.hide()
        settings.focus_timer_on = False


    def show_remind(self):
        if self.remind_window.isVisible():
            self.remind_window.hide()
        else:
            self.remind_window.move(max(self.current_screen.topLeft().y(),self.pos().x()-self.remind_window.width()//2),
                                    max(self.current_screen.topLeft().y(),self.pos().y()-self.remind_window.height()))
            self.remind_window.show()

    ''' Reminder function deleted from v0.3.7
    def run_remind(self, task_type, hs=0, ms=0, texts=''):
        if task_type == 'range':
            self.workers['Scheduler'].add_remind(texts=texts, time_range=[hs,ms])
        elif task_type == 'point':
            self.workers['Scheduler'].add_remind(texts=texts, time_point=[hs,ms])
        elif task_type == 'repeat_interval':
            self.workers['Scheduler'].add_remind(texts=texts, time_range=[hs,ms], repeat=True)
        elif task_type == 'repeat_point':
            self.workers['Scheduler'].add_remind(texts=texts, time_point=[hs,ms], repeat=True)
    '''

    def show_inventory(self):
        if self.inventory_window.isVisible():
            self.inventory_window.hide()
        else:
            self.inventory_window.move(max(self.current_screen.topLeft().y(), self.pos().x()-self.inventory_window.width()//2),
                                    max(self.current_screen.topLeft().y(), self.pos().y()-self.inventory_window.height()))
            self.inventory_window.show()
            #print(self.inventory_window.size())

    '''
    def show_settings(self):
        if self.setting_window.isVisible():
            self.setting_window.hide()
        else:
            #self.setting_window.move(max(self.current_screen.topLeft().y(), self.pos().x()-self.setting_window.width()//2),
            #                        max(self.current_screen.topLeft().y(), self.pos().y()-self.setting_window.height()))
            #self.setting_window.resize(800,800)
            self.setting_window.show()
    '''

    '''
    def show_settingstest(self):
        self.settingUI = SettingMainWindow()
        
        if sys.platform == 'win32':
            self.settingUI.setWindowFlags(
                Qt.FramelessWindowHint | Qt.SubWindow | Qt.WindowStaysOnTopHint | Qt.NoDropShadowWindowHint)
        else:
            self.settingUI.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.NoDropShadowWindowHint)
        self.settingUI.setAttribute(QtCore.Qt.WA_TranslucentBackground)
        cardShadowSE = QtWidgets.QGraphicsDropShadowEffect(self.settingUI)
        cardShadowSE.setColor(QColor(189, 167, 165))
        cardShadowSE.setOffset(0, 0)
        cardShadowSE.setBlurRadius(20)
        self.settingUI.setGraphicsEffect(cardShadowSE)
        
        self.settingUI.show()
    '''

    def runAnimation(self):
        # Create thread for Animation Module
        self.threads['Animation'] = QThread()
        self.workers['Animation'] = Animation_worker(self.pet_conf)
        self.workers['Animation'].moveToThread(self.threads['Animation'])

        # Connect signals and slots
        self.threads['Animation'].started.connect(self.workers['Animation'].run)
        self.workers['Animation'].sig_setimg_anim.connect(self.set_img)
        self.workers['Animation'].sig_move_anim.connect(self._move_customized)
        self.workers['Animation'].sig_move_native_gait.connect(self._move_native_gait)
        self.workers['Animation'].sig_repaint_anim.connect(self.repaint)
        self.workers['Animation'].acc_regist.connect(self.register_accessory)

        # Start the thread
        self.threads['Animation'].start()
        self.threads['Animation'].setTerminationEnabled()


    def hpchange(self, hp_tier, direction):
        self.workers['Animation'].hpchange(hp_tier, direction)
        self.hptier_changed_main_note.emit(hp_tier, direction)
        #self._update_statusTitle(hp_tier)

    def fvchange(self, fv_lvl):
        if fv_lvl == -1:
            self.fvlvl_changed_main_note.emit(fv_lvl)
        else:
            self.workers['Animation'].fvchange(fv_lvl)
            self.fvlvl_changed_main_note.emit(fv_lvl)
            self.fvlvl_changed_main_inve.emit(fv_lvl)
            self._update_fvlock()
            self.lvl_badge.set_level(fv_lvl)
        self.refresh_acts.emit()
        self.bubble_manager.trigger_bubble(bb_type="fv_lvlup")

    def runInteraction(self):
        # Create thread for Interaction Module
        self.threads['Interaction'] = QThread()
        self.workers['Interaction'] = Interaction_worker(self.pet_conf)
        self.workers['Interaction'].moveToThread(self.threads['Interaction'])

        # Connect signals and slots
        self.workers['Interaction'].sig_setimg_inter.connect(self.set_img)
        self.workers['Interaction'].sig_move_inter.connect(self._move_customized)
        self.workers['Interaction'].sig_act_finished.connect(self.resume_animation)
        self.workers['Interaction'].sig_interact_note.connect(self.register_notification)
        self.workers['Interaction'].acc_regist.connect(self.register_accessory)
        self.workers['Interaction'].query_position.connect(self.get_positions)
        self.workers['Interaction'].stop_trackMouse.connect(self.stop_trackMouse)
        self.send_positions.connect(self.workers['Interaction'].receive_pos)

        # Start the thread
        self.threads['Interaction'].start()
        self.threads['Interaction'].setTerminationEnabled()

    def runScheduler(self):
        # Create thread for Scheduler Module
        self.threads['Scheduler'] = QThread()
        self.workers['Scheduler'] = Scheduler_worker()
        self.workers['Scheduler'].moveToThread(self.threads['Interaction'])

        # Connect signals and slots
        self.threads['Scheduler'].started.connect(self.workers['Scheduler'].run)
        self.workers['Scheduler'].sig_settext_sche.connect(self.register_notification) #_set_dialogue_dp)
        self.workers['Scheduler'].sig_setact_sche.connect(self._show_act)
        self.workers['Scheduler'].sig_setstat_sche.connect(self._change_status)
        self.workers['Scheduler'].sig_focus_end.connect(self.change_focus_menu)
        self.workers['Scheduler'].sig_tomato_end.connect(self.change_tomato_menu)
        self.workers['Scheduler'].sig_settime_sche.connect(self._change_time)
        self.workers['Scheduler'].sig_addItem_sche.connect(self._add_item_from_scheduler)
        self.workers['Scheduler'].sig_setup_bubble.connect(self._process_greeting_mssg)

        # Start the thread
        self.threads['Scheduler'].start()
        self.threads['Scheduler'].setTerminationEnabled()



    def _set_character_motion_enabled(self, enabled):
        """User-controlled opt-out for authored role animations that already move."""
        enabled = bool(enabled)
        if getattr(self, "_motion_enabled", True) == enabled:
            return
        was_hover = getattr(self, "_motion_style", GROUND).kind == "hover"
        self._motion_enabled = enabled
        self._configure_character_motion()
        if was_hover and not enabled and settings.onfloor != 0 and not self._perch.enabled:
            self.move(self.pos().x(), int(self.floor_pos +
                                         settings.current_anchor[1]))

    def _configure_character_motion(self):
        """Reset character-specific motion without replacing animation workers."""
        self._motion_timer.stop()
        self._hover_offset = 0
        self._motion_style = (style_for(self.curr_pet_name)
                              if getattr(self, "_motion_enabled", True) else GROUND)
        if self._motion_style.kind == "hover" and not self._perch.enabled:
            # Only positioning changes. Real hover sprites/gesture clips must
            # be supplied separately by a licensed character role.
            lift = self._motion_style.ground_lift(settings.tunable_scale)
            floor = self.floor_pos + settings.current_anchor[1]
            target = min(self.pos().y(), floor - lift)
            target = max(self.current_screen.topLeft().y() - self.height() // 2,
                         target)
            self.move(self.pos().x(), int(target))
            self._motion_elapsed.start()
            self._motion_timer.start()

    def _hover_motion_tick(self):
        if (self._perch.enabled or self._motion_style.kind != "hover" or self.is_follow_mouse
                or settings.draging or settings.onfloor == 0
                or not self.isVisible()):
            return
        next_offset = self._motion_style.bob_at(
            self._motion_elapsed.elapsed() / 1000.0)
        delta = next_offset - self._hover_offset
        if not delta:
            return
        pos = self.pos()
        target_y = pos.y() + delta
        target_y = min(target_y, self.floor_pos +
                       settings.current_anchor[1] -
                       self._motion_style.ground_lift(settings.tunable_scale))
        x, y = self.limit_in_screen(pos.x(), target_y, on_action=True)
        actual_delta = int(y - pos.y())
        self._hover_offset += actual_delta
        if actual_delta:
            self.move(int(x), int(y))

    def _move_native_gait(self, plus_x, plus_y):
        """Only the scheduler-confirmed left/right native gait gets pace boost."""
        if getattr(self, "_motion_style", GROUND).kind == "quadruped":
            plus_x = self._motion_style.dx(
                plus_x, on_floor=settings.onfloor != 0,
                dragging=self.is_follow_mouse or bool(settings.draging))
        self._move_customized(plus_x, plus_y)

    def _move_customized(self, plus_x, plus_y):
        if self._perch.enabled:
            return

        #print(act_list)
        #direction, frame_move = str(act_list[0]), float(act_list[1])
        pos = self.pos()
        new_x = pos.x() + plus_x
        new_y = pos.y() + plus_y

        # 正在下落的情况，可以切换屏幕
        if settings.onfloor == 0:
            # 落地情况
            if new_y > self.floor_pos+settings.current_anchor[1]:
                settings.onfloor = 1
                new_x, new_y = self.limit_in_screen(new_x, new_y)
            # 在空中
            else:
                anim_area = QRect(self.pos() + QPoint(self.width()//2-self.label.width()//2, 
                                                      self.height()-self.label.height()), 
                                  QSize(self.label.width(), self.label.height()))
                intersected = self.current_screen.intersected(anim_area)
                area = intersected.width() * intersected.height() / self.label.width() / self.label.height()
                if area > 0.5:
                    pass
                    #new_x, new_y = self.limit_in_screen(new_x, new_y)
                else:
                    switched = False
                    for screen in settings.screens:
                        if screen.geometry() == self.current_screen:
                            continue
                        intersected = screen.geometry().intersected(anim_area)
                        area_tmp = intersected.width() * intersected.height() / self.label.width() / self.label.height()
                        if area_tmp > 0.5:
                            self.switch_screen(screen)
                            switched = True
                    if not switched:
                        new_x, new_y = self.limit_in_screen(new_x, new_y)

        # 正在做动作的情况，局限在当前屏幕内
        else:
            new_x, new_y = self.limit_in_screen(new_x, new_y, on_action=True)

        if self._motion_style.kind == "hover" and settings.onfloor != 0:
            hover_floor = (self.floor_pos + settings.current_anchor[1] -
                           self._motion_style.ground_lift(settings.tunable_scale))
            new_y = min(new_y, hover_floor)
        self.move(int(new_x), int(new_y))


    def switch_screen(self, screen):
        self.current_screen = screen.geometry()
        settings.current_screen = screen
        self.screen_geo = screen.availableGeometry() #screenGeometry()
        self.screen_width = self.screen_geo.width()
        self.screen_height = self.screen_geo.height()
        self.floor_pos = self.current_screen.topLeft().y() + self.screen_height -self.height()


    def limit_in_screen(self, new_x, new_y, on_action=False):
        # 超出当前屏幕左边界
        if new_x+self.width()//2 < self.current_screen.topLeft().x():
            #surpass_x = 'Left'
            new_x = self.current_screen.topLeft().x()-self.width()//2
            if not on_action:
                settings.dragspeedx = -settings.dragspeedx * settings.SPEED_DECAY
                settings.fall_right = not settings.fall_right

        # 超出当前屏幕右边界
        elif new_x+self.width()//2 > self.current_screen.topLeft().x() + self.screen_width:
            #surpass_x = 'Right'
            new_x = self.current_screen.topLeft().x() + self.screen_width-self.width()//2
            if not on_action:
                settings.dragspeedx = -settings.dragspeedx * settings.SPEED_DECAY
                settings.fall_right = not settings.fall_right

        # 超出当前屏幕上边界
        if new_y+self.height()-self.label.height()//2 < self.current_screen.topLeft().y():
            #surpass_y = 'Top'
            new_y = self.current_screen.topLeft().y() + self.label.height()//2 - self.height()
            if not on_action:
                settings.dragspeedy = abs(settings.dragspeedy) * settings.SPEED_DECAY

        # 超出当前屏幕下边界
        elif new_y > self.floor_pos+settings.current_anchor[1]:
            #surpass_y = 'Bottom'
            new_y = self.floor_pos+settings.current_anchor[1]

        return new_x, new_y


    def _show_native_gesture_picker(self):
        """Play original unused role action immediately on the desktop pet."""
        from tools.native_gesture_catalog import native_gesture_catalog
        available = native_gesture_catalog(self.pet_conf)
        if not available or settings.draging or self.is_follow_mouse:
            return
        choices = {
            f"{name} · {info['frames']} 帧 × {info['repeats']} 次"
            f" · {info['duration_seconds']} 秒": name
            for name, info in available.items()
        }
        selected, accepted = QInputDialog.getItem(
            self, self.tr("角色专属原画动作"),
            self.tr("选择已内置的原作者动作；播放一次后返回日常桌宠动画。"),
            list(choices), 0, False)
        if not accepted or selected not in choices:
            return
        self.workers['Animation'].pause()
        if self.workers['Interaction'].start_interact(
                'native_action', choices[selected]) is False:
            self.workers['Animation'].resume()

    def _show_act(self, act_name):
        self.workers['Animation'].pause()
        self.workers['Interaction'].start_interact('actlist', act_name)
    '''
    def _show_acc(self, acc_name):
        self.workers['Animation'].pause()
        self.workers['Interaction'].start_interact('anim_acc', acc_name)
    '''
    def _set_defaultAct(self, act_name):

        if act_name == settings.defaultAct[self.curr_pet_name]:
            settings.defaultAct[self.curr_pet_name] = None
            settings.save_settings()
            for action in self.defaultAct_menu.menuActions():
                if action.text() == act_name:
                    action.setIcon(QIcon(os.path.join(basedir, 'res/icons/dot.png')))
        else:
            for action in self.defaultAct_menu.menuActions():
                if action.text() == settings.defaultAct[self.curr_pet_name]:
                    action.setIcon(QIcon(os.path.join(basedir, 'res/icons/dot.png')))
                elif action.text() == act_name:
                    action.setIcon(QIcon(os.path.join(basedir, 'res/icons/dotfill.png'))) #os.path.join(basedir, 'res/icons/check_icon.png')))

            settings.defaultAct[self.curr_pet_name] = act_name
            settings.save_settings()


    def resume_animation(self):
        self.workers['Animation'].resume()
    
    def _mightEventTrigger(self):
        # Update date
        settings.pet_data.update_date()
        # Update companion days
        daysText = self.tr(" (Fed for ") + str(settings.pet_data.days) +\
                   self.tr(" days)")
        self.daysLabel.setText(daysText)




def _load_all_pic(pet_name: str) -> dict:
    """
    加载宠物所有动作图片
    :param pet_name: 宠物名称
    :return: {动作编码: 动作图片}
    """
    img_dir = os.path.join(basedir, 'res/role/{}/action/'.format(pet_name))
    images = os.listdir(img_dir)
    return {image.split('.')[0]: _get_q_img(img_dir + image) for image in images}

def _get_q_img(img_path: str) -> QPixmap:
    """
    将图片路径加载为 QPixmap
    :param img_path: 图片路径
    :return: QPixmap
    """
    #image = QImage()
    image = QPixmap()
    image.load(img_path)
    return image

def _build_act(name: str, parent: QObject, act_func, icon=None) -> Action:
    """
    构建改变菜单动作
    :param pet_name: 菜单动作名称
    :param parent 父级菜单
    :param act_func: 菜单动作函数
    :return:
    """
    if icon:
        act = Action(icon, name, parent)
    else:
        act = Action(name, parent)
    act.triggered.connect(lambda: act_func(name))
    return act

def _build_act_param(name: str, param: str, parent: QObject, act_func) -> Action:
    """
    构建改变菜单动作
    :param pet_name: 菜单动作名称
    :param parent 父级菜单
    :param act_func: 菜单动作函数
    :return:
    """
    act = Action(name, parent)
    act.triggered.connect(lambda: act_func(param))
    return act


