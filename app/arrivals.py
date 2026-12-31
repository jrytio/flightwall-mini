"""The ways for an alert to come in that belong in an airport: a few seconds with the name large, before the alert's own screen.
Everything follows from the moment t alone, so any moment can be drawn at any time. Nothing here flashes: things move, the light as a whole hardly changes."""
import math
import random
from functools import lru_cache

from PIL import Image

from .draw import AMBER, BIG, GREEN, H, LARGE, MEDIUM, MONO, RED, SEMI, SKY, SMALL, SMALL_LIGHT, TINY, W, WHITE, fit, font, plane, width

SECONDS = 4.0
YELLOW, BLACK, TILE = (255, 190, 0), (0, 0, 0), (30, 32, 38)


def ease(x):
    return 1 - (1 - max(0, min(1, x))) ** 3


def largest(text, room, *names):
    return next((n for n in names if width(text, n) <= room), names[-1])


def wrap(text, room, name, most=2):
    """At most so many lines, broken between words. The last one is cut short when it has to be."""
    lines = []
    for word in text.split():
        if lines and (width(f"{lines[-1]} {word}", name) <= room or len(lines) == most):
            lines[-1] += " " + word
        else:
            lines.append(word)
    return [fit(s, name, room) for s in lines]


def rimmed(c, x, y, text, name, color):
    """Text with a dark rim, to be read on top of anything."""
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            c.text(x + dx, y + dy, text, name, BLACK)
    c.text(x, y, text, name, color)


FLAPS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"


@lru_cache(maxsize=256)
def _letter(ch, k):
    mask, pad, top, w = font(MONO).mask(ch)
    img = Image.new("L", (5, 8))
    img.paste(mask, (-pad, 7 - top))
    return img.resize((5 * k, 8 * k), 0)


