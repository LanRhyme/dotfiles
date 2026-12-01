"""深海：焦散光网 + 上浮的浮游光点

思路
    极暗的蓝底，用三组正弦干涉做出水面折射的焦散网
    焦散用高次幂锐化，只有网线发亮
    十来颗浮游光点缓慢上浮，亮度呼吸
"""

import math
import random

from t87light_core import Effect, LEDS, clamp, hsv, LED_POS

W, H = 15.0, 5.0
POS = [LED_POS[i] for i in range(LEDS)]


class DeepSea(Effect):
    name = "deep_sea"
    label = "深海"
    needs_color = False
    tint = (40, 140, 255)
    params = [
        {"key": "flow", "label": "流速", "lo": 20, "hi": 250, "default": 100},
        {"key": "life", "label": "浮游", "lo": 0, "hi": 200, "default": 100},
        {"key": "depth", "label": "深度", "lo": 20, "hi": 200, "default": 100},
    ]

    def reset(self):
        self._t = 0.0
        self._motes = [[random.uniform(0, W), random.uniform(0, H),
                        random.uniform(0.05, 0.16), random.uniform(0, 6.28)]
                       for _ in range(12)]
        self._buf = [(0.0, 0.0, 0.0)] * LEDS

    def frame(self, t, dt):
        if not hasattr(self, "_t"):
            self.reset()
        self._t += clamp(dt, 0.001, 0.08)
        tt = self._t * clamp(self.speed, 0.1, 4.0) * (self.p["flow"] / 100.0)
        dk = self.p["depth"] / 100.0
        lk = self.p["life"] / 100.0

        for m in self._motes:
            m[1] += m[2] * dt * lk
            if m[1] > H + 0.5:
                m[1] = -0.5
                m[0] = random.uniform(0, W)

        base_v = 0.10 / max(0.5, dk)

        for led in range(LEDS):
            x, y = POS[led]
            nx = x / W
            ny = y / H

            # 斜向的缓慢涌浪：宽而柔的光带
            ph = (nx * 1.35 + ny * 2.10 - tt * 0.38) * 2.0
            crest = max(0.0, math.sin(ph))
            crest = crest ** 3.2

            ph2 = (nx * 0.55 - ny * 1.30 + tt * 0.21) * 2.0
            swell = max(0.0, math.sin(ph2)) ** 5

            fall = 1.0 - 0.30 * ny                       # 越深越暗
            v = base_v + (crest * 0.62 + swell * 0.30) * dk * fall

            add = 0.0
            for mx, my, _sp, mph in self._motes:
                dx = x - mx
                dy = (y - my) * 1.35
                d2 = dx * dx + dy * dy
                if d2 < 1.0:
                    tw = 0.65 + 0.35 * math.sin(tt * 2.0 + mph)
                    add += math.exp(-d2 / 0.16) * 0.60 * tw * lk
            v = clamp(v + add, 0.0, 1.0)

            hue = 0.560 + 0.025 * math.sin(nx * 1.6 + ny * 0.8 + tt * 0.18)
            self._buf[led] = hsv(hue, 0.78, v) if v > 0.008 else (0.0, 0.0, 0.0)
        return self._out(self._buf)
