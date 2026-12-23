"""On-demand local panels for Caelestia. No clipboard listener."""
import sys
# Reuse an existing panel without importing the GUI stack a second time.
if __name__=="__main__" and sys.argv[1:]==["shelf"]:
    import subprocess
    if subprocess.run(["/usr/bin/busctl","--user","--auto-start=no","--timeout=1s","call",
                       "local.caelestia.shelf","/Panel","local.caelestia.Panel","Close"],
                      stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode==0:
        sys.exit(0)
import os, json, re, hashlib, subprocess, mimetypes, tempfile
from pathlib import Path
from PySide6.QtCore import (Qt,QSize,QUrl,QMimeData,QTimer,QObject,Signal,Slot,Property,ClassInfo,
                            QBuffer,QIODevice,QByteArray,QFileInfo)
from PySide6.QtGui import (QImageReader,QPixmap,QDrag,QShortcut,QKeySequence,QIcon,QColor)
from PySide6.QtWidgets import (QApplication,QWidget,QVBoxLayout,QHBoxLayout,QListWidget,QListWidgetItem,
    QPushButton,QLabel,QPlainTextEdit,QLineEdit,QFileIconProvider,QAbstractItemView,QFrame,QSlider)
from PySide6.QtDBus import QDBusConnection,QDBusInterface
HOME=Path.home()
STATE=HOME/'.local/state/caelestia'
PINS=STATE/'clipboard-favorites'
SHELF=Path(os.environ['XDG_RUNTIME_DIR'])/'caelestia-shelf.json'
BUS='org.gnome.NautilusPreviewer'
OBJ='/org/gnome/NautilusPreviewer'
ROLE='org.gnome.NautilusPreviewer2'
def atomic(path, data):
    path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as tmp:
        tmp.write(data)
    os.replace(tmp.name,path)

def colors():
    roles=json.loads(Path(__file__).with_name('tools-theme.json').read_text())
    try: scheme=json.loads((STATE/'scheme.json').read_text())['colours']
    except (OSError,ValueError,KeyError): scheme={}
    return {k:'#'+scheme.get(v[0],v[1]).lstrip('#') for k,v in roles.items()}

def theme(app):
    c=colors()
    app.setStyle('Fusion')
    app.setStyleSheet('''
    QWidget{background:%(base)s;color:%(ink)s;font-family:"Noto Sans","Noto Sans CJK SC";font-size:14px}
    QLabel{background:transparent}
    QLabel#title{font-size:19px;font-weight:700}
    QLabel#hint{color:%(soft)s;font-size:12px}
    QLabel#badge{color:%(accent)s;font-weight:600}
    QPushButton,QLineEdit,QListWidget,QPlainTextEdit,QFrame#paper{background:%(box)s;border:none;border-radius:12px;padding:9px}
    QPushButton{padding:8px 14px;font-weight:500}
    QPushButton:hover,QPushButton:checked,QListWidget::item:hover{background:%(selected)s;color:%(onSelected)s}
    QPushButton#main{background:%(accent)s;color:%(onAccent)s}
    QPushButton:disabled{background:%(box)s;color:%(soft)s}
    QListWidget::item{padding:9px;border-radius:8px}
    QListWidget::item:selected{background:%(selected)s;color:%(onSelected)s}
    QLineEdit{padding:11px 15px}
    QPlainTextEdit,QLineEdit{selection-background-color:%(selected)s;selection-color:%(onSelected)s}
    QScrollBar:vertical{width:6px;background:transparent}
    QScrollBar::handle:vertical{background:%(soft)s;border-radius:3px;min-height:18px}
    QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0}
    '''%c)

def label(t='',name=''):
    w=QLabel(t); w.setTextFormat(Qt.PlainText); w.setObjectName(name)
    return w

def button(t,fn,primary=False):
    b=QPushButton(t); b.clicked.connect(fn)
    if primary:b.setObjectName('main')
    return b

def row(layout):
    r=QHBoxLayout();r.setSpacing(9);layout.addLayout(r)
    return r

def image(source,w,h):
    rd=QImageReader(source);rd.setAutoTransform(True)
    size=rd.size()
    if not size.isValid() or size.width()*size.height()>80000000:return QPixmap()
    if size.width()>w or size.height()>h:rd.setScaledSize(size.scaled(QSize(w,h),Qt.KeepAspectRatio))
    return QPixmap.fromImage(rd.read())

class Panel(QWidget):
    def __init__(self,title,sz,sliding=False):
        super().__init__()
        self.setWindowFlag(Qt.FramelessWindowHint)
        self.setWindowTitle(title)
        space=QApplication.primaryScreen().availableGeometry()
        self.setFixedSize(min(sz[0],space.width()-24),min(sz[1],space.height()-24))
        if sliding:
            self.content=QWidget(self)
            self.content.setObjectName('shelfContent')
            self.content.setStyleSheet('QWidget#shelfContent{background:transparent}')
            self.content.resize(self.size())
        self.v=QVBoxLayout(self.content if sliding else self)
        self.v.setContentsMargins(20,16,20,18);self.v.setSpacing(12)
        top=row(self.v);self.title=label(title,'title');top.addWidget(self.title,1)
        self.badge=label('','badge');top.addWidget(self.badge)
        top.addWidget(button('×',self.close))
        self.key('Esc',self.close)
    def key(self,key,fn):
        k=QShortcut(QKeySequence(key),self);k.activated.connect(fn)
    def mousePressEvent(self,e):
        if e.button()==Qt.LeftButton and e.position().y()<58:self.windowHandle().startSystemMove()
        else:super().mousePressEvent(e)

from PySide6.QtCore import QRectF, QPointF, QRect, QThreadPool, QRunnable
from PySide6.QtGui import QPainter, QPainterPath, QPen, QFont, QFontMetrics, QBrush
from PySide6.QtWidgets import QStyledItemDelegate, QStyle, QFileDialog

def pen(color,width=1.5):
    p=QPen(color,width)
    p.setCapStyle(Qt.RoundCap)
    p.setJoinStyle(Qt.RoundJoin)
    return p

def typeface(size,weight=500):
    f=QFont('Noto Sans CJK SC')
    f.setPixelSize(size)
    f.setWeight(QFont.Weight.DemiBold if weight>=600 else QFont.Weight.Normal)
    return f

def folder(p,c,x,y,zoom=1.0,active=False):
    p.save()
    p.translate(x,y)
    p.scale(zoom,zoom)
    p.setPen(Qt.NoPen)
    back=QPainterPath()
    back.moveTo(0,13);back.quadTo(0,6,7,6);back.lineTo(21,6)
    back.cubicTo(27,6,27,13,33,13);back.lineTo(59,13)
    back.quadTo(66,13,66,20);back.lineTo(66,46);back.lineTo(0,46)
    back.closeSubpath()
    p.fillPath(back,c['folder'])
    for dx,angle,col in [(9,-11,'mint'),(18,7,'ink')]:
        p.save()
        p.translate(dx+20,17 if not active else 11);p.rotate(angle)
        p.setBrush(c[col]);p.drawRoundedRect(QRectF(-20,-14,40,33),4,4)
        p.setPen(pen(c['folder'],2))
        p.drawLine(-13,-6,5,-6);p.drawLine(-13,0,11,0)
        p.restore()
    p.setBrush(c['accent']);p.drawRoundedRect(QRectF(0,21,66,35),7,7)
    p.setPen(pen(c['onAccent'],2.4))
    p.drawLine(33,31,33,45);p.drawLine(27,39,33,45);p.drawLine(39,39,33,45)
    p.restore()

def fileSize(n):
    for unit in ['B','KB','MB','GB','TB']:
        if n<1024 or unit=='TB':
            return (str(n) if unit=='B' else f'{n:.1f}')+' '+unit
        n/=1024

class Thumbnails(QObject):
    ready=Signal(str,object)

class Thumb(QRunnable):
    def __init__(self,path,signals):
        super().__init__();self.path=path;self.signals=signals
    def run(self):
        rd=QImageReader(self.path);rd.setAutoTransform(True)
        if bytes(rd.format()).lower() not in (b'png',b'jpg',b'jpeg',b'webp',b'gif',b'bmp',b'avif'):return
        size=rd.size()
        if not size.isValid() or size.width()*size.height()>48000000:return
        rd.setScaledSize(size.scaled(QSize(112,112),Qt.KeepAspectRatio))
        pic=rd.read()
        if not pic.isNull():
            try:self.signals.ready.emit(self.path,pic)
            except RuntimeError:pass

def textLine(p,rect,s,c,size,weight=500,align=Qt.AlignLeft):
    f=typeface(size,weight);p.setFont(f);p.setPen(c)
    p.drawText(rect,align|Qt.AlignVCenter,QFontMetrics(f).elidedText(s,Qt.ElideMiddle,rect.width()))

class Card(QStyledItemDelegate):
    def __init__(self,view):
        super().__init__(view);self.view=view
    def sizeHint(self,opt,idx):return QSize(160,68)
    def paint(self,p,opt,idx):
        p.save();p.setRenderHint(QPainter.Antialiasing)
        c=self.view.c
        r=opt.rect.adjusted(0,0,-1,-6)
        selected=bool(opt.state & QStyle.State_Selected)
        hover=bool(opt.state & QStyle.State_MouseOver)
        p.setPen(pen(c['accent'],1.2) if selected else Qt.NoPen)
        p.setBrush(c['selected' if selected else 'box' if hover else 'tile'])
        p.drawRoundedRect(QRectF(r).adjusted(1,1,-1,-1),14,14)
        path=idx.data(Qt.UserRole)
        info,meta=self.view.meta[path]
        x=r.left()+12;y=r.top()+10
        box=QRect(x,y,42,42)
        p.setPen(Qt.NoPen);p.setBrush(c['box' if not hover else 'base'])
        p.drawRoundedRect(box,10,10)
        pic=self.view.thumbs.get(path)
        if pic is not None:
            p.save()
            shape=QPainterPath();shape.addRoundedRect(QRectF(box),10,10)
            p.setClipPath(shape)
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            side=min(pic.width(),pic.height())
            p.drawImage(box,pic,QRect((pic.width()-side)//2,(pic.height()-side)//2,side,side));p.restore()
        elif info=='目录':
            folder(p,c,x+6,y+7,.45)
        else:
            textLine(p,box,info,c['mint'],11,600,Qt.AlignHCenter)
        width=r.width()-110
        textLine(p,QRect(x+54,y,width,21),idx.data(),c['ink'],14,600)
        textLine(p,QRect(x+54,y+22,width,18),meta,c['soft'],11)
        px=r.right()-23;py=r.center().y()
        p.setPen(pen(c['accent' if hover else 'soft'],1.5))
        p.drawLine(px-4,py-4,px+4,py+4);p.drawLine(px-4,py+4,px+4,py-4)
        p.restore()

class FileList(QListWidget):
    def __init__(self,owner):
        super().__init__()
        self.owner=owner;self.c=owner.c;self.hot=False
        self.meta={};self.thumbs={};self.loaded=set()
        self.signals=Thumbnails(self);self.signals.ready.connect(self.thumbnail)
        self.pool=QThreadPool(self);self.pool.setMaxThreadCount(2)
        self.setAcceptDrops(True);self.setDragEnabled(True);self.setDropIndicatorShown(False)
        self.setDragDropMode(QAbstractItemView.DragDrop);self.setDefaultDropAction(Qt.CopyAction)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setStyleSheet('QListWidget{background:transparent;border:0;padding:0;outline:0}')
        self.setItemDelegate(Card(self));self.setMouseTracking(True)
        self.setUniformItemSizes(True)
        self.verticalScrollBar().valueChanged.connect(self.loadVisible)
    def loadVisible(self,*args):
        if not self.owner.options.get("thumbs",True):return
        start=max(0,self.indexAt(self.viewport().rect().topLeft()).row())
        for i in range(start,min(self.count(),start+8)):
            path=self.item(i).data(Qt.UserRole)
            if path in self.loaded:continue
            if Path(path).suffix.lower() in {'.jpg','.jpeg','.webp','.png','.gif','.avif','.bmp'} and os.path.isfile(path):
                self.loaded.add(path);self.pool.start(Thumb(path,self.signals))
    def thumbnail(self,path,pic):
        if path in self.meta:
            self.thumbs[path]=pic;self.viewport().update()
    def paintEvent(self,e):
        if self.count() and not self.hot:return super().paintEvent(e)
        p=QPainter(self.viewport());p.setRenderHint(QPainter.Antialiasing)
        c=self.c;r=self.viewport().rect()
        outline=pen(c['accent' if self.hot else 'line'],1.6)
        if not self.hot:outline.setDashPattern([4,4])
        p.setPen(outline);p.setBrush(c['selected' if self.hot else 'tile'])
        p.drawRoundedRect(QRectF(r).adjusted(2,2,-2,-2),18,18)
        x=r.width()//2;y=r.height()//2
        folder(p,c,x-33,y-65,1,self.hot)
        textLine(p,QRect(0,y+5,r.width(),26),'松开即可暂存' if self.hot else '把文件或文件夹拖到这里',c['ink'],16,600,Qt.AlignHCenter)
        textLine(p,QRect(0,y+35,r.width(),23),'原文件留在原处' if self.hot else '切换工作区后，直接拖出即可复制',c['soft'],12,500,Qt.AlignHCenter)
        p.end()
    def mousePressEvent(self,e):
        i=self.indexAt(e.position().toPoint())
        if e.button()==Qt.LeftButton and i.isValid() and e.position().x()>self.viewport().width()-40:
            self.owner.discard([i.data(Qt.UserRole)]);e.accept();return
        super().mousePressEvent(e)
    def dragEnterEvent(self,e):
        if e.source()!=self and e.mimeData().hasUrls() and e.possibleActions() & Qt.CopyAction:
            e.setDropAction(Qt.CopyAction);e.accept()
            if not self.hot:self.hot=True;self.viewport().update()
        else:e.ignore()
    def dragMoveEvent(self,e):self.dragEnterEvent(e)
    def dragLeaveEvent(self,e):
        self.hot=False;self.viewport().update();e.accept()
    def dropEvent(self,e):
        self.dragEnterEvent(e);self.hot=False;self.viewport().update()
        if e.isAccepted():self.owner.add([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile() and u.host() in ('','localhost')])
    def startDrag(self,actions):
        urls=[QUrl.fromLocalFile(i.data(Qt.UserRole)) for i in self.selectedItems() if Path(i.data(Qt.UserRole)).exists()]
        if not urls:return
        data=QMimeData();data.setUrls(urls);drag=QDrag(self);drag.setMimeData(data)
        pm=self.viewport().grab(self.visualItemRect(self.selectedItems()[0]))
        drag.setPixmap(pm.scaledToWidth(230,Qt.SmoothTransformation));drag.setHotSpot(pm.rect().topLeft())
        drag.exec(Qt.CopyAction)

def attach_shelf(window):
    """Give only the shelf a layer role before the first Wayland map."""
    if QApplication.platformName() != 'wayland':
        return False
    from PySide6.QtQml import QQmlComponent, QQmlEngine
    window.winId()
    engine=QQmlEngine(window)
    component=QQmlComponent(engine)
    component.setData(b"""
import QtQml
import org.kde.layershell as LS
QtObject {
    required property var panel
    property bool configured: false
    Component.onCompleted: {
        const layer = panel.LS.Window
        layer.scope = "caelestia-shelf"
        layer.anchors = LS.Window.AnchorTop | LS.Window.AnchorLeft
        layer.layer = LS.Window.LayerOverlay
        layer.exclusionZone = 0
        layer.wantsToBeOnActiveScreen = true
        layer.keyboardInteractivity = LS.Window.KeyboardInteractivityOnDemand
        layer.activateOnShow = false
        configured = true
    }
}
""", QUrl())
    obj=component.createWithInitialProperties({'panel':window.windowHandle()})
    if not obj or not obj.property('configured'):
        print(component.errorString(),file=sys.stderr)
        return False
    window._layer=(engine,component,obj)
    return True

class Shelf(Panel):
    def __init__(self):
        super().__init__('文件暂存岛',(450,376),sliding=True)
        from PySide6.QtCore import QElapsedTimer,QEasingCurve
        self.readOptions()
        self.restWidth=self.width()
        # Caelestia bar/popouts/ClipWrapper.qml (Anim.DefaultSpatial) and Content.qml.
        def curve(x1,y1,x2,y2):
            c=QEasingCurve(QEasingCurve.BezierSpline)
            c.addCubicBezierSegment(QPointF(x1,y1),QPointF(x2,y2),QPointF(1,1))
            return c
        self.gentle=QEasingCurve(QEasingCurve.OutCubic)
        self.spatial=curve(.38,1.21,.22,1)
        self.slowEffects=curve(.34,.88,.34,1)
        self.defaultEffects=curve(.34,.8,.34,1)
        self.alpha=1.
        self.progress=1.
        self.edge=self.width()
        self.opening=True
        self.clock=QElapsedTimer()
        from PySide6.QtCore import QEvent
        from PySide6.QtWidgets import QGraphicsOpacityEffect
        self.updateType=QEvent.UpdateRequest
        self.moving=False
        self.fade=QGraphicsOpacityEffect(self.content)
        self.fade.setEnabled(False)
        self.content.setGraphicsEffect(self.fade)
        self.idle=QTimer(self)
        self.idle.setSingleShot(True)
        self.idle.timeout.connect(QApplication.quit)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.docked=False
        self.c={k:QColor(v) for k,v in colors().items()}
        self.setObjectName('shelf')
        self.v.setContentsMargins(18,16,38,36);self.v.setSpacing(11)
        top=self.v.itemAt(0).layout()
        top.setSpacing(10)
        close=top.itemAt(2).widget();close.setFixedSize(30,30);close.setToolTip('关闭，保留暂存内容')
        close.setStyleSheet('padding:0;border-radius:15px;font-size:18px')
        self.badge.setStyleSheet('font-size:12px')
        self.files=FileList(self);self.v.addWidget(self.files,1)
        foot=row(self.v)
        self.hint=label('仅本次登录有效','hint')
        foot.addWidget(self.hint,1)
        self.clearBtn=button('清空',self.clear);self.clearBtn.setToolTip('清空暂存列表，保留原文件')
        foot.addWidget(self.clearBtn)
        self.addBtn=button('＋  添加文件',self.pick,True);foot.addWidget(self.addBtn)
        self.files.itemSelectionChanged.connect(self.selection)
        self.key('Delete',self.remove)
        self.items=[]
        try:self.add(json.loads(SHELF.read_text()))
        except (ValueError,OSError):self.refresh()
    def readOptions(self):
        try:self.options=json.loads(Path(__file__).with_name("desktop-preferences.json").read_text())
        except (OSError,ValueError):self.options={}

    def dock(self):
        self.docked=attach_shelf(self)
        if self.docked:
            # Extra transparent space accommodates overshoot without resizing the layer mid-frame.
            self.setFixedWidth(self.restWidth+round(self.restWidth*.025))
            self.windowHandle().installEventFilter(self)
            self.frame(0.)

    def frame(self,amount,alpha=0.):
        from PySide6.QtGui import QRegion
        self.progress=amount
        self.alpha=max(0.,min(1.,alpha))
        self.fade.setOpacity(self.alpha)
        edge=round(self.restWidth*amount)
        if edge!=self.edge:
            self.edge=edge
            self.content.move(edge-self.restWidth,0)
            self.windowHandle().setMask(QRegion(self.outline().toFillPolygon().toPolygon()) if edge>2 else QRegion(0,0,1,1))
        self.update()

    def animate(self,opening):
        self.opening=opening
        self.origin=self.progress
        self.initialAlpha=self.alpha
        self.duration=max(95,500*self.options.get("tempo",100)/100*abs(int(opening)-self.origin)**0.5)
        self.clock.invalidate()
        self.moving=True
        self.fade.setEnabled(True)
        self.windowHandle().requestUpdate()

    def eventFilter(self,obj,event):
        if self.moving and event.type()==self.updateType and obj==self.windowHandle():
            self.tick()
        return super().eventFilter(obj,event)

    def tick(self):
        if not self.clock.isValid():
            if self.opening and not self.windowHandle().isExposed():
                self.windowHandle().requestUpdate()
                return
            self.clock.start()
        t=min(1.,self.clock.nsecsElapsed()/(self.duration*1000000))
        distance=(self.spatial if self.options.get("bounce",True) else self.gentle).valueForProgress(t)
        fade=self.slowEffects if self.opening else self.defaultEffects
        opacity=fade.valueForProgress(min(1.,t*self.duration/(300 if self.opening else 200)))
        # ClipWrapper stops showing the panel as soon as its width reaches zero.
        position=max(0.,self.origin+(int(self.opening)-self.origin)*distance)
        self.frame(position,self.initialAlpha+(int(self.opening)-self.initialAlpha)*opacity)
        if t<1 and (self.opening or position>0):
            self.windowHandle().requestUpdate()
        else:
            self.moving=False
            self.fade.setEnabled(False)
            if not self.opening:self.retire()

    def showEvent(self,event):
        super().showEvent(event)
        if self.docked:
            self.idle.stop()
            self.frame(0.)
            self.animate(True)

    def retire(self):
        self.moving=False
        self.hide()
        self.files.pool.clear()
        self.files.thumbs.clear()
        self.files.loaded.clear()
        self.idle.start(int(self.options.get("warm",60))*1000)

    def closeEvent(self,event):
        if self.docked and self.isVisible():
            event.ignore()
            if self.opening:
                if self.progress<=0:self.retire()
                else:self.animate(False)
            return
        super().closeEvent(event)

    def outline(self):
        shape=QPainterPath()
        if not self.docked:
            shape.addRoundedRect(QRectF(self.rect()),18,18)
            return shape
        if self.edge<=2:return shape
        rim=min(20,self.edge/3)
        x=self.edge-rim; y=self.height()-20
        r=min(24,x-rim)
        shape.moveTo(0,0);shape.lineTo(self.edge,0)
        shape.cubicTo(x+rim*.45,0,x,rim*.45,x,rim)
        shape.lineTo(x,y-r)
        shape.cubicTo(x,y-r*.45,x-r*.45,y,x-r,y)
        shape.lineTo(rim,y)
        shape.cubicTo(rim*.45,y,0,y+rim*.45,0,y+rim)
        shape.closeSubpath()
        return shape

    def paintEvent(self,event):
        painter=QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setCompositionMode(QPainter.CompositionMode_Source)
        painter.fillRect(self.rect(),Qt.transparent)
        painter.setCompositionMode(QPainter.CompositionMode_SourceOver)
        painter.fillPath(self.outline(),self.c['base'])
        painter.end()

    def mousePressEvent(self,event):
        if not self.docked:super().mousePressEvent(event)
        else:event.accept()

    def pick(self):
        # A native chooser must not open behind an overlay.
        if not self.docked:
            paths,_=QFileDialog.getOpenFileNames(self,'添加到文件暂存岛')
        else:
            app=QApplication.instance()
            previous=app.quitOnLastWindowClosed()
            app.setQuitOnLastWindowClosed(False)
            self.hide()
            try:
                paths,_=QFileDialog.getOpenFileNames(None,'添加到文件暂存岛')
            finally:
                self.show()
                app.setQuitOnLastWindowClosed(previous)
        if paths:self.add(paths)
    def selection(self):
        n=len(self.files.selectedItems())
        self.hint.setText(f'已选 {n} 项，拖出即可复制' if n else '拖出复制，原文件保留' if self.items else '仅本次登录有效')
    def refresh(self):
        v=self.files;v.clear();v.meta.clear()
        v.thumbs={k:t for k,t in v.thumbs.items() if k in self.items};v.loaded.intersection_update(self.items)
        for path in self.items:
            p=Path(path)
            try:
                isdir=p.is_dir()
                meta='文件夹' if isdir else fileSize(p.stat().st_size)
            except OSError:meta='原文件不可用';isdir=False
            info='目录' if isdir else (p.suffix[1:].upper()[:5] or '文件')
            v.meta[path]=(info,meta+'   ·   '+(p.parent.name or '/'))
            item=QListWidgetItem(p.name or '/');item.setData(Qt.UserRole,path);item.setToolTip(path)
            v.addItem(item)
        self.badge.setText(f'{len(self.items)} 项' if self.items else '')
        self.clearBtn.setVisible(bool(self.items));self.selection()
        v.viewport().update();QTimer.singleShot(0,v.loadVisible)
        if self.items:atomic(SHELF,json.dumps(self.items).encode())
        else:SHELF.unlink(missing_ok=True)
    def add(self,paths):
        for path in paths:
            if path and os.path.isabs(path) and path not in self.items and os.path.exists(path):self.items.append(path)
        self.refresh()
    def discard(self,paths):
        self.items=[i for i in self.items if i not in paths];self.refresh()
    def remove(self):self.discard([i.data(Qt.UserRole) for i in self.files.selectedItems()])
    def clear(self):self.items=[];self.refresh()
    def reveal(self):
        if self.docked:
            if not self.isVisible():
                self.idle.stop()
                self.readOptions()
                self.refresh()
                self.show()
            elif not self.opening:self.animate(True)
            return
        if not self.isActiveWindow():
            self.hide()
            QTimer.singleShot(80,self.show)
        else:self.raise_()

def dropped(raw):
    urls=[QUrl(s) for s in json.loads(raw)]
    return [u.toLocalFile() for u in urls if u.isLocalFile() and u.host() in ('','localhost') and u.toLocalFile().startswith('/')]


def hist(args,stdin=None):
    return subprocess.run(['cliphist',*args],input=stdin,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                          check=True,timeout=4).stdout

def classify(data):
    if data.startswith((b'\x89PNG',b'\xff\xd8\xff',b'GIF8',b'BM')) or data[0:4]==b'RIFF' and data[8:12]==b'WEBP':return '图片'
    t=data[:1024].decode(errors='replace').strip()
    if re.fullmatch('#(?:[a-fA-F0-9]{3}|[a-fA-F0-9]{6})',t):return '颜色'
    if re.match(r'https?://\S+',t,re.I):return '链接'
    return '文本'

class Clipboard(Panel):
    def __init__(self):
        super().__init__('剪贴板',(780,470))
        self.search=QLineEdit();self.search.setPlaceholderText('搜索历史与收藏…')
        self.v.addWidget(self.search)
        body=row(self.v);self.list=QListWidget();body.addWidget(self.list,1)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setTextElideMode(Qt.ElideRight)
        right=QVBoxLayout();body.addLayout(right,1)
        self.kind=label('','badge');right.addWidget(self.kind)
        self.img=label();self.img.setAlignment(Qt.AlignCenter);right.addWidget(self.img,1)
        self.text=QPlainTextEdit();self.text.setReadOnly(True);right.addWidget(self.text,1)
        foot=row(self.v);foot.addWidget(label('↑ ↓ 选择     Enter 复制     Esc 关闭','hint'),1)
        self.pin=button('收藏',self.favorite);foot.addWidget(self.pin)
        self.copy=button('复制',self.choose,True);foot.addWidget(self.copy)
        self.search.textChanged.connect(self.filter)
        self.list.currentItemChanged.connect(self.select)
        self.list.itemDoubleClicked.connect(self.choose)
        self.delay=QTimer(self);self.delay.setSingleShot(True);self.delay.timeout.connect(self.preview)
        self.key('Return',self.choose);self.key('Enter',self.choose)
        self.key('Down',lambda:self.moveBy(1));self.key('Up',lambda:self.moveBy(-1))
        self.key('Ctrl+F',self.search.setFocus)
        self.lines=[];self.data=None
        try:self.lines=hist(['list']).split(b'\n')
        except (OSError,subprocess.SubprocessError): self.search.setPlaceholderText('历史暂不可用，可查看收藏')
        self.reload();self.search.setFocus()
    def reload(self):
        self.list.clear()
        for f in sorted(PINS.glob('*.clip'),key=lambda f:f.stat().st_mtime,reverse=True):
            with f.open('rb') as fd: data=fd.read(600)
            value='图片' if classify(data)=='图片' else ' '.join(data.decode(errors='replace').split())
            self.add('★  '+value,f)
        for line in self.lines:
            if b'\t' not in line: continue
            desc=line.split(b'\t',1)[1].decode(errors='replace')
            if desc.startswith('[[ binary data'):
                dims=re.search(r'\d+x\d+',desc)
                desc='图片   '+dims[0] if dims else '二进制内容'
            self.add(desc,line)
        self.filter(self.search.text())
    def add(self,t,v):
        item=QListWidgetItem(t);item.setData(Qt.UserRole,v);self.list.addItem(item)
    def filter(self,t):
        first=-1;num=0
        for i in range(self.list.count()):
            item=self.list.item(i);hide=t.casefold() not in item.text().casefold();item.setHidden(hide)
            if not hide:
                if first==-1:first=i
                num+=1
        self.list.setCurrentRow(first);self.badge.setText(f'{num} 条');self.select()
    def moveBy(self,d):
        i=self.list.currentRow()+d
        while 0<=i<self.list.count():
            if not self.list.item(i).isHidden():self.list.setCurrentRow(i);break
            i+=d
    def select(self,*args):
        self.data=None;self.delay.start(80)
        self.copy.setEnabled(False);self.pin.setEnabled(False)
        self.img.clear();self.img.hide();self.text.show();self.text.clear();self.kind.clear()
    def preview(self):
        self.delay.stop();item=self.list.currentItem()
        if not item or item.isHidden():self.kind.setText('没有匹配的内容');return
        val=item.data(Qt.UserRole)
        try:self.data=val.read_bytes() if isinstance(val,Path) else hist(['decode'],val+b'\n')
        except (OSError,subprocess.SubprocessError):self.kind.setText('条目已失效');return
        data=self.data
        if not data:return
        self.path=PINS/(hashlib.sha256(data).hexdigest()+'.clip')
        self.pin.setText('取消收藏' if self.path.exists() else '收藏')
        self.pin.setEnabled(True);self.copy.setEnabled(True)
        kind=classify(data);self.kind.setText(kind)
        if kind=='图片':
            b=QBuffer();b.setData(QByteArray(data));b.open(QIODevice.ReadOnly)
            pm=image(b,328,205);self.text.hide();self.img.show()
            if pm.isNull():self.img.setText('图片过大或无法预览')
            else:self.img.setPixmap(pm)
        else:
            t=data[:65536].decode(errors='replace')
            if kind=='颜色':
                pm=QPixmap(320,106);pm.fill(QColor(t.strip()));self.img.setPixmap(pm);self.img.show()
            self.text.setPlainText(t+('\n…' if len(data)>65536 else ''))
    def favorite(self):
        if not self.data:return
        if self.path.exists():self.path.unlink()
        else:atomic(self.path,self.data)
        self.reload()
    def choose(self,*args):
        if self.data is None:self.preview()
        if not self.data:return
        try:subprocess.run(['wl-copy'],input=self.data,timeout=5,check=True,stderr=subprocess.DEVNULL)
        except (OSError,subprocess.SubprocessError):self.kind.setText('复制失败');return
        self.close()

class Preview(Panel):
    def __init__(self):
        super().__init__('快速预览',(780,540))
        self.key('Space',self.close)
        self.body=None; self.player=None; self.file=None
        self.idle=QTimer(self);self.idle.setSingleShot(True);self.idle.timeout.connect(QApplication.quit)
        self.idle.start(25000)
    def reset(self):
        if self.player:
            self.player.stop();self.player.setSource(QUrl());self.player=None
        if self.body:
            self.v.removeWidget(self.body);self.body.hide();self.body.deleteLater()
        self.body=QWidget();self.v.addWidget(self.body,1)
        self.content=QVBoxLayout(self.body);self.content.setContentsMargins(0,0,0,0)
    def closeEvent(self,event):
        self.reset();self.file=None;self.idle.start(15000)
        super().closeEvent(event)
    def display(self,f):
        self.reset();self.file=f;self.idle.stop()
        self.title.setText(self.title.fontMetrics().elidedText(f.name,Qt.ElideMiddle,520))
        self.badge.setText('空格关闭')
        try:self.render(f)
        except Exception:self.note('暂时无法预览此文件')
        self.show();self.raise_();self.activateWindow()
    def note(self,t):
        l=label(t);l.setAlignment(Qt.AlignCenter);self.content.addWidget(l)
    def render(self,f):
        if f.is_dir():
            import itertools
            with os.scandir(f) as entries:
                names=[e.name for e in itertools.islice(entries,201)]
            listing=QListWidget();listing.addItems(sorted(names[:200]));self.content.addWidget(listing)
            self.badge.setText('前 200 项' if len(names)>200 else f'{len(names)} 项');return
        if not f.is_file():return self.note('仅预览本地文件')
        mime=mimetypes.guess_type(str(f))[0] or ''
        if mime.startswith('image/') and 'svg' not in mime:
            pm=image(str(f),730,434)
            if not pm.isNull():
                l=label();l.setAlignment(Qt.AlignCenter);l.setPixmap(pm);self.content.addWidget(l);return
        if mime=='application/pdf':
            from PySide6.QtPdf import QPdfDocument
            from PySide6.QtPdfWidgets import QPdfView
            doc=QPdfDocument(self.body)
            if doc.load(str(f)).value != 0:return self.note('无法读取此 PDF')
            view=QPdfView();view.setDocument(doc);view.setPageMode(QPdfView.PageMode.MultiPage)
            view.setZoomMode(QPdfView.ZoomMode.FitToWidth)
            self.content.addWidget(view);self.badge.setText(f'{doc.pageCount()} 页');return
        if mime.startswith(('video/','audio/')) and f.suffix.lower() not in {'.m3u','.m3u8','.pls','.mpd','.xspf'}:
            from PySide6.QtMultimedia import QMediaPlayer,QAudioOutput
            from PySide6.QtMultimediaWidgets import QVideoWidget
            player=self.player=QMediaPlayer(self.body)
            output=QAudioOutput(self.body);output.setMuted(True);player.setAudioOutput(output)
            if mime.startswith('video/'):
                screen=QVideoWidget();player.setVideoOutput(screen);self.content.addWidget(screen,1)
            else:self.note('音频预览')
            tools=row(self.content)
            pause=button('暂停',lambda:player.pause() if player.isPlaying() else player.play())
            player.playingChanged.connect(lambda active:pause.setText('暂停' if active else '播放'))
            tools.addWidget(pause)
            slider=QSlider(Qt.Horizontal);slider.setRange(0,1000)
            slider.sliderMoved.connect(lambda v:player.setPosition(round(v*player.duration()/1000)))
            player.positionChanged.connect(lambda pos:None if slider.isSliderDown() else slider.setValue(round(pos*1000/max(player.duration(),1))))
            tools.addWidget(slider,1)
            mute=button('开启声音',lambda:output.setMuted(not output.isMuted()))
            output.mutedChanged.connect(lambda m:mute.setText('开启声音' if m else '静音'))
            tools.addWidget(mute)
            player.errorOccurred.connect(lambda *args:self.badge.setText('无法解码此媒体'))
            player.setSource(QUrl.fromLocalFile(str(f)));player.play();return
        with f.open('rb') as fp: data=fp.read(262145)
        if b'\0' not in data:
            try:
                import codecs
                t=codecs.getincrementaldecoder('utf-8-sig')().decode(data[:262144],final=len(data)<=262144)
            except UnicodeDecodeError:t=None
            if t is not None:
                widget=QPlainTextEdit();widget.setReadOnly(True);widget.setPlainText(t);self.content.addWidget(widget)
                if len(data)>262144:self.badge.setText('前 256 KiB')
                return
        self.note(f'{mime or "未识别格式"}   ·   {f.stat().st_size:,} 字节\n\n此格式仅显示文件信息')

@ClassInfo(**{'D-Bus Interface':ROLE})
class PreviewApi(QObject):
    def __init__(self,window):
        super().__init__();self.win=window
    @Property(bool)
    def Visible(self):return self.win.isVisible()
    @Slot(str,str,bool,str)
    def ShowFile(self,uri,handle,toggle,token):
        url=QUrl(uri)
        if not url.isLocalFile() or url.host() not in ('','localhost'):return
        path=Path(url.toLocalFile())
        if not path.is_absolute():return
        if toggle and self.win.isVisible() and self.win.file==path:self.win.close()
        else:self.win.display(path)
    @Slot()
    def Close(self):self.win.close()

def run(mode):
    app=QApplication([sys.argv[0]])
    app.setDesktopFileName('caelestia-'+mode);app.setApplicationName('caelestia-'+mode)
    theme(app)
    bus=QDBusConnection.sessionBus()
    if mode=='preview':
        app.setQuitOnLastWindowClosed(False)
        w=Preview();api=PreviewApi(w)
        opts=QDBusConnection.RegisterOption
        if not bus.registerObject(OBJ,api,opts.ExportAllSlots|opts.ExportAllProperties):return 1
        if not bus.registerService(BUS):return 1
    else:
        if mode not in ['shelf','clipboard']:return 1
        name='local.caelestia.'+mode
        raw=sys.stdin.readline() if mode=='shelf' and '--drop' in sys.argv else ''
        if raw and not dropped(raw):return 0
        if not bus.registerService(name):
            panel=QDBusInterface(name,'/Panel','local.caelestia.Panel',bus)
            if raw:panel.call('AddUrls',raw)
            else:panel.call('Close')
            return 0
        w=Shelf() if mode=='shelf' else Clipboard()
        if mode=="shelf":
            w.dock()
            if w.docked:app.setQuitOnLastWindowClosed(False)
        if raw:w.add(dropped(raw))
        api=PanelApi(w)
        bus.registerObject('/Panel',api,QDBusConnection.RegisterOption.ExportAllSlots)
        w.show()
    return app.exec()

@ClassInfo(**{'D-Bus Interface':'local.caelestia.Panel'})
class PanelApi(QObject):
    def __init__(self,w):super().__init__();self.w=w
    @Slot(str)
    def AddUrls(self,raw):
        if isinstance(self.w,Shelf):
            try:paths=dropped(raw)
            except (ValueError,TypeError):return
            if paths:self.w.add(paths);self.w.reveal()
    @Slot()
    def Close(self):
        if isinstance(self.w,Shelf) and self.w.docked and not self.w.opening:
            self.w.reveal()
        elif isinstance(self.w,Shelf) and not self.w.docked and not self.w.isActiveWindow():
            self.w.hide()
            QTimer.singleShot(80,self.w.show)
        else:self.w.close()

if __name__=='__main__':sys.exit(run(sys.argv[1]))
