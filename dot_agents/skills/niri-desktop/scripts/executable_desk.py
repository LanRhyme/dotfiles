#!/usr/bin/env python3
"""desk.py — niri / Wayland 桌面操控统一入口

设计原则
  1. 每次键盘/鼠标注入前断言焦点（要求 --app 或 --id，缺少时需 --force），不符就中止
  2. 鼠标默认走 zwlr_virtual_pointer_manager_v1 v2 绝对坐标，Wayland 原生与 XWayland 都有效
  3. 指针位置缓存只是 commanded 记录，X11 读数在 Wayland 原生命中时不可信
  4. 不依赖第三方库（裁剪图片时才用 PIL）
"""
import json
import os
import shutil
import subprocess
import sys
import time

SCRIPTS = os.path.dirname(os.path.realpath(__file__))
CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "niri-desk")
POINTER_STATE = os.path.join(CACHE, "pointer.json")


# ---------------------------------------------------------------- 基础工具

def run(cmd, text=True, input_data=None):
    try:
        return subprocess.run(cmd, capture_output=True, text=text, input=input_data)
    except FileNotFoundError as exc:
        die("找不到命令 %s: %s" % (cmd[0], exc))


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


def find_window(app=None, wid=None, title=None):
    for w in windows():
        if wid is not None and w.get("id") == wid:
            return w
    pool = windows()
    if app:
        pool = [w for w in pool
                if app == (w.get("app_id") or "") or app in (w.get("app_id") or "")]
    if title:
        pool = [w for w in pool if title.lower() in (w.get("title") or "").lower()]
    if not pool:
        return None
    for w in pool:
        if w.get("is_focused"):
            return w
    return pool[0]


def focused_output_index():
    for ws in json.loads(niri("workspaces", json_out=True)):
        if ws.get("is_focused"):
            return ws.get("idx")
    return None


# ---------------------------------------------------------------- 焦点守卫

def require_focus(app=None, wid=None, force=False):
    """注入前的守卫：目标窗口必须是当前聚焦窗口"""
    cur = focused_window()
    if cur is None:
        die("没有聚焦窗口")
    if wid is not None and cur.get("id") != wid:
        die("聚焦窗口 id=%s 不是目标 id=%s（title=%r），已中止，未注入任何事件"
            % (cur.get("id"), wid, cur.get("title")))
    if app is not None:
        aid = cur.get("app_id") or ""
        if not (app == aid or app in aid):
            die("焦点 app_id=%r 不匹配 %r（窗口 %s），已中止，未注入任何事件"
                % (aid, app, cur.get("id")))
    if app is None and wid is None and not force:
        die("缺少 --app 或 --id（当前焦点 %r 窗口 %s）；确认无误可加 --force"
            % (cur.get("app_id"), cur.get("id")))
    return cur


# ---------------------------------------------------------------- 输出几何

def outputs():
    return json.loads(niri("outputs", json_out=True))


def output_for_point(x, y):
    """全局逻辑坐标 -> (输出名, 输出宽, 输出高, 输出内局部 x, y)"""
    for name, o in outputs().items():
        lg = (o or {}).get("logical") or {}
        ox, oy = lg.get("x", 0), lg.get("y", 0)
        w, h = lg.get("width", 0), lg.get("height", 0)
        if ox <= x < ox + w and oy <= y < oy + h:
            if lg.get("transform", "Normal") != "Normal":
                die("输出 %s 带变换 %s，暂不支持绝对坐标注入" % (name, lg.get("transform")))
            if lg.get("scale", 1.0) != 1.0:
                pass  # logical 尺寸已经含 scale，坐标用逻辑像素
            return name, int(w), int(h), int(x - ox), int(y - oy)
    die("坐标 (%s,%s) 不在任何输出的逻辑范围内" % (x, y))


# ---------------------------------------------------------------- 虚拟指针

