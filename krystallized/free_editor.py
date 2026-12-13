"""Layer commands and canvas gestures for the workspace and template editor."""
from __future__ import annotations

import copy
from dataclasses import replace
import math
from pathlib import Path

from PySide6.QtCore import Qt,QStandardPaths,QRectF,QPointF
from PySide6.QtGui import QPen,QColor
from PySide6.QtWidgets import (QApplication,QFileDialog,QDialog,QInputDialog,QLineEdit,QMessageBox,
                               QFormLayout,QDialogButtonBox)

from .background import MEDIA, VIDEO_EXTENSIONS, framing, set_media
from .catalog import make,restyle
from .crop_dialog import pick_background
from .composition import POSE,MAX_LAYERS,STYLES,new_id
from .compositor import read_picture
from .studio_widgets import ACCENT,BG


class LayerCommands:
    def element(self, uid=None):
        return next((item for item in self.scene.composition or () if item.uid==(uid or self.selected)),None)

    def current_pose(self):
        item=self.element()
        return item.pose(self.position/self.duration) if item is not None else None

    def free_shortcut(self,action):
        if action == "save" and self.scene_inspector.isVisible():
            self.scene_inspector.keyframe("save")
            return
        if self.busy or isinstance(QApplication.focusWidget(),QLineEdit):
            return
        if action!="save" and not self.editing:
            self.notify("需要增删或调整图层顺序时，点击画布上方的「编辑模板」。")
            return
        if action=="add":
            if not self.left.isVisible():
                self.expanded=self.hide_layers=False
                self.arrange()
            self.layer_stack.add_menu()
        elif action=="save":
            self.keyframe("save")
        else:
            self.layer_action(action)

    def insert(self,item):
        if not self.editing:
            return
        if len(self.scene.composition)>=MAX_LAYERS:
            self.notify(f"最多可添加 {MAX_LAYERS} 层。")
            return
        self.remember()
        item=replace(item,uid=new_id(),visible=True,locked=False)
        layers=self.scene.composition
        index=len(layers)
        if item.kind=="background":
            index=max((j+1 for j,e in enumerate(layers) if e.kind=="background"),default=0)
        layers.insert(index,item)
        self.select(item.uid)
        self.sync()

    @property
    def library_folder(self):
        return Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation))/"components"

    def add_element(self,kind,style=None):
        if style:
            self.insert(make(kind,style))
        else:
            self.open_library(kind)

    def open_library(self,kind=None):
        from .gallery import Gallery
        item=self.element() if kind is None else None
        if not self.editing or (kind is None and (not item or item.locked)):
            return
        self.pause()
        d=Gallery(self,kind or item.kind,current=item,folder=self.library_folder)
        if not d.exec():
            d.deleteLater()
            return
        look=copy.deepcopy(d.choice)
        resize, user=d.resize_to_fit, d.is_user
        d.deleteLater()
        if look is None:
            return
        if look.kind == "background" and look.style in MEDIA and not look.image:
            if not item or not item.image or item.style != look.style:
                info = pick_background(self, look.style, ratio=self.background_ratio(item if item and not resize else look))
                if not info:
                    return
                set_media(look, *info)
        elif look.kind == "image" and not look.image and not (item and item.image):
            look.image = self.image_pick()
            if not look.image:
                return
        if item is None:
            self.insert(look)
        else:
            new=restyle(item,look,resize)
            if user:
                new.text=look.text
                new.opacity=look.opacity
            self.remember()
            idx=self.scene.composition.index(item)
            self.scene.composition[idx]=new
            self.release_unused_backdrop(item)
            self.inspector.select(0)
            self.sync()

    def release_unused_backdrop(self, old):
        if old.native=="background" and not any(n.native=="background" for n in self.scene.composition):
            self.scene.fx.background="cover"
            self.scene.fx.image=""

    def save_component(self):
        from .gallery import store_look
        item=self.element()
        if not item or item.native:
            return
        text,ok=QInputDialog.getText(self,"存为组件预设","预设名称",text=item.name)
        if not ok or not text.strip():
            return
        try:
            store_look(self.library_folder,item,text.strip()[:64])
            self.notify("已保存。可在此类组件的预设库中复用。")
        except (OSError,ValueError) as exc:
            QMessageBox.warning(self,"预设保存失败",str(exc))

    def image_pick(self):
        name,_=QFileDialog.getOpenFileName(self,"导入图片","","图片 (*.png *.jpg *.jpeg *.webp *.bmp)")
        if name:
            try:
                read_picture(name)
                return name
            except (OSError,ValueError) as exc:
                QMessageBox.warning(self,"图片无法读取",str(exc))
        return ""

    def background_ratio(self, item):
        pose = item.pose(self.position / self.duration)
        return 16 * pose.width / (9 * pose.height)

    def choose_image(self, *, reframe=False, kind=None):
        item = self.element()
        if item is None or item.locked:
            return
        if item.native:
            self.change_background(kind, reframe=reframe)
            return
        if item.kind == "background":
            info = pick_background(self, kind, current=item if reframe else None, ratio=self.background_ratio(item))
            if info:
                self.remember()
                set_media(item, *info)
            self.sync()
            return
        if item.kind == "image" and reframe and item.image:
            info = pick_background(self, "image", current=item, ratio=self.background_ratio(item))
            if info:
                self.remember()
                item.style = "fill"
                for key, value in info[2].items():
                    setattr(item, key, value)
                self.sync()
            return
        name = self.image_pick()
        if name:
            self.remember()
            item.image = name
            item.media_fit, item.media_x, item.media_y, item.media_zoom = "fill", .5, .5, 1.
            self.sync()

    def metadata(self):
        d=QDialog(self)
        d.setWindowTitle("曲目信息")
        box=QFormLayout(d)
        fields=[QLineEdit(value) for value in (self.song.track.title,self.song.track.artist)]
        for caption,edit in zip(("曲名","艺术家"),fields):
            edit.setMinimumSize(265,34)
            box.addRow(caption,edit)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(d.accept)
        buttons.rejected.connect(d.reject)
        box.addRow(buttons)
        if d.exec():
            self.remember()
            self.song.track.title,self.song.track.artist=(e.text() for e in fields)
            self.sync()
        d.deleteLater()

    def reorder(self,uid,index):
        if not self.editing:
            return
        item=self.element(uid)
        layers=self.scene.composition
        if item and 0<=index<len(layers) and index!=layers.index(item):
            self.remember()
            layers.remove(item)
            layers.insert(index,item)
            self.selected=item.uid
            self.sync()

    def layer_action(self,action,uid=None):
        if not self.editing and action not in ("visibility","lock","reset"):
            return
        item=self.element(uid)
        layers=self.scene.composition
        if action=="blank":
            self.remember()
            from .templates import Template
            from .layout import theme_preset
            safe=self.scene.fx.safe_area_debug
            self.scene=theme_preset()
            self.scene.fx.safe_area_debug=safe
            self.scene.composition=[]
            self.template=Template("新模板", self.output_scene())
            self.selected=""
        elif not item:
            return
        else:
            j=layers.index(item)
            if action=="rename":
                name,ok=QInputDialog.getText(self,"重命名图层","图层名称",text=item.name)
                if not ok or not name.strip():
                    return
                self.remember()
                item.name=name.strip()[:64]
            elif action in ("up","down"):
                self.reorder(item.uid,j+(1 if action=="up" else -1))
                return
            elif action=="duplicate":
                if len(layers)>=MAX_LAYERS:
                    self.notify("图层数量已达上限。")
                    return
                self.remember()
                node=replace(copy.deepcopy(item),uid=new_id(),locked=False,name=item.name[:58]+" 副本")
                for pose in [node,*node.keys]:
                    pose.x=min(1.,pose.x+.022)
                    pose.y=min(1.,pose.y+.036)
                layers.insert(j+1,node)
                self.selected=node.uid
            elif action=="delete":
                self.remember()
                layers.pop(j)
                self.release_unused_backdrop(item)
                if self.selected==item.uid:
                    self.selected=layers[min(j,len(layers)-1)].uid if layers else ""
            elif action in ("lock","visibility"):
                self.remember()
                if action=="lock":
                    item.locked=not item.locked
                else:
                    item.visible=not item.visible
            elif action=="reset" and not item.locked:
                self.remember()
                original=self.initial_layer(item)
                if original is not None:
                    layers[j]=copy.deepcopy(original)
                    if original.native=="background":
                        fx=self.template.defaults.fx
                        self.scene.fx.background,self.scene.fx.image=fx.background,fx.image
                        for key, value in framing(fx).items():
                            setattr(self.scene.fx, key, value)
                        self.scene.sync_backdrop()
                else:
                    layers[j]=replace(make(item.kind,item.style), uid=item.uid, image=item.image,
                                      text=item.text, visible=item.visible)
            elif action=="convert" and self.editing and item.native and not item.locked:
                self.remember()
                old=copy.copy(item)
                item.native=""
                self.release_unused_backdrop(old)
                self.notify("已切换到通用样式。可用 Ctrl+Z 恢复主题外观。")
        self.sync()

    def set_colors(self,one,two):
        item=self.element()
        if item and not item.locked and not item.native:
            self.remember()
            item.color,item.color2=one,two
            self.sync()

    def set_property(self,key,value,coalesce=False):
        item=self.element()
        if not item or item.locked:
            return
        if item.native and key not in (*POSE,"driver","target","amount"):
            return
        if key=="style" and (not self.editing or value not in STYLES[item.kind]):
            return
        if key=="count":
            value=int(value)
        if key == "style" and item.kind == "background" and value in MEDIA:
            video = Path(item.image).suffix.lower() in VIDEO_EXTENSIONS
            if not item.image or video != (value == "video"):
                self.choose_image(kind=value)
                return
        if key=="driver" and value=="drums" and self.drum_path is None:
            self.notify("请在下方「鼓轨」菜单中选择「导入已有鼓轨」。")
        self.remember((item.uid,key) if coalesce else None)
        if key in POSE and item.keys:
            self.set_pose({key:value})
        else:
            setattr(item,key,value)
        if not coalesce:
            self.inspector.sync()
            self.layer_stack.sync()
        self.redraw()

    def set_pose(self,values):
        item=self.element()
        if not item or item.locked:
            return
        if item.keys:
            values=replace(self.current_pose(),**values)
            item.record(self.position/self.duration,values,.5/60/self.duration)
        else:
            for k,v in values.items():
                setattr(item,k,v)
        self.inspector.sync_values()
        self.redraw()

    def keyframe(self,action):
        item=self.element()
        if item is None or item.locked:
            return
        self.pause()
        duration=self.duration
        times=[k.at*duration for k in item.keys]
        if action in ("prev","next"):
            more=[t for t in times if (t-self.position)*(1 if action=="next" else -1)>.5/60]
            if more:
                self.jump(more[0] if action=="next" else more[-1])
            return
        self.remember()
        pose=self.current_pose()
        if action=="save":
            item.record(self.position/duration,pose,.5/60/duration)
        else:
            item.keys=[k for k in item.keys if action!="clear" and abs(k.at*duration-self.position)>.5/60]
            if not item.keys:
                for name in POSE:
                    setattr(item,name,getattr(pose,name))
        self.layer_stack.sync()
        self.inspector.sync_values()
        self.redraw()


