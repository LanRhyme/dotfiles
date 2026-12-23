"""Local Nexus control centre. Rebuild allowed actions from current state on every request."""
import os, sys, json, re, shutil, subprocess as sp, time, hashlib, runpy, tempfile, fcntl
from pathlib import Path as P

H = P.home()
CFG = H/'.config/caelestia'
DOT = H/'.local/share/chezmoi'
STATE = H/'.local/state/caelestia/nexus'
rows, actions = [], {}
class Problem(Exception): pass

def require(test, reason='状态已变化，请刷新后重试'):
    if not test:
        raise Problem(reason)

def run(*args, timeout=6, data=None):
    result = sp.run(args, input=data, stdout=sp.PIPE, stderr=sp.PIPE, timeout=timeout,
                    text=True, errors='replace', env={**os.environ,'LC_ALL':'C.UTF-8'})
    if result.returncode:
        raise Problem('操作未完成 · '+ (result.stderr.strip().splitlines() or ['未授权或服务不可用'])[-1][:160])
    return result.stdout.strip()

def read(*args):
    try: return run(*args)
    except (Problem, OSError, sp.SubprocessError): return ''

def file(path, default=''):
    try: return P(path).read_text().strip()
    except OSError: return default

def group(label):
    rows.append(dict(group=label))

def row(title, note='', buttons=(), **extra):
    rows.append(dict(title=title, note=str(note), buttons=list(buttons), **extra))

def action(label, key, fn, prompt=''):
    actions[key]=fn
    return dict(label=label,key=key,prompt=prompt)

def cmd(label, detail, *args):
    key=hashlib.sha256(json.dumps(args).encode()).hexdigest()[:24]
    def perform():
        run(*args, timeout=1800 if '/usr/bin/pacman' in args else 120)
    return action(label,key,perform,detail)

def jump(label, page):
    return dict(label=label,target=page)

def size(n):
    return f'{n/1073741824:.1f} GiB' if n>=1073741824 else f'{n/1048576:.0f} MiB'

def disk(path):
    total, _, free = shutil.disk_usage(path)
    row(str(path),f'可用 {size(free)}  /  {size(total)}',percent=round(100*(1-free/total)))

def home():
    uptime=int(float(file('/proc/uptime').split()[0]))//60
    row(os.uname().nodename, f'{os.uname().release}  ·  已运行 {uptime//60} 小时 {uptime%60} 分钟',
        [jump('系统信息','about')],hero=True)
    group('常用设置')
    row('Aether 与键盘','配置文件、快捷操作与 T87 Ultra',[jump('Aether','aether'),jump('灯效','lights')])
    row('桌面与外观','壁纸、字体、窗口间距和动态配色',[jump('个性化','style'),jump('窗口','windows')])
    row('网络与设备', primary_connection()[1] or '无默认连接',
        [jump('网络','network'),jump('蓝牙','bluetooth'),jump('声音','audio')])
    bat='/sys/class/power_supply/BAT0/'
    row('电源与显示', '电量 '+file(bat+'capacity','—')+'%',
        [jump('切换档位','cycle'),jump('电源','power'),jump('屏幕','display')],power=True)
    group('系统负载')
    mem={a:int(b)*1024 for a,b in re.findall(r'^(MemTotal|MemAvailable):\s+(\d+)',file('/proc/meminfo'),re.M)}
    used=mem['MemTotal']-mem['MemAvailable']
    row('内存',size(used)+'  /  '+size(mem['MemTotal']),[jump('进程','tasks')],percent=round(100*used/mem['MemTotal']))
    disk('/')
    row('处理器',file('/proc/loadavg').split()[0]+'  ·  1 分钟平均负载  /  '+str(os.cpu_count())+' 线程',
        [jump('硬件','hardware'),jump('存储','storage')])
    failures=read('systemctl','--user','--failed','--no-legend','--plain')
    row('用户服务',f'{len(failures.splitlines())} 个失败单元',[jump('管理','units'),jump('日志','logs')])

def hardware():
    group('电池与充电')
    battery=P('/sys/class/power_supply/BAT0')
    if battery.exists():
        full=int(file(battery/'charge_full','0'))
        design=int(file(battery/'charge_full_design','0'))
        row(file(battery/'model_name','电池'),file(battery/'status')+'  ·  '+file(battery/'cycle_count','—')+' 次循环')
        if design: row('估算健康度',f'{full//1000} / {design//1000} mAh',percent=round(100*full/design))
        row('充电上限',file(battery/'charge_control_end_threshold','本机没有公开充电阈值接口'))
    group('计算与图形')
    row('处理器',next((x.split(':')[-1].strip() for x in file('/proc/cpuinfo').splitlines() if x.startswith('model name')),'—'))
    for line in read('lspci').splitlines():
        if any(x in line for x in ('VGA compatible','3D controller','Display controller')):
            row('显卡',line.split(': ',1)[-1])
    for f in sorted(P('/sys/class/hwmon').glob('*/temp1_input')):
        value=file(f)
        if value.isdigit() and 0<int(value)<130000:
            row(file(f.parent/'name'),f'{int(value)/1000:.1f} °C')
    group('USB 与手柄')
    for dev in sorted(P('/sys/bus/usb/devices').glob('*/product')):
        if 'Root Hub' not in file(dev): row(file(dev),file(dev.parent/'manufacturer'))
    for dev in P('/sys/class/input').glob('js*'): row(file(dev/'device/name'),dev.name)

