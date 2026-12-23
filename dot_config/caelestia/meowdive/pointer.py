"""Output-bound Wayland absolute pointer. No relative movement or shell input."""
from time import monotonic
from pywayland.client import Display
from pywayland.protocol.wayland import WlSeat, WlOutput
from pywayland.protocol_core import Argument, ArgumentType as T, Interface, Proxy

U = Argument(T.Uint)
F = Argument(T.Fixed)
SCROLL_DELTA = {"up": -36, "down": 36}


class Pointer(Interface):
    name = 'zwlr_virtual_pointer_v1'
    version = 2


class PointerProxy(Proxy[Pointer]):
    interface = Pointer

    @Pointer.request(U, F, F)
    def motion(self):
        raise NotImplementedError

    @Pointer.request(U, U, U, U, U)
    def motion_absolute(self, x, y, w, h):
        self._marshal(1, stamp(), x*2+1, y*2+1, w*2, h*2)

    @Pointer.request(U, U, U)
    def button(self, pressed):
        self._marshal(2, stamp(), 0x110, pressed)

    @Pointer.request(U, U, F)
    def axis(self, delta):
        self._marshal(3, stamp(), 0, delta)  # wl_pointer.axis.vertical_scroll

    @Pointer.request()
    def frame(self):
        self._marshal(4)


Pointer.proxy_class = PointerProxy
Pointer._gen_c()


class Manager(Interface):
    name = 'zwlr_virtual_pointer_manager_v1'
    version = 2


class ManagerProxy(Proxy[Manager]):
    interface = Manager

    @Manager.request(Argument(T.Object, interface=WlSeat, nullable=True),
                     Argument(T.NewId, interface=Pointer))
    def create_virtual_pointer(self):
        raise NotImplementedError

    @Manager.request()
    def destroy(self):
        self._marshal(1)
        self._destroy()

    @Manager.request(Argument(T.Object, interface=WlSeat, nullable=True),
                     Argument(T.Object, interface=WlOutput, nullable=True),
                     Argument(T.NewId, interface=Pointer), version=2)
    def create_virtual_pointer_with_output(self, output):
        return self._marshal_constructor(2, Pointer, None, output)


Manager.proxy_class = ManagerProxy
Manager._gen_c()


def stamp():
    return int(monotonic()*1000) & 0xffffffff


def dispatch(name, x, y, w, h, guard, action):
    if action != "click" and action not in SCROLL_DELTA:
        raise ValueError("无效的指针动作")
    if not (0 <= x < w and 0 <= y < h):
        raise ValueError('落点越界')
    d = Display()
    d.connect()
    try:
        registry = d.get_registry()
        globals_ = []
        outputs = {}
        registry.dispatcher['global'] = lambda _, i, n, v: globals_.append((i,n,v))
        d.roundtrip()
        manager = None
        devices = []
        def assign(output, label):
            outputs[label] = output
        for ident, protocol, version in globals_:
            if protocol==Manager.name and version>=2:
                manager = registry.bind(ident, Manager, 2)
            elif protocol=='wl_output' and version>=4:
                out = registry.bind(ident, WlOutput, 4)
                devices.append(out)
                out.dispatcher['name'] = assign
        d.roundtrip()
        if not manager or name not in outputs:
            raise RuntimeError('目标输出不可用')
        ptr = manager.create_virtual_pointer_with_output(outputs[name])
        d.roundtrip()
        guard(False)
        ptr.motion_absolute(x,y,w,h)
        ptr.frame()
        d.roundtrip()
        guard(True)
        if action == "click":
            ptr.button(1)
            ptr.frame()
            ptr.button(0)
        else:
            ptr.axis(SCROLL_DELTA[action])
        ptr.frame()
        d.roundtrip()
    finally:
        d.disconnect()
