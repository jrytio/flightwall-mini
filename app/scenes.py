"""Every screen the wall can show. A scene draws one picture for the moment t (seconds since it
came up) from a plain dict, so each one can be shown with live data or with samples."""
import math
import random
import re
import time

import segno

from .draw import AMBER, BIG, DIM, FAINT, GREEN, H, HUGE, LARGE, MEDIUM, MONO, RED, SEMI, SKY, SMALL, SMALL_LIGHT, SOFT, W, WHITE, big_plane, plane, width

TOP = W - width("12:59", SMALL) - 6     # how far the first line may go: the time is in the upper right corner of every screen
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


def ease(x):
    x = max(0, min(1, x))
    return 1 - (1 - x) ** 3


def blink(t, every=1.0):
    return t % every < every / 2


def _logo(c, d, logos, x, y, size):
    """The airline's logo, or a plane pointing the way it is heading."""
    img = logos.fit(d["logo"], size, size) if d.get("logo") else None
    c.picture(img or big_plane(SOFT, int(d.get("track") or 45) // 15 * 15, size - 2), x, y, size, size)
    return img is not None


def _look(d):
    """Where to look for a plane, in words only: everybody takes an arrow for the way it flies."""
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
    return n and f"Nearest {clock(n['at'])}, {n['miles']:.0f} mi {compass_word(n['bearing'])}"


def _flies(c, y, d, color=AMBER, x=2, right=W - 1):
    """Last line for a plane: which way it flies and how high."""
    end = x
    if d.get("track") is not None:
        c.arrow(x + 4, y - 4, round(d["track"] / 45), color)
        end = x + 13 + c.text(x + 13, y, f"Flying {compass_word(d['track'])}", SMALL, color)
    if d.get("alt") is None:
        return
    text = f"{d['alt']:,} ft"
    left = right - width(text, SMALL_LIGHT)
    c.text(right, y, text, SMALL_LIGHT, SOFT, "r")
    climb = d.get("climb") or 0
    if abs(climb) > 250 and left - end > 8:
        cx, up = left - 5, 2 if climb > 0 else -2
        c.d.polygon([(cx - 2, y - 4 + up // 2), (cx + 2, y - 4 + up // 2), (cx, y - 4 - up // 2)], fill=GREEN if climb > 0 else AMBER)


def _route(c, x, y, d):
    a, b = d["from"]["code"], d["to"]["code"]
    size = MEDIUM if width(a, MEDIUM) + width(b, MEDIUM) + 17 <= W - x else SEMI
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
    has_logo = _logo(c, d, logos, 0, 1, 37)
    x, room = 40, W - 40
    num = _flight(d) or ("Military" if d.get("military") else "Private")
    c.text(x, 9, num, SMALL, SKY, room=TOP - x)
    name = d.get("type_name") or "Unknown plane"
    routed = d.get("from") and d.get("to")
    if routed:
        _route(c, x, 24, d)
        c.scroll(x, 36, room, name, SMALL_LIGHT, SOFT, t)
    else:
        c.scroll(x, 25, room, name, _big(name, room, MEDIUM, SEMI, SMALL), WHITE, t)
    # one line for what there is to say, taking turns
    say = [(_look(d), AMBER)] if _look(d) else []
    if routed:
        say.append((f"{d['from']['city']} to {d['to']['city']}", WHITE))
    if d.get("nearest") and d["nearest"]["at"] > (d.get("now") or time.time()) + 45:
        say.insert(1, (_nearest(d), AMBER))
    who = d.get("airline") or d.get("owner") or ("Military" if d.get("military") else None)
    if who and not (has_logo and routed):
        say.append((who, SOFT))
    if not routed and not who:
        say.append((f"{d['speed']} mph" if d.get("speed") else "Private flight", SOFT))
    k = int(t / 6) % len(say)
    c.moving = len(say) > 1
    c.scroll(2, 49, W - 4, say[k][0], SMALL_LIGHT, say[k][1], t % 6 if len(say) > 1 else t)
    _flies(c, 61, d)


def new_plane(c, t, d, logos):
    """A plane just came over: it flies in and pulls its screen along."""
    overhead(c, t, d, logos)
    if t < 1.5:
        c.moving = True
        x = int((W + 40) * t / 1.5) - 40
        if x + 16 < W:
            c.d.rectangle((max(0, x + 16), 0, W, H), fill=(0, 0, 0))
        c.picture(big_plane(AMBER, 90, 40), x, 12)


def coming(c, t, d, logos):
    """A neat plane that isn't in view yet: what it is, how long it takes and where to look then."""
    _logo(c, d, logos, 0, 1, 37)
    x, room, now = 40, W - 40, d.get("now") or time.time()
    left = d["nearest"]["at"] - now
    c.text(x, 9, f"In {span(left)}" if left >= 60 else "Any minute", SMALL, AMBER, room=TOP - x)
    name = d.get("type_name") or d.get("type") or "Neat plane"
    c.scroll(x, 24, room, name, _big(name, room, MEDIUM, SEMI, SMALL), WHITE, t)
    if d.get("from") and d.get("to"):
        c.text(x, 36, f"{d['from']['code']} to {d['to']['code']}", SMALL_LIGHT, SOFT)
    elif _flight(d):
        c.text(x, 36, _flight(d), SMALL_LIGHT, SOFT)
    say = [_nearest(d), f"In view {clock(d['coming'])}" if d.get("coming") else None, f"Now {d['miles']:.0f} mi {compass_word(d['bearing'])} of here"]
    say = [s for s in say if s]
    c.moving = True
    c.scroll(2, 49, W - 4, say[int(t / 5) % len(say)], SMALL_LIGHT, AMBER if int(t / 5) % len(say) == 0 else WHITE, t % 5)
    _flies(c, 61, d)


def favorite(c, t, d, logos):
    """The alarm for a favorite: the whole wall flashes while a plane flies across, then lights run around what there is to know.
    Slow enough not to bother anybody who can't stand flashing lights: under two a second."""
    if t < 3.2:
        on = t % 0.8 < 0.4
        back, ink = (AMBER, (0, 0, 0)) if on else ((0, 0, 0), AMBER)
        c.moving, c.clock = True, False
        c.d.rectangle((0, 0, W, H), fill=back)
        for text, y, name in (("Your favorite", 13, SMALL), (d.get("favorite") or "", 36, _big(d.get("favorite") or "", W - 6, LARGE, BIG, MEDIUM)), ("is on its way" if d.get("coming") else "is in view", 60, SMALL)):
            c.text(W // 2, y, text, name, ink, "m")
        c.d.line((0, 44, int(W * t / 3.2), 44), fill=ink)
        x = int(-12 + (W + 12) * t / 3.2)
        c.d.polygon([(x + 12, 44), (x + 4, 42), (x, 38), (x + 1, 44), (x, 50), (x + 4, 46)], fill=ink)
        return
    (coming if d.get("coming") and d.get("nearest") else overhead)(c, t - 3.2, d, logos)
    c.moving, px, step = True, c.img.load(), int(t * 8)
    edge = [(x, 0) for x in range(W)] + [(W - 1, y) for y in range(H)] + [(x, H - 1) for x in range(W - 1, -1, -1)] + [(0, y) for y in range(H - 1, -1, -1)]
    for i, (x, y) in enumerate(edge):
        if (i - step) % 12 < 6 and px[x, y] == (0, 0, 0):
            px[x, y] = AMBER


def friend_overhead(c, t, d, logos):
    """Someone you know is in the plane above the house."""
    c.frame(AMBER if blink(t, 0.8) or t > 4 else FAINT)
    c.moving = t < 4.2
    _logo(c, d, logos, 4, 15, 30)
    c.inset = 3
    c.text(5, 12, "LOOK UP!" if d.get("bearing") is None or d["miles"] < 0.5 else f"LOOK {compass_word(d['bearing'])}!", SMALL, AMBER)
    line = f"That's {d['who']}"
    c.scroll(38, 28, W - 42, line, _big(line, W - 42, MEDIUM, SEMI, SMALL), WHITE, t)
    c.scroll(38, 41, W - 42, " · ".join(s for s in (d.get("number"), f"{d['from']['city']} to {d['to']['city']}") if s), SMALL_LIGHT, SOFT, t)
    _flies(c, 57, d, x=5, right=W - 5)


def rare(c, t, d, logos):
    color = RED if d.get("squawk") in ("7500", "7600", "7700") else AMBER
    on = blink(t, 0.7) or t > 6
    c.moving = t < 6.2
    c.d.rectangle((0, 0, TOP + 2, 12), fill=color if on else FAINT)
    c.text(2, 10, d["why"], _big(d["why"], TOP - 2, SMALL, SMALL_LIGHT), (0, 0, 0) if on else color, room=TOP - 2)
    img = logos.fit(d["logo"], 32, 32) if d.get("logo") and not d.get("military") else None
    c.picture(img or big_plane(color, int(d.get("track") or 45) // 15 * 15, 32), 1, 15, 33, 33)
    name = d.get("type_name") or _flight(d) or "Unknown plane"
    c.scroll(38, 29, W - 39, name, _big(name, W - 39, MEDIUM, SEMI), WHITE, t)
    lines = [" · ".join(x for x in (d.get("airline") or d.get("owner"), _flight(d)) if x) or "Private flight"]
    if d.get("from") and d.get("to"):
        lines.append(f"{d['from']['city']} to {d['to']['city']}")
    if _look(d):
        lines.insert(1, _look(d))
    k = min(len(lines) - 1, int(t / 5))
    c.scroll(38, 42, W - 39, lines[k], SMALL_LIGHT, AMBER if lines[k] == _look(d) else SOFT, t - 5 * k)
    _flies(c, 61, d, color)


# ---- people's flights --------------------------------------------------------------------------

def tracked(c, t, d, logos):
    """One followed flight: who, the plane on its way, and when it lands."""
    now, part, status = d.get("now") or time.time(), d.get("part"), d.get("status")
    num = d.get("number") or ""
    room = TOP - width(num, SMALL_LIGHT) - 7
    x = 2 + c.text(2, 9, d["who"], _big(d["who"], room, SMALL, SMALL_LIGHT), WHITE, room=room) + 5
    c.text(x, 9, num, SMALL_LIGHT, SKY)
    # the way there
    a, b = d["from"]["code"], d["to"]["code"]
    x0 = 2 + c.text(2, 24, a, SMALL, AMBER) + 5
    x1 = W - 2 - c.text(W - 2, 24, b, SMALL, AMBER, "r") - 5
    p = 1 if status == "landed" else part or 0
    for i in range(x0, x1, 4):
        c.d.rectangle((i, 20, i + 1, 20), fill=GREEN if (i - x0) / (x1 - x0) < p else DIM)
    c.picture(plane(WHITE), int(x0 + (x1 - x0 - 13) * p), 15)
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
    img = logos.fit(d["logo"], 28, 26) if d.get("logo") else None
    x = 34 if img else 2
    c.picture(img, 1, 27, 29, 26)
    c.text(x, 41, big, _big(big, W - x - 2, BIG, MEDIUM), color)
    c.text(x, 51, small, SMALL_LIGHT, SOFT, room=W - x)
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
        notes.append((f"{d['alt']:,} ft", SOFT))
    pages, line, w = [], [], 0
    for n in notes or [(f"{d['from']['city']} to {d['to']['city']}", SOFT)]:
        if line and w + width(n[0], SMALL) > W - 4:
            pages.append(line)
            line, w = [], 0
        line.append(n)
        w += width(n[0], SMALL) + 8
    pages.append(line)
    c.moving = len(pages) > 1
    x = 2
    for text, color in pages[int(t / 3.5) % len(pages)]:
        x += c.text(x, 62, text, SMALL, color, room=W - 4) + 8


def pickup(c, t, d, logos):
    """The last hour before someone lands at the home airport."""
    leave = (d["leave_at"] - (d.get("now") or time.time())) / 60
    color = GREEN if leave > 10 else AMBER if leave > 0 else RED
    c.d.rectangle((0, 0, 2, H), fill=color)
    c.text(7, 9, f"Pick up {d['who']}", SMALL, color, room=TOP - 7)
    if leave > 0:
        big = f"Leave in {span(leave * 60)}"
    else:
        big = "Leave now" if blink(t, 1.2) or t > 8 else ""
        c.moving = t < 8.2
    c.text(7, 27, big, _big(big, W - 9, LARGE, BIG, MEDIUM, SEMI, SMALL), WHITE, room=W - 8)
    c.text(7, 40, ("landed " if d.get("status") == "landed" else "lands ") + clock(d["lands"]), SMALL, SOFT)
    bits = [f"gate {d['to_gate']}"] if d.get("to_gate") else []
    if d.get("belt"):
        bits.append(f"bags at {d['belt']}")
    if (d.get("late") or 0) >= 10:
        bits.append(f"{round(d['late'])} min late")
    c.scroll(7, 51, W - 9, " · ".join(bits) or f"from {d['from']['city']}", SMALL_LIGHT, SOFT, t)
    part = 1 if d.get("status") == "landed" else d.get("part") or 0
    c.bar(58, part, color, 2, 7, W - 2)
    c.picture(plane(WHITE), int(7 + (W - 22) * part), 53)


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
        room = (W - 2 - 5 * 8 - 5) // 5     # the same place for every page, so the titles stand still
        if len(title) > room:
            whole = title[:room + 1].rsplit(" ", 1)[0]      # rather stop at a word than in the middle of one
            title = (whole if len(whole) >= 8 else title[:room]).rstrip(" :-,&/")
        c.text(1, y, _flap(title, t, i), MONO, WHITE)
        c.text(W - 1, y, _flap((right or "")[:9], since, i), MONO, color, "r")


def airport(c, t, d, logos):
    """The board in the hall of the airport."""
    into = d["side"] == "in"
    c.d.rectangle((0, 0, W, 11), fill=(0, 40, 120))
    x = 2 + c.text(2, 9, d.get("code") or "", SMALL, AMBER) + 4
    name = "ARRIVALS" if into else "DEPARTURES"
    c.text(x, 9, name, _big(name, TOP - x, SMALL, MONO), WHITE)
    c.corner = (0, 40, 120)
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
    c.text(2, 29, time.strftime("%I:%M", lt).lstrip("0"), HUGE, WHITE)
    sky = d.get("sky") or ""
    if d.get("temp") is not None:
        _weather(c, SKYLINE.get(sky, "cloud"), W - 20, 17, t)
        w = c.text(2, 46, f"{round(d['temp'])}\u00b0", MEDIUM, WHITE)
        c.text(2 + w + 5, 46, SKY_WORDS.get(sky, sky.replace("-", " ").capitalize()), SMALL_LIGHT, SOFT, room=W - w - 9)
    c.text(2, 60, time.strftime("%A, %b %-d", lt), SMALL, AMBER)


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


ALL = {f.__name__: f for f in (coming, favorite, overhead, new_plane, friend_overhead, rare, tracked, pickup, airport, home, setup)}


def draw(name, c, t, d, logos):
    """The screen, with the time in its upper right corner. The clock has its own, and the Wi-Fi code no room for one."""
    if name in ALL:
        ALL[name](c, t, d, logos)
    if name in ("home", "setup") or not c.clock:
        return
    text, x, y = clock(d.get("now") or time.time())[:-3], W - 1 - c.inset, 9 + c.inset
    c.d.rectangle((x - width(text, SMALL) - 2, y - 8, x, y), fill=c.corner)
    c.text(x, y, text, SMALL, WHITE, "r")