def display():
    outputs=json.loads(run('niri','msg','-j','outputs'))
    for name,info in outputs.items():
        if info['current_mode'] is None: continue
        def mode(m): return f"{m['width']}x{m['height']}@{m['refresh_rate']/1000:.3f}"
        current=mode(info['modes'][info['current_mode']])
        group(name+'  ·  本次会话生效')
        def trial(label, kind, new, old, output=name):
            key=f'{output}:{kind}:{new}:{old}'
            def change():
                base=['/usr/bin/niri','msg','output',output,kind]
                run('systemd-run','--user','--collect','--unit=nexus-display-reset','--on-active=20s',*base,old)
                run(*base,new)
                return '20 秒内点击保留，否则自动恢复'
            return action(label,key,change,'临时调整 '+name+' 至 '+new+'，20 秒后自动恢复')
        if read('systemctl','--user','is-active','nexus-display-reset.timer')=='active':
            row('正在预览','20 秒后恢复，保留仅对当前会话有效',
                [cmd('保留','', 'systemctl','--user','stop','nexus-display-reset.timer')])
        row('当前模式',current)
        for m in info['modes']:
            val=mode(m)
            if val!=current: row(val+' Hz','推荐' if m['is_preferred'] else '',[trial('试用','mode',val,current)])
        scale=str(info['logical']['scale'])
        for val in ('1','1.25','1.5','2'):
            if float(val)!=float(scale): row(f'缩放 {float(val)*100:g}%',f'当前 {float(scale)*100:g}%',[trial('试用','scale',val,scale)])
        if info['vrr_supported']:
            row('可变刷新率','当前'+('启用' if info['vrr_enabled'] else '未激活'),
                [cmd('按需','仅匹配游戏规则时启用','niri','msg','output',name,'vrr','on','--on-demand'),
                 cmd('关闭','本次会话关闭可变刷新率','niri','msg','output',name,'vrr','off')])
        if len(outputs)>1:
            for peer,other in outputs.items():
                if name==peer or not other['logical']: continue
                loc=other['logical']
                row('排列在 '+peer+' 右侧','当前会话有效',[cmd('排列','调整显示器位置','niri','msg','output',name,'position','set',str(loc['x']+loc['width']),str(loc['y']))])
    row('夜间模式','未检测到已接入的色温服务')

def service(name, title=None, system=False):
    ctl=['systemctl']+([] if system else ['--user'])
    status=read(*ctl,'show',name,'-p','ActiveState','-p','UnitFileState','-p','LoadState')
    if not status or 'LoadState=not-found' in status:
        row(title or name,'未安装或不可用')
        return
    active='ActiveState=active' in status
    enabled='UnitFileState=enabled' in status
    base=(['pkexec','/usr/bin/systemctl'] if system else ctl)
    def button(label,verb):
        return cmd(label,label+' '+name+'，可能影响正在使用的功能',*base,verb,name)
    buttons=[button('停止','stop') if active else button('启动','start')]
    if active: buttons.append(button('重启','restart'))
    if enabled or 'UnitFileState=disabled' in status:
        buttons.append(button('取消自启','disable') if enabled else button('设为自启','enable'))
    row(title or name,('运行中' if active else '未运行')+('  ·  已自启' if enabled else ''),buttons)

def download_rows():
    import datetime
    import stat
    folder=P(read('xdg-user-dir','DOWNLOAD') or str(H/'Downloads')).resolve()
    if folder==H or not folder.is_dir():
        row('未配置下载文件夹','请先设置 XDG 下载目录',symbol='folder_off')
        return
    items=[]
    for entry in os.scandir(folder):
        if entry.name.startswith('.') and not entry.name.lower().endswith(('.part','.crdownload','.download')): continue
        try: info=entry.stat(follow_symlinks=False)
        except OSError: continue
        if not stat.S_ISREG(info.st_mode): continue
        partial=entry.name.lower().endswith(('.part','.crdownload','.download','.aria2','.opdownload','.tmp'))
        items.append((partial,info.st_mtime,info.st_size,P(entry.path),info.st_dev,info.st_ino))
    # aria2 stores metadata separately. Only the payload reflects the file size.
    sidecars={str(p)[:-6] for _,_,_,p,_,_ in items if p.name.lower().endswith('.aria2')}
    if sidecars:
        paths={str(item[3]) for item in items}
        items=[(part or str(p) in sidecars,stamp,total,p,dev,ino) for part,stamp,total,p,dev,ino in items
               if not (p.name.lower().endswith('.aria2') and str(p)[:-6] in paths)]
    items.sort(reverse=True)
    n=sum(x[0] for x in items)
    row('下载目录',f'{len(items)} 个文件   ·   {n} 个临时文件   ·   共 {size(sum(x[2] for x in items))}',
        [cmd('打开目录','', 'xdg-open',str(folder)),jump('存储','storage')],hero=True,symbol='download')
    def reveal(p):
        run('gdbus','call','--session','--dest','org.freedesktop.FileManager1','--object-path','/org/freedesktop/FileManager1',
            '--method','org.freedesktop.FileManager1.ShowItems',json.dumps([p.as_uri()]),'')
        return '已定位文件'
    def shelf(p):
        proc=sp.Popen([sys.executable,'-B',str(CFG/'desk-tools.py'),'shelf','--drop'],stdin=sp.PIPE,
                      stdout=sp.DEVNULL,stderr=sp.DEVNULL,start_new_session=True,text=True)
        with proc.stdin as stream: stream.write(json.dumps([p.as_uri()])+'\n')
        return '已发送到暂存岛'
    for partial,label in ((True,'下载临时文件 · 不代表仍在传输'),(False,'最近写入')):
        matches=[i for i in items if i[0]==partial]
        selected=matches[:40]
        if not selected: continue
        group(f'{label}  ·  {len(selected)} / {len(matches)} 项')
        for _,stamp,total,p,dev,ino in selected:
            ident=hashlib.sha256(os.fsencode(p)+f'{dev}:{ino}'.encode()).hexdigest()
            buttons=[action('定位','reveal-'+ident,lambda p=p:reveal(p))]
            if not partial and (CFG/'desk-tools.py').is_file():
                buttons.append(action('暂存','shelf-'+ident,lambda p=p:shelf(p)))
            note=datetime.datetime.fromtimestamp(stamp).strftime('%m-%d  %H:%M')
            amount=size(total) if total>=1048576 else f'{total/1024:.1f} KiB'
            row(p.name,amount+'   ·   '+note,buttons,symbol='downloading' if partial else 'description',
                transfer=ident if partial else '',amount=total)
    if not items: row('暂无文件','此处仅显示下载目录中的普通文件',symbol='folder_open')

