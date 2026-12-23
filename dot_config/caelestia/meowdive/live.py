"""Explicit, temporary screen region + continuous local speech recognition."""
import ctypes as ct
from difflib import SequenceMatcher
import io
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


def respond(region, folder, provider, model, token, session, history, question):
    # A separate process owns this request and player, so cancellation also
    # discards late replies, without stopping microphone capture.
    path = Path(folder) / 'turn.png'
    image = frame(region, '1')
    image.thumbnail((1280, 960))
    image.save(path)
    prompt = json.dumps(dict(history=history, question=question,
                             style='请用适合朗读的一两句话回答，尽量在八十字以内'), ensure_ascii=False)
    try:
        if provider == 'go':
            raw, usage = b.ask_go(token or b.key(), session, prompt, path, model)
        elif provider == 'codex':
            raw, usage = b.ask_codex(prompt, path, folder)
        else:
            raise b.Problem('未知服务')
    finally:
        path.unlink(missing_ok=True)
    answer, _ = b.parse(raw, True)
    b.emit(answer=answer, question=question, usage=usage)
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
    worker = mic = previous = None
    spoken = last_partial = ''
    tail = sample = turns = changes = 0
    idle = monotonic()

    def interrupt():
        nonlocal worker, tail
        halt(worker)
        worker = None
        (Path(folder) / "turn.png").unlink(missing_ok=True)
        if spoken:
            tail = monotonic() + 3
        b.emit(status='正在听')

    try:
        mic = sp.Popen(['parec', '--raw', '--format=s16le', '--rate=16000',
                        '--channels=1', '--latency-msec=60'], stdout=sp.PIPE, stdin=sp.DEVNULL)
        b.emit(status='正在听')
        while True:
            now = monotonic()
            if not worker and (now - idle > 180 or turns >= MAX_TURNS):
                raise b.Problem('已达本次会话上限' if turns >= MAX_TURNS else '空闲已结束')
            if not worker and now > tail:
                spoken = ''
            if now >= sample:
                thumb = frame(region, '0.16').resize((32, 20)).convert('L').tobytes()
                if previous is not None and sum(abs(a-c) for a,c in zip(thumb, previous)) > 640:
                    changes += 1
                    b.emit(changes=changes)
                previous = thumb
                sample = now + 2
            inputs = [sys.stdin, mic.stdout]
            if worker:
                inputs.append(worker.stdout)
            ready = select.select(inputs, [], [], .2)[0]
            if sys.stdin in ready:
                if os.read(0, 1024).strip() != b'interrupt':
                    return
                interrupt()
                reset(rec)
                last_partial = ''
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
                    spoken = reply['answer'][:300]
                    history = (history + [[reply['question'], spoken]])[-2:]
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
                    if len(part) >= 3 and part != last_partial:
                        last_partial = part
                        if not echo(part, spoken):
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
            from desktop import route
            local = route(question, live=True)
            if local:
                b.emit(question=question, local=True, **local)
                return
            if turns >= MAX_TURNS:
                break
            turns += 1
            idle = monotonic()
            spoken = ''
            b.emit(status='思考中', turns=turns)
            worker = sp.Popen([sys.executable, '-B', __file__, 'respond'],
                              stdin=sp.PIPE, stdout=sp.PIPE)
            worker.stdin.write(json.dumps([region, folder, provider, model, token,
                                           session, history, question]).encode())
            worker.stdin.close()
    finally:
        halt(mic)
        halt(worker)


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
        if len(sys.argv) > 1:
            respond(*json.load(sys.stdin))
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
