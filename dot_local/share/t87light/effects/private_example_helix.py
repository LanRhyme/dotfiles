"""示例插件 · 双螺旋
两个光点反向游走，各带渐隐拖尾，中间有极暗的底色
删掉这个文件不会影响任何东西，留着可以当模板抄
"""

import math

from t87light_core import LEDS, Effect, hsv


class DoubleHelix(Effect):
    name = "double_helix"
    label = "双螺旋"
    needs_color = False
    tint = ((120, 220, 255), (255, 120, 200))

    def reset(self):
        self.phase = 0.0

    def frame(self, t, dt):
        out = [(3, 3, 7)] * LEDS
        head = (math.sin(t * self.speed * 1.4) * 0.5 + 0.5) * (LEDS - 1)
        tail = LEDS - 1 - head
        for pos, hue in ((head, 0.52), (tail, 0.86)):
            for d in range(14):
                p = int(pos) - d
                if 0 <= p < LEDS:
                    k = (1 - d / 14.0) ** 2
                    c = hsv(hue, 0.6, 1.0)
                    cur = out[p]
                    out[p] = (max(cur[0], c[0] * k),
                              max(cur[1], c[1] * k),
                              max(cur[2], c[2] * k))
        return self._out(out)