def system_health():
    import psutil
    load=psutil.cpu_percent(interval=0.18)
    mem=psutil.virtual_memory()
    cpu=next((file(x/'temp') for x in P('/sys/class/thermal').glob('thermal_zone*') if file(x/'type')=='x86_pkg_temp'),'')
    temp=f'{int(cpu)/1000:.0f} °C' if cpu.isdigit() else '温度不可用'
    row('处理器   ·   '+temp,f'使用率 {load:.1f}%   ·   {os.cpu_count()} 个逻辑核心',
        [jump('进程','tasks')],hero=True,symbol='memory',percent=round(load))
    row('内存',f'已用 {mem.percent:.0f}%   ·   可用 {size(mem.available)}  /  {size(mem.total)}    ·    交换空间已用 {size(psutil.swap_memory().used)}',symbol='developer_board',percent=round(mem.percent))
    group('供电与温度')
    b=P('/sys/class/power_supply/BAT0')
    full,design=[int(file(b/x,'0')) for x in ('charge_full','charge_full_design')]
    if design:
        ratio=100*full/design
        row(f'电池健康度   {ratio:.1f}%',f'当前电量 {file(b/"capacity")}%   ·   满充 {full//1000} / 设计 {design//1000} mAh',
            [jump('电源','power')],symbol='battery_charging_full',percent=round(ratio))
    for d in P('/sys/class/drm').glob('card[0-9]'):
        if file(d/'device/vendor')=='0x10de':
            status=file(d/'device/power/runtime_status')
            row('NVIDIA 独显',{'active':'已唤醒','suspended':'已休眠'}.get(status,status or '未知'),
                [jump('硬件','hardware')],symbol='developer_board')
    throttle=file('/sys/devices/system/cpu/cpu0/thermal_throttle/package_throttle_total_time_ms')
    if throttle.isdigit(): row('热降频',f'本次启动累计 {int(throttle)//60000} 分 {int(throttle)//1000%60} 秒',symbol='thermostat')
    group('存储与维护')
    disk('/')
    for x in sorted(P('/sys/class/hwmon').glob('hwmon*')):
        t=file(x/'temp1_input')
        if file(x/'name')=='nvme' and t.isdigit():
            row('SSD · '+(x/'device').resolve().name,f'{int(t)/1000:.1f} °C',symbol='hard_drive')
    for scope,label in [([], '系统服务'),(['--user'],'用户服务')]:
        try:
            failed=run('systemctl',*scope,'--failed','--plain','--no-legend').splitlines()
            msg='无失败单元' if not failed else f'{len(failed)} 个失败单元 · '+', '.join(l.split()[0] for l in failed[:3])
        except Problem: msg='状态不可用'
        row(label,msg,[jump('查看','units')],symbol='settings_applications')
    for unit,title,scope in [('paccache.timer','包缓存维护',[]),('btrfs-scrub@-.timer','磁盘校验',[]),('dotfiles-restore-point.timer','配置恢复点',['--user'])]:
        when=read('systemctl',*scope,'show',unit,'-p','NextElapseUSecRealtime','--value')
        row(title,'下次  '+when if when and when!='n/a' else '暂无计划',symbol='schedule')
    base=H/'.local/state/dotfiles-restore-points'
    pts=sorted(x.parent.name for x in base.glob('????-??-??/.complete'))
    if pts: row('本机恢复点',f'最近 {pts[-1]}   ·   已保留 {len(pts)} 份',[cmd('查看目录','','xdg-open',str(base))],symbol='restore')

def controls():
    row('当前电源档位', '电池 '+file('/sys/class/power_supply/BAT0/capacity','—')+'%',
        [jump('切换档位','cycle'),jump('屏幕','display')],power=True,hero=True,symbol='bolt')
    group('桌面与外设')
    for title,detail,icon,targets in [
        ('Aether','桌面配置、窗口和布局','dashboard',[('配置','aether'),('动效','tuning'),('窗口','windows')]),
        ('键盘与输入','T87 灯效、触控板与输入法','keyboard',[('灯效','lights'),('指针','input'),('输入法','ime')]),
        ('声音与设备','音量、输出与设备配对','headphones',[('音频','audio'),('麦克风','micyou'),('蓝牙','bluetooth')]),
        ('手机与平板','连接状态、剪贴板和投屏','devices',[('设备','mobile'),('组网','tailnet')]),
        ('常用工具','下载目录、网络与健康状态','widgets',[('下载','downloads'),('网络','links'),('健康','health')])]:
        row(title,detail,[jump(a,k) for a,k in targets],symbol=icon)
    group('后台开关')
    for unit,name in [('t87light.service','键盘灯效'),('caelestia-cliplink.service','跨设备剪贴板'),('adb-autoconnect.service','ADB 自动重连'),('ugee-key-bridge.service','数位板快捷键')]:
        service(unit,name)

