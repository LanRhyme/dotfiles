"""Local event bridge for Caelestia. Stdout contains fixed labels and counts only."""
import json
import re
import sqlite3
import time
from collections import Counter
import os
os.environ.setdefault("GIO_USE_VFS", "local")
from compression import zstd
from pathlib import Path
from gi.repository import Gio, GLib

HOME = Path.home()
CODEX = HOME / ".codex/sessions"
DSH = HOME / ".dsh/sessions"
AG = HOME / ".gemini/antigravity/conversation_summaries.db"
TTL = 45 * 60
CHUNK = 128 * 1024
TAIL = 8 * 1024 * 1024
MAGIC = bytes.fromhex("28b52ffd")
CX = re.compile(rb'^\{"timestamp":"[^"]{1,50}",(?:\"ordinal\":\d+,)?"type":"event_msg","payload":\{"type":"(task_started|task_complete|turn_aborted)"')
DS = re.compile(rb'^\{"type":"turn/(start|end)"')
END = re.compile(rb'"reason":\{"kind":"([a-z_-]+)"')
TRUSTED = ("Codex", "DSH", "Antigravity")


def send(**event):
    print(json.dumps(event, separators=(",", ":")), flush=True)


def event_kind(name, line):
    if name == "Codex":
        m = CX.match(line)
        if m:
            return {b"task_started": "start", b"task_complete": "done", b"turn_aborted": "stopped"}[m[1]]
    else:
        m = DS.match(line)
        if m:
            if m[1] == b"start":
                return "start"
            why = END.search(line[:320])
            return {b"completed": "done", b"aborted": "stopped", b"error": "error",
                    b"blocked": "blocked"}.get(why[1] if why else None, "ended")


def codex_offset(fp, size):
    # A long build may produce many megabytes between turn boundaries.
    # Walk backwards in blocks, stopping at the latest real record header.
    end = size
    while end > 0:
        start = max(0, end - 512 * 1024)
        fp.seek(max(0, start - 1))
        data = fp.read(end - start + 324)
        origin = max(0, start - 1)
        at = len(data)
        while True:
            at = data.rfind(b'"type":"event_msg","payload":{"type":', 0, at)
            if at < 0:
                break
            first = data.rfind(b'\n', 0, at) + 1
            if (first or origin == 0) and CX.match(data[first:first + 220]):
                return origin + first
        end = start
    # Existing log without a lifecycle event: follow only new records.
    return size


class Tail:
    def __init__(self, key, offset):
        self.key = key
        self.offset = offset
        self.prefix = b""
        self.decoder = None

    def blocks(self, data, compressed):
        if not compressed:
            yield data
            return
        while data:
            if self.decoder is None:
                self.decoder = zstd.ZstdDecompressor()
            data_in = data
            data = b""
            while True:
                yield self.decoder.decompress(data_in, max_length=CHUNK)
                data_in = b""
                if self.decoder.eof:
                    data = self.decoder.unused_data
                    self.decoder = None
                    break
                if self.decoder.needs_input:
                    break

    def consume(self, fp, name):
        fp.seek(self.offset)
        while data := fp.read(CHUNK):
            self.offset = fp.tell()
            for block in self.blocks(data, name == "DSH"):
                # Never accumulate message bodies, even for very long JSON lines.
                pos = 0
                while pos < len(block):
                    eol = block.find(b"\n", pos)
                    end = len(block) if eol < 0 else eol
                    self.prefix += block[pos:min(end, pos + 320 - len(self.prefix))]
                    if eol < 0:
                        break
                    kind = event_kind(name, self.prefix)
                    self.prefix = b""
                    if kind:
                        yield kind
                    pos = eol + 1


