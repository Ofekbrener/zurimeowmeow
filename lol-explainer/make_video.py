"""Render a short animated explainer: "How League of Legends Works".

Everything is drawn procedurally with Pillow, encoded with ffmpeg
(via imageio-ffmpeg), and paired with a synthesized background track.

    pip install pillow numpy imageio-ffmpeg
    python make_video.py            # -> how-league-of-legends-works.mp4
"""
import math
import os
import subprocess
import wave

import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H, S, FPS = 1280, 720, 2, 30  # S = supersampling factor
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "how-league-of-legends-works.mp4")

BG = (12, 20, 40)
GOLD = (214, 182, 112)
GOLD_LT = (240, 218, 160)
BLUE = (72, 142, 255)
BLUE_DK = (26, 52, 104)
RED = (232, 64, 87)
RED_DK = (96, 26, 38)
WHITE = (240, 234, 220)
GREY = (140, 150, 170)
PURPLE = (160, 90, 230)
ORANGE = (245, 140, 50)

FONT_B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT_R = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
_fonts = {}


def font(size, bold=True):
    key = (int(size * S), bold)
    if key not in _fonts:
        _fonts[key] = ImageFont.truetype(FONT_B if bold else FONT_R, key[0])
    return _fonts[key]


# ---------------------------------------------------------------- easing
def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def ease(x):
    x = clamp(x)
    return x * x * (3 - 2 * x)


def back(x):
    x = clamp(x)
    c1 = 1.70158
    return 1 + (c1 + 1) * (x - 1) ** 3 + c1 * (x - 1) ** 2


def lerp(a, b, t):
    return a + (b - a) * t


def mix(c1, c2, t):
    t = clamp(t)
    return tuple(int(lerp(a, b, t)) for a, b in zip(c1, c2))


def appear(t, start, dur=0.5):
    return ease((t - start) / dur)


