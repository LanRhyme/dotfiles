"""Allowlisted tools and an offline parser for explicit fallback only."""
import ipaddress
import socket
import json
import re
import subprocess
import time
from urllib.parse import urlencode

APPS = {
    '浏览器': ('app.zen_browser.zen', 'Zen', ('zen', 'app.zen_browser.zen')),
    '文件管理器': ('org.gnome.Nautilus', '文件管理器', ('org.gnome.nautilus', 'nautilus')),
    '终端': ('Alacritty', '终端', ('alacritty',)),
    'idea': ('idea', 'IDEA', ('jetbrains-idea', 'jetbrains-idea-ce', 'idea')),
    'vscode': ('com.microsoft.VSCode', 'VS Code', ('code', 'code-oss')),
    'zed': ('dev.zed.Zed', 'Zed', ('dev.zed.zed', 'zed')),
    'chatgpt': ('chatgpt', 'ChatGPT', ('chatgpt',)),
}
ALIASES = {'zen':'浏览器','zen浏览器':'浏览器','默认浏览器':'浏览器',
           '网页浏览器':'浏览器','文件夹':'文件管理器','nautilus':'文件管理器',
           'alacritty':'终端','艾迪亚':'idea','intellijidea':'idea'}
DIGITS = '零一二三四五六七八九'
NUMBER = r'[0-9零一二两三四五六七八九十百]{1,4}'


class Refuse(Exception):
    pass


def number(s):
    s = s.replace('两','二')
    if s.isascii():
        return int(s)
    if s in ('一百', '百'):
        return 100
    if re.fullmatch('[一二三四五六七八九]?十[一二三四五六七八九]?', s):
        tens, units = s.split('十')
        return DIGITS.index(tens or '一')*10 + DIGITS.index(units or '零')
    if all(c in DIGITS for c in s):
        return int(''.join(str(DIGITS.index(c)) for c in s))
    raise Refuse('没听清数值，请用数字重试')


def parse(text):
    raw = re.sub(r'^(?:请)?(?:麻烦你|帮我|给我|帮忙)?(?:把|将)?', '', text.strip()).strip()
    raw = raw.rstrip('。！!，')
    compact = re.sub(r'\s+', '', raw).lower()
    if compact in ('桌面帮助','桌面指令','本地指令','你能做什么'):
        return 'help', ''
    match = re.fullmatch(r'(?:(?:打开|启动)(?:我的|默认)?(?:zen\s*)?浏览器[，,\s]*(?:然后|并且|并|再)?|用(?:zen)?浏览器)?(?:搜索|搜一下|查询网页)[：:\s]*(.+)', raw, re.I)
    if match:
        return 'search', match[1].strip()
    match = re.fullmatch(r'(?:点击|点按|单击|输入文字|输入文本|输入(?!法))[：:\s]*(.+)', raw)
    if match:
        name = match[1].strip()
        if raw.startswith('输入'):
            return 'type', name
        return 'click', name.removesuffix('按钮') or name
    match = re.fullmatch(r'(打开|启动|切换到|切到|聚焦)(?:我的|一下)?(.+)', compact)
    if match:
        name = ALIASES.get(match[2], match[2])
        if name in APPS:
            return ('launch' if match[1] in ('打开','启动') else 'focus'), name
    match = re.fullmatch(rf'(?:切换到|切到|转到|去)(?:第?({NUMBER})(?:个)?工作区|工作区({NUMBER}))', compact)
    if match:
        return 'workspace', number(match[1] or match[2])
    if compact in ('关闭窗口','关闭当前窗口','关掉当前窗口','关闭这个窗口'):
        return 'close', ''
    match = re.fullmatch(rf'(?:系统|屏幕|扬声器)?(音量|亮度)(?:设置为|调到|设置到|设为|调成|调至|改成|到)?(?:百分之)?({NUMBER})%?', compact)
    if match:
        return ('volume' if match[1]=='音量' else 'light'), number(match[2])
    match = re.fullmatch(r'(?:系统|屏幕)?(音量|亮度)(调高|调低|提高|降低|加|减|大|小|高|低)(?:一?点)?', compact)
    if match:
        return ('volume' if match[1]=='音量' else 'light'), ('+' if match[2] in ('调高','提高','加','大','高') else '-')
    if compact in ('静音','系统静音','取消静音','解除静音'):
        return 'mute', compact in ('静音','系统静音')
    if compact in ('麦克风静音','静音麦克风','关闭麦克风','麦克风取消静音','取消麦克风静音','打开麦克风','麦克风解除静音'):
        return 'mic', compact in ('麦克风静音','静音麦克风','关闭麦克风')
    if compact in ('切换麦克风','切换到内置麦克风','切换到micyou','切换到micyou麦克风','麦克风切换到内置','麦克风切换到micyou'):
        return 'source', '内置' if '内置' in compact else 'micyou' if 'micyou' in compact else ''
    if re.match(r'^(打开|启动|输入|点击|切换到|删除|执行命令|发送消息|运行命令|关机|重启|支付|转账|关闭窗口)', compact):
        raise Refuse('这条操作不在本地指令范围内，未执行或外发。输入「桌面帮助」查看示例')


