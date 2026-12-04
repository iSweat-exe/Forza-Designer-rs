#!/usr/bin/env python3
"""
Casino roulette GIF generator for a Discord bot.

    python casino_gifs.py spin 17 -o spin_17.gif        # roulette spin that lands on 17
    python casino_gifs.py spin-all assets/roulette      # the 37 pre-rendered spins
    python casino_gifs.py win  -o win.gif [--subtitle "+1 250 jetons"]
    python casino_gifs.py lose -o lose.gif [--subtitle "-500 jetons"]
    python casino_gifs.py chips assets/chips            # PNG chip icons
    python casino_gifs.py all assets                    # everything

Library use (from your bot):

    from casino_gifs import render_spin, render_win, render_lose
    render_spin(17, "spin.gif")                         # any 0..36, random start angles
    render_win("win.gif", subtitle="+1 250 jetons")

Needs: Pillow, numpy.  Fonts are bundled in ./fonts (DejaVu, free licence).
"""
import argparse
import math
import os
import random

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
FONT_SERIF = os.path.join(HERE, "fonts", "DejaVuSerif-Bold.ttf")
FONT_SANS = os.path.join(HERE, "fonts", "DejaVuSans-Bold.ttf")

SS = 2  # supersampling factor, everything is drawn at SS x then reduced

GOLD = (233, 190, 92)
GOLD_L = (255, 232, 160)
GOLD_D = (150, 104, 30)

WHEEL_ORDER = [0, 32, 15, 19, 4, 21, 2, 25, 17, 34, 6, 27, 13, 36, 11, 30, 8, 23,
               10, 5, 24, 16, 33, 1, 20, 14, 31, 9, 22, 18, 29, 7, 28, 12, 35, 3, 26]
RED_NUMBERS = {1, 3, 5, 7, 9, 12, 14, 16, 18, 19, 21, 23, 25, 27, 30, 32, 34, 36}

TEXTS = {
    "fr": {
        "bets": "FAITES VOS JEUX", "done": "LES JEUX SONT FAITS", "nomore": "RIEN NE VA PLUS",
        "red": "ROUGE", "black": "NOIR", "green": "VERT", "even": "PAIR", "odd": "IMPAIR",
        "low": "MANQUE", "high": "PASSE", "zero": "ZÉRO", "title": "ROULETTE EUROPÉENNE",
        "win": "GAGNÉ !", "win_sub": "FÉLICITATIONS", "lose": "PERDU", "lose_sub": "LA MAISON GAGNE",
    },
    "en": {
        "bets": "PLACE YOUR BETS", "done": "BETS ARE IN", "nomore": "NO MORE BETS",
        "red": "RED", "black": "BLACK", "green": "GREEN", "even": "EVEN", "odd": "ODD",
        "low": "LOW", "high": "HIGH", "zero": "ZERO", "title": "EUROPEAN ROULETTE",
        "win": "YOU WIN!", "win_sub": "CONGRATULATIONS", "lose": "YOU LOSE", "lose_sub": "THE HOUSE WINS",
    },
}

_fonts = {}


def font(path, size):
    key = (path, int(round(size)))
    if key not in _fonts:
        _fonts[key] = ImageFont.truetype(path, key[1])
    return _fonts[key]


# --------------------------------------------------------------------------- helpers
def lerp(a, b, t):
    return a + (b - a) * t


def mix(c1, c2, t):
    return tuple(int(round(lerp(a, b, t))) for a, b in zip(c1, c2))


def shade(c, k):
    return tuple(max(0, min(255, int(v * k))) for v in c)


