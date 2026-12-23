"""MicYou service and local Caelestia controls. Only physical OPD2413 may use USB."""
import os, sys, signal, subprocess as sp, json, re, time, ipaddress
from pathlib import Path
H=Path.home()
CLI=H/'.local/bin/micyou-cli'
UNIT='micyou.service'
USB='c84b9192'
PHONE='100.86.48.103'
RUNTIME=Path(os.environ.get('XDG_RUNTIME_DIR','/run/user/'+str(os.getuid())))
OVERRIDE=RUNTIME/'caelestia-mic-phone'
OWNED=RUNTIME/'caelestia-mic-reverse'
ADDRESS=RUNTIME/'caelestia-mic-address'
PORT='tcp:8554'
def call(*args,timeout=5):
    return sp.run(args,check=True,text=True,stdout=sp.PIPE,stderr=sp.DEVNULL,timeout=timeout).stdout.strip()
def read(*args):
    try: return call(*args)
    except (OSError,sp.SubprocessError): return ''
def data(path):
    try: return json.loads(path.read_text())
    except (OSError,ValueError): return {}
def info():
    try: return json.loads(read('tailscale','status','--json') or '{}')
    except ValueError: return {}
def local_ip(status):
    for ip in status.get('TailscaleIPs') or []:
        if ipaddress.ip_address(ip) in ipaddress.ip_network('100.64.0.0/10'):return ip
    return ''
def usb_present():
    listing=call('adb','devices','-l')
    for line in listing.splitlines():
        fields=line.split()
        if fields[:2]==[USB,'device'] and 'model:OPD2413' in fields and any(f.startswith('usb:') for f in fields):
            return True
    return False
def adb(*args):
    return call('adb','-s',USB,'reverse',*args)
def cleanup():
    ADDRESS.unlink(missing_ok=True)
    if OWNED.exists():
        try:
            if usb_present() and any(l.split()[-2:]==[PORT,PORT] for l in adb('--list').splitlines()):
                adb('--remove',PORT)
        except (OSError,sp.SubprocessError):
            print('USB transport unavailable during cleanup',file=sys.stderr)
        finally:
            OWNED.unlink(missing_ok=True)

def stop_child(child, sig):
    if child is None or child.poll() is not None:return
    child.send_signal(sig)
    try: child.wait(timeout=4)
    except sp.TimeoutExpired:
        child.kill()
        child.wait()

def serve():
    if not CLI.is_file():return 78
    while True:
        audio=watch=None
        try:
            present=usb_present()
            if not present:OVERRIDE.unlink(missing_ok=True)
            wired=present and not OVERRIDE.exists()
            if wired:
                # Refuse to replace a mapping created by a different tool.
                try:
                    adb('--no-rebind',PORT,PORT)
                    OWNED.touch()
                except sp.SubprocessError:
                    print('USB reverse unavailable, keeping wireless fallback',file=sys.stderr)
                    wired=False
            addr='127.0.0.1' if wired else local_ip(info())
            if not addr:return 1
            # Use TCP over an explicit reverse. CLI auto-USB can select a remote device.
            audio=sp.Popen([CLI,'serve','--mode','wifi','--port','8554','--bind',addr])
            ADDRESS.write_text(addr)
            event='disconnect' if present else 'device'
            watch=sp.Popen(['adb','-s',USB,'wait-for-usb-'+event],stdout=sp.DEVNULL)
            pid,status=os.wait()
            ended=audio if pid==audio.pid else watch
            ended.returncode=os.waitstatus_to_exitcode(status)
            if ended is audio:return 1
            if ended.returncode: return 1
            if present:OVERRIDE.unlink(missing_ok=True)
            # RNDIS setup can briefly re-enumerate the tablet.
            time.sleep(.8)
        finally:
            stop_child(watch,signal.SIGTERM)
            stop_child(audio,signal.SIGINT)
            cleanup()

def probe():
    ok=True
    try: call('tailscale','debug','restun')
    except (OSError,sp.SubprocessError):ok=False
    p=sp.run(['tailscale','ping','--c=5','--timeout=2s',PHONE],text=True,capture_output=True,timeout=15)
    hits=re.findall(r'via (.+?) in ([\d.]+(?:ms|µs|s))',p.stdout)
    if not hits:return '手机未响应，请检查 FlClash 组网状态'
    route,delay=hits[-1]
    kind='中继' if re.search('DERP|relay',route,re.I) else '直连'
    return ('' if ok else '未刷新地址 · ')+f'{kind} · 最近往返 {delay} · {len(hits)} 次响应'
