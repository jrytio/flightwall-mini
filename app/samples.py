"""Made-up moments, to see a screen without waiting for it to happen."""
import time

from . import santa

LHR = {"code": "LHR", "city": "London", "lat": 51.47, "lon": -0.46}
JFK = {"code": "JFK", "city": "New York", "lat": 40.64, "lon": -73.78}
BOS = {"code": "BOS", "city": "Boston", "lat": 42.36, "lon": -71.01}
CDG = {"code": "CDG", "city": "Paris", "lat": 49.01, "lon": 2.55}
DCA = {"code": "DCA", "city": "Washington", "lat": 38.85, "lon": -77.04}

def make(name, code="BOS"):
    """A list of (scene, data) for one button."""
    now = time.time()
    up = {"track": 225, "bearing": 315, "miles": 3.2, "alt": 36000, "speed": 540, "climb": 0}
    if name == "overhead":
        return [("overhead", {**up, "airline": "British Airways", "logo": "airline:BAW", "number": "BA117", "type_name": "Boeing 777-200", "from": LHR, "to": JFK}),
                ("overhead", {**up, "airline": "Delta Air Lines", "logo": "airline:DAL", "number": "DL2", "type_name": "Boeing 767-400", "from": LHR, "to": BOS, "alt": 24300, "climb": -1400, "bearing": 60, "miles": 5.1}),
                ("overhead", {**up, "track": 30, "number": "N20689", "reg": "N20689", "type_name": "Cessna 172", "alt": 2400, "speed": 104, "bearing": 170, "miles": 1.4, "climb": 400})]
    if name in ("coming", "favorite"):
        return [(name, {**up, "favorite": "A380", "airline": "Emirates", "logo": "airline:UAE", "number": "UAE231", "type_name": "Airbus A380", "from": LHR, "to": JFK, "track": 30, "bearing": 180, "miles": 118, "now": now, "coming": now + 480,
                            "nearest": {"at": now + 720, "miles": 14, "bearing": 90}})]
    if name == "new_plane":
        return [("new_plane", make("overhead")[0][1])]
    if name == "friend_overhead":
        return [("friend_overhead", {**up, "who": "Sarah", "logo": "airline:DAL", "number": "DL225", "from": CDG, "to": BOS})]
    if name == "rare":
        return [("rare", {**up, "why": "Military overhead", "military": True, "type_name": "KC-135 Stratotanker", "callsign": "RCH285", "owner": "US Air Force"}),
                ("rare", {**up, "why": "First one ever here", "type_name": "Airbus A380", "logo": "airline:BAW", "airline": "British Airways", "number": "BA213", "from": LHR, "to": BOS})]
    if name == "tracked":
        return [("tracked", {"who": "Sarah", "logo": "airline:DAL", "number": "DL225", "type_name": "Airbus A330-900", "from": CDG, "to": BOS, "part": 0.62, "lands": now + 9900, "alt": 38000, "speed": 521, "now": now, "late": 24}),
                ("tracked", {"who": "Mom & Dad", "logo": "airline:JBU", "number": "B6419", "type_name": "Airbus A220", "from": BOS, "to": DCA, "departs": now + 11400, "gate": "C21", "now": now})]
    if name == "pickup":
        return [("pickup", {"who": "Sarah", "number": "AA5482", "from": DCA, "to": BOS, "lands": now + 1860, "leave_at": now + 1000, "part": 0.71, "to_gate": "7", "belt": "2", "now": now})]
    if name == "airport":
        row = lambda title, flight, when, status, **k: {"title": title, "flight": flight, "when": when, "status": status, **k}
        return [("airport", {"now": now, "side": "in", "code": code, "rows": [row("Philadelphia", "AA5918", "12:31P", "LANDED"), row("New York", "DL5399", "1:11P", "LANDED"), row("Baltimore", "WN3597", "2:04P", "LANDED"),
                                                             row("Chicago", "UA1828", "2:20P", "LANDING", soon="6 MIN"), row("Charlotte", "AA2348", "3:05P", "DELAYED")]}),
                ("airport", {"now": now, "side": "out", "code": code, "rows": [row("Washington", "UA6136", "1:59P", "DEPARTED", gate="GATE 3"), row("Newark", "UA3705", "2:40P", "TAXIING", gate="GATE 2"), row("Detroit", "DL3697", "4:38P", "ON TIME", gate="GATE M8"),
                                                              row("Baltimore", "WN3599", "5:50P", "DELAYED", gate="GATE 4"), row("Tampa", "MX139", "7:12P", "ON TIME", gate="GATE 5")]})]
    if name == "doorbell":
        return [("doorbell", {})]
    if name == "santa":
        base = {"now": now, "leaves": now - 40000, "comes": now + 22800, "been": False, "here": False, "part": 0.5, "gifts": 2481339204, "miles": 6812}
        stop = lambda city: ("santa", {**base, "phase": "there", "at": {"city": city}, "view": "city"})
        return [stop("Paris"), ("santa", {**base, "phase": "there", "at": {"city": "Tokyo"}}), stop("Rome"), stop("your house"), ("santa", {**base, "phase": "there", "at": {"city": "your house"}, "here": True, "gifts": 5120664381}),
                ("santa", {**santa.where(BOS["lat"], BOS["lon"], 1798157400), "now": now, "comes": now + 22800, "view": "globe"})]      # one evening in 2026, somewhere over Europe
    if name == "setup":
        return [("setup", {"wifi": "Wall-Setup", "code": "48213907"})]
    if name == "home":
        return [("home", {"temp": 46, "sky": "partlycloudy"}), ("home", {"temp": 27, "sky": "snowy"})]
    return []


NAMES = ["overhead", "coming", "favorite", "new_plane", "friend_overhead", "tracked", "pickup", "airport", "rare", "doorbell", "santa", "home", "setup"]