def call(*args):
    p = subprocess.run(args, stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL if args[0]=="gtk-launch" else subprocess.PIPE,
                       stderr=subprocess.DEVNULL, text=True, timeout=5)
    if p.returncode:
        raise Refuse('系统未完成操作，请检查应用或设备是否可用')
    return (p.stdout or "").strip()


def niri(subject):
    return json.loads(call('niri','msg','-j',subject))


def focused():
    w = niri('focused-window')
    if not w or not w.get('is_focused') or not w.get('pid'):
        raise Refuse('无法确认当前窗口，已取消')
    return [w['id'], w['pid'], w['app_id']]


class NoControl(Refuse):
    pass


def control_name(s):
    import unicodedata
    return re.sub(r'(?:\s+|…|\.{3}|[（(]&?[a-z][)）]$)', '', unicodedata.normalize('NFKC',s).casefold())


def find_control(op,value,target):
    import gi
    gi.require_version('Atspi','2.0')
    from gi.repository import Atspi as A
    A.set_timeout(300, 600)
    desk = A.get_desktop(0)
    stack = []
    for i in range(desk.get_child_count()):
        app = desk.get_child_at_index(i)
        if app and app.get_process_id() == target[1]:
            stack.append(app)
    found = []
    roles=(A.Role.PUSH_BUTTON,A.Role.TOGGLE_BUTTON,A.Role.CHECK_BOX,
           A.Role.LINK,A.Role.MENU_ITEM,A.Role.PAGE_TAB,A.Role.RADIO_BUTTON,
           A.Role.CHECK_MENU_ITEM,A.Role.RADIO_MENU_ITEM)
    wanted = control_name(value)
    deadline = time.monotonic()+3
    count = 0
    while stack:
        node = stack.pop()
        count += 1
        if count > 1500 or time.monotonic() > deadline:
            raise NoControl('控件过多或响应超时，已取消')
        if not node:
            continue
        state = node.get_state_set()
        role = node.get_role()
        if role in (A.Role.FRAME,A.Role.DIALOG,A.Role.WINDOW) and not state.contains(A.StateType.ACTIVE):
            continue
        if state.contains(A.StateType.SHOWING) and state.contains(A.StateType.ENABLED):
            if op == 'type' and role in (A.Role.ENTRY,A.Role.TEXT) and state.contains(A.StateType.EDITABLE) and state.contains(A.StateType.FOCUSED):
                found.append((node,None))
            if op=='click' and role in roles and wanted and control_name(node.get_name() or '')==wanted:
                for i in range(node.get_n_actions()):
                    if node.get_action_name(i).lower() in ('click','press','activate','toggle'):
                        found.append((node,i))
                        break
        children = node.get_child_count()
        if children+len(stack)+count > 1500:
            raise NoControl('控件数量超过检查上限')
        stack.extend(node.get_child_at_index(i) for i in range(children))
    if len(found)!=1:
        raise NoControl('未找到唯一可操作的控件，请检查窗口焦点、按钮名称和应用无障碍支持')
    return found[0]


