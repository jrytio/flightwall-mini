"""Every screen the wall can show. A scene draws one picture for the moment t (seconds since it
came up) from a plain dict, so each one can be shown with live data or with samples."""
import math
import random
import re
import time

import segno

from . import arrivals, outlines
from .draw import AMBER, BARS, BIG, DIM, FAINT, GREEN, H, HUGE, LARGE, MEDIUM, MONO, RED, SEMI, SKY, SMALL, SMALL_LIGHT, SOFT, W, WHITE, plane, width

M = 2                                   # the margin: nothing but a flash or the lights comes closer to the edge than this many pixels
FIRST, LAST = M + 8, H - M - 2          # the baselines of the first and the last line; below it there is room for the tail of a g
TOP = W - M - width("12:59", SMALL) - 5     # how far the first line may go: the time is in the upper right corner of every screen
COMPASS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]


def compass_word(deg):
    return COMPASS[int((deg + 22.5) % 360 // 45)]


def clock(at):
    s = time.strftime("%I:%M %p", time.localtime(at))
    return s.lstrip("0")


def span(seconds):
    m = max(0, round(seconds / 60))
    if m < 60:
        return f"{m} min"
    return f"{m // 60} h {m % 60} m" if m % 60 else f"{m // 60} h"


def height(feet):
    """The way controllers say it in the US: feet below 18,000, and from there on the flight level, in hundreds of feet."""
    return f"FL{round(feet / 100)}" if feet >= 18000 else f"{feet:,} ft"


def ease(x):
    x = max(0, min(1, x))
    return 1 - (1 - x) ** 3


def _outline(d, color, size):
    """What this type of plane or helicopter looks like from above, pointing the way it is heading."""
    track = 45 if d.get("track") is None else round(d["track"] / 15) * 15 % 360
    return outlines.picture(outlines.find(d.get("type"), d.get("category"), d.get("military")), color, track, size)


def _logo(c, d, logos, x, y, size):
    """The airline's logo, or else the outline of the plane."""
    img = logos.fit(d["logo"], size, size) if d.get("logo") else None
    c.picture(img or _outline(d, SOFT, size), x, y, size, size)
    return img is not None


def _look(d):
    """Where to look for a plane, for a flash: that has no last line."""
    if d.get("bearing") is None:
        return None
    if d["miles"] < 0.5:
        return "Right above you"
    if d.get("visible") is False:
        return f"{d['miles']:.0f} mi {compass_word(d['bearing'])} of here"
    return f"Look {compass_word(d['bearing'])}, {d['miles']:.0f} mi away"


def _nearest(d):
    """When and where a plane comes closest."""
    n = d.get("nearest")
    return n and f"Nearest {clock(n['at'])[:-3]}, {n['miles']:.0f}mi {compass_word(n['bearing'])}"      # within the hour: no AM or PM, or it has to scroll


def _closer(d):
    """Whether a plane is coming closer (1), going away (-1) or flying past at about the same distance (0). From the way it flies and
    where it is, not from two distances: those jump about. A plane that flies straight on goes from 1 by 0 to -1, and never back."""
    if d.get("track") is None or d.get("bearing") is None:
        return 0
    toward = math.cos(math.radians(d["track"] - d["bearing"] - 180))
    return 0 if abs(toward) < 0.17 else 1 if toward > 0 else -1      # within 10 degrees of square to us


def _room(d):
    """How far the first line of a plane may go: the bars of our own receiver stand between it and the time."""
    return TOP - (7 if d.get("bars") is not None else 0)


def _flies(c, y, d, color=AMBER, x=M, right=W - M):
    """Last line for a plane: where it is from here, with a dot that is green when it comes closer, red when it goes away and gray when it
    flies past at about the same distance, and how high. No arrow: everybody takes one for the way it flies."""
    end = x
    if d.get("bearing") is not None:
        near = d["miles"] < 0.5
        end += c.text(x, y, "Overhead" if near else compass_word(d["bearing"]), SMALL, color)
        if not near:
            c.d.ellipse((end + 3, y - 6, end + 7, y - 2), fill={1: GREEN, 0: SOFT, -1: RED}[_closer(d)])
            end += 11
            end += c.text(end, y, f"{d['miles']:.0f}mi", SMALL, color)
    if d.get("alt") is None:
        return
    high = height(d["alt"])
    left = right - width(high, SMALL_LIGHT)
    c.text(right, y, high, SMALL_LIGHT, SOFT, "r")
    climb = d.get("climb") or 0
    if abs(climb) > 250 and left - end > 11:
        cx, up = left - 5, 2 if climb > 0 else -2
        c.d.polygon([(cx - 2, y - 4 + up // 2), (cx + 2, y - 4 + up // 2), (cx, y - 4 - up // 2)], fill=GREEN if climb > 0 else AMBER)


def _route(c, x, y, d):
    a, b = d["from"]["code"], d["to"]["code"]
    size = next((n for n in (MEDIUM, SEMI) if width(a, n) + width(b, n) + 17 <= W - M - x), SMALL)
    w = c.text(x, y, a, size, WHITE)
    c.picture(plane(AMBER), x + w + 2, y - 10)
    c.text(x + w + 17, y, b, size, WHITE)


def _big(text, room, *names):
    """The largest of these fonts in which the text fits."""
    return next((n for n in names if width(text, n) <= room), names[-1])


# ---- planes -----------------------------------------------------------------------------------

def _flight(d):
    """The number of the flight. A private plane flies under its registration (N123AB), which says nothing to anybody: then nothing."""
    name = d.get("number") or d.get("callsign") or ""
    bare = lambda s: (s or "").replace("-", "").upper()
    return "" if bare(name) == bare(d.get("reg")) or re.fullmatch(r"N[1-9]\d{0,4}[A-Z]{0,2}", name) else name


def overhead(c, t, d, logos):
    has_logo = _logo(c, d, logos, M, M, 38 - M)
    x, room = 40, W - M - 40
    num = _flight(d) or ("Military" if d.get("military") else "Private")
    c.scroll(x, FIRST, _room(d) - x, num, _big(num, _room(d) - x, SMALL, SMALL_LIGHT), SKY, t)
    name = d.get("type_name") or "Unknown plane"
    routed = d.get("from") and d.get("to")
    if routed:
        _route(c, x, 24, d)
        c.scroll(x, 36, room, name, SMALL_LIGHT, SOFT, t)
    else:
        c.scroll(x, 25, room, name, _big(name, room, MEDIUM, SEMI, SMALL), WHITE, t)
    # one line for what there is to say, taking turns
    say = [(f"{d['from']['city']} to {d['to']['city']}", WHITE)] if routed else []
    if d.get("nearest") and d["nearest"]["at"] > (d.get("now") or time.time()) + 45:
        say.insert(0, (_nearest(d), AMBER))
    who = d.get("airline") or d.get("owner") or ("Military" if d.get("military") and num != "Military" else None)
    if who and not (has_logo and routed):
        say.append((who, SOFT))
    if not routed and not who:
        say.append((f"{d['speed']} mph" if d.get("speed") else "Military flight" if d.get("military") else "Private flight", SOFT))
    k = int(t / 6) % len(say)
    c.moving = len(say) > 1
    c.scroll(M, 48, W - 2 * M, say[k][0], SMALL_LIGHT, say[k][1], t % 6 if len(say) > 1 else t)
    _flies(c, LAST, d)


def new_plane(c, t, d, logos):
    """A plane just came over. It jumps the line, but comes up as calmly as the others: movement is for alerts."""
    overhead(c, t, d, logos)


def coming(c, t, d, logos):
    """A neat plane that isn't in view yet: what it is, how long it takes and where to look then."""
    _logo(c, d, logos, M, M, 38 - M)
    x, room, now = 40, W - M - 40, d.get("now") or time.time()
    left = d["nearest"]["at"] - now
    c.text(x, FIRST, f"In {span(left)}" if left >= 60 else "Any min", SMALL, AMBER, room=_room(d) - x)
    name = d.get("type_name") or d.get("type") or "Neat plane"
    c.scroll(x, 24, room, name, _big(name, room, MEDIUM, SEMI, SMALL), WHITE, t)
    if d.get("from") and d.get("to"):
        c.text(x, 36, f"{d['from']['code']} to {d['to']['code']}", SMALL_LIGHT, SOFT)
    elif _flight(d):
        c.text(x, 36, _flight(d), SMALL_LIGHT, SOFT)
    say = [_nearest(d), f"In view {clock(d['coming'])}" if d.get("coming") else None]
    say = [s for s in say if s]
    c.moving = len(say) > 1
    c.scroll(M, 48, W - 2 * M, say[int(t / 5) % len(say)], SMALL_LIGHT, AMBER if int(t / 5) % len(say) == 0 else WHITE, t % 5)
    _flies(c, LAST, d)


FLASH = 3.2      # seconds
EMERGENCY = ("7500", "7600", "7700")


def _flash(c, t, d, top, big, bottom, color=AMBER):
    """The whole wall flashes while a plane flies across, when the page says that this alert does. True while that goes on.
    Slow enough not to bother anybody who can't stand flashing lights: under two a second."""
    way = _way(d)
    if t >= _intro(d):
        return False
    color = RED if d.get("squawk") in EMERGENCY else color
    if way in arrivals.STYLES:
        c.moving, c.clock = True, False
        arrivals.STYLES[way](c, t, top, big, bottom, **({"bearing": d.get("bearing")} if way == "radar" else {"craft": _outline({**d, "track": 75}, WHITE, 19)} if way == "contrails" else {}))
        return True
    back, ink = (color, (0, 0, 0)) if t % 0.8 < 0.4 else ((0, 0, 0), color)
    c.moving, c.clock = True, False
    c.d.rectangle((0, 0, W, H), fill=back)
    for text, y, names in ((top, 13, (SMALL, SMALL_LIGHT)), (big, 36, (LARGE, BIG, MEDIUM, SEMI, SMALL)), (bottom, 61, (SMALL, SMALL_LIGHT))):
        name = _big(text, W - 6, *names)
        if width(text, name) > W - 6:
            c.text(3, y, text, name, ink, room=W - 6)
        else:
            c.text(W // 2, y, text, name, ink, "m")
    c.d.line((0, 44, int(W * t / FLASH), 44), fill=ink)
    x = int(-12 + (W + 12) * t / FLASH)
    c.d.polygon([(x + 12, 44), (x + 4, 42), (x, 38), (x + 1, 44), (x, 50), (x + 4, 46)], fill=ink)
    return True


def _way(d):
    """How this alert comes in. An emergency always flashes, unless it was to come in calmly or with a push."""
    way = d.get("arrives")
    return "flash" if way in arrivals.STYLES and d.get("squawk") in EMERGENCY else way


def _intro(d):
    """How long that takes before the alert's own screen is up."""
    way = _way(d)
    return FLASH if way == "flash" else arrivals.SECONDS if way in arrivals.STYLES else 0


def _after(t, d):
    """How long the alert's own screen has been up."""
    return t - _intro(d)


def favorite(c, t, d, logos):
    """A favorite, in an amber frame. When it flashes, lights run around it afterwards."""
    if _flash(c, t, d, "Your favorite", d.get("favorite") or "", "is on its way" if d.get("coming") else "is in view"):
        return
    (coming if d.get("coming") and d.get("nearest") else overhead)(c, _after(t, d), d, logos)
    runs, px, step = _way(d) == "flash", c.img.load(), int(t * 8)
    c.moving = c.moving or runs
    edge = [(x, 0) for x in range(W)] + [(W - 1, y) for y in range(H)] + [(x, H - 1) for x in range(W - 1, -1, -1)] + [(0, y) for y in range(H - 1, -1, -1)]
    for i, (x, y) in enumerate(edge):
        if (not runs or (i - step) % 12 < 6) and px[x, y] == (0, 0, 0):
            px[x, y] = AMBER


def friend_overhead(c, t, d, logos):
    """Someone you know is in the plane above the house."""
    look = "LOOK UP!" if d.get("bearing") is None or d["miles"] < 0.5 else f"LOOK {compass_word(d['bearing'])}!"
    if _flash(c, t, d, "That's", d["who"], look):
        return
    t = _after(t, d)
    c.frame(M, AMBER)
    _logo(c, d, logos, 4, 15, 30)
    c.inset = (3, 3)
    c.text(5, 13, look, SMALL, AMBER)
    line = f"That's {d['who']}"
    c.scroll(38, 28, W - 42, line, _big(line, W - 42, MEDIUM, SEMI, SMALL), WHITE, t)
    c.scroll(38, 41, W - 42, " · ".join(s for s in (d.get("number"), f"{d['from']['city']} to {d['to']['city']}") if s), SMALL_LIGHT, SOFT, t)
    _flies(c, 57, d, x=5, right=W - 5)


def rare(c, t, d, logos):
    """Something out of the ordinary. Once the alert has said what, it is a plane like any other; the bar that says so stays for an
    emergency, and when nothing went before."""
    color = RED if d.get("squawk") in EMERGENCY else AMBER
    name = d.get("type_name") or _flight(d) or "Unknown plane"
    if _flash(c, t, d, d["why"], name, _look(d) or "", color):
        return
    t = _after(t, d)
    if _intro(d) and d.get("squawk") not in EMERGENCY:
        return overhead(c, t, d, logos)
    end = TOP + 2 if d.get("bars") is None else _room(d) - 1
    c.d.rectangle((M, M, end, M + 11), fill=color)
    c.scroll(M + 2, M + 9, end - M - 3, d["why"], _big(d["why"], end - M - 3, SMALL, SMALL_LIGHT), (0, 0, 0), t)
    img = logos.fit(d["logo"], 32, 32) if d.get("logo") and not d.get("military") else None
    c.picture(img or _outline(d, color, 33), M, 15, 33, 33)
    c.scroll(38, 29, W - M - 38, name, _big(name, W - M - 38, MEDIUM, SEMI), WHITE, t)
    lines = [" · ".join(x for x in (d.get("airline") or d.get("owner"), _flight(d)) if x) or "Private flight"]
    if d.get("from") and d.get("to"):
        lines.append(f"{d['from']['city']} to {d['to']['city']}")
    k = min(len(lines) - 1, int(t / 5))
    c.scroll(38, 42, W - M - 38, lines[k], SMALL_LIGHT, SOFT, t - 5 * k)
    _flies(c, LAST, d, color)


# ---- people's flights --------------------------------------------------------------------------

def tracked(c, t, d, logos):
    """One followed flight: who, the plane on its way, and when it lands."""
    now, part, status = d.get("now") or time.time(), d.get("part"), d.get("status")
    num = d.get("number") or ""
    room = TOP - width(num, SMALL_LIGHT) - M - 5
    x = M + c.text(M, FIRST, d["who"], _big(d["who"], room, SMALL, SMALL_LIGHT), WHITE, room=room) + 5
    c.text(x, FIRST, num, SMALL_LIGHT, SKY)
    # the way there
    a, b = d["from"]["code"], d["to"]["code"]
    x0 = M + c.text(M, 23, a, SMALL, AMBER) + 5
    x1 = W - M - c.text(W - M, 23, b, SMALL, AMBER, "r") - 5
    p = 1 if status == "landed" else part or 0
    for i in range(x0, x1, 4):
        c.d.rectangle((i, 19, i + 1, 19), fill=GREEN if (i - x0) / (x1 - x0) < p else DIM)
    c.picture(plane(WHITE), int(x0 + (x1 - x0 - 13) * p), 14)
    # when
    if status == "cancelled":
        big, small, color = "Cancelled", "", RED
    elif status == "landed":
        big, small, color = "Landed", f"at {clock(d['lands'])}" if d.get("lands") else "", GREEN
    elif part is not None:
        big, small, color = (clock(d["lands"]), f"lands in {span(d['lands'] - now)}", WHITE) if d.get("lands") else ("In the air", "", GREEN)
    elif d.get("departs"):
        away = d["departs"] - now
        big, color = clock(d["departs"]), WHITE
        small = f"leaves in {span(away)}" if away < 86400 else time.strftime("leaves %a, %b %-d", time.localtime(d["departs"]))
    else:
        big, small, color = (d.get("day") or "Soon").capitalize(), "", WHITE
    img = logos.fit(d["logo"], 28, 25) if d.get("logo") else None
    x = 34 if img else M
    c.picture(img, M, 26, 28, 25)
    c.text(x, 41, big, _big(big, W - M - x, BIG, MEDIUM), color)
    c.text(x, 50, small, SMALL_LIGHT, SOFT, room=W - M - x)
    # last line: what matters now, one thing after the other when it doesn't fit
    there, notes = part is not None or status == "landed", []
    if (d.get("late") or 0) >= 10:
        notes.append((f"{round(d['late'])} min late", RED))
    elif d.get("departs") and not there and status != "cancelled":
        notes.append(("on time", GREEN))
    if d.get("to_gate" if there else "gate"):
        notes.append((f"gate {d['to_gate' if there else 'gate']}", AMBER))
    if there and d.get("belt"):
        notes.append((f"bags at {d['belt']}", AMBER))
    if part is not None and d.get("alt"):
        notes.append((height(d['alt']), SOFT))
    pages, line, w = [], [], 0
    for n in notes or [(f"{d['from']['city']} to {d['to']['city']}", SOFT)]:
        if line and w + width(n[0], SMALL) > W - 2 * M:
            pages.append(line)
            line, w = [], 0
        line.append(n)
        w += width(n[0], SMALL) + 8
    pages.append(line)
    c.moving = len(pages) > 1
    x = M
    for text, color in pages[int(t / 3.5) % len(pages)]:
        x += c.text(x, LAST, text, SMALL, color, room=W - 2 * M) + 8


# ---- the airport ---------------------------------------------------------------------------------

STATUS = {"LANDING": SKY, "ON TIME": WHITE, "DELAYED": RED, "IN FLIGHT": SKY,
          "LANDED": GREEN, "DEPARTED": GREEN, "TAXIING": AMBER, "LEAVING": AMBER, "CANCELLED": RED}
FLAPS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"


def _flap(text, t, row):
    """Letters that rattle into place, one after the other, like the old boards."""
    done = int(max(0, t - 0.1 * row) * 22)
    if done >= len(text):
        return text
    rnd = random.Random(int(t * 10) * 97 + row)
    return "".join(ch if i < done or ch == " " else rnd.choice(FLAPS) for i, ch in enumerate(text))


def _rows(c, t, rows, pages, every):
    """Five lines: the names stand still on the left, the right side flips from one thing to the next."""
    page, since = int(t / every) % len(pages), t % every
    c.moving = since < 1.4 or t < 1.4
    for i, r in enumerate(rows[:5]):
        y = 20 + i * 10
        right, color = pages[page](r)
        title = r["title"].upper()
        room = (W - 2 * M - 5 * 8 - 4) // 5     # the same place for every page, so the titles stand still
        if len(title) > room:
            whole = title[:room + 1].rsplit(" ", 1)[0]      # rather stop at a word than in the middle of one
            title = (whole if len(whole) >= 8 else title[:room]).rstrip(" :-,&/")
        c.text(M, y, _flap(title, t, i), MONO, WHITE)
        c.text(W - M, y, _flap((right or "")[:9], since, i), MONO, color, "r")


def airport(c, t, d, logos):
    """The board in the hall of the airport."""
    into = d["side"] == "in"
    c.d.rectangle((M, M, W - M - 1, M + 10), fill=(0, 40, 120))
    x = M + 2 + c.text(M + 2, M + 9, d.get("code") or "", SMALL, AMBER) + 4
    name = "ARRIVALS" if into else "DEPARTURES"
    c.text(x, M + 9, name, _big(name, TOP - 2 - x, SMALL, MONO), WHITE)
    c.corner, c.inset = (0, 40, 120), (2, 1)
    color = lambda r: STATUS.get(r["status"], WHITE)
    pages = [lambda r: (r.get("soon") or r["when"], AMBER), lambda r: (r["status"], color(r)), lambda r: (r.get("flight"), SKY)]
    if not into and any(r.get("gate") for r in d["rows"]):
        pages.append(lambda r: (r.get("gate"), AMBER))
    _rows(c, t, d["rows"], pages, d.get("every") or 3.7)


# ---- small things ---------------------------------------------------------------------------------

SKYLINE = {"sunny": "sun", "clear-night": "moon", "partlycloudy": "part", "cloudy": "cloud", "fog": "cloud", "rainy": "rain", "pouring": "rain",
           "lightning": "bolt", "lightning-rainy": "bolt", "snowy": "snow", "snowy-rainy": "snow", "hail": "snow", "windy": "cloud", "windy-variant": "cloud"}
SKY_WORDS = {"partlycloudy": "Partly cloudy", "clear-night": "Clear", "lightning-rainy": "Thunderstorms", "snowy-rainy": "Sleet", "windy-variant": "Windy"}


def _weather(c, kind, cx, cy, t):
    d = c.d
    if kind in ("sun", "part"):
        sx, sy = (cx, cy) if kind == "sun" else (cx + 6, cy - 6)
        r = 8 if kind == "sun" else 6
        d.ellipse((sx - r, sy - r, sx + r, sy + r), fill=(255, 190, 30))
        for i in range(8):
            a = math.pi / 4 * i
            d.line((sx + math.cos(a) * (r + 3), sy + math.sin(a) * (r + 3), sx + math.cos(a) * (r + 5), sy + math.sin(a) * (r + 5)), fill=(255, 190, 30))
    if kind == "moon":
        d.ellipse((cx - 9, cy - 9, cx + 9, cy + 9), fill=(225, 225, 200))
        d.ellipse((cx - 3, cy - 12, cx + 14, cy + 5), fill=(0, 0, 0))
        return
    if kind != "sun":
        y = cy + (3 if kind == "part" else -3)
        for x0, y0, r in ((-8, 1, 6), (0, -3, 8), (9, 1, 6)):
            d.ellipse((cx + x0 - r, y + y0 - r, cx + x0 + r, y + y0 + r), fill=SOFT)
        d.rectangle((cx - 8, y + 1, cx + 9, y + 7), fill=SOFT)
        if kind in ("rain", "snow"):
            c.moving = True
            for i in range(5):
                fy = (t * (22 if kind == "rain" else 9) + i * 5) % 11
                x, py = cx - 9 + i * 5, y + 9 + int(fy)
                if kind == "rain":
                    d.line((x, py, x - 1, py + 2), fill=SKY)
                else:
                    d.point((x + (i % 2), py), fill=WHITE)
        if kind == "bolt":
            d.polygon([(cx + 2, y + 7), (cx - 5, y + 15), (cx, y + 15), (cx - 3, y + 21), (cx + 6, y + 12), (cx + 1, y + 12)], fill=(255, 210, 40))


def home(c, t, d, logos):
    """Clock and weather, for a quiet sky."""
    lt = time.localtime(d.get("now") or time.time())
    c.text(M, 29, time.strftime("%I:%M", lt).lstrip("0"), HUGE, WHITE)
    sky = d.get("sky") or ""
    if d.get("temp") is not None:
        _weather(c, SKYLINE.get(sky, "cloud"), W - 18 - M, 17 + M, t)
        w = c.text(M, 46, f"{round(d['temp'])}\u00b0", MEDIUM, WHITE)
        c.text(M + w + 5, 46, SKY_WORDS.get(sky, sky.replace("-", " ").capitalize()), SMALL_LIGHT, SOFT, room=W - w - 5 - 2 * M)
    c.text(M, LAST, time.strftime("%A, %b %-d", lt), SMALL, AMBER, room=W - 2 * M)


def setup(c, t, d, logos):
    """First start: the phone's camera reads the code, joins the wall's own network and gets its page.
    On the real wall the firmware draws this itself, because there is no Wi-Fi yet."""
    code = segno.make(f"WIFI:T:WPA;S:{d['wifi']};P:{d['code']};;", error="m", micro=False)
    c.d.rectangle((0, 0, 63, 63), fill=WHITE)
    for y, row in enumerate(code.matrix):
        for x, dark in enumerate(row):
            if dark:
                c.d.rectangle((3 + x * 2, 3 + y * 2, 4 + x * 2, 4 + y * 2), fill=(0, 0, 0))
    for y, line, name, color in ((12, "New here", SMALL, AMBER), (23, "Scan me", SMALL_LIGHT, SOFT), (33, "or join", SMALL_LIGHT, SOFT), (47, d["wifi"], SMALL, WHITE), (59, d["code"], SMALL, WHITE)):
        c.text(68, y, line, name, color, room=60)


ALL = {f.__name__: f for f in (coming, favorite, overhead, new_plane, friend_overhead, rare, tracked, airport, home, setup)}


def draw(name, c, t, d, logos):
    """The screen, with the time in its upper right corner, and next to it how well our own receiver hears the plane. The clock has its own, and the Wi-Fi code no room for one."""
    if name in ALL:
        ALL[name](c, t, d, logos)
    if name in ("home", "setup") or not c.clock:
        return
    text, x, y = clock(d.get("now") or time.time())[:-3], W - M - c.inset[0], FIRST + c.inset[1]
    left, bars = x - width(text, SMALL), d.get("bars")
    c.d.rectangle((left - (2 if bars is None else 11), y - 8, x, y), fill=c.corner)
    if bars is not None:
        c.picture(BARS[bars], left - 10, y - 8)
    c.text(x, y, text, SMALL, WHITE, "r")
