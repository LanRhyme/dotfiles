"""沙丘：暗色沙海上缓慢起伏的亮脊

思路
    把整个键区分成几道平行的沙脊，脊线用很窄的高次幂锐化，只留一条细亮边
    脊线随时间缓慢漂移、微微弯曲，像风推着沙在走
    脊的阳面一点点暖光，阴面几乎全黑
"""

import math

from t87light_core import Effect, LEDS, clamp, hsv, LED_POS

W, H = 15.0, 5.0
POS = [LED_POS[i] for i in range(LEDS)]


class Dunes(Effect):
    name = "dunes"
    label = "沙丘"
    needs_color = False
    tint = (255, 170, 90)
    params = [
        {"key": "flow", "label": "流速", "lo": 10, "hi": 200, "default": 100},
        {"key": "count", "label": "脊数", "lo": 1, "hi": 5, "default": 3},
        {"key": "glow", "label": "亮度", "lo": 30, "hi": 200, "default": 100},
    ]
    key_flash = (255, 200, 130)
    key_boost = 0.72

    def reset(self):
        self._t = 0.0
        self._buf = [(0.0, 0.0, 0.0)] * LEDS

    def frame(self, t, dt):
        if not hasattr(self, "_t"):
            self.reset()
        self._t += clamp(dt, 0.001, 0.08)
        tt = self._t * clamp(self.speed, 0.1, 4.0) * (self.p["flow"] / 100.0)
        ridges = int(self.p["count"])
        gk = self.p["glow"] / 100.0

        for led in range(LEDS):
            x, y = POS[led]
            nx = x / W
            ny = y / H

            # 脊线：水平分层 + 低频弯曲
            bend = (0.42 * math.sin(nx * 1.1 + tt * 0.18)
                    + 0.22 * math.sin(nx * 2.4 - tt * 0.12 + 1.3))
            phase = (ny * ridges + nx * 0.55 + bend) * math.pi
            s = math.sin(phase)
            crest = max(0.0, s) ** 6

            # 阳面余晖
            lit = max(0.0, s) ** 1.4

            v = 0.012 + (crest * 0.95 + lit * 0.10) * gk
            v = clamp(v, 0.0, 1.0)
            hue = 0.072 + 0.022 * math.sin(nx * 1.4 + ny * 0.7 + tt * 0.12)
            sat = 0.94 if crest > 0.3 else 0.82
            self._buf[led] = hsv(hue, sat, v) if v > 0.006 else (0.0, 0.0, 0.0)
        return self._out(self._buf)