def pointer_bin():
    src = os.path.join(SCRIPTS, "wlr_pointer.c")
    xml = os.path.join(SCRIPTS, "wlr-virtual-pointer-unstable-v1.xml")
    if not os.path.exists(src) or not os.path.exists(xml):
        die("缺少 wlr_pointer.c 或协议 xml（%s）" % SCRIPTS)
    header = os.path.join(CACHE, "virtual-pointer-client-protocol.h")
    proto = os.path.join(CACHE, "virtual-pointer-protocol.c")
    exe = os.path.join(CACHE, "wlr_pointer")
    try:
        os.makedirs(CACHE, exist_ok=True)
    except OSError as exc:
        die("无法创建缓存目录 %s: %s" % (CACHE, exc))
    newest = max(os.path.getmtime(src), os.path.getmtime(xml))
    if not os.path.exists(exe) or os.path.getmtime(exe) < newest:
        for b in ("wayland-scanner", "gcc"):
            if not have(b):
                die("缺少 %s，无法编译 wlr_pointer" % b)
        pc = run(["pkg-config", "--cflags", "--libs", "wayland-client"])
        if pc.returncode != 0:
            die("缺少 wayland-client 开发包: " + pc.stderr.strip())
        p = run(["wayland-scanner", "client-header", xml, header])
        if p.returncode != 0:
            die("wayland-scanner 失败: " + p.stderr.strip())
        p = run(["wayland-scanner", "private-code", xml, proto])
        if p.returncode != 0:
            die("wayland-scanner 失败: " + p.stderr.strip())
        cmd = ["gcc", "-O2", "-Wall", "-I", CACHE, "-o", exe, src, proto] + pc.stdout.split()
        p = run(cmd)
        if p.returncode != 0:
            die("编译 wlr_pointer 失败:\n" + p.stderr.strip())
    return exe


def pointer_run(args):
    p = run([pointer_bin()] + list(args))
    if p.returncode != 0:
        die("wlr_pointer 失败: " + (p.stderr.strip() or p.stdout.strip()))
    return p.stdout.strip()


def save_pointer_state(x, y, win):
    out_name, ow, oh, lx, ly = output_for_point(x, y)
    state = {
        "source": "commanded",
        "backend": "wlr-virtual-pointer",
        "output": out_name,
        "output_size": [ow, oh],
        "local_x": lx,
        "local_y": ly,
        "x": x,
        "y": y,
        "window_id": (win or {}).get("id"),
        "app_id": (win or {}).get("app_id"),
        "title": (win or {}).get("title"),
        "time": round(time.time(), 3),
    }
    try:
        os.makedirs(CACHE, exist_ok=True)
        tmp = POINTER_STATE + ".tmp"
        with open(tmp, "w") as f:
            json.dump(state, f, ensure_ascii=False)
        os.replace(tmp, POINTER_STATE)
    except OSError:
        pass
    return state


def norm_button(v):
    if v is None:
        return "left"
    s = str(v).strip().lower()
    table = {"1": "left", "2": "middle", "3": "right",
             "left": "left", "middle": "middle", "right": "right"}
    if s not in table:
        die("未知按键 %r（left/middle/right 或 1/2/3）" % v)
    return table[s]


def pointer_op(x, y, app=None, wid=None, force=False, button=None):
    """移动或点击：每次显式发送绝对坐标，不依赖缓存位置"""
    win = require_focus(app, wid, force)
    out_name, ow, oh, lx, ly = output_for_point(x, y)
    base = ["--output", out_name, "--extent", str(ow), str(oh)]
    if button is None:
        pointer_run(base + ["move", str(lx), str(ly)])
        action = "move"
    else:
        pointer_run(base + ["click", str(lx), str(ly), "--button", button])
        action = "click"
    save_pointer_state(x, y, win)
    print("%s %d %d%s output=%s local=(%d,%d) window=%s"
          % (action, x, y, "" if button is None else " button=" + button,
             out_name, lx, ly, win.get("id")))


def scroll_at(n, at, app=None, wid=None, force=False):
    win = require_focus(app, wid, force)
    try:
        sx, sy = [int(v) for v in at.replace(" ", "").split(",")]
    except Exception:
        die("--at 需要 X,Y 两个整数")
    out_name, ow, oh, lx, ly = output_for_point(sx, sy)
    base = ["--output", out_name, "--extent", str(ow), str(oh)]
    pointer_run(base + ["move", str(lx), str(ly)])
    pointer_run(base + ["scroll", str(n)])
    save_pointer_state(sx, sy, win)
    print("scroll %d at %d,%d output=%s window=%s" % (n, sx, sy, out_name, win.get("id")))


# ---------------------------------------------------------------- 键盘

MODIFIERS = {"ctrl", "alt", "shift", "super", "win", "logo"}


def type_text(text, app=None, wid=None, force=False, enter=False, delay=12):
    if any(ord(ch) > 127 for ch in text):
        paste_text(text, app, wid, force, enter)
        return
    require_focus(app, wid, force)
    if not have("wtype"):
        die("wtype 未安装")
    p = run(["wtype", "-d", str(delay), "--", text])
    if p.returncode != 0:
        die("wtype 失败: " + p.stderr.strip())
    if enter:
        time.sleep(0.15)
        key_press(["Return"], app=app, wid=wid, force=force)