class Tasks:
    def __init__(self):
        self.tails = {}
        self.live = {}
        self.ag = 0
        self.monitors = {}
        self.pending = {}
        self.last = None

    def publish(self, name="", action=""):
        counts = Counter(a for a, _ in self.live.values())
        counts["Antigravity"] = self.ag
        state = {k: counts[k] for k in TRUSTED}
        if self.last != state or action:
            send(counts=state, agent=name, action=action)
            self.last = state

    def update(self, path, initial=False):
        self.pending.pop(path, None)
        name = "DSH" if path.is_relative_to(DSH) else "Codex"
        try:
            st = path.stat(follow_symlinks=False)
            if path.is_symlink() or not path.is_file() or time.time() - st.st_mtime > TTL:
                return
            tail = self.tails.get(path)
            key = (st.st_dev, st.st_ino)
            with path.open("rb") as fp:
                if not tail or key != tail.key or st.st_size < tail.offset:
                    offset = codex_offset(fp, st.st_size) if name == "Codex" else max(0, st.st_size - TAIL)
                    if name == "DSH" and offset:
                        fp.seek(offset)
                        data = fp.read(TAIL)
                        split = data.find(MAGIC)
                        if split < 0:
                            return
                        offset += split
                    tail = self.tails[path] = Tail(key, offset)
                last = None
                for kind in tail.consume(fp, name):
                    last = kind
            if last == "start":
                self.live[path] = (name, st.st_mtime)
            elif last:
                self.live.pop(path, None)
            elif path in self.live:
                self.live[path] = (name, st.st_mtime)
            if last and not initial:
                self.publish(name, last)
        except (OSError, zstd.ZstdError):
            self.tails.pop(path, None)

    def gravity(self, initial=False):
        self.pending.pop(AG, None)
        if not AG.is_file():
            self.ag = 0
            return
        try:
            db = sqlite3.connect(AG.as_uri()+"?mode=ro", uri=True, timeout=0.12)
            try:
                count = db.execute("""SELECT count(*) FROM conversation_summaries
                    WHERE status IN ('CASCADE_RUN_STATUS_BUSY','CASCADE_RUN_STATUS_RUNNING')
                    AND COALESCE(killed,0)=0 AND COALESCE(nesting_depth,0)=0
                    AND julianday(last_modified_time) > julianday('now','-45 minutes')""").fetchone()[0]
            finally:
                db.close()
        except sqlite3.Error:
            return
        old, self.ag = self.ag, count
        if old != count and not initial:
            self.publish("Antigravity", "start" if count > old else "ended")

    def changed(self, monitor, file, other, event):
        path = Path(file.get_path())
        if path.parent == AG.parent:
            if path.name in (AG.name, AG.name+"-wal") and AG not in self.pending:
                if path != AG:
                    try:
                        if not path.stat().st_size:
                            return
                    except OSError:
                        return
                self.pending[AG] = GLib.timeout_add(450, self.gravity)
            return
        if event == Gio.FileMonitorEvent.DELETED:
            self.tails.pop(path, None)
            if self.live.pop(path, None):
                self.publish()
            if path in self.monitors:
                self.monitors.pop(path).cancel()
        elif path.is_dir() and not path.is_symlink():
            self.watch(path, False)
        elif path.suffix in (".zstd", ".jsonl") and path not in self.pending:
            self.pending[path] = GLib.timeout_add(150, self.update, path)

    def watch(self, root, initial=True):
        if root in self.monitors or not root.is_dir() or root.is_symlink():
            return
        mon = Gio.File.new_for_path(str(root)).monitor_directory(Gio.FileMonitorFlags.NONE, None)
        self.monitors[root] = mon
        mon.connect("changed", self.changed)
        if root == AG.parent:
            return
        for path in root.iterdir():
            if path.is_dir():
                self.watch(path, initial)
            elif path.suffix in (".jsonl", ".zstd"):
                self.update(path, initial)

    def expire(self):
        for path, (_, stamp) in list(self.live.items()):
            if time.time() - stamp > TTL:
                self.live.pop(path, None)
        if self.ag:
            self.gravity(True)
        self.publish()
        return True

    def start(self):
        for root in (CODEX, DSH, AG.parent):
            self.watch(root)
        self.gravity(True)
        self.publish()
        GLib.timeout_add_seconds(90, self.expire)


def classify(types):
    if not types or types.intersection({"x-kde-passwordManagerHint", "application/x-keepassxc",
                                        "application/x-kde-passwordmanagerhint"}):
        return None
    if "text/uri-list" in types:
        return "file"
    if any(m.startswith("image/") for m in types):
        return "image"
    if any(m.startswith("text/") or m in ("UTF8_STRING", "STRING") for m in types):
        return "text"
    return "other"


class Selection:
    """Observe offers only. No receive request, clipboard history or content access."""
    def __init__(self):
        from pywayland.client import Display
        from pywayland.protocol.wayland import WlSeat
        from pywayland.protocol.ext_data_control_v1 import ExtDataControlManagerV1 as Manager
        self.d = Display()
        self.d.connect()
        registry = self.d.get_registry()
        self.registry = registry
        self.offers = {}
        self.ready = False
        def bind(reg, name, interface, version):
            if interface == Manager.name:
                self.manager = reg.bind(name, Manager, 1)
            elif interface == WlSeat.name and not hasattr(self, "seat"):
                self.seat = reg.bind(name, WlSeat, 1)
        registry.dispatcher["global"] = bind
        self.d.roundtrip()
        self.device = self.manager.get_data_device(self.seat)
        self.device.dispatcher["data_offer"] = self.offer
        self.device.dispatcher["selection"] = self.selection
        self.device.dispatcher["primary_selection"] = self.drop
        self.d.roundtrip()
        self.d.flush()
        self.ready = True
        GLib.io_add_watch(self.d.get_fd(), GLib.PRIORITY_DEFAULT, GLib.IO_IN, self.read)

    def offer(self, device, offer):
        types = self.offers[offer] = set()
        offer.dispatcher["offer"] = lambda obj, mime: types.add(mime)

    def drop(self, device, offer):
        if offer:
            self.offers.pop(offer, None)
            offer.destroy()

    def selection(self, device, offer):
        kind = classify(self.offers.get(offer))
        self.drop(device, offer)
        if self.ready and kind:
            send(copy=kind)

    def read(self, fd, condition):
        self.d.read()
        self.d.dispatch()
        self.d.flush()
        return True


