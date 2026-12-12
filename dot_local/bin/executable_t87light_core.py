#!/usr/bin/env python3
"""t87light_core — 狼途 T87 Ultra (0C45:80A1) 键盘灯效内核

协议来源：Lumo 1.2.6 实机报文逆向（2026-11-30），见 ~/MEMORY.md
    帧报文 65 字节
      00 AA 32 38 <偏移lo> <偏移hi> 00 <末包?01:00> 00 + 14 × [索引, 色, 色, 色]
      偏移 = 起始索引 × 4；112 个灯位分 8 包
    初始化：写 65 个 0x00，再写 00 AA 10 38（设备信息查询），随后持续推帧
    退出：停止推帧即可，键盘约 10 秒后回板载灯效

灯效算法参考：
    OpenRGBEffectsPlugin (RainbowWave / Visor / Comet / Breathing / StarryNight)
    WLED fx (Fire / Plasma / Aurora / Sparkle 的经典实现思路)
"""

import colorsys
import math
import os
import random
import struct
import time

VID, PID = 0x0C45, 0x80A1
LEDS = 112

# ---------------------------------------------------------------- 灯位表
# 来源：狼途官方网页驱动内置的 T87Ultra-USB 配置（VID 3141 / PID 0x80A1）
# 86 个键 + 26 个灯带灯珠 = 112 个灯位
KEY_INDEX = {
    0: "Esc", 1: "F1", 2: "F2", 3: "F3", 4: "F4", 5: "F5", 6: "F6", 7: "F7",
    8: "F8", 9: "F9", 10: "F10", 11: "F11", 12: "F12",
    16: "`", 17: "1", 18: "2", 19: "3", 20: "4", 21: "5", 22: "6", 23: "7",
    24: "8", 25: "9", 26: "0", 27: "-", 28: "=", 92: "Bksp",
    32: "Tab", 33: "Q", 34: "W", 35: "E", 36: "R", 37: "T", 38: "Y", 39: "U",
    40: "I", 41: "O", 42: "P", 43: "[", 44: "]", 60: "\\",
    13: "'", 48: "Caps", 49: "A", 50: "S", 51: "D", 52: "F", 53: "G", 54: "H", 55: "J",
    56: "K", 57: "L", 58: ";", 76: "Enter",
    64: "Shift", 65: "Z", 66: "X", 67: "C", 68: "V", 69: "B", 70: "N", 71: "M",
    72: ",", 73: ".", 74: "/", 75: "Shift",
    80: "Ctrl", 81: "Win", 82: "Alt", 83: "Space", 84: "Alt", 85: "Fn",
    86: "Menu", 87: "Ctrl",
    88: "←", 89: "↓", 90: "↑", 91: "→",
    99: "Print", 100: "Scroll", 102: "Pause",
    103: "Ins", 104: "Home", 105: "PgUp",
    106: "Del", 107: "End", 108: "PgDn",
}

# 未登记的空位（点不亮或与相邻键并联）；顶部灯箱是被动导光板，无独立灯珠
SPARE_LEDS = [13, 14, 15, 29, 30, 31, 45, 46, 47, 59, 61, 62, 63,
              77, 78, 79, 93, 94, 95, 96, 97, 98, 101, 109, 110, 111]
BAR_LEDS = []          # 灯箱不是独立灯珠，保留空列表以兼容旧引用

MAIN_LEDS = sorted(KEY_INDEX)          # 86 个键位
PER_PKT = 14
PKT_SIZE = 65
ORDER = "rgb"          # 实测：首字节是红

HIDIOCGRDESCSIZE = 0x80044801
HIDIOCGRDESC = 0x90044802


# ---------------------------------------------------------------- 设备

def find_device():
    """挑出灯控接口：厂商页 0xFF68 且带 64 字节输出报告的那个 hidraw"""
    import fcntl

    base = "/sys/class/hidraw"
    cands = []
    try:
        nodes = sorted(os.listdir(base))
    except OSError:
        nodes = []
    for node in nodes:
        try:
            uevent = open(f"{base}/{node}/device/uevent").read()
        except OSError:
            continue
        hid = ""
        for line in uevent.splitlines():
            if line.startswith("HID_ID="):
                hid = line.split("=", 1)[1].strip()
        parts = hid.split(":")
        if len(parts) != 3:
            continue
        try:
            if int(parts[1], 16) == VID and int(parts[2], 16) == PID:
                cands.append(f"/dev/{node}")
        except ValueError:
            continue

    for path in cands:
        try:
            fd = os.open(path, os.O_RDWR)
        except OSError:
            continue
        try:
            size = struct.unpack("i", fcntl.ioctl(fd, HIDIOCGRDESCSIZE, bytes(4)))[0]
            buf = bytearray(4 + size)
            buf[0:4] = struct.pack("I", size)
            fcntl.ioctl(fd, HIDIOCGRDESC, buf)
            desc = bytes(buf[4:4 + size])
        except OSError:
            desc = b""
        finally:
            os.close(fd)
        if b"\x06\x68\xff" in desc and b"\x95\x40\x75\x08\x91\x02" in desc:
            return path
    return cands[0] if cands else None


def pack_color(rgb, order=ORDER):
    ch = {"r": rgb[0], "g": rgb[1], "b": rgb[2]}
    return bytes(max(0, min(255, int(ch[c]))) for c in order)


