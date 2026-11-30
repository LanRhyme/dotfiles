from t87light_core import Effect, LEDS, hsv, clamp
import math
import random


def _rgb_to_hsv(r, g, b):
    r /= 255.0
    g /= 255.0
    b /= 255.0
    mx = max(r, g, b)
    mn = min(r, g, b)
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


def _hsv_to_rgb(h, s, v):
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
    if i == 0:
        return vv, t, p
    if i == 1:
        return q, vv, p
    if i == 2:
        return p, vv, t
    if i == 3:
        return p, q, vv
    if i == 4:
        return t, p, vv
    return vv, p, q


class GentleRainRippleEffect(Effect):
    name = "gentle_rain_ripple"
    label = "微雨涟漪"
    needs_color = True
    tint = ((45, 165, 255), (125, 95, 255))

    def reset(self):
        self._initialized = True
        self._phase = 0.0
        self._next_drop_in = 0.15
        self._last_drop_pos = -100
        self._thunder_wait = random.uniform(9.0, 17.0)
        self._thunder_age = -1.0
        self._thunder_dur = 0.58
        self._thunder_center = 32.0
        self._thunder_width = 18.0
        self._thunder_peak = 0.42

        self._ripples = []
        self._band_pulses = []

        self._cached_color = None
        self._base_h = 0.57
        self._base_s = 0.85

        self._glow_r = [0.0] * LEDS
        self._glow_g = [0.0] * LEDS
        self._glow_b = [0.0] * LEDS
        self._frame_buf = [(0.0, 0.0, 0.0)] * LEDS

        self._main_end = min(87, LEDS)
        self._main_weights = [0.0] * LEDS
        self._band_weights = [0.0] * LEDS
        for i in range(LEDS):
            if i <= self._main_end - 4:
                mw = 1.0
            elif i >= self._main_end + 3:
                mw = 0.0
            else:
                mw = 1.0 - (i - (self._main_end - 4)) / 7.0
            self._main_weights[i] = mw
            self._band_weights[i] = 1.0 - mw

    def _sync_color(self):
        col = getattr(self, "color", (65, 175, 255))
        if not isinstance(col, (tuple, list)) or len(col) < 3:
            col = (65, 175, 255)
        key = (int(col[0]), int(col[1]), int(col[2]))
        if key != self._cached_color:
            self._cached_color = key
            h, s, v = _rgb_to_hsv(key[0], key[1], key[2])
            if s < 0.08 and v > 0.05:
                h = 0.57
            self._base_h = h
            self._base_s = max(0.68, min(0.96, 0.55 + s * 0.45))

    def _spawn_drop(self):
        main_n = max(12, self._main_end)
        for _ in range(5):
            center = random.uniform(1.0, main_n - 2.0)
            if abs(center - self._last_drop_pos) > 7.5:
                break
        self._last_drop_pos = center

        is_big = random.random() < 0.30
        if is_big:
            max_age = random.uniform(1.85, 2.55)
            speed_r = random.uniform(3.2, 4.2)
            strength = random.uniform(0.82, 1.0)
            width = 1.55
        else:
            max_age = random.uniform(1.25, 1.85)
            speed_r = random.uniform(2.3, 3.2)
            strength = random.uniform(0.55, 0.78)
            width = 1.25

        hue_off = random.uniform(-0.065, 0.075)
        self._ripples.append([center, 0.0, max_age, speed_r, strength, width, hue_off])
        if len(self._ripples) > 6:
            self._ripples.pop(0)

        if LEDS > self._main_end:
            band_len = LEDS - self._main_end
            row_ratio = (center % 15.5) / 15.5
            band_center = self._main_end + row_ratio * (band_len - 1)
            self._band_pulses.append([
                band_center,
                0.0,
                max_age * 1.15,
                strength * 0.52,
                hue_off * 0.85,
            ])
            if len(self._band_pulses) > 6:
                self._band_pulses.pop(0)

    def _update_thunder(self, dt_eff):
        if self._thunder_age < 0.0:
            self._thunder_wait -= dt_eff
            if self._thunder_wait <= 0.0:
                self._thunder_age = 0.0
                self._thunder_dur = random.uniform(0.50, 0.72)
                self._thunder_center = random.uniform(10.0, max(12.0, LEDS - 18.0))
                self._thunder_width = random.uniform(14.0, 22.0)
                self._thunder_peak = random.uniform(0.32, 0.46)
                self._thunder_wait = random.uniform(15.0, 28.0)
            return 0.0

        self._thunder_age += dt_eff
        p = self._thunder_age / self._thunder_dur
        if p >= 1.0:
            self._thunder_age = -1.0
            return 0.0

        if p < 0.22:
            env = math.sin((p / 0.22) * math.pi) * 0.55
        elif p < 0.34:
            env = 0.08
        elif p < 0.62:
            env = math.sin(((p - 0.34) / 0.28) * math.pi)
        else:
            env = math.exp(-((p - 0.62) * 8.5)) * 0.32
        return env * self._thunder_peak

    def frame(self, t, dt):
        if not getattr(self, "_initialized", False):
            self.reset()

        self._sync_color()

        speed = clamp(getattr(self, "speed", 1.0), 0.1, 4.0)
        dt_safe = clamp(dt, 0.001, 0.08)
        dt_eff = dt_safe * speed
        self._phase = (self._phase + dt_eff) % 6283.1853

        self._next_drop_in -= dt_eff
        if self._next_drop_in <= 0.0:
            self._spawn_drop()
            self._next_drop_in = random.uniform(0.55, 1.35)

        alive_ripples = []
        for rp in self._ripples:
            rp[1] += dt_eff
            if rp[1] < rp[2]:
                alive_ripples.append(rp)
        self._ripples = alive_ripples

        alive_band = []
        for bp in self._band_pulses:
            bp[1] += dt_eff
            if bp[1] < bp[2]:
                alive_band.append(bp)
        self._band_pulses = alive_band

        thunder_amp = self._update_thunder(dt_eff)
        thunder_c = self._thunder_center
        thunder_inv_w2 = 1.0 / (2.0 * self._thunder_width * self._thunder_width)

        base_h = self._base_h
        base_s = self._base_s
        phase = self._phase

        decay = math.exp(-dt_eff * 5.8)
        main_end = self._main_end
        band_len = max(1, LEDS - main_end)
        glow_r = self._glow_r
        glow_g = self._glow_g
        glow_b = self._glow_b

        for i in range(LEDS):
            mw = self._main_weights[i]
            bw = self._band_weights[i]

            w1 = math.sin(i * 0.16 - phase * 0.65)
            w2 = math.sin(i * 0.075 + phase * 0.42 + 1.3)
            w3 = math.sin((i - main_end) * 0.30 - phase * 1.15) if bw > 0.0 else 0.0
            flow = 0.5 * w1 + 0.5 * w2

            bg_h = base_h - 0.035 + flow * 0.068 + bw * w3 * 0.028
            bg_s = clamp(base_s * (0.94 - 0.08 * flow), 0.55, 0.98)
            bg_v = (0.145 + 0.055 * (w1 * 0.6 + w2 * 0.4)) * mw + (0.20 + 0.08 * (0.5 * w3 + 0.5 * w2)) * bw

            rr, gg, bb = _hsv_to_rgb(bg_h, bg_s, bg_v)

            if mw > 0.0:
                rip_r = 0.0
                rip_g = 0.0
                rip_b = 0.0
                for center, age, max_age, speed_r, strength, width, hue_off in self._ripples:
                    dist = abs(i - center)
                    radius = age * speed_r
                    if dist > radius + width * 3.2:
                        continue

                    life = age / max_age
                    fade = (1.0 - life) * (1.0 - life)
                    if age < 0.08:
                        fade *= age / 0.08

                    diff = dist - radius
                    ring = math.exp(-(diff * diff) / (2.0 * width * width))
                    ring *= 1.0 / (1.0 + radius * 0.24)

                    splash = 0.0
                    if age < 0.45 and dist < 3.2:
                        splash = math.exp(-(dist * dist) / 2.2) * math.exp(-age * 7.5)

                    energy = (ring * 0.78 + splash * 0.92) * strength * fade * mw
                    if energy > 0.008:
                        rh = base_h + hue_off + 0.045 * (1.0 - life) - 0.055 * life + splash * 0.025
                        rs = clamp(base_s * (1.0 - splash * 0.36), 0.42, 0.98)
                        rv = clamp(energy * 0.95, 0.0, 0.96)
                        cr, cg, cb = _hsv_to_rgb(rh, rs, rv)
                        rip_r += cr
                        rip_g += cg
                        rip_b += cb

                rr += rip_r
                gg += rip_g
                bb += rip_b

            if bw > 0.0:
                for b_center, b_age, b_max_age, b_strength, b_hue_off in self._band_pulses:
                    dist = abs(i - b_center)
                    if dist > band_len * 0.75:
                        continue
                    life = b_age / b_max_age
                    fade = math.sin(min(1.0, life * 4.5) * (math.pi * 0.5)) * (1.0 - life) * (1.0 - life)
                    spread = 2.4 + life * 4.8
                    wave = math.exp(-(dist * dist) / (2.0 * spread * spread))
                    energy = wave * b_strength * fade * bw
                    if energy > 0.008:
                        bh = base_h + b_hue_off - 0.04 * life + 0.03
                        cr, cg, cb = _hsv_to_rgb(bh, base_s * 0.90, clamp(energy * 0.85, 0.0, 0.78))
                        rr += cr
                        gg += cg
                        bb += cb

            gr = glow_r[i] * decay
            gg_buf = glow_g[i] * decay
            gb = glow_b[i] * decay

            rr = gr if gr > rr else rr * 0.72 + gr * 0.28
            gg = gg_buf if gg_buf > gg else gg * 0.72 + gg_buf * 0.28
            bb = gb if gb > bb else bb * 0.72 + gb * 0.28

            glow_r[i] = rr
            glow_g[i] = gg
            glow_b[i] = bb

            if thunder_amp > 0.002:
                td = i - thunder_c
                t_local = math.exp(-(td * td) * thunder_inv_w2) * thunder_amp
                if t_local > 0.004:
                    tr, tg, tb = _hsv_to_rgb(base_h + 0.055, base_s * 0.34, t_local)
                    rr += tr
                    gg += tg
                    bb += tb

            self._frame_buf[i] = (
                255.0 if rr > 255.0 else (0.0 if rr < 0.0 else rr),
                255.0 if gg > 255.0 else (0.0 if gg < 0.0 else gg),
                255.0 if bb > 255.0 else (0.0 if bb < 0.0 else bb),
            )

        return self._out(self._frame_buf)
