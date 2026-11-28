"""Native Qt room with original vector furniture and real role art."""
from time import monotonic

from PySide6.QtCore import Qt,QRectF,QPointF,QTimer,Signal
from PySide6.QtGui import QColor,QPainter,QPen,QBrush,QPixmap,QPolygonF,QFont
from PySide6.QtWidgets import (QComboBox,QDialog,QDialogButtonBox,QHBoxLayout,QLabel,
                               QListWidget,QPushButton,QVBoxLayout,QWidget)

from .room_state import (COLS,ROWS,THEMES,FURNITURE,RoomError,default_room,read_room,
                         place,remove_at,owned_collectibles,set_display,save_room)
from .exploration import ROUTES,ExplorationError
from .growth import GrowthError
from .companion_assets import CompanionError,load_idle,installed_roles

W,H = 720,420
GRID = QRectF(36,132,648,180)


def _color(value):
    return QColor(value)


class RoomCanvas(QWidget):
    cell_clicked = Signal(int,int)

    def __init__(self,room,arts,parent=None):
        super().__init__(parent)
        self.room = room
        self.arts = tuple(arts)
        self.editing = True
        self.start = monotonic()
        self._background = None
        self._owned = {}
        self._frames = {}
        self.setMinimumSize(420,245)
        self.setMouseTracking(False)
        self._timer = QTimer(self)
        self._timer.setInterval(150)
        self._timer.timeout.connect(self.update)

    def showEvent(self,event):
        super().showEvent(event)
        if self.arts:
            self._timer.start()

    def hideEvent(self,event):
        self._timer.stop()
        super().hideEvent(event)

    def set_room(self,room,owned):
        self.room = room
        self._owned = owned
        self._background = None
        self.update()

    def _viewport(self):
        scale = min(self.width()/W,self.height()/H)
        return ((self.width()-W*scale)/2,(self.height()-H*scale)/2,scale)

    def mousePressEvent(self,event):
        if self.editing and event.button()==Qt.MouseButton.LeftButton:
            x,y,scale = self._viewport()
            point = QPointF((event.position().x()-x)/scale,(event.position().y()-y)/scale)
            if GRID.contains(point):
                col = min(COLS-1,int((point.x()-GRID.x())/(GRID.width()/COLS)))
                row = min(ROWS-1,int((point.y()-GRID.y())/(GRID.height()/ROWS)))
                self.cell_clicked.emit(col,row)
                event.accept()
                return
        super().mousePressEvent(event)

    @staticmethod
    def _rect(p,x,y,w,h,color,r=0,stroke=None):
        p.setPen(QPen(_color(stroke),1.5) if stroke else Qt.PenStyle.NoPen)
        p.setBrush(QBrush(_color(color)))
        p.drawRoundedRect(QRectF(x,y,w,h),r,r)

    @staticmethod
    def _ellipse(p,x,y,w,h,color):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(_color(color)))
        p.drawEllipse(QRectF(x,y,w,h))

    def _furniture(self,p,item,x,y):
        # Authored vector primitives are independent decorative assets, not
        # third-party sprite edits. Furniture fits one editable cell.
        rect,ellipse = self._rect,self._ellipse
        ellipse(p,x-41,y+19,82,10,"#40795d50")
        if item=="sofa":
            rect(p,x-43,y-23,86,41,"#72949a",9,"#4e7078")
            rect(p,x-33,y-14,66,29,"#a8c4c3",7)
            rect(p,x-45,y-5,13,26,"#6f9297",5)
            rect(p,x+32,y-5,13,26,"#6f9297",5)
            rect(p,x-35,y+12,70,9,"#547a82",3)
        elif item=="desk":
            rect(p,x-40,y-12,80,10,"#8c6551",3)
            rect(p,x-33,y-2,7,24,"#7c5847",2)
            rect(p,x+26,y-2,7,24,"#7c5847",2)
            rect(p,x-20,y-22,22,10,"#d7b465",2)
            rect(p,x+9,y-25,20,13,"#f0e4cc",2)
        elif item=="lamp":
            rect(p,x-3,y-21,6,42,"#7a6b61",2)
            rect(p,x-19,y+18,38,5,"#8b7867",2)
            p.setBrush(_color("#efd48d"))
            p.setPen(QPen(_color("#c2a96b"),1.3))
            p.drawPolygon(QPolygonF([QPointF(x-13,y-31),QPointF(x+13,y-31),
                                     QPointF(x+21,y-9),QPointF(x-21,y-9)]))
        elif item=="plant":
            rect(p,x-14,y+1,28,21,"#c58b72",4,"#9c6654")
            for dx,dy,w,h in ((-22,-23,23,20),(0,-29,21,25),(-10,-39,20,29),
                              (7,-12,24,14),(-26,-9,24,13)):
                ellipse(p,x+dx,y+dy,w,h,"#719b70")
            rect(p,x-3,y-13,6,17,"#4d7650",2)
        elif item=="shelf":
            rect(p,x-42,y-30,84,53,"#a37d64",4,"#71594b")
            rect(p,x-35,y-23,70,38,"#e8d5ba",3)
            rect(p,x-35,y+1,70,3,"#a37d64")
            refs = [entry for entry in self.room["display"]
                    if (entry["role"],entry["route"]) in self._owned]
            for i,entry in enumerate(refs):
                self._token(p,entry["route"],x-23+i*23,y-12,8)
            rect(p,x-30,y+6,15,6,"#c29a79",2)
            rect(p,x+5,y+6,19,6,"#8ea5a7",2)
        elif item=="rug":
            ellipse(p,x-46,y-15,92,35,"#b57e78")
            ellipse(p,x-39,y-10,78,25,"#e7bbac")
            ellipse(p,x-21,y-5,42,15,"#d59a8c")

    def _token(self,p,route,x,y,r):
        if route=="park":
            self._ellipse(p,x-r,y-r,r*2,r*2,"#709d65")
            p.setPen(QPen(_color("#e0ead1"),1.3))
            p.drawLine(QPointF(x-r*.55,y+r*.55),QPointF(x+r*.55,y-r*.55))
        elif route=="library":
            self._rect(p,x-r*.5,y-r,r,2*r,"#7289be",2)
            self._rect(p,x-r*.3,y-r*.7,r*.6,r*.23,"#f0df9f",1)
        else:
            self._ellipse(p,x-r,y-r,2*r,2*r,"#dcae62")
            self._ellipse(p,x-r*.45,y-r*.45,r*.9,r*.9,"#f9e4a4")

    def _make_background(self):
        theme=THEMES[self.room["theme"]]
        pix=QPixmap(W,H)
        pix.fill(_color(theme[1]))
        p=QPainter(pix)
        try:
            p.setRenderHint(QPainter.RenderHint.Antialiasing,True)
            self._rect(p,0,116,W,H-116,theme[2])
            self._rect(p,0,113,W,8,theme[3])
            # Wall and timber floor, with a small window.
            self._rect(p,290,16,140,87,"#adbec5",8,theme[4])
            self._rect(p,298,24,124,70,"#8facc8" if self.room["theme"]=="night" else "#c5e2e8",5)
            self._ellipse(p,381,31,20,20,"#fff1bb")
            self._rect(p,357,24,5,70,theme[4])
            self._rect(p,298,57,124,4,theme[4])
            p.setPen(QPen(_color(theme[3]),1))
            for yy in range(139,H,40):
                p.drawLine(QPointF(0,yy),QPointF(W,yy))
            cw,ch=GRID.width()/COLS,GRID.height()/ROWS
            if self.editing:
                p.setPen(QPen(_color(theme[3]),1,Qt.PenStyle.DashLine))
                p.setBrush(Qt.BrushStyle.NoBrush)
                for row in range(ROWS):
                    for col in range(COLS):
                        p.drawRect(QRectF(GRID.x()+col*cw,GRID.y()+row*ch,cw,ch))
            # Rugs are always under other objects. All furniture uses cell order.
            order=sorted(self.room["furniture"].items(),key=lambda pair:(pair[0]!="rug",pair[1][1],pair[1][0]))
            for item,(col,row) in order:
                self._furniture(p,item,GRID.x()+(col+.5)*cw,GRID.y()+(row+.5)*ch)
            p.setPen(_color(theme[4]))
            p.setFont(QFont("",11))
            p.drawText(QRectF(12,9,240,25),Qt.AlignmentFlag.AlignLeft,theme[0])
        finally:
            p.end()
        return pix

    def paintEvent(self,event):
        if self._background is None:
            self._background=self._make_background()
        p=QPainter(self)
        try:
            p.fillRect(self.rect(),_color("#292d36"))
            x,y,scale=self._viewport()
            p.translate(x,y)
            p.scale(scale,scale)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform,True)
            p.drawPixmap(0,0,self._background)
            now=monotonic()
            for i,art in enumerate(self.arts):
                index=int(max(0.,now-self.start)/art.refresh)%len(art.frames)
                cached=self._frames.get(art.role)
                if cached is None or cached[0]!=index:
                    source=art.frames[index]
                    painted=art.renderer.compose(source,art.outfit)
                    picture=art.canvas.render(source,1,painted=painted)
                    picture=picture.scaled(106,100,Qt.AspectRatioMode.KeepAspectRatio,
                                           Qt.TransformationMode.SmoothTransformation)
                    self._frames[art.role]=(index,picture)
                else:
                    picture=cached[1]
                cx=W*(i+1)/(len(self.arts)+1)
                self._ellipse(p,cx-28,391,56,10,"#4f6a5149")
                p.drawPixmap(round(cx-picture.width()/2),390-picture.height(),picture)
                p.setFont(QFont("",9))
                p.setPen(_color(THEMES[self.room["theme"]][4]))
                p.drawText(QRectF(cx-85,399,170,18),Qt.AlignmentFlag.AlignCenter,art.role[:25])
        finally:
            p.end()

    def release(self):
        self._timer.stop()
        self.arts=()
        self._frames.clear()
        self._background=None