def build_frame(colors, order=ORDER):
    out = []
    for start in range(0, LEDS, PER_PKT):
        pkt = bytearray(PKT_SIZE)
        pkt[0] = 0x00
        pkt[1] = 0xAA
        pkt[2] = 0x32
        pkt[3] = 0x38
        off = start * 4
        pkt[4] = off & 0xFF
        pkt[5] = (off >> 8) & 0xFF
        pkt[7] = 0x01 if start + PER_PKT >= LEDS else 0x00
        for i in range(PER_PKT):
            idx = start + i
            base = 9 + i * 4
            pkt[base] = idx & 0xFF
            c = colors[idx] if idx < len(colors) else (0, 0, 0)
            pkt[base + 1:base + 4] = pack_color(c, order)
        out.append(bytes(pkt))
    return out


class Panel:
    def __init__(self, path=None, order=ORDER, fps=30):
        self.path = path or find_device()
        if not self.path:
            raise RuntimeError("没找到键盘 (0C45:80A1)，检查是否插的是数据线")
        self.order = order
        self.delay = 1.0 / max(1, fps)
        self.fd = os.open(self.path, os.O_RDWR)
        self._init()

    def _init(self):
        self._write(bytes(PKT_SIZE))
        info = bytearray(PKT_SIZE)
        info[0], info[1], info[2], info[3] = 0x00, 0xAA, 0x10, 0x38
        info[7] = 0x01
        self._write(bytes(info))
        time.sleep(0.05)

    def _write(self, pkt):
        os.write(self.fd, pkt)

    def show(self, colors):
        for pkt in build_frame(colors, self.order):
            self._write(pkt)

    def close(self):
        try:
            os.close(self.fd)
        except OSError:
            pass


# ---------------------------------------------------------------- 工具

def hsv(h, s=1.0, v=1.0):
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, max(0.0, min(1.0, s)), max(0.0, min(1.0, v)))
    return (r * 255.0, g * 255.0, b * 255.0)


def clamp(v, lo=0.0, hi=255.0):
    return lo if v < lo else hi if v > hi else v


def hex2rgb(s):
    s = s.lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) != 6:
        raise ValueError("颜色要写成 ff0000 这种 6 位十六进制")
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


def rgb2hex(c):
    return "%02x%02x%02x" % (int(c[0]), int(c[1]), int(c[2]))


# ---------------------------------------------------------------- 灯效


def vnoise(x, y, t=0.0):
    """三线性平滑值噪声，够便宜，用来做云/极光/熔岩"""
    xi = math.floor(x); yi = math.floor(y); zi = math.floor(t)
    xf = x - xi; yf = y - yi; zf = t - zi
    u = xf * xf * (3 - 2 * xf)
    v = yf * yf * (3 - 2 * yf)
    w = zf * zf * (3 - 2 * zf)

    def h(i, j, k):
        n = (i * 374761393 + j * 668265263 + k * 1442695040888963407) & 0xFFFFFFFF
        n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
        return ((n ^ (n >> 16)) & 0xFFFF) / 65535.0

    x0 = int(xi); y0 = int(yi); z0 = int(zi)
    c000 = h(x0, y0, z0);       c100 = h(x0 + 1, y0, z0)
    c010 = h(x0, y0 + 1, z0);   c110 = h(x0 + 1, y0 + 1, z0)
    c001 = h(x0, y0, z0 + 1);   c101 = h(x0 + 1, y0, z0 + 1)
    c011 = h(x0, y0 + 1, z0 + 1); c111 = h(x0 + 1, y0 + 1, z0 + 1)
    x00 = c000 + (c100 - c000) * u
    x10 = c010 + (c110 - c010) * u
    x01 = c001 + (c101 - c001) * u
    x11 = c011 + (c111 - c011) * u
    y0v = x00 + (x10 - x00) * v
    y1v = x01 + (x11 - x01) * v
    return y0v + (y1v - y0v) * w


class Effect:
    """灯效基类：每帧返回长度 LEDS 的 [(r,g,b)]

    params 用来向界面声明可调参数，界面会自动生成滑杆：
        params = [{"key": "tail", "label": "拖尾", "lo": 4, "hi": 28, "default": 14}]
    效果代码里用 self.p["tail"] 读取当前值
    """

    name = "effect"
    label = "灯效"
    needs_color = False
    tint = ((255, 120, 60), (60, 120, 255))    # 图标渐变用
    params = []

    def __init__(self, color=(255, 120, 60), speed=1.0, brightness=100.0, params=None):
        self.color = color
        self.speed = max(0.05, speed)
        self.brightness = max(0.0, min(100.0, brightness))
        self.p = {d["key"]: d["default"] for d in self.params}
        if params:
            for k, v in params.items():
                if k in self.p:
                    try:
                        lo = next(d["lo"] for d in self.params if d["key"] == k)
                        hi = next(d["hi"] for d in self.params if d["key"] == k)
                        self.p[k] = max(lo, min(hi, v))
                    except (StopIteration, TypeError):
                        pass

    def apply_params(self, values):
        for d in self.params:
            k = d["key"]
            if k in values:
                try:
                    self.p[k] = max(d["lo"], min(d["hi"], values[k]))
                except (TypeError, ValueError):
                    pass

    def reset(self):
        pass

    def frame(self, t, dt):
        return [(0, 0, 0)] * LEDS

    # 亮度缩放
    def _scale(self, colors):
        k = self.brightness / 100.0
        if k >= 0.999:
            return [(clamp(r), clamp(g), clamp(b)) for r, g, b in colors]
        return [(clamp(r * k), clamp(g * k), clamp(b * k)) for r, g, b in colors]

    def _out(self, colors):
        return self._scale(colors)


class Off(Effect):
    name, label = "off", "关闭"


class Solid(Effect):
    name, label = "solid", "常亮"
    needs_color = True
    tint = ((255, 255, 255), (255, 255, 255))

    def frame(self, t, dt):
        return self._out([self.color] * LEDS)


