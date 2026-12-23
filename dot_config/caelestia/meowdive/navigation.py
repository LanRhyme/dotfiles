"""Named navigation controls for a focused niri window. No arbitrary keys."""
import asyncio
import re
import subprocess
import time

import desktop as desk

# The model supplies only identifiers. Both the upstream command and the
# native keystroke come from this table, never from untrusted key names.
KEYS={
    'tab':('tab','下一个控件'),
    'shift_tab':('shift+tab','上一个控件'),
    'escape':('escape','退出当前弹层'),
    'page_down':('pagedown','向下翻页'),
    'page_up':('pageup','向上翻页'),
    'home':('home','移到开头'),
    'end':('end','移到末尾'),
    'back':('alt+left','浏览器后退'),
    'forward':('alt+right','浏览器前进'),
    'next_tab':('ctrl+pagedown','下一个标签页'),
    'previous_tab':('ctrl+pageup','上一个标签页'),
    'find':('ctrl+f','打开页内查找'),
    'find_next':('ctrl+g','下一个匹配项'),
    'find_previous':('ctrl+shift+g','上一个匹配项'),
}
WEB={'back','forward','next_tab','previous_tab','find','find_next','find_previous'}
NAMES={'pagedown':'Page_Down','pageup':'Page_Up','escape':'Escape','tab':'Tab',
       'home':'Home','end':'End','left':'Left','right':'Right'}
PAGE=re.compile(r'\s*(?:上[一个]?[页张]|下[一个]?[页张]|下一頁|上一頁|更多|加载更多|显示更多|next(?: page)?|prev(?:ious)?(?: page)?|load more|show more|[›‹»«])\s*',re.I)
DRAG=re.compile(r'拖(?:动|拽|到|至|放|入|出|一下)|拉动|拖.{1,16}(?:到|至)|\bdrag\b',re.I)
ACTION=re.compile(r'翻页|[上下]一?页|前进|后退|返回|标签页|切换|按下|快捷键|页内|查找|找到|寻找|找出|搜索|浏览|打开|进入|跳到|访问|查看|滚动|跳转|导航|点[击按]|关闭|选中|退出|焦点|控件|定位|翻到|到底|到顶|滑动|往[上下]|操作|\b(?:tab|home|end|esc(?:ape)?|page ?(?:up|down)|find|next|prev(?:ious)?|search|back|forward|navigate|press|open|scroll|ctrl|alt)\b',re.I)


def allowed(op,v,question,target):
    app=(target[2] or '').lower()
    if not app or re.search('term|alacritty|kitty|foot|konsole|ghostty|tilix|guake|yakuake',app):
        raise desk.Refuse('无法核实普通应用窗口，已取消操作')
    if re.search(r'(?:请勿|不要|禁止|不许|不准|别|不用).{0,6}(?:拖|按|切换|查找|翻|返回|后退|前进|操作)|只分析|只描述|只回答|只说|告诉我怎么|如何|怎么|do not|don.t',question,re.I):
        raise desk.Refuse('当前指令不允许此操作')
    if op=='drag':
        if not DRAG.search(question):
            raise desk.Refuse('拖拽需要明确指令')
        if re.search('文件|上传|分享|回收站|验证码|滑块验证|拖出窗口|另一个窗口|跨窗|upload|trash|captcha',question,re.I):
            raise desk.Refuse('仅支持当前窗口内的普通拖动')
        return
    if not ACTION.search(question):
        raise desk.Refuse('没有明确的导航指令')
    key='find' if op=='find' else v
    if key in WEB and app not in desk.APPS['浏览器'][2]:
        raise desk.Refuse('此操作需要 Zen 在前台')
    if key in ('find','find_next','find_previous') and not re.search(r'查找|找|搜索|定位|匹配|页内|find|search|ctrl\s*\+[fg]',question,re.I):
        raise desk.Refuse('没有收到页内查找指令')
    if key in ('next_tab','previous_tab') and not re.search(r'标签|选项卡|切换网页|\btab[s]?\b|ctrl\s*\+\s*page',question,re.I):
        raise desk.Refuse('切换标签页需要明确指令')
    if op=='find' and (v.casefold() not in question.casefold() or len(v)>100):
        raise desk.Refuse('页内查找仅使用本次指令中的短语')


def focus(target):
    if desk.niri('overview-state')['is_open'] or desk.focused()!=target:
        raise desk.Refuse('窗口焦点已变，操作已停止')