def render(ctx):
    row,group,action,jump,require=[ctx[k] for k in ('row','group','action','jump','require')]
    def service(*args):return call('systemctl','--user',*args,timeout=18)
    status=info()
    addr=local_ip(status)
    forced=OVERRIDE.exists()
    active=read('systemctl','--user','is-active',UNIT)=='active'
    enabled=read('systemctl','--user','is-enabled',UNIT)=='enabled'
    lock=data(H/'.local/share/micyou/mode.lock')
    gui=str(lock.get('mode','')).lower()=='gui' and Path('/proc/'+str(lock.get('pid',0))).exists()
    try: bound=ADDRESS.read_text().strip()
    except OSError: bound=''
    wired=bound=='127.0.0.1'
    sockets=read('ss','-Hlntp','sport = :8554')
    ready=active and bound and (bound+':8554') in sockets and 'micyou' in sockets
    peer=next((p for p in (status.get('Peer') or {}).values() if PHONE in (p.get('TailscaleIPs') or [])),{})
    def start(phone=None):
        require(not gui,'请先退出图形版')
        if phone is True:
            require(addr,'请先连接 Tailscale')
            OVERRIDE.touch()
        elif phone is False:
            OVERRIDE.unlink(missing_ok=True)
        service('restart',UNIT)
        for i in range(30):
            time.sleep(.2)
            check=read('ss','-Hlntp','sport = :8554')
            if 'micyou-cli' not in check:continue
            if '127.0.0.1:8554' in check:return '平板 USB 接收已就绪'
            if addr and addr+':8554' in check:return '当前使用手机组网，等待平板 USB 可用'
        require(False,'启动未成功，请检查设备、端口与服务日志')
    def stop():
        service('stop',UNIT)
        OVERRIDE.unlink(missing_ok=True)
        return '已停止接收'
    def toggle():
        service('disable' if enabled else 'enable',UNIT)
        return '已更新登录自启'
    controls=[]
    if not gui:
        controls=[action('停止','mic-stop',stop,'停止接收手机音频？') if active else action('启动','mic-start',lambda:start(False))]
        if active:controls.append(action('重连','mic-restart',start,'重启音频服务？当前音频会短暂中断'))
    controls.append(action('取消自启' if enabled else '登录自启','mic-auto-'+str(enabled),toggle))
    connected=ready and 'micyou' in read('ss','-Hntp','state','established','sport = :8554')
    label='图形版占用中' if gui else '控制通道已连接' if connected else ('等待平板' if wired else '等待手机') if ready else '正在启动' if active else '已停止'
    row('MicYou  ·  '+label,('平板 USB' if wired else '手机 Tailscale')+('   ·   登录自启' if enabled else '   ·   手动启动'),controls,symbol='mic',hero=True)
    group('连接')
    path='未在线' if not peer.get('Online') else '直连' if peer.get('CurAddr') else '中继 · '+peer['Relay'].upper() if peer.get('Active') and peer.get('Relay') else '在线，路径待检测'
    row('一加平板 2 Pro   ·   '+('USB 已连接' if ready and wired else '手动暂停' if forced else '插线优先'),
        '平板选 USB 模式 · TCP · 8554，拔线后自动恢复手机组网',
        [action('恢复优先','mic-auto-usb',lambda:start(False),'恢复平板优先并重启接收？')] if forced and not gui else [],symbol='usb')
    row('一加 15T   ·   '+path,'手机用蜂窝数据，保持 FlClash 运行',
        [action('尝试直连','mic-ping',probe),jump('组网','tailnet')],symbol='hub')
    row('Tailscale   ·   '+(addr+':8554' if addr else '未连接'),'手机选择 Wi-Fi 模式，手动填写地址和端口',
        [action('临时用手机','mic-wireless',lambda:start(True),'本次插线期间改用手机？当前音频会短暂中断')] if wired and not gui else [],symbol='wifi')
    group('声音处理')
    cfg=data(H/'.config/micyou/settings.json')
    def change(k,v):
        require(not gui,'请先退出图形版')
        if k=='gain':
            v=ctx['value']
            require(re.fullmatch(r'-?\d{1,2}',v) and -50<=int(v)<=50,'增益超出范围')
        call(CLI,'settings','set',k,v)
        if active:start()
        return '设置已更新'
    prompt='应用并重启接收？当前音频会短暂中断' if active else ''
    ns=cfg.get('nsEnabled',False)
    row('降噪   ·   '+('已开启' if ns else '已关闭'),str(cfg.get('nsType','默认')),
        [action('关闭' if ns else '开启','mic-ns-'+str(ns),lambda:change('nsEnabled','false' if ns else 'true'),prompt)],symbol='noise_control_off')
    row('麦克风增益','',[action('应用','mic-gain',lambda:change('gain',''),prompt)],
        slider=dict(lo=-50,hi=50,num=round(cfg.get('gain',0)),unit=' dB',factor=1))
    if sys.argv[2:]==['capsule']:
        row('快捷控制',mic=dict(active=active,gui=gui,label=label,usb=bool(ready and wired),
            phone=bool(ready and not wired),forced=forced,tailnet=bool(addr),
            gain=round(cfg.get('gain',0)),ns=ns,algorithm=str(cfg.get('nsType') or '默认')))
        return
    row('虚拟麦克风','PipeWire · '+('已就绪' if 'virtual sink: true' in read(CLI,'mics') else '未就绪'),[jump('音频','audio')],symbol='settings_voice')
if __name__=='__main__':
    if sys.argv[1:]==['serve']:
        try: sys.exit(serve())
        except KeyboardInterrupt: sys.exit(0)
    if sys.argv[1:]==['cleanup']:cleanup()
