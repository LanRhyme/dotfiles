"""Nexus desktop settings, local snapshots and explicit, validated apply."""
import os, sys, json, re, tempfile, subprocess, shutil, fcntl, stat
from pathlib import Path
HOME=Path.home()
CFG=HOME/'.config'
NIRI=CFG/'niri'
SRC=HOME/'.local/share/chezmoi/dot_config'
RB=HOME/'.local/opt/caelestia-niri/rollback/work/niri/cfg'
PREF='caelestia/desktop-preferences.json'
DEFAULTS=dict(copy=True,ime=True,media=True,power=True,device=True,download=True,agent=True,
              compact=True,hideFullscreen=True,delay=100,thumbs=True,bounce=True,tempo=100,warm=60)
class Problem(Exception): pass
def require(ok,msg='配置格式已变化，请刷新后重试'):
    if not ok:raise Problem(msg)
def call(*args):
    return subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,
                          timeout=6,check=True,env={**os.environ,'LC_ALL':'C'}).stdout.strip()
def safe(*args):
    try:return call(*args)
    except (OSError,subprocess.SubprocessError):return ''
def atomic(path,data):
    require(path.is_file() and not path.is_symlink(),'配置文件缺失或已更换')
    mode=stat.S_IMODE(path.stat().st_mode)
    with tempfile.NamedTemporaryFile(dir=path.parent,prefix='.nexus-',delete=False) as f:
        tmp=Path(f.name)
        f.write(data);os.fchmod(f.fileno(),mode)
    try:os.replace(tmp,path)
    finally:tmp.unlink(missing_ok=True)
def sync(texts,reload_niri):
    originals={}
    for rel,data in texts.items():
        live=CFG/rel;source=SRC/rel
        files=[source]
        if rel in ('niri/cfg/rules.kdl','niri/cfg/keybinds.kdl','niri/cfg/autostart.kdl'):files.append(RB/Path(rel).name)
        files.append(live)
        old=live.read_bytes()
        for f in files:
            require(f.is_file() and not f.is_symlink() and f.read_bytes()==old,'本地副本有差异，未覆盖，请先核对')
            originals[f]=(old,data.encode())
    if reload_niri:
        with tempfile.TemporaryDirectory(prefix='nexus-check-',dir=HOME/'tmp') as d:
            tmp=Path(d)
            shutil.copy2(NIRI/'config.kdl',tmp/'config.kdl')
            shutil.copytree(NIRI/'cfg',tmp/'cfg')
            for rel,data in texts.items():(tmp/'cfg'/Path(rel).name).write_text(data)
            try:call('niri','validate','-c',str(tmp/'config.kdl'))
            except subprocess.SubprocessError:raise Problem('niri 配置校验失败，已保留原设置')
    done=[]
    try:
        for f,(prev,data) in originals.items():
            require(f.read_bytes()==prev)
            atomic(f,data);done.append(f)
        if reload_niri:
            call('niri','validate')
            call('niri','msg','action','load-config-file')
    except Exception:
        for f in reversed(done):
            if f.read_bytes()==originals[f][1]:atomic(f,originals[f][0])
        if reload_niri:safe('niri','msg','action','load-config-file')
        raise Problem('应用未完成，已回退本次改动')

# key: file, unique block, property, default. Only these scalar settings are writable.
FIELDS={
'gaps':('layout','layout','gaps',8),'radius':('rules',None,'geometry-corner-radius',16),
'center':('layout','layout','center-focused-column','never'),
'single':('layout','layout','always-center-single-column',False),
'follow':('input','input','focus-follows-mouse',False),
'back':('input','input','workspace-auto-back-and-forth',False),
'mouseSpeed':('input','mouse','accel-speed',0.0),'mouseNatural':('input','mouse','natural-scroll',False),
'left':('input','mouse','left-handed',False),'tap':('input','touchpad','tap',False),
'natural':('input','touchpad','natural-scroll',False),'typing':('input','touchpad','dwt',False),
'padSpeed':('input','touchpad','accel-speed',0.0)}
def field(text,name,new=None):
    _,block,key,default=FIELDS[name]
    start,end,indent=0,len(text),'        '
    if block:
        blocks=list(re.finditer(r'(?m)^([ \t]*)'+block+r'[ \t]*\{[ \t]*\n',text))
        require(len(blocks)==1)
        start=blocks[0].end();ind=blocks[0][1];indent=ind+'    '
        stop=re.search(r'(?m)^'+re.escape(ind)+r'\}[ \t]*(?://[^\n]*)?$',text[start:])
        require(stop);end=start+stop.start()
    body=text[start:end]
    pat=r'(?m)^('+re.escape(indent)+r')(// nexus: )?'+key+r'\b([^\n]*)$'
    hits=list(re.finditer(pat,body));require(len(hits)<=1)
    match=hits[0] if hits else None
    if not match:require(name not in ('gaps','radius','center'))
    arg=match[3].split('//',1)[0].strip() if match else ''
    value=0 if isinstance(default,float) else default
    if match and not match[2]:
        if isinstance(default,bool):
            require(not arg);value=True
        elif isinstance(default,float):value=round(float(arg)*100)
        elif isinstance(default,int):value=int(arg)
        else:value=arg.strip('"')
    if new is None:return value
    if new==value:return text
    if isinstance(default,bool):
        if match:
            line=indent+('' if new else '// nexus: ')+key+match[3]
        else:line=indent+key
    else:
        raw=f'{new/100:g}' if isinstance(default,float) else json.dumps(new)
        if match:
            require(arg);line=match[0].replace(key+match[3],key+match[3].replace(arg,raw,1))
        else:line=indent+key+' '+raw
    if match:body=body[:match.start()]+line+body[match.end():]
    else:body=body.rstrip()+'\n'+line+'\n'
    result=text[:start]+body+text[end:]
    require(field(result,name)==new)
    return result

