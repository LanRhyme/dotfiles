#!/usr/bin/env python3
"""desk.py — niri / Wayland 桌面操控统一入口

设计原则
  1. 每次键盘/鼠标注入前断言焦点，焦点不对就中止（避免字符泄漏到别的窗口）
  2. 只读操作（windows / state / cursor / shot）随便跑，写操作要求显式目标
  3. 不依赖第三方库（裁剪图片时才用 PIL，没有就跳过）
"""
import json
import os
import shutil
import subprocess
import sys
import time

# ---------------------------------------------------------------- 基础工具

def run(cmd, check=False, text=True):
    return subprocess.run(cmd, capture_output=True, text=text, check=check)


def die(msg):
    print("ABORT: " + msg, file=sys.stderr)
    sys.exit(2)


def have(binary):
    return shutil.which(binary) is not None


def niri(*args, json_out=False):
    cmd = ["niri", "msg"] + (["--json"] if json_out else []) + list(args)
    p = run(cmd)
    if p.returncode != 0:
        die("niri msg 失败: %s" % (p.stderr.strip() or p.stdout.strip()))
    return p.stdout


def windows():
    return json.loads(niri("windows", json_out=True))


def focused_window():
    for w in windows():
        if w.get("is_focused"):
            return w
    return None


def find_window(app=None, wid=None):
    for w in windows():
        if wid is not None and w.get("id") == wid:
            return w
    if app:
        for w in windows():
            if app in (w.get("app_id") or ""):
                return w
    return None


def focused_output_index():
    for ws in json.loads(niri("workspaces", json_out=True)):
        if ws.get("is_focused"):
            return ws.get("idx")
    return None


# ---------------------------------------------------------------- 焦点守卫

def require_focus(app=None, force=False):
    """注入前的守卫：目标窗口必须是当前聚焦窗口"""
    cur = focused_window()
    if cur is None:
        die("没有聚焦窗口")
    if app is None and not force:
        die("缺少 --app（当前焦点 %r）；确认无误可加 --force" % cur.get("app_id"))
    if app is not None and app not in (cur.get("app_id") or ""):
        die("焦点不是 %r 而是 %r（窗口 %s），已中止，未注入任何事件"
            % (app, cur.get("app_id"), cur.get("id")))
    return cur


# ---------------------------------------------------------------- 键盘

MODIFIERS = {"ctrl", "alt", "shift", "super", "win", "logo"}


def type_text(text, app=None, force=False, enter=False, delay=12):
    require_focus(app, force)
    if not have("wtype"):
        die("wtype 未安装")
    p = run(["wtype", "-d", str(delay), "--", text])
    if p.returncode != 0:
        die("wtype 失败: " + p.stderr.strip())
    if enter:
        time.sleep(0.15)
        key_press(["Return"], app=app, force=True)


def key_press(keys, app=None, force=False, repeat=1):
    """keys: 修饰键在前、主键在最后，例如 ['ctrl','shift','F10'] 或 ['Return']"""
    require_focus(app, force)
    mods = [k for k in keys[:-1] if k.lower() in MODIFIERS]
    main = keys[-1]
    unknown = [k for k in keys[:-1] if k.lower() not in MODIFIERS]
    if unknown:
        die("不认识的修饰键: %s（可用 %s）" % (unknown, sorted(MODIFIERS)))
    for _ in range(repeat):
        args = ["wtype"]
        for m in mods:
            args += ["-M", m]
        args += ["-k", main]
        for m in reversed(mods):
            args += ["-m", m]
        p = run(args)
        if p.returncode != 0:
            die("wtype 失败: " + p.stderr.strip())
        time.sleep(0.05)


# ---------------------------------------------------------------- 鼠标 X11/XTEST

