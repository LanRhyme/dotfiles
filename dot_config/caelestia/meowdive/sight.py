"""Bounded, refreshable niri captures and verified visual targets."""
import io
import time

from PIL import Image, ImageChops, ImageStat

import desktop as desk


def region_for(b, request):
    mode = request.get('view', 'off')
    if mode == 'off':
        return None
    if mode == 'region':
        region = request.get('region')
        if not region or len(region) != 6:
            raise b.Problem('请重新框选区域')
        name, logical, x, y, w, h = region
    elif mode == 'screen':
        output = desk.niri('focused-output')
        if not output or not output.get('logical'):
            raise b.Problem('无法确定当前屏幕，未发送')
        name, logical = output['name'], output['logical']
        x, y, w, h = (logical[k] for k in ('x','y','width','height'))
    else:
        raise b.Problem('未知的画面模式')
    if not (all(type(v) is int for v in (x,y,w,h)) and 12<=w and 12<=h and w*h<=32000000
            and 0<=x-logical['x']<=logical['width']-w and 0<=y-logical['y']<=logical['height']-h):
        raise b.Problem('选区不在当前输出范围内')
    return name,logical,x,y,w,h


def image_at(b, x, y, w, h, cursor=False):
    cmd = ['grim','-s','1','-g',f'{x},{y} {w}x{h}']
    if cursor:
        cmd.append('-c')
    return Image.open(io.BytesIO(b.run(cmd+['-'], timeout=4))).convert('RGB')


def differs(a,b):
    if a.size!=b.size:
        return True
    small = ImageChops.difference(a,b)
    strongest = ImageChops.lighter
    r,g,blue = small.split()
    diff = strongest(strongest(r,g),blue)
    hist = diff.histogram()
    return (sum(hist[44:]) > .075*a.width*a.height or ImageStat.Stat(diff).mean[0]>12)


def wide_box(box):
    l,t,r,b=box
    return r-l>450 or b-t>320 or (r-l)*(b-t)>45000


