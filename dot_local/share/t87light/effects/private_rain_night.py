"""雨夜积水 · 涟漪型雨效

方案要点（与用户讨论定稿）
    主键区 16 列 × 6 行，索引 x = i%16, y = i//16（0..86）
    导航区 87..111 只做「远处水面反光」：延迟、极暗、不出现独立涟漪
    底色是被水淹没的整面慢流，亮度约 30%
    雨点稀疏（1~2 秒一颗），同时最多 3 个涟漪，圆形扩散
    每 20~40 秒一次远雷，整面极暗冷白闪一下
颜色跟随界面色盘：底色用深版，涟漪与落点用亮版
"""

import math
import random

from t87light_core import Effect, LEDS, clamp, LED_POS, BAR_SET, SPARE_LEDS

SPARE_SET = frozenset(SPARE_LEDS)
NAV_SET = frozenset(i for i, (px, _py) in LED_POS.items() if px > 15.4 and i not in BAR_SET)
KEY_SET = frozenset(i for i in range(LEDS) if i not in BAR_SET)

GRID_W = 16          # 每行 16 颗
MAIN_END = 87        # 0..86 主键区
NAV_START = 87       # 87..111 导航区
ROW_ASPECT = 1.35    # 行距比列距大（键更宽），算圆时把 dy 放大
MAX_RIPPLES = 3
NAV_REFLECT_DELAY = 0.50
NAV_LEVEL = 0.18


def hsv(h, s, v):
    h = h % 1.0
    s = clamp(s, 0.0, 1.0)
    v = clamp(v, 0.0, 1.0)
    i = int(h * 6.0)
    f = h * 6.0 - i
    p = v * (1.0 - s) * 255.0
    q = v * (1.0 - f * s) * 255.0
    t = v * (1.0 - (1.0 - f) * s) * 255.0
    vv = v * 255.0
    i %= 6
    return ((vv, t, p), (q, vv, p), (p, vv, t),
            (p, q, vv), (t, p, vv), (vv, p, q))[i]


def rgb_to_hsv(r, g, b):
    r, g, b = r / 255.0, g / 255.0, b / 255.0
    mx, mn = max(r, g, b), min(r, g, b)
    df = mx - mn
    if df <= 1e-6:
        h = 0.0
    elif mx == r:
        h = (((g - b) / df) % 6.0) / 6.0
    elif mx == g:
        h = (((b - r) / df) + 2.0) / 6.0
    else:
        h = (((r - g) / df) + 4.0) / 6.0
    s = 0.0 if mx <= 1e-6 else df / mx
    return h, s, mx