def shortcut(target,key):
    if key not in KEYS:
        raise desk.Refuse('快捷键不在允许范围')
    *mods,name=KEYS[key][0].split('+')
    args=['/usr/bin/wtype']
    for m in mods:
        args+=['-M',m]
    args+=['-k',NAMES.get(name,name)]
    for m in reversed(mods):
        args+=['-m',m]
    focus(target)
    subprocess.run(args,check=True,timeout=3,stdin=subprocess.DEVNULL,
                   stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)


def find_in_page(target,query):
    """Write only to a verified browser find bar outside the web document."""
    from gi import require_version
    require_version('Atspi','2.0')
    from gi.repository import Atspi as A
    shortcut(target,'find')
    for delay in (.16,.25,.4):
        time.sleep(delay)
        focus(target)
        try:
            node,_=desk.find_control('type',query,target)
        except desk.NoControl:
            continue
        attrs=node.get_attributes()
        label=' '.join([node.get_name() or '',node.get_description() or '',
                        attrs.get('id',''),attrs.get('placeholder-text','')])
        if not re.search('查找|页内搜索|find|search in page',label,re.I):
            continue
        parent=node.get_parent()
        for _ in range(24):
            if not parent or parent.get_role() in (A.Role.DOCUMENT_WEB,A.Role.PASSWORD_TEXT):
                raise desk.Refuse('无法确认是浏览器查找栏，未输入')
            if parent.get_role() in (A.Role.FRAME,A.Role.WINDOW):
                break
            parent=parent.get_parent()
        else:
            raise desk.Refuse('无法确认查找栏所属窗口')
        if parent.get_process_id()!=target[1] or not parent.get_state_set().contains(A.StateType.ACTIVE):
            raise desk.Refuse('查找栏不在当前窗口')
        node.clear_cache()
        if (not node.get_state_set().contains(A.StateType.FOCUSED)
                or not node.get_state_set().contains(A.StateType.SINGLE_LINE)
                or not node.get_editable_text_iface()):
            raise desk.Refuse('查找栏不支持直接写入')
        focus(target)
        if not node.set_text_contents(query):
            raise desk.Refuse('查找栏未接受文字，未重试')
        return
    raise desk.Refuse('未核实 Zen 查找栏，未输入文字')


def same(a,b):
    """Compare local thumbnails, allowing a blinking cursor or clock."""
    from PIL import ImageChops
    r,g,blue=ImageChops.difference(a,b).split()
    h=ImageChops.lighter(r,ImageChops.lighter(g,blue)).histogram()
    return sum(h[17:]) < max(12,a.width*a.height*.0025)


def thumb(im):
    return im.resize((256,160)).convert('RGB')


def same_spot(a,b):
    """Compare normalized target centers, tolerating a few pixels of drift."""
    def inside(rect,other):
        x,y,r,bottom=rect
        u,v,w,h=other
        return 2*x-10<=u+w<=2*r+10 and 2*y-10<=v+h<=2*bottom+10
    return inside(a,b) or inside(b,a)


def new_context(before,current,box):
    """Look for a layout change around the target, excluding the control itself."""
    from sight import differs
    w,h=before.size
    l,t,r,b=box
    x,y=l*w//1000,t*h//1000
    right,bottom=r*w//1000,b*h//1000
    area=(max(0,x-w//5),max(0,y-h//4),min(w,right+w//5),min(h,bottom+h//4))
    masked=current.copy()
    region=(max(0,x-4),max(0,y-4),min(w,right+5),min(h,bottom+5))
    masked.paste(before.crop(region),region)
    return differs(before.crop(area),masked.crop(area))


async def settle(view,ring,target,*,waiting=False,require_stable=False):
    """Wait locally for a stable frame, bounded even on animated pages."""
    before=thumb(view.reference)
    last=None
    for delay in ((.22,.37,.6,.7,.7) if waiting else (.22,.22,.35,.55,.65)):
        await asyncio.sleep(delay)
        focus(target)
        current=view.grab()
        focus(target)
        image=thumb(current)
        changed=not same(before,image)
        stable=last is not None and same(last,image)
        if stable and (changed or not waiting):
            break
        last=image
    else:
        if require_stable and not stable:
            raise desk.Refuse('画面仍在变化，未重复操作')
        # Give the planner the newest image without claiming a transition.
        changed=False
    ring.capture(settled=current,verified=changed)
    return changed
