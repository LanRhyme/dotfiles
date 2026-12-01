"""霜枝：在黑色玻璃上蔓延生长的冰枝

思路
    不再用噪声做纹理，而是让「枝」真的沿着键位生长：
    每根枝有自己的位置、朝向和寿命，逐帧前进，走过的键留下亮点，慢慢熄灭
    枝会分叉、会在边界折返，所以长出来的是有粗细变化的真实线条
    颜色是冷白微青，底子是近乎纯黑
"""

import math
import random

from t87light_core import Effect, LEDS, clamp, hsv, LED_POS

POS = [LED_POS[i] for i in range(LEDS)]
XMIN, XMAX = 0.35, 18.10
YMIN, YMAX = 0.35, 5.60


def _nearest(x, y):
    best, bd = 0, 1e9
    for i, (px, py) in enumerate(POS):
        d = (px - x) ** 2 + (py - y) ** 2
        if d < bd:
            bd, best = d, i
    return best, bd


class Frost(Effect):
    name = "frost"
    label = "霜枝"
    needs_color = False
    tint = (150, 220, 255)
    params = [
        {"key": "count", "label": "枝数", "lo": 1, "hi": 8, "default": 4},
        {"key": "speed2", "label": "生长", "lo": 20, "hi": 250, "default": 100},
        {"key": "glow", "label": "亮度", "lo": 30, "hi": 200, "default": 110},
    ]
    key_flash = (200, 240, 255)
    key_boost = 0.72

    def reset(self):
        self._t = 0.0
        self._trail = {}
        self._branches = []
        n = int(self.p["count"])
        for _ in range(n):
            self._branches.append(self._spawn())
        self._buf = [(0.0, 0.0, 0.0)] * LEDS

    def _spawn(self, x=None, y=None, ang=None):
        if x is None:
            side = random.random()
            if side < 0.5:
                x = random.uniform(XMIN, XMAX)
                y = YMIN if side < 0.25 else YMAX
            else:
                y = random.uniform(YMIN, YMAX)
                x = XMIN if side < 0.75 else XMAX
        return [x, y,
                ang if ang is not None else random.uniform(0, 6.28),
                random.uniform(1.4, 2.6),        # 剩余寿命
                random.uniform(0.9, 1.35)]       # 速度

    def frame(self, t, dt):
        if not hasattr(self, "_t"):
            self.reset()
        self._t += clamp(dt, 0.001, 0.08)
        step = clamp(dt, 0.001, 0.08) * clamp(self.speed, 0.1, 4.0) * (self.p["speed2"] / 100.0)
        gk = self.p["glow"] / 100.0
        n_target = int(self.p["count"])

        # 轨迹衰减
        dead = []
        for led, val in self._trail.items():
            nv = val - dt * 0.55
            if nv <= 0.02:
                dead.append(led)
            else:
                self._trail[led] = nv
        for led in dead:
            self._trail.pop(led, None)

        # 推进枝条
        alive = []
        for b in self._branches:
            b[3] -= dt
            if b[3] <= 0:
                continue
            b[2] += random.uniform(-1.6, 1.6) * dt
            b[0] += math.cos(b[2]) * b[4] * step * 6.0
            b[1] += math.sin(b[2]) * b[4] * step * 4.0
            if b[0] < XMIN or b[0] > XMAX:
                b[2] = math.pi - b[2]
                b[0] = max(XMIN, min(XMAX, b[0]))
            if b[1] < YMIN or b[1] > YMAX:
                b[2] = -b[2]
                b[1] = max(YMIN, min(YMAX, b[1]))
            led, d2 = _nearest(b[0], b[1])
            val = clamp(1.0 - d2 * 0.5, 0.35, 1.0) * min(1.0, b[3] * 0.9 + 0.15)
            if val > self._trail.get(led, 0.0):
                self._trail[led] = val
            # 分叉
            if random.random() < dt * 0.55:
                self._branches.append(self._spawn(b[0], b[1], b[2] + random.uniform(-0.9, 0.9)))
            alive.append(b)
        self._branches = alive

        # 补足枝数
        while len(self._branches) < n_target:
            self._branches.append(self._spawn())

        hue_base = 0.555
        for led in range(LEDS):
            v = self._trail.get(led, 0.0)
            v = clamp(v * 1.25 * gk, 0.0, 1.0)
            if v > 0.01:
                sat = 0.62 - 0.40 * max(0.0, v - 0.7) / 0.3
                self._buf[led] = hsv(hue_base, sat, v)
            else:
                self._buf[led] = (2.0, 4.0, 6.0)
        return self._out(self._buf)
