#!/usr/bin/env python3
"""
Sakutina casino — roulette / win / lose GIF generator for a Discord bot.

Flat "stream overlay" look: layered waves, corner brackets, LIVE tag, two-tone heavy titles,
dotted underline, falling suits (the "leaves"), outlined slanted bars, audio-waveform strip.

    python casino_gifs.py spin 17 -o spin_17.gif         # roulette that lands on 17
    python casino_gifs.py spin-all assets/roulette       # 37 pre-rendered spins
    python casino_gifs.py win   -o win.gif  --subtitle "+1 250 jetons"
    python casino_gifs.py lose  -o lose.gif --subtitle "-500 jetons"
    python casino_gifs.py chips assets/chips
    python casino_gifs.py all   assets

    --mascot sakutina.png   transparent PNG of the mascot, shown on the right of win/lose
    --lang fr|en            --jp "大当たり！"  (set --jp "" to hide the Japanese line)

From your bot:
    from casino_gifs import render_spin, render_win, render_lose
    path = await asyncio.to_thread(render_spin, 17, "spin.gif")

Needs Pillow + numpy. Fonts are bundled in ./fonts (see fonts/NOTICE.md).
"""
import argparse
import math
import os
import random

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
FONT_BLACK = os.path.join(HERE, "fonts", "Inter-Black.otf")
FONT_BOLD = os.path.join(HERE, "fonts", "Inter-Bold.otf")
FONT_SYM = os.path.join(HERE, "fonts", "DejaVuSans-Bold.ttf")
FONT_JP = os.path.join(HERE, "fonts", "JP-Gothic-subset.ttf")

SS = 2
DITHER = Image.Dither.NONE

INK = (12, 12, 14)
WHITE = (255, 255, 255)
LIME = (212, 228, 84)

PAL_RED = dict(top=(255, 255, 255), l0=(210, 22, 14), l1=(240, 68, 58), l2=(246, 118, 114), dot=(246, 118, 114), ink=INK, c1=WHITE, c2=INK, tag=INK, br=INK, dots=INK)
PAL_WIN = dict(top=(255, 255, 255), l0=(204, 16, 10), l1=(244, 62, 52), l2=(250, 124, 106), dot=(250, 124, 106), ink=INK, c1=WHITE, c2=INK, tag=INK, br=INK, dots=INK)
PAL_LOSE = dict(top=(206, 212, 236), l0=(44, 52, 108), l1=(76, 90, 158), l2=(124, 138, 194), dot=(124, 138, 194), ink=(8, 10, 26), c1=LIME, c2=WHITE, tag=WHITE, br=WHITE, dots=WHITE)

WHEEL_ORDER = [0, 32, 15, 19, 4, 21, 2, 25, 17, 34, 6, 27, 13, 36, 11, 30, 8, 23,
               10, 5, 24, 16, 33, 1, 20, 14, 31, 9, 22, 18, 29, 7, 28, 12, 35, 3, 26]
RED_NUMBERS = {1, 3, 5, 7, 9, 12, 14, 16, 18, 19, 21, 23, 25, 27, 30, 32, 34, 36}

