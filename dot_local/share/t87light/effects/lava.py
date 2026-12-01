"""熔岩：黑曜石地壳上慢慢爬动的裂缝

思路
    值噪声做出大片的岩壳，裂缝取噪声等值线附近的一条细带
    裂缝里是炽橙，边缘带一点暗红余温
    整体呼吸缓慢，偶尔一次涌亮
"""

import math

from t87light_core import Effect, LEDS, clamp, hsv, LED_POS, vnoise

W, H = 15.0, 5.0
POS = [LED_POS[i] for i in range(LEDS)]


class Lava(Effect):
    name = "lava"
    label = "熔岩"
    needs_color = False
    tint = (255, 90, 20)
    params = [
        {"key": "flow", "label": "流速", "lo": 10, "hi": 200, "default": 100},
        {"key": "crack", "label": "裂缝", "lo": 20, "hi": 200, "default": 100},
        {"key": "heat", "label": "热度", "lo": 30, "hi": 200, "default": 100},
    ]
    key_flash = (255, 176, 96)
    key_boost = 0.72

    def reset(self):
        self._t = 0.0
        self._buf = [(0.0, 0.0, 0.0)] * LEDS

    def frame(self, t, dt):
        if not hasattr(self, "_t"):
            self.reset()
        self._t += clamp(dt, 0.001, 0.08)
        tt = self._t * clamp(self.speed, 0.1, 4.0) * (self.p["flow"] / 100.0)
        ck = self.p["crack"] / 100.0
        hk = self.p["heat"] / 100.0
        pulse = 0.88 + 0.12 * math.sin(tt * 1.15)

        for led in range(LEDS):
            x, y = POS[led]
            nx = x / W
            ny = y / H

            n = vnoise(nx * 2.9, ny * 2.4, tt * 0.055)
            n2 = 0.5 + 0.5 * math.sin(nx * 7.3 + ny * 5.1 + tt * 0.9)
            field = n * 0.74 + n2 * 0.26

            edge = abs(field - 0.5) / max(0.04, 0.16 * ck)
            crack = clamp(1.0 - edge, 0.0, 1.0) ** 1.3
            ember = (0.05 + 0.10 * field) + clamp(1.0 - edge * 0.4, 0.0, 1.0) * 0.10

            v = (crack * 1.0 + ember) * hk * pulse
            v = clamp(v, 0.0, 1.0)
            hue = 0.015 + 0.055 * clamp(crack, 0.0, 1.0)
            sat = 0.96 if crack > 0.15 else 0.80
            self._buf[led] = hsv(hue, sat, v) if v > 0.006 else (0.0, 0.0, 0.0)
        return self._out(self._buf)