def _rotate(x,y,theta):
    return x*math.cos(theta)-y*math.sin(theta),x*math.sin(theta)+y*math.cos(theta)


class LayerCanvas:
    def draw_selection(self,p,v):
        e=self.studio.current_pose()
        if e is None or not e.visible or e.locked:
            return
        p.save()
        p.setClipRect(v)
        p.translate(v.topLeft()+QPointF(e.x*v.width(),e.y*v.height()))
        p.rotate(e.angle)
        w,h=e.width*v.width()*e.scale,e.height*v.height()*e.scale
        p.setPen(QPen(QColor(ACCENT),1.15))
        p.drawRect(QRectF(-w/2,-h/2,w,h))
        p.drawLine(QPointF(0,-h/2),QPointF(0,-h/2-20))
        p.setBrush(QColor(ACCENT))
        p.setPen(QPen(QColor(BG),1))
        p.drawEllipse(QPointF(0,-h/2-20),4.5,4.5)
        for x,y in [(w/2,h/2),(w/2,0),(0,h/2)]:
            p.drawRect(QRectF(x-4,y-4,8,8))
        p.restore()

    def press_free(self,event,point):
        s,v=self.studio,self.viewport()
        w,h=v.width(),v.height()
        chosen=None
        self.drag=None
        e=s.current_pose()
        mode="move"
        if e and e.visible and not e.locked:
            u,b=_rotate(point.x()-e.x*w,point.y()-e.y*h,-math.radians(e.angle))
            x,y=w*e.width*e.scale/2,h*e.height*e.scale/2
            if s.handles:
                for key,dx,dy in (("scale",x,y),("width",x,0),("height",0,y),("angle",0,-y-20)):
                    if math.hypot(u-dx,b-dy)<=10:
                        mode=key
                        chosen=e
                        break
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                chosen=e
        if not chosen:
            # Full-frame atmosphere layers stay selectable from the stack.
            candidates=(node.pose(s.position/s.duration) for node in reversed(s.scene.composition))
            hits=[z for z in candidates if z.contains(point.x(),point.y(),(w,h))]
            chosen=next((q for q in hits if q.native!="grid" and q.kind not in ("background","particles","light")),
                        hits[0] if hits else None)
        if chosen:
            s.select(chosen.uid)
            if mode!="move":
                s.inspector.select(1)
            self.drag=mode,point,copy.copy(chosen)
            self.moved=False
        else:
            s.handles=False
            self.update()

    def move_free(self,event):
        s,v=self.studio,self.viewport()
        if not self.drag:
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            return
        mode,start,e=self.drag
        if e.uid!=s.selected:
            return
        point=event.position()-v.topLeft()
        delta=point-start
        if not self.moved:
            if delta.manhattanLength()<2:
                return
            self.moved=True
            s.remember()
        w,h=v.width(),v.height()
        u,b=point.x()-e.x*w,point.y()-e.y*h
        dx,dy=_rotate(u,b,-math.radians(e.angle))
        if mode=="move":
            values={"x":max(0,min(1,e.x+delta.x()/w)),"y":max(0,min(1,e.y+delta.y()/h))}
        elif mode=="scale":
            values={"scale":max(.1,min(3,2*math.hypot(u,b)/max(1,math.hypot(e.width*w,e.height*h))))}
        elif mode=="angle":
            angle=math.degrees(math.atan2(u,-b))
            if event.modifiers()&Qt.KeyboardModifier.ShiftModifier:
                angle=round(angle/15)*15
            values={"angle":angle}
        else:
            length=abs(dx/w) if mode=="width" else abs(dy/h)
            values={mode:max(.01,min(2,length*2/e.scale))}
        s.set_pose(values)