# ---------------------------------------------------------------- drawing
class Pen:
    """ImageDraw wrapper that works in 1280x720 units."""

    def __init__(self, img):
        self.img = img
        self.d = ImageDraw.Draw(img)

    def text(self, x, y, s, size, fill, bold=True, anchor="mm", a=1.0, rise=18):
        if a <= 0 or size * S < 1:
            return
        fill = mix(BG, fill, a)
        y += (1 - a) * rise
        self.d.text((x * S, y * S), s, font=font(size, bold), fill=fill, anchor=anchor)

    def circle(self, x, y, r, fill=None, outline=None, width=2):
        if r <= 0:
            return
        self.d.ellipse([(x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S],
                       fill=fill, outline=outline, width=int(width * S))

    def rect(self, x0, y0, x1, y1, fill=None, outline=None, width=2, r=0):
        self.d.rounded_rectangle([x0 * S, y0 * S, x1 * S, y1 * S], radius=r * S,
                                 fill=fill, outline=outline, width=int(width * S))

    def line(self, pts, fill, width=2):
        self.d.line([(x * S, y * S) for x, y in pts], fill=fill, width=int(width * S), joint="curve")

    def poly(self, pts, fill=None, outline=None, width=2):
        self.d.polygon([(x * S, y * S) for x, y in pts], fill=fill, outline=outline, width=int(width * S))

    def arc(self, x, y, r, a0, a1, fill, width=2):
        self.d.arc([(x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S], a0, a1, fill=fill, width=int(width * S))


def hexagon(cx, cy, r, rot=0.0):
    return [(cx + r * math.cos(rot + k * math.pi / 3), cy + r * math.sin(rot + k * math.pi / 3)) for k in range(6)]


def draw_nexus(p, x, y, r, color, dark, glow=1.0):
    for k in range(3, 0, -1):
        p.circle(x, y, r * (1 + 0.25 * k) * glow, fill=mix(BG, color, 0.10 * (4 - k)))
    p.poly(hexagon(x, y, r, math.pi / 6), fill=dark, outline=color, width=3)
    p.poly([(x, y - r * 0.75), (x + r * 0.35, y), (x, y + r * 0.75), (x - r * 0.35, y)],
           fill=mix(color, WHITE, 0.35))


def draw_champ(p, x, y, r, color, dark, ring=None):
    p.circle(x, y, r, fill=dark, outline=ring or color, width=3)
    p.circle(x, y - r * 0.2, r * 0.3, fill=color)
    p.d.pieslice([(x - r * 0.6) * S, (y + r * 0.2) * S, (x + r * 0.6) * S, (y + r * 1.2) * S],
                 180, 360, fill=color)


def draw_arrow(p, x0, y0, x1, y1, color, width=3, head=12):
    p.line([(x0, y0), (x1, y1)], color, width)
    ang = math.atan2(y1 - y0, x1 - x0)
    p.poly([(x1, y1),
            (x1 - head * math.cos(ang - 0.45), y1 - head * math.sin(ang - 0.45)),
            (x1 - head * math.cos(ang + 0.45), y1 - head * math.sin(ang + 0.45))], fill=color)


def build_background():
    y, x = np.mgrid[0:H * S, 0:W * S]
    r = np.sqrt((x - W * S / 2) ** 2 + (y - H * S * 0.45) ** 2) / (W * S * 0.7)
    r = np.clip(r, 0, 1)[..., None]
    c0, c1 = np.array([24, 40, 74]), np.array([6, 10, 22])
    return Image.fromarray((c0 * (1 - r) + c1 * r).astype(np.uint8), "RGB")


# ---------------------------------------------------------------- the map
MX, MY, MS = 70, 110, 530
LANES = {
    "top": [(0.1, 0.9), (0.1, 0.1), (0.9, 0.1)],
    "mid": [(0.1, 0.9), (0.9, 0.1)],
    "bot": [(0.1, 0.9), (0.9, 0.9), (0.9, 0.1)],
}


def mp(u, v):
    return MX + u * MS, MY + v * MS


def along(path, t):
    segs = list(zip(path, path[1:]))
    lens = [math.dist(a, b) for a, b in segs]
    d = clamp(t) * sum(lens)
    for (a, b), L in zip(segs, lens):
        if d <= L or (a, b) == segs[-1]:
            f = d / L
            return lerp(a[0], b[0], f), lerp(a[1], b[1], f)
        d -= L


def build_map():
    sz = MS * S
    img = Image.new("RGB", (sz, sz), (36, 66, 46))
    d = ImageDraw.Draw(img)

    def P(u, v):
        return u * sz, v * sz

    rng = np.random.default_rng(7)
    for _ in range(320):
        u, v = rng.random(2)
        r = rng.uniform(0.01, 0.04) * sz
        d.ellipse([u * sz - r, v * sz - r, u * sz + r, v * sz + r], fill=(26, 52, 36))
    d.line([P(-0.1, -0.1), P(1.1, 1.1)], fill=(38, 86, 126), width=int(0.09 * sz))
    d.line([P(-0.1, -0.1), P(1.1, 1.1)], fill=(56, 118, 166), width=int(0.05 * sz))
    for (u, v), col in (((0, 1), (40, 62, 116)), ((1, 0), (112, 42, 58))):
        r = 0.22 * sz
        d.ellipse([u * sz - r, v * sz - r, u * sz + r, v * sz + r], fill=col)
    for path in LANES.values():
        d.line([P(*q) for q in path], fill=(112, 98, 70), width=int(0.055 * sz), joint="curve")
        d.line([P(*q) for q in path], fill=(150, 132, 96), width=int(0.035 * sz), joint="curve")
    for u, v in ((0.3, 0.3), (0.7, 0.7)):
        r = 0.045 * sz
        d.ellipse([u * sz - r, v * sz - r, u * sz + r, v * sz + r], fill=(60, 56, 70), outline=(30, 30, 40), width=S * 2)
    mask = Image.new("L", (sz, sz), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, sz - 1, sz - 1], radius=int(0.05 * sz), fill=255)
    return img, mask


CAMPS = [(0.26, 0.5), (0.22, 0.62), (0.36, 0.64), (0.5, 0.76), (0.62, 0.8),
         (0.74, 0.5), (0.78, 0.38), (0.64, 0.36), (0.5, 0.24), (0.38, 0.2)]

STRUCTS = {}
for _lane, _path in LANES.items():
    for _k, _t in enumerate((0.36, 0.22, 0.12)):
        STRUCTS[("blue", _lane, "t%d" % _k)] = along(_path, _t)
    for _k, _t in enumerate((0.64, 0.78, 0.88)):
        STRUCTS[("red", _lane, "t%d" % _k)] = along(_path, _t)
    STRUCTS[("blue", _lane, "inhib")] = along(_path, 0.055)
    STRUCTS[("red", _lane, "inhib")] = along(_path, 0.945)
STRUCTS[("blue", "base", "nt0")] = (0.05, 0.84)
STRUCTS[("blue", "base", "nt1")] = (0.16, 0.95)
STRUCTS[("red", "base", "nt0")] = (0.84, 0.05)
STRUCTS[("red", "base", "nt1")] = (0.95, 0.16)
NEXUS = {"blue": (0.07, 0.93), "red": (0.93, 0.07)}


def draw_map(frame, p, t, destroyed=(), show_nexus=True, minions=True, highlight=None, camps_pulse=0.0):
    frame.paste(MAP_IMG, (MX * S, MY * S), MAP_MASK)
    p.rect(MX, MY, MX + MS, MY + MS, outline=GOLD, width=3, r=0.05 * MS)
    if highlight:
        lane, a = highlight
        if a > 0:
            pts = [mp(*q) for q in LANES[lane]]
            p.line(pts, mix((150, 132, 96), GOLD_LT, a), 10 + 4 * a)
    if camps_pulse > 0:
        for u, v in CAMPS:
            x, y = mp(u, v)
            p.circle(x, y, 7 + 5 * camps_pulse * (0.5 + 0.5 * math.sin(t * 6)), outline=GOLD_LT, width=2)
    for u, v in CAMPS:
        x, y = mp(u, v)
        p.circle(x, y, 5, fill=(200, 170, 90), outline=(60, 50, 30), width=1)
    if minions:
        for i, path in enumerate(LANES.values()):
            ph = ((t / 6.0) + i * 0.33) % 1.0
            for k in range(3):
                tb = 0.12 + 0.36 * ph - k * 0.015
                tr = 0.88 - 0.36 * ph + k * 0.015
                if tb > 0.1:
                    x, y = mp(*along(path, tb))
                    p.circle(x, y, 3.2, fill=BLUE)
                if tr < 0.9:
                    x, y = mp(*along(path, tr))
                    p.circle(x, y, 3.2, fill=RED)
    for key, (u, v) in STRUCTS.items():
        x, y = mp(u, v)
        side, _, kind = key
        col, dk = (BLUE, BLUE_DK) if side == "blue" else (RED, RED_DK)
        if key in destroyed:
            p.line([(x - 5, y - 5), (x + 5, y + 5)], (70, 70, 70), 3)
            p.line([(x - 5, y + 5), (x + 5, y - 5)], (70, 70, 70), 3)
        elif kind == "inhib":
            p.poly([(x, y - 8), (x + 8, y), (x, y + 8), (x - 8, y)], fill=dk, outline=col, width=2)
        else:
            p.rect(x - 6, y - 6, x + 6, y + 6, fill=dk, outline=col, width=2, r=2)
    if show_nexus:
        for side, (u, v) in NEXUS.items():
            x, y = mp(u, v)
            col, dk = (BLUE, BLUE_DK) if side == "blue" else (RED, RED_DK)
            draw_nexus(p, x, y, 14, col, dk)


# ---------------------------------------------------------------- scenes
def scene_title(frame, p, t, dur):
    rng = np.random.default_rng(1)
    for i in range(40):
        x = rng.uniform(0, W)
        sp = rng.uniform(20, 60)
        y = (H + 20 - (t * sp + rng.uniform(0, H))) % (H + 40)
        p.circle(x, y, rng.uniform(1, 2.5), fill=mix(BG, GOLD, rng.uniform(0.3, 0.8)))
    a = appear(t, 0.2, 0.8)
    for k, r in enumerate((230, 250)):
        pts = hexagon(640, 360, r * (0.8 + 0.2 * a), t * 0.15 * (1 if k else -1))
        p.poly(pts, outline=mix(BG, GOLD, a * (0.8 - 0.4 * k)), width=2)
    p.text(640, 300, "HOW", 34, WHITE, a=appear(t, 0.4))
    p.text(640, 360, "LEAGUE OF LEGENDS", 64, GOLD, a=appear(t, 0.7))
    p.text(640, 420, "WORKS", 34, WHITE, a=appear(t, 1.0))
    p.text(640, 640, "the whole game in about a minute", 20, GREY, bold=False, a=appear(t, 1.6))


def scene_teams(frame, p, t, dur):
    p.text(640, 90, "Two teams. Five players each.", 40, WHITE, a=appear(t, 0.1))
    for side, xs, col, dk, label in (("blue", [150, 235, 320, 405, 490], BLUE, BLUE_DK, "BLUE TEAM"),
                                      ("red", [790, 875, 960, 1045, 1130], RED, RED_DK, "RED TEAM")):
        for i, x in enumerate(xs):
            s = back((t - 0.5 - i * 0.12) / 0.45)
            if s > 0:
                draw_champ(p, x, 250, 36 * s, col, dk)
        p.text((xs[0] + xs[-1]) / 2, 330, label, 24, col, a=appear(t, 1.2))
    p.text(640, 250, "VS", 52, GOLD, a=appear(t, 1.0))

    a = appear(t, 2.8, 0.6)
    if a > 0:
        draw_nexus(p, 320, 480, 40 * a, BLUE, BLUE_DK)
        draw_nexus(p, 960, 480, 40 * a, RED, RED_DK)
        p.text(320, 545, "Blue Nexus", 18, BLUE, a=a)
        p.text(960, 545, "Red Nexus", 18, RED, a=a)
        f = appear(t, 3.4, 0.9)
        if f > 0:
            draw_arrow(p, 390, 470, lerp(390, 890, f), 470, BLUE, 4, 16)
            draw_arrow(p, 890, 490, lerp(890, 390, f), 490, RED, 4, 16)
    p.text(640, 630, "GOAL: destroy the enemy team's NEXUS", 34, GOLD, a=appear(t, 4.2))


def bullets(p, t, items, x=640, y0=210, gap=86):
    for i, (start, head, sub) in enumerate(items):
        a = appear(t, start)
        y = y0 + i * gap
        if a > 0:
            p.rect(x, y - 16, x + 6, y + 36, fill=mix(BG, GOLD, a))
        p.text(x + 22, y, head, 26, WHITE, anchor="lm", a=a)
        p.text(x + 22, y + 30, sub, 19, GREY, bold=False, anchor="lm", a=a)


def scene_map(frame, p, t, dur):
    hl = None
    for lane, s in (("top", 1.4), ("mid", 2.4), ("bot", 3.4)):
        if s <= t < s + 1.2:
            hl = (lane, math.sin(math.pi * clamp((t - s) / 1.2)))
    draw_map(frame, p, t, highlight=hl, camps_pulse=appear(t, 5.2) * (1 - appear(t, 7.5)))
    for lane, (u, v), s in (("TOP", (0.1, 0.5), 1.4), ("MID", (0.5, 0.5), 2.4), ("BOT", (0.9, 0.5), 3.4)):
        x, y = mp(u, v)
        a = appear(t, s, 0.4)
        if a > 0:
            p.rect(x - 30, y - 14, x + 30, y + 14, fill=mix(BG, (20, 20, 20), a), r=6)
            p.text(x, y, lane, 18, GOLD_LT, a=a, rise=0)
    if 6.8 < t:
        x, y = mp(0.2, 0.2)
        p.text(x + 18, y - 4, "RIVER", 16, (170, 220, 255), a=appear(t, 6.8), rise=0)
    p.text(640, 130, "The map: Summoner's Rift", 34, GOLD, anchor="lm", a=appear(t, 0.2))
    bullets(p, t, [
        (1.2, "Three lanes: Top, Mid, Bot", "Paths that lead straight to each base"),
        (5.0, "The jungle", "Neutral monsters to hunt between the lanes"),
        (6.6, "The river", "Splits the map in half: blue side vs red side"),
        (8.2, "Bases in opposite corners", "Each one protects its team's Nexus"),
    ], y0=220, gap=100)


ROLES = [
    ("TOP", "A tough fighter holding the solo top lane", (0.1, 0.32)),
    ("JUNGLE", "Roams, hunts monsters & ambushes (\"ganks\")", (0.3, 0.58)),
    ("MID", "Big damage from the center of the map", (0.48, 0.52)),
    ("ADC", "Ranged damage dealer in bot lane", (0.6, 0.9)),
    ("SUPPORT", "Protects the ADC and controls vision", (0.8, 0.9)),
]


def scene_roles(frame, p, t, dur):
    draw_map(frame, p, t)
    p.text(640, 130, "Five roles, one for each player", 34, GOLD, anchor="lm", a=appear(t, 0.2))
    for i, (name, desc, dest) in enumerate(ROLES):
        s = 0.9 + i * 1.2
        a = appear(t, s)
        y = 215 + i * 86
        if a > 0:
            draw_champ(p, 668, y + 10, 24 * a, BLUE, BLUE_DK, ring=GOLD)
        p.text(708, y, name, 26, WHITE, anchor="lm", a=a)
        p.text(708, y + 30, desc, 18, GREY, bold=False, anchor="lm", a=a)
        m = ease((t - s) / 1.0)
        if m > 0:
            u = lerp(0.1, dest[0], m)
            v = lerp(0.9, dest[1], m)
            x, y2 = mp(u, v)
            draw_champ(p, x, y2, 13, BLUE, BLUE_DK, ring=GOLD)
            p.text(x, y2 - 24, name, 13, GOLD_LT, a=appear(t, s + 0.8, 0.3), rise=0)


def draw_item(p, x, y, kind, a):
    s = back(a)
    if s <= 0:
        return
    w, h = 170 * s, 150 * s
    p.rect(x - w / 2, y - h / 2, x + w / 2, y + h / 2, fill=(20, 28, 48), outline=GOLD, width=3, r=10 * s)
    iy = y - 25 * s
    if kind == "sword":
        p.line([(x - 26 * s, iy + 26 * s), (x + 26 * s, iy - 26 * s)], (220, 225, 235), 7)
        p.line([(x - 22 * s, iy + 8 * s), (x - 8 * s, iy + 22 * s)], GOLD, 6)
    elif kind == "staff":
        p.line([(x - 20 * s, iy + 30 * s), (x + 12 * s, iy - 12 * s)], (150, 110, 70), 6)
        p.circle(x + 16 * s, iy - 18 * s, 12 * s, fill=PURPLE, outline=(220, 190, 255), width=2)
    else:
        p.poly([(x - 24 * s, iy - 26 * s), (x + 24 * s, iy - 26 * s), (x + 22 * s, iy + 6 * s),
                (x, iy + 30 * s), (x - 22 * s, iy + 6 * s)], fill=(90, 110, 140), outline=(200, 210, 230), width=3)


def scene_farm(frame, p, t, dur):
    p.text(640, 70, "Last-hit enemy minions to earn GOLD", 34, GOLD, a=appear(t, 0.1))
    gy = 330
    p.rect(-10, gy + 18, W + 10, gy + 48, fill=(120, 104, 74))
    p.rect(-10, gy + 48, W + 10, gy + 60, fill=(80, 70, 50))

    kills = [2.4, 3.5, 4.6]
    gold = 500 + 21 * sum(1 for k in kills if t >= k)
    p.circle(1080, 150, 14, fill=GOLD, outline=(150, 110, 40), width=2)
    p.text(1104, 150, "%d" % gold, 26, GOLD_LT, anchor="lm", rise=0)

    m = ease(t / 1.4)
    for i, tx in enumerate((520, 565, 610)):
        x = lerp(-40 - i * 45, tx, m)
        p.circle(x, gy, 14, fill=BLUE, outline=BLUE_DK, width=2)
        hp = 1 - 0.35 * clamp((t - 1.4) / 4)
        p.rect(x - 16, gy - 28, x + 16, gy - 23, fill=(30, 30, 30))
        p.rect(x - 16, gy - 28, x - 16 + 32 * hp, gy - 23, fill=(90, 200, 90))
    for i, tx in enumerate((680, 725, 770)):
        x = lerp(W + 40 + i * 45, tx, m)
        k = kills[i]
        if t >= k:
            d = (t - k) / 0.25
            if d < 1:
                p.circle(x, gy, 14 + 20 * d, outline=mix(GOLD_LT, BG, d), width=3)
            f = clamp((t - k) / 1.2)
            if f < 1:
                p.text(x, gy - 40 - 50 * f, "+21 gold", 22, mix(GOLD_LT, BG, f), rise=0)
            continue
        p.circle(x, gy, 14, fill=RED, outline=RED_DK, width=2)
        hp = 1 - 0.85 * clamp((t - 1.4) / (k - 1.4))
        p.rect(x - 16, gy - 28, x + 16, gy - 23, fill=(30, 30, 30))
        p.rect(x - 16, gy - 28, x - 16 + 32 * hp, gy - 23, fill=(230, 80, 80))
        f = (t - (k - 0.3)) / 0.3
        if 0 <= f < 1:
            p.circle(lerp(430, x, f), lerp(gy - 10, gy, f), 6, fill=GOLD_LT)
    draw_champ(p, 430, gy - 10, 26, BLUE, BLUE_DK, ring=GOLD)
    p.text(430, gy - 56, "YOU", 16, GOLD_LT, a=appear(t, 0.5), rise=0)
    p.text(565, 215, "your minions", 16, BLUE, a=appear(t, 1.2), rise=0)
    p.text(725, 215, "enemy minions", 16, RED, a=appear(t, 1.2), rise=0)
    p.text(640, 405, "Minion waves spawn every 30 seconds and march down every lane", 18, GREY,
           bold=False, a=appear(t, 1.6))

    p.text(640, 460, "Spend gold in the shop on items that make you stronger", 26, WHITE, a=appear(t, 5.4))
    for i, (kind, name, stat) in enumerate((("sword", "Long Sword", "+ Attack Damage"),
                                            ("staff", "Amplifying Tome", "+ Ability Power"),
                                            ("shield", "Cloth Armor", "+ Armor"))):
        x = 400 + i * 240
        a = (t - 6.0 - i * 0.4) / 0.5
        draw_item(p, x, 590, kind, a)
        p.text(x, 610, name, 17, GOLD_LT, a=appear(t, 6.3 + i * 0.4, 0.3), rise=0)
        p.text(x, 638, stat, 15, (130, 220, 130), bold=False, a=appear(t, 6.4 + i * 0.4, 0.3), rise=0)


def scene_levels(frame, p, t, dur):
    p.text(640, 80, "Earn XP to level up: from 1 to 18", 34, GOLD, a=appear(t, 0.1))
    prog = clamp((t - 0.8) / 4.8) * 17
    level = 1 + int(prog)
    frac = 1.0 if level >= 18 else prog - int(prog)
    draw_champ(p, 300, 240, 70, BLUE, BLUE_DK, ring=GOLD)
    p.circle(360, 295, 24, fill=(20, 20, 30), outline=GOLD, width=3)
    p.text(360, 295, str(level), 22, GOLD_LT, rise=0)
    p.text(420, 205, "LEVEL %d" % level, 28, WHITE, anchor="lm", rise=0)
    p.rect(420, 235, 1000, 263, fill=(20, 24, 40), outline=GREY, width=2, r=8)
    if frac > 0:
        p.rect(422, 237, 422 + 576 * frac, 261, fill=(110, 80, 220), r=7)
    p.text(420, 290, "Stronger stats every level + a point to rank up an ability", 18, GREY, bold=False,
           anchor="lm", a=appear(t, 1.0))

    unlocked = level >= 6
    for i, (key, label) in enumerate((("Q", "Ability"), ("W", "Ability"), ("E", "Ability"), ("R", "ULTIMATE"))):
        x, y = 330 + i * 130, 470
        a = back((t - 1.2 - i * 0.2) / 0.4)
        if a <= 0:
            continue
        sz = 48 * a
        is_r = key == "R"
        locked = is_r and not unlocked
        ring = GOLD_LT if (is_r and unlocked) else (GREY if locked else GOLD)
        if is_r and unlocked:
            g = 0.5 + 0.5 * math.sin(t * 8)
            p.rect(x - sz - 8, y - sz - 8, x + sz + 8, y + sz + 8, outline=mix(BG, GOLD_LT, g), width=3, r=14)
        p.rect(x - sz, y - sz, x + sz, y + sz, fill=(18, 22, 36) if not locked else (30, 30, 34),
               outline=ring, width=3, r=10)
        p.text(x, y, key, 44 * a, WHITE if not locked else (90, 90, 95), rise=0)
        if locked:
            p.text(x, y + sz + 22, "unlocks at level 6", 14, GREY, bold=False, rise=0)
        else:
            p.text(x, y + sz + 22, label, 16, GOLD_LT if is_r else GREY, bold=is_r, rise=0)
    for i, key in enumerate(("D", "F")):
        x, y = 920 + i * 90, 470
        a = back((t - 2.2 - i * 0.2) / 0.4)
        if a <= 0:
            continue
        sz = 34 * a
        p.rect(x - sz, y - sz, x + sz, y + sz, fill=(18, 22, 36), outline=(120, 180, 230), width=3, r=8)
        p.text(x, y, key, 32 * a, WHITE, rise=0)
    p.text(965, 540, "Summoner spells", 16, (120, 180, 230), a=appear(t, 2.6), rise=0)
    p.text(965, 562, "(like Flash)", 14, GREY, bold=False, a=appear(t, 2.6), rise=0)
    p.text(640, 640, "Every champion (170+ of them!) has its own unique set of abilities", 22, WHITE,
           a=appear(t, 3.4))


PUSH = [(1.6, ("red", "mid", "t0")), (2.6, ("red", "mid", "t1")), (3.6, ("red", "mid", "t2")),
        (4.8, ("red", "mid", "inhib")), (6.2, ("red", "base", "nt0")), (6.8, ("red", "base", "nt1"))]
FRONT = [(0.0, 0.42), (1.6, 0.62), (2.6, 0.76), (3.6, 0.86), (4.8, 0.93), (6.2, 0.965), (9.0, 0.975)]


def scene_push(frame, p, t, dur):
    destroyed = {k for tt, k in PUSH if t >= tt}
    draw_map(frame, p, t, destroyed=destroyed, minions=False)
    ft = FRONT[-1][1]
    for (t0, a0), (t1, a1) in zip(FRONT, FRONT[1:]):
        if t0 <= t < t1:
            ft = lerp(a0, a1, ease((t - t0) / (t1 - t0)))
            break
    fx, fy = mp(*along(LANES["mid"], ft))
    rng = np.random.default_rng(3)
    for k in range(9):
        ox, oy = rng.uniform(-26, 4), rng.uniform(-4, 26)
        wob = 2 * math.sin(t * 7 + k)
        p.circle(fx + ox + wob, fy + oy, 3.5, fill=BLUE)
    for k in range(3):
        draw_champ(p, fx - 18 - k * 12, fy + 10 + k * 12, 8, BLUE, BLUE_DK, ring=GOLD)
    for tt, key in PUSH:
        d = (t - tt) / 0.45
        if 0 <= d < 1:
            x, y = mp(*STRUCTS[key])
            p.circle(x, y, 8 + 30 * d, outline=mix(GOLD_LT, BG, d), width=4)
            p.circle(x, y, 10 * (1 - d), fill=(255, 220, 150))

    p.text(640, 130, "Push the lanes, break the base", 34, GOLD, anchor="lm", a=appear(t, 0.2))
    bullets(p, t, [
        (1.0, "Turrets: 3 per lane", "They shoot intruders, so push in behind your minions"),
        (4.2, "Inhibitor", "Destroy it and your side spawns Super Minions"),
        (5.8, "2 Nexus turrets", "The last line of defence"),
        (7.4, "Then... the Nexus", "Destroy it and your team wins the game"),
    ], y0=220, gap=100)


def emblem(p, x, y, r, kind, t):
    if kind == "dragon":
        p.circle(x, y, r, fill=(70, 34, 14), outline=ORANGE, width=4)
        p.poly([(x - r * 0.6, y - r * 0.1), (x - r * 0.1, y - r * 0.55), (x, y - r * 0.15),
                (x + r * 0.1, y - r * 0.55), (x + r * 0.6, y - r * 0.1), (x, y + r * 0.6)], fill=ORANGE)
        p.circle(x - r * 0.15, y + r * 0.05, r * 0.07, fill=(40, 20, 10))
        p.circle(x + r * 0.15, y + r * 0.05, r * 0.07, fill=(40, 20, 10))
    elif kind == "herald":
        p.circle(x, y, r, fill=(40, 20, 64), outline=PURPLE, width=4)
        p.d.ellipse([(x - r * 0.6) * S, (y - r * 0.32) * S, (x + r * 0.6) * S, (y + r * 0.32) * S], fill=(220, 190, 255))
        look = 0.15 * r * math.sin(t * 2)
        p.circle(x + look, y, r * 0.22, fill=(90, 20, 140))
        p.circle(x + look, y, r * 0.08, fill=(10, 0, 20))
    else:
        p.circle(x, y, r, fill=(34, 14, 50), outline=(190, 110, 255), width=4)
        p.poly([(x - r * 0.55, y - r * 0.05), (x - r * 0.75, y - r * 0.7), (x - r * 0.25, y - r * 0.3)], fill=(190, 110, 255))
        p.poly([(x + r * 0.55, y - r * 0.05), (x + r * 0.75, y - r * 0.7), (x + r * 0.25, y - r * 0.3)], fill=(190, 110, 255))
        p.circle(x, y + r * 0.15, r * 0.42, fill=(120, 60, 200))
        p.circle(x, y + r * 0.15, r * 0.14, fill=(255, 230, 120))


def scene_objectives(frame, p, t, dur):
    p.text(640, 80, "Big neutral monsters = team power-ups", 34, GOLD, a=appear(t, 0.1))
    cards = [("dragon", "DRAGONS", ORANGE, ["Permanent buffs for", "your whole team.", "Take 4 for Dragon Soul!"]),
             ("herald", "VOIDGRUBS & HERALD", PURPLE, ["Early-game monsters that", "help your team smash", "turrets faster."]),
             ("baron", "BARON NASHOR", (190, 110, 255), ["The late-game boss.", "Supercharges minions", "for a game-ending push."])]
    for i, (kind, title, col, lines) in enumerate(cards):
        x = 250 + i * 390
        s = back((t - 0.6 - i * 0.6) / 0.5)
        if s <= 0:
            continue
        w, h = 170 * s, 200 * s
        cy = 370
        p.rect(x - w, cy - h, x + w, cy + h, fill=(16, 22, 40), outline=col, width=3, r=16 * s)
        emblem(p, x, cy - 100 * s, 58 * s, kind, t)
        a = appear(t, 1.0 + i * 0.6, 0.4)
        p.text(x, cy + 10, title, 21, col, a=a, rise=0)
        for j, ln in enumerate(lines):
            p.text(x, cy + 52 + j * 28, ln, 18, WHITE, bold=False, a=a, rise=0)
    p.text(640, 640, "Teamfights break out around them. Win the fight, take the prize.", 22, GREY,
           bold=False, a=appear(t, 3.4))


_rng = np.random.default_rng(11)
PARTICLES = [(_rng.uniform(0, 2 * math.pi), _rng.uniform(120, 520), _rng.uniform(2, 6),
              RED if _rng.random() < 0.6 else GOLD_LT) for _ in range(140)]


def scene_victory(frame, p, t, dur):
    boom = 1.6
    cx, cy = 640, 300
    if t < boom:
        sh = 6 * clamp(t / boom) ** 2
        ox, oy = sh * math.sin(t * 60), sh * math.cos(t * 47)
        draw_nexus(p, cx + ox, cy + oy, 90, RED, RED_DK, glow=1 + 0.08 * math.sin(t * 12))
        n = int(clamp(t / boom) * 6)
        for k in range(n):
            ang = k * 1.1 + 0.4
            p.line([(cx + ox, cy + oy), (cx + ox + 70 * math.cos(ang), cy + oy + 70 * math.sin(ang))],
                   (255, 230, 200), 3)
    else:
        d = t - boom
        for ang, sp, r, col in PARTICLES:
            f = clamp(d / 1.6)
            if f < 1:
                p.circle(cx + math.cos(ang) * sp * ease(f), cy + math.sin(ang) * sp * ease(f), r * (1 - f),
                         fill=mix(col, BG, f))
        rf = clamp(d / 0.6)
        if rf < 1:
            p.circle(cx, cy, 40 + 400 * rf, outline=mix((255, 240, 210), BG, rf), width=8)
            p.circle(cx, cy, 90 * (1 - rf), fill=mix((255, 245, 225), BG, rf))
    s = back((t - 2.2) / 0.6)
    if s > 0:
        p.text(640, 300, "VICTORY", 110 * s, GOLD, rise=0)
    p.text(640, 420, "The enemy Nexus falls, and your team wins!", 28, WHITE, a=appear(t, 3.0))
    p.text(640, 470, "A typical game lasts around 25-35 minutes", 20, GREY, bold=False, a=appear(t, 3.6))


def scene_recap(frame, p, t, dur):
    p.text(640, 110, "The whole game in one loop", 38, GOLD, a=appear(t, 0.1))
    steps = ["Farm\nminions", "Level\nup", "Buy\nitems", "Win\nteamfights", "Take\nobjectives", "Destroy\nthe Nexus"]
    for i, st in enumerate(steps):
        x = 125 + i * 206
        s = back((t - 0.5 - i * 0.45) / 0.4)
        if s <= 0:
            continue
        last = i == len(steps) - 1
        col = GOLD if last else (110, 150, 220)
        p.rect(x - 80 * s, 340 - 60 * s, x + 80 * s, 340 + 60 * s, fill=(18, 26, 48), outline=col, width=3, r=12 * s)
        for j, ln in enumerate(st.split("\n")):
            p.text(x, 322 + j * 34, ln, 22 * s, GOLD_LT if last else WHITE, rise=0)
        if i > 0:
            a = appear(t, 0.5 + i * 0.45, 0.3)
            if a > 0:
                draw_arrow(p, x - 124, 340, x - 124 + 34 * a, 340, GOLD, 3, 10)
    p.text(640, 520, "Easy to learn, hard to master.", 30, WHITE, a=appear(t, 3.6))
    p.text(640, 580, "GG, see you on the Rift!", 34, GOLD, a=appear(t, 4.4))


SCENES = [(scene_title, 5.0), (scene_teams, 7.0), (scene_map, 10.5), (scene_roles, 8.0),
          (scene_farm, 10.0), (scene_levels, 8.0), (scene_push, 10.0), (scene_objectives, 8.0),
          (scene_victory, 6.5), (scene_recap, 7.0)]
FADE = 0.35


# ---------------------------------------------------------------- audio
def make_audio(path, seconds):
    sr = 44100
    n = int(sr * seconds)
    out = np.zeros(n)
    tt = np.arange(n) / sr

    def hz(m):
        return 440.0 * 2 ** ((m - 69) / 12)

    chords = [[57, 60, 64], [53, 57, 60], [48, 52, 55], [55, 59, 62]]  # Am F C G
    bar = 4.0
    for b in range(int(seconds / bar) + 1):
        ch = chords[b % 4]
        t0 = b * bar
        i0, i1 = int(t0 * sr), min(n, int((t0 + bar + 1.0) * sr))
        if i0 >= n:
            break
        lt = tt[i0:i1] - t0
        env = np.clip(lt / 0.8, 0, 1) * np.clip((bar + 1.0 - lt) / 1.2, 0, 1)
        for m in ch + [ch[0] - 12]:
            f = hz(m)
            out[i0:i1] += env * (np.sin(2 * np.pi * f * lt) + 0.25 * np.sin(4 * np.pi * f * lt)) * 0.12
        arp = [ch[0] + 12, ch[1] + 12, ch[2] + 12, ch[1] + 12]
        for k in range(16):
            s0 = t0 + k * 0.25
            j0, j1 = int(s0 * sr), min(n, int((s0 + 0.6) * sr))
            if j0 >= n:
                break
            lt2 = tt[j0:j1] - s0
            f = hz(arp[k % 4])
            out[j0:j1] += np.exp(-lt2 * 7) * np.sin(2 * np.pi * f * lt2) * 0.07
        # soft kick on each beat
        for k in range(4):
            s0 = t0 + k * 1.0
            j0, j1 = int(s0 * sr), min(n, int((s0 + 0.3) * sr))
            if j0 >= n:
                break
            lt2 = tt[j0:j1] - s0
            out[j0:j1] += np.exp(-lt2 * 18) * np.sin(2 * np.pi * (50 + 60 * np.exp(-lt2 * 30)) * lt2) * 0.25
    fade = np.clip(tt / 1.5, 0, 1) * np.clip((seconds - tt) / 2.5, 0, 1)
    out *= fade
    out = out / (np.abs(out).max() + 1e-9) * 0.5
    pcm = (out * 32767).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())