def scroll_anchor(box):
    """Shrink a broad scroll region symmetrically, including odd widths."""
    if not wide_box(box):
        return box
    l,t,r,b=box
    dx=max(0,(r-l-80)//2)
    dy=max(0,(b-t-80)//2)
    return [l+dx,t+dy,r-dx,b-dy]


def scroll_changed(before,after,box):
    """Look near the pointer, not at clocks, a distant video or the whole desktop."""
    if before.size!=after.size:
        raise desk.Refuse('滚动后画面尺寸已改变')
    w,h=before.size
    l,t,r,b=box
    cx,cy=(l+r)*w//2000,(t+b)*h//2000
    # Sparse text can change very few pixels on the full screen. Require
    # changes in separate bands to ignore a single hover or blinking caret.
    x0,x1=max(0,cx-w//6),min(w,cx+w//6)
    y0,y1=max(0,cy-h//3),min(h,cy+h//3)
    crop=(x0,y0,x1,y1)
    diff=ImageChops.difference(before.crop(crop),after.crop(crop)).convert('L')
    changed=0
    for i in range(4):
        band=diff.crop((0,i*diff.height//4,diff.width,(i+1)*diff.height//4))
        if sum(band.histogram()[32:]) > max(12,band.width*band.height*.008):
            changed+=1
    return changed>=2


def _edges(image):
    # Pack each row into bits so testing vertical offsets needs no OpenCV.
    w,h=image.size
    gray=image.convert('L').resize((min(480,w),h),Image.Resampling.BILINEAR)
    w,h=gray.size
    dx=ImageChops.difference(gray.crop((1,0,w,h)),gray.crop((0,0,w-1,h)))
    return dx.point(lambda value:255 if value>=17 else 0,mode='1')


def _match_shift(old,new,direction):
    """Find edges that disappeared and reappeared at the same horizontal position."""
    w,h=old.size
    stride=((w+7)//8)*8
    a=int.from_bytes(old.tobytes(),'little')
    b=int.from_bytes(new.tobytes(),'little')
    lost,gained=a & ~b,b & ~a
    if direction=='up':
        lost,gained=gained,lost
        a,b=b,a
    n,m=lost.bit_count(),gained.bit_count()
    if min(n,m)<22:
        return 0
    # A downward wheel moves document content up. Score only the rows that
    # survive the shift. Exclude fixed headers and unchanged sidebars.
    def fit(src,dst,removed,added,total,offset):
        overlap=(removed>>offset).bit_count()+total-(added>>(stride*h-offset)).bit_count()
        if overlap<max(40,(n+m)*.23):
            return 0
        hits=((src>>offset)&added).bit_count()+((removed>>offset)&dst).bit_count()
        return hits/overlap
    score=reverse=shift=0
    for delta in range(1,min(480,2*h//3)+1):
        offset=delta*stride
        matches=fit(a,b,lost,gained,m,offset)
        if matches>score:
            shift,score=delta,matches
        reverse=max(reverse,fit(b,a,gained,lost,n,offset))
    # Nearly identical list rows can differ by just a few glyphs.
    margin=.006 if score>=.99 else .035
    if score<.56 or score-reverse<margin:
        return 0
    # A moving insertion caret or scrollbar occupies too few columns.
    support=(a>>(shift*stride)) & gained
    step=1
    while step<h:
        support|=support>>(step*stride)
        step*=2
    if (support & ((1<<stride)-1)).bit_count()<8:
        return 0
    return shift


def scroll_shift(before,after,box,direction):
    """Check the pointer's column first, then either side inside the approved image."""
    if before.size!=after.size:
        raise desk.Refuse('滚动后画面尺寸已改变')
    a,b=_edges(before),_edges(after)
    w,h=a.size
    x=(box[0]+box[2])*w//2000
    for start,end in ((max(0,x-w//5),min(w,x+w//5)),(0,w//2),(w//2,w)):
        area=(start,0,end,h)
        delta=_match_shift(a.crop(area),b.crop(area),direction)
        if delta:
            return delta
    return 0


class View:
    def __init__(self,b,region,path,stream=None):
        self.b, self.region, self.path, self.stream = b,region,path,stream
        name,p,x,y,w,h = region
        self.rect = dict(screen=name,x=x-p['x'],y=y-p['y'],w=w,h=h)
        self.reference = None
        self.hidden=False

    def check(self):
        name,p,*_ = self.region
        if desk.niri('outputs').get(name,{}).get('logical')!=p:
            raise self.b.Problem('屏幕布局已改变，任务已停止')
        if not self.stream and self.bounded_screen and (desk.niri('focused-output') or {}).get('name')!=name:
            raise self.b.Problem('当前屏幕已切换，未发送新画面')

    @property
    def bounded_screen(self):
        return self.rect['w']==self.region[1]['width'] and self.rect['h']==self.region[1]['height']

    def hide(self,first=False):
        if not self.hidden:
            self.b.emit(progress='刷新画面',shutter=True,point=[])
            self.hidden=True
            time.sleep(.46 if first and not self.stream else .11)

    def reveal(self, progress, point=None):
        self.hidden=False
        self.b.emit(progress=progress,shutter=False,viewRect=self.rect,point=point or [])

    def grab(self):
        self.check()
        im = self.stream() if self.stream else image_at(self.b,*self.region[2:])
        self.check()
        im.thumbnail((1600,1200))
        return im

    def refresh(self, first):
        self.hide(first)
        self.publish(self.grab())

    def publish(self,image):
        self.reference=image
        self.reference.save(self.path,format='PNG',compress_level=2)
        self.reveal('正在看当前屏' if self.bounded_screen else '正在看选区')

    def verify(self, target, box):
        self.check()
        if desk.focused()!=target or desk.niri('overview-state')['is_open']:
            raise desk.Refuse('焦点已变化，操作已取消')
        current = self.grab()
        if box:
            x,y,r,b=box
            w,h=self.reference.size
            bounds=(max(0,x*w//1000-4),max(0,y*h//1000-4),
                    min(w,r*w//1000+5),min(h,b*h//1000+5))
            if differs(self.reference.crop(bounds),current.crop(bounds)):
                raise desk.Refuse('目标位置已变化，旧操作已取消')
        if differs(self.reference.resize((100,64)),current.resize((100,64))):
            raise desk.Refuse('画面已变化，旧操作已取消')
        if desk.focused()!=target:
            raise desk.Refuse('目标窗口已切换')
        return current

    def visual_click(self,target,box):
        self._pointer(target,box,'click')
        return '已在核实的落点单击一次，请从新画面判断是否生效'

    def visual_scroll(self,target,box,direction):
        if direction not in ('up','down'):
            raise desk.Refuse('未知滚动方向')
        return self._pointer(target,scroll_anchor(box),direction)

    def drag(self,target,points):
        x,y,u,v=points
        w,h=self.region[-2:]
        if max(abs(u-x)*w,abs(v-y)*h)<12000:
            raise desk.Refuse('拖动距离太短，可能变成单击')
        def around(px,py):
            return [px-10,py-10,px+10,py+10]
        start,finish=around(x,y),around(u,v)
        # With niri focus-follows-mouse, probe both ends and the midpoint
        # without holding a button before committing to the gesture.
        self.verify(target,start)
        self._pointer(target,around((x+u)//2,(y+v)//2),'probe')
        dest=self._pointer(target,finish,'probe')
        self._pointer(target,start,'drag',end=dest,finish=finish)

    def _pointer(self,target,box,action,*,end=None,finish=None):
        from pointer import dispatch
        suffix = {'click':'未单击','probe':'未拖动','drag':'未拖动'}.get(action,'未滚动')
        name,p,x,y,w,h=self.region
        l,t,r,b=box
        if wide_box(box):
            raise desk.Refuse('未能精确定位目标，已停止指针操作')
        px=(l+r)*w//2000
        py=(t+b)*h//2000
        ox,oy=x+px-p['x'],y+py-p['y']
        W,H=p['width'],p['height']
        if min(ox,oy,W-1-ox,H-1-oy)<4:
            raise desk.Refuse('落点靠近屏幕热区，已停止')
        if p['transform'] not in ('Normal','Flipped180'):
            raise desk.Refuse('当前屏幕旋转方向尚未验证，已停止')
        baseline=None
        def guard(moved):
            nonlocal baseline
            if not moved:
                self.verify(target,box)
                return
            time.sleep(.065)
            self.check()
            if desk.focused()!=target:
                raise desk.Refuse('移动后焦点改变，'+suffix)
            if action=='drag':
                self.verify(target,finish)
            if action in ('up','down'):
                # Compare after hover so a highlight is not counted as scrolling.
                baseline=self.verify(target,[])
            # Check the compositor-reported cursor against a cursor-free
            # capture of the very same crop. Never guess relative motion.
            x0,y0=max(0,px-30),max(0,py-30)
            x1,y1=min(w,px+31),min(h,py+31)
            area=(x+x0,y+y0,x1-x0,y1-y0)
            clean=image_at(self.b,*area)
            cursor=image_at(self.b,*area,True)
            again=image_at(self.b,*area)
            if differs(clean,again):
                raise desk.Refuse('指针下方画面不稳定，'+suffix)
            diff=ImageChops.difference(cursor,clean).convert('L')
            u,v=px-x0,py-y0
            if sum(diff.crop((u-7,v-7,u+8,v+8)).histogram()[25:])<4:
                raise desk.Refuse('无法确认指针位置，'+suffix)
            if desk.niri('overview-state')['is_open'] or desk.focused()!=target:
                raise desk.Refuse('前台窗口已变化，'+suffix)
        pos=(ox,H-1-oy if p['transform']=='Flipped180' else oy)
        if action=='drag':
            def check():
                self.check()
                if desk.niri('overview-state')['is_open'] or desk.focused()!=target:
                    raise desk.Refuse('窗口焦点改变，已中止拖动')
            dispatch(name,*pos,W,H,guard,action,end=end,check=check)
        else:
            dispatch(name,*pos,W,H,guard,action)
        return pos if action=='probe' else baseline
