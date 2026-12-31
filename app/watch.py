"""Which planes are worth a place on the wall: favorites, neat ones and what our own receiver caught (see `ours` in sources.py) always, the others when they pass the filters. Beyond the radius
only what our own receiver caught. And who goes first when there are too many. Also what can be seen from the house, and when a neat plane is going to be."""
import math
import re

from . import planes
from .geo import bearing, miles

NEAT = {        # what the page offers -> type codes
    "A380": {"A388"}, "A350": {"A359", "A35K"}, "A340": {"A342", "A343", "A345", "A346"}, "A330": {"A332", "A333", "A337", "A338", "A339"},
    "787": {"B788", "B789", "B78X"}, "777": {"B772", "B77L", "B773", "B77W", "B778", "B779"}, "747": {"B741", "B742", "B743", "B744", "B748", "B74R", "B74S", "BLCF"},
    "767": {"B762", "B763", "B764"}, "757": {"B752", "B753"}, "MD-11": {"MD11", "DC10"},
    "Oddities": {"A3ST", "A337", "BLCF", "CONC", "DC3", "B17", "B24", "B25", "B29", "P51", "SPIT", "SHIP", "B52", "B1", "B2", "U2", "C5M", "A124", "A225"},
}
KINDS = ("airliner", "regional", "jet", "small", "heli", "military")      # everything that isn't neat
WAYS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
ANYWHERE, ANY_HEIGHT = 200, 45000      # miles and feet: the end of the slider, where the filter is off
EMERGENCY = {"7500": "Hijack code 7500", "7600": "Lost radio 7600", "7700": "Emergency 7700"}
STEP, FAR = 20, 3600    # seconds: how fine and how far we look ahead

AIRLINER = re.compile(r"A3\w\w|A[12]\dN|A2\d\d|BCS\d|B7\w\w|B3[789]M|BLCF|MD\d\d|DC\d\w|E19\d|E29\d|C919|IL96")
REGIONAL = re.compile(r"CRJ\w|E13\w|E14\w|E45X|E170|E75\w|AT[47]\w|DH8\w|SF34|J328|SB20")
JET = re.compile(r"C25\w|C5[0-6]\w|C6[58]\w|C7[05]0|CL[36]\w|GL[5-7]T|GLEX|GLF\w|G[1-3]\d0|GA\dC|E5\d\w|E35L|F2TH|F900|FA\d\w|LJ\d\d|H25\w|HA4T|BE40|PRM1|HDJT|SF50|PC24|EA50|ASTR|WW24|MU30")
HELI = re.compile(r"H\d\d|R22|R44|R66|EC\d\w|AS[356]\d|A139|A109|A169|A189|B06\w?|B407|B412|B429|B430|B505|S76|S92|B105|MD52|MD60|GAZL")


def kind(a):
    """What sort of plane this is, for the switches on the page."""
    t = a.get("t") or ""
    if (a.get("dbFlags") or 0) & 1:
        return "military"
    if a.get("category") == "A7" or HELI.fullmatch(t):
        return "heli"
    for name, types in (("regional", REGIONAL), ("airliner", AIRLINER), ("jet", JET)):
        if types.fullmatch(t):
            return name
    return "airliner" if a.get("category") in ("A4", "A5") else "small"


def neat(code, settings):
    """The name of the neat family this type belongs to, or None. Types typed in on the page go by their own code."""
    if not code:
        return None
    return next((n for n, types in NEAT.items() if n in settings["neat"] and code in types), None) or (code if code in settings["neat_more"] else None)


def height(feet, away):
    """How many degrees above the horizon a plane stands."""
    return math.degrees(math.atan2((feet or 0) / 5280, max(away, 0.01)))


