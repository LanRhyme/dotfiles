"""Read-only, per-fd Linux hotkey. Kernel filters all keys except KEY_RIGHTCTRL."""
import ctypes as ct
import fcntl, os, select, selectors, struct, time, signal
from pathlib import Path

CTRL=97
EVENT=struct.Struct('@llHHi')
EVIOCSMASK=0x40104593
EVIOCSCLOCKID=0x400445a0
EVIOCGKEY=0x80604518  # KEY_CNT / 8 = 96 bytes

class DoubleTap:
    def __init__(self):
        self.down=self.first=None
    def event(self, value, now):
        if value==1:
            self.down=now
        elif value==0:
            start,self.down=self.down,None
            if start is None or not .008<=now-start<=.30:
                self.first=None
            elif self.first is not None and .02<=start-self.first<=.42:
                self.first=None
                return True
            else:
                self.first=now
        else:
            self.down=self.first=None
        return False

def mask(fd,kind,bits):
    buf=ct.create_string_buffer(bits.to_bytes(96,'little'),96)
    fcntl.ioctl(fd,EVIOCSMASK,struct.pack('IIQ',kind,96,ct.addressof(buf)))

def open_ctrl(path):
    fd=os.open(path,os.O_RDONLY|os.O_NONBLOCK|os.O_CLOEXEC)
    try:
        mask(fd,0,1<<1) # EV_KEY only, no scan codes
        mask(fd,1,1<<CTRL)
        fcntl.ioctl(fd,EVIOCSCLOCKID,struct.pack('i',time.CLOCK_MONOTONIC))
        return fd
    except BaseException:
        os.close(fd)
        raise

def only_ctrl(fd):
    # During a tap, check only whether another key is held.
    return fcntl.ioctl(fd,EVIOCGKEY,bytes(96))==(1<<CTRL).to_bytes(96,'little')

def keyboards():
    for node in Path('/sys/class/input').glob('event*'):
        try:
            device=(node/'device').resolve()
            if 'virtual' in device.parts: continue
            caps=int(''.join((device/'capabilities/key').read_text().split()),16)
            if all(caps & (1<<k) for k in (CTRL,28,30,57)):
                yield Path('/dev/input')/node.name
        except (OSError, ValueError): pass

def main():
    libc=ct.CDLL(None)
    libc.prctl(1,signal.SIGTERM,0,0,0)
    poll=selectors.DefaultSelector()
    watch=libc.inotify_init1(os.O_NONBLOCK|os.O_CLOEXEC)
    if watch<0 or libc.inotify_add_watch(watch,b'/dev/input',0x304)<0: return
    poll.register(watch,selectors.EVENT_READ)
    devices={}
    def remove(path):
        fd=devices.pop(path)
        poll.unregister(fd)
        os.close(fd)
    def refresh():
        paths=set(keyboards())
        for path in devices.keys()-paths: remove(path)
        for path in paths-devices.keys():
            try: fd=open_ctrl(path)
            except OSError: continue
            devices[path]=fd
            poll.register(fd,selectors.EVENT_READ,(path,DoubleTap()))
    refresh()
    print('ready' if devices else 'unavailable',flush=True)
    while True:
        for entry,_ in poll.select():
            if entry.fd==watch:
                os.read(watch,65536)
                refresh()
                continue
            path,tap=entry.data
            if devices.get(path)!=entry.fd: continue
            try:
                for sec,usec,kind,code,value in EVENT.iter_unpack(os.read(entry.fd,EVENT.size*32)):
                    if kind==0 and code==3: tap.down=tap.first=None
                    if kind==1 and code==CTRL and tap.event(value,sec+usec/1e6):
                        print('toggle',flush=True)
                while tap.down is not None and time.monotonic()-tap.down<.30:
                    if not only_ctrl(entry.fd): break
                    if select.select([entry.fd],[],[],.012)[0]: break
                if tap.down is not None and (time.monotonic()-tap.down>=.30 or
                        (not select.select([entry.fd],[],[],0)[0] and not only_ctrl(entry.fd))):
                    tap.down=tap.first=None
            except BlockingIOError: pass
            except OSError: remove(path)

if __name__=='__main__': main()