class X11:
    """XWayland 客户端（如 IDEA）的绝对坐标点击，走 XTEST"""

    def __init__(self):
        import ctypes
        self.ctypes = ctypes
        try:
            self.xlib = ctypes.CDLL("libX11.so.6")
            self.xtst = ctypes.CDLL("libXtst.so.6")
        except OSError as exc:
            die("libX11/libXtst 不可用: %s" % exc)
        self.xlib.XOpenDisplay.restype = ctypes.c_void_p
        self.xlib.XOpenDisplay.argtypes = [ctypes.c_char_p]
        self.dpy = self.xlib.XOpenDisplay(None)
        if not self.dpy:
            die("XOpenDisplay 失败（DISPLAY=%r）" % os.environ.get("DISPLAY"))
        self.xlib.XDefaultRootWindow.restype = ctypes.c_ulong
        self.xlib.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
        self.root = self.xlib.XDefaultRootWindow(ctypes.c_void_p(self.dpy))
        self.xtst.XTestFakeMotionEvent.argtypes = [
            ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_ulong]
        self.xtst.XTestFakeButtonEvent.argtypes = [
            ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_ulong]
        self.xlib.XFlush.argtypes = [ctypes.c_void_p]

    def move(self, x, y):
        ctypes = self.ctypes
        dpy = ctypes.c_void_p(self.dpy)
        self.xtst.XTestFakeMotionEvent(dpy, -1, int(x), int(y), 0)
        self.xlib.XFlush(dpy)

    def click(self, x, y, button=1):
        ctypes = self.ctypes
        dpy = ctypes.c_void_p(self.dpy)
        self.move(x, y)
        time.sleep(0.05)
        self.xtst.XTestFakeButtonEvent(dpy, button, 1, 0)
        self.xlib.XFlush(dpy)
        time.sleep(0.05)
        self.xtst.XTestFakeButtonEvent(dpy, button, 0, 0)
        self.xlib.XFlush(dpy)



    def _root_children(self):
        ctypes = self.ctypes
        dpy = ctypes.c_void_p(self.dpy)
        root_ret = ctypes.c_ulong()
        parent_ret = ctypes.c_ulong()
        children = ctypes.POINTER(ctypes.c_ulong)()
        n = ctypes.c_uint()
        self.xlib.XQueryTree.argtypes = [
            ctypes.c_void_p, ctypes.c_ulong,
            ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_ulong),
            ctypes.POINTER(ctypes.POINTER(ctypes.c_ulong)),
            ctypes.POINTER(ctypes.c_uint)]
        self.xlib.XQueryTree(dpy, ctypes.c_ulong(self.root), ctypes.byref(root_ret),
                             ctypes.byref(parent_ret), ctypes.byref(children), ctypes.byref(n))
        return [children[i] for i in range(n.value)]

    def windows_tree(self, match=None):
        """遍历 X11 窗口，返回 [(id, name, x, y, w, h)]，坐标已换算到根窗口"""
        ctypes = self.ctypes
        dpy = ctypes.c_void_p(self.dpy)
        self.xlib.XQueryTree.argtypes = [
            ctypes.c_void_p, ctypes.c_ulong,
            ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_ulong),
            ctypes.POINTER(ctypes.POINTER(ctypes.c_ulong)),
            ctypes.POINTER(ctypes.c_uint)]
        self.xlib.XFetchName.argtypes = [
            ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_char_p)]
        self.xlib.XGetGeometry.argtypes = [
            ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong),
            ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ctypes.c_uint), ctypes.POINTER(ctypes.c_uint),
            ctypes.POINTER(ctypes.c_uint), ctypes.POINTER(ctypes.c_uint)]
        self.xlib.XTranslateCoordinates.argtypes = [
            ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong,
            ctypes.c_int, ctypes.c_int,
            ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ctypes.c_ulong)]

        out = []

        def record(win):
            name_p = ctypes.c_char_p()
            ok = self.xlib.XFetchName(dpy, ctypes.c_ulong(win), ctypes.byref(name_p))
            if not ok or not name_p.value:
                return
            name = " ".join(name_p.value.decode("utf-8", "replace").split())
            if not name or (match and match.lower() not in name.lower()):
                return
            rx = ctypes.c_int(); ry = ctypes.c_int(); c = ctypes.c_ulong()
            self.xlib.XTranslateCoordinates(dpy, ctypes.c_ulong(win),
                                            ctypes.c_ulong(self.root), 0, 0,
                                            ctypes.byref(rx), ctypes.byref(ry),
                                            ctypes.byref(c))
            r2 = ctypes.c_ulong(); x = ctypes.c_int(); y = ctypes.c_int()
            w = ctypes.c_uint(); h = ctypes.c_uint(); bw = ctypes.c_uint(); dp = ctypes.c_uint()
            self.xlib.XGetGeometry(dpy, ctypes.c_ulong(win), ctypes.byref(r2),
                                   ctypes.byref(x), ctypes.byref(y),
                                   ctypes.byref(w), ctypes.byref(h),
                                   ctypes.byref(bw), ctypes.byref(dp))
            if w.value > 20 and h.value > 20:
                out.append((win, name, rx.value, ry.value, w.value, h.value))

        def walk(win, depth):
            record(win)
            if depth >= 3:
                return
            root_ret = ctypes.c_ulong(); parent_ret = ctypes.c_ulong()
            children = ctypes.POINTER(ctypes.c_ulong)(); n = ctypes.c_uint()
            if not self.xlib.XQueryTree(dpy, ctypes.c_ulong(win), ctypes.byref(root_ret),
                                        ctypes.byref(parent_ret), ctypes.byref(children),
                                        ctypes.byref(n)):
                return
            for i in range(n.value):
                walk(children[i], depth + 1)

        for child in self._root_children():
            walk(child, 0)
        return out

    def cursor(self):
        ctypes = self.ctypes
        dpy = ctypes.c_void_p(self.dpy)
        root_ret = ctypes.c_ulong()
        child = ctypes.c_ulong()
        rx = ctypes.c_int()
        ry = ctypes.c_int()
        wx = ctypes.c_int()
        wy = ctypes.c_int()
        mask = ctypes.c_uint()
        ok = self.xlib.XQueryPointer(
            dpy, ctypes.c_ulong(self.root),
            ctypes.byref(root_ret), ctypes.byref(child),
            ctypes.byref(rx), ctypes.byref(ry),
            ctypes.byref(wx), ctypes.byref(wy), ctypes.byref(mask))
        if not ok:
            die("XQueryPointer 失败")
        return rx.value, ry.value