def visible(settings, away, way, feet):
    """Can it be seen from the house? Straight up always; else it has to be on an open side, near enough and clear of the horizon."""
    up = height(feet, away)
    if up >= 50:
        return True
    return away <= settings["see"] and up >= 3 and WAYS[int((way + 22.5) % 360 // 45)] in settings["view"]


def moved(lat, lon, track, away):
    """The place so many miles further along."""
    d, t, p = away / 3958.8, math.radians(track), math.radians(lat)
    q = math.asin(math.sin(p) * math.cos(d) + math.cos(p) * math.sin(d) * math.cos(t))
    return math.degrees(q), lon + math.degrees(math.atan2(math.sin(t) * math.sin(d) * math.cos(p), math.cos(d) - math.sin(p) * math.sin(q)))


def ahead(p, home, settings, to=None):
    """If it goes on like this: {"sees": seconds until it comes into view, "nearest": seconds until it is closest while in view, "miles", "bearing"}.
    None when it never comes into view. `to` is where it lands: it doesn't go on after that."""
    speed, track = (p.get("speed") or 0) / 3600, p.get("track")
    if speed * 3600 < 60 or track is None:
        return None
    last = min(FAR, miles(p["lat"], p["lon"], to["lat"], to["lon"]) / speed if to else FAR)
    sees = best = None
    for s in range(0, int(last) + 1, STEP):
        lat, lon = moved(p["lat"], p["lon"], track, speed * s)
        away, way = miles(*home, lat, lon), bearing(*home, lat, lon)
        if visible(settings, away, way, max(0, min(45000, (p["alt"] or 0) + max(-2500, min(1500, p.get("climb") or 0)) * min(s, 600) / 60))):
            sees = s if sees is None else sees
            if best is None or away < best["miles"]:
                best = {"nearest": s, "miles": away, "bearing": way}
        elif sees is not None:
            break
    return best and {"sees": sees, **best}


def judge(p, settings, friends=(), flights={}):
    """Fills in what this plane is to us with these settings, and gives back what keeps it off the wall: the names of those settings, or nothing."""
    p["neat"], p["visible"] = neat(p["type"], settings), visible(settings, p["miles"], p["bearing"], p["alt"])
    p["friend"], p["favorite"] = p["miles"] <= settings["see"] and bool({p["callsign"], p["reg"]} & set(friends)), favorite(p, settings, flights)
    if p.get("ours"):
        return []
    if p["miles"] > settings["radius"]:
        return ["radius"]
    if p["neat"] or p["friend"] or p["favorite"] or p["squawk"] in EMERGENCY:
        return []
    return [k for k, stops in (("kinds", not settings["kinds"].get(p["kind"])), ("near", settings["near"] < ANYWHERE and p["miles"] > settings["near"]), ("lowest", p["alt"] < settings["lowest"]),
                               ("highest", settings["highest"] < ANY_HEIGHT and p["alt"] > settings["highest"]), ("only_seen", settings["only_seen"] and not p["visible"])) if stops]


def names(text):
    """The favorites typed in on the page: "BA 117, A388 N123AB" -> ["BA117", "A388", "N123AB"]."""
    out = []
    for part in re.split(r"[,;\n]+", text.upper()):
        words = [w for w in (re.sub(r"[^A-Z0-9]", "", w) for w in part.split()) if w]
        for i, w in enumerate(words):
            if i and w[0].isdigit() and re.fullmatch(r"[A-Z]{1,3}", words[i - 1]):
                out[-1] += w        # "BA 117" is one flight
            else:
                out.append(w)
    return list(dict.fromkeys(w for w in out if 2 <= len(w) <= 8))[:30]


def is_type(name):
    """Whether a favorite is a kind of plane, and not a flight."""
    return name in NEAT or name in planes.NAMES or name in planes.SPECIAL or any(name in types for types in NEAT.values()) or bool(REGIONAL.fullmatch(name) or AIRLINER.fullmatch(name) or JET.fullmatch(name) or HELI.fullmatch(name))


def favorite(p, settings, flights):
    """The favorite this plane is, as it was typed in, or None. `flights` are the callsigns of the flight numbers among them."""
    reg = re.sub(r"[^A-Z0-9]", "", (p["reg"] or "").upper())
    return next((f for f in settings["favorites"] if f in (p["type"], p["callsign"], reg) or p["type"] and p["type"] in NEAT.get(f, ()) or p["callsign"] and flights.get(f) == p["callsign"]), None)


def place(p, settings, since):
    """Who goes first when not all of them fit: smaller is sooner."""
    first = 0 if p["squawk"] in EMERGENCY else 1 if p["friend"] else 2 if p["favorite"] else 3
    if first == 3 and settings["first"] == "interesting":
        special = p["neat"] or p.get("ours")
        first = 3 if special and p["visible"] else 4 if special else 5 if p["military"] or p["type"] in planes.SPECIAL else 6 if p["visible"] else 7
    return (first, 0 if settings["first"] == "interesting" else -since, p["miles"])
