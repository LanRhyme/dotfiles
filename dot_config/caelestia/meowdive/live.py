"""Explicit, temporary screen region + continuous local speech recognition."""
import ctypes as ct
from difflib import SequenceMatcher
import io
import time
import struct
import mmap
import re
from functools import lru_cache
import json
import os
from pathlib import Path
import select
import signal
import subprocess as sp
import sys
import tempfile
from time import monotonic
import uuid

from PIL import Image
import bridge as b

MAX_TURNS = 12


def frame(region, scale):
    name, logical, x, y, w, h = region
    def check():
        outputs = json.loads(b.run(['niri', 'msg', '-j', 'outputs'], timeout=2))
        if outputs.get(name, {}).get('logical') != logical:
            raise b.Problem('屏幕布局已改变，请重新框选')
    check()
    raw = b.run(['grim', '-s', scale, '-g', f'{x},{y} {w}x{h}', '-'], timeout=3)
    check()
    return Image.open(io.BytesIO(raw)).convert('RGB')


# One anonymous, bounded latest-frame slot shared by the sampler and readers.
# Only the sampler writes pixels. No screenshot history survives a session.
CAPACITY = 1280*960*3 + 128
HEADER = struct.Struct('<QdIIQ')
ACTIVE = 64
REFRESH = 72


def stream(fd, region):
    slot = mmap.mmap(fd, CAPACITY)
    sequence = changes = 0
    previous = None
    while True:
        request = slot[REFRESH:REFRESH+8]
        started = monotonic()
        active = bool(slot[ACTIVE])
        image = frame(region,'1' if active else '0.16')
        image.thumbnail((1280,960))
        thumb = image.resize((32,20)).convert('L').tobytes()
        if previous and sum(abs(a-b) for a,b in zip(thumb,previous))>640:
            changes += 1
        previous = thumb
        sequence += 2
        slot[:8] = struct.pack('<Q',sequence-1)
        raw = image.tobytes()
        slot[128:128+len(raw)] = raw
        # A zero timestamp marks an idle thumbnail, never send one.
        slot[:HEADER.size] = HEADER.pack(sequence,started if active else 0,*image.size,changes)
        until = started + (.65 if active else 2)
        while monotonic()<until and slot[REFRESH:REFRESH+8]==request and bool(slot[ACTIVE])==active:
            time.sleep(.04)


def latest(slot):
    after = monotonic()
    slot[REFRESH:REFRESH+8] = struct.pack('<d',after)
    while monotonic()-after < 4:
        seq,stamp,w,h,_ = HEADER.unpack_from(slot)
        if seq and not seq%2 and stamp>=after and 0<w<=1280 and 0<h<=960:
            raw = slot[128:128+w*h*3]
            if HEADER.unpack_from(slot)[0]==seq:
                return Image.frombytes('RGB',(w,h),raw)
        time.sleep(.02)
    raise b.Problem('共享画面停滞，已停止')


def respond(fd, folder, provider, model, token, session, history, question, budget):
    from pilot import turn
    path = Path(folder) / 'turn.png'
    slot = mmap.mmap(fd,CAPACITY)
    def sample(save):
        image = latest(slot)
        thumb = image.resize((64,40)).convert('L').tobytes()
        if save:
            image.thumbnail((1280,960))
            image.save(path)
        return thumb
    try:
        reply = turn(b,folder,provider,model,token,session,history,question,path,sample,budget)
    finally:
        path.unlink(missing_ok=True)
    answer = reply['answer']
    b.emit(**reply)
    wav = b.run(['espeak-ng', '-v', 'cmn', '-s', '185', '--stdout', '--stdin'],
                answer[:300].encode())
    b.run(['paplay', '--raw', '--format=s16le', '--rate=22050', '--channels=1',
           '--latency-msec=60'], wav[44:], timeout=120)


