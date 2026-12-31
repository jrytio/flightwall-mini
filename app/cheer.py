"""The cheerful ways for an alert to come in: a few seconds of party with the name in the middle, before the alert's own screen.
Everything follows from the moment t alone, so any moment can be drawn at any time. Nothing here flashes: things move, the light as a whole hardly changes."""
import colorsys
import math
import random
from functools import lru_cache

from PIL import Image, ImageDraw

from .draw import BIG, H, LARGE, MEDIUM, SEMI, SMALL, SMALL_LIGHT, W, WHITE, fit, font, plane, sprite, width

SECONDS = 4.0
PARTY = [(255, 70, 90), (255, 150, 30), (255, 225, 60), (80, 225, 110), (70, 185, 255), (200, 110, 255)]
SKY_BLUE, GRASS = (20, 95, 190), (30, 130, 50)


def hue(h, light=1.0):
    return tuple(int(v * 255 * light) for v in colorsys.hsv_to_rgb(h % 1, 0.85, 1))


def largest(text, room, *names):
    return next((n for n in names if width(text, n) <= room), names[-1])


def lettering(c, x, y, text, name, colors, rim=(0, 0, 0)):
    """A line of text around x, each letter in the next color, with a dark rim so that it can be read on anything."""
    text = font(name).clean(text)
    x -= width(text, name) // 2
    for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (1, 1), (-1, 1), (1, -1)):
        c.text(x + dx, y + dy, text, name, rim)
    for i, ch in enumerate(text):
        c.text(x + width(text[:i], name), y, ch, name, colors[i % len(colors)])


