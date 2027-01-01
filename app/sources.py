"""Where the wall gets its news. Each source runs on its own clock and leaves its last answer in
`State`; if one is down, the others go on and the page says which one it is."""
import asyncio
import datetime
import json
import os
import random
import re
import sqlite3
import time
from email.utils import parsedate_to_datetime

import aiohttp

from . import planes, watch
from .airport import Airport
from .geo import bearing, flown, miles, on_the_way
from .logos import AIRLINES
from .times import is_off

ADSB = "https://opendata.adsb.fi/api"   # one request a second, personal use, wants to be named (the page does). adsb.lol allows only 500 a day
ROUTES = "https://api.adsbdb.com/v0"
LEGS = "https://vrs-standing-data.adsb.lol/routes"
REACH = 250                                # nautical miles: the most the public radar gives in one look
WIDE = 60                                  # seconds between two looks at the whole radius
KEEP = 180                                 # seconds we go on with the last look when there is no newer one: where the planes should be by now
SILENCE = 10                               # seconds without a signal: our own receiver lost the plane. Shorter gaps are normal, also for planes it hears well
BARS = (-20, -15, -10)                     # dB: how strong a signal is for two, three and four bars. Noise is at about -26
LISTEN = 2                                 # seconds between two looks at it
HEARD = 60                                 # seconds after its last signal that a plane from our own receiver still counts, for what it is worth to us and where it is
LOOKUPS = 8                                # new flights we ask the route of at one look; the others are asked at the next


class Waiting(Exception):
    """The radar said no a moment ago. Nobody asks it anything until it has had its rest."""


class Stopped(Exception):
    """Our own receiver answers, but with the same old list as the last time."""


class State:
    def __init__(self):
        self.planes = []        # those that pass the filters, whoever goes first in front
        self.around = []        # all that fly, as far as we looked, whatever the settings say
        self.people = []        # followed flights
        self.airport = {}       # its board: "in" and "out"
        self.weather = {}
        self.health = {}        # source -> {ok, at, note}
        self.alerts = []        # news: (scene, data, seconds, at), newest last

    def alert(self, scene, data, seconds=10):
        """News, to be shown right away. A favorite comes first; of planes one at a time is enough."""
        if scene == "new_plane" and any(a[0] == scene for a in self.alerts):
            return
        self.alerts.insert(sum(a[0] == "favorite" for a in self.alerts) if scene == "favorite" else len(self.alerts), (scene, data, seconds, time.time()))


class Store:
    """Routes we already looked up, and a log of every plane that came over."""

    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.executescript("""
            create table if not exists routes(callsign text primary key, at real, body text);
            create table if not exists seen(hex text, day text, first real, last real, callsign text, reg text, type text, miles real, primary key(hex, day));
            create index if not exists seen_type on seen(type);""")

    def route(self, callsign):
        """(known, route or None)"""
        row = self.db.execute("select at, body from routes where callsign=?", (callsign,)).fetchone()
        if not row or time.time() - row[0] > (3 * 86400 if row[1] else 21600):
            return False, None
        return True, json.loads(row[1]) if row[1] else None

    def keep_route(self, callsign, route):
        self.db.execute("replace into routes values(?,?,?)", (callsign, time.time(), json.dumps(route) if route else None))
        self.db.commit()

    def saw(self, p):
        """Log it. True when this type of plane never came over before (once the log is a month old)."""
        now, day = time.time(), datetime.date.today().isoformat()
        first = self.db.execute("select min(first) from seen").fetchone()[0]
        new_type = bool(p["type"]) and not self.db.execute("select 1 from seen where type=? limit 1", (p["type"],)).fetchone()
        self.db.execute("""insert into seen values(?,?,?,?,?,?,?,?) on conflict(hex, day) do update set last=excluded.last,
                           callsign=coalesce(excluded.callsign, callsign), miles=min(miles, excluded.miles)""",
                        (p["hex"], day, now, now, p.get("callsign"), p.get("reg"), p["type"], p["miles"]))
        self.db.commit()
        return new_type and first is not None and now - first > 30 * 86400

    def counts(self):
        day = datetime.date.today().isoformat()
        return {"today": self.db.execute("select count(*) from seen where day=?", (day,)).fetchone()[0],
                "ever": self.db.execute("select count(distinct hex) from seen").fetchone()[0],
                "types": self.db.execute("select count(distinct type) from seen where type is not null").fetchone()[0]}