def halt(proc):
    if proc is None:
        return
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(.6)
        except sp.TimeoutExpired:
            proc.kill()
            proc.wait()
    proc.stdout.close()


@lru_cache(maxsize=8)
def sounds(text):
    phones = b.run(['espeak-ng', '-q', '-v', 'cmn', '-x', '--stdin'], text.encode())
    return re.sub('[^a-zA-Z]', '', phones.decode())


def echo(text, spoken):
    # Compare a local phonetic window, ignoring tones and ASR word boundaries.
    if not spoken:
        return False
    if len(text) < 3 or text in spoken:
        return True
    probe, ref = sounds(text), sounds(spoken)
    if not probe:
        return True
    match = SequenceMatcher(None, probe, ref, autojunk=False).find_longest_match()
    pos = max(0, match.b - match.a)
    window = ref[max(0, pos-2):pos+len(probe)+2]
    return any(SequenceMatcher(None, probe, candidate, autojunk=False).ratio() >= .62
               for candidate in (window, ref[:len(probe)]))


def live(folder, provider, model, token):
    region = b.select_region()
    name, logical, x, y, w, h = region
    b.emit(screen=name, rect=dict(x=x-logical['x'], y=y-logical['y'], w=w, h=h),
           status='载入语音')
    api, keeper, rec, feed, result, _ = b.recognizer()
    partial = api('recognizer_partial_result', ct.c_char_p, ct.c_void_p)
    reset = api('recognizer_reset', None, ct.c_void_p)
    session = uuid.uuid4().hex
    history = []
    worker = mic = watcher = None
    fd = os.memfd_create('meowdive-frame')
    os.ftruncate(fd,CAPACITY)
    slot = mmap.mmap(fd,CAPACITY)
    spoken = last_partial = ''
    tail = turns = changes = 0
    idle = monotonic()

    current = ''
    pending = ''
    def interrupt():
        nonlocal worker, tail, pending
        pending = ""
        slot[ACTIVE]=0
        if worker and worker.stdin:
            worker.stdin.close()
        halt(worker)
        worker = None
        (Path(folder) / "turn.png").unlink(missing_ok=True)
        if spoken:
            tail = monotonic() + 3
        b.emit(status='正在听', clear=True)

    def start(question):
        nonlocal current, worker, idle, spoken, last_partial
        if worker:
            interrupt()
        if not question or len(question)>512 or turns>=MAX_TURNS:
            return
        idle = monotonic()
        spoken = last_partial = ''
        current = question
        b.emit(status='正在理解', clear=True)
        slot[ACTIVE]=1
        worker = sp.Popen([sys.executable, '-B', __file__, 'respond'],
                          stdin=sp.PIPE, stdout=sp.PIPE, bufsize=0, pass_fds=(fd,))
        worker.stdin.write(json.dumps([fd,folder,provider,model,token,
                                       session,history[-3:],question,MAX_TURNS-turns]).encode()+b'\n')

    commands = b''
    try:
        watcher = sp.Popen([sys.executable,'-B',__file__,'stream'],pass_fds=(fd,),
                           stdin=sp.PIPE,stdout=sp.PIPE)
        watcher.stdin.write(json.dumps([fd,region]).encode())
        watcher.stdin.close()
        mic = sp.Popen(['parec', '--raw', '--format=s16le', '--rate=16000',
                        '--channels=1', '--latency-msec=60'], stdout=sp.PIPE, stdin=sp.DEVNULL)
        b.emit(status='正在听')
        while True:
            now = monotonic()
            if not worker and (now - idle > 180 or turns >= MAX_TURNS):
                raise b.Problem('已达本次会话上限' if turns >= MAX_TURNS else '空闲已结束')
            if not worker and now > tail:
                spoken = ''
            if watcher.poll() is not None:
                raise b.Problem('选区采样停止，请检查屏幕布局')
            count = HEADER.unpack_from(slot)[4]
            if count>changes:
                changes=count
                b.emit(changes=changes)
            inputs = [sys.stdin, mic.stdout]
            if worker:
                inputs.append(worker.stdout)
            ready = select.select(inputs, [], [], .2)[0]
            if sys.stdin in ready:
                chunk = os.read(0, 8192)
                if not chunk:
                    return
                commands += chunk
                while b'\n' in commands:
                    line,commands = commands.split(b'\n',1)
                    if line==b'interrupt':
                        interrupt()
                        reset(rec)
                        last_partial = ''
                        continue
                    cmd=json.loads(line)
                    if cmd.get('text'):
                        reset(rec)
                        start(cmd['text'].strip())
                    elif pending and worker and cmd.get('nonce')==pending:
                        pending=''
                        try:
                            worker.stdin.write(line+b'\n')
                        except BrokenPipeError:
                            interrupt()
                continue
            if worker and worker.stdout in ready:
                line = worker.stdout.readline()
                if not line:
                    code = worker.wait()
                    interrupt()
                    if code:
                        raise b.Problem('回答或朗读失败')
                else:
                    reply = json.loads(line)
                    if 'error' in reply:
                        raise b.Problem(reply['error'])
                    if 'review' in reply:
                        pending=reply['nonce']
                        b.emit(**reply)
                        continue
                    if 'progress' in reply:
                        if 'step' in reply:
                            turns+=1
                        if 'completed' in reply:
                            history.append([current,reply['completed']+' · '+reply['progress']])
                            history=history[-3:]
                        b.emit(**reply,turns=turns)
                        continue
                    spoken = reply['answer'][:300]
                    history = (history + [[reply['question'], spoken]])[-3:]
                    b.emit(**reply, status='朗读中')
            if mic.stdout not in ready:
                continue
            data = os.read(mic.stdout.fileno(), 3200)
            if not data:
                raise b.Problem('麦克风已断开')
            end = feed(rec, data, len(data))
            if end < 0:
                raise b.Problem('语音识别中断')
            if not end:
                if worker:
                    part = json.loads(partial(rec))['partial'].replace(' ', '')
                    if len(part) >= 2 and part != last_partial:
                        last_partial = part
                        if not echo(part, spoken):
                            history=(history+[[current,'用户中途改口，取消剩余动作']])[-3:]
                            interrupt()
                continue
            last_partial = ''
            question = json.loads(result(rec))['text'].replace(' ', '')
            if worker and question in ('停', '暂停', '停一下', '打断', '别说了'):
                interrupt()
                continue
            if len(question) < 2 or echo(question, spoken):
                continue
            if worker:
                interrupt()
            if len(question) > 512:
                raise b.Problem('单次语音过长，未发送')
            start(question)
    finally:
        halt(mic)
        halt(worker)
        halt(watcher)
        slot.close()
        os.close(fd)


if __name__ == '__main__':
    os.umask(0o077)
    def stop_once(*_):
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        signal.signal(signal.SIGHUP, signal.SIG_IGN)
        raise SystemExit

    signal.signal(signal.SIGTERM, stop_once)
    signal.signal(signal.SIGHUP, stop_once)
    ct.CDLL(None).prctl(1, signal.SIGTERM, 0, 0, 0)
    try:
        if sys.argv[1:]==['stream']:
            stream(*json.load(sys.stdin))
        elif len(sys.argv) > 1:
            respond(*json.loads(sys.stdin.readline()))
        else:
            settings = json.loads(sys.stdin.readline())
            with tempfile.TemporaryDirectory(dir=os.environ['XDG_RUNTIME_DIR'],
                                             prefix='meow-live-') as folder:
                live(folder, **settings)
    except b.Problem as exc:
        b.emit(error=str(exc))
    except b.error.HTTPError as exc:
        b.emit(error=f'Go 请求失败 · HTTP {exc.code}')
    except Exception as exc:
        b.emit(error='实时会话中断 · ' + type(exc).__name__)
    finally:
        b.terminate()