# ---------------------------------------------------------------- main
def main():
    global MAP_IMG, MAP_MASK
    MAP_IMG, MAP_MASK = build_map()
    bg = build_background()
    black = Image.new("RGB", (W, H), (0, 0, 0))
    total = sum(d for _, d in SCENES)
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    silent = OUT + ".silent.mp4"
    audio = OUT + ".wav"

    writer = imageio_ffmpeg.write_frames(silent, (W, H), fps=FPS, codec="libx264", quality=None,
                                         output_params=["-crf", "20", "-preset", "medium"],
                                         macro_block_size=1)
    writer.send(None)
    nframes = int(total * FPS)
    for i in range(nframes):
        t = i / FPS
        acc = 0.0
        for fn, dur in SCENES:
            if t < acc + dur or fn is SCENES[-1][0]:
                lt = t - acc
                break
            acc += dur
        frame = bg.copy()
        fn(frame, Pen(frame), lt, dur)
        small = frame.resize((W, H), Image.LANCZOS)
        f = min(clamp(lt / FADE), clamp((dur - lt) / FADE))
        if f < 1:
            small = Image.blend(black, small, ease(f))
        writer.send(small.tobytes())
        if i % 150 == 0:
            print("frame %d/%d" % (i, nframes), flush=True)
    writer.close()

    make_audio(audio, total)
    subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-i", silent, "-i", audio, "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", OUT], check=True)
    os.remove(silent)
    os.remove(audio)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