def primary_connection():
    # Prefer NetworkManager's primary device over local USB links and tunnel routes.
    nm='org.freedesktop.NetworkManager'
    def prop(path,iface,key):
        return json.loads(read('busctl','--json=short','get-property',nm,path,nm+iface,key) or '{}').get('data')
    active=prop('/org/freedesktop/NetworkManager','','PrimaryConnection')
    if active and active!='/':
        devices=prop(active,'.Connection.Active','Devices')
        if devices:
            dev=prop(devices[0],'.Device','Interface')
            if dev: return dev,prop(active,'.Connection.Active','Id') or dev
    routes=json.loads(read('ip','-j','-4','route','show','default') or '[]')
    route=min(routes,key=lambda x:x.get('metric',0),default={})
    dev=route.get('dev')
    current=read('nmcli','-g','GENERAL.CONNECTION','device','show',dev) if dev else ''
    return dev,current

def connection_summary():
    dev,current=primary_connection()
    row(current or dev or '无默认连接',('主连接   ·   '+dev if dev else '请检查无线或有线网络'),
        [jump('网络设置','network'),jump('组网','tailnet')],hero=True,symbol='lan')
    if dev:
        directory=P('/sys/class/net')/dev/'statistics'
        rx,tx=(int(file(directory/(s+'_bytes'),'0')) for s in ('rx','tx'))
        row('本次接口流量',f'接收 {size(rx)}   ·   发送 {size(tx)}',symbol='swap_vert')
        for l in file('/proc/net/wireless').splitlines()[2:]:
            parts=l.split()
            if parts and parts[0]==dev+':':
                row('无线信号',parts[3].rstrip('.')+' dBm',symbol='wifi')
    state=read('nmcli','networking','connectivity')
    row('联网检测',{'full':'互联网可用','portal':'需要网页登录','limited':'连接受限','none':'未连接'}.get(state,'未检测')+'   ·   NetworkManager 缓存状态',
        [action('重新检测','connectivity-check',lambda:run('nmcli','networking','connectivity','check',timeout=20),'让 NetworkManager 发起联网检测？')],symbol='public')
    return dev


def links():
    primary=connection_summary()
    group('校园网')
    active=read('nmcli','-g','GENERAL.CONNECTION','device','show','wlan0')
    result=read('busctl','--user','call','org.freedesktop.secrets','/org/freedesktop/secrets',
                'org.freedesktop.Secret.Service','SearchItems','a{ss}','2','application','campus-portal','network','ZJBTI-QSKD')
    row('ZJBTI-QSKD',('当前已连接' if active=='ZJBTI-QSKD' else '当前未连接')+'  ·  '+
        ('已保存凭据' if 'collection/' in result else '未检测到可用凭据'),[jump('无线网络','network')])
    service('captive-portal-monitor.service','自动认证与网页登录检测')
    if active=='ZJBTI-QSKD':
        def save():
            mod=runpy.run_path(str(H/'.local/bin/captive-portal-monitor.py'))
            net=mod['connection']()
            require(net and re.fullmatch(r'1[0-9]{10}',value) and password,'请输入正确的手机号和密码')
            mod['request'](mod['ROOT'])
            record=dict(phone=value,password=password,uuid=net[1],gateway=net[3],mac=mod['gateway_mac'](net[3]))
            mod['command'](['secret-tool','store','--label=校园网自动登录',*mod['SECRET']],json.dumps(record).encode(),timeout=90)
        row('更新密钥环凭据','只在保存时写入，不回显已有密码',[action('保存','credentials',save,'学校使用 HTTP，服务器身份无法验证，未加密时密码会明文传输，确认接受并替换凭据？')],secret=True)
    group('网络与隧道')
    for item in read('nmcli','-t','-f','NAME,TYPE,DEVICE','con','show','--active').splitlines():
        name,_,device=item.rpartition(':')
        if device!='lo': row(device,name)
    row('DNS',(read('nmcli','-g','IP4.DNS','device','show',primary) or '自动') if primary else '无默认连接',
        [cmd('刷新缓存','清空本机 DNS 缓存','resolvectl','flush-caches')] if read('systemctl','is-active','systemd-resolved') else [])
    row('Tailscale','设备、连接诊断、DNS 与路由',[jump('管理','tailnet')])
    tun=P('/sys/class/net/FlClash')
    note='未检测到隧道接口'
    if tun.exists():
        rx,tx=[int(file(tun/'statistics'/x,'0')) for x in ('rx_bytes','tx_bytes')]
        note=f'接口已启用   ·   接收 {size(rx)}   ·   发送 {size(tx)}'
    row('FlClash 隧道',note,[jump('自启管理','startup')])
    group('连接维护')
    service('tailscale-watchdog.service','Tailscale 自动恢复')
    service('pad-usb-link.service','平板 USB 直连')
    service('adb-autoconnect.service','ADB 自动重连')

def units():
    group('常用用户服务')
    for name in ['adb-autoconnect','captive-portal-monitor','syncthing','pipewire','wireplumber','pipewire-pulse']:
        service(name+'.service')
    group('系统服务 · 按需授权')
    for name in ['bluetooth','tailscaled','cups','libvirtd','docker','sshd']:
        service(name+'.service',system=True)
    group('运行中的其他用户服务')
    for line in read('systemctl','--user','list-units','--type=service','--state=running','--plain','--no-legend').splitlines():
        row(line.split()[0],' '.join(line.split()[4:]))