def read_niri(keys,changed):
    files={};values={}
    for key in keys:
        rel='niri/cfg/'+FIELDS[key][0]+'.kdl'
        if rel not in files:files[rel]=(CFG/rel).read_text()
        values[key]=field(files[rel],key)
        if key in changed:files[rel]=field(files[rel],key,changed[key])
    return values,{rel:text for rel,text in files.items() if text!=(CFG/rel).read_text()}

def power_state():
    values={};info=[]
    for output in json.loads(safe('niri','msg','-j','outputs') or '{}').values():
        idx=output.get('current_mode')
        if idx is None:continue
        mode=output['modes'][idx]
        info.append((output['name'],f"{mode['width']} × {mode['height']}  ·  {mode['refresh_rate']/1000:g} Hz",
                     f"缩放 {output['logical']['scale']*100:g}%   ·   "+('可变刷新率已启用' if output.get('vrr_enabled') else '固定刷新率'),'monitor'))
    b=safe('brightnessctl','-c','backlight','-m').split(',')
    if len(b)>=5:values['brightness']=int(b[3].strip('%'))
    caps=sorted(Path('/sys/class/power_supply').glob('BAT*/capacity'))
    for f in caps:
        status=(f.parent/'status').read_text().strip()
        info.append(('电池电量',f.read_text().strip()+'%',{'Discharging':'使用电池','Charging':'充电中','Full':'已充满','Not charging':'已接通电源'}.get(status,status),'battery_full'))
    current=safe('powerprofilesctl','get')
    profiles=[x for x in re.findall(r'(?m)^[ *]*(performance|balanced|power-saver):',safe('powerprofilesctl','list'))]
    if current in profiles:values['profile']=current
    return values,info,profiles

def apply_power(delta,old):
    changed=[]
    def setval(k,v):
        if k=='profile':call('powerprofilesctl','set',v)
        else:call('brightnessctl','-c','backlight','set',str(max(1,min(v,100)))+'%')
    try:
        for k,v in delta.items():
            setval(k,v);changed.append(k)
        now=power_state()[0]
        for k,v in delta.items():
            require(abs(now[k]-v)<=1 if k=='brightness' else now[k]==v)
    except Exception:
        for k in reversed(changed):
            try:setval(k,old[k])
            except Exception:raise Problem('设备拒绝修改，请刷新核对电源状态')
        raise Problem('未能应用，请检查电源服务和亮度权限')