class RoomDialog(QDialog):
    def __init__(self,store,root,roles,group_arts=(),parent=None,*,collection_roles=None):
        super().__init__(parent)
        self.setWindowTitle("我的房间")
        self.resize(760,640)
        self._store=store
        self._roles=tuple(dict.fromkeys(roles))[:3]
        # A shared home should keep all installed roles' earned collections
        # even if their owners are not currently in the visiting ensemble.
        catalogue = self._roles if collection_roles is None else collection_roles
        self._collection_roles=tuple(installed_roles(root,catalogue,None))
        self.saved=False
        self._valid=True
        notes=[]
        try:
            self.room=read_room(store().taskData)
        except (RoomError,OSError,TypeError,ValueError) as exc:
            self.room=default_room()
            self._valid=False
            notes.append(str(exc))
        try:
            self.owned=owned_collectibles(store().taskData,self._collection_roles)
        except (GrowthError,ExplorationError,OSError,TypeError,ValueError) as exc:
            self.owned={}
            notes.append("收藏暂不可用："+str(exc))
        arts=[]
        shared={art.role:art for art in group_arts}
        for role in self._roles[:3]:
            try:
                arts.append(shared.get(role) or load_idle(root,role,store().taskData))
            except (CompanionError,OSError,RuntimeError,ValueError,TypeError) as exc:
                notes.append(role+"：无法加载默认动作")
        layout=QVBoxLayout(self)
        self.canvas=RoomCanvas(self.room,arts,self)
        layout.addWidget(self.canvas,1)
        self.canvas.set_room(self.room,self.owned)
        row=QHBoxLayout()
        row.addWidget(QLabel("主题"))
        self.theme=QComboBox()
        for key,theme in THEMES.items():
            self.theme.addItem(theme[0],key)
        self.theme.setCurrentIndex(self.theme.findData(self.room["theme"]))
        row.addWidget(self.theme)
        row.addWidget(QLabel("家具"))
        self.furniture=QComboBox()
        for key,name in FURNITURE.items():
            self.furniture.addItem(name,key)
        self.furniture.addItem("移除家具","remove")
        row.addWidget(self.furniture,1)
        self.preview_button=QPushButton("隐藏布置网格")
        self.preview_button.setCheckable(True)
        self.preview_button.toggled.connect(self._toggle_preview)
        row.addWidget(self.preview_button)
        layout.addLayout(row)
        hint=QLabel("选择家具后点击房间网格放置或交换；所有家具免费，仅改变外观。")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        row=QHBoxLayout()
        self.collection=QComboBox()
        for (role,route),count in sorted(self.owned.items()):
            self.collection.addItem("{} · {} ×{}".format(role,ROUTES[route].collectible,count),(role,route))
        row.addWidget(self.collection,1)
        self.add_display=QPushButton("展示收藏")
        self.add_display.setEnabled(bool(self.owned))
        self.add_display.clicked.connect(self._add_display)
        row.addWidget(self.add_display)
        self.remove_display=QPushButton("移除选中展示")
        self.remove_display.clicked.connect(self._remove_display)
        row.addWidget(self.remove_display)
        layout.addLayout(row)
        self.display=QListWidget()
        self.display.setFixedHeight(82)
        layout.addWidget(self.display)
        self.status=QLabel("；".join(notes) if notes else "布置仅为预览，保存后生效。")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel)
        self.save_button=buttons.button(QDialogButtonBox.StandardButton.Save)
        self.save_button.setText("保存房间")
        self.save_button.setEnabled(self._valid)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.theme.currentIndexChanged.connect(self._change_theme)
        self.canvas.cell_clicked.connect(self._place)
        self._sync_display()

    def _refresh(self):
        self.canvas.set_room(self.room,self.owned)
        self._sync_display()

    def _change_theme(self,*_args):
        self.room["theme"]=self.theme.currentData()
        self._refresh()

    def _toggle_preview(self,enabled):
        self.canvas.editing=not enabled
        self.preview_button.setText("显示布置网格" if enabled else "隐藏布置网格")
        self._refresh()

    def _place(self,col,row):
        item=self.furniture.currentData()
        try:
            self.room=(remove_at(self.room,col,row) if item=="remove"
                       else place(self.room,item,col,row))
            self._refresh()
        except RoomError as exc:
            self.status.setText(str(exc))

    def _sync_display(self):
        self.display.clear()
        for entry in self.room["display"]:
            key=(entry["role"],entry["route"])
            count=self.owned.get(key)
            self.display.addItem("{} · {} {}".format(entry["role"],ROUTES[entry["route"]].collectible,
                                  "×"+str(count) if count else "（已不可用）"))
        self.remove_display.setEnabled(bool(self.room["display"]))

    def _add_display(self):
        key=self.collection.currentData()
        if key is None:
            return
        try:
            self.room=set_display(self.room,key[0],key[1],self.owned)
            self._refresh()
        except RoomError as exc:
            self.status.setText(str(exc))

    def _remove_display(self):
        row=self.display.currentRow()
        if 0<=row<len(self.room["display"]):
            self.room["display"].pop(row)
            self._refresh()

    def _save(self):
        if not self._valid:
            return
        try:
            self.room=save_room(self._store(),self.room,self._collection_roles)
        except (RoomError,GrowthError,ExplorationError,OSError,TypeError,ValueError) as exc:
            self.status.setText("房间未保存："+str(exc))
            return
        self.saved=True
        self.accept()

    def done(self,code):
        self.canvas.release()
        super().done(code)
