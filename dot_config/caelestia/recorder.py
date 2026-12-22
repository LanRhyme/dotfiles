"""Niri recorder for Caelestia. Only the transient unit owns the encoder."""
import datetime,json,os,re,signal,subprocess as sp,sys,time
from pathlib import Path
UNIT='caelestia-recorder.service'
STATE=Path(os.environ['XDG_RUNTIME_DIR'])/'caelestia-recorder.json'
GSR='/usr/bin/gpu-screen-recorder'
os.umask(0o077)

def call(*args):
    return sp.check_output(args,text=True,stderr=sp.DEVNULL,timeout=10).strip()

def notify(title,body):
    try:sp.run(['notify-send','-a','Caelestia','-i','media-record','-t','3600',title,body],timeout=4,check=False)
    except (OSError,sp.TimeoutExpired):pass

def folder():
    path=Path(call('xdg-user-dir','VIDEOS'))
    if not path.is_absolute():raise ValueError()
    return path/'录屏'

def state(phase,elapsed=0):
    tmp=STATE.with_suffix('.tmp')
    tmp.write_text(json.dumps(dict(phase=phase,elapsed=int(elapsed),pid=os.getpid())))
    tmp.replace(STATE)

def watch():
    path=str(folder())
    last=None
    while True:
        try:
            data=json.loads(STATE.read_text())
            os.kill(data['pid'],0)
        except (OSError,ValueError,KeyError):
            data={'phase':'idle','elapsed':0}
        if data!=last:
            print(json.dumps(dict(data,folder=path)),flush=True)
            last=data
        time.sleep(.35 if data['phase']!='idle' else 1)

def geometry():
    sel=sp.run(['slurp','-f','%x %y %w %h'],text=True,capture_output=True)
    if sel.returncode:return None
    x,y,w,h=map(int,sel.stdout.split())
    if min(w,h)<4:return None
    return f'{w//2*2}x{h//2*2}+{x}+{y}'

def build(mode,source,audio,path):
    args=[GSR,'-w']
    if mode=='area':args+=['region','-region',source]
    else:args+=[source]
    args+=['-c','mp4','-k','h264','-f','60','-q','very_high','-cursor','yes']
    if audio!='mute':
        args+=['-a',{'system':'default_output','mic':'default_input','both':'default_output|default_input'}[audio],'-ac','aac']
    return args+['-o',str(path)]

def record(mode,audio):
    events=[]
    def enqueue(sig,frame):events.append(sig)
    for sig in (signal.SIGTERM,signal.SIGINT,signal.SIGUSR2):signal.signal(sig,enqueue)
    child=None
    tmp=None
    try:
        state('preparing')
        dest=folder()
        dest.mkdir(mode=0o700,parents=True,exist_ok=True)
        time.sleep(.65)
        if mode=='area':
            source=geometry()
            if not source:return
            time.sleep(.18)
        else:
            output=json.loads(call('niri','msg','-j','focused-output'))
            source=output['name']
            if not re.fullmatch(r'[A-Za-z0-9_.-]+',source):raise ValueError()
        if events:return
        stamp=datetime.datetime.now().strftime('%Y%m%d_%H-%M-%S_%f')
        final=dest/f'recording_{stamp}.mp4'
        tmp=dest/f'.pending_{stamp}.mp4'
        child=sp.Popen(build(mode,source,audio,tmp),stdin=sp.DEVNULL,stdout=sp.DEVNULL)
        elapsed=0
        last=time.monotonic()
        paused=False
        stopping=False
        prev=None
        while child.poll() is None:
            now=time.monotonic()
            if not paused:elapsed+=now-last
            last=now
            if events:
                sig=events.pop(0)
                if sig==signal.SIGUSR2:
                    child.send_signal(signal.SIGUSR2)
                    paused=not paused
                else:
                    stopping=True
                    state('saving',elapsed)
                    child.send_signal(signal.SIGINT)
                    child.wait(timeout=40)
                    break
            current=('paused' if paused else 'recording',int(elapsed))
            if prev!=current:state(*current);prev=current
            time.sleep(.1)
        state('saving',elapsed)
        info=json.loads(call('ffprobe','-v','error','-show_entries','stream=codec_type:format=duration','-of','json',str(tmp)))
        streams={s['codec_type'] for s in info['streams']}
        if 'video' not in streams or float(info['format']['duration'])<=0:raise ValueError()
        tmp.rename(final)
        title='录屏已保存' if stopping else '录屏提前结束，已保留视频'
        if audio!='mute' and 'audio' not in streams:title='已保存视频，但没有音轨'
        notify(title,str(final))
    except Exception:
        notify('录屏失败','请检查编码器、音频设备及磁盘空间，非空临时文件保留在录屏目录')
        raise
    finally:
        if child is not None and child.poll() is None:
            child.terminate()
            try:child.wait(timeout=4)
            except sp.TimeoutExpired:child.kill();child.wait()
        if tmp and tmp.exists() and tmp.stat().st_size==0:tmp.unlink()
        STATE.unlink(missing_ok=True)

def recording_action(action, name):
    # Treat the model path as a file, never as shell syntax or a pre-escaped URL.
    path=Path(name)
    if (not path.is_absolute() or not path.match('recording_*.mp4')
            or path.is_symlink() or not path.is_file()
            or path.parent.resolve()!=folder().resolve()):
        raise ValueError('录屏文件不存在或不在录屏目录内')
    uri=path.as_uri()
    if action=='copy-file':
        sp.run(['wl-copy','--type','text/uri-list'],input=(uri+'\r\n').encode('ascii'),
               stdout=sp.DEVNULL,stderr=sp.DEVNULL,timeout=5,check=True)
        return
    try:
        call('busctl','--user','--timeout=4s','call','org.freedesktop.FileManager1',
             '/org/freedesktop/FileManager1','org.freedesktop.FileManager1',
             'ShowItems','ass','1',uri,'')
    except (OSError,sp.SubprocessError):
        sp.run(['xdg-open',str(path.parent)],stdout=sp.DEVNULL,stderr=sp.DEVNULL,
               timeout=8,check=True)

def main(args):
    if len(args)==2 and args[0] in ('copy-file','reveal'):
        try:
            return recording_action(*args)
        except (OSError,ValueError,sp.SubprocessError):
            title='复制录屏失败' if args[0]=='copy-file' else '无法打开录屏目录'
            notify(title,'请确认文件仍在录屏目录中，或稍后重试')
            raise SystemExit(1)
    if args==['watch']:return watch()
    if args in (['stop'],['pause']):
        sig='SIGUSR2' if args==['pause'] else 'SIGINT'
        return call('systemctl','--user','kill','--kill-whom=main','--signal='+sig,UNIT)
    if len(args)!=3 or args[1] not in ('area','screen') or args[2] not in ('system','mic','both','mute'):
        raise ValueError()
    if args[0]=='worker':return record(*args[1:])
    if args[0]!='start':raise ValueError()
    call('systemd-run','--user','--quiet','--collect','--unit='+UNIT,'--service-type=exec',
         '--property=KillMode=mixed','--property=TimeoutStopSec=50s','--property=PartOf=graphical-session.target',
         sys.executable,'-B',str(Path(__file__).resolve()),'worker',*args[1:])

if __name__=='__main__':
    try:main(sys.argv[1:])
    except Exception:
        if sys.argv[1:2]!=['worker']:notify('无法操作录屏','请检查录屏是否已经启动或结束')
        sys.exit(1)