def paste_text(text, app=None, wid=None, force=False, enter=False):
    """剪贴板粘贴，中文等非 ASCII 文本用这条（wtype 只能打 keymap 里的键）"""
    require_focus(app, wid, force)
    if not have("wl-copy") or not have("wl-paste"):
        die("缺少 wl-copy / wl-paste")
    if not have("wtype"):
        die("wtype 未安装")
    before = None
    try:
        types = subprocess.run(["wl-paste", "--list-types"], capture_output=True, text=True)
        if types.returncode == 0 and "text/plain" in (types.stdout or ""):
            old = subprocess.run(["wl-paste", "--no-newline"], capture_output=True)
            if old.returncode == 0:
                before = old.stdout
    except Exception:
        before = None
    # wl-copy 会 fork 子进程持有选区，stdout/stderr 必须接 /dev/null，
    # 否则 capture_output 等管道 EOF 会卡死
    p = subprocess.run(["wl-copy", "--", text],
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)
    if p.returncode != 0:
        die("wl-copy 失败（返回码 %d）" % p.returncode)
    time.sleep(0.18)
    require_focus(app, wid, force)
    key_press(["ctrl", "v"], app=app, wid=wid, force=force)
    time.sleep(0.3)
    if before is not None:
        try:
            subprocess.run(["wl-copy", "--"], input=before,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass
    print("pasted", len(text), "chars via clipboard")
    if enter:
        time.sleep(0.15)
        key_press(["Return"], app=app, wid=wid, force=force)


def key_press(keys, app=None, wid=None, force=False, repeat=1):
    """keys: 修饰键在前、主键在最后，例如 ['ctrl','shift','F10'] 或 ['Return']"""
    main = keys[-1]
    mods = [k for k in keys[:-1] if k.lower() in MODIFIERS]
    unknown = [k for k in keys[:-1] if k.lower() not in MODIFIERS]
    if unknown:
        die("不认识的修饰键: %s（可用 %s）" % (unknown, sorted(MODIFIERS)))
    for _ in range(repeat):
        require_focus(app, wid, force)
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


# ---------------------------------------------------------------- 鼠标 X11/XTEST（只留查询）

class X11:
    """XWayland 窗口信息与 XQueryPointer 查询；XTEST 坐标只对 X11 客户端有意义"""

    def __init__(self):
        import ctypes
        self.ctypes = ctypes
        try:
            self.xlib = ctypes.CDLL("libX11.so.6")
        except OSError as exc:
            die("libX11 不可用: %s" % exc)
        self.xlib.XOpenDisplay.restype = ctypes.c_void_p
        self.xlib.XOpenDisplay.argtypes = [ctypes.c_char_p]
        self.dpy = self.xlib.XOpenDisplay(None)
        if not self.dpy:
            die("XOpenDisplay 失败（DISPLAY=%r）" % os.environ.get("DISPLAY"))
        self.xlib.XDefaultRootWindow.restype = ctypes.c_ulong
        self.xlib.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
        self.root = self.xlib.XDefaultRootWindow(ctypes.c_void_p(self.dpy))
        self.ctypes = ctypes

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

def screenshot(path, crop=None, cursor=False, scale=None, output=None):
    if not have("grim"):
        die("grim 未安装")
    path = os.path.expanduser(path)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    args = ["grim"]
    if cursor:
        args.append("-c")
    if scale is not None:
        args += ["-s", str(scale)]
    if output:
        args += ["-o", output]
    args.append(path)
    p = run(args)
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
    for b in ("niri", "grim", "wtype", "wl-copy", "wl-paste", "gcc", "wayland-scanner", "pkg-config"):
        print("%-15s %s" % (b, "OK" if have(b) else "缺失"))
    print("uinput:", end=" ")
    try:
        fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
        os.close(fd)
        print("可写（仅作备用）")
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
            print("聚焦窗口: id=%s app=%r title=%r"
                  % (cur.get("id"), cur.get("app_id"), cur.get("title")))
    except SystemExit:
        print("niri IPC 不可用")
    print("== 虚拟指针 ==")
    try:
        print(pointer_run(["test"]))
    except SystemExit:
        print("不可用（检查 wayland-client / wayland-scanner / gcc）")
    print("== X11/XTEST ==")
    try:
        x = X11()
        print("XQueryPointer:", x.cursor(), "（仅 XWayland；Wayland 原生命中时可能失真）")
    except SystemExit:
        print("不可用（仅影响 xwin 查询与 X11 读数）")


# ---------------------------------------------------------------- main

USAGE = """desk.py <命令> [参数]

  verify                                   环境体检（niri / 输入 / 虚拟指针编译）
  outputs [--json]                         输出列表与逻辑几何
  state                                    当前聚焦窗口与工作区
  windows [--app A] [--json]               窗口列表
  focus --id N | --app A | --title T       聚焦窗口
  focus-ws N                               切工作区（N 为 idx）
  move-ws N [--id M] [--no-follow]         把窗口搬到工作区 N
  shot PATH [--crop x0,y0,x1,y1] [--cursor] [--scale N] [--output NAME]
                                           截图（--cursor 带光标，--scale 放大）
  mouse-move X Y --app A [--id N]          绝对移动（全局逻辑坐标）
  click X Y --app A [--id N] [--button left|middle|right]
                                           绝对点击（1/2/3 也可）
  drag X1 Y1 X2 Y2 --app A [--id N] [--button left|middle|right] [--steps N]
                                           按住拖动后松开（滑块/拖拽）
  scroll N --at X,Y --app A [--id N]       滚轮，正数向上负数向下
  type TEXT --app A [--id N] [--enter]     输入文本（非 ASCII 自动走剪贴板粘贴）
  paste TEXT --app A [--id N] [--enter]    强制剪贴板粘贴
  key 修饰... 主键 --app A [--id N] [--repeat N]
                                           快捷键，例: key ctrl shift F10 --app idea
  cursor [--source x11]                    读取上次 commanded 指针位置 / X11 读数
  xwin [--match 名称]                      列出 X11 窗口及其屏幕坐标（含几何）

注意  鼠标注入全部走 zwlr_virtual_pointer_manager_v1 v2，坐标是 1920x1080 全屏原像素
      未带 --app/--id 时默认拒绝注入，确认无误才加 --force
"""

VALUE_OPTS = {"app", "id", "button", "delay", "crop", "output", "scale",
              "repeat", "source", "at", "title", "steps"}
BOOL_OPTS = {"json", "enter", "force", "cursor", "no-follow"}


def parse(argv):
    opts = {}
    pos = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--":
            pos.extend(argv[i + 1:])
            break
        if a.startswith("--"):
            key = a[2:]
            if key in BOOL_OPTS:
                opts[key] = True
            elif key in VALUE_OPTS:
                if i + 1 >= len(argv):
                    die("参数 %s 缺值" % a)
                opts[key] = argv[i + 1]
                i += 1
            else:
                die("未知参数 %s" % a)
        else:
            pos.append(a)
        i += 1
    return opts, pos


def parse_int(v, name):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        die("%s 需要整数，收到 %r" % (name, v))


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help", "help"):
        print(USAGE)
        return
    cmd = sys.argv[1]
    opts, pos = parse(sys.argv[2:])

    if cmd == "verify":
        verify()
    elif cmd == "outputs":
        data = outputs()
        if opts.get("json"):
            print(json.dumps(data, ensure_ascii=False, indent=2))
        else:
            for name, o in data.items():
                lg = (o or {}).get("logical") or {}
                print("%-8s logical=%sx%s at (%s,%s) scale=%s transform=%s"
                      % (name, lg.get("width"), lg.get("height"), lg.get("x"), lg.get("y"),
                         lg.get("scale"), lg.get("transform")))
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
        w = find_window(opts.get("app"), parse_int(opts["id"], "--id") if opts.get("id") else None,
                        opts.get("title"))
        if not w:
            die("找不到窗口")
        niri("action", "focus-window", "--id", str(w["id"]))
        print("focused", w["id"], w.get("app_id"), repr(w.get("title")))
    elif cmd == "focus-ws":
        niri("action", "focus-workspace", str(pos[0]))
        print("workspace", pos[0])
    elif cmd == "move-ws":
        w = find_window(opts.get("app"), parse_int(opts["id"], "--id") if opts.get("id") else None,
                        opts.get("title"))
        if not w:
            die("找不到窗口")
        niri("action", "move-window-to-workspace", "--window-id", str(w["id"]),
             "--focus", "false" if opts.get("no-follow") else "true", str(pos[0]))
        print("moved", w["id"], "->ws", pos[0])
    elif cmd == "shot":
        print(screenshot(pos[0], opts.get("crop"), bool(opts.get("cursor")),
                         opts.get("scale"), opts.get("output")))
    elif cmd == "type":
        if not pos:
            die("缺少要输入的文本")
        type_text(pos[0], opts.get("app"), parse_int(opts["id"], "--id") if opts.get("id") else None,
                  bool(opts.get("force")), bool(opts.get("enter")), parse_int(opts.get("delay", 12), "--delay"))
        print("typed", len(pos[0]), "chars")
    elif cmd == "paste":
        if not pos:
            die("缺少要粘贴的文本")
        paste_text(pos[0], opts.get("app"), parse_int(opts["id"], "--id") if opts.get("id") else None,
                   bool(opts.get("force")), bool(opts.get("enter")))
    elif cmd == "key":
        key_press(pos, opts.get("app"), parse_int(opts["id"], "--id") if opts.get("id") else None,
                  bool(opts.get("force")), parse_int(opts.get("repeat", 1), "--repeat"))
        print("key", "+".join(pos))
    elif cmd == "mouse-move":
        if len(pos) < 2:
            die("缺少 X Y")
        pointer_op(parse_int(pos[0], "X"), parse_int(pos[1], "Y"),
                   opts.get("app"), parse_int(opts["id"], "--id") if opts.get("id") else None,
                   bool(opts.get("force")))
    elif cmd == "click":
        if len(pos) < 2:
            die("缺少 X Y")
        pointer_op(parse_int(pos[0], "X"), parse_int(pos[1], "Y"),
                   opts.get("app"), parse_int(opts["id"], "--id") if opts.get("id") else None,
                   bool(opts.get("force")), norm_button(opts.get("button")))
    elif cmd == "drag":
        if len(pos) < 4:
            die("缺少 X1 Y1 X2 Y2")
        x1, y1, x2, y2 = [parse_int(v, "坐标") for v in pos[:4]]
        win = require_focus(opts.get("app"),
                            parse_int(opts["id"], "--id") if opts.get("id") else None,
                            bool(opts.get("force")))
        out1, ow1, oh1, lx1, ly1 = output_for_point(x1, y1)
        out2, ow2, oh2, lx2, ly2 = output_for_point(x2, y2)
        if out1 != out2:
            die("拖动的起点和终点不在同一输出（%s / %s）" % (out1, out2))
        btn = norm_button(opts.get("button"))
        steps = parse_int(opts.get("steps", 20), "--steps")
        pointer_run(["--output", out1, "--extent", str(ow1), str(oh1),
                     "drag", str(lx1), str(ly1), str(lx2), str(ly2),
                     "--button", btn, "--steps", str(steps)])
        save_pointer_state(x2, y2, win)
        print("drag %d %d -> %d %d button=%s output=%s window=%s"
              % (x1, y1, x2, y2, btn, out1, win.get("id")))
    elif cmd == "scroll":
        if not pos or not opts.get("at"):
            die("用法: scroll N --at X,Y --app A")
        scroll_at(parse_int(pos[0], "N"), opts["at"], opts.get("app"),
                  parse_int(opts["id"], "--id") if opts.get("id") else None,
                  bool(opts.get("force")))
    elif cmd == "cursor":
        if opts.get("source") == "x11":
            x, y = X11().cursor()
            print("x11-only %d %d （Wayland 原生命中时可能失真）" % (x, y))
        elif os.path.exists(POINTER_STATE):
            try:
                with open(POINTER_STATE) as f:
                    state = json.load(f)
                age = time.time() - state.get("time", 0)
                print(json.dumps({"source": state.get("source"), "age_s": round(age, 1),
                                  "x": state.get("x"), "y": state.get("y"),
                                  "output": state.get("output"),
                                  "window_id": state.get("window_id")},
                                 ensure_ascii=False))
            except Exception as exc:
                die("指针状态文件读取失败: %s" % exc)
        else:
            print("unknown（还没有本工具发出的鼠标位置记录）")
    elif cmd == "xwin":
        wins = X11().windows_tree(opts.get("match"))
        for wid, name, x, y, w, h in wins:
            print("%-8s %-30s x=%4d y=%4d w=%4d h=%4d center=(%d,%d)"
                  % (hex(wid), name[:30], x, y, w, h, x + w // 2, y + h // 2))
    else:
        die("未知命令 %r（desk.py help 看用法）" % cmd)


if __name__ == "__main__":
    main()
