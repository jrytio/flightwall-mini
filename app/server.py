"""The wall's brain: decides what is on, draws it, and sends the picture to whoever is watching
(the real wall and the preview page)."""
import asyncio
import datetime
import ipaddress
import json
import os
import re
import socket
import threading
import time
from dataclasses import replace

from aiohttp import WSMsgType, web

from . import airport, change, feed, samples, scenes
from .draw import H, W, Canvas, rgb565
from .logos import Logos
from .sources import Sources, State, Store
from .times import is_off
from .turns import MOST, NEWS, QUIET, STALE, TURNS, Line, Screen, order
from .watch import KINDS, NEAT, WAYS, names

DATA = os.environ.get("WALL_DATA", "/data")
FPS = 12
DEFAULTS = {
    "show": {k: True for k in TURNS + NEWS}, "order": TURNS, "stay": 15,      # seconds each screen stays
    "brightness": 70, "airport": "",
    "codes": {},                                                              # airports by another code: "ABC": "DEF" shows DEF for ABC. Only on the wall
    "radius": 150, "neat": ["A380", "A350", "A340", "787", "777", "747", "Oddities"], "neat_more": [], "ahead": 15,     # neat planes: miles, which, minutes of warning
    "favorites": [],                                                          # types, flight numbers, registrations that raise the alarm
    "near": 200, "lowest": 0, "highest": 45000, "kinds": {"airliner": True, "regional": True, "jet": False, "small": False, "heli": True, "military": True}, "only_seen": False,      # all others
    "change": "fade", "alerts": {k: "flash" for k in change.ALERTS},          # how one screen makes way for the next, and how each alert does, see change.py
    "round": 120, "first": "interesting",                                     # seconds in which all has its turn, and which planes when not all fit
    "view": ["NE", "E", "SE"], "see": 25,                                     # what can be seen from the house: which sides, how many miles
    "off": False, "off_from": "23:00", "off_to": "07:00",                     # every day the wall is dark between these
}
DARK = bytes(W * H * 2)
PAGE = os.path.join(os.path.dirname(__file__), "static", "index.html")
SOON = 4                        # so many neat planes on their way have a screen
SICK, DEAD = 30, 120            # seconds without a new look at the picture: when we say so, and when we give up