# ---------------------------------------------------------------- 截图

def screenshot(path, crop=None):
    if not have("grim"):
        die("grim 未安装")
    path = os.path.expanduser(path)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    p = run(["grim", path])
    if p.returncode != 0:
        die("grim 失败: " + p.stderr.strip())
    if crop:
        try:
            from PIL import Image
        except ImportError:
            print("提示: 无 PIL，跳过裁剪", file=sys.stderr)
            return path
        x0, y0, x1, y1 = [int(v) for v in crop.split(",")]
        Image.open(path).crop((x0, y0, x1, y1)).save(path)
    return path


# ---------------------------------------------------------------- 体检

def verify():
    print("== 环境 ==")
    print("WAYLAND_DISPLAY =", os.environ.get("WAYLAND_DISPLAY"))
    print("DISPLAY         =", os.environ.get("DISPLAY"))
    for b in ("niri", "grim", "wtype", "ydotool", "gcc", "wayland-scanner"):
        print("%-8s %s" % (b, "OK" if have(b) else "缺失"))
    print("uinput:", end=" ")
    try:
        fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
        os.close(fd)
        print("可写 ✓")
    except OSError as exc:
        print("不可写（%s）" % exc)
    print("== niri ==")
    try:
        print("版本:", run(["niri", "--version"]).stdout.strip())
        wss = json.loads(niri("workspaces", json_out=True))
        print("工作区:", ", ".join("%s%s" % (ws.get("idx"), "*" if ws.get("is_focused") else "")
                                for ws in wss))
        cur = focused_window()
        if cur:
            print("聚焦窗口: id=%s app=%r title=%r ws=%s"
                  % (cur.get("id"), cur.get("app_id"), cur.get("title"), cur.get("workspace_id")))
    except SystemExit:
        print("niri IPC 不可用")
    print("== X11/XTEST ==")
    try:
        x = X11()
        print("游标位置:", x.cursor())
    except SystemExit:
        print("不可用（仅影响 XWayland 客户端的绝对点击）")


# ---------------------------------------------------------------- main