def words(c, top, big, bottom, colors=(WHITE,), small=(WHITE,), rise=0):
    for text, y, names, paint in ((top, 14, (SMALL, SMALL_LIGHT), small), (big, 38, (LARGE, BIG, MEDIUM, SEMI, SMALL), colors), (bottom, 58, (SMALL, SMALL_LIGHT), small)):
        if text:
            name = largest(text, W - 8, *names)
            lettering(c, W // 2, y + rise, fit(text, name, W - 8), name, paint)


def confetti(c, t, *text):
    """Two poppers in the lower corners, and it all comes down again."""
    dice = random.Random(7)
    for i in range(230):
        left, wait = i % 2, dice.choice((0, 0, 0.8, 1.6, 2.3)) + dice.random() * 0.25
        vx, vy, spin, color = dice.uniform(8, 95), dice.uniform(55, 125), dice.uniform(5, 11), dice.choice(PARTY)
        a = t - wait
        if a < 0:
            continue
        air = (1 - math.exp(-1.6 * a)) / 1.6             # the air slows it down, and then it flutters
        x = vx * air + 3 * math.sin(a * 4 + i)
        y = H - (vy * 1.5 * air - 21 * a * a)
        x, w = x if left else W - 1 - x, 1 + round(abs(math.sin(a * spin + i)) * 2)
        c.d.rectangle((int(x), int(y), int(x) + w - 1, int(y) + 1 + i % 3 // 2), fill=color)
    words(c, *text, colors=PARTY)


SHOTS = [(0.0, 26, 20, 0), (0.45, 101, 16, 4), (0.95, 64, 13, 2), (1.4, 16, 34, 5), (1.75, 112, 36, 1), (2.15, 42, 14, 3), (2.5, 88, 18, 0)]      # when, where, which color


def fireworks(c, t, *text):
    dice = random.Random(3)
    for _ in range(26):
        x, y, v = dice.randrange(W), dice.randrange(H), 60 + int(40 * math.sin(t * 3 + dice.random() * 6))
        c.img.putpixel((x, y), (v, v, v + 25))
    for at, x, y, color in SHOTS:
        a = t - at
        if 0 <= a < 0.45:           # on its way up
            up = H - (H - y) * (1 - (1 - a / 0.45) ** 2)
            c.d.line((x, up, x, up + 4), fill=(255, 200, 120))
        elif 0.45 <= a < 1.75:
            a -= 0.45
            for ring, n, far in ((0, 20, 30), (1, 11, 17)):
                for k in range(n):
                    turn = math.tau * (k + ring / 2) / n
                    for tail in range(4):
                        b = max(0, a - tail * 0.05)
                        r, light = far * (1 - math.exp(-3.5 * b)), min(1, 2.2 * max(0, 1 - a / 1.3)) * (1, 0.7, 0.45, 0.25)[tail]
                        px, py = int(x + r * math.cos(turn)), int(y + r * math.sin(turn) + 7 * b * b)
                        if 0 <= px < W and 0 <= py < H:
                            c.d.rectangle((px, py, px + (tail == 0), py + (tail == 0)), fill=tuple(int(v * light) for v in PARTY[(color + ring * 2) % 6]))
    words(c, *text, colors=((255, 235, 150),))


def rainbow(c, t, *text):
    """A plane pulls a rainbow across, and it goes on waving."""
    nose = int(-14 + 125 * t)
    for x in range(min(W, max(0, nose))):
        y = 19 + round(2.4 * math.sin(x / 11 - t * 5))
        for k, color in enumerate(PARTY):
            c.d.line((x, y + k * 4, x, y + k * 4 + 3), fill=color)
    craft = plane(WHITE)
    c.picture(craft, nose, 25 + round(2.4 * math.sin(nose / 11 - t * 5)))
    top, big, bottom = text
    for part, show in (((top, "", ""), t > 0.3), (("", big, ""), t > 0.75), (("", "", bottom), t > 1.2)):
        if show:
            words(c, *part)


TOWS = ["......#####......", "........W........", "P....WWWWWW....##", "PWWWWWWWWWWWWWWW#", "PRRRRRRRRRRRRRRR.", "P...RRRRRR.......", ".....K..........."]


@lru_cache(maxsize=1)
def tow():
    return sprite(TOWS, (255, 225, 60), {"W": (255, 255, 255), "R": (255, 60, 70), "P": (190, 190, 190), "K": (40, 40, 40)})


def _cloud(d, x, y):
    for dx, dy, r in ((0, 0, 4), (6, -2, 5), (13, 0, 4)):
        d.ellipse((x + dx - r, y + dy - r, x + dx + r, y + dy + r), fill=(205, 220, 240))
    d.rectangle((x, y, x + 13, y + 4), fill=(205, 220, 240))


def banner(c, t, top, big, bottom):
    """A little plane tows the name by, over the fields on a sunny day."""
    c.d.rectangle((0, 0, W, H), fill=SKY_BLUE)
    c.d.ellipse((108, -8, 134, 18), fill=(255, 205, 40))
    for x, y, speed in ((20, 9, 5), (80, 12, 8), (120, 44, 11)):
        _cloud(c.d, int((x + speed * t) % (W + 40)) - 20, y)
    c.d.ellipse((-40, 56, 90, 90), fill=GRASS)
    c.d.ellipse((50, 58, 180, 95), fill=(45, 155, 60))
    big, lines = big or top, [top] if big else []
    name = largest(big, W - 30, LARGE, BIG, MEDIUM, SEMI, SMALL)
    big = fit(big, name, W - 12)
    long = max([width(big, name)] + [width(s, SMALL) for s in lines]) + 8
    rest = max(2, (W - long - 22) // 2)                  # where the plane waits a moment: in the middle, or as far as there is room
    if long + 22 > W - 2:
        rest = W - 2 - long - 22                          # the banner matters more than the plane
    x = rest + (W + 4 - rest) * (1 - min(1, t / 1.3)) ** 2 - (max(0, t - 3.0) ** 2) * 190
    bob = lambda at: round(1.6 * math.sin(t * 3 + at / 16))
    c.picture(tow(), int(x), 24 + bob(0))
    left, up, low = int(x) + 22, 13 if lines else 19, 43 if lines else 39
    c.d.line((int(x) + 16, 27 + bob(0), left, 28 + bob(22)), fill=(230, 230, 230))
    cloth = Image.new("RGB", (long, low - up), WHITE)
    from_ = _Cloth(cloth)
    if lines:
        from_.line(long // 2, 10, lines[0], SMALL, (30, 60, 140))
    from_.line(long // 2, low - up - 4, big, name, (220, 30, 60))
    for k in range(long):                                  # it waves
        c.img.paste(cloth.crop((k, 0, k + 1, low - up)), (left + k, up + bob(22 + k)))
    if bottom:
        name = largest(bottom, W - 8, SMALL, SMALL_LIGHT)
        lettering(c, W // 2, 60, fit(bottom, name, W - 8), name, (WHITE,))


class _Cloth:
    def __init__(self, img):
        self.img = img

    def line(self, x, y, text, name, color):
        mask, pad, top, w = font(name).mask(text)
        self.img.paste(color, (x - w // 2 - pad, y - top), mask)


@lru_cache(maxsize=16)
def _balloon(color, r):
    img = Image.new("RGBA", (2 * r + 1, 2 * r + 16))
    d = ImageDraw.Draw(img)
    d.line((r, 2 * r + 3, r, 2 * r + 15), fill=(110, 110, 120, 255))
    d.ellipse((0, 0, 2 * r, 2 * r + 3), fill=color + (255,))
    d.ellipse((r // 2, r // 2, r // 2 + 2, r // 2 + 3), fill=(255, 255, 255, 255))
    d.polygon((r - 1, 2 * r + 5, r + 1, 2 * r + 5, r, 2 * r + 3), fill=color + (255,))
    return img


def balloons(c, t, *text):
    c.d.rectangle((0, 0, W, H), fill=(14, 18, 62))
    dice = random.Random(12)
    for i in range(20):
        r, x = dice.choice((5, 6, 8)), int((i * 47 + 8) % (W - 8))
        y = H - 14 + (i % 10) * 7 - t * dice.uniform(34, 48) + (i // 10) * 50
        c.picture(_balloon(PARTY[i % 6], r), x - r + round(2 * math.sin(t * 2 + i)), int(y))
    words(c, *text)


def lights(c, t, *text):
    """A theater's sign: colored bulbs run around the name, and it goes through all colors."""
    around = [(x, 1) for x in range(1, W - 1, 5)] + [(W - 3, y) for y in range(6, H - 4, 5)] + [(x, H - 3) for x in range(W - 3, 0, -5)] + [(1, y) for y in range(H - 8, 3, -5)]
    for i, (x, y) in enumerate(around):
        light = 0.25 + 0.75 * (0.5 + 0.5 * math.cos((i / 6 - t * 1.4) * math.tau))
        c.d.rectangle((x, y, x + 1, y + 1), fill=hue(i / len(around) * 2 - t * 0.25, light))
    dice = random.Random(5)
    for _ in range(16):                                    # and a few stars twinkle
        x, y, light = dice.randrange(7, W - 7), dice.randrange(7, H - 7), max(0, math.sin(t * 3 + dice.random() * 6))
        if light > 0.2:
            color = hue(dice.random(), light)
            c.d.line((x - 1, y, x + 1, y), fill=color)
            c.d.line((x, y - 1, x, y + 1), fill=color)
    words(c, *text, colors=[hue(k / 9 - t * 0.35) for k in range(27)])


STYLES = {"confetti": confetti, "fireworks": fireworks, "rainbow": rainbow, "banner": banner, "balloons": balloons, "lights": lights}


def around(c, t):
    """Afterwards: the colors of the rainbow run around the alert's own screen, wherever it is dark."""
    px, step = c.img.load(), int(t * 8)
    edge = [(x, 0) for x in range(W)] + [(W - 1, y) for y in range(1, H)] + [(x, H - 1) for x in range(W - 2, -1, -1)] + [(0, y) for y in range(H - 2, 0, -1)]
    for i, (x, y) in enumerate(edge):
        if px[x, y] == (0, 0, 0):
            px[x, y] = PARTY[(i - step) // 8 % 6]