class Breathe(Effect):
    name, label = "breathe", "呼吸"
    needs_color = True
    params = [{"key": "depth", "label": "深度", "lo": 10, "hi": 100, "default": 85}]

    def frame(self, t, dt):
        k = 0.5 - 0.5 * math.cos(t * self.speed * 1.6)
        k = 1.0 - self.p["depth"] / 100.0 * (1.0 - k)
        c = tuple(v * (0.15 + 0.85 * k) for v in self.color)
        return self._out([c] * LEDS)


class Heartbeat(Effect):
    name, label = "heartbeat", "心跳"
    needs_color = True

    def frame(self, t, dt):
        ph = (t * self.speed) % 1.2
        k = 0.0
        for center, gain in ((0.05, 1.0), (0.28, 0.65)):
            d = ph - center
            if 0 <= d < 0.18:
                k = max(k, gain * (1 - d / 0.18))
        c = tuple(v * (0.08 + 0.92 * k) for v in self.color)
        return self._out([c] * LEDS)


class Rainbow(Effect):
    name, label = "rainbow", "彩虹"
    tint = ((255, 0, 0), (255, 0, 255))

    def frame(self, t, dt):
        return self._out([hsv(i / LEDS) for i in range(LEDS)])


class RainbowFlow(Effect):
    name, label = "rainbow_flow", "彩虹流光"
    tint = ((255, 0, 0), (0, 255, 255))

    def frame(self, t, dt):
        s = t * self.speed * 0.22
        return self._out([hsv(i / LEDS - s) for i in range(LEDS)])


class Wave(Effect):
    name, label = "wave", "波浪"
    needs_color = True
    params = [{"key": "waves", "label": "波数", "lo": 1, "hi": 6, "default": 2}]

    def frame(self, t, dt):
        out = []
        for i in range(LEDS):
            k = 0.5 + 0.5 * math.sin(i / LEDS * math.tau * self.p["waves"]
                                    - t * self.speed * 3.0)
            out.append(tuple(v * (0.1 + 0.9 * k) for v in self.color))
        return self._out(out)


class Comet(Effect):
    name, label = "comet", "彗星"
    needs_color = True
    params = [{"key": "tail", "label": "拖尾", "lo": 4, "hi": 32, "default": 14}]

    def frame(self, t, dt):
        tail = self.p["tail"]
        head = (t * self.speed * 14.0) % (LEDS + tail)
        out = []
        for i in range(LEDS):
            d = head - i
            if 0 <= d < tail:
                k = (1 - d / tail) ** 1.7
                out.append(tuple(v * k for v in self.color))
            else:
                out.append((0, 0, 0))
        return self._out(out)


class Marquee(Effect):
    name, label = "marquee", "跑马灯"
    needs_color = True
    params = [{"key": "width", "label": "亮块", "lo": 1, "hi": 6, "default": 3},
              {"key": "period", "label": "周期", "lo": 3, "hi": 12, "default": 7}]

    def frame(self, t, dt):
        w = int(self.p["width"])
        per = int(self.p["period"])
        off = int(t * self.speed * 18) % per
        out = []
        for i in range(LEDS):
            out.append(self.color if (i + off) % per < w else (0, 0, 0))
        return self._out(out)


class Sparkle(Effect):
    name, label = "sparkle", "星光闪烁"
    tint = ((255, 255, 255), (120, 180, 255))

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.reset()

    def reset(self):
        self.sparks = []          # (idx, born, life, color)
        self.acc = 0.0

    def frame(self, t, dt):
        self.acc += dt * self.speed
        while self.acc > 0.035:
            self.acc -= 0.035
            if random.random() < 0.75:
                self.sparks.append((random.randrange(LEDS), t,
                                    random.uniform(0.35, 1.1),
                                    hsv(random.random() * 0.15 + 0.5, 0.35, 1.0)))
        out = [(6.0, 6.0, 10.0)] * LEDS
        keep = []
        for idx, born, life, col in self.sparks:
            age = t - born
            if age >= life:
                continue
            keep.append((idx, born, life, col))
            k = (1 - age / life) ** 2
            out[idx] = tuple(col[c] * k for c in range(3))
        self.sparks = keep
        return self._out(out)