def snapshot(page,request=None):
    rows=[];values={};spec={}
    def group(title):rows.append(dict(kind='group',label=title))
    def info(label,value,note='',icon=''):
        rows.append(dict(kind='info',label=label,value=value,note=note,icon=icon))
    def control(key,label,note='',lo=None,hi=None,options=None,icon='',unit=''):
        kind='choice' if options else ('slider' if icon else 'step') if lo is not None else 'toggle'
        spec[key]=(kind,lo,hi,options)
        rows.append(dict(kind=kind,key=key,label=label,note=note,lo=lo,hi=hi,options=options or [],icon=icon,unit=unit))
    if page=='power':
        values,outputs,profiles=power_state()
        group('显示与电池')
        for item in outputs:info(*item)
        if 'brightness' in values:control('brightness','内置屏幕亮度','',1,100,icon='brightness_6',unit='%')
        else:info('亮度','未检测到背光设备')
        group('电源管理')
        if 'profile' in values:
            names={'power-saver':'节能','balanced':'平衡','performance':'高性能'}
            control('profile','电源模式','由系统电源服务管理',options=[[p,names[p]] for p in profiles[::-1]])
        else:info('电源模式','系统服务不可用')
    elif page=='windows':
        group('窗口布局')
        control('radius','窗口圆角','普通窗口的圆角半径，单位为像素',0,36)
        control('gaps','窗口间距','平铺窗口之间的距离，单位为像素',0,32)
        control('center','聚焦列居中','',options=[['never','从不'],['on-overflow','超出屏幕时'],['always','始终']])
        control('single','单列自动居中','工作区只剩一列窗口时保持居中')
        group('焦点与工作区')
        control('follow','焦点跟随鼠标','指针进入窗口时自动聚焦')
        control('back','返回上一个工作区','再次选择当前工作区编号时返回上一个工作区')
    elif page=='input':
        group('鼠标')
        control('mouseSpeed','指针速度','',-100,100,icon='mouse',unit='%')
        control('mouseNatural','自然滚动','反转鼠标滚轮的滚动方向')
        control('left','左手模式','交换鼠标主键和副键')
        group('触控板')
        control('padSpeed','触控板速度','',-100,100,icon='touchpad_mouse',unit='%')
        control('tap','轻触点击','轻点触控板即可完成点击')
        control('natural','自然滚动','内容随手指移动')
        control('typing','打字时停用触控板','减少输入时手掌误触')
    elif page=='island':
        prefs=json.loads((CFG/PREF).read_text())
        values={**DEFAULTS,**prefs}
        group('灵动岛提示')
        for k,t in [('copy','复制提示'),('ime','中英文切换'),('download','下载进度与完成'),('media','正在播放'),('power','电源接入与断开'),('device','音频设备与麦克风'),('agent','Agent 任务通知'),('compact','显示进行中的 Agent 数量'),('hideFullscreen','全屏时隐藏灵动岛')]:control(k,t)
        control('delay','提示停留时间','',50,200,icon='timer',unit='%')
        group('文件暂存岛')
        control('thumbs','图片缩略图','关闭后显示文件类型')
        control('bounce','展开回弹','关闭后平滑滑出')
        control('tempo','开合动画时长','',50,150,icon='animation',unit='%')
        control('warm','关闭后保留进程','单位为秒，设为 0 可立即释放',0,180)
    elif page=='keys':
        for groupname,bindings in shortcuts():
            group(groupname)
            for title,combo in bindings:info(title,combo)
    else:raise Problem('未知页面')
    if page in ('windows','input'):values=read_niri(spec,{})[0]
    if request is not None:
        changes=request['changes'];expected=request['expected']
        require(isinstance(changes,dict) and changes and set(changes)<=spec.keys())
        for k,v in changes.items():
            kind,lo,hi,opts=spec[k]
            require(values[k]==expected[k],'设置已被其他程序修改，请刷新后再试')
            if opts:require(v in [i[0] for i in opts])
            elif kind=='toggle':require(type(v) is bool)
            else:require(type(v) is int and lo<=v<=hi)
        if page in ('windows','input'):
            check,files=read_niri(spec,changes)
            require(check==values)
            sync(files,True)
        elif page=='island':sync({PREF:json.dumps({**values,**changes},indent=2)+'\n'},False)
        elif page=='power':apply_power(changes,values)
        return snapshot(page)
    return dict(rows=rows,values=values)