def airport(a):
    return {"code": a.get("iata_code") or a.get("icao_code"), "city": a.get("municipality") or a.get("name"), "lat": a["latitude"], "lon": a["longitude"]}


DIRECT = ("adsb_icao", "adsb_icao_nt", "mode_s", "mlat")     # what our antenna picked up from the plane itself. Not what ground stations or others pass on (tisb, adsr, adsc...)
NUMBER, TEXT = (int, float), (str,)
FIELDS = {"lat": NUMBER, "lon": NUMBER, "alt_baro": NUMBER, "gs": NUMBER, "track": NUMBER, "true_heading": NUMBER, "baro_rate": NUMBER, "geom_rate": NUMBER, "seen_pos": NUMBER, "rssi": NUMBER, "dbFlags": (int,),
          "flight": TEXT, "r": TEXT, "t": TEXT, "desc": TEXT, "ownOp": TEXT, "category": TEXT, "squawk": TEXT}


def heard(a):
    """A plane from our own receiver with only what we use of it and only what makes sense, or None when it isn't hearing the plane itself."""
    ok = lambda v, kinds: isinstance(v, kinds) and not isinstance(v, bool) and (isinstance(v, str) or abs(v) < 1e6)      # no NaN, and nothing the sums choke on
    if not isinstance(a, dict) or a.get("type") not in DIRECT or not re.fullmatch(r"[0-9a-f]{6}", str(a.get("hex"))) or not ok(a.get("seen"), NUMBER) or a["seen"] > HEARD:
        return None
    out = {"hex": str(a["hex"]), "seen": a["seen"], **{k: a[k] for k, kinds in FIELDS.items() if ok(a.get(k), kinds)}}
    if a.get("alt_baro") == "ground":
        out["alt_baro"] = "ground"
    if not (abs(out.get("lat", 99)) <= 90 and abs(out.get("lon", 999)) <= 180):
        out.pop("lat", None), out.pop("lon", None)
    return out


def placed(a):
    """Whether we know where it is."""
    return a.get("lat") is not None and a.get("seen_pos", 0) <= 40