class InputMode:
    """The Rime interface has a getter but no mode-changed signal."""
    def __init__(self):
        self.bus=Gio.bus_get_sync(Gio.BusType.SESSION,None)
        self.previous=None
        self.busy=False
        self.poll()
        GLib.timeout_add(360,self.poll)

    def call(self,path,interface,method,answer):
        self.bus.call("org.fcitx.Fcitx5",path,interface,method,None,None,
                      Gio.DBusCallFlags.NO_AUTO_START,600,None,answer)

    def poll(self):
        if not self.busy:
            self.busy=True
            self.call("/controller","org.fcitx.Fcitx.Controller1","CurrentInputMethod",self.method)
        return True

    def method(self,bus,res,*args):
        try: name=bus.call_finish(res).unpack()[0]
        except GLib.Error:return self.set(None)
        if name=="rime": self.call("/rime","org.fcitx.Fcitx.Rime1","IsAsciiMode",self.rime)
        elif name=="keyboard-us": self.set("EN")
        elif name: self.set("其他输入法")
        else:self.set(None)

    def rime(self,bus,res,*args):
        try: self.set("EN" if bus.call_finish(res).unpack()[0] else "中")
        except GLib.Error:self.set(None)

    def set(self,current):
        self.busy=False
        if current!=self.previous:
            send(imeState=("他" if current=="其他输入法" else current or "—"))
            if current is not None and self.previous is not None:send(ime=current)
        self.previous=current


class Downloads:
    """Only sample sizes of active partial files. Never send names or paths."""
    def __init__(self,folder):
        self.folder=folder
        self.files={}
        self.tick=0
        self.percent=-1
        self.monitor=Gio.File.new_for_path(str(folder)).monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES,None)
        self.monitor.connect("changed",self.change)
        for p in folder.iterdir():
            if self.partial(p) and time.time()-self.mtime(p)<10:self.track(p,False)

    @staticmethod
    def partial(p):
        return p.suffix.lower() in (".part",".crdownload",".download",".opdownload")

    @staticmethod
    def mtime(p):
        try:return p.lstat().st_mtime
        except OSError:return 0

    @staticmethod
    def size(p):
        try:
            import stat
            st=p.lstat()
            return st.st_size if stat.S_ISREG(st.st_mode) else -1
        except OSError:return -1

    def track(self,p,new):
        if p not in self.files:
            n=self.size(p)
            if n<0:return
            self.files[p]=(n,time.monotonic(),time.monotonic())
            if new and len(self.files)==1: send(download="start",count=1,size=n,rate=0,progress=self.percent)
        if not self.tick:self.tick=GLib.timeout_add(1000,self.sample)

    def change(self,mon,file,dest,kind):
        E=Gio.FileMonitorEvent
        p=Path(file.get_path())
        other=Path(dest.get_path()) if dest and dest.get_path() else None
        if kind==E.RENAMED and other and self.partial(other):
            if p in self.files:self.files[other]=self.files.pop(p)
            else:self.track(other,True)
            return
        if not self.partial(p):return
        if kind in (E.CREATED,E.MOVED_IN,E.CHANGED,E.CHANGES_DONE_HINT):
            self.track(p,kind in (E.CREATED,E.MOVED_IN))
        elif kind in (E.RENAMED,E.DELETED,E.MOVED_OUT):
            known=self.files.pop(p,None)
            if known and kind==E.RENAMED and other and self.size(other)>=0:
                send(download="done",count=len(self.files),size=self.size(other))
            elif known and not self.files:send(download="clear",count=0)
            if not self.files:self.percent=-1

    def sample(self):
        now=time.monotonic()
        total=rate=0
        for p,(old,stamp,changed) in list(self.files.items()):
            n=self.size(p)
            if n<0 or (n==old and now-changed>30):
                self.files.pop(p,None);continue
            total+=n
            rate+=max(0,n-old)/max(0.1,now-stamp)
            self.files[p]=(n,now,now if n!=old else changed)
        if self.files:
            send(download="active",count=len(self.files),size=total,rate=int(rate),progress=self.percent)
            return True
        self.tick=0
        self.percent=-1
        send(download="clear",count=0)
        return False


if __name__ == "__main__":
    try:
        input_mode=InputMode()
    except GLib.Error:pass
    try:
        folder=GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD)
        if folder and Path(folder)!=HOME: downloads=Downloads(Path(folder))
    except (OSError,GLib.Error):pass
    try:
        selection = Selection()
        send(clipboard=True)
    except Exception:
        send(clipboard=False)
    tasks = Tasks()
    tasks.start()
    GLib.MainLoop().run()