class Fire(Effect):
    name, label = "fire", "烈焰"
    tint = ((255, 90, 0), (255, 220, 80))
    params = [{"key": "heat", "label": "火势", "lo": 20, "hi": 200, "default": 100}]

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.reset()

    def reset(self):
        self.heat = [0.0] * LEDS

    def frame(self, t, dt):
        h = self.heat
        # 冷却
        cool = 0.06 * dt * 60 * self.speed
        h[:] = [max(0.0, v - cool * (0.6 + random.random())) for v in h]
        # 底部加热
        for _ in range(max(1, int(3 * self.p["heat"] / 100))):
            h[random.randrange(max(1, LEDS // 8))] = min(1.0, h[random.randrange(LEDS // 8)] + 0.55)
        # 向上扩散
        for i in range(LEDS - 1, 0, -1):
            h[i] = (h[i] + h[i - 1] * 0.55) / 1.55
        out = []
        for v in h:
            v = clamp(v, 0, 1)
            if v < 0.35:
                out.append((v / 0.35 * 255, v * 40, 0))
            elif v < 0.75:
                k = (v - 0.35) / 0.4
                out.append((255, 60 + 170 * k, 0))
            else:
                k = (v - 0.75) / 0.25
                out.append((255, 230 + 25 * k, 120 * k))
        return self._out(out)


class Plasma(Effect):
    name, label = "plasma", "等离子"
    tint = ((120, 0, 255), (0, 255, 180))
    params = [{"key": "density", "label": "浓度", "lo": 6, "hi": 40, "default": 16}]

    def frame(self, t, dt):
        out = []
        for i in range(LEDS):
            x = i * self.p["density"] / 100.0
            v = (math.sin(x + t * self.speed) +
                 math.sin(x * 0.7 - t * self.speed * 1.3) +
                 math.sin(x * 0.35 + t * self.speed * 0.6))
            out.append(hsv((v + 3) / 6.0, 0.85, 0.95))
        return self._out(out)


class Cycle(Effect):
    name, label = "cycle", "色相循环"
    tint = ((255, 0, 0), (0, 0, 255))

    def frame(self, t, dt):
        c = hsv(t * self.speed * 0.12)
        return self._out([c] * LEDS)


class Gradient(Effect):
    name, label = "gradient", "渐变"
    needs_color = True

    def frame(self, t, dt):
        out = []
        s = t * self.speed * 0.3
        for i in range(LEDS):
            k = (i / LEDS + s) % 1.0
            k = k if k < 0.5 else 1 - k
            out.append(tuple(v * (0.25 + 1.5 * k) for v in self.color))
        return self._out(out)


class Aurora(Effect):
    name, label = "aurora", "极光"
    tint = ((60, 255, 180), (120, 90, 255))

    def frame(self, t, dt):
        out = []
        for i in range(LEDS):
            x = i * 0.09
            a = math.sin(x + t * self.speed * 0.8)
            b = math.sin(x * 1.7 - t * self.speed * 1.1)
            hue = 0.42 + 0.14 * a + 0.09 * b
            v = 0.35 + 0.65 * max(0.0, (a + b) / 2)
            out.append(hsv(hue, 0.75, v))
        return self._out(out)


class Sunrise(Effect):
    name, label = "sunrise", "日出"
    tint = ((255, 180, 60), (255, 60, 90))

    def frame(self, t, dt):
        ph = (t * self.speed * 0.08) % 1.0
        out = []
        for i in range(LEDS):
            k = i / LEDS
            d = abs(k - ph)
            warm = max(0.0, 1 - d * 3.2)
            hue = 0.92 - 0.16 * warm       # 红→橙
            out.append(hsv(hue, 0.85, 0.15 + 0.85 * warm))
        return self._out(out)


class Visor(Effect):
    """上下扫描：一条亮带上下移动（OpenRGBEffectsPlugin 的 Visor 思路）"""
    name, label = "visor", "扫描线"
    needs_color = True

    def frame(self, t, dt):
        ph = (t * self.speed * 0.5) % 2.0
        pos = ph if ph < 1 else 2 - ph
        out = []
        for i in range(LEDS):
            k = i / LEDS
            d = abs(k - pos)
            v = max(0.0, 1 - d * 6.0)
            out.append(tuple(c * v for c in self.color))
        return self._out(out)


# ------------------------------------------------ 扩展特效（第二批）

class RainbowBreathe(Effect):
    name, label = "rainbow_breathe", "彩虹呼吸"
    tint = ((255, 80, 160), (80, 200, 255))

    def frame(self, t, dt):
        k = 0.28 + 0.72 * (0.5 - 0.5 * math.cos(t * self.speed * 1.8))
        return self._out([hsv(i / LEDS, 0.9, k) for i in range(LEDS)])


class Chase(Effect):
    """剧场追光：亮暗相间的块滚动"""
    name, label = "chase", "追光"
    needs_color = True

    def frame(self, t, dt):
        off = int(t * self.speed * 16) % 6
        return self._out([self.color if (i + off) % 6 < 3 else (6, 6, 6)
                          for i in range(LEDS)])


class TwoColor(Effect):
    name, label = "twocolor", "双色对流"
    tint = ((60, 200, 255), (255, 90, 120))

    def frame(self, t, dt):
        a = self.color
        b = hsv(colorsys.rgb_to_hsv(*[c / 255 for c in a])[0] + 0.5)
        out = []
        for i in range(LEDS):
            k = (i / LEDS - t * self.speed * 0.35) % 1.0
            wave = 0.5 + 0.5 * math.cos(k * math.tau)
            out.append((a[c] * wave + b[c] * (1 - wave) for c in range(3)))
        return self._out(out)


class Wipe(Effect):
    name, label = "wipe", "扫光"
    needs_color = True

    def frame(self, t, dt):
        pos = (t * self.speed * 0.45) % 1.0
        out = []
        for i in range(LEDS):
            k = i / LEDS
            d = pos - k
            if d >= 0:
                v = 1.0 if d < 0.04 else 0.45
            else:
                v = 0.08
            out.append(tuple(c * v for c in self.color))
        return self._out(out)


class Meteors(Effect):
    name, label = "meteors", "流星雨"
    tint = ((255, 255, 255), (120, 170, 255))

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.reset()

    def reset(self):
        self.items = []
        for _ in range(5):
            self.items.append([random.uniform(0, LEDS), random.uniform(18, 42),
                               random.uniform(0.4, 1.0),
                               random.uniform(0.0, 0.16)])

    def frame(self, t, dt):
        step = dt * self.speed
        out = [(3, 3, 8)] * LEDS
        for m in self.items:
            m[0] = (m[0] + m[1] * step) % (LEDS + 16)
            hue = 0.55 + m[3]
            for d in range(12):
                pos = int(m[0]) - d
                if 0 <= pos < LEDS:
                    k = (1 - d / 12.0) ** 2 * m[2]
                    c = hsv(hue, 0.25, 1.0)
                    cur = out[pos]
                    out[pos] = (max(cur[0], c[0] * k), max(cur[1], c[1] * k),
                                max(cur[2], c[2] * k))
        return self._out(out)


class Fireworks(Effect):
    name, label = "fireworks", "烟花"
    tint = ((255, 200, 80), (255, 60, 140))

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.reset()

    def reset(self):
        self.bursts = []
        self.next_at = 0.0

    def frame(self, t, dt):
        if t >= self.next_at:
            self.bursts.append((random.randrange(LEDS), t,
                                random.uniform(0.7, 1.2), hsv(random.random())))
            self.next_at = t + random.uniform(0.35, 0.9) / self.speed
        out = [(2, 2, 6)] * LEDS
        keep = []
        for center, born, life, col in self.bursts:
            age = t - born
            if age >= life:
                continue
            keep.append((center, born, life, col))
            radius = age / life * LEDS * 0.5
            k = (1 - age / life) ** 1.5
            for i in range(LEDS):
                d = abs(i - center)
                if abs(d - radius) < 2.5:
                    cur = out[i]
                    out[i] = (max(cur[0], col[0] * k), max(cur[1], col[1] * k),
                              max(cur[2], col[2] * k))
        self.bursts = keep
        return self._out(out)


class Ripple(Effect):
    name, label = "ripple", "涟漪"
    tint = ((120, 255, 220), (60, 120, 255))

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.reset()

    def reset(self):
        self.ripples = []
        self.next_at = 0.0

    def frame(self, t, dt):
        if t >= self.next_at:
            self.ripples.append((random.randrange(LEDS), t, random.uniform(1.2, 2.2),
                                 hsv(random.random(), 0.75, 1.0)))
            self.next_at = t + random.uniform(0.5, 1.4) / self.speed
        out = [(2, 4, 8)] * LEDS
        keep = []
        for center, born, life, col in self.ripples:
            age = t - born
            if age >= life:
                continue
            keep.append((center, born, life, col))
            radius = age / life * LEDS
            k = (1 - age / life) ** 1.2
            for i in range(LEDS):
                if abs(abs(i - center) - radius) < 1.6:
                    out[i] = (col[0] * k, col[1] * k, col[2] * k)
        self.ripples = keep
        return self._out(out)


class Lightning(Effect):
    name, label = "lightning", "闪电"
    tint = ((230, 240, 255), (140, 160, 255))

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.reset()

    def reset(self):
        self.pattern = [(0, 0, 0)] * LEDS
        self.until = 0.0
        self.next_at = 0.3

    def frame(self, t, dt):
        if t >= self.next_at:
            self.pattern = [(0, 0, 0)] * LEDS
            base = random.randrange(LEDS - 30)
            for _ in range(random.randint(4, 10)):
                start = base + random.randrange(26)
                for i in range(start, min(LEDS, start + random.randint(2, 9))):
                    v = random.uniform(0.6, 1.0)
                    self.pattern[i] = (v * 235, v * 242, 255)
            self.until = t + random.uniform(0.05, 0.12)
            self.next_at = t + random.uniform(0.6, 2.4) / self.speed
        if t < self.until:
            return self._out([(c[0] * 0.9, c[1] * 0.9, c[2]) for c in self.pattern])
        return self._out([(c[0] * 0.06, c[1] * 0.06, c[2] * 0.1) for c in self.pattern])


class Bubbles(Effect):
    name, label = "bubbles", "气泡"
    tint = ((120, 220, 255), (200, 160, 255))

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.reset()

    def reset(self):
        self.items = []

    def frame(self, t, dt):
        if len(self.items) < 9 and random.random() < dt * 4 * self.speed:
            self.items.append([random.uniform(0, LEDS), random.uniform(-1, 1),
                               random.uniform(0.35, 1.0), random.uniform(0, 6.28),
                               hsv(random.uniform(0.45, 0.62), 0.5, 1.0)])
        out = [(2, 6, 10)] * LEDS
        keep = []
        for b in self.items:
            b[2] -= dt * 0.35
            b[3] += dt * 2.0
            pos = b[0] + math.sin(b[3]) * 1.6
            if b[2] <= 0:
                continue
            keep.append(b)
            i = int(pos) % LEDS
            out[i] = tuple(c * b[2] for c in b[4])
        self.items = keep
        return self._out(out)


class Juggle(Effect):
    name, label = "juggle", "抛球"
    tint = ((255, 120, 60), (90, 200, 255))

    def frame(self, t, dt):
        out = [(2, 2, 6)] * LEDS
        for k in range(3):
            pos = (math.sin(t * self.speed * 1.3 + k * math.tau / 3) * 0.5 + 0.5) * (LEDS - 1)
            i = int(pos)
            out[i] = hsv(k / 3.0)
            if i + 1 < LEDS:
                out[i + 1] = tuple(v * 0.35 for v in hsv(k / 3.0))
        return self._out(out)


class Sinelon(Effect):
    name, label = "sinelon", "光点往返"
    needs_color = True

    def frame(self, t, dt):
        pos = (math.sin(t * self.speed * 1.1) * 0.5 + 0.5) * (LEDS - 1)
        out = []
        for i in range(LEDS):
            d = abs(i - pos)
            k = max(0.0, 1 - d / 9.0) ** 2
            out.append(tuple(c * k for c in self.color))
        return self._out(out)


class Starry(Effect):
    name, label = "starry", "星空"
    tint = ((255, 255, 255), (150, 170, 255))

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.reset()

    def reset(self):
        self.stars = [[random.randrange(LEDS), random.uniform(0, math.tau),
                       random.uniform(0.6, 2.2), random.uniform(0.4, 1.0)]
                      for _ in range(28)]

    def frame(self, t, dt):
        out = [(2, 3, 9)] * LEDS
        for idx, ph, spd, gain in self.stars:
            v = (0.5 + 0.5 * math.sin(t * spd * self.speed + ph)) ** 2 * gain
            out[idx] = (v * 255, v * 250, v * 235)
        return self._out(out)


class Noise(Effect):
    """流云：一维平滑随机场向一侧漂移"""
    name, label = "noise", "流云"
    tint = ((120, 200, 255), (200, 150, 255))

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.reset()

    def reset(self):
        self.field = [random.random() for _ in range(LEDS)]

    def frame(self, t, dt):
        f = self.field
        nh = [random.random() for _ in range(LEDS)]
        for _ in range(int(6 * self.speed)):
            f = [(f[i] * 0.72 + f[(i - 1) % LEDS] * 0.14 + f[(i + 1) % LEDS] * 0.14)
                 for i in range(LEDS)]
        shift = int(t * self.speed * 22) % LEDS
        out = []
        for i in range(LEDS):
            v = f[(i + shift) % LEDS]
            hue = 0.52 + 0.16 * (v - 0.5) * 2
            out.append(hsv(hue, 0.55, 0.15 + 0.85 * v))
        return self._out(out)


class Stack(Effect):
    name, label = "stack", "层叠"
    tint = ((255, 180, 90), (255, 80, 160))

    def frame(self, t, dt):
        out = []
        base = int(t * self.speed * 10) % LEDS
        for i in range(LEDS):
            d = (i - base) % LEDS
            band = d // 14
            out.append(hsv((band * 0.13) % 1.0, 0.75, 0.85 if d % 14 < 12 else 0.25))
        return self._out(out)


class Mosaic(Effect):
    name, label = "mosaic", "马赛克"
    tint = ((90, 200, 255), (255, 200, 90))

    def frame(self, t, dt):
        blk = 7
        out = []
        for i in range(LEDS):
            b = i // blk
            hue = (b * 0.07 + t * self.speed * 0.12) % 1.0
            v = 0.45 + 0.5 * math.sin(t * self.speed * 2 + b * 0.9)
            out.append(hsv(hue, 0.7, 0.25 + 0.7 * v))
        return self._out(out)


class Scroll(Effect):
    name, label = "scroll", "滚屏"
    tint = ((255, 220, 120), (120, 220, 255))

    def frame(self, t, dt):
        pat = [1, 0, 1, 1, 0, 0, 1, 0, 1, 0, 0, 1]
        sh = int(t * self.speed * 20) % len(pat)
        out = []
        for i in range(LEDS):
            on = pat[(i + sh) % len(pat)]
            out.append(hsv(i / LEDS * 0.5 + 0.45, 0.55, 1.0) if on
                       else (3, 3, 6))
        return self._out(out)


EFFECTS = {c.name: c for c in (
    Off, Solid, Breathe, Heartbeat, Cycle, Gradient, Rainbow, RainbowBreathe,
    RainbowFlow, Wave, Comet, Marquee, Visor, Chase, TwoColor, Wipe, Meteors,
    Fireworks, Ripple, Lightning, Bubbles, Juggle, Sinelon, Starry, Noise,
    Stack, Mosaic, Scroll, Sparkle, Fire, Plasma, Aurora, Sunrise,
)}

GROUPS = [
    ("基础", [Off, Solid, Breathe, Heartbeat, Cycle, Gradient, Rainbow, RainbowBreathe]),
    ("流动", [RainbowFlow, Wave, Comet, Marquee, Visor, Chase, TwoColor, Wipe,
              Sinelon, Scroll]),
    ("动感", [Meteors, Fireworks, Ripple, Lightning, Bubbles, Juggle, Sparkle,
              Fire, Plasma]),
    ("氛围", [Aurora, Sunrise, Starry, Noise, Stack, Mosaic]),
]

ORDERED = [c for _, group in GROUPS for c in group]


# ---------------------------------------------------------------- 插件

PLUGIN_DIR = os.path.expanduser("~/.local/share/t87light/effects")


def load_plugins(directory=None):
    """加载插件目录里的灯效类

    每个 .py 文件里定义继承 Effect 的类即可（见 EFFECT-PROMPT.md）
    返回 (类列表, 错误列表)
    """
    import importlib.util

    directory = directory or PLUGIN_DIR
    found, errors, names = [], [], set(EFFECTS)
    if not os.path.isdir(directory):
        return found, errors
    for fn in sorted(os.listdir(directory)):
        if not fn.endswith(".py") or fn.startswith("_"):
            continue
        path = os.path.join(directory, fn)
        modname = "t87_plugin_" + fn[:-3].replace("-", "_")
        try:
            spec = importlib.util.spec_from_file_location(modname, path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
        except Exception as e:                     # 插件炸了不能拖垮主程序
            errors.append(f"{fn}: {type(e).__name__}: {e}")
            continue
        for obj in list(vars(mod).values()):
            if (isinstance(obj, type) and issubclass(obj, Effect)
                    and obj is not Effect and obj.__module__ == modname):
                name = getattr(obj, "name", "")
                if not isinstance(name, str) or not name:
                    errors.append(f"{fn}: {obj.__name__} 缺 name")
                    continue
                if name in names:
                    errors.append(f"{fn}: name 重复 {name}")
                    continue
                if not getattr(obj, "label", ""):
                    obj.label = name
                if not getattr(obj, "tint", None):
                    obj.tint = ((200, 200, 200), (120, 120, 120))
                names.add(name)
                found.append(obj)
    return found, errors


# ---------------------------------------------------------------- 布局
# 单位 u：主键区每行 15u，导航区在右侧，灯带横跨顶部
_ROWS = [
    [(0, "Esc", 1), (None, "", 1), (1, "F1", 1), (2, "F2", 1), (3, "F3", 1), (4, "F4", 1),
     (None, "", .5), (5, "F5", 1), (6, "F6", 1), (7, "F7", 1), (8, "F8", 1), (None, "", .5),
     (9, "F9", 1), (10, "F10", 1), (11, "F11", 1), (12, "F12", 1)],
    [(16, "`", 1), (17, "1", 1), (18, "2", 1), (19, "3", 1), (20, "4", 1), (21, "5", 1),
     (22, "6", 1), (23, "7", 1), (24, "8", 1), (25, "9", 1), (26, "0", 1), (27, "-", 1),
     (28, "=", 1), (92, "Bksp", 2)],
    [(32, "Tab", 1.5), (33, "Q", 1), (34, "W", 1), (35, "E", 1), (36, "R", 1), (37, "T", 1),
     (38, "Y", 1), (39, "U", 1), (40, "I", 1), (41, "O", 1), (42, "P", 1), (43, "[", 1),
     (44, "]", 1), (60, "\\", 1.5)],
    [(48, "Caps", 1.75), (49, "A", 1), (50, "S", 1), (51, "D", 1), (52, "F", 1), (53, "G", 1),
     (54, "H", 1), (55, "J", 1), (56, "K", 1), (57, "L", 1), (58, ";", 1), (13, "'", 1), (76, "Enter", 2.25)],
    [(64, "Shift", 2.25), (65, "Z", 1), (66, "X", 1), (67, "C", 1), (68, "V", 1), (69, "B", 1),
     (70, "N", 1), (71, "M", 1), (72, ",", 1), (73, ".", 1), (74, "/", 1), (75, "Shift", 2.75)],
    [(80, "Ctrl", 1.25), (81, "Win", 1.25), (82, "Alt", 1.25), (83, "Space", 6.25),
     (84, "Alt", 1.25), (85, "Fn", 1.25), (86, "Menu", 1.25), (87, "Ctrl", 1.25)],
]

_NAV = [
    (99, "Print", 0, 0), (100, "Scrl", 1, 0), (102, "Paus", 2, 0),
    (103, "Ins", 0, 1), (104, "Home", 1, 1), (105, "PgUp", 2, 1),
    (106, "Del", 0, 2), (107, "End", 1, 2), (108, "PgDn", 2, 2),
    (90, "↑", 1, 3.55), (88, "←", 0, 4.5), (89, "↓", 1, 4.5), (91, "→", 2, 4.5),
]

LAYOUT_X0_NAV = 15.45
LAYOUT_W = LAYOUT_X0_NAV + 3.0     # 18.45u
LAYOUT_H = 5.5                      # 主块 6 行，导航到 5.4u
BAR_Y = -0.55                       # 灯带位于顶部

LAYOUT = []          # (idx, label, x_u, y_u, w_u, h_u)

for _r, _row in enumerate(_ROWS):
    _x = 0.0
    for _idx, _label, _w in _row:
        if _idx is not None:
            LAYOUT.append((_idx, _label, _x, float(_r), _w, 1.0))
        _x += _w

for _idx, _label, _cx, _cy in _NAV:
    _h = 0.85 if _cy > 3 else 1.0
    LAYOUT.append((_idx, _label, LAYOUT_X0_NAV + _cx, _cy, 1.0, _h))



# 每颗灯的中心坐标（单位 u），供灯效做空间计算
LED_POS = {}
for _idx, _label, _x, _y, _w, _h in LAYOUT:
    LED_POS[_idx] = (_x + _w * 0.5, _y + _h * 0.5)

# 空位没有自己的键，位置借给相邻的 ' 键，保证灯效按 112 颗遍历不缺坐标
for _sp in SPARE_LEDS:
    LED_POS.setdefault(_sp, LED_POS.get(13, (7.0, 3.0)))

BAR_SET = set()




# ---------------------------------------------------------------- 按键反应
# HID 键盘 usage → 灯位索引（来自官方配置的 keyCode/value 对应关系）
USAGE_TO_LED = {4: 49, 5: 69, 6: 67, 7: 51, 8: 35, 9: 52, 10: 53, 11: 54, 12: 40, 13: 55, 14: 56, 15: 57, 16: 71, 17: 70, 18: 41, 19: 42, 20: 33, 21: 36, 22: 50, 23: 37, 24: 39, 25: 68, 26: 34, 27: 66, 28: 38, 29: 65, 30: 17, 31: 18, 32: 19, 33: 20, 34: 21, 35: 22, 36: 23, 37: 24, 38: 25, 39: 26, 40: 76, 41: 0, 42: 92, 43: 32, 44: 83, 45: 27, 46: 28, 49: 60, 51: 58, 52: 59, 53: 16, 54: 72, 55: 73, 56: 74, 57: 48, 58: 1, 59: 2, 60: 3, 61: 4, 62: 5, 63: 6, 64: 7, 65: 8, 66: 9, 67: 10, 68: 11, 69: 12, 70: 99, 71: 100, 72: 102, 73: 103, 74: 104, 75: 105, 76: 106, 77: 107, 78: 108, 79: 91, 80: 88, 81: 89, 82: 90, 101: 86, 175: 85, 224: 80, 225: 64, 226: 82, 227: 81, 228: 87, 229: 75, 230: 84}

# ---------------------------------------------------------------- 按键反应
def find_keyboard_events():
    """找这把键盘所有可能上报按键的 evdev 设备（有的型号按键报在非 Keyboard 节点上）"""
    import glob
    out = []
    for ev in sorted(glob.glob("/dev/input/event*")):
        base = os.path.basename(ev)
        try:
            name = open(f"/sys/class/input/{base}/device/name").read().strip()
        except OSError:
            continue
        nu = name.upper()
        if "T87" not in nu and "LANGTU" not in nu:
            continue
        if "MOUSE" in nu or "CONSUMER" in nu or "SYSTEM" in nu:
            continue
        try:
            caps = open(f"/sys/class/input/{base}/device/capabilities/key").read().split()
            bits = sum(bin(int(h, 16)).count("1") for h in caps)
        except OSError:
            bits = 0
        if bits >= 20:
            out.append((ev, bits))
    out.sort(key=lambda x: -x[1])
    return [ev for ev, _ in out]


# evdev 键码 → 灯位索引（按标准命名表生成，勿手改）
EVDEV_TO_LED = {1: 0, 2: 17, 3: 18, 4: 19, 5: 20, 6: 21, 7: 22, 8: 23, 9: 24, 10: 25, 11: 26, 12: 27, 13: 28, 14: 92, 15: 32, 16: 33, 17: 34, 18: 35, 19: 36, 20: 37, 21: 38, 22: 39, 23: 40, 24: 41, 25: 42, 26: 43, 27: 44, 28: 76, 29: 80, 30: 49, 31: 50, 32: 51, 33: 52, 34: 53, 35: 54, 36: 55, 37: 56, 38: 57, 39: 58, 40: 13, 41: 16, 42: 64, 43: 60, 44: 65, 45: 66, 46: 67, 47: 68, 48: 69, 49: 70, 50: 71, 51: 72, 52: 73, 53: 74, 54: 75, 56: 82, 57: 83, 58: 48, 59: 1, 60: 2, 61: 3, 62: 4, 63: 5, 64: 6, 65: 7, 66: 8, 67: 9, 68: 10, 70: 100, 87: 11, 88: 12, 97: 87, 99: 99, 100: 84, 102: 104, 103: 90, 104: 105, 105: 88, 106: 91, 107: 107, 108: 89, 109: 108, 110: 103, 111: 106, 119: 102, 125: 81, 139: 86, 464: 85}


class KeyReader:
    """后台读取按键（可能多个节点），把按下的键映射成灯位"""

    def __init__(self, nodes=None, on_press=None):
        import threading
        self.nodes = nodes if nodes is not None else find_keyboard_events()
        self.on_press = on_press
        self.pressed = {}
        self._stop = False
        self._thread = None
        if self.nodes:
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()

    @property
    def node(self):
        return ",".join(self.nodes) if self.nodes else None

    def _open_all(self):
        fds = []
        for ev in list(self.nodes):
            try:
                fds.append(os.open(ev, os.O_RDONLY | os.O_NONBLOCK))
            except OSError:
                pass
        return fds

    def _run(self):
        import select
        import struct
        fds = self._open_all()
        try:
            while not self._stop:
                if not fds:
                    # 键盘重新枚举后老节点全失效，重新找一遍，否则按键监听永久哑掉
                    time.sleep(1.0)
                    found = find_keyboard_events()
                    if found:
                        self.nodes = found
                    fds = self._open_all()
                    continue
                try:
                    r, _, _ = select.select(fds, [], [], 0.2)
                except (OSError, ValueError):
                    time.sleep(0.2)
                    continue
                for fd in r:
                    try:
                        data = os.read(fd, 24 * 64)
                    except OSError:
                        data = b""
                    if not data:
                        # 设备消失后 select 会永远把这个 fd 报成可读，不摘掉就是 100% 忙等吃满一核
                        try:
                            fds.remove(fd)
                        except ValueError:
                            pass
                        try:
                            os.close(fd)
                        except OSError:
                            pass
                        continue
                    now = time.time()
                    for off in range(0, len(data) - 23, 24):
                        _s, _us, etype, code, value = struct.unpack_from("llHHi", data, off)
                        if etype != 1 or value == 0:
                            continue
                        led = EVDEV_TO_LED.get(code)
                        if led is not None:
                            self.pressed[led] = now
                            if self.on_press:
                                try:
                                    self.on_press(led)
                                except Exception:
                                    pass
        finally:
            for fd in fds:
                try:
                    os.close(fd)
                except OSError:
                    pass

    def close(self):
        self._stop = True


def key_flash_for(effect, cfg):
    """按键闪光颜色：auto 时用灯效自带的 key_flash，否则用配置色"""
    c = cfg.get("key_color", "auto")
    if not c or c == "auto":
        return tuple(getattr(effect, "key_flash", (255, 255, 255))), \
               float(getattr(effect, "key_boost", 0.85))
    return hex2rgb(c), 0.85


def apply_key_overlay(colors, reader, rgb=(255, 255, 255), fade=0.45, boost=0.85):
    """把按下的键叠加到当前帧上（就地修改）"""
    if not reader:
        return colors
    now = time.time()
    for led, ts in list(reader.pressed.items()):
        age = now - ts
        if age >= fade:
            reader.pressed.pop(led, None)
            continue
        k = (1.0 - age / fade) ** 1.7 * boost
        if k <= 0.01 or led >= len(colors):
            continue
        pr, pg, pb = colors[led]
        colors[led] = (int(pr * (1 - k) + rgb[0] * k),
                       int(pg * (1 - k) + rgb[1] * k),
                       int(pb * (1 - k) + rgb[2] * k))
    return colors


PLUGINS, PLUGIN_ERRORS = load_plugins()
if PLUGINS:
    GROUPS.append(("扩展", PLUGINS))
    ORDERED.extend(PLUGINS)
    EFFECTS.update({c.name: c for c in PLUGINS})