def tasks():
    group('我的进程 · 按内存占用排序')
    for line in read('ps','-u',str(os.getuid()),'-o','pid=,rss=,pcpu=,comm=','--sort=-rss').splitlines()[:60]:
        pid,ram,cpu,name=line.split(None,3)
        if int(pid)==os.getpid() or not (P('/proc')/pid).exists(): continue
        path=P('/proc')/pid
        stamp=file(path/'stat').rpartition(') ')[2].split()
        if len(stamp)<20: continue
        buttons=[]
        if name not in ('niri','qs','systemd','dbus-broker','Xwayland','pipewire','wireplumber','gnome-keyring-d'):
            def stop(pid=pid,start=stamp[19]):
                import signal
                fd=os.pidfd_open(int(pid))
                try:
                    require(file('/proc/'+pid+'/stat').rpartition(') ')[2].split()[19]==start)
                    signal.pidfd_send_signal(fd,signal.SIGTERM)
                finally: os.close(fd)
            buttons=[action('结束',pid+':'+stamp[19],stop,'请求退出 '+name+' (PID '+pid+')，未保存的数据可能丢失')]
        row(name,'PID '+pid+'  ·  '+size(int(ram)*1024)+'  ·  CPU '+cpu+'%',buttons)

def storage():
    group('挂载与可用空间')
    for path in ['/',str(H),'/mnt/WindowsC','/mnt/WindowsD']:
        if path.startswith('/mnt') and not os.path.ismount(path):
            row(path,'未挂载')
        else: disk(path)
    group('磁盘与分区')
    for line in read('lsblk','-lno','NAME,SIZE,FSTYPE,MOUNTPOINTS','-e','7').splitlines():
        parts=line.split()
        if len(parts)>1: row(parts[0],' · '.join(parts[1:]))
    group('维护')
    row('软件包缓存','保留每个包最近三个版本',[cmd('清理','永久删除旧包缓存，可能减少可回退版本','pkexec','/usr/bin/paccache','-rk3')])
    row('系统日志',read('journalctl','--disk-usage'),[jump('查看','logs')])

def packages():
    group('官方仓库 · 输入包名后查询')
    def search():
        require(re.fullmatch('[a-zA-Z0-9_.+@-]{2,72}',value),'输入至少两个包名字符')
        names=read('pacman','-Slq').splitlines()
        matches=sorted({n for n in names if value.lower() in n.lower()}, key=lambda n:(n!=value,len(n),n))
        installed=set(read('pacman','-Qq').splitlines())
        for name in matches[:30]:
            require(re.fullmatch('[a-zA-Z0-9_][a-zA-Z0-9_.+@-]*',name))
            exists=name in installed
            verb='卸载' if exists else '安装'
            row(name,'已安装' if exists else '官方仓库',[cmd(verb,verb+' '+name+('，不递归移除依赖' if exists else ' 和所需依赖'),
                'pkexec','/usr/bin/pacman','-R' if exists else '-S','--noconfirm','--',name)])
        return f'找到 {len(matches)} 项，最多显示 30 项'
    row('软件包','使用本地仓库索引，仅操作官方软件包',[action('查询','find',search)],input='例如 firefox')
    if value and key!='find': search()
    if not value:
        group('手动安装的包 · 通过上方查询框管理')
        for name in read('pacman','-Qqe').splitlines(): row(name,'手动安装',[jump('查询','find-package')],package=name)

def startup():
    group('用户自启动项 · 下次登录生效')
    for path in sorted((H/'.config/autostart').glob('*.desktop')):
        text=path.read_text()
        if not re.search(r'(?m)^Exec=',text): continue
        enabled=not re.search(r'(?im)^(Hidden=true|X-GNOME-Autostart-enabled=false)$',text)
        title=re.search(r'(?m)^Name=(.*)',text)
        buttons=[]
        if not path.is_symlink() and not any(w in path.name.lower() for w in ['polkit','keyring','fcitx','plasma']):
            def toggle(p=path,old=text,on=enabled):
                require(p.read_text()==old)
                new=re.sub(r'(?im)^(Hidden|X-GNOME-Autostart-enabled)=.*\n?', '',old)
                new=new.replace('[Desktop Entry]','[Desktop Entry]\nHidden='+str(on).lower(),1)
                require(new!=old)
                rel=p.relative_to(H/'.config')
                if (DOT/'dot_config'/rel).exists(): sync(str(rel),new)
                else: desk['atomic'](p,new.encode())
            label='停用' if enabled else '启用'
            buttons=[action(label,'toggle:'+path.name+str(enabled),toggle,label+' '+path.name+' 的 XDG 自启')]
        row(title[1] if title else path.stem,'已启用' if enabled else '已停用',buttons)
    group('niri 会话')
    for line in file(H/'.config/niri/cfg/autostart.kdl').splitlines():
        match=re.match(r'\s*spawn(?:-sh)?-at-startup\s+"([^" ]+)',line)
        if match: row(match[1],'由 niri 在会话开始时启动')
    row('后台服务','管理 systemd 自启项',[jump('服务','units')])

def sync(rel,text):
    try: desk['sync']({rel:text},rel.startswith('niri/'))
    except desk['Problem'] as exc: raise Problem(str(exc))

def tuning():
    group('窗口与动画')
    rel='niri/cfg/animation.kdl'
    old=(H/'.config'/rel).read_text()
    for kind,name in [('window-open','打开窗口'),('window-close','关闭窗口')]:
        m=re.search(r'(?m)^\s*'+kind+r'\s*\{\s*duration-ms\s+(\d+)',old)
        if m:
            def speed(m=m):
                require(value.isdigit() and 60<=int(value)<=900,'请输入 60 到 900 之间的整数')
                require((H/'.config'/rel).read_text()==old)
                sync(rel,old[:m.start(1)]+str(int(value))+old[m.end(1):])
            row(name,m[1]+' 毫秒',[action('应用',kind+m[1],speed,'修改动画时长并重载 niri')],input='60–900 毫秒')
    row('窗口规则','圆角、间距、居中与聚焦',[jump('调整','windows')])
    group('快捷键 · 只替换组合键，保留原操作')
    path=H/'.config/niri/cfg/keybinds.kdl'
    content=path.read_text()
    for m in re.finditer(r'(?m)^[ \t]*(Mod\+[\w+]+)[ \t]+[^\n{]*\{[ \t]*([\w-]+)[^\n]*',content):
        label=re.search('hotkey-overlay-title="([^"]+)"',m[0])
        def edit(m=m):
            require(re.fullmatch(r'Mod\+(?:(?:Ctrl|Shift|Alt)\+){0,3}[A-Za-z0-9_]{1,30}',value,re.I),'格式示例 Mod+Shift+F')
            require(path.read_text()==content)
            updated=content[:m.start(1)]+value+content[m.end(1):]
            sync('niri/cfg/keybinds.kdl',updated)
        row(m[1],label[1] if label else m[2],[action('改键','key:'+str(m.start())+m[1],edit,'替换 '+m[1]+' 并校验 niri 配置，冲突时拒绝保存')],input='Mod+…')