def shortcuts():
    launches={'Mod+Return':'终端 · Ghostty','Mod+Space':'应用启动器','Mod+B':'浏览器','Mod+ALT+L':'锁屏','Mod+Shift+Q':'电源菜单','Mod+A':'仪表盘','Mod+E':'文件管理器',
              'Mod+Shift+Z':'Kando 菜单','Mod+Shift+U':'切换 UGEE 数位板按键','Mod+V':'增强剪贴板','Mod+Shift+D':'文件暂存岛','Mod+Shift+R':'录屏控制面板','Mod+Shift+V':'经典剪贴板','Mod+Print':'截图标记'}
    media={'AudioRaiseVolume':'提高音量','AudioLowerVolume':'降低音量','AudioMute':'静音','AudioMicMute':'麦克风静音','AudioNext':'下一首','AudioPrev':'上一首','AudioPlay':'播放','AudioPause':'暂停','MonBrightnessUp':'提高亮度','MonBrightnessDown':'降低亮度'}
    actions={'show-hotkey-overlay':'查看 niri 快捷键','close-window':'关闭窗口','center-column':'居中当前列','center-visible-columns':'居中可见列',
        'consume-window-into-column':'窗口并入列','expel-window-from-column':'将窗口移出列','toggle-window-floating':'切换浮动窗口','maximize-column':'最大化列',
        'fullscreen-window':'切换全屏','toggle-column-tabbed-display':'切换标签模式','screenshot':'区域截图','screenshot-screen':'截取屏幕','screenshot-window':'截取窗口',
        'toggle-keyboard-shortcuts-inhibit':'切换快捷键抑制','quit':'退出 niri','power-off-monitors':'关闭显示器','toggle-overview':'工作区概览'}
    directions={'left':'左','right':'右','up':'上','down':'下','first':'首','last':'末','previous':'上一个'}
    prefixes={'focus-column':'聚焦{}列','focus-window':'聚焦{}方窗口','focus-monitor':'聚焦{}方显示器','move-column':'向{}移动列','move-window':'向{}移动窗口','move-column-to':'移到{}列','move-column-to-monitor':'移到{}方显示器','focus-workspace':'切换到{}工作区','move-column-to-workspace':'移动列到{}工作区','consume-or-expel-window':'向{}合并或拆分窗口'}
    parts={'Mod':'Win','Return':'Enter','TAB':'Tab','CTRL':'Ctrl','ALT':'Alt','ESCAPE':'Esc','Left':'←','Right':'→','UP':'↑','Up':'↑','Down':'↓','WheelScrollDown':'滚轮下','WheelScrollUp':'滚轮上','BracketLeft':'[','BracketRight':']','Equal':'=','Minus':'−','Comma':',','Period':'.'}
    groups={'应用与桌面':[],'窗口管理':[('最近窗口','Alt + Tab'),('反向切换窗口','Alt + Shift + Tab')],'工作区与显示器':[],'音频与亮度':[],'其他':[]}
    for f in (NIRI/'cfg/keybinds.kdl',NIRI/'config.kdl'):
        text=f.read_text()
        if f.name=='config.kdl': text=text.split('environment {')[0]
        for line in text.splitlines():
            m=re.match(r'^\s*([\w+]+)\s+[^{]*\{\s*([a-z-]+)([^;}]*)',line)
            if not m:continue
            key,op,arg=m.groups()
            if op in ('binds','input','environment'):continue
            combo=' + '.join(parts.get(k,k) for k in key.split('+'))
            group='窗口管理'
            name=actions.get(op,op)
            if op.startswith('spawn'):
                group='应用与桌面';name=launches.get(key,'启动应用')
                if key.startswith('XF86'):
                    group='音频与亮度';name=media.get(key[4:],key[4:])
                    combo=key[4:]
            elif op in ('focus-workspace','move-column-to-workspace') and arg.strip().isdigit():
                name=('切换至工作区 ' if op=='focus-workspace' else '移动列到工作区 ')+arg.strip()
            elif op in ('set-column-width','set-window-height'):
                name=('增大' if '+' in arg else '减小')+('列宽' if 'column' in op else '窗口高度')
            elif op.rsplit('-',1)[0] in prefixes:
                prefix,direction=op.rsplit('-',1);name=prefixes[prefix].format(directions.get(direction,direction))
            elif op in ('quit','show-hotkey-overlay','toggle-keyboard-shortcuts-inhibit','screenshot','screenshot-window','screenshot-screen'):group='其他'
            if 'workspace' in op or 'monitor' in op or op=='toggle-overview':group='工作区与显示器'
            groups[group].append((name,combo))
    return groups.items()

def main():
    try:
        page=sys.argv[1]
        request=json.loads(sys.argv[2]) if len(sys.argv)>2 else None
        if request is not None or (Path(os.environ["XDG_RUNTIME_DIR"])/"caelestia-preferences.lock").exists():
            lock=open(Path(os.environ['XDG_RUNTIME_DIR'])/'caelestia-preferences.lock','a')
            fcntl.flock(lock,fcntl.LOCK_EX if request else fcntl.LOCK_SH)
        result=snapshot(page,request)
    except Problem as e:result={'error':str(e)}
    except Exception:result={'error':'读取或应用失败，请刷新并检查本地配置'}
    print(json.dumps(result,ensure_ascii=False))
if __name__=='__main__':
    if len(sys.argv)==3:
        # Quickshell destroys the page's Process on navigation. Let the worker
        # finish a requested transaction even if the page has already closed.
        worker=subprocess.run([sys.executable,'-B',__file__,*sys.argv[1:],'worker'],
                              stdout=subprocess.PIPE,start_new_session=True)
        sys.stdout.buffer.write(worker.stdout)
    else:
        main()
