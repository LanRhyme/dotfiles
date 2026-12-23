"""Relay one explicit local-file drop to ChatGPT on its private X display."""
import signal
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

from Xlib import X, Xatom, display
from Xlib.protocol import event


def local_files(data):
    if len(data) > 65536:
        return None
    files = []
    for line in data.decode("utf8").splitlines():
        if not line or line.startswith("#"):
            continue
        uri = urlsplit(line)
        if (uri.scheme != "file" or uri.netloc not in ("", "localhost")
                or uri.query or uri.fragment or not uri.path.startswith("/")):
            return None
        path = Path(unquote(uri.path, errors="strict"))
        if not path.is_file():
            return None
        files.append(path.as_uri())
    if files:
        return ("\r\n".join(files) + "\r\n").encode("ascii")


def relay(payload, wid, x, y):
    d = display.Display()
    root = d.screen().root
    target = d.create_resource_object("window", wid)
    atom = d.intern_atom
    if (target.get_wm_class() or ("", ""))[-1] != "Chatgpt":
        return False
    aware = target.get_full_property(atom("XdndAware"), Xatom.ATOM)
    if not aware or aware.value[0] < 5:
        return False
    pos = root.translate_coords(target, x, y)
    packed = ((pos.x & 65535) << 16) | (pos.y & 65535)
    source = root.create_window(0, 0, 1, 1, 0, X.CopyFromParent, X.InputOnly)
    selection, mime, copy = map(atom, ("XdndSelection", "text/uri-list", "XdndActionCopy"))
    if d.get_selection_owner(selection):
        return False
    source.set_selection_owner(selection, X.CurrentTime)
    if d.get_selection_owner(selection) != source:
        return False

    def send(name, *args):
        target.send_event(event.ClientMessage(window=target, client_type=atom(name),
                          data=(32, [source.id, *args])))
        d.flush()

    source.change_property(atom("XdndActionList"), Xatom.ATOM, 32, [copy])
    send("XdndEnter", 5 << 24, mime, 0, 0)
    send("XdndPosition", 0, packed, X.CurrentTime, copy)
    dropped = False
    served = False
    while True:
        e = d.next_event()
        if e.type == X.SelectionClear:
            return False
        if e.type == X.SelectionRequest and e.selection == selection:
            prop = e.property or e.target
            if e.target == mime:
                e.requestor.change_property(prop, mime, 8, payload)
                served = True
            elif e.target == atom("TARGETS"):
                e.requestor.change_property(prop, Xatom.ATOM, 32, [mime])
            else:
                prop = X.NONE
            e.requestor.send_event(event.SelectionNotify(time=e.time, requestor=e.requestor,
                                   selection=selection, target=e.target, property=prop))
            d.flush()
        if e.type != X.ClientMessage or e.data[1][0] != wid:
            continue
        if e.client_type == atom("XdndStatus") and not dropped:
            if not (e.data[1][1] & 1) or e.data[1][4] != copy:
                send("XdndLeave", 0, 0, 0, 0)
                return False
            send("XdndDrop", 0, X.CurrentTime, 0, 0)
            dropped = True
        elif e.client_type == atom("XdndFinished") and dropped:
            return served and bool(e.data[1][1] & 1)


if __name__ == "__main__":
    signal.alarm(6)
    try:
        payload = local_files(sys.stdin.buffer.read(65537))
        success = payload and relay(payload, *map(int, sys.argv[1:]))
    except Exception:
        # Never put private paths or the offer in the journal.
        success = False
    sys.exit(0 if success else 1)
