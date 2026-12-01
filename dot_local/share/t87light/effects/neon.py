"""霓虹管：沿着键区分组的细灯管，缓慢换色，偶尔接触不良

思路
    用「到线段的距离」画出一圈细灯管（主键区外框 + 导航区外框 + 一条横隔）
    管芯白热、管身染色，距离稍远处有一层薄薄的溢光
    每根管子颜色缓慢漂移，偶发一次闪断
"""

import math
import random

from t87light_core import Effect, LEDS, clamp, hsv, LED_POS

POS = [LED_POS[i] for i in range(LEDS)]

# 管子：沿键心排布的横向霓虹灯管 + 两根竖向回路
TUBES = [
    ((0.4, 0.5), (14.6, 0.5), 0.0),
    ((0.4, 2.5), (14.6, 2.5), 1.1),
    ((0.4, 4.5), (14.6, 4.5), 2.2),
    ((15.6, 1.5), (18.2, 1.5), 5.0),
    ((15.6, 3.5), (18.2, 3.5), 5.6),
]


def _seg_dist(px, py, ax, ay, bx, by):
    vx, vy = bx - ax, by - ay
    wx, wy = px - ax, py - ay
    den = vx * vx + vy * vy
    tt = 0.0 if den <= 0 else max(0.0, min(1.0, (wx * vx + wy * vy) / den))
    dx, dy = px - (ax + tt * vx), py - (ay + tt * vy)
    return math.sqrt(dx * dx + dy * dy)


class Neon(Effect):
    name = "neon"
    label = "霓虹管"
    needs_color = False
    tint = (255, 90, 190)
    params = [
        {"key": "flow", "label": "流速", "lo": 10, "hi": 200, "default": 100},
        {"key": "width", "label": "管径", "lo": 20, "hi": 200, "default": 100},
        {"key": "flicker", "label": "闪断", "lo": 0, "hi": 200, "default": 90},
    ]
    key_flash = (255, 150, 220)
    key_boost = 0.75

    def reset(self):
        self._t = 0.0
        self._off = [0.0] * len(TUBES)
        self._buf = [(0.0, 0.0, 0.0)] * LEDS

    def frame(self, t, dt):
        if not hasattr(self, "_t"):
            self.reset()
        self._t += clamp(dt, 0.001, 0.08)
        tt = self._t * clamp(self.speed, 0.1, 4.0) * (self.p["flow"] / 100.0)
        wk = self.p["width"] / 100.0
        fk = self.p["flicker"] / 100.0
        sigma = 0.30 * wk

        # 闪断：偶尔某根管子灭一下
        for i in range(len(TUBES)):
            if self._off[i] > 0:
                self._off[i] = max(0.0, self._off[i] - dt)
            elif fk > 0.05 and random.random() < 0.0025 * fk:
                self._off[i] = random.uniform(0.06, 0.20)

        for led in range(LEDS):
            x, y = POS[led]
            best = 0.0
            hue = 0.9
            for i, ((ax, ay), (bx, by), ph) in enumerate(TUBES):
                d = _seg_dist(x, y, ax, ay, bx, by)
                if d > sigma * 4:
                    continue
                core = math.exp(-(d * d) / (2 * sigma * sigma))
                lit = 0.0 if self._off[i] > 0 else 1.0
                # 沿管子流动的脉冲
                ax2, ay2 = TUBES[i][0]
                bx2, by2 = TUBES[i][1]
                seglen = math.hypot(bx2 - ax2, by2 - ay2) or 1.0
                tproj = ((x - ax2) * (bx2 - ax2) + (y - ay2) * (by2 - ay2)) / (seglen * seglen)
                pulse = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(tproj * seglen * 1.6 - tt * 2.2 + ph))
                e = core * lit * pulse
                if e > best:
                    best = e
                    hue = 0.885 + 0.045 * math.sin(tt * 0.22 + ph * 0.15)
            v = clamp(best * 1.25, 0.0, 1.0)
            sat = 0.92 - 0.45 * max(0.0, v - 0.72) / 0.28
            self._buf[led] = hsv(hue, sat, v)
        return self._out(self._buf)