USAGE = """desk.py <命令> [参数]

  verify                                   环境体检（niri / 输入 / 截图 / X11）
  state                                    当前聚焦窗口与工作区
  windows [--app A] [--json]               窗口列表
  focus --id N | --app A                   聚焦窗口
  focus-ws N                               切工作区（N 为 idx）
  move-ws N [--id M] [--no-follow]         把窗口搬到工作区 N
  shot PATH [--crop x0,y0,x1,y1]           截图（全屏，可选裁剪）
  type TEXT --app A [--enter] [--force]    键盘输入（带焦点守卫）
  key 修饰... 主键 --app A [--repeat N]    快捷键，例: key ctrl shift F10 --app idea
  mouse-move X Y --app A                   移动光标（XTEST，绝对坐标）
  click X Y --app A [--button N]           点击（XTEST，绝对坐标）
  cursor                                   读取当前游标位置
  xwin [--match 名称]                      列出 X11 窗口及其屏幕坐标（含几何）

注意  XTEST 只对 XWayland/X11 客户端有效；Wayland 原生窗口用 uinput_mouse.py
"""


def parse(argv):
    opts = {}
    pos = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a.startswith("--"):
            key = a[2:]
            if key in ("json", "enter", "force", "no-follow"):
                opts[key] = True
            elif i + 1 < len(argv):
                opts[key] = argv[i + 1]
                i += 1
            else:
                die("参数 %s 缺值" % a)
        else:
            pos.append(a)
        i += 1
    return opts, pos


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help", "help"):
        print(USAGE)
        return
    cmd = sys.argv[1]
    opts, pos = parse(sys.argv[2:])

    if cmd == "verify":
        verify()
    elif cmd == "state":
        cur = focused_window()
        print(json.dumps({"focused": cur and {k: cur.get(k) for k in
                                             ("id", "app_id", "title", "workspace_id")},
                          "workspace_idx": focused_output_index()}, ensure_ascii=False))
    elif cmd == "windows":
        ws = windows()
        if opts.get("app"):
            ws = [w for w in ws if opts["app"] in (w.get("app_id") or "")]
        if opts.get("json"):
            print(json.dumps(ws, ensure_ascii=False, indent=2))
        else:
            for w in ws:
                print("%-4s %-22s ws=%-3s %s%s" % (
                    w.get("id"), w.get("app_id"), w.get("workspace_id"),
                    (w.get("title") or "")[:60],
                    "  [FOCUS]" if w.get("is_focused") else ""))
    elif cmd == "focus":
        w = find_window(opts.get("app"), int(opts["id"]) if opts.get("id") else None)
        if not w:
            die("找不到窗口")
        niri("action", "focus-window", "--id", str(w["id"]))
        print("focused", w["id"])
    elif cmd == "focus-ws":
        niri("action", "focus-workspace", str(pos[0]))
        print("workspace", pos[0])
    elif cmd == "move-ws":
        w = find_window(opts.get("app"), int(opts["id"]) if opts.get("id") else None)
        if not w:
            die("找不到窗口")
        niri("action", "move-window-to-workspace", "--window-id", str(w["id"]),
             "--focus", "false" if opts.get("no-follow") else "true", str(pos[0]))
        print("moved", w["id"], "->ws", pos[0])
    elif cmd == "shot":
        print(screenshot(pos[0], opts.get("crop")))
    elif cmd == "type":
        type_text(pos[0], opts.get("app"), opts.get("force"), opts.get("enter"),
                  int(opts.get("delay", 12)))
        print("typed", len(pos[0]), "chars")
    elif cmd == "key":
        key_press(pos, opts.get("app"), opts.get("force"), int(opts.get("repeat", 1)))
        print("key", "+".join(pos))
    elif cmd in ("mouse-move", "click"):
        require_focus(opts.get("app"), opts.get("force"))
        x = X11()
        if cmd == "mouse-move":
            x.move(float(pos[0]), float(pos[1]))
        else:
            x.click(float(pos[0]), float(pos[1]), int(opts.get("button", 1)))
        print(cmd, pos[0], pos[1], "cursor=", x.cursor())
    elif cmd == "xwin":
        wins = X11().windows_tree(opts.get("match"))
        for wid, name, x, y, w, h in wins:
            print("%-8s %-30s x=%4d y=%4d w=%4d h=%4d center=(%d,%d)"
                  % (hex(wid), name[:30], x, y, w, h, x + w // 2, y + h // 2))
    elif cmd == "cursor":
        print(X11().cursor())
    else:
        die("未知命令 %r（desk.py help 看用法）" % cmd)


if __name__ == "__main__":
    main()
