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

class Effect:
    """灯效基类：每帧返回长度 LEDS 的 [(r,g,b)]"""

    name = "effect"
    label = "灯效"
    needs_color = False
    tint = ((255, 120, 60), (60, 120, 255))    # 图标渐变用

    def __init__(self, color=(255, 120, 60), speed=1.0, brightness=100.0):
        self.color = color
        self.speed = max(0.05, speed)
        self.brightness = max(0.0, min(100.0, brightness))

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

    def frame(self, t, dt):
        k = 0.5 - 0.5 * math.cos(t * self.speed * 1.6)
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

    def frame(self, t, dt):
        out = []
        for i in range(LEDS):
            k = 0.5 + 0.5 * math.sin(i / LEDS * math.tau * 2 - t * self.speed * 3.0)
            out.append(tuple(v * (0.1 + 0.9 * k) for v in self.color))
        return self._out(out)


class Comet(Effect):
    name, label = "comet", "彗星"
    needs_color = True

    def frame(self, t, dt):
        head = (t * self.speed * 14.0) % (LEDS + 14)
        out = []
        for i in range(LEDS):
            d = head - i
            if 0 <= d < 14:
                k = (1 - d / 14.0) ** 1.7
                out.append(tuple(v * k for v in self.color))
            else:
                out.append((0, 0, 0))
        return self._out(out)


class Marquee(Effect):
    name, label = "marquee", "跑马灯"
    needs_color = True

    def frame(self, t, dt):
        off = int(t * self.speed * 18) % 7
        out = []
        for i in range(LEDS):
            out.append(self.color if (i + off) % 7 < 3 else (0, 0, 0))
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
        for _ in range(3):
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

    def frame(self, t, dt):
        out = []
        for i in range(LEDS):
            x = i * 0.16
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


EFFECTS = {c.name: c for c in (
    Off, Solid, Breathe, Heartbeat, Rainbow, RainbowFlow, Wave, Comet,
    Marquee, Sparkle, Fire, Plasma, Cycle, Gradient, Aurora, Sunrise, Visor,
)}

ORDERED = [Off, Solid, Breathe, Heartbeat, Cycle, Gradient, Rainbow,
           RainbowFlow, Wave, Comet, Marquee, Visor, Sparkle, Fire, Plasma,
           Aurora, Sunrise]