class Wall:
    def __init__(self):
        self.path = os.path.join(DATA, "settings.json")
        self.settings = json.loads(json.dumps(DEFAULTS))
        saved = self.load(self.path, {})
        self.settings["show"].update({k: bool(v) for k, v in (saved.get("show") or {}).items() if k in DEFAULTS["show"]})
        self.settings.update({k: v for k, v in saved.items() if k in DEFAULTS and k not in ("show", "kinds", "alerts")})
        self.settings["alerts"].update(alerts(saved.get("alerts")))
        self.settings["codes"] = codes(saved.get("codes"))
        self.settings["kinds"].update({k: bool(v) for k, v in (saved.get("kinds") or {}).items() if k in KINDS})
        if "radius" in saved and "near" not in saved:
            # from before there were filters, when a small radius was the only way to see less
            self.settings["radius"] = DEFAULTS["radius"]
        self.settings["order"] = order(self.settings["order"])
        with open(os.path.join(DATA, "config.json")) as f:
            self.cfg = json.load(f)
        self.state, self.logos = State(), Logos(os.path.join(DATA, "logos"))
        self.src = Sources(self.cfg, self.settings, self.state, Store(os.path.join(DATA, "wall.db")), self.logos, DATA)
        self.watchers = set()      # preview pages
        self.links = {}            # real walls, by their id
        self.frame = bytes(W * H * 2)
        self.rest, self.slides = self.frame, []      # for a wall that slides long lines by itself: the picture without them, and [(slide, when it began)]
        self.now = None            # the Screen that is on
        self.held = None           # the one that news pushed aside
        self.line = Line()
        self.queue = []            # samples asked for on the page
        self.last = None           # what was drawn: the scene, when it began, its data
        self.turned, self.style, self.changes = False, "cut", 0      # a new screen comes up, how, and how many did
        self.before = None         # the same of the screen before, which goes on moving until it is out of sight
        self.started, self.drawn = time.monotonic(), 0      # when a picture was last drawn without trouble

    @staticmethod
    def load(path, empty):
        try:
            with open(path) as f:
                return json.load(f)
        except (OSError, ValueError):
            return empty

    @staticmethod
    def save(path, value):
        with open(path + ".tmp", "w") as f:
            json.dump(value, f, indent=1)
        os.replace(path + ".tmp", path)

    # ---- what comes next ----

    def screens(self, key, stay=None):
        """What there is to show right now of one kind."""
        s, now, stay = self.state, time.time(), stay or self.settings["stay"]
        one = lambda id, data, seconds=stay: Screen(key, id, data, seconds)
        if key == QUIET:
            return [] if self.screens("overhead") or self.screens("coming") else [one("", self.weather())]
        if not self.settings["show"][key]:
            return []
        person = lambda p: f"{p['who']} {p['number']} {p['day']}"
        if key == "overhead":
            return [one(p["hex"], p) for p in s.planes if not p.get("coming")]
        if key == "coming":
            return [one(p["hex"], p) for p in sorted((p for p in s.planes if p.get("coming")), key=lambda p: p["nearest"]["at"])[:SOON]]
        if key == "tracked":
            soon = lambda p: p.get("part") is not None or p.get("status") or (p.get("departs") or p["sort"]) - now < 2 * 86400
            return [one(person(p), p) for p in s.people if soon(p)]
        if key == "airport":
            out = []
            for side in ("in", "out"):
                rows = s.airport.get(side)
                if rows:
                    # every page of the board has to come by, and long enough to read it
                    pages = 4 if side == "out" and any(r.get("gate") for r in rows) else 3
                    turns = pages * max(1, -(-stay // (8 * pages)))
                    every = max(3.5, stay / turns)
                    out.append(one(side, {"side": side, "every": every}, every * turns))
            return out
        return []

    def preview(self):
        """For the settings page: the planes that pass, each with whether it gets a turn, and those in range that don't. Those on their way into view have a screen of their own."""
        (on, hidden), show = self.src.preview(), self.settings["show"]
        soon, others = sorted((p for p in on if p.get("coming")), key=lambda p: p["nearest"]["at"]), [p for p in on if not p.get("coming")]
        up = soon[:SOON] * show["coming"] + others[:self.fit(len(others))[1]["overhead"]] * show["overhead"]
        for p in on:
            p["up"], p["off"] = any(p is x for x in up), not show["coming" if p.get("coming") else "overhead"]
        return on, hidden

    def fit(self, planes=None):
        """What goes into one round, so that it takes no longer than asked for: (seconds a screen stays, how many of each kind). `planes`: if there were so many.
        The planes fill what the other screens leave. When those leave nothing, everything gets shorter, and then only one of a kind."""
        want, whole = self.settings["stay"], self.settings["round"]
        planes = len(self.screens("overhead")) if planes is None else planes
        for one, least in ((False, 8), (True, 5)):
            most = {k: 1 if one else MOST for k in TURNS + [QUIET]}
            for stay in range(want, min(want, least) - 1, -1):
                left = whole - sum(s.seconds for k in TURNS + [QUIET] if k != "overhead" for s in self.screens(k, stay)[:most[k]])
                if left >= (stay if planes else 0):
                    return stay, {**most, "overhead": min(planes, int(left // stay))}
        return stay, {**most, "overhead": min(planes, 1)}

    def round(self):
        """How long it takes until everything had its turn, in seconds."""
        stay, most = self.fit()
        return round(sum(s.seconds for k in TURNS + [QUIET] for s in self.screens(k, stay)[:most[k]]))

    def valid(self, s):
        """Whether this screen still has something to say."""
        return any(x.same(s) for x in self.screens(s.key)) if s.key in TURNS + [QUIET] else False

    def news(self, now):
        """The next news to show, once what is too old or already up is gone."""
        on, over = self.now, {p["hex"] for p in self.state.planes}

        def good(a):
            scene, d, _, at = a
            if now - at > STALE:
                return False
            if scene == "favorite":
                return d["hex"] in over
            if scene == "coming":
                return any(p["hex"] == d["hex"] and p.get("coming") for p in self.state.planes)
            return scene != "new_plane" or d["hex"] in over and not (on and on.key in ("overhead", "new_plane", "favorite") and on.id == d["hex"])
        self.state.alerts[:] = [a for a in self.state.alerts if good(a)]
        return self.state.alerts[0] if self.state.alerts else None

    def pick(self, now):
        if self.queue:
            scene, d = self.queue.pop(0)
            return Screen(scene, "", d, 9, "sample")
        if self.off():
            return Screen("home", "", self.weather(), 10)       # for the page only. Nobody is asked anything now, so there is nothing else to tell
        news = self.news(now)
        if news:
            scene, d, seconds, _ = self.state.alerts.pop(0)
            id = d.get("hex") or d.get("id") or ""
            if scene in ("new_plane", "coming", "favorite", "rare"):
                self.line.shown("coming" if scene == "coming" else "overhead", id)
            return Screen(scene, id, d, seconds, "news", d.get("been", 0))
        held, self.held = self.held, None
        if held and self.valid(held):
            return held
        stay, most = self.fit()
        return self.line.next(self.settings["order"] + [QUIET], lambda k: self.screens(k, stay)[:most[k]] if k == "overhead" else self.screens(k, stay), most) or Screen("blank", seconds=3)

    def aside(self, s, now):
        """Something more urgent comes in. Keep what was on for afterwards, with the time it had left."""
        rest = replace(s, seconds=max(4, s.until - now), began=now - s.began)
        if s.kind == "live" and s.key != "blank":
            self.held = rest
        elif s.kind == "news":
            self.state.alerts.append((s.key, {**s.data, "been": rest.began}, rest.seconds, now))      # it goes on from there, and doesn't flash again

    def settled(self):
        """The settings changed: what is on may have been switched off, or stay shorter now."""
        s = self.now
        if s and s.kind == "live":
            s.until = min(s.until, time.time() + self.settings["stay"]) if self.valid(s) else 0

    def weather(self):
        """The last weather we heard, as long as it still says something about now."""
        w = self.state.weather
        return w if time.time() - w.get("at", 0) < 3 * 3600 else {}

    def fresh(self, s):
        """While a screen is up, keep its numbers live."""
        if s.key in ("overhead", "new_plane", "coming", "favorite"):
            return next((p for p in self.state.planes if p["hex"] == s.id), s.data)
        if s.key == "rare":         # with why it came up, and as the emergency that it was or wasn't
            return {**s.data, **next((p for p in self.state.planes if p["hex"] == s.id), {}), "squawk": s.data.get("squawk")}
        if s.key == "airport":
            return {**s.data, "code": self.src.airport.here["code"], "rows": self.state.airport.get(s.id, [])}
        if s.kind == "live" and s.key != "blank":
            return next((x.data for x in self.screens(s.key) if x.id == s.id), s.data)
        return s.data

    async def run(self):
        while True:
            t0 = time.monotonic()
            try:
                await self.step()
                self.drawn = time.monotonic()
            except Exception as e:
                print("drawing failed:", self.now and self.now.key, type(e).__name__, e, flush=True)
                self.now = None
                await asyncio.sleep(1)
            await asyncio.sleep(max(0.01, 1 / (FPS * 2 if self.before else FPS) - (time.monotonic() - t0)))

    def still(self):
        """Seconds since a picture was last drawn."""
        return time.monotonic() - (self.drawn or self.started)

    def well(self):
        return bool(self.drawn) and self.still() < SICK

    def canvas(self, key, began, data):
        c = Canvas()
        if "heard" in data and data.get("hex"):
            data = {**data, "heard": self.src.hears(data["hex"])}      # what is up changes the moment the signal does
        scenes.draw(key, c, time.time() - began, {**renamed(data, self.settings["codes"]), "arrives": self.settings["alerts"].get(key)}, self.logos)
        return c

    def draw(self, *this):
        return self.canvas(*this).img

    async def step(self):
        now, on = time.time(), self.now
        if on and on.kind == "live" and on.key == QUIET and not self.off() and not self.valid(on):
            on.until = now          # there is a plane: the clock makes way at once
        news = self.news(now)
        jump = on and now < on.until and (on.kind == "live" and (news or self.queue) or news and news[0] == "favorite" and on.key != "favorite")
        if not on or now >= on.until or jump:
            if jump:
                self.aside(on, now)
            nxt = self.pick(now)
            if on and on.kind == nxt.kind == "live" and nxt.same(on):
                on.until = now + nxt.seconds      # there is nothing else: it just stays
            else:
                nxt.came = time.time()
                nxt.began, nxt.until = nxt.came - nxt.began, nxt.came + nxt.seconds
                self.before, self.now = self.last, nxt
                self.style = {"push": "push", "calm": self.settings["change"], None: self.settings["change"]}.get(self.settings["alerts"].get(nxt.key), "cut")
                self.turned = bool(self.before) and self.style != "cut"
            await self.tell()
        s = self.now
        t = time.time() - s.came
        this = (s.key, s.began, s.data if s.kind == "sample" else self.fresh(s))
        c = self.canvas(*this)
        img = c.img
        self.last = this
        lines, rest = c.slides()
        rest, slides = rgb565(rest), [(l, now - t) for l, t in lines]
        if self.before and t < change.SECONDS[self.style]:
            img = change.blend(self.style, self.draw(*self.before), img, t / change.SECONDS[self.style])
        else:
            self.before = None
        raw = rgb565(img)
        if self.turned:
            self.turned, self.changes = False, self.changes + 1
        if raw != self.frame:
            self.frame, self.rest, self.slides = raw, rest, slides
            await self.send(raw)
        elif rest != self.rest or not alike(slides, self.slides):
            self.rest, self.slides = rest, slides
            self.wake()

    def newest(self):
        """The firmware walls should have: {"version", "sha256", "size", "file"}, or nothing. What was published by hand goes before what came with the image."""
        for folder in (DATA, os.path.dirname(os.path.abspath(__file__))):
            d, file = self.load(os.path.join(folder, "firmware", "latest.json"), None), os.path.join(folder, "firmware", "wall.bin")
            if d and os.path.exists(file):
                return {**d, "file": file}

    def wake(self):
        for link in self.links.values():
            link["wake"].set()

    async def send(self, raw):
        self.wake()
        for ws in list(self.watchers):
            if ws.closed or ws._writer.transport is None or ws._writer.transport.get_write_buffer_size() > 400_000:
                continue    # a slow phone skips frames instead of holding up the rest
            try:
                await ws.send_bytes(raw)
            except (ConnectionError, RuntimeError):
                self.watchers.discard(ws)

    def off(self):
        return is_off(self.settings)

    def light(self):
        if self.off():
            return 0
        return self.settings["brightness"]

    def flighty(self):
        """What came from the Mac: when, whether the app is open there, and the flights. The file is written again every quarter of an hour."""
        d = self.load(os.path.join(DATA, "flighty.json"), None)
        if not isinstance(d, dict):
            return None
        today = str(datetime.date.today())
        flights = [{"who": f["who"], "flight": f["flight"], "date": f["date"], "way": f"{f['from']['code']} to {f['to']['code']}"} for f in d["flights"] if f["date"] >= today]
        return {"at": os.path.getmtime(os.path.join(DATA, "flighty.json")), "open": d["open"], "flights": flights}

    def on_the_way(self):
        """For the page: the neat planes that are about to come into view, soonest first."""
        return [{"what": p.get("type_name") or p["type"], "at": p["nearest"]["at"], "miles": round(p["nearest"]["miles"]), "way": scenes.compass_word(p["nearest"]["bearing"])}
                for p in sorted((p for p in self.state.planes if p.get("coming")), key=lambda p: p["nearest"]["at"])]

    def status(self):
        s = self.now or Screen("blank")
        return {"page": os.path.getmtime(PAGE), "scene": s.key, "kind": s.kind, "held": self.held and self.held.key, "round": self.round(), "light": self.light(), "off": self.off(), "health": self.state.health, "settings": self.settings,
                "flights": self.load(os.path.join(DATA, "flights.json"), []), "flighty": self.flighty(), "aeroapi": self.src.airport.asks, "used": self.src.airport.used(),
                "airport": {k: self.src.airport.here[k] for k in ("code", "name", "city")},
                "walls": [{k: l[k] for k in ("version", "signal", "since", "free", "low")} for l in self.links.values()],
                "live": {"overhead": sum(not p.get("coming") for p in self.state.planes), "fits": self.fit()[1]["overhead"], "heard": sum(self.src.hears(p["hex"]) is True for p in self.state.planes), "coming": self.on_the_way(), "tracked": len(self.state.people)},
                "seen": self.src.store.counts(), "people": [{k: p.get(k) for k in ("who", "number", "part", "lands", "status", "day")} for p in self.state.people]}

    async def tell(self):
        self.wake()
        text = json.dumps(self.status())
        for ws in list(self.watchers):
            try:
                await ws.send_str(text)
            except (ConnectionError, RuntimeError):
                self.watchers.discard(ws)


def codes(wanted):
    """What is right about these: which code to show for which airport."""
    pairs = {str(k).strip().upper(): str(v or "").strip().upper() for k, v in (wanted if isinstance(wanted, dict) else {}).items()}
    return {k: v for k, v in list(pairs.items())[:50] if re.fullmatch("[A-Z0-9]{3,4}", k) and re.fullmatch("[A-Z0-9]{2,3}", v) and k != v}      # four don't fit next to a logo


def renamed(data, wanted):
    """The same data with the airports under the codes to show. A copy: everything else goes by the real ones."""
    out = dict(data)
    for k in ("from", "to"):
        if isinstance(out.get(k), dict) and out[k].get("code") in wanted:
            out[k] = {**out[k], "code": wanted[out[k]["code"]]}
    if "rows" in out:           # the board of the airport itself
        out["code"] = wanted.get(out.get("code"), out.get("code"))
    return out


def alerts(wanted):
    """What is right about these: how each alert comes in."""
    return {k: v for k, v in (wanted if isinstance(wanted, dict) else {}).items() if k in change.ALERTS and v in change.ARRIVES}


def alike(a, b):
    """The same long lines, and going since the same moment, give or take what nobody sees."""
    return len(a) == len(b) and all(x[0] == y[0] and abs(x[1] - y[1]) < 0.2 for x, y in zip(a, b))


STARTS = {"0": "unknown", "1": "power on", "3": "restart", "4": "crash", "5": "stuck", "6": "stuck", "7": "stuck", "9": "POWER TOO LOW"}
wall = None
routes = web.RouteTableDef()


def ours(host, own=()):
    """Whether we go by this name. Any site can point its own name at our address and then read everything here through a visitor's browser.
    It can't do that with a plain address, a name without dots or the endings kept for home networks. Every other name has to be in config.json."""
    name = re.sub(r":\d+$", "", host.strip().lower()).rstrip(".")
    try:
        ipaddress.ip_address(name.strip("[]"))
        return True
    except ValueError:
        pass
    if not re.fullmatch(r"[a-z0-9_-]+(\.[a-z0-9_-]+)*", name):
        return False
    return "." not in name or name.endswith((".local", ".lan", ".home", ".internal", ".home.arpa")) or name in [str(o).lower() for o in own]


@web.middleware
async def guard(request, handler):
    """Changes must come from our own page, not from another site open in the same browser."""
    if not ours(request.host, wall.cfg.get("hosts") or ()):
        raise web.HTTPForbidden(text='The wall doesn\'t know itself by this name. If it is yours, add it to config.json, like "hosts": ["wall.example.com"], and restart.\n')
    if request.method not in ("GET", "HEAD") and request.headers.get("X-Wall") != "1":
        raise web.HTTPForbidden()
    r = await handler(request)
    if not isinstance(r, web.WebSocketResponse):
        r.headers.setdefault("Cache-Control", "no-cache")
    return r


@routes.get("/")
async def page(request):
    return web.FileResponse(PAGE)


@routes.get("/healthz")
async def healthz(request):
    if not wall.well():
        return web.Response(status=503, text=f"no picture for {int(wall.still())} s")
    return web.Response(text="ok")


@routes.get("/frame")
async def frame(request):
    """One picture, 128x64, RGB565 low byte first."""
    return web.Response(body=wall.frame, content_type="application/octet-stream", headers={"X-Light": str(wall.light())})


@routes.get("/wall")
async def wall_link(request):
    """The real wall listens here for as long as it is on. It gets every change the moment it is drawn."""
    q = request.query
    name = re.sub(r"\W", "", q.get("id", ""))[:12]
    if not name:
        raise web.HTTPBadRequest()
    number = lambda k: int(q[k]) if re.fullmatch(r"-?\d{1,9}", q.get(k, "")) else 0
    link = {"version": q.get("v", "")[:20], "signal": number("rssi"), "since": time.time(), "free": number("heap"), "low": 0, "wake": asyncio.Event()}
    able, gently, seen = q.get("slides") == "1", q.get("changes") == "1", wall.changes      # firmware before 0.3.0 gets every step of a long line as a picture, and before 0.4.0 every screen just appears
    starts = [STARTS.get(c, c) for c in re.sub(r"[^0-9a-f]", "", q.get("starts", ""))[:24]]
    print(f"wall {name} connected: version {link['version']}, signal {link['signal']}, {number('heap')} bytes free, starts since last time: {', '.join(starts) or 'none'}", flush=True)
    r = web.StreamResponse(headers={"Content-Type": "application/octet-stream"})
    await r.prepare(request)
    line = request.transport.get_extra_info("socket")
    line.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 32768)            # little in the pipe, so a slow wall skips pictures instead of lagging
    line.setsockopt(socket.IPPROTO_TCP, socket.TCP_USER_TIMEOUT, 20000)    # notice an unplugged wall
    request.transport.set_write_buffer_limits(0)
    old, wall.links[name] = wall.links.get(name), link
    if old:
        old["wake"].set()
    await wall.tell()
    has, light, offered, told, going = None, None, None, 0, []
    try:
        while wall.links.get(name) is link:
            link["wake"].clear()
            out = b""
            if wall.light() != light:
                light = wall.light()
                out += feed.light(light)
            if time.time() - told >= 5:
                told = time.time()
                out += feed.clock(told, time.localtime(told).tm_gmtoff)
                new = wall.newest()
                if new and new["version"] not in (link["version"], offered):
                    offered = new["version"]
                    out += feed.offer(new["version"], new["sha256"], new["size"])
            now = DARK if wall.off() else wall.frame       # the page goes on showing what would be up
            if able and not wall.off():
                now = wall.rest
            if wall.changes != seen:
                seen = wall.changes
                if gently and has not in (None, now) and not wall.off():
                    out += feed.change(wall.style)          # before anything of the new screen
            slides = wall.slides if able and not wall.off() else []
            if not alike(slides, going):
                out += feed.slides([(s, time.time() - began) for s, began in slides])
                going = slides
            out += feed.picture(has, now)
            has = now
            if out:
                await r.write(out)
            try:
                await asyncio.wait_for(link["wake"].wait(), 5)
            except asyncio.TimeoutError:
                pass
    except (ConnectionError, RuntimeError):
        pass
    finally:
        if wall.links.get(name) is link:
            del wall.links[name]
            await wall.tell()
        print(f"wall {name} left after {int(time.time() - link['since'])} s, last signal {link['signal']}, least memory {link['low'] or 'unknown'}", flush=True)
    return r


@routes.get("/alive")
async def alive(request):
    """Every few minutes the real wall says how it is doing. While it listens on /wall it can't say anything there."""
    link = wall.links.get(request.query.get("id", ""))
    if link:
        for k, name in (("signal", "rssi"), ("free", "heap"), ("low", "low")):
            if re.fullmatch(r"-?\d{1,9}", request.query.get(name, "")):
                link[k] = int(request.query[name])
    return web.Response(text="ok")


@routes.get("/firmware.bin")
async def firmware(request):
    new = wall.newest()
    if not new:
        raise web.HTTPNotFound()
    return web.FileResponse(new["file"])


@routes.get("/api/status")
async def status(request):
    return web.json_response(wall.status())


@routes.get("/api/planes")
async def around(request):
    """For the settings page: which planes in range get on the wall with the settings as they are now, and what keeps the others off."""
    on, hidden = wall.preview()
    tell = lambda p: {"name": p.get("number") or p["callsign"] or p["reg"], "type": p["type_name"], "miles": round(p["miles"]), "way": scenes.compass_word(p["bearing"]), "alt": p["alt"], "kind": p["kind"],
                      "far": p["miles"] > wall.settings["radius"], "soon": bool(p.get("coming")), "up": p.get("up", False), "off": p.get("off", False), "why": p["why"]}
    return web.json_response({"on": [tell(p) for p in on], "hidden": [tell(p) for p in hidden]})


@routes.get("/api/radar")
async def radar(request):
    """The last look at the sky, for a copy of this wall that is being worked on (`planes_from` in its config.json)."""
    r = web.json_response(wall.src.looks())
    r.enable_compression()
    return r


@routes.get("/ws")
async def ws(request):
    origin = request.headers.get("Origin")
    if origin and origin.split("://")[-1] != request.host:
        raise web.HTTPForbidden()
    s = web.WebSocketResponse(heartbeat=25, max_msg_size=1024)
    await s.prepare(request)
    await s.send_str(json.dumps(wall.status()))
    await s.send_bytes(wall.frame)
    wall.watchers.add(s)
    try:
        async for m in s:
            if m.type == WSMsgType.ERROR:
                break
    finally:
        wall.watchers.discard(s)
    return s


@routes.post("/api/show/{name}")
async def show(request):
    name = request.match_info["name"]
    shots = samples.make(name, wall.src.airport.here["code"])
    if not shots:
        raise web.HTTPNotFound()
    for _, d in shots:
        key = d.get("logo") or ""
        if key.startswith("airline:"):
            try:
                await wall.src.airline(key[8:])
            except Exception:
                pass
    wall.queue = shots
    if wall.now and wall.now.kind == "sample":
        wall.now.until = 0
    return web.json_response({"ok": True})


@routes.post("/api/settings")
async def settings(request):
    b, s = await request.json(), wall.settings
    for k, v in (b.get("show") or {}).items():
        if k in DEFAULTS["show"]:
            s["show"][k] = bool(v)
    for k, low, high in (("radius", 10, 200), ("near", 2, 200), ("lowest", 0, 45000), ("highest", 0, 45000), ("round", 60, 180), ("see", 2, 60), ("ahead", 2, 30), ("brightness", 5, 100), ("stay", 5, 60)):
        if k in b:
            s[k] = max(low, min(high, int(b[k])))
    if "order" in b:
        s["order"] = order(b["order"])
    if "off" in b:
        s["off"] = bool(b["off"])
    for k in ("off_from", "off_to"):
        if re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(b.get(k))):
            s[k] = b[k]
    for k, known in (("neat", NEAT), ("view", WAYS)):
        if isinstance(b.get(k), list):
            s[k] = [x for x in known if x in b[k]]
    if isinstance(b.get("neat_more"), str):
        s["neat_more"] = list(dict.fromkeys(re.findall(r"[A-Z0-9]{2,4}", b["neat_more"].upper())))[:30]
    if isinstance(b.get("favorites"), str):
        s["favorites"] = names(b["favorites"])
    if b.get("change") in change.STYLES:
        s["change"] = b["change"]
        if wall.now and wall.now.kind == "live":
            wall.now.until = 0          # so one sees it right away
    if b.get("first") in ("interesting", "newest"):
        s["first"] = b["first"]
    s["alerts"].update(alerts(b.get("alerts")))
    if isinstance(b.get("codes"), dict):
        s["codes"] = codes(b["codes"])
    if isinstance(b.get("kinds"), dict):
        s["kinds"].update({k: bool(v) for k, v in b["kinds"].items() if k in KINDS})
    for k in ("only_seen",):
        if k in b:
            s[k] = bool(b[k])
    if "airport" in b:
        a = airport.find(b["airport"])
        if not a:
            return web.json_response({"error": "No airport with that code. Use the three letters, like BOS or LHR."}, status=400)
        s["airport"] = a["code"]
        wall.state.airport = {}
    wall.save(wall.path, s)
    wall.settled()
    if "airport" in b:
        await wall.src.again("radar", "timetable")
    await wall.tell()
    return web.json_response(wall.status())


@routes.get("/api/airports")
async def airports(request):
    return web.json_response(airport.search(request.query.get("q", "")[:40]))


@routes.post("/api/aeroapi")
async def aeroapi(request):
    """The key for the airport's timetable. It goes in here and never comes out again."""
    wrong = await wall.src.airport.connect((await request.json()).get("key"))
    if wrong:
        return web.json_response({"error": wrong}, status=400)
    await wall.src.again("timetable")
    await wall.tell()
    return web.json_response(wall.status())


@routes.post("/api/flights")
async def add_flight(request):
    b, path = await request.json(), os.path.join(DATA, "flights.json")
    who, number = str(b.get("who") or "").strip()[:24], re.sub(r"[\s-]", "", str(b.get("flight") or "").upper())
    if not who:
        return web.json_response({"error": "Who is flying?"}, status=400)
    if not re.fullmatch(r"([A-Z]{2,3}|[A-Z]\d|\d[A-Z])\d{1,4}[A-Z]?", number):
        return web.json_response({"error": "That doesn't look like a flight number. Try something like DL225."}, status=400)
    try:
        day = datetime.date.fromisoformat(str(b.get("date")))
    except ValueError:
        return web.json_response({"error": "Pick the day it leaves."}, status=400)
    try:
        r = await wall.src.route(number)
    except Exception:
        return web.json_response({"error": "The route service didn't answer. Try again in a minute."}, status=502)
    if not r:
        return web.json_response({"error": f"No route found for {number}."}, status=404)
    flights = [f for f in wall.load(path, []) if f.get("date", "") >= str(datetime.date.today() - datetime.timedelta(days=7))]
    flights.append({"id": f"{int(time.time() * 1000):x}", "who": who, "flight": number, "date": str(day), "way": f"{r['from']['code']} to {r['to']['code']}"})
    wall.save(path, flights[-40:])
    await wall.src.people()
    await wall.tell()
    return web.json_response(wall.status())


@routes.delete("/api/flights/{id}")
async def drop_flight(request):
    path = os.path.join(DATA, "flights.json")
    wall.save(path, [f for f in wall.load(path, []) if f.get("id") != request.match_info["id"]])
    await wall.src.people()
    await wall.tell()
    return web.json_response(wall.status())


def watch(wall, done):
    """Runs beside everything else. When no picture comes any more, stop for good: Docker starts us again."""
    while not done.wait(5):
        if wall.still() > DEAD:
            print(f"no picture for {DEAD} seconds, starting over", flush=True)
            os._exit(1)


async def life(app):
    global wall
    wall = Wall()
    jobs, done = await wall.src.start() + [asyncio.create_task(wall.run())], threading.Event()
    threading.Thread(target=watch, args=(wall, done), daemon=True).start()
    yield
    done.set()
    for j in jobs:
        j.cancel()
    await wall.src.http.close()


def main():
    app = web.Application(middlewares=[guard], client_max_size=64 * 1024)
    app.add_routes(routes)
    app.cleanup_ctx.append(life)
    web.run_app(app, port=8770, access_log=None)


if __name__ == "__main__":
    main()
