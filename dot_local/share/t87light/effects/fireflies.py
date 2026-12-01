"""萤火：极暗的夜色里，十来只萤火虫慢慢飘

思路
    整块只留极暗的冷底，亮点全靠萤火虫
    每只虫有柔和的核 + 外晕，各自呼吸闪烁，偶尔集体一亮
    漂移用低频正弦扰动，看起来没有规律
"""

import math
import random

from t87light_core import Effect, LEDS, clamp, hsv, LED_POS

W, H = 15.0, 5.0
POS = [LED_POS[i] for i in range(LEDS)]


class Fireflies(Effect):
    name = "fireflies"
    label = "萤火"
    needs_color = False
    tint = (180, 230, 90)
    params = [
        {"key": "count", "label": "数量", "lo": 30, "hi": 200, "default": 100},
        {"key": "breath", "label": "呼吸", "lo": 20, "hi": 200, "default": 100},
        {"key": "glow", "label": "光晕", "lo": 40, "hi": 220, "default": 120},
    ]
    key_flash = (210, 255, 150)
    key_boost = 0.75

    def reset(self):
        self._t = 0.0
        self._flies = []
        for _ in range(11):
            self._flies.append([
                random.uniform(0.3, W - 0.3),
                random.uniform(0.3, H - 0.3),
                random.uniform(0.10, 0.26),          # 漂移速度
                random.uniform(0, 6.28),             # 相位
                random.uniform(0.10, 0.30),          # 呼吸频率
                random.uniform(0.55, 1.0),           # 亮度系数
            ])
        self._buf = [(0.0, 0.0, 0.0)] * LEDS

    def frame(self, t, dt):
        if not hasattr(self, "_t"):
            self.reset()
        self._t += clamp(dt, 0.001, 0.08)
        tt = self._t * clamp(self.speed, 0.1, 4.0)
        nk = self.p["count"] / 100.0
        bk = self.p["breath"] / 100.0
        gk = self.p["glow"] / 100.0
        n_show = max(1, int(len(self._flies) * min(1.6, nk)))

        # 虫的位置
        pts = []
        for i, f in enumerate(self._flies[:n_show]):
            cx = f[0] + 1.6 * math.sin(tt * f[2] * 0.7 + f[3])
            cy = f[1] + 1.1 * math.sin(tt * f[2] * 0.53 + f[3] * 1.7)
            blink = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(tt * f[4] * 6.0 * bk + f[3] * 2.1))
            pts.append((cx % W, max(0.0, min(H, cy)), blink * f[5]))

        for led in range(LEDS):
            x, y = POS[led]
            v = 0.030 + 0.018 * math.sin(x * 0.4 + y * 0.3 + tt * 0.25)
            halo = 0.0
            for cx, cy, br in pts:
                dx = x - cx
                dy = (y - cy) * 1.35
                d2 = dx * dx + dy * dy
                if d2 < 4.5:
                    halo += math.exp(-d2 / 0.32) * br
            v = v + halo * (1.05 * gk)
            v = clamp(v, 0.0, 1.0)
            self._buf[led] = hsv(0.22, 0.72, v) if v > 0.006 else (0.0, 0.0, 0.0)
        return self._out(self._buf)
