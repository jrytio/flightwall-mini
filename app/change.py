"""How one screen makes way for the next. The wall does this by itself (firmware/src/change.cpp, the same sums); this one is for the page and for older firmware."""
from PIL import Image

STYLES = ["fade", "cross", "dissolve", "cut"]           # what the page offers
ALERTS = ["favorite", "rare", "friend_overhead"]
CHEERS = ["confetti", "fireworks", "rainbow", "banner", "balloons", "lights"]      # a few seconds of party first, see cheer.py
ARRIVES = ["flash", "push", "calm", *CHEERS, "surprise"]     # how each of those comes in: the whole wall flashes first, it pushes the old screen away, like any other, or cheerfully, or with another of those each time


def arrives(wanted, began):
    """The way itself: a surprise is another one for every alert, and the same all through it."""
    return CHEERS[int(began) % len(CHEERS)] if wanted == "surprise" else wanted
SECONDS = {"cut": 0, "fade": 1.0, "cross": 0.8, "dissolve": 1.2, "push": 0.6}
NUMBER = {"fade": 1, "cross": 2, "dissolve": 3, "push": 4}      # what the wall calls them


def grain(x, y):
    """0 to 255, in no order one can see: when this dot has its turn in a dissolve."""
    v = (x * 374761393 + y * 668265263) & 0xFFFFFFFF
    v = ((v ^ v >> 13) * 1274126177) & 0xFFFFFFFF
    return v >> 16 & 255


GRAIN = Image.new("L", (128, 64))
GRAIN.putdata([grain(x, y) for y in range(64) for x in range(128)])


def far(t):
    """How far it is after this part of the time, both 0 to 1: it starts and ends gently, and a fade is through the dark quickly."""
    t = max(0, min(1, t))
    return t * t * (3 - 2 * t)


def blend(style, old, new, t):
    at = int(far(t) * 256)
    if style == "fade":
        img, light = (old, 128 - at) if at < 128 else (new, at - 128)
        return img.point(lambda v: v * light >> 7)
    if style == "cross":
        return Image.blend(old, new, at / 256)
    if style == "dissolve":
        return Image.composite(new, old, GRAIN.point(lambda v: 255 if v < at else 0))
    if style == "push":
        edge = old.height * at >> 8
        both = Image.new("RGB", old.size)
        both.paste(old, (0, -edge))
        both.paste(new, (0, old.height - edge))
        return both
    return new
