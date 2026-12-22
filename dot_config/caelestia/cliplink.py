"""Local Wayland <-> two explicitly paired ADB devices. No history or offline queue."""
import asyncio as aio
import base64
import hashlib
import json
import os
import re
import time
from pathlib import Path

import workbench

HOME=Path.home()
CACHE=HOME/'.cache/caelestia/cliplink'
STATE=HOME/'.local/state/caelestia/cliplink'
STATUS=Path(os.environ['XDG_RUNTIME_DIR'])/'caelestia-cliplink.json'
REMOTE='/data/local/tmp/caelestia-clip.jar'
CA=HOME/'.local/opt/caelestia-niri'
QS=CA/'qs-0.3.2-qt6.12.1'
QUIET=aio.subprocess.DEVNULL
PIPE=aio.subprocess.PIPE
links={}
states=['等待连接','等待连接']
# Only keep digests of remote selections, never route a device event to another device.
remote={}
private=re.compile(r'-----BEGIN [A-Z ]*PRIVATE KEY|(?:sk-|tskey-|ghp_|github_pat_|AKIA)[\w-]{14,}|(?:密码|验证码|password|authorization|api[_-]?key|access[_-]?token)\s*[:=： ]\s*\S+|^\s*\d{4,8}\s*$',re.I)

def allowed(buf):
    if not 0<len(buf)<=32768 or b'\0' in buf:return False
    try: text=buf.decode()
    except UnicodeError:return False
    return bool(text.strip()) and not private.search(text)

def disabled(i):
    return STATE/('paused-'+str(i))

def preferences(req):
    if 'enabled' in req:
        i=req['index']
        if type(i)!=int or i not in (0,1) or type(req['enabled'])!=bool:
            raise ValueError('未授权的设备')
        STATE.mkdir(mode=0o700,parents=True,exist_ok=True)
        if req['enabled']:disabled(i).unlink(missing_ok=True)
        else:disabled(i).touch(mode=0o600)
    try:
        status=json.loads(STATUS.read_text()) if time.time()-STATUS.stat().st_mtime<10 else []
    except (OSError,ValueError):status=[]
    return {'peers':[dict(enabled=not disabled(i).exists(),state='已暂停' if disabled(i).exists()
                else status[i] if len(status)==2 else '服务未运行') for i in range(2)]}

async def command(*args,data=None,timeout=6,env=None):
    p=await aio.create_subprocess_exec(*args,stdin=PIPE if data else QUIET,stdout=QUIET if data else PIPE,stderr=QUIET,env=env)
    try:
        out,_=await aio.wait_for(p.communicate(data),timeout)
        return (out or b"").strip() if p.returncode==0 else None
    finally:
        if p.returncode is None:p.kill();await p.wait()

async def unlocked():
    env=dict(os.environ,QML_IMPORT_PATH=f'{CA}/qml:{QS}/lib/qt6/qml',LD_LIBRARY_PATH=str(CA/'lib'),CAELESTIA_LIB_DIR=str(CA/'lib/caelestia'))
    try:
        result=await command(str(QS/'bin/qs'),'-p',str(CA/'run'),'ipc','call','lock','isLocked',env=env,timeout=2)
        return result==b'false'
    except (OSError,TimeoutError):return False

async def desktop():
    while True:
        while not links: await aio.sleep(.25)
        watcher=aio.create_task(watch())
        try:
            while links:
                if watcher.done(): await watcher
                await aio.sleep(.35)
        finally:
            watcher.cancel()
            await aio.gather(watcher,return_exceptions=True)

async def watch():
    p=await aio.create_subprocess_exec(str(CACHE/'clip-watch'),stdout=PIPE,stderr=QUIET)
    try:
        while True:
            line=await p.stdout.readline()
            if not line:raise RuntimeError('Wayland offline')
            data=await p.stdout.readexactly(int(line))
            targets=list(links.items())
            if not targets or not allowed(data):continue
            digest=hashlib.sha256(data).digest()
            if digest in remote or not await unlocked():continue
            for i,proc in targets:
                if proc is links.get(i) and not disabled(i).exists() and proc.returncode is None:
                    try:proc.stdin.write(b'SET '+base64.b64encode(data)+b'\n')
                    except (BrokenPipeError,ConnectionError):pass
    finally:
        if p.returncode is None:p.terminate()
        await p.wait()