def mobile():
    group('ADB 设备')
    service('adb-autoconnect.service','无线自动连接')
    if not read('pgrep','-x','adb'):
        row('ADB 未运行','启动后刷新设备',[cmd('启动','启动当前用户的 ADB 服务','adb','start-server')])
        return
    devices=run('adb','devices','-l').splitlines()[1:]
    if not devices: row('没有连接的设备','请检查 USB 或无线连接')
    for line in devices:
        fields=line.split()
        if len(fields)<2: continue
        serial,state=fields[:2]
        model=next((v[6:] for v in fields if v.startswith('model:')),serial)
        label={'OPD2413':'一加平板 2 Pro','PLZ110':'一加 15T'}.get(model,model)
        if 'device:mondrian' in fields: label='红米 K60'
        group(label)
        row(serial,state)
        if state!='device': continue
        base=['adb','-s',serial]
        focus=read(*base,'shell','dumpsys','window','windows')
        if 'device:mondrian' in fields and 'mCurrentFocus' not in focus: continue
        battery=read(*base,'shell','dumpsys','battery')
        level=re.search(r'level: (\d+)',battery)
        row('Android '+read(*base,'shell','getprop','ro.build.version.release'),'电量 '+(level[1]+'%' if level else '未知'))
        def pull(base=base):
            require(re.fullmatch(r'[\w .()-]{1,120}',value) and value not in ('.','..'),'仅支持下载目录内的单个普通文件名')
            remote='/sdcard/Download/'+value
            target=P(tempfile.mkdtemp(prefix='nexus-adb-',dir=H/'tmp'))
            require(run(*base,'shell','test','-f',__import__('shlex').quote(remote))=='','不是普通文件')
            run(*base,'pull',remote,str(target),timeout=120)
            return '已保存至 '+str(target)
        row('接收文件','从设备 Download 复制到电脑 ~/tmp 的新目录',[action('接收','pull:'+serial,pull,'复制指定文件到本机')],input='文件名，含扩展名')
        if shutil.which('scrcpy'):
            row('投屏','仅查看，无键鼠控制',[cmd('开始','为选中设备打开只读投屏窗口','systemd-run','--user','--collect','scrcpy','-s',serial,'--no-control')])
    if not shutil.which('scrcpy'): row('投屏','本机未安装 scrcpy')

def security():
    group('本机会话')
    row(os.environ.get('USER',H.name),'权限组 · '+read('id','-Gn'))
    row('锁定桌面','需要密码才能返回',[cmd('锁屏','立即锁定当前桌面','qs','-p',str(H/'.local/opt/caelestia-niri/run'),'ipc','call','lock','lock')])
    row('密钥环','仅显示服务状态 · '+(read('systemctl','--user','is-active','gnome-keyring-daemon') or '未检测到'))
    group('防火墙与设备权限')
    def status():
        result=run('pkexec','/usr/bin/ufw','status','verbose',timeout=60)
        row('当前规则',result[:2000])
        return '已读取防火墙规则'
    row('UFW 防火墙','读取实际规则需要系统授权',[action('查看','ufw',status,'授权只读查询防火墙规则')])
    dev=P('/dev/uinput')
    if dev.exists(): row('虚拟输入设备',oct(dev.stat().st_mode & 0o777)+('  ·  所有用户均可写入' if dev.stat().st_mode&2 else ''))
    row('网络服务','检查 SSH 与蓝牙等服务',[jump('管理','units')])

def logs():
    group('本次启动 · 只显示当前用户日志')
    for unit in ['caelestia-trial','captive-portal-monitor','adb-autoconnect','wireplumber']:
        lines=read('journalctl','--user','-b','-u',unit,'-n','12','--no-pager','-o','cat')
        lines=re.sub(r'https?://\S+','[链接已隐藏]',lines)
        row(unit,lines[-1600:] or '没有可读日志')

def backups():
    group('桌面偏好 · 仅本地保存')
    rel='caelestia/desktop-preferences.json'
    current=(H/'.config'/rel).read_text()
    def save():
        STATE.mkdir(parents=True,exist_ok=True,mode=0o700)
        with (STATE/(time.strftime('%Y%m%d-%H%M%S')+'.json')).open('x') as out: out.write(current)
    row('灵动岛与暂存岛','恢复前请先保存当前偏好',[action('备份','save',save,'保存当前偏好到本机'),
        action('默认值','reset',lambda:sync(rel,json.dumps(desk['DEFAULTS'],indent=2)+'\n'),'恢复两座岛的默认偏好')])
    for path in sorted(STATE.glob('*.json'),reverse=True)[:12]:
        def restore(p=path):
            data=json.loads(p.read_text())
            desk['snapshot']('island',dict(changes=data,expected=json.loads(current)))
        row(path.stem,'本机备份',[action('恢复',path.name,restore,'覆盖当前灵动岛和暂存岛偏好')])
    row('系统快照','使用 Snapper 的 root 配置',[cmd('创建快照','为根分区创建本地快照','pkexec','/usr/bin/snapper','-c','root','create','-d','Nexus')])
    group('Chezmoi · 本地仓库')
    row('当前提交',read('git','-C',str(DOT),'log','-1','--format=%h %s'))
    for line in read('git','--no-optional-locks','-C',str(DOT),'status','--porcelain').splitlines()[:80]:
        row(line.split(maxsplit=1)[-1],line.split(maxsplit=1)[0])