TEXTS = {
    "fr": dict(bets="FAITES VOS JEUX", done="LES JEUX SONT FAITS", nomore="RIEN NE VA PLUS",
               red="ROUGE", black="NOIR", green="VERT", even="PAIR", odd="IMPAIR", low="MANQUE", high="PASSE",
               zero_sub="LA BANQUE RAFLE", spin_title="ROULETTE", live="LIVE", result="RÉSULTAT",
               win="GAGNÉ !", win_sub="BIEN JOUÉ", win_tag="WIN", lose="PERDU", lose_sub="LA MAISON GAGNE", lose_tag="LOST",
               jp_spin="運命の一球", jp_win="大当たり！", jp_lose="また次回…"),
    "en": dict(bets="PLACE YOUR BETS", done="BETS ARE IN", nomore="NO MORE BETS",
               red="RED", black="BLACK", green="GREEN", even="EVEN", odd="ODD", low="LOW", high="HIGH",
               zero_sub="THE BANK WINS", spin_title="ROULETTE", live="LIVE", result="RESULT",
               win="YOU WIN!", win_sub="WELL PLAYED", win_tag="WIN", lose="YOU LOSE", lose_sub="THE HOUSE WINS", lose_tag="LOST",
               jp_spin="運命の一球", jp_win="大当たり！", jp_lose="また次回…"),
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


def clamp01(t):
    return max(0.0, min(1.0, t))


def smoothstep(t):
    t = clamp01(t)
    return t * t * (3 - 2 * t)


def ease_out_cubic(t):
    return 1 - (1 - clamp01(t)) ** 3


def ease_out_back(t, s=1.70158):
    t = clamp01(t) - 1
    return 1 + t * t * ((s + 1) * t + s)


def ease_out_bounce(t):
    t = clamp01(t)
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


def shade(c, k):
    return tuple(max(0, min(255, int(v * k))) for v in c)


def grad_stops(vals, stops):
    pos = [s[0] for s in stops]
    out = np.empty(vals.shape + (3,), np.float32)
    for ch in range(3):
        out[..., ch] = np.interp(vals, pos, [s[1][ch] for s in stops])
    return out


def annulus(size, c, r0, r1, stops):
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
    x, y = int(round(x)), int(round(y))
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


def tint(spr, color, alpha=1.0):
    out = Image.new("RGBA", spr.size, tuple(color) + (255,))
    out.putalpha(spr.getchannel("A").point(lambda v: int(v * alpha)))
    return out


def star_poly(cx, cy, r, inner=0.2, rot=0.0):
    pts = []
    for i in range(8):
        rr = r if i % 2 == 0 else r * inner
        a = rot + i * math.pi / 4
        pts.append((cx + rr * math.sin(a), cy - rr * math.cos(a)))
    return pts


def save_gif(frames, durations, path, loop=None):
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


def _wrap_loop(v, period, margin):
    return (v % period) - margin


# --------------------------------------------------------------------------- DA building blocks
def waves(W, H, S, t, pal, bases=(0.085, 0.47, 0.70), amps=(0.035, 0.075, 0.08), shift=0.0, cycles=(1, 1, 2)):
    """Three layered wave boundaries, seamless when t goes 0..1 (integer cycles). shift in fractions of H."""
    w, h = W * S, H * S
    x = np.arange(w, dtype=np.float32) / w
    ys = np.arange(h, dtype=np.float32)[:, None]
    img = np.empty((h, w, 3), np.float32)
    img[:] = pal["top"]
    for i, key in enumerate(("l0", "l1", "l2")):
        ph = i * 1.9 + 0.6
        y = (bases[i] + shift * (0.6 + 0.4 * i) + amps[i] * np.sin(2 * math.pi * (1.1 * x + cycles[i] * t) + ph)
             + amps[i] * 0.45 * np.sin(2 * math.pi * (2.3 * x - cycles[i] * t) + ph * 2.1)) * h
        mask = ys >= y[None, :]
        img[mask] = pal[key]
    return Image.fromarray(img.astype(np.uint8), "RGB").convert("RGBA")


def brackets(ov, S, W, H, inset=22, length=52, th=5, col=INK):
    d = ImageDraw.Draw(ov)
    for sx in (0, 1):
        for sy in (0, 1):
            x = inset if sx == 0 else W - inset
            y = inset if sy == 0 else H - inset
            dx = 1 if sx == 0 else -1
            dy = 1 if sy == 0 else -1
            hx0, hx1 = sorted([(x - dx * th / 2) * S, (x + dx * length) * S])
            d.rectangle([hx0, (y - th / 2) * S, hx1, (y + th / 2) * S], fill=col + (255,))
            vy0, vy1 = sorted([(y - dy * th / 2) * S, (y + dy * length) * S])
            d.rectangle([(x - th / 2) * S, vy0, (x + th / 2) * S, vy1], fill=col + (255,))


def spaced(d, x, y, text, fnt, fill, spacing):
    """Letter-spaced text, baseline anchor; returns the width."""
    cx = x
    for ch in text:
        d.text((cx, y), ch, font=fnt, fill=fill, anchor="ls")
        cx += fnt.getlength(ch) + spacing
    return cx - x - spacing


def spaced_width(text, fnt, spacing):
    return sum(fnt.getlength(c) for c in text) + spacing * (len(text) - 1)


def fit_font(path, text, maxw, size):
    f = font(path, size)
    w = f.getlength(text)
    if w > maxw:
        f = font(path, size * maxw / w)
    return f


def two_tone(d, x, y, text, fnt, c1, c2, split=None):
    split = split if split is not None else max(1, round(len(text) * 0.38))
    a, b = text[:split], text[split:]
    d.text((x, y), a, font=fnt, fill=c1 + (255,), anchor="ls")
    d.text((x + fnt.getlength(a), y), b, font=fnt, fill=c2 + (255,), anchor="ls")
    return fnt.getlength(text)


def dotted(d, x0, x1, y, S, col, step=7.0, r=1.7):
    x = x0
    while x <= x1:
        d.ellipse([(x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S], fill=col + (255,))
        x += step


def live_tag(d, S, x, y, label, pal, on=True):
    r = 8.5
    d.ellipse([(x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S], fill=(pal["dot"] if on else shade(pal["dot"], 0.82)) + (255,), outline=WHITE + (255,), width=int(3 * S))
    d.text(((x + r + 8) * S, (y + 5.2) * S), label, font=font(FONT_BLACK, 16 * S), fill=pal["tag"] + (255,), anchor="ls")


def jp_line(d, S, x, y, text, accent=LIME, size=24, col=WHITE):
    if not text or not os.path.exists(FONT_JP):
        return
    f = font(FONT_JP, size * S)
    w = f.getlength(text)
    d.text((x * S, y * S), text, font=f, fill=col + (255,), anchor="ls")
    d.rectangle([x * S, (y + 7) * S, (x + w / S) * S, (y + 10) * S], fill=accent + (255,))


class Suits:
    """Falling suit symbols = the leaves of the original banner. Seamless over t in 0..1 if loops are integers."""

    def __init__(self, W, H, S, n=16, seed=1, palette=((255, 255, 255, 0.28), (12, 12, 14, 0.22))):
        rng = random.Random(seed)
        base = font(FONT_SYM, 44 * S)
        glyphs = []
        for ch in "♠♥♦♣":
            im = Image.new("RGBA", (60 * S, 60 * S), (0, 0, 0, 0))
            ImageDraw.Draw(im).text((30 * S, 32 * S), ch, font=base, fill=(255, 255, 255, 255), anchor="mm")
            glyphs.append(im)
        self.W, self.H, self.S = W, H, S
        self.items = []
        for _ in range(n):
            g = rng.choice(glyphs)
            sz = int(rng.uniform(13, 27) * S * 60 / 44)
            c = rng.choice(palette)
            self.items.append(dict(spr=tint(g.resize((sz, sz), Image.LANCZOS), c[:3], c[3]), x=rng.uniform(0, W), y0=rng.uniform(0, H + 60),
                                   k=rng.choice([1, 1, 2]), sw=rng.choice([1, 2]), ph=rng.uniform(0, 6.28), spin=rng.choice([1, 1, 2]) * rng.choice([-1, 1]),
                                   a0=rng.uniform(0, 360), amp=rng.uniform(8, 22)))

    def draw(self, fr, t, speed=1.0):
        W, H, S = self.W, self.H, self.S
        for p in self.items:
            y = _wrap_loop(p["y0"] + p["k"] * (H + 60) * t * speed, H + 60, 30)
            x = p["x"] + p["amp"] * math.sin(2 * math.pi * (p["sw"] * t) + p["ph"])
            spr = p["spr"].rotate(p["a0"] + 360 * p["spin"] * t, resample=Image.BICUBIC, expand=True)
            paste_center(fr, spr, x * S, y * S)


class DiagBars:
    """Outlined slanted rounded bars (banner 1)."""

    def __init__(self, S, length=300, thick=30, spacing=46, angle=38, alpha=120):
        self.S, self.spacing, self.angle = S, spacing, angle
        im = Image.new("RGBA", (int((length + 8) * S), int((thick + 8) * S)), (0, 0, 0, 0))
        ImageDraw.Draw(im).rounded_rectangle([4 * S, 4 * S, (length + 4) * S, (thick + 4) * S], radius=thick / 2 * S, outline=(255, 255, 255, alpha), width=int(2 * S))
        self.spr = im.rotate(angle, resample=Image.BICUBIC, expand=True)

    def draw(self, fr, cx, cy, n=5, t=0.0):
        S = self.S
        a = math.radians(self.angle)
        for i in range(-n, n + 1):
            off = (i + t) * self.spacing * S
            paste_center(fr, self.spr, cx * S + off * math.sin(a), cy * S + off * math.cos(a))


def waveform(d, S, x, y, n, amp, t, col=INK, alpha=215, bw=4, gap=3.4, maxh=34, seed=2):
    for i in range(n):
        v = abs(math.sin(i * 1.71 + t * 17 + seed)) * abs(math.sin(i * 0.63 + t * 9.3)) * 0.8 + 0.2
        h = 2.0 + (maxh - 2.0) * amp * v
        x0 = x + i * (bw + gap)
        d.rounded_rectangle([x0 * S, (y - h) * S, (x0 + bw) * S, y * S], radius=bw / 2 * S, fill=col + (alpha,))


def chip_art(d_px, body, notch, center, glyph, glyph_col, k=3):
    big = Image.new("RGBA", (d_px * k, d_px * k), (0, 0, 0, 0))
    dr = ImageDraw.Draw(big)
    c = d_px * k / 2
    r = c - 2 * k
    dr.ellipse([c - r, c - r, c + r, c + r], fill=body + (255,))
    for i in range(8):
        a = i * 45
        dr.polygon(arc_poly((c, c), r * 0.80, r, a - 11, a + 11, 4), fill=notch + (255,))
    dr.ellipse([c - r * 0.70, c - r * 0.70, c + r * 0.70, c + r * 0.70], outline=notch + (255,), width=int(k * 2.2))
    dr.ellipse([c - r * 0.5, c - r * 0.5, c + r * 0.5, c + r * 0.5], fill=center + (255,))
    if glyph:
        dr.text((c, c + k * 1.5), glyph, font=font(FONT_SYM, r * 0.62), fill=glyph_col + (255,), anchor="mm")
    return big.resize((d_px, d_px), Image.LANCZOS)


# --------------------------------------------------------------------------- roulette
def number_info(n, lang="fr"):
    t = TEXTS[lang]
    if n == 0:
        return t["green"], [t["zero_sub"]]
    ck = "red" if n in RED_NUMBERS else "black"
    return t[ck], [t["even"] if n % 2 == 0 else t["odd"], t["low"] if n <= 18 else t["high"]]


def pocket_colors(n):
    if n == 0:
        return LIME, (170, 186, 56)
    if n in RED_NUMBERS:
        return (236, 56, 46), (186, 34, 30)
    return (22, 22, 26), (40, 40, 46)


class RouletteScene:
    W, H = 704, 352
    CX, CY, R = 515, 177, 158

    def __init__(self, S=SS):
        self.S = S
        self.C = (self.CX * S, self.CY * S)
        self.Rpx = self.R * S
        self._build_bowl()
        self._build_wheel()
        self._build_ball()
        self.suits = Suits(self.W, self.H, S, n=15, seed=4)
        self.bars = DiagBars(S)

    def _build_bowl(self):
        S, C, R = self.S, self.C, self.Rpx
        size = (self.W * S, self.H * S)
        bowl = Image.new("RGBA", size, (0, 0, 0, 0))
        sh = Image.new("RGBA", size, (0, 0, 0, 0))
        ImageDraw.Draw(sh).ellipse([C[0] - R, C[1] - R + 9 * S, C[0] + R, C[1] + R + 9 * S], fill=(60, 0, 0, 120))
        bowl.alpha_composite(sh.filter(ImageFilter.GaussianBlur(9 * S)))
        bowl.alpha_composite(annulus(size, C, R * 0.88, R, [(0, (14, 14, 16)), (size[0], (14, 14, 16))]))
        bowl.alpha_composite(annulus(size, C, R * 0.745, R * 0.885, [(R * 0.745, (26, 26, 31)), (R * 0.885, (42, 42, 50))]))
        d = ImageDraw.Draw(bowl)
        d.ellipse([C[0] - R * 0.94, C[1] - R * 0.94, C[0] + R * 0.94, C[1] + R * 0.94], outline=(255, 255, 255, 200), width=int(1.3 * S))
        for k in range(8):
            a = 22.5 + k * 45
            p = point(C, R * 0.815, a)
            w, h = R * 0.022, R * 0.045
            d.polygon([point(p, h, a), point(p, w, a + 90), point(p, h, a + 180), point(p, w, a - 90)], fill=WHITE + (255,))
        self.bowl = bowl

    def _build_wheel(self):
        S, R = self.S, self.Rpx
        D = int(2 * R * 0.76) + 4 * S
        self.D = D
        c = (D / 2, D / 2)
        img = Image.new("RGBA", (D, D), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.ellipse([c[0] - R * 0.46, c[1] - R * 0.46, c[0] + R * 0.46, c[1] + R * 0.46], fill=INK + (255,))
        step = 360 / 37
        for i, num in enumerate(WHEEL_ORDER):
            a0, a1 = (i - 0.5) * step, (i + 0.5) * step
            hi, lo = pocket_colors(num)
            d.polygon(arc_poly(c, R * 0.46, R * 0.62, a0, a1, 6), fill=lo + (255,))
            d.polygon(arc_poly(c, R * 0.62, R * 0.748, a0, a1, 8), fill=hi + (255,))
        for i in range(37):
            a = (i - 0.5) * step
            d.line([point(c, R * 0.46, a), point(c, R * 0.748, a)], fill=WHITE + (255,), width=max(1, int(1.1 * S)))
        for rr, wd in [(R * 0.747, 2.0), (R * 0.62, 1.0), (R * 0.465, 2.4)]:
            d.ellipse([c[0] - rr, c[1] - rr, c[0] + rr, c[1] + rr], outline=WHITE + (255,), width=max(1, int(wd * S)))
        nf = font(FONT_BOLD, R * 0.066)
        for i, num in enumerate(WHEEL_ORDER):
            a = i * step
            tile = Image.new("RGBA", (int(R * 0.2), int(R * 0.2)), (0, 0, 0, 0))
            col = INK if num == 0 else WHITE
            ImageDraw.Draw(tile).text((tile.width / 2, tile.height / 2), str(num), font=nf, fill=col + (255,), anchor="mm")
            tile = tile.rotate(-a, resample=Image.BICUBIC)
            px, py = point(c, R * 0.543, a)
            img.alpha_composite(tile, (int(px - tile.width / 2), int(py - tile.height / 2)))
        # hub: ring, 4 spokes, centre
        d.ellipse([c[0] - R * 0.31, c[1] - R * 0.31, c[0] + R * 0.31, c[1] + R * 0.31], outline=(236, 56, 46, 255), width=int(2.6 * S))
        for k in range(4):
            a = k * 90
            p0, p1 = point(c, R * 0.08, a), point(c, R * 0.36, a)
            w = R * 0.016
            d.polygon([point(p0, w, a + 90), point(p1, w, a + 90), point(p1, w, a - 90), point(p0, w, a - 90)], fill=WHITE + (255,))
            q = point(c, R * 0.37, a)
            d.ellipse([q[0] - R * 0.04, q[1] - R * 0.04, q[0] + R * 0.04, q[1] + R * 0.04], fill=WHITE + (255,))
        d.ellipse([c[0] - R * 0.11, c[1] - R * 0.11, c[0] + R * 0.11, c[1] + R * 0.11], fill=WHITE + (255,))
        d.ellipse([c[0] - R * 0.05, c[1] - R * 0.05, c[0] + R * 0.05, c[1] + R * 0.05], fill=(236, 56, 46, 255))
        self.wheel = img

    def _build_ball(self):
        S, k = self.S, 8
        d = 13 * S * k
        big = Image.new("RGBA", (d, d), (0, 0, 0, 0))
        dr = ImageDraw.Draw(big)
        dr.ellipse([0, 0, d - 1, d - 1], fill=(20, 20, 24, 150))
        m = d * 0.07
        dr.ellipse([m, m, d - 1 - m, d - 1 - m], fill=WHITE + (255,))
        dr.ellipse([d * 0.25, d * 0.2, d * 0.45, d * 0.38], fill=(225, 228, 238, 255))
        self.ball_hi = big
        sh = Image.new("RGBA", (d * 2, d * 2), (0, 0, 0, 0))
        ImageDraw.Draw(sh).ellipse([d * 0.45, d * 0.55, d * 1.55, d * 1.45], fill=(40, 0, 0, 255))
        self.shadow_src = sh.filter(ImageFilter.GaussianBlur(d * 0.09))
        self.cache = {}

    def ball_sprite(self, scale):
        key = round(scale, 2)
        if key not in self.cache:
            sz = max(4, int(13 * self.S * scale))
            self.cache[key] = (self.ball_hi.resize((sz, sz), Image.LANCZOS), self.shadow_src.resize((sz * 2, sz * 2), Image.LANCZOS))
        return self.cache[key]


def _ball_state(u, p):
    th_b = p["ball_end"] + p["Bt"] * (1 - u) ** 2.6
    u0, u1 = 0.60, 0.86
    r_t, r_p = 0.8175, 0.6825
    hop = delta = 0.0
    if u < u0:
        r = r_t
    elif u < u1:
        k = smoothstep((u - u0) / (u1 - u0))
        r = lerp(r_t, r_p, k) + 0.012 * math.sin((u - u0) * 95) * (1 - k)
    else:
        s = (u - u1) / (1 - u1)
        r = r_p
        hop = math.exp(-5 * s) * abs(math.sin(2 * math.pi * 2.0 * s))
        delta = p["wob"] * math.exp(-4 * s) * math.sin(2 * math.pi * 2.5 * s)
    return th_b + delta, r, hop


def _title_block(S, W, H, title, split, sub, jp_text=None, pal=PAL_RED, y_title=150, max_title_w=288, size=50):
    ov = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    f = fit_font(FONT_BLACK, title, max_title_w * S, size * S)
    w = two_tone(d, 56 * S, y_title * S, title, f, pal["c1"], pal["c2"], split)
    dotted(d, 56, 56 + w / S, y_title + 17, S, pal["dots"])
    sf = font(FONT_BOLD, 14.5 * S)
    spaced(d, 56 * S, (y_title + 44) * S, sub, sf, WHITE + (255,), 1.5 * S)
    return ov


def render_spin(number, path, size=640, fps=16, seconds=4.4, lang="fr", seed=None, scene=None, jp=None):
    """Roulette spin GIF that lands exactly on `number` (0..36). Plays once, ends on the result."""
    if not 0 <= number <= 36:
        raise ValueError("number must be 0..36")
    rng = random.Random(seed if seed is not None else random.random())
    sc = scene or RouletteScene()
    S, C, R, W, H = sc.S, sc.C, sc.Rpx, sc.W, sc.H
    tx = TEXTS[lang]
    jp_text = tx["jp_spin"] if jp is None else jp
    local = WHEEL_ORDER.index(number) * 360 / 37
    p = dict(ball_end=rng.uniform(0, 360), Bt=rng.uniform(1700, 2150), Wt=rng.uniform(520, 700), wob=rng.choice([-1, 1]) * rng.uniform(6.5, 9))
    th_w_end = p["ball_end"] - local
    n_spin = int(seconds * fps)
    n_res = 22
    c_name, parts = number_info(number, lang)
    blocks = {k: _title_block(S, W, H, tx["spin_title"], 3, tx[k]) for k in ("bets", "done", "nomore")}
    res_sub = "  •  ".join(parts)
    res_block = _title_block(S, W, H, f"{number} {c_name}", len(str(number)) + 1, res_sub, size=58, max_title_w=300)
    star_rng = random.Random(7 + number)
    sparks = [(star_rng.uniform(0, 360), star_rng.uniform(18, 34), star_rng.uniform(0, 1)) for _ in range(7)]
    static = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
    jd = ImageDraw.Draw(static)
    jp_line(jd, S, 56, 316, jp_text)
    frames, durations = [], []
    total = n_spin + 1 + n_res
    for fi in range(total):
        u = min(1.0, fi / n_spin)
        res_k = max(0, fi - n_spin)
        t = fi / fps
        fr = waves(W, H, S, (t / 6.0) % 1.0, PAL_RED)
        sc.bars.draw(fr, 660, 30, n=2, t=(t / 5) % 1)
        sc.bars.draw(fr, 640, 372, n=2, t=(t / 5) % 1)
        sc.suits.draw(fr, t / 14.0)
        fr.alpha_composite(sc.bowl)
        rot = sc.wheel.rotate(-(th_w_end - p["Wt"] * (1 - u) ** 1.8), resample=Image.BICUBIC)
        paste(fr, rot, C[0] - sc.D / 2, C[1] - sc.D / 2)
        ov = Image.new("RGBA", fr.size, (0, 0, 0, 0))
        for k, al in ((3, 0.18), (2, 0.3), (1, 0.5), (0, 1.0)):
            uu = max(0.0, u - k * 0.0014) if u < 1 else 1.0
            ang, rf, hop = _ball_state(uu, p)
            bx, by = point(C, rf * R, ang)
            ball, shadow = sc.ball_sprite(1 + 0.45 * hop)
            if k == 0:
                off = (3 + 9 * hop) * S
                paste_center(ov, with_alpha(shadow, 0.55 * (1 - 0.5 * hop)), bx + off * 0.7, by + off)
            paste_center(ov, ball if k == 0 else with_alpha(ball, al * 0.55), bx, by)
        fr.alpha_composite(ov)
        ov = Image.new("RGBA", fr.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        brackets(ov, S, W, H, col=PAL_RED["br"])
        live_tag(d, S, 56, 62, tx["live"] if res_k == 0 and fi <= n_spin else tx["result"], PAL_RED, on=(fi // 6) % 2 == 0 or fi > n_spin)
        amp = (1 - u) ** 1.1 if fi <= n_spin else 0.0
        waveform(d, S, 56, 276, 36, amp, t)
        fr.alpha_composite(ov)
        fr.alpha_composite(static)
        if fi <= n_spin:
            blk = blocks["bets" if u < 0.2 else ("done" if u < 0.5 else "nomore")]
            fr.alpha_composite(blk)
        else:
            k = clamp01(res_k / 8)
            paste(fr, with_alpha(res_block, ease_out_cubic(k)), (1 - ease_out_back(k)) * -34 * S, 0)
            ov = Image.new("RGBA", fr.size, (0, 0, 0, 0))
            d = ImageDraw.Draw(ov)
            ang, rf, _ = _ball_state(1.0, p)
            bx, by = point(C, rf * R, ang)
            pulse = (res_k % 14) / 14
            rr = (12 + 20 * pulse) * S
            d.ellipse([bx - rr, by - rr, bx + rr, by + rr], outline=WHITE + (int(235 * (1 - pulse)),), width=int(2.6 * S))
            for a, dist, ph in sparks:
                tw = abs(math.sin((res_k / 6 + ph) * math.pi))
                if tw < 0.15:
                    continue
                sx, sy = point((bx, by), dist * S * 1.15, a + res_k * 4)
                d.polygon(star_poly(sx, sy, 7.5 * S * tw, rot=a), fill=LIME + (int(255 * tw),))
            fr.alpha_composite(ov)
        out_w = size
        frames.append(fr.convert("RGB").resize((out_w, int(out_w * H / W)), Image.LANCZOS))
        durations.append(1000 // fps)
    durations[-1] = 8000
    durations[0] = 700
    return save_gif(frames, durations, path)


# --------------------------------------------------------------------------- win / lose banners
BW, BH = 704, 256


def _load_mascot(path, target_h):
    if not path:
        return None
    im = Image.open(path).convert("RGBA")
    r = target_h / im.height
    return im.resize((max(2, int(im.width * r)), target_h), Image.LANCZOS)


def _banner(kind, path, title, subtitle, lang, jp, mascot, seed, size, fps, frames_n):
    tx = TEXTS[lang]
    win = kind == "win"
    S = SS
    W, H = BW, BH
    pal = PAL_WIN if win else PAL_LOSE
    title = title or tx[kind]
    subtitle = subtitle if subtitle is not None else tx["win_sub" if win else "lose_sub"]
    jp_text = tx["jp_win" if win else "jp_lose"] if jp is None else jp
    rng = random.Random(seed)
    T = frames_n
    split = max(1, round(len(title) * 0.4))
    blk = _title_block(S, W, H, title, split, subtitle.upper(), pal=pal, y_title=124, max_title_w=330, size=66)
    static = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
    jp_line(ImageDraw.Draw(static), S, 56, 224, jp_text)
    suits = Suits(W, H, S, n=18 if win else 14, seed=seed,
                  palette=((255, 255, 255, 0.5), (12, 12, 14, 0.4)) if win else ((255, 255, 255, 0.3), (8, 10, 26, 0.3)))
    bars = DiagBars(S, alpha=110)
    colors = [WHITE, INK, LIME, (255, 190, 184)]
    conf = [dict(x=rng.uniform(0, W), y0=rng.uniform(0, H + 40), k=rng.choice([1, 1, 2]), sw=rng.choice([1, 2]), ph=rng.uniform(0, 6.28),
                 spin=rng.choice([1, 2, 3]) * rng.choice([-1, 1]), col=rng.choice(colors), w=rng.uniform(4, 7), h=rng.uniform(2.5, 4))
            for _ in range(40)] if win else []
    cd = 168
    if win:
        chip = chip_art(cd * S, (212, 22, 14), WHITE, WHITE, "♥", (212, 22, 14))
    else:
        chip = chip_art(cd * S, (58, 68, 128), (200, 208, 236), (222, 226, 244), "✕", (58, 68, 128))
    masc = _load_mascot(mascot, int(H * S * 1.04)) if mascot else None
    cx_art, cy_art = 566, 128
    frames, durs = [], []
    for fi in range(T):
        t = fi / T
        if win:
            rise = (1 - ease_out_cubic(fi / 12)) * 0.16
            fr = waves(W, H, S, t, pal, bases=(0.11, 0.50, 0.74), amps=(0.04, 0.08, 0.085), shift=rise, cycles=(1, 2, 2))
        else:
            sink = ease_out_cubic(fi / 22) * 0.16
            fr = waves(W, H, S, t, pal, bases=(0.14, 0.52, 0.76), amps=(0.03, 0.05, 0.055), shift=sink, cycles=(1, 1, 1))
        bars.draw(fr, 660, 24, n=2, t=t)
        bars.draw(fr, 640, 262, n=2, t=t)
        suits.draw(fr, t, speed=1.0 if win else 0.5)
        ov = Image.new("RGBA", fr.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        for c in conf:
            y = _wrap_loop(c["y0"] + c["k"] * (H + 40) * t, H + 40, 20)
            x = c["x"] + 9 * math.sin(2 * math.pi * (c["sw"] * t) + c["ph"])
            ang = 2 * math.pi * (c["spin"] * t) + c["ph"]
            wv = c["w"] * abs(math.cos(ang * 2)) + 1.2
            ca, sa = math.cos(ang), math.sin(ang)
            pts = [(-wv, -c["h"]), (wv, -c["h"]), (wv, c["h"]), (-wv, c["h"])]
            d.polygon([((x + px * ca - py * sa) * S, (y + px * sa + py * ca) * S) for px, py in pts], fill=c["col"] + (235,))
        fr.alpha_composite(ov)
        # right-hand art: mascot (if given) else a flat chip
        if masc is not None:
            bob = -7 * abs(math.sin(2 * math.pi * 2 * t)) if win else 8 * smoothstep(fi / 16)
            paste(fr, masc, (W - 24) * S - masc.width, H * S - masc.height + bob * S + 8 * S)
        elif win:
            wf = max(0.1, abs(math.cos(2 * math.pi * t * 2)))
            spr = chip.resize((max(2, int(chip.width * wf)), chip.height), Image.LANCZOS)
            bob = -10 * abs(math.sin(2 * math.pi * 2 * t))
            ring = (t * 2) % 1
            ov = Image.new("RGBA", fr.size, (0, 0, 0, 0))
            rr = (cd / 2 + 6 + 60 * ring) * S
            ImageDraw.Draw(ov).ellipse([cx_art * S - rr, (cy_art + bob) * S - rr, cx_art * S + rr, (cy_art + bob) * S + rr], outline=WHITE + (int(220 * (1 - ring)),), width=int(3 * S))
            fr.alpha_composite(ov)
            paste_center(fr, spr, cx_art * S, (cy_art + bob) * S)
        else:
            fall = ease_out_bounce(fi / 20)
            y = lerp(-110, cy_art + 6, fall)
            wob = math.sin(fi * 0.5) * 3 * max(0, 1 - fi / 40) if fi > 20 else 0
            spr = chip.rotate(-14 + wob, resample=Image.BICUBIC, expand=True)
            sq = spr.resize((spr.width, int(spr.height * 0.86)), Image.LANCZOS)
            paste_center(fr, sq, cx_art * S, y * S)
        # copy
        k = 0.92 + 0.08 * ease_out_cubic(min(1, fi / 7))
        paste(fr, with_alpha(blk, k), (1 - ease_out_back(min(1, fi / 9))) * -22 * S, 0)
        fr.alpha_composite(static)
        ov = Image.new("RGBA", fr.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        brackets(ov, S, W, H, col=pal["br"])
        live_tag(d, S, 56, 58, tx["win_tag" if win else "lose_tag"], pal, on=(fi // 5) % 2 == 0 if win else True)
        fr.alpha_composite(ov)
        if win:
            ov = Image.new("RGBA", fr.size, (0, 0, 0, 0))
            d = ImageDraw.Draw(ov)
            for j in range(8):
                r2 = random.Random(100 + j)
                sx, sy = r2.uniform(380, W - 40), r2.uniform(40, H - 40)
                tw = abs(math.sin((t * 2 + r2.random()) * math.pi))
                if tw > 0.2:
                    d.polygon(star_poly(sx * S, sy * S, 9 * S * tw), fill=LIME + (int(255 * tw),))
            fr.alpha_composite(ov)
        frames.append(fr.convert("RGB").resize((size, int(size * H / W)), Image.LANCZOS))
        durs.append(1000 // fps)
    return save_gif(frames, durs, path, loop=0)


def render_win(path, title=None, subtitle=None, lang="fr", mascot=None, jp=None, seed=3, size=640, fps=20, frames_n=60):
    return _banner("win", path, title, subtitle, lang, jp, mascot, seed, size, fps, frames_n)


def render_lose(path, title=None, subtitle=None, lang="fr", mascot=None, jp=None, seed=5, size=640, fps=20, frames_n=60):
    return _banner("lose", path, title, subtitle, lang, jp, mascot, seed, size, fps, frames_n)


def render_chips(outdir, size=128):
    os.makedirs(outdir, exist_ok=True)
    spec = [("1", (236, 236, 240)), ("5", (214, 24, 16)), ("10", (24, 24, 28)), ("25", (240, 68, 58)),
            ("50", (76, 90, 158)), ("100", (12, 12, 14)), ("500", (212, 228, 84)), ("1000", (250, 124, 106))]
    out = []
    for lab, col in spec:
        light = sum(col) > 520
        notch = INK if light else WHITE
        im = chip_art(size, col, notch, WHITE, None, INK, k=4)
        dr = ImageDraw.Draw(im)
        f = font(FONT_BLACK, size * (0.30 if len(lab) < 3 else 0.24 if len(lab) < 4 else 0.19))
        dr.text((size / 2, size / 2 + size * 0.015), lab, font=f, fill=INK + (255,), anchor="mm")
        p = os.path.join(outdir, f"chip_{lab}.png")
        im.save(p)
        out.append(p)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(s, banner=False):
        s.add_argument("--lang", default="fr", choices=TEXTS)
        s.add_argument("--size", type=int, default=640, help="output width in px")
        s.add_argument("--jp", default=None, help="Japanese tagline ('' to hide)")

    s = sub.add_parser("spin"); s.add_argument("number", type=int); s.add_argument("-o", "--out", default="spin.gif"); s.add_argument("--seed", type=int); common(s)
    s = sub.add_parser("spin-all"); s.add_argument("outdir"); common(s)
    for name in ("win", "lose"):
        s = sub.add_parser(name); s.add_argument("-o", "--out", default=f"{name}.gif")
        s.add_argument("--title"); s.add_argument("--subtitle"); s.add_argument("--mascot"); common(s)
    s = sub.add_parser("chips"); s.add_argument("outdir")
    s = sub.add_parser("all"); s.add_argument("outdir"); s.add_argument("--lang", default="fr", choices=TEXTS); s.add_argument("--mascot")
    a = ap.parse_args()
    if a.cmd == "spin":
        print(render_spin(a.number, a.out, size=a.size, lang=a.lang, seed=a.seed, jp=a.jp))
    elif a.cmd == "spin-all":
        sc = RouletteScene()
        for n in range(37):
            print(render_spin(n, os.path.join(a.outdir, f"spin_{n}.gif"), size=a.size, lang=a.lang, seed=n, scene=sc, jp=a.jp))
    elif a.cmd == "win":
        print(render_win(a.out, a.title, a.subtitle, a.lang, a.mascot, a.jp, size=a.size))
    elif a.cmd == "lose":
        print(render_lose(a.out, a.title, a.subtitle, a.lang, a.mascot, a.jp, size=a.size))
    elif a.cmd == "chips":
        print(*render_chips(a.outdir), sep="\n")
    elif a.cmd == "all":
        o = a.outdir
        sc = RouletteScene()
        for n in range(37):
            render_spin(n, os.path.join(o, "roulette", f"spin_{n}.gif"), lang=a.lang, seed=n, scene=sc)
        print(render_win(os.path.join(o, "win.gif"), lang=a.lang, mascot=a.mascot))
        print(render_lose(os.path.join(o, "lose.gif"), lang=a.lang, mascot=a.mascot))
        print(*render_chips(os.path.join(o, "chips")), sep="\n")


if __name__ == "__main__":
    main()