async def incoming(i,p,data):
    if not allowed(data) or disabled(i).exists() or not await unlocked():return
    if links.get(i) is not p or disabled(i).exists():return
    remote[hashlib.sha256(data).digest()]=time.monotonic()
    if len(remote)>64:remote.pop(next(iter(remote)))
    # The data goes through stdin only, never through argv, logs or files.
    await command('wl-copy','--type','text/plain;charset=utf-8',data=data,timeout=3)

async def heartbeat(p):
    while p.returncode is None:
        await aio.sleep(3)
        p.stdin.write(b'PING\n')
        await p.stdin.drain()

async def connect(i,s):
    model,_,usb,_=workbench.DEVICES[i]
    adb=('adb','-s',s)
    check=await command(*adb,'shell','getprop ro.serialno; getprop ro.product.model; id -u')
    if not check or check.splitlines()[:2]!=[usb.encode(),model.encode()]:
        raise ValueError('identity')
    uid=check.splitlines()[2]
    if uid not in (b'2000',b'0'):raise ValueError('uid')
    jar=CACHE/'ClipLink.jar'
    digest=hashlib.sha256(jar.read_bytes()).hexdigest().encode()
    async def valid():
        r=await command(*adb,'shell','sha256sum '+REMOTE)
        return bool(r and r.split()[0]==digest)
    if not await valid():
        if await command(*adb,'push',str(jar),REMOTE,timeout=15) is None or not await valid():
            raise IOError('jar')
    if await command(*adb,'shell','chmod 444 '+REMOTE) is None:raise IOError('mode')
    if disabled(i).exists():return
    launch='CLASSPATH='+REMOTE+' app_process / ClipLink'
    if uid==b'0':launch='su 2000 -c "'+launch+'"'
    p=await aio.create_subprocess_exec(*adb,'shell','-T',launch,stdin=PIPE,stdout=PIPE,stderr=QUIET)
    beat=aio.create_task(heartbeat(p))
    try:
        while True:
            line=await aio.wait_for(p.stdout.readline(),11)
            if not line:raise IOError('disconnected')
            if disabled(i).exists():break
            if line==b'OPEN\n':
                states[i]='同步中 · '+('USB' if s==usb else '远程')
                links[i]=p
            elif line==b'LOCKED\n':
                states[i]='设备锁屏'
                links.pop(i,None)
            elif line.startswith(b'TEXT ') and links.get(i) is p:
                await incoming(i,p,base64.b64decode(line[5:].strip(),validate=True))
    finally:
        links.pop(i,None)
        beat.cancel()
        await aio.gather(beat,return_exceptions=True)
        p.stdin.close()
        try:await aio.wait_for(p.wait(),1)
        except TimeoutError:p.kill();await p.wait()

async def peer(i):
    model,_,usb,network=workbench.DEVICES[i]
    while True:
        if disabled(i).exists():
            states[i]='已暂停'
            await aio.sleep(1)
            continue
        rows=await aio.to_thread(workbench.inventory)
        serial=next((s for s in (usb,network) if rows.get(s,[''])[0]=='device' and 'model:'+model in rows[s]),None)
        if not serial:
            states[i]='等待连接'
            await aio.sleep(4)
            continue
        states[i]='连接中'
        try:await connect(i,serial)
        except (OSError,TimeoutError,ValueError,IndexError):
            states[i]='正在重连'
            await aio.sleep(5)

async def report():
    while True:
        tmp=STATUS.with_suffix('.tmp')
        tmp.write_text(json.dumps(states))
        tmp.replace(STATUS)
        await aio.sleep(2)

async def main():
    await aio.gather(desktop(),peer(0),peer(1),report())

if __name__=='__main__':
    os.umask(0o077)
    aio.run(main())