def keyboard_insert(node,value,target,question):
    """One guarded plain-text write when AT-SPI only exposes Text."""
    from gi.repository import Atspi as A
    if (not re.search(r'输入(?!框|法|栏|的|了|过)|键入|填入|填写|填上|填进|打上|\b(?:type|fill|enter text)\b',question,re.I)
            or re.search(r'不要|禁止|别填|别输|别打|不用|请勿|无需|不必|不许|不准|不能|先不|如何|怎么|为什么|只看|只说|只分析|只告诉|do not|don.t',question,re.I)):
        raise Refuse('需要明确要求输入文字，未使用备用键盘')
    app=target[2] or ''
    if not app or re.search('term|alacritty|kitty|foot|konsole|wezterm|ghostty|contour|tilix|guake|yakuake',app,re.I):
        raise Refuse('当前窗口不支持备用输入')
    if not isinstance(value,str) or not value.strip() or len(value)>160 or not value.isprintable():
        raise Refuse('只允许输入单行普通文字')

    node.clear_cache()
    state=node.get_state_set()
    required=(A.StateType.SHOWING,A.StateType.VISIBLE,A.StateType.ENABLED,
              A.StateType.FOCUSED,A.StateType.EDITABLE,A.StateType.SINGLE_LINE)
    if (node.get_role() not in (A.Role.ENTRY,A.Role.TEXT)
            or not all(state.contains(k) for k in required)):
        raise Refuse('未核实普通单行输入框，不使用备用键盘')
    attrs=node.get_attributes()
    hints=' '.join([question,node.get_name() or '',node.get_description() or '',
                    *[str(v) for v in attrs.values()]])
    if (re.search(r'密码|口令|密钥|验证码|支付|银行卡|令牌|passw|passwd|secret|token|otp|\bpin\b|one.time.code|credit.card|cvv',hints,re.I)
            or attrs.get('tag','input').lower()!='input'
            or any(attrs.get(k,'text').lower() not in ('text','search') for k in ('type','text-input-type'))):
        raise Refuse('该输入框可能包含敏感信息，不使用备用键盘')
    if node.get_character_count()!=0 or node.get_caret_offset()!=0 or node.get_n_selections()!=0:
        raise Refuse('备用键盘仅用于空白输入框，请先核对内容')
    # Recheck focus after the accessibility calls, which can block.
    node.clear_cache()
    if (niri('overview-state')['is_open'] or not node.get_state_set().contains(A.StateType.FOCUSED)
            or node.get_character_count()!=0 or focused()!=target):
        raise Refuse('窗口已切换，已取消输入')
    # Stdin keeps the text out of argv. Never send Enter, paste, or retry
    # after a partial or uncertain write.
    try:
        sent=subprocess.run(['/usr/bin/wtype','-'],input=value.encode(),timeout=3,
                            stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        if sent.returncode==0:
            for delay in (.06,.12,.20):
                time.sleep(delay)
                node.clear_cache()
                if focused()!=target or not node.get_state_set().contains(A.StateType.FOCUSED):
                    break
                if node.get_character_count()==len(value):
                    return '已通过备用键盘填入文字，未按回车'
    except Exception:
        pass
    raise Refuse('无法核实输入结果，请检查输入框，未重试')


def accessible(op,value,target,verify=None,*,question=''):
    try:
        node,index=find_control(op,value,target)
    except Refuse:
        raise
    except Exception as exc:
        # A failed lookup is safe to retry visually. Never repeat a failed
        # dispatch, since the application may already have received it.
        raise NoControl('无法读取应用控件') from exc
    from gi.repository import Atspi as A
    wanted=control_name(value)
    if verify: verify()
    if focused()!=target:
        raise Refuse('窗口已切换，已取消')
    if op=='type':
        if not node.get_state_set().contains(A.StateType.FOCUSED):
            raise Refuse('输入焦点已改变')
        interfaces={iface.rsplit('.',1)[-1] for iface in node.get_interfaces()}
        if 'EditableText' not in interfaces:
            if 'Text' not in interfaces:
                raise Refuse('无法核实输入框内容，未输入')
            return keyboard_insert(node,value,target,question)
        ok = node.insert_text(node.get_caret_offset(),value,len(value.encode()))
    else:
        ok = (control_name(node.get_name() or '')==wanted and
              node.get_state_set().contains(A.StateType.SHOWING) and
              node.get_state_set().contains(A.StateType.ENABLED) and node.do_action(index))
    if not ok:
        raise Refuse('应用未接受操作')
    return '已插入文字，未按回车' if op=='type' else '已激活按钮「'+value+'」'


def web_request(question):
    """Only the user's current, affirmative request can enable URL launches."""
    if re.search(r'不要|别(?:打开|去|访问)|暂不|不(?:要|用|想|能|会|得|许|准|必)|先不|禁止|取消|能看到|是否|看一下|只分析|只说|只看|只想知道|解释|告诉我|如何|怎么|能否介绍|示例|举例|模拟|假如|如果',question):
        return False
    return bool(re.search(
        r'(?:打开|访问|进入|前往|转到|带我去|跳转到|浏览(?!器)|open\b|visit\b|go to\b)'
        r'[^。！？?\n]{0,72}?(?:网站|官网|主页|首页|网页|页面|网址|站点|web(?:site|page)|https://|[a-z0-9-]+\.[a-z]{2,})',
        question,re.I))


def homepage(value):
    # Accept canonical ASCII hostnames only, no credentials, ports or payloads.
    m=re.fullmatch(r'https://((?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.){1,4}[a-z]{2,24})/?',value,re.I|re.ASCII)
    if not m or len(value)>160:
        raise Refuse('只能打开公开 HTTPS 主页，不能包含账号、端口、路径或参数')
    host=m[1].lower()
    if host.rsplit('.',1)[1] in ('localhost','local','internal','lan','home','corp','arpa','test','invalid','onion','localdomain'):
        raise Refuse('不允许打开内网或保留域名')
    return host


def public_addresses(host):
    try:
        addresses={ipaddress.ip_address(r[4][0]) for r in socket.getaddrinfo(
            host+'.',443,type=socket.SOCK_STREAM)}
    except (ValueError,OSError) as exc:
        raise Refuse('无法核实域名的公网地址，未访问 '+host) from exc
    for addr in addresses:
        if not addr.is_global or addr.is_multicast or addr.is_reserved or addr.is_loopback or addr.is_link_local:
            raise Refuse('域名包含非公网地址，未访问 '+host)
    if not addresses:
        raise Refuse('没有可核实的公网地址，未访问 '+host)


def zen_windows():
    ids=APPS['浏览器'][2]
    return [w for w in niri('windows') if (w.get('app_id') or '').lower() in ids]


def zen(host=None):
    target=None
    if host:
        public_addresses(host)
        call('gtk-launch',APPS['浏览器'][0],'https://'+host+'/')
    else:
        wins=zen_windows()
        if wins:
            win=max(wins,key=lambda w:(bool(w.get('is_focused')),(w.get('focus_timestamp') or {}).get('secs',0)))
            target=win['id']
            if not win.get('is_focused'):
                call('niri','msg','action','focus-window','--id',str(target))
        else:
            call('gtk-launch',APPS['浏览器'][0])
    until=time.monotonic()+5
    while True:
        if any(w.get('is_focused') and (target is None or w['id']==target) for w in zen_windows()):
            return 'Zen 已在前台'+('，已请求打开 '+host+'，需从新画面核实页面' if host else '')
        if time.monotonic()>=until:
            raise Refuse('已请求打开 '+(host or 'Zen')+'，未确认 Zen 窗口在前台')
        time.sleep(.12)


def execute(op, value, target, *, question=''):
    if op=='help':
        return ('打开我的浏览器、启动 IDEA、打开文件管理器、打开终端、打开 VS Code、打开 Zed、打开 ChatGPT、切换到浏览器、切到工作区 2、关闭当前窗口、音量调到 30%、亮度调到 60%、麦克风静音、切换麦克风、打开浏览器并搜索 Linux、点击保存按钮、输入文字你好')
    if op=='launch' and value not in APPS:
        return zen(homepage(value))
    if op=='launch' and value=='浏览器':
        return zen()
    if op in ('launch','focus'):
        desktop, label, ids = APPS[value]
        if op=='launch':
            call('gtk-launch',desktop)
            return '已请求启动 '+label
        wins = [w for w in niri('windows') if (w['app_id'] or '').lower() in ids]
        if not wins:
            raise Refuse('没有找到已打开的 '+label+' 窗口')
        w = max(wins,key=lambda w: (w.get('focus_timestamp') or {}).get('secs',0))
        call('niri','msg','action','focus-window','--id',str(w['id']))
        return '已请求切换到 '+label
    if op=='search':
        call('gtk-launch',APPS['浏览器'][0],'https://www.google.com/search?'+urlencode({'q':value}))
        return '已将搜索请求交给 Zen'
    if op=='workspace':
        if value not in [w['idx'] for w in niri('workspaces')]:
            raise Refuse('工作区不存在')
        call('niri','msg','action','focus-workspace',str(value))
        return '已切换到工作区 '+str(value)
    if op in ('close','type','click'):
        if focused()!=target:
            raise Refuse('目标窗口已变化，未执行')
        if op=='close':
            call('niri','msg','action','close-window','--id',str(target[0]))
            return '已请求关闭窗口'
        return accessible(op,value,target,question=question)
    if op in ('volume','light'):
        if isinstance(value,int) and not (0 if op=='volume' else 5)<=value<=100:
            raise Refuse('音量范围为 0–100，亮度范围为 5–100')
        if op=='volume':
            amount = '5%'+value if isinstance(value,str) else str(value)+'%'
            call('wpctl','set-volume','-l','1','@DEFAULT_AUDIO_SINK@',amount)
        else:
            if isinstance(value,str):
                now = int(call('brightnessctl','-c','backlight','get'))
                total = int(call('brightnessctl','-c','backlight','max'))
                value = min(100,max(5,round(now*100/total)+(5 if value=='+' else -5)))
            call('brightnessctl','-c','backlight','set',str(value)+'%')
        return ('音量' if op=='volume' else '亮度')+'已调整'
    if op in ('mic','mute'):
        call('wpctl','set-mute','@DEFAULT_AUDIO_SOURCE@' if op=='mic' else '@DEFAULT_AUDIO_SINK@','1' if value else '0')
        return ('麦克风' if op=='mic' else '扬声器')+('已静音' if value else '已解除静音')
    if op=='source':
        rows = [row.split()[1] for row in call('pactl','list','short','sources').splitlines()]
        if not value:
            value = '内置' if call('pactl','get-default-source')=='MicYouVirtualMic' else 'micyou'
        choices = [s for s in rows if (s=='MicYouVirtualMic' if value=='micyou' else s.startswith('alsa_input.pci-'))]
        if len(choices)!=1:
            raise Refuse('目标麦克风不可用或不唯一')
        call('pactl','set-default-source',choices[0])
        return '默认麦克风已切换到 '+value
    raise Refuse('不支持此操作')