class RainNight(Effect):
    name = "rain_night"
    label = "雨夜积水"
    needs_color = True
    tint = ((60, 150, 255), (150, 110, 255))
    params = [
        {"key": "rain", "label": "雨量", "lo": 20, "hi": 300, "default": 100},
        {"key": "ripple", "label": "涟漪", "lo": 40, "hi": 200, "default": 100},
        {"key": "water", "label": "水亮度", "lo": 10, "hi": 150, "default": 100},
        {"key": "thunder", "label": "雷频", "lo": 0, "hi": 200, "default": 100},
        {"key": "nav", "label": "导航区", "lo": 0, "hi": 200, "default": 100},
        {"key": "keyrip", "label": "按键水花", "lo": 0, "hi": 200, "default": 120},
    ]
    key_flash = (200, 236, 255)
    key_boost = 0.80

    # ---------------------------------------------------------- 状态

    def reset(self):
        self._t = 0.0
        self._ripples = []          # [cx, cy, age, life, speed, strength, width, hue_off]
        self._next_drop = random.uniform(0.3, 1.2)
        self._last_pos = (-99, -99)

        self._glow = [[0.0, 0.0, 0.0] for _ in range(LEDS)]
        self._buf = [(0.0, 0.0, 0.0)] * LEDS

        self._nav_drops = []        # 导航区独立小雨滴
        self._next_nav_drop = random.uniform(1.0, 3.5)
        self._hist = []             # (t, activity) 供导航区延迟反光
        self._activity = 0.0

        self._thunder_in = random.uniform(12.0, 26.0)
        self._thunder_age = -1.0
        self._thunder_dur = 0.7
        self._thunder_amp = 0.0

        self._color_key = None
        self._base_h = 0.57
        self._base_s = 0.85
        self._white = 0.0

    # ---------------------------------------------------------- 工具

    def _sync_color(self):
        col = getattr(self, "color", (60, 150, 255))
        try:
            key = (int(col[0]), int(col[1]), int(col[2]))
        except Exception:
            key = (60, 150, 255)
        if key == self._color_key:
            return
        self._color_key = key
        h, s, v = rgb_to_hsv(*key)
        if v <= 0.02:                      # 纯黑时退回默认水色
            h, s = 0.57, 0.55
        self._base_h = h
        self._base_s = clamp(s, 0.0, 0.95)              # 跟随色盘, 不再强行染色
        self._white = clamp(1.0 - s * 1.2, 0.0, 1.0)     # 越白越需要提亮

    def _spawn(self):
        for _ in range(6):
            cx = random.uniform(0.6, GRID_W - 1.6)
            cy = random.uniform(0.4, 5.2)
            if math.hypot(cx - self._last_pos[0],
                          (cy - self._last_pos[1]) * ROW_ASPECT) > 4.2:
                break
        self._last_pos = (cx, cy)

        big = random.random() < 0.28
        self._ripples.append([
            cx, cy,
            0.0,
            random.uniform(2.1, 2.9) if big else random.uniform(1.5, 2.2),
            (random.uniform(4.6, 5.8) if big else random.uniform(3.4, 4.6))
            * (self.p["ripple"] / 100.0),
            random.uniform(0.85, 1.0) if big else random.uniform(0.6, 0.8),
            random.uniform(0.85, 1.15),
            random.uniform(-0.05, 0.05),
        ])
        if len(self._ripples) > MAX_RIPPLES:
            self._ripples.pop(0)

    def _thunder(self, dt):
        if self._thunder_age < 0:
            self._thunder_in -= dt
            if self._thunder_in <= 0:
                self._thunder_age = 0.0
                self._thunder_dur = random.uniform(0.55, 0.85)
                self._thunder_amp = random.uniform(0.09, 0.14)
                self._thunder_in = random.uniform(20.0, 40.0)
            return 0.0
        self._thunder_age += dt
        p = self._thunder_age / self._thunder_dur
        if p >= 1.0:
            self._thunder_age = -1.0
            return 0.0
        if p < 0.18:
            env = p / 0.18
        elif p < 0.30:
            env = 0.25
        elif p < 0.60:
            env = 0.25 + 0.75 * math.sin((p - 0.30) / 0.30 * math.pi)
        else:
            env = 0.25 * math.exp(-(p - 0.60) * 9.0)
        return env * self._thunder_amp

    # ---------------------------------------------------------- 主循环

    def spawn_at(self, led, strength=1.0):
        """按键反应：在该键的位置落一颗涟漪"""
        pos = LED_POS.get(led)
        if not pos or led in SPARE_SET:
            return False
        kk = (self.p.get("keyrip", 120) if hasattr(self, "p") else 120) / 100.0
        if kk <= 0.02:
            return False
        x, y = pos
        self._ripples.append([
            x, y,
            0.0,
            random.uniform(1.4, 1.9),
            random.uniform(3.2, 4.0) * (self.p["ripple"] / 100.0),
            0.62 * strength * kk,
            random.uniform(0.9, 1.1),
            random.uniform(-0.03, 0.03),
        ])
        if len(self._ripples) > MAX_RIPPLES + 2:
            self._ripples.pop(0)
        return True

    def frame(self, t, dt):
        if not hasattr(self, "_t"):
            self.reset()
        self._sync_color()

        speed = clamp(getattr(self, "speed", 1.0), 0.1, 4.0)
        dt = clamp(dt, 0.001, 0.08)
        self._t += dt
        tt = self._t * speed

        rain_k = self.p["rain"] / 100.0
        rip_k = self.p["ripple"] / 100.0
        wat_k = self.p["water"] / 100.0
        thk = self.p["thunder"] / 100.0
        nav_k = self.p["nav"] / 100.0


        # 落雨
        self._next_drop -= dt * speed * rain_k
        while self._next_drop <= 0.0 and len(self._ripples) < MAX_RIPPLES:
            self._spawn()
            self._next_drop += random.uniform(1.0, 2.0) / max(0.05, rain_k)

        # 导航区雨滴推进
        self._next_nav_drop -= dt * speed
        if nav_k > 0.05 and self._next_nav_drop <= 0.0 and len(self._nav_drops) < 2:
            self._nav_drops.append([
                random.uniform(0.2, 2.8),
                0.0,
                random.uniform(1.4, 2.3),
                random.uniform(2.8, 4.2),
                random.uniform(0.55, 0.85) * min(1.0, nav_k),
                random.uniform(0.8, 1.2),
                random.uniform(-0.04, 0.04),
            ])
            self._next_nav_drop = random.uniform(3.2, 6.0) / max(0.15, nav_k)
        keep_nav = []
        for nd in self._nav_drops:
            nd[1] += dt * speed
            if nd[1] < nd[2]:
                keep_nav.append(nd)
        self._nav_drops = keep_nav

        # 涟漪推进
        alive = []
        for rp in self._ripples:
            rp[2] += dt * speed
            if rp[2] < rp[3]:
                alive.append(rp)
        self._ripples = alive

        base_h = self._base_h
        base_s = self._base_s
        ripple_glow = 0.0
        decay = math.exp(-dt * 4.5)

        for i in range(LEDS):
            x, y = LED_POS[i]

            # ---------- 底色：被水淹没的整面慢流
            w1 = math.sin(x * 0.42 + y * 0.31 - tt * 0.55)
            w2 = math.sin(x * 0.19 - y * 0.44 + tt * 0.38 + 1.7)
            w3 = math.sin((x + y) * 0.11 + tt * 0.14)
            flow = 0.55 * w1 + 0.30 * w2 + 0.15 * w3

            if i in NAV_SET:
                # ---------- 导航区：延迟的远处反光
                bh = base_h + 0.015 + flow * 0.03
                bs = clamp(base_s * 0.80, 0.0, 0.95)
                bv = (0.205 + 0.055 * (flow * 0.5 + 0.5) + 0.16 * self._white) * wat_k * nav_k
            else:
                bh = base_h + flow * 0.045
                bs = clamp(base_s * (0.92 - 0.06 * flow), 0.0, 0.98)
                bv = (0.315 + 0.06 * flow + 0.17 * self._white) * wat_k
            r, g, b = hsv(bh, bs, bv)
            if i in NAV_SET:
                bx = x - 15.45
                for ncx, nage, nlife, nspd, nstr, nwidth, nhue in self._nav_drops:
                    nradius = nage * nspd
                    ndist = abs(bx - ncx)
                    if ndist > nradius + nwidth * 3.5:
                        continue
                    nk = nage / nlife
                    nfade = (1.0 - nk) * (1.0 - nk)
                    if nage < 0.1:
                        nfade *= nage / 0.1
                    ndiff = ndist - nradius
                    nring = math.exp(-(ndiff * ndiff) / (2.0 * nwidth * nwidth))
                    nring /= (1.0 + nradius * 0.25)
                    nsplash = 0.0
                    if nage < 0.45:
                        nsplash = math.exp(-(ndist * ndist) / 0.9) * math.exp(-nage * 7.5)
                    ne = (nring * 0.70 + nsplash * 1.0) * nstr * nfade
                    if ne <= 0.006:
                        continue
                    nc = hsv(base_h + nhue - 0.03 * nk,
                             clamp(base_s * 0.90, 0.0, 1.0),
                             clamp(ne * (1.0 + 0.4 * self._white), 0.0, 0.92))
                    r += nc[0]
                    g += nc[1]
                    b += nc[2]
                    ripple_glow += ne * 0.5

            # ---------- 涟漪叠加（只发生在按键上）
            if i in KEY_SET and i not in NAV_SET:
                for cx, cy, age, life, spd, strength, width, hue_off in self._ripples:
                    radius = age * spd
                    dx = x - cx
                    dy = (y - cy) * ROW_ASPECT
                    dist = math.sqrt(dx * dx + dy * dy)
                    if dist > radius + width * 3.5:
                        continue
                    k = age / life
                    fade = (1.0 - k) * (1.0 - k)
                    if age < 0.1:
                        fade *= age / 0.1
                    diff = dist - radius
                    ring = math.exp(-(diff * diff) / (2.0 * width * width))
                    ring /= (1.0 + radius * 0.22)
                    splash = 0.0
                    if age < 0.42:
                        splash = math.exp(-(dist * dist) / 1.15) * math.exp(-age * 7.5)
                    e = (ring * 0.72 + splash * 1.0) * strength * fade
                    if e <= 0.006:
                        continue
                    rh = base_h + hue_off - 0.035 * k + 0.02 * splash
                    rc = hsv(rh, clamp(base_s * (1.0 - 0.30 * splash), 0.0, 1.0),
                             clamp(e * (1.0 + 0.55 * self._white), 0.0, 0.98))
                    r += rc[0]
                    g += rc[1]
                    b += rc[2]
                    ripple_glow += e

            # ---------- 余辉缓冲
            gr, gg, gb = self._glow[i]
            gr *= decay
            gg *= decay
            gb *= decay
            r = r if r > gr else r * 0.65 + gr * 0.35
            g = g if g > gg else g * 0.65 + gg * 0.35
            b = b if b > gb else b * 0.65 + gb * 0.35
            self._glow[i][0] = r
            self._glow[i][1] = g
            self._glow[i][2] = b

            self._buf[i] = (clamp(r), clamp(g), clamp(b))

        # ---------- 导航区延迟反光：把主键区的活动量延后打到外圈
        target = ripple_glow / 45.0
        if target > 1.0:
            target = 1.0
        self._activity = self._activity * 0.88 + target * 0.12
        self._hist.append((self._t, self._activity))
        while len(self._hist) > 48:
            self._hist.pop(0)
        delayed = 0.0
        want = self._t - NAV_REFLECT_DELAY
        for ts, val in reversed(self._hist):
            if ts <= want:
                delayed = val
                break
        if delayed > 0.02:
            for i in NAV_SET:
                x = LED_POS[i][0] - 15.45
                shade = 0.72 + 0.28 * math.sin(x * 0.7 + tt * 0.8)
                amp = clamp(delayed * 0.42 * shade, 0.0, 0.46)
                c = hsv(base_h + 0.015, clamp(base_s * 0.8, 0.0, 0.9), amp)
                pr, pg, pb = self._buf[i]
                self._buf[i] = (clamp(pr + c[0]), clamp(pg + c[1]), clamp(pb + c[2]))

        # ---------- 远雷
        amp = self._thunder(dt * speed * thk)
        if amp > 0.002:
            for i in range(LEDS):
                pr, pg, pb = self._buf[i]
                self._buf[i] = (clamp(pr + 255 * amp * 0.55),
                                clamp(pg + 255 * amp * 0.62),
                                clamp(pb + 255 * amp * 0.72))

        return self._out(self._buf)