def aether():
    group('Aether · 快捷操作')
    def reload_niri():
        run('niri','validate')
        run('niri','msg','action','load-config-file')
    def reload_shell():
        base=['qs','-p',str(H/'.local/opt/caelestia-niri/run'),'ipc','call','lock','isLocked']
        require(read(*base)=='false','桌面已锁定或无法确认状态')
        run('systemctl','--user','--no-block','restart','caelestia-trial.service')
    row('桌面与输入','重载前检查 niri 配置，输入法重载会中断当前输入',[
        action('重载 niri','niri',reload_niri,'校验并重载当前配置'),
        cmd('重载输入法','重载 Fcitx5，请先完成输入','fcitx5-remote','-r')])
    row('Caelestia Shell','重启后设置窗口将关闭',[action('重启','shell',reload_shell,'确认重启当前桌面外壳？')])
    row('应用可见性','管理系统菜单与启动器的隐藏项',[jump('系统菜单','visibility'),jump('启动器','apps')])
    row('键盘与外设','狼途 T87 Ultra',[jump('键盘灯效','lights'),jump('外设','hardware')])
    group('niri 配置 · 当前文件')
    for filename,title,target in [('config.kdl','主配置','backups'),('cfg/autostart.kdl','自启动','startup'),
            ('cfg/keybinds.kdl','快捷键','tuning'),('cfg/input.kdl','输入设备','input'),('cfg/display.kdl','显示','display'),
            ('cfg/layout.kdl','布局','windows'),('cfg/rules.kdl','窗口规则','windows'),('cfg/animation.kdl','动画','tuning'),
            ('cfg/colors.kdl','主题色','style'),('cfg/misc.kdl','其他设置','backups')]:
        path=H/'.config/niri'/filename
        if not path.exists(): continue
        editable=filename.startswith('cfg/') and filename!='cfg/colors.kdl'
        digest=hashlib.sha256(path.read_bytes()).hexdigest()[:16]
        save_key='edit:'+filename+digest
        def save(path=path,digest=digest,filename=filename):
            require(hashlib.sha256(path.read_bytes()).hexdigest()[:16]==digest)
            require(value.strip() and len(value)<100000,'配置不能为空或过长')
            sync('niri/'+filename,value.rstrip()+'\n')
            return '已校验并重载 niri'
        if editable: actions[save_key]=save
        def view(path=path,editable=editable,save_key=save_key):
            rows.clear()
            group(path.name)
            if editable:
                row(path.name,'修改后需通过 niri 校验',[dict(label='保存',key=save_key,prompt='替换此文件并重载 niri，配置中的命令可能会执行，请确认来源可信')],editor=path.read_text())
                return '刷新返回并放弃未保存的编辑'
            lines=path.read_text().splitlines()
            for i in range(0,len(lines),20):
                row(f'第 {i+1} 行','\n'.join(lines[i:i+20]))
            return '当前配置只读预览 · 刷新返回'
        row(title,filename,[action('编辑' if editable else '查看','view:'+filename,view),jump('设置',target)])

def visibility():
    group('系统应用菜单 · 仅改变用户级 NoDisplay')
    local=H/'.local/share/applications'
    apps={}
    for folder in [P('/usr/share/applications'),P('/var/lib/flatpak/exports/share/applications'),H/'.local/share/flatpak/exports/share/applications',local]:
        for p in folder.glob('*.desktop'): apps[p.name]=p
    for filename,path in sorted(apps.items()):
        try: text=path.read_text()
        except (OSError,UnicodeError): continue
        section=re.search(r'(?ms)^\[Desktop Entry\]\s*\n(.*?)(?=^\[|\Z)',text)
        if not section or 'Type=Application' not in section[1] or 'Hidden=true' in section[1]: continue
        title=re.search(r'(?m)^Name\[zh_CN\]=(.*)',section[1]) or re.search(r'(?m)^Name=(.*)',section[1])
        if not title: continue
        hidden=bool(re.search('(?im)^NoDisplay=true$',section[1]))
        target=local/filename
        label='显示' if hidden else '隐藏'
        def change(path=path,target=target,section=section,text=text,hidden=hidden):
            require(path.read_text()==text and not target.is_symlink())
            entry=re.sub(r'(?im)^NoDisplay=.*\n?','',section[1])
            new=text[:section.start(1)]+('' if hidden else 'NoDisplay=true\n')+entry+text[section.end(1):]
            if path==target: desk['atomic'](target,new.encode())
            else:
                with target.open('x') as out: out.write(new)
        buttons=[] if target.is_symlink() else [action(label,'menu:'+filename+str(hidden),change,label+' '+title[1]+' 的菜单入口，仅写入用户目录')]
        row(title[1],('已隐藏' if hidden else '可见')+' · '+filename,buttons)

