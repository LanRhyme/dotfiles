"""星云：缓慢翻滚的紫粉色云气 + 零星星点

思路
    两层低频噪声叠出云团，云越厚越亮
    色相在紫到洋红之间随云气漂移
    少量固定星点做呼吸闪烁，提供「深空」的距离感
"""

import math
import random

from t87light_core import Effect, LEDS, clamp, hsv, LED_POS, vnoise

W, H = 15.0, 5.0
POS = [LED_POS[i] for i in range(LEDS)]


class Nebula(Effect):
    name = "nebula"
    label = "星云"
    needs_color = False
    tint = (190, 90, 255)
    params = [
        {"key": "flow", "label": "流速", "lo": 10, "hi": 200, "default": 100},
        {"key": "density", "label": "云量", "lo": 20, "hi": 200, "default": 100},
        {"key": "stars", "label": "星点", "lo": 0, "hi": 200, "default": 100},
    ]

    def reset(self):
        self._t = 0.0
        self._stars = [[random.randrange(LEDS), random.uniform(0, 6.28),
                        random.uniform(1.5, 4.0)] for _ in range(14)]
        self._buf = [(0.0, 0.0, 0.0)] * LEDS

    def frame(self, t, dt):
        if not hasattr(self, "_t"):
            self.reset()
        self._t += clamp(dt, 0.001, 0.08)
        tt = self._t * clamp(self.speed, 0.1, 4.0) * (self.p["flow"] / 100.0)
        dk = self.p["density"] / 100.0
        sk = self.p["stars"] / 100.0

        for led in range(LEDS):
            x, y = POS[led]
            nx = x / W
            ny = y / H

            c1 = vnoise(nx * 2.1, ny * 1.7, tt * 0.045)
            c2 = 0.5 + 0.5 * math.sin(nx * 4.4 + ny * 3.3 + tt * 0.55)
            cloud = clamp(c1 * 0.70 + c2 * 0.34, 0.0, 1.0)

            v = (0.08 + 0.62 * cloud * cloud) * dk
            hue = 0.73 + 0.15 * c1 + 0.03 * math.sin(tt * 0.3)
            v = clamp(v, 0.0, 1.0)
            self._buf[led] = hsv(hue, 0.78, v)

        if sk > 0.02:
            for idx, ph, spd in self._stars:
                tw = math.sin(tt * spd + ph)
                if tw > 0.96:
                    k = (tw - 0.96) / 0.04 * sk
                    r, g, b = self._buf[idx]
                    w = 235 * k
                    self._buf[idx] = (r + (w - r) * k, g + (w - g) * k, b + (w - b) * k)
        return self._out(self._buf)