def _row(c, t, text, y, k, color, seed, start):
    """A row of the board. Its flaps fall, from left to right, until each shows what it should."""
    wide, high, step = 5 * k + 1, 8 * k + 2, 5 * k + 1
    n = W // step
    text = text[:n].center(n)
    left = (W - n * step + 1) // 2
    for i, ch in enumerate(text):
        x, dice = left + i * step, random.Random(seed * 1000 + i * 50 + int(t * 12))
        turning = t < start + i / n * 1.1 + (seed * 7 + i * 5) % 6 * 0.05
        if turning:
            ch = dice.choice(FLAPS)
        c.d.rectangle((x, y, x + wide - 2, y + high - 1), fill=TILE)
        if ch != " ":
            c.img.paste(color, (x, y + 1), _letter(ch, k))
        if k > 1 or turning:
            c.d.line((x, y + high // 2, x + wide - 2, y + high // 2), fill=BLACK)      # where the two halves meet


def board(c, t, top, big, bottom):
    """The split-flap board of the departure hall."""
    clean = lambda s: font(MONO).clean(s).upper().strip()
    _row(c, t, clean(top), 2, 1, WHITE, 1, 0.2)
    big = clean(big)
    if len(big) <= W // 11:
        _row(c, t, big, 22, 2, YELLOW, 2, 0.5)
    else:
        for i, line in enumerate((wrap(big, 105, MONO) + [""])[:2]):
            _row(c, t, line, 20 + i * 12, 1, YELLOW, 2 + i, 0.5)
    _row(c, t, clean(bottom), 52, 1, WHITE, 4, 0.8)


def sign(c, t, top, big, bottom):
    """The yellow sign that hangs in every terminal. It comes down, and an arrow runs along below it."""
    down = round((ease(t / 0.7) - 1) * 48)
    c.d.rectangle((0, down, W, down + 46), fill=YELLOW)
    c.d.rectangle((3, down + 6, 37, down + 40), fill=BLACK)
    c.picture(plane(YELLOW).resize((26, 22), 0).rotate(90, expand=True), 9, down + 10)
    big, over = big or top, top if big else ""
    if over:
        c.text(42, down + 14, over, largest(over, 84, SMALL, SMALL_LIGHT, TINY), BLACK, room=84)
    name = largest(big, 84, LARGE, BIG, MEDIUM, SEMI)
    lines = [big] if width(big, name) <= 84 else wrap(big, 84, SMALL)
    name = name if len(lines) == 1 and width(big, name) <= 84 else SMALL
    for i, line in enumerate(lines):
        c.text(42, down + (36 if len(lines) == 1 else 28 + 12 * i), line, name, BLACK)
    if t > 0.5:
        for k in range(3):                       # three chevrons go by, left and right of the words
            at = int(((t - 0.5) * 60 + k * 9) % (W + 30)) - 27
            for dx in range(3):
                c.d.line((at + dx, 51, at + dx + 4, 55), fill=YELLOW)
                c.d.line((at + dx + 4, 55, at + dx, 59), fill=YELLOW)
        if bottom:
            name = largest(bottom, W - 8, SMALL, SMALL_LIGHT)
            bottom = fit(bottom, name, W - 8)
            left = (W - width(bottom, name)) // 2
            c.d.rectangle((left - 3, 48, W - left + 2, H), fill=BLACK)
            c.text(left, 59, bottom, name, WHITE)


def runway(c, t, top, big, bottom):
    """Lined up at night: the lights run ahead along the runway, up to the green ones where it begins."""
    far, middle = 36, W // 2
    c.d.polygon([(middle - 7, far), (middle + 7, far), (middle + 44, H), (middle - 44, H)], fill=(26, 28, 34))
    half = lambda y: 7 + (y - far) * 1.32
    for i in range(7):
        z = i / 6
        y = H - 3 - 25 * (1 - (1 - z) ** 1.7)                    # closer together the farther away
        size, on = 1 if y > 40 else 0, ease(t * 1.6 - z)
        for side, color in ((-1, WHITE), (1, WHITE)):
            x = middle + side * half(y)
            c.d.rectangle((int(x), int(y), int(x) + size, int(y) + size), fill=tuple(int(v * on) for v in color))
            x = middle + side * (half(y) * 1.35 + 9)
            c.d.rectangle((int(x), int(y), int(x) + size, int(y) + size), fill=tuple(int(v * on) for v in (40, 90, 255)))
        ahead = (t * 1.1 - z) % 1                                # the one that runs
        light = max(0.25, 1 - ahead * 2.4)
        c.d.rectangle((middle - 2 - size, int(y), middle + 1 + size, int(y) + size), fill=tuple(int(v * light) for v in (255, 235, 190)))
    c.d.line((middle - 7, far, middle + 7, far), fill=GREEN)
    for k in range(4):                                           # on the glide path: two white, two red
        c.d.rectangle((6 + k * 4, 39, 7 + k * 4, 40), fill=WHITE if k < 2 else RED)
    small = bottom if bottom and t >= 2 else top
    name = largest(small, W - 6, SMALL, SMALL_LIGHT)
    c.text(middle, 9, fit(small, name, W - 6), name, AMBER, "m")
    name = largest(big, W - 6, LARGE, BIG, MEDIUM, SEMI, SMALL)
    c.text(middle, 31, fit(big, name, W - 6), name, WHITE, "m")


def radar(c, t, top, big, bottom, bearing=None):
    """The scope of the controllers: the beam goes around, and finds it."""
    x0, y0, r = 32, 32, 29
    beam, px = t * 0.55 * math.tau, c.img.load()
    for y in range(y0 - r, y0 + r + 1):
        for x in range(x0 - r, x0 + r + 1):
            if (x - x0) ** 2 + (y - y0) ** 2 <= r * r:
                behind = (beam - math.atan2(x - x0, y0 - y)) % math.tau
                light = max(0, 1 - behind / 2.2) ** 2 if behind <= t * 0.55 * math.tau else 0
                px[x, y] = (0, int(14 + 125 * light), int(8 + 45 * light))
    for ring in (r, 19, 9):
        c.d.ellipse((x0 - ring, y0 - ring, x0 + ring, y0 + ring), outline=(20, 110, 60))
    c.d.line((x0 - r, y0, x0 + r, y0), fill=(12, 70, 40))
    c.d.line((x0, y0 - r, x0, y0 + r), fill=(12, 70, 40))
    c.d.line((x0, y0, x0 + (r - 1) * math.sin(beam), y0 - (r - 1) * math.cos(beam)), fill=(120, 255, 160))
    at = math.radians(45 if bearing is None else bearing) % math.tau
    if beam >= at:
        x, y = round(x0 + 19 * math.sin(at)), round(y0 - 19 * math.cos(at))
        c.d.rectangle((x - 1, y - 1, x + 1, y + 1), fill=AMBER)
        c.d.rectangle((x - 4, y - 4, x + 4, y + 4), outline=AMBER)
    room, left = W - 67, 65
    tall = {LARGE: 19, BIG: 16, MEDIUM: 14, SEMI: 13, MONO: 9}
    whole = lambda text, name: " ".join(wrap(text, room, name)) == " ".join(text.split())
    small = lambda text: next((n for n in (SMALL_LIGHT, MONO, TINY) if whole(text, n)), TINY)
    rows = lambda name: [(s, n, color) for text, n, color in ((top, small(top), GREEN), (big, name, WHITE), (bottom, small(bottom), AMBER)) for s in wrap(text, room, n)]
    high = lambda name: sum(tall.get(n, 10) for _, n, _ in rows(name))
    name = next((n for n in (LARGE, BIG, MEDIUM, SEMI, SMALL, SMALL_LIGHT, MONO, TINY) if whole(big, n) and high(n) <= H), TINY)      # the largest that leaves nothing out
    y = max(0, (H - high(name)) // 2)
    for text, name, color in rows(name):
        y += tall.get(name, 10)
        c.text(left, y - 2, text, name, color)


@lru_cache(maxsize=1)
def _sky():
    """High up on a clear day, with an old trail that the wind has nearly blown away."""
    img = Image.new("RGB", (W, H))
    px = img.load()
    for y in range(H):
        for x in range(W):
            old = max(0, 1 - abs(y - 20 - x * 0.2 + 1.5 * math.sin(x / 9)) / 4) * (0.16 + 0.06 * math.sin(x / 5))
            px[x, y] = tuple(int(v + (225 - v) * old) for v in (8 + y * 0.5, 44 + y * 1.1, 118 + y * 1.3))
    return img


def contrails(c, t, top, big, bottom, craft=None):
    """A jet crosses the sky, and its trails spread and fade behind it."""
    c.img.paste(_sky())
    speed, px = 41, c.img.load()
    nose = speed * t - 4
    way = lambda x: 59 - x * 0.268                               # 15 degrees up
    for x in range(min(W, max(0, int(nose - 6)))):
        age = (nose - x) / speed
        wide, light = 0.7 + age * 1.5, (0.95 - age * 0.17) * (1 - 0.12 * age * math.sin(x / 3.1) * math.sin(x / 7.3))
        reach = 3 + 2 * wide
        for y in range(max(0, int(way(x) - reach)), min(H, int(way(x) + reach) + 1)):
            off = y - way(x)
            cloud = min(1, sum(math.exp(-((off - side) / wide) ** 2) for side in (-2.2, 2.2))) * light
            if cloud > 0.04:
                px[x, y] = tuple(int(v + (238 - v) * cloud) for v in px[x, y])
    img = craft or plane(WHITE)
    c.picture(img, int(nose) - img.width // 2, round(way(nose)) - img.height // 2)
    name = largest(top, W - 8, SMALL, SMALL_LIGHT)
    rimmed(c, 4, 11, fit(top, name, W - 8), name, WHITE)
    name = largest(big, W - 8, LARGE, BIG, MEDIUM, SEMI, SMALL)
    rimmed(c, 4, 31, fit(big, name, W - 8), name, YELLOW)
    if bottom:
        name = largest(bottom, W - 8, SMALL, SMALL_LIGHT)
        bottom = fit(bottom, name, W - 8)
        rimmed(c, W - 4 - width(bottom, name), 60, bottom, name, WHITE)


STYLES = {"board": board, "sign": sign, "runway": runway, "radar": radar, "contrails": contrails}