def lights():
    import contextlib,io
    sys.path.insert(0,str(H/'.local/bin'))
    with contextlib.redirect_stdout(io.StringIO()):
        import t87light_core as core
    path=H/'.config/t87light/config.json'
    original=path.read_text()
    cfg=json.loads(original)
    effect=cfg['effect']
    version=hashlib.sha256(original.encode()).hexdigest()[:16]
    active=core.EFFECTS.get(effect)
    group('狼途 T87 Ultra · '+(active.label if active else effect))
    def update(k,v):
        def apply():
            require(path.read_text()==original)
            lock=P(os.environ['XDG_RUNTIME_DIR'])/'t87light-gui.lock'
            pid=file(lock)
            require(not(pid.isdigit() and P('/proc',pid).exists()),'请先关闭原灯效编辑器，避免覆盖配置')
            new=v() if callable(v) else v
            if k.startswith('param:'):
                cfg.setdefault('params',{}).setdefault(effect,{})[k[6:]]=new
            else: cfg[k]=new
            desk['atomic'](path,(json.dumps(cfg,indent=2,ensure_ascii=False)+'\n').encode())
            return '已保存，守护进程运行时约 1 秒生效'
        return apply
    def toggle(k,title,default=True):
        on=cfg.get(k,default)
        row(title,'已开启' if on else '已关闭',[action('关闭' if on else '开启',version+k,update(k,not on))])
    def slider(k,label,num,lo,hi,unit='',factor=1):
        def convert():
            require(value.isdigit() and lo<=int(value)<=hi,'数值超出范围')
            return int(value) if factor==1 else int(value)/factor
        row(label,'',[action('应用',version+k,update(k,convert))],slider=dict(lo=lo,hi=hi,num=round(num*factor),unit=unit,factor=factor))
    service('t87light.service','灯效守护进程')
    toggle('running','灯效推流')
    slider('brightness','亮度',cfg['brightness'],0,100,'%')
    slider('speed','速度',cfg['speed'],1,40,'×',10)
    slider('fps','帧率',cfg['fps'],15,40,' fps')
    def color():
        require(re.fullmatch('[0-9a-fA-F]{6}',value.lstrip('#')),'请填入六位十六进制颜色')
        return value.lstrip('#').lower()
    for k,title in [('color','灯光主色'),('key_color','按键响应颜色')]:
        rgb='#'+cfg.get(k,'ffffff')
        row(title,rgb,[action('应用',version+k,update(k,color))],input='#RRGGBB',swatch=rgb)
    toggle('key_react','按键响应')
    slider('key_fade','按键余辉',cfg.get('key_fade',450),50,900,' ms')
    slider('rotate_sec','自动轮换 · 0 为关闭',cfg.get('rotate_sec',0),0,1800,' 秒')
    if active and active.params:
        group(active.label+' · 专属参数')
        for d in active.params:
            num=cfg.get('params',{}).get(effect,{}).get(d['key'],d['default'])
            slider('param:'+d['key'],d['label'],num,d['lo'],d['hi'],'%')
    group('灯效库 · '+str(len(core.EFFECTS))+' 种')
    for name,cls in core.EFFECTS.items():
        row(cls.label,name,[] if name==effect else [action('切换',version+'effect:'+name,update('effect',name))],hero=name==effect)

def tailnet():
    runpy.run_path(str(CFG/'tailnet.py'))['render'](globals())

def micyou():
    runpy.run_path(str(CFG/'mic-control.py'))['render'](globals())

pages=dict(micyou=micyou,health=system_health,downloads=download_rows,controls=controls,tailnet=tailnet,aether=aether,visibility=visibility,lights=lights,home=home,display=display,hardware=hardware,links=links,units=units,tasks=tasks,
           storage=storage,packages=packages,startup=startup,tuning=tuning,
           mobile=mobile,security=security,logs=logs,backups=backups)

def main():
    global value,password,key,desk
    desk=runpy.run_path(str(CFG/'desktop-settings.py'))
    page=pages[sys.argv[1]]
    req=json.loads(sys.stdin.readline())
    key=req.get('key','')
    value=req.get('value','')
    if not key.startswith('edit:'): value=value.strip()
    password=req.get('secret','')
    if key and len(sys.argv)==2:
        worker=sp.run([sys.executable,'-B',__file__,sys.argv[1],'worker'],
                      input=json.dumps(req)+'\n',capture_output=True,text=True,start_new_session=True)
        return json.loads(worker.stdout)
    if key:
        lock=open(P(os.environ['XDG_RUNTIME_DIR'])/'caelestia-preferences.lock','a')
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: raise Problem('已有操作正在执行，请稍后再试')
    page()
    message=''
    if key:
        require(key in actions)
        message=actions[key]() or '已完成'
        if key not in ('find','ufw') and not key.startswith('view:'):
            rows.clear()
            actions.clear()
            page()
    return dict(rows=rows,message=message)

def toggle_ime():
    method=run('fcitx5-remote','--check','-n')
    rime=['busctl','--user','call','org.fcitx.Fcitx5','/rime','org.fcitx.Fcitx.Rime1']
    if method=='rime':
        current=run(*rime,'IsAsciiMode')
        require(current in ('b true','b false'))
        run(*rime,'SetAsciiMode','b','false' if current=='b true' else 'true')
    elif method=='keyboard-us':
        run('fcitx5-remote','--check','-s','rime')
        require(run('fcitx5-remote','--check','-n')=='rime')
        run(*rime,'SetAsciiMode','b','false')
    else:
        run('fcitx5-remote','--check','-t')

if __name__=='__main__':
    if sys.argv[1:]==['toggle-ime']:
        try: toggle_ime()
        except Exception: sys.exit(1)
        sys.exit(0)
    try: result=main()
    except Problem as exc: result=dict(error=str(exc))
    except sp.TimeoutExpired: result=dict(error='操作超时，请刷新核对当前状态')
    except Exception as exc: result=dict(error='无法完成操作，请刷新核对 · '+type(exc).__name__)
    print(json.dumps(result,ensure_ascii=False))
