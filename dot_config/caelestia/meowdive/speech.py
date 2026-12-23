"""Vinput's raw pipe only. Do not inject text into the focused application."""
import ctypes as ct
import json
import os
import select
import subprocess as sp
from time import monotonic

RATE = 16000
FRAME = 1024  # 512 mono s16le samples, 32 ms
MIC = ['parec','--raw','--format=s16le','--rate=16000','--channels=1','--latency-msec=40']


class SpeechError(Exception):
    pass


def check():
    def query(*args):
        return json.loads(sp.check_output(['vinput','-j',*args],stderr=sp.STDOUT,timeout=2))
    try:
        provider=query('config','get','/asr/active_provider')['value']
        status=query('daemon','status')
    except (KeyError,ValueError,OSError,sp.SubprocessError):
        raise SpeechError('无法连接 Vinput，未执行') from None
    if provider!='provider.doubaoime.streaming':
        raise SpeechError('Vinput 当前未选豆包，未发送语音')
    if not status.get('running') or status.get('status')!='idle':
        raise SpeechError('Vinput 忙碌或未运行，未抢占输入法')


class Pipe:
    """One spoken turn. Partial hypotheses are never actionable."""
    def __init__(self):
        self.pending=bytearray(5760)  # 180 ms of digital silence before speech
        self.onset=self.pending.copy()
        self.open()

    def open(self):
        check()
        self.retryable=False
        self.line=b''
        self.words=[]
        self.partial=''
        self.deadline=0
        self.done=False
        self.proc=sp.Popen(['vinput','daemon','pipe','--scene','__raw__'],
                           stdin=sp.PIPE,stdout=sp.PIPE,stderr=sp.DEVNULL,bufsize=0)
        os.set_blocking(self.proc.stdin.fileno(),False)
        os.set_blocking(self.proc.stdout.fileno(),False)

    def send(self,data):
        if self.deadline:
            raise SpeechError('语音会话已经结束')
        if self.onset is not None:
            if len(self.onset)+len(data)<=RATE*2*3:
                self.onset.extend(data)
            else:
                self.onset=None
        self.pending.extend(data)
        self.pump()

    def end(self):
        self.deadline=monotonic()+12
        self.pump()

    def pump(self):
        try:
            self._pump()
        except SpeechError:
            # Replay a short onset once if the provider failed before the
            # first hypothesis. Never replay a partial or a finished turn.
            if not self.retryable or self.onset is None or self.deadline or self.partial or self.words:
                raise
            self.close()
            self.pending,self.onset=self.onset,None
            select.select([],[],[],.15)
            self.open()
            self._pump()

    def _pump(self):
        if self.done:
            return
        if self.deadline and monotonic()>self.deadline:
            raise SpeechError('豆包转写超时，本次未执行')
        if len(self.pending)>RATE*6:
            raise SpeechError('语音流阻塞，本次未执行')
        try:
            while True:
                data=self.proc.stdout.read(65536)
                if data is None:
                    break
                if not data:
                    self.done=True
                    if not self.deadline or self.proc.wait(timeout=1)!=0:
                        raise SpeechError('豆包连接中断，本次未执行')
                    break
                self.line+=data
                while b'\n' in self.line:
                    line,self.line=self.line.split(b'\n',1)
                    if not line.strip():
                        continue
                    event=json.loads(line)
                    if event.get('ime'):
                        self.onset=None
                        raise SpeechError('Vinput 未处于独立转写模式')
                    if event.get('status')=='error' or event.get('type')=='error':
                        self.retryable=True
                        raise SpeechError('Vinput 豆包识别失败，本次未执行')
                    text=event.get('text','').strip()
                    if event['type']=='partial':
                        self.onset=None
                        self.partial=text
                    elif event['type']=='committed' and text:
                        self.words.append(text)
            if self.pending:
                n=self.proc.stdin.write(self.pending)
                if n:
                    del self.pending[:n]
            if self.deadline and not self.pending and not self.proc.stdin.closed:
                self.proc.stdin.close()
        except (KeyError,ValueError,OSError,sp.SubprocessError) as exc:
            raise SpeechError('豆包语音流异常，本次未执行') from exc

    def result(self):
        if not self.done or len(self.words)!=1 or self.line.strip():
            raise SpeechError('未收到完整的豆包转写，本次未执行')
        return self.words[0]

    def finish(self):
        self.end()
        while not self.done:
            select.select([self.proc.stdout],[],[],.025)
            self.pump()
        return self.result()

    def close(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(.4)
            except sp.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        self.proc.stdin.close()
        self.proc.stdout.close()


# Layout of sherpa-onnx 2.0.3's Silero/TenVad and VadModelConfig.
class _Model(ct.Structure):
    _fields_=[('path',ct.c_char_p),('threshold',ct.c_float),('silence',ct.c_float),
              ('speech',ct.c_float),('window',ct.c_int32),('limit',ct.c_float)]


class _Vad(ct.Structure):
    _fields_=[('silero',_Model),('rate',ct.c_int32),('threads',ct.c_int32),
              ('provider',ct.c_char_p),('debug',ct.c_int32),('ten',_Model)]


class Detector:
    """Gate the continuous mic locally. Keep onset audio while waiting for speech."""
    def __init__(self):
        self.lib=ct.CDLL('/usr/lib/vinput/libsherpa-onnx-c-api.so')
        ptr=ct.c_void_p
        def api(name,result,*args):
            fn=getattr(self.lib,'SherpaOnnx'+name)
            fn.restype,fn.argtypes=result,args
            return fn
        if api('GetVersionStr',ct.c_char_p)()!=b'2.0.3':
            raise SpeechError('Vinput 语音库版本已变，需检查本地断句接口')
        model=_Model(b'/usr/share/vinput/vad/silero_vad.onnx',.42,1.40,.13,512,55.)
        cfg=_Vad(model,RATE,1,b'cpu',0,_Model())
        self.accept=api('VoiceActivityDetectorAcceptWaveform',None,ptr,ct.POINTER(ct.c_float),ct.c_int32)
        self.active=api('VoiceActivityDetectorDetected',ct.c_int32,ptr)
        self.empty=api('VoiceActivityDetectorEmpty',ct.c_int32,ptr)
        self.pop=api('VoiceActivityDetectorPop',None,ptr)
        self.destroy=api('DestroyVoiceActivityDetector',None,ptr)
        self.clear=api('VoiceActivityDetectorReset',None,ptr)
        self.handle=api('CreateVoiceActivityDetector',ptr,ct.POINTER(_Vad),ct.c_float)(ct.byref(cfg),65)
        if not self.handle:
            raise SpeechError('无法启动语音断句')
        self.reset()

    def reset(self):
        self.clear(self.handle)
        self.audio=bytearray()
        self.before=bytearray()
        self.speaking=False

    def feed(self,data):
        self.audio.extend(data)
        while len(self.audio)>=FRAME:
            packet=bytes(self.audio[:FRAME])
            del self.audio[:FRAME]
            values=(ct.c_float*512)(*(x/32768.0 for x in memoryview(packet).cast('h')))
            self.accept(self.handle,values,512)
            if self.speaking:
                yield packet
            else:
                self.before.extend(packet)
                del self.before[:-16*FRAME]
                if self.active(self.handle):
                    self.speaking=True
                    yield bytes(self.before)
                    self.before.clear()
            if not self.empty(self.handle):
                self.pop(self.handle)
                if self.speaking:
                    self.speaking=False
                    yield None

    def close(self):
        self.destroy(self.handle)


class Conversation:
    def __init__(self):
        self.vad=Detector()
        self.pipe=None
        self.started=0
        self.queued=bytearray()

    def reset(self):
        if self.pipe:
            self.pipe.close()
            self.pipe=None
        self.queued.clear()
        self.vad.reset()

    def update(self,data):
        if self.pipe and self.pipe.deadline:
            self.queued.extend(data)
            self.pipe.pump()
            if self.pipe.done:
                text=self.pipe.result()
                self.pipe.close()
                self.pipe=None
                return '',text
            return '',''
        if self.queued:
            data=bytes(self.queued)+data
            self.queued.clear()
        for packet in self.vad.feed(data):
            if packet is None:
                if self.pipe:
                    self.pipe.end()
                    break
                continue
            if not self.pipe:
                self.pipe=Pipe()
                self.started=monotonic()
            if monotonic()-self.started>54:
                raise SpeechError('连续说话过长，未执行')
            self.pipe.send(packet)
        return self.pipe.partial if self.pipe else '', ''

    def close(self):
        self.reset()
        self.vad.close()
