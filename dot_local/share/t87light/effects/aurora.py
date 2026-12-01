"""极光：慢速帘幕在天顶流动

思路
    按列算一条「帘高」曲线，帘幕沿曲线上下衰减
    帘色在青绿到紫之间随横轴缓慢漂移
    加纵向条纹让帘幕有丝缕感，帘脚有柔和的地面辉光
"""

import math

from t87light_core import Effect, LEDS, clamp, hsv, LED_POS

W, H = 15.0, 5.0
POS = [LED_POS[i] for i in range(LEDS)]


class AuroraCurtain(Effect):
    name = "aurora_curtain"
    label = "极光帘"
    needs_color = False
    tint = (60, 255, 178)
    params = [
        {"key": "flow", "label": "流速", "lo": 20, "hi": 250, "default": 100},
        {"key": "curtains", "label": "帘数", "lo": 1, "hi": 3, "default": 2},
        {"key": "glow", "label": "辉光", "lo": 30, "hi": 180, "default": 100},
    ]

    def reset(self):
        self._t = 0.0
        self._buf = [(0.0, 0.0, 0.0)] * LEDS

    def frame(self, t, dt):
        if not hasattr(self, "_t"):
            self.reset()
        self._t += clamp(dt, 0.001, 0.08)
        tt = self._t * clamp(self.speed, 0.1, 4.0) * (self.p["flow"] / 100.0)
        n_cur = int(self.p["curtains"])
        gk = self.p["glow"] / 100.0

        for led in range(LEDS):
            x, y = POS[led]
            nx = x / W
            ny = y / H

            r1 = math.sin(nx * 7.4 + tt * 0.55)
            r2 = math.sin(nx * 13.0 - tt * 0.85 + 1.7)
            r3 = math.sin(nx * 3.1 + tt * 0.22 + ny * 0.9)
            band = (0.5 + 0.5 * r1) * 0.50 + (0.5 + 0.5 * r2) * 0.26 + (0.5 + 0.5 * r3) * 0.24
            band = band ** 1.7

            fall = 1.0 - 0.42 * ny                      # 上亮下暗，像天顶光
            edge = 1.0 - 0.35 * abs(nx - 0.5) * 2.0     # 中间略强
            v = clamp(band * fall * edge * (1.05 * gk), 0.0, 1.0)

            hue = 0.43 + 0.10 * math.sin(nx * 2.2 + tt * 0.20) + 0.035 * math.sin(ny * 3.0 + tt * 0.5)
            self._buf[led] = hsv(hue, 0.88, v) if v > 0.006 else (0.0, 0.0, 0.0)
        return self._out(self._buf)