class Sources:
    def __init__(self, cfg, settings, state, store, logos, data):
        self.cfg, self.settings, self.state, self.store, self.logos, self.data = cfg, settings, state, store, logos, data
        self.told = {}           # what we already made an alert for
        self.over = None         # planes over the house at the last look
        self.wide = (0, [])      # the last look at the whole radius: when, and what was there
        self.asked_wide = 0
        self.near = (0, [])      # the last look of any kind: when, and what was there
        self.reach = (0, 0)      # how far those two looks went
        self.receiver = os.environ.get("WALL_RECEIVER", "").strip().rstrip("/")      # the address of our own tar1090, if there is one
        self.own = (0, [])       # what it heard at the last look: when, and which planes
        self.own_clock = None    # what time it was there
        self.signal = {}         # hex -> when it last heard that plane, how strong that was on average, and the bars for it
        self.placed = {}         # hex -> since when it knows where that plane is
        self.since = {}          # hex -> when it passed the filters first, and last
        self.friends, self.flights = set(), {}      # the planes people we know are on, and what the flight numbers among the favorites call themselves
        self.unsure = {}         # flights we could not look up -> when to try again
        self.expected = {}       # neat planes that will come into view: hex -> (how many looks in a row, when)
        self.radar_line, self.radar_last = asyncio.Lock(), 0
        self.radar_no, self.radar_rest, self.radar_said = 0, 0, ""      # how many times in a row it said no, until when we leave it alone, and what it said
        self.airport = Airport(self)
        state.weather = self.read("weather.json", {})

    def read(self, name, empty):
        try:
            with open(os.path.join(self.data, name)) as f:
                return json.load(f)
        except (OSError, ValueError):
            return empty

    async def start(self):
        self.http = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15), headers={"User-Agent": "led-wall/1.0"})
        self.jobs = [("planes", self.sky, 12), ("weather", self.sky_report, 300), ("people", self.people, 45),
                     ("radar", self.airport.radar, 15), ("timetable", self.airport.timetable, 60)]
        if self.receiver:
            self.jobs.append(("receiver", self.listen, LISTEN))
        return [asyncio.create_task(self.keep_doing(*j)) for j in self.jobs]

    async def again(self, *names):
        """Don't wait for their turn."""
        for name, job, _ in self.jobs:
            if name in names:
                await self.do(name, job)

    def off(self, name):
        """The app this job asks isn't set up."""
        return name == "weather" and not self.cfg.get("ha") or name == "receiver" and not self.receiver

    async def do(self, name, job):
        """Whether it went well."""
        if self.off(name):
            self.state.health[name] = {"ok": True, "off": True, "note": "not set up", "at": time.time()}
            return True
        try:
            self.state.health[name] = {"ok": True, "note": await job() or "", "at": time.time()}
            return True
        except Exception as e:
            # the kind of error only: messages can hold addresses with keys in them
            self.state.health[name] = {"ok": False, "at": time.time(), "note": self.trouble(e)}
            return False

    def trouble(self, e):
        said = f"HTTP {e.status}" if isinstance(e, aiohttp.ClientResponseError) else self.radar_said if isinstance(e, Waiting) else type(e).__name__
        rest = self.radar_rest - time.monotonic()
        return f"{said}, asking again in {rest:.0f} s" if isinstance(e, Waiting) and rest > 0 else said

    async def keep_doing(self, name, job, every):
        failed = 0
        while True:
            if is_off(self.settings):
                self.rest()
                failed = 0
                await asyncio.sleep(2)
                continue
            if await self.do(name, job):
                failed = 0
            else:
                failed += 1
            # the planes move on also while the radar has its rest: radar() sees to it that it isn't asked. And never in step
            # with another wall behind the same address, or both ask in the same second, time after time
            # Our own receiver is nobody else's, and its signal is only worth something when it is from now: never long between two looks
            await asyncio.sleep(every + 2 * random.random() if name == "planes" else min(5, every * (1 + failed)) if name == "receiver" else self.pause(every, failed))

    def rest(self):
        """The wall is off: nobody is asked anything. Afterwards it is like after a start: what is old by then is gone, and
        what is there already isn't news."""
        self.state.planes, self.state.around = [], []
        self.wide, self.near, self.asked_wide, self.expected, self.since = (0, []), (0, []), 0, {}, {}
        self.over = None
        self.own, self.placed, self.signal = (0, []), {}, {}
        self.airport.craft = {}

    @staticmethod
    def pause(every, failed):
        """Try again soon after a hiccup. After a few failures in a row, ask less and less often: up to every 10 minutes."""
        return (min(every, 20) if failed else every) if failed < 3 else max(every, min(600, every * 2 ** min(failed - 2, 9)))

    async def get(self, url, **kw):
        async with self.http.get(url, **kw) as r:
            r.raise_for_status()
            return await r.json(content_type=None)

    async def radar(self, path):
        """The public radar answers one question a second for everybody behind one address: ours queue up. When it says no
        we leave it alone, longer every time and at least as long as it asks for: a refused question counts too."""
        if self.cfg.get("planes_from"):
            what = path.split("/")[-1]      # a plane somebody follows: only when it is in what the other wall sees
            return {"ac": [a for a in self.near[1] + self.wide[1] if what in ((a.get("flight") or "").strip(), a.get("r"))][:1]}
        async with self.radar_line:
            if time.monotonic() < self.radar_rest:
                raise Waiting
            await asyncio.sleep(max(0, self.radar_last + 1.3 - time.monotonic()))
            try:
                answer = await self.get(f"{ADSB}/{path}")
                self.radar_no = 0
                return answer
            except Exception as e:
                if getattr(e, "status", None) not in (400, 404):      # those are about this one question
                    self.radar_no, self.radar_said = self.radar_no + 1, self.trouble(e)
                    self.radar_rest = time.monotonic() + max(self.retry_after(e), min(600, 10 * 2 ** min(self.radar_no - 1, 9))) + 5 * random.random()
                raise
            finally:
                self.radar_last = time.monotonic()

    @staticmethod
    def retry_after(e):
        """How many seconds a service wants to be left alone: it says a number or a date. An hour at most."""
        said = (getattr(e, "headers", None) or {}).get("Retry-After") or ""
        try:
            wait = int(said) if said.isdigit() else parsedate_to_datetime(said).timestamp() - time.time()
        except (TypeError, ValueError):
            return 0
        return max(0, min(3600, wait))

    def looks(self):
        """What we saw last, for a wall that is being worked on: it uses this instead of asking the radar as well."""
        return {"at": self.near[0], "ac": self.near[1], "wide": self.wide, "reach": self.reach}

    async def borrow(self):
        x = await self.get(self.cfg["planes_from"].rstrip("/") + "/api/radar")
        self.near, self.wide, self.reach = (x["at"], x["ac"]), tuple(x["wide"]), tuple(x["reach"])

    async def logo(self, key, url, **kw):
        """Fetch a logo once. Gives back its key when there is one."""
        known = self.logos.has(key)
        if known is None:
            async with self.http.get(url, **kw) as r:
                if r.status == 200:
                    self.logos.keep(key, await r.read())
                elif r.status in (403, 404):
                    self.logos.keep(key, None)
                else:
                    return None
            known = self.logos.has(key)
        return key if known else None

    async def airline(self, icao):
        return await self.logo(f"airline:{icao}", AIRLINES.format(icao)) if re.fullmatch(r"[A-Z]{3}", icao or "") else None

    # ---- planes ----

    async def route(self, callsign):
        known, route = self.store.route(callsign)
        if known:
            return route
        async with self.http.get(f"{ROUTES}/callsign/{callsign}") as r:
            f = None
            if r.status != 404:
                r.raise_for_status()
                f = (await r.json(content_type=None))["response"]["flightroute"]
        icao, legs = (f or {}).get("callsign_icao") or callsign, []
        if re.fullmatch(r"[A-Z]{3}\d[A-Z0-9]*", icao):
            async with self.http.get(f"{LEGS}/{icao[:2]}/{icao}.json") as r:
                if r.status == 200:
                    stops = [{"code": a.get("iata") or a.get("icao"), "city": a.get("location") or a.get("name"), "lat": a["lat"], "lon": a["lon"]} for a in (await r.json(content_type=None)).get("_airports") or []]
                    legs = [[a, b] for a, b in zip(stops, stops[1:])]
        if f:
            own = [airport(f["origin"]), airport(f["destination"])]
            if [x["code"] for x in own] not in [[a["code"], b["code"]] for a, b in legs]:
                legs.append(own)
        if not legs:
            self.store.keep_route(callsign, None)
            return None
        al = (f or {}).get("airline") or {}
        route = {"number": (f or {}).get("callsign_iata"), "callsign": icao, "airline": al.get("name"), "icao": al.get("icao") or icao[:3], "from": legs[0][0], "to": legs[0][1], "legs": legs}
        self.store.keep_route(callsign, route)
        return route

    @staticmethod
    def leg(route, lat, lon, alt=None, track=None, climb=0):
        """The part of the route this plane can be on, or None: route lists are often out of date.
        A low airliner is landing or taking off, so one end of its leg has to be close by.
        There and back again (MSP-DSM-MSP) is the same line twice: how it climbs near an airport, or else where it heads, tells which."""
        can = []
        for a, b in route.get("legs") or [[route["from"], route["to"]]]:
            if not on_the_way(a, b, lat, lon):
                continue
            if alt is not None and alt < 9000 and min(miles(x["lat"], x["lon"], lat, lon) for x in (a, b)) > 45:
                continue
            can.append((a, b))
        if not can:
            return None

        def wrong(ab):
            near = [miles(x["lat"], x["lon"], lat, lon) < 45 for x in ab]
            if abs(climb or 0) > 500 and near[0] != near[1]:
                return 0 if near[0] == (climb > 0) else 360
            return 0 if track is None else abs((bearing(lat, lon, ab[1]["lat"], ab[1]["lon"]) - track + 180) % 360 - 180)
        a, b = min(can, key=wrong)
        return {**route, "from": a, "to": b}

    async def listen(self):
        """What our own receiver hears right now: tar1090 has it in the same words as the public radar."""
        x = await self.get(f"{self.receiver}/data/aircraft.json", timeout=aiohttp.ClientTimeout(total=5))
        now = time.time()
        if self.own_clock is not None and 0 <= self.own_clock - x["now"] < SILENCE:
            if abs(now - self.own[0]) > SILENCE:
                raise Stopped       # the page is there, but nothing listens to the antenna any more
            return f"hears {len(self.own[1])} planes"      # we were too soon, it writes a new list every second or so, or this answer was overtaken by a newer one
        planes_ = [a for a in map(heard, x["aircraft"]) if a]
        self.signal = {**{h: x for h, x in self.signal.items() if -SILENCE < now - x[0] < 600}, **{a["hex"]: self.strength(a, now) for a in planes_}}
        self.own_clock, self.own = x["now"], (now, planes_)
        return f"hears {len(planes_)} planes"

    def strength(self, a, now):
        """What to remember of this signal. It jumps about by a few dB, so we go by the average, and a bar comes or goes only when that is clearly past the line."""
        before, at, db = self.signal.get(a["hex"]), now - max(0, a["seen"]), a.get("rssi")
        if db is None or db < -49:
            return at, None, 4      # not every receiver says how strong, and then we only know that it hears the plane
        bars, was = lambda db: 1 + sum(db >= line for line in BARS), 0
        if before and before[1] is not None and now - before[0] <= SILENCE + LISTEN:
            db, was = before[1] + 0.3 * (db - before[1]), before[2]
        return at, db, max(bars(db - 1), min(was, bars(db + 1))) if was else bars(db)

    def bars(self, hex):
        """How well our own receiver hears this plane right now, 1 to 4. 0 when it lost it, None when it never had it, or when the receiver itself is silent and nobody knows. That one may miss a look or two."""
        looked, x = self.own[0], self.signal.get(hex)
        return None if x is None or abs(time.time() - looked) > SILENCE + 5 else x[2] if abs(looked - x[0]) <= SILENCE else 0

    async def sky(self):
        # We ask for everything around the airport and pick what is over the house here,
        # so the public service never hears where the house is.
        ap, home, set_ = self.airport.near, (self.cfg["lat"], self.cfg["lon"]), self.settings
        off = miles(ap["lat"], ap["lon"], *home)
        circle = lambda reach: min(250, int(off + reach) // 5 * 5 + 10)
        close, far = circle(min(set_["see"], set_["radius"])), REACH if self.receiver else circle(set_["radius"])      # our own receiver hears far, and we want to know who else does
        if self.airport.here["code"] == ap["code"]:
            close = max(close, 35)
        ask = lambda dist: self.radar(f"v3/lat/{ap['lat']}/lon/{ap['lon']}/dist/{dist}")
        now, trouble = time.time(), None
        listening = asyncio.create_task(self.do("receiver", self.listen))      # at the same time, and when it fails the rest goes on
        try:
            if self.cfg.get("planes_from"):
                await self.borrow()
                close, far = self.reach
            elif far > close and now - self.asked_wide > WIDE:
                # the wide look is a big answer, and planes far away can wait a minute. When it fails, the close look still gets its turn
                self.asked_wide = now
                self.near = self.wide = (now, (await ask(far)).get("ac") or [])
            else:
                self.near = (now, (await ask(close)).get("ac") or [])
            self.reach = (close, far)
        except Exception as e:
            trouble = e
        await listening
        # only here, not at every look at the receiver: a plane that shows up just before the public radar answers isn't ours alone yet
        self.placed = {a["hex"]: self.placed.get(a["hex"], now) for a in self.own[1] if placed(a)}
        since = max(0, now - self.own[0])
        own = {a["hex"]: self.later(a, since) for a in self.own[1]} if since <= HEARD else {}
        old = max(0, now - self.near[0])
        found = self.near[1]
        if old > KEEP:
            trouble, found = trouble or TimeoutError(), []      # old positions are worse than none
            if not any(map(placed, own.values())):
                self.state.planes, self.state.around = [], []
                raise trouble
        if self.airport.here["code"] == ap["code"] and not trouble:
            self.airport.watch(found, self.near[0])
        if old > 1:
            # where they should be by now, without those that were about to land
            low = lambda a: isinstance(a.get("alt_baro"), (int, float)) and a["alt_baro"] < 4000 and (a.get("baro_rate") or a.get("geom_rate") or 0) < -200
            found = [self.later(a, old) for a in found if not (trouble and low(a))]
        here = {a["hex"] for a in found}
        aged = now - self.wide[0]
        if 0 < aged < 3 * WIDE and far > close:
            # not those that should be in the close look by now: they landed, or nobody hears them any more
            edge = close * 1.15 - 3
            found = found + [a for a in (self.later(a, aged) for a in self.wide[1] if a["hex"] not in here) if a.get("lat") is not None and miles(ap["lat"], ap["lon"], a["lat"], a["lon"]) > edge]
        # What only our own receiver has. It is only that when the public radar was asked about that place since and didn't know
        # the plane: one that just showed up gets there a moment later
        known, asked = {a["hex"] for a in self.near[1] + self.wide[1] if placed(a)}, (self.wide if far > close else self.near)[0]
        only = {h for h, a in own.items() if placed(a) and h not in known and self.placed.get(h, now) < asked and miles(ap["lat"], ap["lon"], a["lat"], a["lon"]) < far * 1.15}
        # where both have a plane, the public radar's last answer counts. What we only reckon from an older one gives way to what we hear, also when that is: it landed
        told = set() if trouble else {a["hex"] for a in self.near[1]}
        better = {h for h, a in own.items() if h not in told and (placed(a) or a.get("alt_baro") == "ground")}
        found = [a for a in found if placed(a) and a["hex"] not in better]
        there = {a["hex"] for a in found}
        found += [a for h, a in own.items() if h not in there and placed(a)]
        out, around, self.friends, self.flights = [], [], {x for f in self.state.people for x in (f.get("callsign"), f.get("reg")) if x}, await self.wished()
        for a in found:
            alt = a.get("alt_baro")
            if alt == "ground" or alt is None or a.get("t") in ("TWR", "GND"):
                continue
            callsign = planes.callsign(a.get("flight"))
            p = {"hex": a["hex"], "callsign": callsign, "reg": a.get("r"), "type": a.get("t"), "category": a.get("category"), "type_name": planes.name(a.get("t"), a.get("desc")),
                 "alt": round(max(0, alt) / 100) * 100, "speed": round((a.get("gs") or 0) * 1.15078), "climb": a.get("baro_rate") or a.get("geom_rate") or 0, "track": self.heading(a),
                 "miles": miles(*home, a["lat"], a["lon"]), "bearing": bearing(*home, a["lat"], a["lon"]), "squawk": a.get("squawk"), "military": bool((a.get("dbFlags") or 0) & 1), "owner": a.get("ownOp"),
                 "lat": a["lat"], "lon": a["lon"], "kind": watch.kind(a),
                 "heard": a["hex"] in own}
            p["ours"] = p["hex"] in only or p["heard"] and p["military"]      # what makes it worth having a receiver: from any distance
            around.append(p)
            if not watch.judge(p, set_, self.friends, self.flights):
                self.since[p["hex"]] = (self.since.get(p["hex"], (now,))[0], now)
                out.append(p)
        self.since = {h: x for h, x in self.since.items() if now - x[1] < 600}
        out.sort(key=lambda p: watch.place(p, set_, self.since[p["hex"]][0]))
        # only for those that can get a turn we ask where they go
        room, new = set_["round"] // set_["stay"] + 2, 0
        for i, p in enumerate(out):
            p["chosen"] = i < room
            callsign, away = p["callsign"], p["miles"]
            if (p["chosen"] or p["neat"] or p["favorite"]) and callsign and re.fullmatch(r"[A-Z]{3}\d[A-Z0-9]*", callsign) and not p["military"]:
                p["logo"], r = None, None
                if self.store.route(callsign)[0] or new < LOOKUPS:
                    new += not self.store.route(callsign)[0]
                    p["logo"], r = await self.maybe(self.airline, callsign[:3]), await self.maybe(self.route, callsign)
                if r:
                    p.update(airline=r["airline"], number=r["number"])
                    r = self.leg(r, p["lat"], p["lon"], p["alt"], p["track"], p["climb"])
                    if r:
                        p.update({"from": r["from"], "to": r["to"]})
                # the timetable of the airport knows better: regional airlines fly under the number of a big one
                x = self.airport.about(callsign, p["reg"])
                if x.get("icao"):
                    p["logo"] = await self.maybe(self.airline, x["icao"]) or p["logo"]
                p.update(x)
            if p["neat"] or p["favorite"]:
                self.plan(p, home, now)
            new_type = away <= set_["see"] and not trouble and self.store.saw(p)      # the log is of what came close, whatever the filters let through
            p["told"] = self.notice(p, new_type)
        self.expected = {h: x for h, x in self.expected.items() if now - x[1] < 180}
        self.state.planes, self.state.around = out, around
        self.newcomers(not trouble)
        if trouble:
            raise trouble       # the page tells about it, the wall goes on
        n, rare = self.store.counts(), sum(bool(p["neat"]) for p in out)
        return f"{len(out)} pass the filters now, {rare} of them neat. {n['today']} came close today"

    def preview(self):
        """What the settings do to the planes around right now: those that get on the wall, whoever goes first in front, and those in range that don't, with why. The settings may be newer than the last look."""
        now, on, hidden = time.time(), [], []
        for p in map(dict, self.state.around):
            p["why"] = watch.judge(p, self.settings, self.friends, self.flights)
            if not p["why"]:
                on.append(p)
            elif "radius" not in p["why"]:
                hidden.append(p)
        return sorted(on, key=lambda p: watch.place(p, self.settings, self.since.get(p["hex"], (now,))[0])), sorted(hidden, key=lambda p: p["miles"])

    async def maybe(self, ask, what):
        """A route or logo that can't be had now is no reason to show no planes at all."""
        if self.unsure.get(what, 0) > time.time():
            return None
        try:
            return await ask(what)
        except Exception as e:
            print("no answer about", what, type(e).__name__, e, flush=True)
            self.unsure[what] = time.time() + 600
            return None

    async def wished(self):
        """Flight numbers among the favorites, and what those planes call themselves: "BA117" -> "BAW117"."""
        out = {}
        for f in self.settings["favorites"]:
            if re.fullmatch(r"[A-Z0-9]{2,3}\d{1,4}[A-Z]?", f) and not f.startswith("N") and not watch.is_type(f):
                r = await self.maybe(self.route, f)
                if r:
                    out[f] = r["callsign"]
        return out

    @staticmethod
    def heading(a):
        return a.get("track") if a.get("track") is not None else a.get("true_heading")      # 0 is north, not nothing

    @staticmethod
    def later(a, seconds):
        """Where a plane from the last wide look should be by now."""
        track = Sources.heading(a)
        if a.get("lat") is None or track is None or not a.get("gs"):
            return a
        lat, lon = watch.moved(a["lat"], a["lon"], track, a["gs"] * 1.15078 * seconds / 3600)
        return {**a, "lat": lat, "lon": lon}

    def plan(self, p, home, now):
        """For a neat plane or a favorite: when it is nearest, and whether it is still on its way into view."""
        to = p.get("to") or {}
        x = watch.ahead(p, home, self.settings, to if to.get("lat") is not None else None)
        if not x:
            self.expected.pop(p["hex"], None)
            return
        looks = self.expected.get(p["hex"], (0, 0))[0] + 1
        self.expected[p["hex"]] = (looks, now)
        p["nearest"] = {"at": now + x["nearest"], "miles": x["miles"], "bearing": x["bearing"]}
        # twice in a row: one that is turning points everywhere for a moment
        if not p["visible"] and looks > 1 and x["sees"] <= self.settings["ahead"] * 60:
            p["coming"] = now + x["sees"]

    def newcomers(self, whole=True):
        """A plane that wasn't there a moment ago is news, unless we just said something else about it. After a start that begins
        with the first `whole` look: before it our own receiver may be all we have, and then everything else would be news."""
        fresh = [p for p in self.state.planes if p.get("visible", True) and p.get("chosen", True) and self.once(("plane", p["hex"]), 1) and self.over is not None and not p["told"]]
        self.over = True if whole else self.over
        if fresh and self.settings["show"]["new_plane"]:
            self.state.alert("new_plane", fresh[0], max(8, min(20, self.settings["stay"])))

    def once(self, key, hours):
        now = time.time()
        self.told = {k: v for k, v in self.told.items() if v > now}
        if key in self.told:
            return False
        self.told[key] = now + hours * 3600
        return True

    def notice(self, p, new_type):
        """Whether we had something to say about this plane."""
        on = self.settings["show"]
        for f in self.state.people:
            same = p["callsign"] and p["callsign"] == f.get("callsign") or f.get("reg") and p["reg"] == f["reg"]
            if same and f.get("status") not in ("landed", "cancelled"):
                if on["friend_overhead"] and self.once(("friend", p["hex"]), 3):
                    self.state.alert("friend_overhead", {**p, "who": f["who"], "number": f.get("number") or p.get("number"), "from": f["from"], "to": f["to"], "logo": f.get("logo") or p.get("logo")}, 16)
                    return True
                return False
        why = None
        close = p["miles"] <= self.settings["see"]
        if p.get("favorite") and on["favorite"] and (p.get("coming") or p["visible"]) and self.once(("favorite", p["hex"], p["visible"]), 6):
            self.state.alert("favorite", p, 17)
            return True
        if p["squawk"] in watch.EMERGENCY:
            why = watch.EMERGENCY[p["squawk"]]
        elif p.get("favorite") and on["favorite"]:
            return False
        elif p.get("neat") or p.get("favorite"):
            if p.get("coming"):
                if on["coming"] and self.once(("coming", p["hex"]), 3):
                    self.state.alert("coming", p, 14)
                    return True
                return False
            why = f"{p['neat'] or p['favorite']} in view" if p["visible"] else None
        elif not close:
            why = None
        elif p["military"]:
            why = "Military overhead"
        elif p["type"] in planes.SPECIAL:
            why = "Rare plane"
        elif new_type:
            why = "First one ever here"
        if why and on["rare"] and self.once(("rare", p["hex"], why), 6):
            self.state.alert("rare", {**p, "why": why}, 15)
            return True
        return False

    # ---- people's flights ----

    async def people(self):
        """Flights added on the page (flights.json) and those from Flighty (flighty.json)."""
        out, today = [], datetime.date.today()
        for f in self.read("flights.json", []) + self.flighty():
            try:
                day = datetime.date.fromisoformat(f["date"])
            except (KeyError, ValueError):
                continue
            if not -1 <= (day - today).days <= 14 or f.get("status") == "archived":
                continue
            item = await self.follow(f, day, today)
            if item:
                out.append(item)
        self.state.people = sorted(out, key=lambda x: (x.get("departs") or x["sort"]))
        return f"{len(out)} followed"

    def flighty(self):
        d = self.read("flighty.json", {})
        return d.get("flights") or [] if isinstance(d, dict) else []

    async def follow(self, f, day, today):
        number = re.sub(r"\s", "", f["flight"].upper())
        r = await self.route(number)
        item = {**{k: f.get(k) for k in ("departs", "lands", "gate", "to_gate", "belt", "late", "reg")}, "who": f["who"], "number": number, "status": f.get("status"), "sort": time.mktime(day.timetuple())}
        if r:
            item.update({"callsign": r["callsign"], "from": r["from"], "to": r["to"], "logo": await self.airline(r["icao"])})
        for end in ("from", "to"):
            if f.get(end):
                item[end] = f[end]
        if not item.get("from") or not item.get("to"):
            return None
        item["day"] = "TODAY" if day == today else "TOMORROW" if (day - today).days == 1 else day.strftime("%a %b %-d").upper()
        now = time.time()
        starts = item.get("departs") or item["sort"]
        if item["status"] in ("landed", "cancelled"):
            return item if now - (item.get("lands") or starts) < 3 * 3600 else None
        if day <= today and (not item.get("departs") or now > item["departs"] - 1800):
            await self.locate(item, now)
        if item.get("lands") and now > item["lands"] + 1500 and item.get("part") is None:
            item["status"] = "landed"
            if now - item["lands"] > 3 * 3600:
                return None
        elif day < today and item.get("part") is None and not item.get("lands"):
            return None
        return item

    async def locate(self, item, now):
        """Find the plane itself, so this works without any airline data."""
        where = f"registration/{item['reg']}" if item.get("reg") else f"callsign/{item['callsign']}" if item.get("callsign") else None
        if not where:
            return
        for a in (await self.radar(f"v2/{where}")).get("ac") or []:
            if a.get("lat") is None or a.get("alt_baro") == "ground" or not on_the_way(item["from"], item["to"], a["lat"], a["lon"]):
                continue
            left, speed = miles(a["lat"], a["lon"], item["to"]["lat"], item["to"]["lon"]), (a.get("gs") or 0) * 1.15078
            item.update(part=flown(item["from"], item["to"], a["lat"], a["lon"]), alt=round((a.get("alt_baro") or 0) / 100) * 100, speed=round(speed), reg=a.get("r"), type_name=planes.name(a.get("t")))
            if speed > 80:
                item["lands"] = now + (left * 1.04 / max(speed, 250) * 3600) + 420
            return

    # ---- the weather ----

    async def ha(self, entity):
        h = self.cfg["ha"]
        return await self.get(f"{h['url']}/api/states/{entity}", headers={"Authorization": "Bearer " + h["token"]})

    async def sky_report(self):
        if not self.cfg["ha"].get("weather"):
            return "no weather in config.json"
        w = await self.ha(self.cfg["ha"]["weather"])
        temp = w["attributes"].get("temperature")
        if temp is None:
            raise ValueError("no temperature")      # Home Assistant is starting: keep what we had and ask again soon
        self.state.weather = {"temp": temp, "sky": w["state"], "at": time.time()}
        with open(os.path.join(self.data, "weather.json"), "w") as f:
            json.dump(self.state.weather, f)
        return f"{temp} degrees, {w['state']}"
