#!/usr/bin/env python3
"""uinput_mouse.py — 走 /dev/uinput 的相对鼠标注入（备用通道）

为什么还要它
  首选是 `desk.py mouse-move/click` 的 zwlr_virtual_pointer_manager_v1 v2 绝对坐标
  这里只留作 compositor 不广告虚拟指针协议时的备用；无焦点守卫，别在真实窗口盲用

用法
  uinput_mouse.py move DX DY            相对移动（像素，可负数）
  uinput_mouse.py click [--button 1]    左/中(2)/右(3)键单击
  uinput_mouse.py scroll N              滚轮，正数向上、负数向下
  uinput_mouse.py test                  建一台设备再销毁，只验证权限

注意
  1. 相对位移会经过 libinput 加速且有边界限制，无法保证落点精度
  2. `desk.py cursor --source x11` 在 Wayland 原生命中时是陈旧读数，不能用来算差
     落点请用 `desk.py shot --cursor` 配合画面确认
  3. /dev/uinput 需要可写（本机为 0666，任何用户进程都能造设备，属安全口子）
  4. 设备枚举到 compositor 需要 ~150ms，脚本已内置等待
"""
import fcntl
import os
import struct
import sys
import time

EV_SYN, EV_KEY, EV_REL = 0, 1, 2
SYN_REPORT = 0
REL_X, REL_Y, REL_WHEEL = 0, 1, 8
BTN_LEFT, BTN_RIGHT, BTN_MIDDLE = 0x110, 0x111, 0x112

UI_SET_EVBIT = 0x40045564
UI_SET_KEYBIT = 0x40045565
UI_SET_RELBIT = 0x40045566
UI_DEV_SETUP = 0x405c5503
UI_DEV_CREATE = 0x5501
UI_DEV_DESTROY = 0x5502

EVENT = struct.Struct("llHHi")  # struct input_event (x86_64)


class VirtualMouse:
    def __init__(self, name=b"dsh-virtual-mouse"):
        try:
            self.fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
        except OSError as exc:
            sys.exit("打不开 /dev/uinput: %s" % exc)
        fcntl.ioctl(self.fd, UI_SET_EVBIT, EV_KEY)
        fcntl.ioctl(self.fd, UI_SET_EVBIT, EV_REL)
        for rel in (REL_X, REL_Y, REL_WHEEL):
            fcntl.ioctl(self.fd, UI_SET_RELBIT, rel)
        for btn in (BTN_LEFT, BTN_RIGHT, BTN_MIDDLE):
            fcntl.ioctl(self.fd, UI_SET_KEYBIT, btn)
        # struct uinput_setup { struct input_id id; char name[80]; __u32 ff_effects_max; }
        setup = struct.pack("HHHH80sI", 0x03, 0x1209, 0x0002, 1, name, 0)
        fcntl.ioctl(self.fd, UI_DEV_SETUP, setup)
        fcntl.ioctl(self.fd, UI_DEV_CREATE)
        time.sleep(0.25)          # 等 compositor 枚举

    def _emit(self, etype, code, value):
        os.write(self.fd, EVENT.pack(0, 0, etype, code, value))

    def _sync(self):
        self._emit(EV_SYN, SYN_REPORT, 0)

    def move(self, dx, dy):
        # 累计差分，避免每步 int() 截断把位移越走越少
        steps = max(1, min(40, int(max(abs(dx), abs(dy)) / 25)))
        px = py = 0
        for i in range(1, steps + 1):
            x = int(round(dx * i / steps))
            y = int(round(dy * i / steps))
            self._emit(EV_REL, REL_X, x - px)
            self._emit(EV_REL, REL_Y, y - py)
            self._sync()
            px, py = x, y
            time.sleep(0.012)

    def click(self, button=BTN_LEFT):
        self._emit(EV_KEY, button, 1)
        self._sync()
        time.sleep(0.04)
        self._emit(EV_KEY, button, 0)
        self._sync()
        time.sleep(0.04)

    def scroll(self, n):
        for _ in range(abs(int(n))):
            self._emit(EV_REL, REL_WHEEL, 1 if n > 0 else -1)
            self._sync()
            time.sleep(0.03)

    def close(self):
        time.sleep(0.35)          # 设备销毁前留时间给 compositor 消费事件
        try:
            fcntl.ioctl(self.fd, UI_DEV_DESTROY)
        finally:
            os.close(self.fd)


def main():
    argv = sys.argv[1:]
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return
    cmd = argv[0]
    button = BTN_LEFT
    if "--button" in argv:
        button = {1: BTN_LEFT, 2: BTN_MIDDLE, 3: BTN_RIGHT}[int(argv[argv.index("--button") + 1])]
    args = [a for i, a in enumerate(argv[1:]) if not a.startswith("--")
            and not (i > 0 and argv[i] == "--button")]

    if cmd == "test":
        m = VirtualMouse()
        m.close()
        print("uinput 可用：虚拟鼠标已创建并销毁（未移动/未点击）")
        return

    if cmd == "move":
        dx, dy = int(float(args[0])), int(float(args[1]))
        m = VirtualMouse()
        try:
            m.move(dx, dy)
        finally:
            m.close()
        print("moved", dx, dy)
    elif cmd == "click":
        m = VirtualMouse()
        try:
            m.click(button)
        finally:
            m.close()
        print("clicked button", {BTN_LEFT: 1, BTN_MIDDLE: 2, BTN_RIGHT: 3}[button])
    elif cmd == "scroll":
        n = int(args[0])
        m = VirtualMouse()
        try:
            m.scroll(n)
        finally:
            m.close()
        print("scrolled", n)
    else:
        sys.exit("未知命令 %r" % cmd)


if __name__ == "__main__":
    main()