def smoothstep(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def ease_out_back(t, s=1.70158):
    t = max(0.0, min(1.0, t)) - 1
    return 1 + t * t * ((s + 1) * t + s)


def ease_out_bounce(t):
    t = max(0.0, min(1.0, t))
    if t < 1 / 2.75:
        return 7.5625 * t * t
    if t < 2 / 2.75:
        t -= 1.5 / 2.75
        return 7.5625 * t * t + 0.75
    if t < 2.5 / 2.75:
        t -= 2.25 / 2.75
        return 7.5625 * t * t + 0.9375
    t -= 2.625 / 2.75
    return 7.5625 * t * t + 0.984375


def grad_stops(vals, stops):
    pos = [s[0] for s in stops]
    out = np.empty(vals.shape + (3,), np.float32)
    for ch in range(3):
        out[..., ch] = np.interp(vals, pos, [s[1][ch] for s in stops])
    return out


def radial_image(size, center, stops, rscale):
    w, h = size
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    d = np.hypot(xx - center[0], yy - center[1]) / rscale
    return Image.fromarray(grad_stops(d, stops).astype(np.uint8), "RGB")


def annulus(size, c, r0, r1, stops):
    """RGBA ring r0..r1 coloured by a radial gradient given in absolute radii."""
    w, h = size
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    d = np.hypot(xx + 0.5 - c[0], yy + 0.5 - c[1])
    rgb = grad_stops(d, stops)
    a = ((d >= r0) & (d <= r1)).astype(np.float32) * 255
    return Image.fromarray(np.dstack([rgb, a]).astype(np.uint8), "RGBA")


def point(c, r, a_deg):
    """Angle 0 = up, clockwise positive."""
    a = math.radians(a_deg)
    return (c[0] + r * math.sin(a), c[1] - r * math.cos(a))


def arc_poly(c, r0, r1, a0, a1, steps=14):
    outer = [point(c, r1, lerp(a0, a1, i / steps)) for i in range(steps + 1)]
    inner = [point(c, r0, lerp(a1, a0, i / steps)) for i in range(steps + 1)]
    return outer + inner


def paste(dst, spr, x, y):
    x = int(round(x))
    y = int(round(y))
    W, H = dst.size
    w, h = spr.size
    sx0, sy0 = max(0, -x), max(0, -y)
    sx1, sy1 = min(w, W - x), min(h, H - y)
    if sx1 <= sx0 or sy1 <= sy0:
        return
    if (sx0, sy0, sx1, sy1) != (0, 0, w, h):
        spr = spr.crop((sx0, sy0, sx1, sy1))
    dst.alpha_composite(spr, (x + sx0, y + sy0))


def paste_center(dst, spr, cx, cy):
    paste(dst, spr, cx - spr.width / 2, cy - spr.height / 2)


def with_alpha(spr, k):
    s = spr.copy()
    s.putalpha(spr.getchannel("A").point(lambda v: int(v * k)))
    return s


def glow_sprite(radius, color, strength=1.0):
    d = radius * 2
    yy, xx = np.mgrid[0:d, 0:d].astype(np.float32)
    r = np.hypot(xx + 0.5 - radius, yy + 0.5 - radius) / radius
    a = np.clip(1 - r, 0, 1) ** 2 * 255 * strength
    arr = np.zeros((d, d, 4), np.uint8)
    arr[..., 0], arr[..., 1], arr[..., 2] = color
    arr[..., 3] = a.astype(np.uint8)
    return Image.fromarray(arr, "RGBA")


def star_poly(cx, cy, r, inner=0.22, rot=0.0):
    pts = []
    for i in range(8):
        rr = r if i % 2 == 0 else r * inner
        a = rot + i * math.pi / 4
        pts.append((cx + rr * math.sin(a), cy - rr * math.cos(a)))
    return pts


DITHER = Image.Dither.NONE


def save_gif(frames, durations, path, loop=None):
    """Shared global palette for all frames (no flicker, smaller file)."""
    n = len(frames)
    idx = sorted(set(np.linspace(0, n - 1, min(n, 10)).astype(int).tolist()))
    w, h = frames[0].size
    mont = Image.new("RGB", (w, h * len(idx)))
    for k, i in enumerate(idx):
        mont.paste(frames[i], (0, k * h))
    pal = mont.quantize(colors=255, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    q = [f.quantize(palette=pal, dither=DITHER) for f in frames]
    kw = dict(save_all=True, append_images=q[1:], duration=durations, disposal=1, optimize=False)
    if loop is not None:
        kw["loop"] = loop
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    q[0].save(path, **kw)
    return path


def vignette_mask(size, strength=0.55, power=2.2):
    w, h = size
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    d = np.hypot((xx - w / 2) / (w / 2), (yy - h / 2) / (h / 2)) / 1.2
    return (1 - strength * np.clip(d, 0, 1) ** power)[..., None]


# --------------------------------------------------------------------------- roulette
def number_info(n, lang="fr"):
    t = TEXTS[lang]
    if n == 0:
        return t["green"], [t["zero"], t["green"]], (14, 140, 66)
    color_key = "red" if n in RED_NUMBERS else "black"
    parts = [t[color_key], t["even"] if n % 2 == 0 else t["odd"], t["low"] if n <= 18 else t["high"]]
    return t[color_key], parts, ((205, 24, 36) if n in RED_NUMBERS else (26, 26, 30))


def pocket_colors(n):
    if n == 0:
        return (14, 142, 68), (8, 98, 46)
    if n in RED_NUMBERS:
        return (206, 24, 36), (150, 14, 26)
    return (30, 30, 34), (16, 16, 19)


class RouletteScene:
    W = H = 480
    CX, CY, R = 240, 243, 198

    def __init__(self, S=SS):
        self.S = S
        W = self.W
        CS = W * S
        self.CS = CS
        self.C = (self.CX * S, self.CY * S)
        self.Rpx = self.R * S
        self._build_base()
        self._build_wheel()
        self._build_ball()
        self._build_glare()

    # -- static bowl + felt
    def _build_base(self):
        S, CS, C, R = self.S, self.CS, self.C, self.Rpx
        bg = radial_image((CS, CS), C, [(0, (22, 118, 72)), (0.55, (12, 84, 52)), (1.0, (3, 28, 19))], 360 * S).convert("RGBA")
        d = ImageDraw.Draw(bg)
        sf = font(FONT_SANS, 34 * S)
        for ch, (x, y) in zip("♠♥♦♣", [(30, 30), (450, 30), (30, 450), (450, 450)]):
            d.text((x * S, y * S), ch, font=sf, fill=(10, 70, 44, 255), anchor="mm")
        d.ellipse([C[0] - R * 1.075, C[1] - R * 1.075, C[0] + R * 1.075, C[1] + R * 1.075],
                  outline=(233, 190, 92, 80), width=int(1.5 * S))
        # drop shadow
        sh = Image.new("RGBA", (CS, CS), (0, 0, 0, 0))
        ImageDraw.Draw(sh).ellipse([C[0] - R * 1.02, C[1] - R * 1.0 + 9 * S, C[0] + R * 1.02, C[1] + R * 1.04 + 9 * S], fill=(0, 0, 0, 170))
        sh = sh.filter(ImageFilter.GaussianBlur(11 * S))
        bg.alpha_composite(sh)
        # wooden rim
        bg.alpha_composite(annulus((CS, CS), C, R * 0.88, R, [
            (R * 0.88, (88, 46, 20)), (R * 0.92, (150, 90, 42)), (R * 0.96, (120, 68, 30)), (R, (46, 22, 10))]))
        bg.alpha_composite(annulus((CS, CS), C, R * 0.985, R * 0.997, [(0, GOLD_L), (CS, GOLD)]))
        # ball track (polished bowl)
        bg.alpha_composite(annulus((CS, CS), C, R * 0.745, R * 0.885, [
            (R * 0.745, (8, 10, 10)), (R * 0.80, (26, 32, 30)), (R * 0.86, (54, 62, 60)), (R * 0.885, (104, 110, 106))]))
        bg.alpha_composite(annulus((CS, CS), C, R * 0.878, R * 0.892, [(0, GOLD_L), (CS, GOLD_D)]))
        d = ImageDraw.Draw(bg)
        for k in range(8):  # deflectors
            a = 22.5 + k * 45
            p = point(C, R * 0.815, a)
            w, h = R * 0.028, R * 0.05
            pts = [point(p, h, a), point(p, w, a + 90), point(p, h, a + 180), point(p, w, a - 90)]
            d.polygon(pts, fill=GOLD + (255,), outline=GOLD_D + (255,))
        self.base = bg

    # -- rotating wheel disc
    def _build_wheel(self):
        S, R = self.S, self.Rpx
        D = int(2 * R * 0.76) + 4 * S
        self.D = D
        c = (D / 2, D / 2)
        img = Image.new("RGBA", (D, D), (0, 0, 0, 0))
        # hub / cone
        img.alpha_composite(annulus((D, D), c, 0, R * 0.46, [
            (0, (150, 96, 44)), (R * 0.14, (110, 66, 28)), (R * 0.30, (170, 112, 54)), (R * 0.44, (58, 30, 14)), (R * 0.46, (40, 20, 10))]))
        d = ImageDraw.Draw(img)
        n = 37
        step = 360 / n
        for i, num in enumerate(WHEEL_ORDER):
            a0, a1 = (i - 0.5) * step, (i + 0.5) * step
            c_hi, c_lo = pocket_colors(num)
            d.polygon(arc_poly(c, R * 0.46, R * 0.62, a0, a1, 6), fill=c_lo + (255,))
            d.polygon(arc_poly(c, R * 0.62, R * 0.748, a0, a1, 8), fill=c_hi + (255,))
        # separators + rings
        for i in range(n):
            a = (i - 0.5) * step
            d.line([point(c, R * 0.46, a), point(c, R * 0.748, a)], fill=GOLD_L + (255,), width=int(1.6 * S))
        for rr, wd, col in [(R * 0.747, 2.4, GOLD), (R * 0.62, 1.2, GOLD_D), (R * 0.465, 3.2, GOLD_L)]:
            d.ellipse([c[0] - rr, c[1] - rr, c[0] + rr, c[1] + rr], outline=col + (255,), width=int(wd * S))
        # numbers (read radially, top towards the rim)
        nf = font(FONT_SANS, R * 0.071)
        for i, num in enumerate(WHEEL_ORDER):
            a = i * step
            tile = Image.new("RGBA", (int(R * 0.2), int(R * 0.2)), (0, 0, 0, 0))
            ImageDraw.Draw(tile).text((tile.width / 2, tile.height / 2), str(num), font=nf, fill=(255, 255, 255, 255), anchor="mm")
            tile = tile.rotate(-a, resample=Image.BICUBIC)
            px, py = point(c, R * 0.543, a)
            img.alpha_composite(tile, (int(px - tile.width / 2), int(py - tile.height / 2)))
        # turret + handle
        for k in range(4):
            a = k * 90
            p0, p1 = point(c, R * 0.09, a), point(c, R * 0.36, a)
            w = R * 0.026
            d.polygon([point(p0, w, a + 90), point(p1, w, a + 90), point(p1, w, a - 90), point(p0, w, a - 90)], fill=GOLD + (255,), outline=GOLD_D + (255,))
            q = point(c, R * 0.385, a)
            d.ellipse([q[0] - R * 0.046, q[1] - R * 0.046, q[0] + R * 0.046, q[1] + R * 0.046], fill=GOLD_L + (255,), outline=GOLD_D + (255,), width=S)
        img.alpha_composite(annulus((D, D), c, 0, R * 0.15, [(0, (255, 244, 190)), (R * 0.07, GOLD), (R * 0.15, GOLD_D)]))
        d.ellipse([c[0] - R * 0.05, c[1] - R * 0.05, c[0] + R * 0.05, c[1] + R * 0.05], fill=(255, 250, 220, 255), outline=GOLD_D + (255,), width=S)
        self.wheel = img

    def _build_ball(self):
        S = self.S
        k = 8
        d = 13 * S * k
        yy, xx = np.mgrid[0:d, 0:d].astype(np.float32)
        r = np.hypot(xx + 0.5 - d / 2, yy + 0.5 - d / 2) / (d / 2)
        hl = np.hypot(xx + 0.5 - d * 0.36, yy + 0.5 - d * 0.34) / (d / 2)
        t = np.clip(hl / 1.1, 0, 1) ** 1.3
        rgb = np.dstack([lerp(255, 176, t), lerp(255, 178, t), lerp(252, 172, t)])
        a = (np.clip((1 - r) * (d / 2) / (k * 0.8), 0, 1) * 255)
        arr = np.dstack([rgb, a]).astype(np.uint8)
        self.ball_hi = Image.fromarray(arr, "RGBA")
        self.ball = {}
        self.shadow_src = Image.new("RGBA", (d * 2, d * 2), (0, 0, 0, 0))
        ImageDraw.Draw(self.shadow_src).ellipse([d * 0.45, d * 0.55, d * 1.55, d * 1.45], fill=(0, 0, 0, 255))
        self.shadow_src = self.shadow_src.filter(ImageFilter.GaussianBlur(d * 0.09))

    def ball_sprite(self, scale):
        key = round(scale, 2)
        if key not in self.ball:
            S = self.S
            sz = max(4, int(13 * S * scale))
            self.ball[key] = (self.ball_hi.resize((sz, sz), Image.LANCZOS),
                              self.shadow_src.resize((sz * 2, sz * 2), Image.LANCZOS))
        return self.ball[key]

    def _build_glare(self):
        S, CS, C, R = self.S, self.CS, self.C, self.Rpx
        yy, xx = np.mgrid[0:CS, 0:CS].astype(np.float32)
        t = (-(xx - C[0]) - (yy - C[1])) / (R * 1.35)
        inside = np.hypot(xx - C[0], yy - C[1]) < R * 0.95
        a = np.clip((t - 0.1) / 0.6, 0, 1) ** 1.5 * 46 * inside
        arr = np.zeros((CS, CS, 4), np.uint8)
        arr[..., :3] = 255
        arr[..., 3] = a.astype(np.uint8)
        self.glare = Image.fromarray(arr, "RGBA")


def _ball_state(u, p):
    """Ball in ground frame at normalised time u: (ground angle, radius factor, hop height)."""
    th_b = p["ball_end"] + p["Bt"] * (1 - u) ** 2.6
    u0, u1 = 0.60, 0.86
    r_t, r_p = 0.8175, 0.6825
    if u < u0:
        r = r_t
        hop = 0.0
        delta = 0.0
    elif u < u1:
        k = smoothstep((u - u0) / (u1 - u0))
        r = lerp(r_t, r_p, k) + 0.012 * math.sin((u - u0) * 95) * (1 - k)
        hop = 0.0
        delta = 0.0
    else:
        s = (u - u1) / (1 - u1)
        r = r_p
        hop = math.exp(-5 * s) * abs(math.sin(2 * math.pi * 2.0 * s))
        delta = p["wob"] * math.exp(-4 * s) * math.sin(2 * math.pi * 2.5 * s)
    return th_b + delta, r, hop


def render_spin(number, path, size=400, fps=16, seconds=4.6, lang="fr", seed=None, scene=None):
    """Roulette spin GIF that lands exactly on `number` (0..36). Plays once, ends on the result."""
    if not 0 <= number <= 36:
        raise ValueError("number must be 0..36")
    rng = random.Random(seed if seed is not None else random.random())
    sc = scene or RouletteScene()
    S, C, R = sc.S, sc.C, sc.Rpx
    tx = TEXTS[lang]
    local = WHEEL_ORDER.index(number) * 360 / 37
    p = {
        "ball_end": rng.uniform(0, 360),
        "Bt": rng.uniform(1700, 2150),
        "Wt": rng.uniform(520, 700),
        "wob": rng.choice([-1, 1]) * rng.uniform(6.5, 9),
    }
    th_w_end = p["ball_end"] - local
    n_spin = int(seconds * fps)
    n_res = 18
    frames, durations = [], []
    base = sc.base
    star_rng = random.Random(7 + number)
    sparks = [(star_rng.uniform(0, 360), star_rng.uniform(20, 34), star_rng.uniform(0, 1)) for _ in range(7)]
    c_name, parts, c_rgb = number_info(number, lang)

    def wheel_angle(u):
        return th_w_end - p["Wt"] * (1 - u) ** 1.8

    def draw_banner(ov, text, scale=1.0, cy=28):
        f = font(FONT_SERIF, 18 * S * scale)
        tw = ImageDraw.Draw(ov).textlength(text, font=f)
        w, h = tw + 44 * S * scale, 36 * S * scale
        cx = 240 * S
        d = ImageDraw.Draw(ov)
        d.rounded_rectangle([cx - w / 2, cy * S - h / 2, cx + w / 2, cy * S + h / 2], radius=h / 2, fill=(8, 14, 12, 215), outline=GOLD + (255,), width=int(2 * S * scale))
        d.text((cx, cy * S + S * 0.5), text, font=f, fill=GOLD_L + (255,), anchor="mm")

    total = n_spin + 1 + n_res
    for fi in range(total):
        u = min(1.0, fi / n_spin)
        res_k = max(0, fi - n_spin)
        fr = base.copy()
        wa = wheel_angle(u)
        rot = sc.wheel.rotate(-wa, resample=Image.BICUBIC)
        paste(fr, rot, C[0] - sc.D / 2, C[1] - sc.D / 2)
        ov = Image.new("RGBA", fr.size, (0, 0, 0, 0))
        # trail + ball
        for k, al in ((3, 0.18), (2, 0.3), (1, 0.5), (0, 1.0)):
            uu = max(0.0, u - k * 0.0014) if u < 1 else 1.0
            ang, rf, hop = _ball_state(uu, p)
            bx, by = point(C, rf * R, ang)
            ball, shadow = sc.ball_sprite(1 + 0.45 * hop)
            if k == 0:
                off = (3 + 9 * hop) * S
                paste_center(ov, with_alpha(shadow, 0.5 * (1 - 0.5 * hop)), bx + off * 0.7, by + off)
            paste_center(ov, ball if k == 0 else with_alpha(ball, al * 0.55), bx, by)
        fr.alpha_composite(ov)
        fr.alpha_composite(sc.glare)
        ov = Image.new("RGBA", fr.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        # banner
        if res_k == 0 and fi <= n_spin:
            text = tx["bets"] if u < 0.2 else (tx["done"] if u < 0.5 else tx["nomore"])
            draw_banner(ov, text)
        else:
            k = min(1.0, res_k / 9)
            sc_pop = 0.55 + 0.45 * ease_out_back(k)
            f = font(FONT_SERIF, 17 * S * sc_pop)
            label = "  ·  ".join(parts)
            lw = d.textlength(label, font=f)
            chip_r = 17 * S * sc_pop
            w = lw + chip_r * 2 + 54 * S * sc_pop
            h = 40 * S * sc_pop
            cx, cy = 240 * S, 28 * S
            d.rounded_rectangle([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2], radius=h / 2, fill=(8, 14, 12, 230), outline=GOLD + (255,), width=int(2 * S * sc_pop))
            ccx = cx - w / 2 + 12 * S * sc_pop + chip_r
            d.ellipse([ccx - chip_r, cy - chip_r, ccx + chip_r, cy + chip_r], fill=c_rgb + (255,), outline=GOLD_L + (255,), width=int(2 * S * sc_pop))
            d.text((ccx, cy + S * 0.5), str(number), font=font(FONT_SANS, 18 * S * sc_pop), fill=(255, 255, 255, 255), anchor="mm")
            d.text((ccx + chip_r + 10 * S * sc_pop + lw / 2, cy + S * 0.5), label, font=f, fill=GOLD_L + (255,), anchor="mm")
            # halo + sparkles on the winning pocket
            ang, rf, _ = _ball_state(1.0, p)
            bx, by = point(C, rf * R, ang)
            pulse = (res_k % 12) / 12
            rr = (12 + 14 * pulse) * S
            d.ellipse([bx - rr, by - rr, bx + rr, by + rr], outline=GOLD_L + (int(220 * (1 - pulse)),), width=int(2.4 * S))
            rr2 = (10 + 5 * math.sin(res_k * 0.9)) * S
            d.ellipse([bx - rr2, by - rr2, bx + rr2, by + rr2], outline=GOLD_L + (150,), width=int(1.6 * S))
            for a, dist, ph in sparks:
                tw = abs(math.sin((res_k / 6 + ph) * math.pi))
                if tw < 0.15:
                    continue
                sx, sy = point((bx, by), dist * S * 1.1, a + res_k * 4)
                d.polygon(star_poly(sx, sy, 6.5 * S * tw, rot=a), fill=(255, 244, 200, int(255 * tw)))
        fr.alpha_composite(ov)
        # bottom title
        ov = Image.new("RGBA", fr.size, (0, 0, 0, 0))
        ImageDraw.Draw(ov).text((240 * S, 466 * S), tx["title"], font=font(FONT_SERIF, 11 * S), fill=GOLD + (200,), anchor="mm")
        fr.alpha_composite(ov)
        out = fr.convert("RGB").resize((size, size), Image.LANCZOS)
        frames.append(out)
        durations.append(1000 // fps)
    durations[-1] = 8000
    # start: hold first frame a moment so the "place your bets" line is readable
    durations[0] = 700
    return save_gif(frames, durations, path)


# --------------------------------------------------------------------------- win / lose
W2, H2 = 480, 270


def marquee_points(inset=11, spacing=22):
    x0, y0, x1, y1 = inset, inset, W2 - inset, H2 - inset
    per = 2 * (x1 - x0) + 2 * (y1 - y0)
    n = int(round(per / spacing / 3)) * 3
    pts = []
    for i in range(n):
        s = per * i / n
        if s < x1 - x0:
            pts.append((x0 + s, y0))
        elif s < (x1 - x0) + (y1 - y0):
            pts.append((x1, y0 + s - (x1 - x0)))
        elif s < 2 * (x1 - x0) + (y1 - y0):
            pts.append((x1 - (s - (x1 - x0) - (y1 - y0)), y1))
        else:
            pts.append((x0, y1 - (s - 2 * (x1 - x0) - (y1 - y0))))
    return pts


def draw_marquee(fr, S, frame_idx, on_color, off_color, glow, chase=True, density=3, flicker=None):
    pts = marquee_points()
    d = ImageDraw.Draw(fr)
    for i, (x, y) in enumerate(pts):
        on = ((i - frame_idx // 2) % density == 0) if chase else False
        if flicker is not None:
            on = flicker(i)
        if on:
            paste_center(fr, glow, x * S, y * S)
            r = 3.6 * S
            d.ellipse([x * S - r, y * S - r, x * S + r, y * S + r], fill=on_color + (255,))
            r2 = 1.6 * S
            d.ellipse([x * S - r2 - S * .6, y * S - r2 - S * .6, x * S + r2 - S * .6, y * S + r2 - S * .6], fill=(255, 255, 240, 255))
        else:
            r = 3.2 * S
            d.ellipse([x * S - r, y * S - r, x * S + r, y * S + r], fill=off_color + (255,))


def frame_border(fr, S, color):
    d = ImageDraw.Draw(fr)
    d.rounded_rectangle([5 * S, 5 * S, (W2 - 5) * S, (H2 - 5) * S], radius=14 * S, outline=color + (255,), width=int(2 * S))
    d.rounded_rectangle([17 * S, 17 * S, (W2 - 17) * S, (H2 - 17) * S], radius=8 * S, outline=color + (90,), width=int(1 * S))


def gold_text_layer(text, fnt, stroke=4, extrude=7, pad=44, fill_stops=None, ext_col=(110, 60, 8), stroke_col=(62, 26, 0)):
    tmp = ImageDraw.Draw(Image.new("L", (1, 1)))
    bb = tmp.textbbox((0, 0), text, font=fnt, stroke_width=stroke)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    Wt, Ht = tw + 2 * pad, th + 2 * pad + extrude
    ox, oy = pad - bb[0], pad - bb[1]
    lay = Image.new("RGBA", (Wt, Ht), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    for k in range(extrude, 0, -1):
        d.text((ox, oy + k), text, font=fnt, fill=ext_col + (255,), stroke_width=stroke, stroke_fill=ext_col + (255,))
    d.text((ox, oy), text, font=fnt, fill=(255, 255, 255, 255), stroke_width=stroke, stroke_fill=stroke_col + (255,))
    mask = Image.new("L", (Wt, Ht), 0)
    ImageDraw.Draw(mask).text((ox, oy), text, font=fnt, fill=255)
    stops = fill_stops or [(0, (255, 248, 206)), (0.46, (255, 208, 92)), (0.54, (240, 164, 44)), (1, (190, 108, 20))]
    yy = np.arange(Ht, dtype=np.float32)[:, None] * np.ones((1, Wt), np.float32)
    t = np.clip((yy - pad) / max(1, th), 0, 1)
    g = Image.fromarray(grad_stops(t, stops).astype(np.uint8), "RGB").convert("RGBA")
    lay.paste(g, mask=mask)
    return lay, mask


def shine_on(layer, mask, pos, width=0.18):
    """Diagonal white band sweeping across the filled glyphs; pos in 0..1+."""
    arr = np.asarray(layer).astype(np.float32)
    h, w = mask.size[1], mask.size[0]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    x = (xx + yy * 0.45) / (w + h * 0.45)
    band = np.clip(1 - np.abs(x - (pos * 1.5 - 0.25)) / width, 0, 1) ** 1.5
    m = np.asarray(mask).astype(np.float32) / 255
    k = (band * m * 0.9)[..., None]
    arr[..., :3] = arr[..., :3] * (1 - k) + 255 * k
    return Image.fromarray(arr.astype(np.uint8), "RGBA")


def coin_sprite(d, wfrac):
    k = 4
    big = Image.new("RGBA", (d * k, d * k), (0, 0, 0, 0))
    w = max(int(d * k * wfrac), 4 * k)
    cx, cy = d * k / 2, d * k / 2
    dr = ImageDraw.Draw(big)
    dr.ellipse([cx - w / 2, 0, cx + w / 2, d * k], fill=GOLD_D + (255,))
    if wfrac > 0.22:
        dr.ellipse([cx - w / 2 + k * 1.2, k * 1.2, cx + w / 2 - k * 1.2, d * k - k * 1.2], fill=(240, 188, 60, 255))
        iw = w * 0.74
        dr.ellipse([cx - iw / 2, d * k * 0.13, cx + iw / 2, d * k * 0.87], fill=(255, 226, 120, 255), outline=(206, 148, 36, 255), width=int(k * 1.1))
        sw = w * 0.36
        dr.polygon(star_poly(cx, cy, d * k * 0.27 * (sw / (d * k * 0.27)) if False else min(sw * 1.0, d * k * 0.28), inner=0.46), fill=(222, 156, 40, 255))
        dr.arc([cx - w / 2 + k * 3, k * 3, cx + w / 2 - k * 3, d * k - k * 3], 200, 260, fill=(255, 250, 210, 255), width=int(k * 1.4))
    else:
        dr.ellipse([cx - w / 2 + k, k, cx + w / 2 - k, d * k - k], fill=(246, 200, 76, 255))
    return big.resize((max(2, int(d * wfrac)), d), Image.LANCZOS)


def chip_topdown(d, color, label=None, k=4):
    big = Image.new("RGBA", (d * k, d * k), (0, 0, 0, 0))
    dr = ImageDraw.Draw(big)
    c = d * k / 2
    r = c - k
    dr.ellipse([c - r, c - r, c + r, c + r], fill=color + (255,))
    for i in range(8):  # edge spots
        a = i * 45 + 22.5
        poly = arc_poly((c, c), r * 0.80, r, a - 11, a + 11, 4)
        dr.polygon(poly, fill=(246, 244, 236, 255))
    dr.ellipse([c - r * 0.72, c - r * 0.72, c + r * 0.72, c + r * 0.72], outline=(246, 244, 236, 255), width=int(k * 1.6))
    dr.ellipse([c - r * 0.66, c - r * 0.66, c + r * 0.66, c + r * 0.66], fill=shade(color, 1.12) + (255,))
    dr.ellipse([c - r * 0.5, c - r * 0.5, c + r * 0.5, c + r * 0.5], fill=(246, 244, 236, 255))
    if label:
        fs = r * (0.62 if len(label) < 3 else 0.5 if len(label) < 4 else 0.38)
        dr.text((c, c + k * 0.5), label, font=font(FONT_SANS, fs), fill=shade(color, 0.7) + (255,), anchor="mm")
    dr.ellipse([c - r, c - r, c + r, c + r], outline=shade(color, 0.55) + (255,), width=int(k * 1.2))
    return big.resize((d, d), Image.LANCZOS)


def _wrap_loop(v, period, margin):
    return (v % period) - margin


def render_win(path, title=None, subtitle=None, lang="fr", seed=3, size=480, fps=20, frames_n=60):
    tx = TEXTS[lang]
    title = title or tx["win"]
    subtitle = subtitle if subtitle is not None else tx["win_sub"]
    S = SS
    rng = random.Random(seed)
    T = frames_n
    cx0, cy0 = W2 / 2, H2 / 2 - 6
    # background + rays + vignette
    bg = radial_image((W2 * S, H2 * S), (cx0 * S, cy0 * S), [(0, (24, 132, 82)), (0.6, (10, 78, 50)), (1.0, (2, 26, 18))], 300 * S).convert("RGBA")
    vm = vignette_mask((W2 * S, H2 * S), 0.5)
    bg = Image.fromarray((np.asarray(bg).astype(np.float32) * np.dstack([vm, vm, vm, np.ones_like(vm)])).astype(np.uint8), "RGBA")
    ray_mask = radial_image((W2 * S, H2 * S), (cx0 * S, cy0 * S), [(0, (255, 255, 255)), (1.0, (0, 0, 0))], 300 * S).convert("L")
    glow = glow_sprite(14 * S, (255, 214, 120), 0.9)
    # title / subtitle layers
    tf = font(FONT_SERIF, 74 * S)
    tl, tmask = gold_text_layer(title, tf, stroke=int(3.5 * S), extrude=int(6 * S), pad=int(30 * S))
    maxw = 380 * S
    if tl.width > maxw + 60 * S:
        f = (maxw + 60 * S) / tl.width
        tf = font(FONT_SERIF, 74 * S * f)
        tl, tmask = gold_text_layer(title, tf, stroke=int(3.5 * S * f), extrude=int(6 * S * f), pad=int(30 * S))
    tglow = tl.getchannel("A").filter(ImageFilter.GaussianBlur(14 * S))
    tglow_rgba = Image.new("RGBA", tl.size, (255, 196, 70, 0))
    tglow_rgba.putalpha(tglow.point(lambda v: int(v * 0.85)))
    # confetti + coins definitions (all wrap seamlessly over T frames)
    colors = [(230, 40, 52), (255, 214, 110), (246, 246, 240), (60, 200, 120), (255, 150, 40)]
    conf = []
    for _ in range(46):
        conf.append(dict(x=rng.uniform(0, W2), y0=rng.uniform(0, H2 + 40), k=rng.choice([1, 1, 2]),
                         sw=rng.choice([1, 2]), ph=rng.uniform(0, 6.28), spin=rng.choice([1, 2, 3]) * rng.choice([-1, 1]),
                         col=rng.choice(colors), w=rng.uniform(5, 8), h=rng.uniform(3, 4.5)))
    cs = 25
    coin_frames = [coin_sprite(cs * S, max(0.1, abs(math.cos(math.pi * i / 12)))) for i in range(12)]
    coins = []
    for _ in range(26):
        coins.append(dict(x=rng.uniform(10, W2 - 10), y0=rng.uniform(0, H2 + 60), k=rng.choice([1, 1, 2]),
                          sw=rng.choice([1, 2]), ph=rng.uniform(0, 1), spin=rng.choice([2, 3, 4]),
                          front=rng.random() < 0.3, sc=rng.uniform(0.8, 1.2)))
    frames, durs = [], []
    sub_font = font(FONT_SERIF, 19 * S)
    for fi in range(T):
        t = fi / T
        fr = bg.copy()
        # sun rays
        ov = Image.new("RGBA", fr.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        n = 20
        rot = t * 360 / n * 2  # two wedges per loop -> seamless
        for i in range(0, n, 2):
            a0, a1 = rot + i * 360 / n, rot + (i + 1) * 360 / n
            d.polygon([(cx0 * S, cy0 * S), point((cx0 * S, cy0 * S), 420 * S, a0), point((cx0 * S, cy0 * S), 420 * S, a1)], fill=(255, 224, 140, 70))
        ov.putalpha(ImageChops.multiply(ov.getchannel("A"), ray_mask))
        fr.alpha_composite(ov)
        # confetti & coins behind
        ov = Image.new("RGBA", fr.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        for c in conf:
            y = _wrap_loop(c["y0"] + c["k"] * (H2 + 40) * t, H2 + 40, 20)
            x = c["x"] + 9 * math.sin(2 * math.pi * (c["sw"] * t) + c["ph"])
            ang = 2 * math.pi * (c["spin"] * t) + c["ph"]
            wv = c["w"] * abs(math.cos(ang * 2)) + 1.2
            ca, sa = math.cos(ang), math.sin(ang)
            pts = [(-wv, -c["h"]), (wv, -c["h"]), (wv, c["h"]), (-wv, c["h"])]
            d.polygon([((x + px * ca - py * sa) * S, (y + px * sa + py * ca) * S) for px, py in pts], fill=c["col"] + (235,))
        fr.alpha_composite(ov)
        for c in coins:
            if c["front"]:
                continue
            y = _wrap_loop(c["y0"] + c["k"] * (H2 + 60) * t, H2 + 60, 30)
            x = c["x"] + 8 * math.sin(2 * math.pi * (c["sw"] * t) + c["ph"] * 6.28)
            spr = coin_frames[int((c["spin"] * t + c["ph"]) * 12) % 12]
            paste_center(fr, spr, x * S, y * S)
        # title with pop + shine
        if fi < 10:
            sc_t = lerp(0.62, 1.0, ease_out_back(fi / 9))
        else:
            sc_t = 1.0 + 0.025 * math.sin(2 * math.pi * 2 * (fi - 12) / T)
        shine_pos = (fi - 14) / 22 if 14 <= fi <= 36 else -1
        tt = shine_on(tl, tmask, shine_pos) if shine_pos >= 0 else tl
        comb = tglow_rgba.copy()
        comb.alpha_composite(tt)
        tw_, th_ = int(comb.width * sc_t), int(comb.height * sc_t)
        comb = comb.resize((max(2, tw_), max(2, th_)), Image.LANCZOS)
        ty = cy0 - 14
        paste_center(fr, comb, cx0 * S, ty * S)
        # subtitle pill
        if subtitle and fi >= 6:
            k = min(1.0, (fi - 6) / 8)
            ov = Image.new("RGBA", fr.size, (0, 0, 0, 0))
            d = ImageDraw.Draw(ov)
            sw_ = d.textlength(subtitle, font=sub_font) + 40 * S
            sy = (cy0 + 66 + (1 - ease_out_back(k)) * 24) * S
            d.rounded_rectangle([cx0 * S - sw_ / 2, sy - 17 * S, cx0 * S + sw_ / 2, sy + 17 * S], radius=17 * S, fill=(6, 30, 22, 235), outline=GOLD + (255,), width=int(2 * S))
            d.text((cx0 * S, sy + S * 0.5), subtitle, font=sub_font, fill=GOLD_L + (255,), anchor="mm")
            fr.alpha_composite(with_alpha(ov, k))
        for c in coins:
            if not c["front"]:
                continue
            y = _wrap_loop(c["y0"] + c["k"] * (H2 + 60) * t, H2 + 60, 30)
            x = c["x"] + 8 * math.sin(2 * math.pi * (c["sw"] * t) + c["ph"] * 6.28)
            spr = coin_frames[int((c["spin"] * t + c["ph"]) * 12) % 12]
            spr = spr.resize((max(2, int(spr.width * 1.3)), int(spr.height * 1.3)), Image.LANCZOS)
            paste_center(fr, spr, x * S, y * S)
        # sparkles
        ov = Image.new("RGBA", fr.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        for j in range(9):
            r2 = random.Random(100 + j)
            sx, sy = r2.uniform(60, W2 - 60), r2.uniform(50, H2 - 50)
            tw = abs(math.sin((t * 2 + r2.random()) * math.pi))
            if tw > 0.2:
                d.polygon(star_poly(sx * S, sy * S, 9 * S * tw, rot=0.0), fill=(255, 248, 215, int(255 * tw)))
        fr.alpha_composite(ov)
        frame_border(fr, S, GOLD)
        draw_marquee(fr, S, fi, (255, 214, 110), (120, 84, 28), glow)
        frames.append(fr.convert("RGB").resize((size, int(size * H2 / W2)), Image.LANCZOS))
        durs.append(1000 // fps)
    return save_gif(frames, durs, path, loop=0)


def render_lose(path, title=None, subtitle=None, lang="fr", seed=5, size=480, fps=20, frames_n=60):
    tx = TEXTS[lang]
    title = title or tx["lose"]
    subtitle = subtitle if subtitle is not None else tx["lose_sub"]
    S = SS
    rng = random.Random(seed)
    T = frames_n
    cx0, cy0 = W2 / 2, H2 / 2 - 8
    bg0 = radial_image((W2 * S, H2 * S), (cx0 * S, cy0 * S), [(0, (96, 14, 24)), (0.6, (44, 6, 12)), (1.0, (8, 1, 4))], 300 * S)
    vm = vignette_mask((W2 * S, H2 * S), 0.65)
    bg_arr = np.asarray(bg0).astype(np.float32) * vm
    glow_off = glow_sprite(12 * S, (230, 60, 40), 0.8)
    # neon title
    tf = font(FONT_SERIF, 86 * S)
    tmp = ImageDraw.Draw(Image.new("L", (1, 1)))
    if tmp.textlength(title, font=tf) > 360 * S:
        tf = font(FONT_SERIF, 86 * S * 360 * S / tmp.textlength(title, font=tf))
    bb = tmp.textbbox((0, 0), title, font=tf, stroke_width=5 * S)
    pad = 50 * S
    Wt, Ht = bb[2] - bb[0] + 2 * pad, bb[3] - bb[1] + 2 * pad
    ox, oy = pad - bb[0], pad - bb[1]

    def neon(on):
        lay = Image.new("RGBA", (Wt, Ht), (0, 0, 0, 0))
        d = ImageDraw.Draw(lay)
        if on:
            g = Image.new("RGBA", (Wt, Ht), (0, 0, 0, 0))
            ImageDraw.Draw(g).text((ox, oy), title, font=tf, fill=(255, 40, 50, 255), stroke_width=7 * S, stroke_fill=(255, 40, 50, 255))
            g = g.filter(ImageFilter.GaussianBlur(14 * S))
            g.putalpha(g.getchannel("A").point(lambda v: min(255, int(v * 1.0))))
            lay.alpha_composite(g)
            d.text((ox, oy), title, font=tf, fill=(255, 214, 218, 255), stroke_width=int(4.5 * S), stroke_fill=(228, 28, 44, 255))
        else:
            d.text((ox, oy), title, font=tf, fill=(120, 60, 64, 255), stroke_width=int(4.5 * S), stroke_fill=(78, 18, 24, 255))
        return lay

    neon_on, neon_off = neon(True), neon(False)
    chips = []
    chip_cols = [(170, 28, 36), (34, 34, 40), (120, 20, 28), (70, 70, 78)]
    chip_sprs = [chip_topdown(30 * S, c) for c in chip_cols]
    for _ in range(18):
        chips.append(dict(x=rng.uniform(14, W2 - 14), y0=rng.uniform(0, H2 + 60), k=rng.choice([1, 1, 2]), sw=rng.choice([1, 2]),
                          ph=rng.uniform(0, 1), spin=rng.choice([1, 2, 3]), spr=rng.randrange(4), sc=rng.uniform(0.8, 1.15)))
    flick_frames = {14, 17, 18, 20, 31, 32, 33, 34, 35, 47, 50}
    sub_font = font(FONT_SERIF, 18 * S)
    frames, durs = [], []
    for fi in range(T):
        t = fi / T
        pulse = 0.9 + 0.1 * math.sin(2 * math.pi * t)
        fr = Image.fromarray(np.clip(bg_arr * pulse, 0, 255).astype(np.uint8), "RGB").convert("RGBA")
        # falling chips
        for ch in chips:
            y = _wrap_loop(ch["y0"] + ch["k"] * (H2 + 60) * t, H2 + 60, 30)
            x = ch["x"] + 7 * math.sin(2 * math.pi * (ch["sw"] * t) + ch["ph"] * 6.28)
            sq = max(0.22, abs(math.cos(2 * math.pi * (ch["spin"] * t + ch["ph"]))))
            spr = chip_sprs[ch["spr"]]
            sz = int(spr.width * ch["sc"])
            spr = spr.resize((sz, max(3, int(sz * sq))), Image.LANCZOS)
            paste_center(fr, with_alpha(spr, 0.85), x * S, y * S)
        # neon sign
        ty = cy0 - 14
        sx = 0
        if fi < 10:  # glitchy shake at the start, sign already readable on frame 0
            sx = (4 if fi % 2 else -4) * (10 - fi) / 10
            ty += (2 if fi % 3 == 0 else -2) * (10 - fi) / 10
        on = not (fi in flick_frames and fi % 2 == 1) and not (fi in (31, 33, 35, 47))
        lay = neon_on if on else neon_off
        paste_center(fr, lay, (cx0 + sx) * S, ty * S)
        # subtitle
        if subtitle and fi >= 10:
            k = min(1.0, (fi - 10) / 8)
            ov = Image.new("RGBA", fr.size, (0, 0, 0, 0))
            d = ImageDraw.Draw(ov)
            sw_ = d.textlength(subtitle, font=sub_font) + 38 * S
            sy = (cy0 + 68 + (1 - ease_out_back(k)) * 20) * S
            d.rounded_rectangle([cx0 * S - sw_ / 2, sy - 16 * S, cx0 * S + sw_ / 2, sy + 16 * S], radius=16 * S, fill=(14, 3, 6, 235), outline=(214, 70, 74, 255), width=int(2 * S))
            d.text((cx0 * S, sy + S * 0.5), subtitle, font=sub_font, fill=(255, 190, 192, 255), anchor="mm")
            fr.alpha_composite(with_alpha(ov, k))
        frame_border(fr, S, (176, 50, 56))
        draw_marquee(fr, S, fi, (255, 90, 70), (58, 18, 18), glow_off, chase=False,
                     flicker=lambda i, fi=fi: ((i * 7 + fi // 3) % 9 == 0))
        frames.append(fr.convert("RGB").resize((size, int(size * H2 / W2)), Image.LANCZOS))
        durs.append(1000 // fps)
    return save_gif(frames, durs, path, loop=0)


def render_chips(outdir, size=128):
    os.makedirs(outdir, exist_ok=True)
    spec = [("1", (150, 150, 158)), ("5", (200, 30, 40)), ("10", (36, 96, 200)), ("25", (24, 150, 80)),
            ("50", (232, 120, 28)), ("100", (30, 30, 36)), ("500", (122, 52, 170)), ("1000", (212, 160, 44))]
    out = []
    for lab, col in spec:
        p = os.path.join(outdir, f"chip_{lab}.png")
        chip_topdown(size, col, lab).save(p)
        out.append(p)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("spin"); s.add_argument("number", type=int); s.add_argument("-o", "--out", default="spin.gif")
    s.add_argument("--lang", default="fr", choices=TEXTS); s.add_argument("--seed", type=int); s.add_argument("--size", type=int, default=400)
    s = sub.add_parser("spin-all"); s.add_argument("outdir"); s.add_argument("--lang", default="fr", choices=TEXTS); s.add_argument("--size", type=int, default=400)
    for name in ("win", "lose"):
        s = sub.add_parser(name); s.add_argument("-o", "--out", default=f"{name}.gif")
        s.add_argument("--title"); s.add_argument("--subtitle"); s.add_argument("--lang", default="fr", choices=TEXTS); s.add_argument("--size", type=int, default=480)
    s = sub.add_parser("chips"); s.add_argument("outdir")
    s = sub.add_parser("all"); s.add_argument("outdir"); s.add_argument("--lang", default="fr", choices=TEXTS)
    a = ap.parse_args()
    if a.cmd == "spin":
        print(render_spin(a.number, a.out, size=a.size, lang=a.lang, seed=a.seed))
    elif a.cmd == "spin-all":
        sc = RouletteScene()
        for n in range(37):
            print(render_spin(n, os.path.join(a.outdir, f"spin_{n}.gif"), size=a.size, lang=a.lang, seed=n, scene=sc))
    elif a.cmd == "win":
        print(render_win(a.out, a.title, a.subtitle, a.lang, size=a.size))
    elif a.cmd == "lose":
        print(render_lose(a.out, a.title, a.subtitle, a.lang, size=a.size))
    elif a.cmd == "chips":
        print(*render_chips(a.outdir), sep="\n")
    elif a.cmd == "all":
        o = a.outdir
        sc = RouletteScene()
        for n in range(37):
            render_spin(n, os.path.join(o, "roulette", f"spin_{n}.gif"), lang=a.lang, seed=n, scene=sc)
        print(render_win(os.path.join(o, "win.gif"), lang=a.lang))
        print(render_lose(os.path.join(o, "lose.gif"), lang=a.lang))
        print(*render_chips(os.path.join(o, "chips")), sep="\n")


if __name__ == "__main__":
    main()
