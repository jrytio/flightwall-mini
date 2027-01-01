"""python -m unittest tests.test_wall   (inside the image, no network needed)"""
import asyncio, datetime, json, math, os, sqlite3, struct, subprocess, sys, tempfile, time, unittest
from unittest import mock
import aiohttp
from PIL import Image, ImageChops, ImageStat
from app import arrivals, change, draw, outlines, planes, samples, scenes, server, watch
from app.draw import H, W, Canvas, logo, rgb565
from app import airport, sources
from app.geo import bearing, flown, miles, on_the_way
from app.logos import Logos
from app.times import when
from app.sources import Sources, State, Store
from app.turns import NEWS, TURNS, Line, Screen, order

BOS = {"code": "BOS", "city": "Boston", "lat": 42.3643, "lon": -71.0052}
JFK = {"code": "JFK", "city": "New York", "lat": 40.6398, "lon": -73.7789}
LHR = {"code": "LHR", "city": "London", "lat": 51.4706, "lon": -0.4619}
ANN = {"who": "Ann", "number": "DL9", "day": "TODAY", "sort": 0, "part": .5, "from": {"code": "JFK", "city": "New York"}, "to": {"code": "BOS", "city": "Boston"}}      # a followed flight, always there
RARE = {"why": "Rare plane", "type_name": "Airbus A380", "miles": 2, "bearing": 10}


def source(folder, **settings):
    s = {"show": {k: True for k in scenes.ALL}, **{k: v for k, v in json.loads(json.dumps(server.DEFAULTS)).items() if k != "show"}, "view": list(watch.WAYS), "near": 25, "kinds": {k: True for k in watch.KINDS}, **settings}
    return Sources({"lat": 42.37, "lon": -70.97, "airport": BOS}, s, State(), Store(os.path.join(folder, "w.db")), Logos(os.path.join(folder, "logos")), folder)


class Drawing(unittest.TestCase):
    def test_a_margin_all_around(self):
        """At the very edge things look cut off, also when they aren't. Only what flashes or runs around the edge goes there."""
        long = {"type_name": "Boeing 777-300ER Stratotanker", "airline": "A very long name for an airline", "who": "Somebody with a long name", "why": "Something very rare overhead", "number": "UAE231", "alt": 41000, "climb": 900}
        with tempfile.TemporaryDirectory() as d:
            for name in samples.NAMES:
                if name in ("favorite", "setup"):
                    continue
                for scene, data in samples.make(name):
                    for extra in ({}, {k: v for k, v in long.items() if k in data}, {"track": 90, "miles": 88, "bearing": 315}):
                        for t in range(0, 160, 3):
                            c = Canvas(); scenes.draw(scene, c, 1.6 + t / 4, {**data, **extra}, Logos(d)); x0, y0, x1, y1 = c.img.getbbox()
                            self.assertGreaterEqual(min(x0, y0, W - x1, H - y1), scenes.M, (scene, t, extra, (x0, y0, x1, y1)))

    def test_every_sample_draws_at_every_moment(self):
        with tempfile.TemporaryDirectory() as d:
            for name in samples.NAMES:
                for scene, data in samples.make(name):
                    for t in [i / 12 for i in range(40)] + [7, 12.9]:
                        c = Canvas(); scenes.draw(scene, c, t, data, Logos(d))
                        self.assertEqual(c.img.size, (W, H))
                    self.assertTrue(c.img.getbbox(), name)

    def test_a_wall_that_slides_long_lines_itself_shows_the_same(self):
        """The picture without the long lines, with the lines put back where they are at that moment, is the picture the page and older walls get."""
        many = 0
        with tempfile.TemporaryDirectory() as d:
            for name in samples.NAMES:
                for scene, data in samples.make(name):
                    data = {"now": 1798049400, **data, **({"type_name": "Boeing 787-9 Dreamliner of the longest kind"} if "type_name" in data else {})}
                    for t in [i / 7 for i in range(1, 90)]:
                        c = Canvas(); scenes.draw(scene, c, t, data, Logos(d)); lines, rest = c.slides(); rest = rest.copy(); many += len(lines)
                        for s, going in lines:
                            ring = Image.frombytes("1", (s.way, s.h), s.bits); off = int(max(0, going % (s.wait + s.way / s.speed) - s.wait) * s.speed)
                            for x in range(s.w):
                                rest.paste(s.color, (s.x + x, s.y), ring.crop(((off + x) % s.way, 0, (off + x) % s.way + 1, s.h)))
                        self.assertEqual(rest.tobytes(), c.img.tobytes(), (name, t))
        self.assertGreater(many, 500)

    def test_a_line_that_something_covers_stays_in_the_picture(self):
        c = Canvas(); c.scroll(2, 40, 60, "A line that is much too long for its place", "helvR08", (255, 255, 255), 0); self.assertEqual(len(c.slides()[0]), 1)
        c.d.point((20, 36), fill=(9, 9, 9)); self.assertEqual((c.slides()[0], c.slides()[1]), ([], c.img))
        c = Canvas(); c.d.point((20, 36), fill=(9, 9, 9)); c.scroll(2, 40, 60, "A line that is much too long for its place", "helvR08", (255, 255, 255), 0); self.assertEqual(c.slides()[0], [])

    def test_every_type_has_an_outline(self):
        kinds = outlines.classes(); self.assertGreater(len(kinds), 2500)
        self.assertLessEqual({outlines.find(t) for t in [*kinds, *planes.NAMES, *planes.SPECIAL]}, set(outlines.SHAPES))
        for name in outlines.SHAPES:
            for way in (0, 45, 90, 225):
                img = outlines.picture(name, heading=way, size=36); x0, y0, x1, y1 = img.getbbox()
                self.assertEqual(img.size, (36, 36)); self.assertGreater(max(x1 - x0, y1 - y0), 24, name)
        # those in a list of our own have to be codes that planes really send; a few are no aircraft type to the ICAO, but the radar says them
        self.assertEqual(set(outlines.BY_TYPE) - set(kinds), {"KC46", "GLID", "GYRO", "SHIP", "BALL", "ULAC"})

    def test_which_outline(self):
        for t, cat, mil, want in (("EC35", "A7", False, "H135"), ("EC35", None, False, "H135"), ("EC45", "A1", False, "H145"), ("C172", "A1", False, "high wing"), ("GLF5", "A3", False, "large jet"), ("A388", "A5", False, "A380"), ("K35R", "A5", True, "KC-135"),
                                  ("ALO2", None, False, "H125"), ("L29B", None, False, "Falcon"), ("NIM", None, True, "KC-135"), ("BER4", None, False, "amphibian"), ("AN30", None, False, "ATR"), ("F100", "A3", False, "MD-80"), ("GA4C", "A3", False, "large jet"), ("C27J", "A3", True, "ATR"), ("E2", "A3", True, "Hawkeye"), ("E390", "A4", True, "A320"), ("AS28", "B1", False, "glider"), ("J328", "A3", False, "E175"), ("S601", "A2", False, "light jet"), ("AMX", "A6", True, "F-18"),      # not drawn: by engines and kind
                                  (None, "A7", False, "Bell 407"), ("ZZZZ", "A7", False, "Bell 407"), (None, "A1", False, "low wing"), (None, "B2", False, "balloon"), (None, None, False, "A320"), ("", "A0", False, "A320")):
            self.assertEqual(outlines.find(t, cat, mil), want, (t, cat))

    def test_the_outline_points_the_way_it_flies(self):
        with tempfile.TemporaryDirectory() as d:
            def shown(track):
                c = Canvas(); scenes.draw("overhead", c, 1, {"miles": 2, "bearing": 0, "type": "EC35", "track": track}, Logos(d)); return c.img.crop((2, 2, 38, 38)).tobytes()
            self.assertEqual(shown(None), shown(45)); self.assertEqual(shown(0), shown(358)); self.assertNotEqual(shown(0), shown(45))      # north is a heading too

    def test_odd_data(self):
        with tempfile.TemporaryDirectory() as d:
            L = Logos(d)
            for scene, data in (("overhead", {"miles": 0.2, "bearing": 0}), ("overhead", {"type_name": "A very long aircraft name that never ends at all", "callsign": "X", "alt": 100}),
                                ("home", {}), ("airport", {"side": "in", "rows": []}), ("airport", {"side": "out", "code": "BOS", "rows": [{"title": "", "when": "", "status": "?"}]}),
                                ("tracked", {"who": "Zoë → 千と千尋" + "A" * 60, "from": JFK, "to": LHR}), ("tracked", {"who": "Ann", "from": JFK, "to": LHR}), ("tracked", {"who": "Ann", "from": JFK, "to": LHR, "status": "cancelled"})):
                c = Canvas(); scenes.draw(scene, c, 3, data, L)

    def test_no_registration_on_the_wall(self):
        for d, want in (({"callsign": "N20689", "reg": "N20689"}, "Private"), ({"callsign": None, "reg": "N1156"}, "Private"), ({"callsign": "N3VV", "reg": None}, "Private"), ({"callsign": "CGYGU", "reg": "C-GYGU"}, "Private"),
                        ({"military": True, "reg": "01-0015"}, "Military"), ({"callsign": "WUP665", "reg": "N665UP"}, "WUP665"), ({"number": "NK123", "callsign": "NKS123", "reg": "N901NK"}, "NK123")):
            for scene in ("overhead", "new_plane", "rare"):
                c, said = Canvas(), []; real, roll = c.text, c.scroll
                c.text = lambda x, y, text, *a, **k: said.append(text) or real(x, y, text, *a, **k)
                c.scroll = lambda x, y, room, text, *a, **k: said.append(text) or roll(x, y, room, text, *a, **k)
                scenes.draw(scene, c, 6, {"why": "Rare plane", "type_name": "Cessna 172", "alt": 2400, "miles": 1, **d}, None)
                self.assertFalse([s for s in said if d["reg"] and d["reg"] in s or d.get("callsign") in ("N3VV", "CGYGU") and d["callsign"] in s], (scene, said))
                self.assertTrue(scene == "rare" or want in said, (scene, said))

    def test_firmware_from_the_data_folder_goes_before_the_one_in_the_image(self):
        with tempfile.TemporaryDirectory() as data, tempfile.TemporaryDirectory() as app:
            def put(folder, version, *files):
                os.makedirs(os.path.join(folder, "firmware"), exist_ok=True)
                for f in files:
                    with open(os.path.join(folder, "firmware", f), "w") as out:
                        json.dump({"version": version, "sha256": "0" * 64, "size": 1}, out)
            with mock.patch.object(server, "DATA", data), mock.patch.object(server, "__file__", os.path.join(app, "server.py")):
                newest = lambda: server.Wall.newest(server.Wall)
                self.assertIsNone(newest())
                put(app, "1", "latest.json", "wall.bin"); self.assertEqual((newest()["version"], newest()["file"]), ("1", os.path.join(app, "firmware", "wall.bin")))
                put(data, "2", "latest.json"); self.assertEqual(newest()["version"], "1")     # its firmware is missing
                put(data, "2", "wall.bin"); self.assertEqual((newest()["version"], newest()["file"]), ("2", os.path.join(data, "firmware", "wall.bin")))

    def test_the_last_line_says_where_it_is(self):
        for d, want in (({"bearing": 315, "miles": 4.2}, ["NW", "4mi", "FL380"]), ({"bearing": 0, "miles": 1}, ["N", "1mi", "FL380"]), ({"bearing": 359.9, "miles": 120.6}, ["N", "121mi", "FL380"]), ({"bearing": 90, "miles": .3}, ["Overhead", "FL380"]), ({"track": 180}, ["FL380"]),
                        ({"bearing": 90, "miles": 14, "alt": 10800}, ["E", "14mi", "10,800 ft"]), ({"bearing": 295, "miles": 118, "alt": 10800}, ["NW", "118mi", "10,800 ft"]), ({"bearing": 225, "miles": 14, "alt": None}, ["SW", "14mi"])):
            c, said = Canvas(), []; real = c.text; c.text = lambda x, y, text, *a, **k: said.append(text) or real(x, y, text, *a, **k)
            scenes._flies(c, 60, {"track": 180, "alt": 38000, **d}); self.assertEqual(said, want)

    def test_the_eight_directions(self):
        self.assertEqual([scenes.compass_word(x) for x in (0, 22.4, 22.6, 90, 135, 180, 225, 270, 315, 337.4, 337.6, 359.9)], "N N NE E SE S SW W NW NW N N".split())

    def test_the_dot_says_whether_it_comes_closer(self):
        at = lambda bearing, track: scenes._closer({"bearing": bearing, "track": track})
        self.assertEqual([at(0, 180), at(0, 0), at(0, 90), at(0, 270), at(350, 175), at(10, 355), at(90, 225), at(None, 90), at(90, None)], [1, -1, 0, 0, 1, -1, 1, 0, 0])
        # one that flies straight past: closer, about the same, away, and never back
        seen = [at(math.degrees(math.atan2(x, 5)) % 360, 90) for x in range(-60, 61)]
        self.assertEqual(seen, sorted(seen, reverse=True)); self.assertEqual(set(seen), {1, 0, -1}); self.assertLess(seen.count(0), 4)
        inks = (scenes.GREEN, scenes.SOFT, scenes.RED)
        for track, ink in ((180, scenes.GREEN), (90, scenes.SOFT), (0, scenes.RED), (None, scenes.SOFT)):
            c = Canvas(); scenes._flies(c, 60, {"bearing": 0, "miles": 9, "track": track}); self.assertEqual([k for k in inks if k in {x[1] for x in c.img.getcolors()}], [ink])

    def test_military_is_said_once(self):
        for d, want in (({"military": True, "speed": 510}, ["Military", "510 mph"]), ({"military": True}, ["Military", "Military flight"]), ({"military": True, "callsign": "RCH285"}, ["RCH285", "Military"]),
                        ({"speed": 510}, ["Private", "510 mph"])):
            said = []
            with unittest.mock.patch.object(Canvas, "text", autospec=True, side_effect=lambda c, x, y, s, *a, **k: said.append(s) or 0), unittest.mock.patch.object(Canvas, "scroll", autospec=True, side_effect=lambda c, x, y, w, s, *a, **k: said.append(s)):
                scenes.overhead(Canvas(), 0, {"type_name": "Gulfstream V", "miles": 40, "bearing": 180, **d}, None)
            self.assertEqual([s for s in said if s in ("Military", "Private", "RCH285", "Military flight", "Private flight", "510 mph")], want)

    def test_nothing_is_said_twice(self):
        with tempfile.TemporaryDirectory() as d:
            for name in ("overhead", "coming", "rare"):
                for scene, data in samples.make(name):
                    for seen in (True, False):
                        c, said = Canvas(), []; real, roll = c.text, c.scroll
                        c.text = lambda x, y, text, *a, **k: said.append(text) or real(x, y, text, *a, **k); c.scroll = lambda x, y, room, text, *a, **k: said.append(text) or roll(x, y, room, text, *a, **k)
                        for t in range(0, 30): scenes.draw(scene, c, t, {**data, "visible": seen}, Logos(d))
                        self.assertEqual([x for x in said if "Look" in x or "of here" in x or not x.strip()], [], scene)

    def test_heights_the_way_controllers_say_them(self):
        self.assertEqual([scenes.height(f) for f in (0, 900, 17900, 18000, 24300, 30000, 45000)], ["0 ft", "900 ft", "17,900 ft", "FL180", "FL243", "FL300", "FL450"])

    def test_the_last_line_never_runs_together(self):
        for x, right in ((2, W - 1), (5, W - 5)):
            for bearing, miles in [(b, m) for b in range(0, 360, 45) for m in (3, 14, 200)] + [(0, .2)]:
                for alt in (900, 9400, 17900, 45000):
                    c = Canvas(); scenes._flies(c, 61, {"alt": alt, "bearing": bearing, "track": bearing, "miles": miles, "climb": -900}, scenes.SKY, x, right)
                    at = lambda ink: [i for i in range(W) if any(c.img.getpixel((i, y)) == ink for y in range(48, H))]
                    self.assertLess(max(at(scenes.SKY)), right); high = [i for i in at(scenes.SOFT) + at(scenes.AMBER) if i > max(at(scenes.SKY))]
                    self.assertGreaterEqual(min(high) - max(at(scenes.SKY)), 3, (x, bearing, miles, alt))

    def test_the_bars_stand_next_to_the_time_and_touch_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            up = {"alt": 9000, "miles": 14, "bearing": 90, "track": 0, "type_name": "A220", "reg": "N12345W", "who": "Sarah", "why": "First one ever here", "from": LHR, "to": BOS, "number": "N12345W"}
            for scene, more in (("overhead", {}), ("overhead", {"number": "BAW12AB"}), ("coming", {"nearest": {"at": 1798049400 + 3000, "miles": 2, "bearing": 90}}), ("coming", {"nearest": {"at": 1798049400, "miles": 2, "bearing": 90}}), ("favorite", {"favorite": "A220"}),
                                ("new_plane", {}), ("friend_overhead", {}), ("rare", {}), ("rare", {"squawk": "7700"})):
                for now in (1798049400, 1798049400 + 4 * 3600 + 60 * 29):      # a short time and a long one
                    def corner(**k): c = Canvas(); scenes.draw(scene, c, 9.9, {**up, **more, "arrives": "calm", "now": now, **k}, Logos(d)); return c.img
                    lost = corner(bars=0); w = draw.width(scenes.clock(now)[:-3], scenes.SMALL)
                    for bars in range(5):
                        img = corner(bars=bars); left, top, right, low = ImageChops.difference(lost, img).getbbox() or (0,) * 4
                        x = W - 2 - w - 10 - (3 if scene == "friend_overhead" else 0); y = 5 if scene == "friend_overhead" else 2
                        self.assertEqual(len({img.getpixel((x + 2 * i, y + 7)) for i in range(4)}), 1 if bars in (0, 4) else 2, (scene, bars))
                        if bars: self.assertTrue(x <= left and right <= x + 7 and y <= top and low <= y + 8, (scene, now, bars, left, right))
                        self.assertIsNone(img.crop((x - 2, y, x, y + 8)).getbbox(), (scene, now)); self.assertIsNone(img.crop((x + 7, y, x + 9, y + 8)).getbbox(), (scene, now))

    def test_where_to_look(self):
        self.assertEqual([scenes._look(d) for d in ({"bearing": 180, "miles": 2.2}, {"bearing": 10, "miles": 0.3}, {})], ["Look S, 2 mi away", "Right above you", None])

    def test_frame_bytes(self):
        img = Image.new("RGB", (W, H)); img.putpixel((0, 0), (255, 0, 0)); img.putpixel((1, 0), (0, 255, 0)); img.putpixel((2, 0), (0, 0, 255))
        b = rgb565(img)
        self.assertEqual(len(b), W * H * 2)
        self.assertEqual([b[i] | b[i + 1] << 8 for i in (0, 2, 4, 6)], [0xF800, 0x07E0, 0x001F, 0])

    def test_dark_logo_becomes_light_and_card_goes(self):
        im = Image.new("RGB", (200, 100), "white"); im.paste((0, 0, 0), (50, 30, 150, 70))
        out = logo(im, 50, 50)
        self.assertGreater(min(out.getpixel((out.width // 2, out.height // 2))[:3]), 200)
        self.assertEqual(out.width, 50)


class Watching(unittest.TestCase):
    """Neat planes from far away, the rest only when it passes the filters."""
    HOME = (40.0, -100.0)

    def settings(self, **more):
        return {**json.loads(json.dumps(server.DEFAULTS)), **more}

    def test_kinds(self):
        for t, cat, want in (("B738", "A3", "airliner"), ("BCS3", "A3", "airliner"), ("A21N", "A3", "airliner"), ("CRJ9", "A3", "regional"), ("E145", "A3", "regional"), ("E75L", "A3", "regional"), ("E55P", "A2", "jet"), ("C56X", "A2", "jet"), ("GLF5", "A3", "jet"),
                             ("C172", "A1", "small"), ("BE20", "A1", "small"), ("PA28", "A1", "small"), ("B407", "A7", "heli"), ("H60", None, "heli"), (None, None, "small"), (None, "A5", "airliner")):
            self.assertEqual(watch.kind({"t": t, "category": cat}), want, t)
        self.assertEqual(watch.kind({"t": "B738", "dbFlags": 1}), "military")

    def test_neat(self):
        s = self.settings(neat_more=["F16"])
        self.assertEqual([watch.neat(t, s) for t in ("A388", "A343", "A359", "B77W", "B789", "F16", "B738", "B763", None)], ["A380", "A340", "A350", "777", "787", "F16", None, None, None])
        self.assertIsNone(watch.neat("A388", {**s, "neat": []}))

    def test_what_can_be_seen(self):
        s = self.settings()
        see = lambda away, way, feet: watch.visible(s, away, way, feet)
        self.assertTrue(see(20, 90, 36000)); self.assertFalse(see(20, 270, 36000)); self.assertFalse(see(26, 90, 36000))
        self.assertFalse(see(20, 90, 2000)); self.assertTrue(see(3, 270, 36000))        # behind the horizon; right above

    def test_looks_ahead(self):
        s = self.settings()
        up = lambda **k: {"lat": 39.0, "lon": -99.68, "track": 0, "speed": 540, "alt": 37000, "climb": 0, **k}     # 70 miles south, passes 17 miles east
        x = watch.ahead(up(), self.HOME, s)
        self.assertAlmostEqual(x["nearest"], 460, delta=40); self.assertAlmostEqual(x["miles"], 17, delta=1); self.assertAlmostEqual(x["bearing"], 90, delta=8); self.assertLess(x["sees"], x["nearest"])
        self.assertIsNone(watch.ahead(up(track=180), self.HOME, s)); self.assertIsNone(watch.ahead(up(lon=-100.4), self.HOME, s)); self.assertIsNone(watch.ahead(up(track=None), self.HOME, s))
        self.assertIsNone(watch.ahead(up(), self.HOME, s, {"lat": 39.3, "lon": -99.68}))       # lands before it gets here

    def look(self, s, now, planes):
        asked = []
        async def get(url, **k):
            asked.append(int(url.split("/")[-1])); return {"ac": planes}
        async def none(*a): return None
        s.get, s.route, s.airline, s.radar_last = get, none, none, -9
        real = time.time; time.time = lambda: now
        try:
            asyncio.run(s.sky())
        finally:
            time.time = real
        return asked[0]

    def test_filters_only_do_what_they_are_set_to(self):
        with tempfile.TemporaryDirectory() as d:
            s = source(d, **{**self.settings(), "show": {k: True for k in scenes.ALL}})
            at = lambda hex, t, east, alt, **k: {"hex": hex, "t": t, "lat": 42.37, "lon": -70.97 + east / 51, "alt_baro": alt, "gs": 400, "track": 0, **k}
            sky = [at("low", "B738", 8, 9000), at("high", "B738", 8, 36000), at("west", "B738", -8, 9000), at("tiny", "C172", 8, 9000), at("far", "B738", 100, 36000), at("neat", "B77W", -100, 36000), at("sos", "B738", 101, 36000, squawk="7700"), at("out", "B738", 190, 36000)]
            clock = [1000]
            def passed(**k):
                s.settings.update(k); clock[0] += 70; self.look(s, clock[0], sky); return {p["hex"] for p in s.state.planes}
            always = {"neat", "sos"}
            self.assertEqual(passed(), always | {"low", "high", "west", "far"})               # no limits but the radius and the kinds
            self.assertEqual(passed(near=15), always | {"low", "high", "west"}); self.assertEqual(passed(near=200, highest=18000), always | {"low", "west"})
            self.assertEqual(passed(highest=45000, lowest=10000), always | {"high", "far"}); self.assertEqual(passed(lowest=0, only_seen=True), always | {"low", "high"})
            self.assertEqual(passed(only_seen=False, kinds={"small": True}), always | {"tiny"})

    def test_the_page_says_what_the_filters_do(self):
        with tempfile.TemporaryDirectory() as d:
            s = source(d, **{**self.settings(), "show": {k: True for k in scenes.ALL}, "radius": 50, "near": 30, "neat": ["777"]})
            at = lambda hex, t, east, alt: {"hex": hex, "t": t, "lat": 42.37, "lon": -70.97 + east / 51, "alt_baro": alt, "gs": 400, "track": 0}
            self.look(s, 1000, [at("a", "B738", 8, 9000), at("b", "B738", 40, 36000), at("c", "C172", 9, 2000), at("d", "B77W", 45, 36000), at("e", "B738", 80, 36000), at("f", "B738", 3, "ground")])
            said = lambda: [[(p["hex"], p["why"]) for p in side] for side in s.preview()]
            self.assertEqual(said(), [[("d", []), ("a", [])], [("c", ["kinds"]), ("b", ["near"])]])
            on = lambda: {p["hex"] for p in s.preview()[0]}
            self.assertEqual(on(), {p["hex"] for p in s.state.planes})
            s.settings.update(near=200, radius=100, lowest=5000, neat=[]); self.assertEqual(on(), {"a", "b", "d", "e"})         # at once, without another look
            self.assertEqual({p["hex"]: p["why"] for p in s.preview()[1]}["c"][-1], "lowest"); self.assertNotIn("why", s.state.planes[0])

    def test_who_goes_first(self):
        p = lambda hex, away, t="B738", **k: {"hex": hex, "miles": away, "type": t, "squawk": None, "friend": False, "favorite": None, "neat": None, "visible": False, "military": False, **k}
        sky = [p("near", 5), p("seen", 9, visible=True), p("army", 60, military=True), p("neat", 90, neat="787"), p("fav", 140, favorite="BA117"), p("sos", 149, squawk="7700"), p("new", 120), p("ours", 130, ours=True)]
        since = {"near": 1, "seen": 5, "army": 3, "neat": 2, "fav": 1, "sos": 1, "new": 9, "ours": 0}
        by = lambda first: [x["hex"] for x in sorted(sky, key=lambda x: watch.place(x, {"first": first}, since[x["hex"]]))]
        self.assertEqual(by("interesting"), ["sos", "fav", "neat", "ours", "army", "seen", "near", "new"]); self.assertEqual(by("newest"), ["sos", "fav", "new", "seen", "army", "neat", "near", "ours"])

    def test_favorites(self):
        self.assertEqual(watch.names("ba 117, A388 n123ab;MD-11\nba117 F 16, x, BA117 UAE 231"), ["BA117", "A388", "N123AB", "MD11", "F16", "UAE231"])
        s = {"favorites": ["BA117", "A380", "N123AB", "UAE231"]}; p = lambda **k: {"type": None, "callsign": None, "reg": None, **k}
        self.assertEqual([watch.favorite(p(**k), s, {"BA117": "BAW117"}) for k in ({"callsign": "BAW117"}, {"type": "A388"}, {"reg": "N123AB"}, {"callsign": "UAE231"}, {"callsign": "BAW118", "type": "B738", "reg": "G-ABCD"}, {})], ["BA117", "A380", "N123AB", "UAE231", None, None])
        with tempfile.TemporaryDirectory() as d:
            s = source(d, view=["E"], favorites=["BA117", "B738"], kinds={}); asked = []
            async def route(cs):
                asked.append(cs)
                if len(asked) == 1: raise OSError("no")
                return {"number": "BA117", "callsign": "BAW117", "airline": "British Airways", "icao": "BAW", "from": LHR, "to": JFK, "legs": []}
            async def look(now):
                real = time.time; time.time = lambda: now
                try: return await s.wished()
                finally: time.time = real
            s.route = route
            self.assertEqual([asyncio.run(look(n)) for n in (1000, 1012, 1700)], [{}, {}, {"BA117": "BAW117"}]); self.assertEqual(asked, ["BA117", "BA117"])      # a type is no flight, and a no is not asked again at once
            at = lambda sec: {"hex": "f", "t": "B738", "lat": 41.4 + 480 * 1.15078 / 69.09 * sec / 3600, "lon": -70.6, "alt_baro": 38000, "gs": 480, "track": 0}
            for n, sec in ((2000, 0), (2070, 70), (2140, 140)): self.look(s, n, [at(sec)])
            self.assertEqual([a[0] for a in s.state.alerts], ["favorite"]); self.assertIn("coming", s.state.alerts[0][1])
            s.state.alerts.clear(); self.look(s, 2400, [at(400)]); self.look(s, 2470, [at(420)]); self.assertEqual([a[0] for a in s.state.alerts], ["favorite"]); self.assertNotIn("coming", s.state.alerts[0][1])
            s.state.alerts.clear(); s.state.alert("rare", {}); s.state.alert("favorite", {"n": 1}); s.state.alert("favorite", {"n": 2}); self.assertEqual([(a[0], a[1].get("n")) for a in s.state.alerts], [("favorite", 1), ("favorite", 2), ("rare", None)])

    def test_a_crowd_gets_few_lookups(self):
        with tempfile.TemporaryDirectory() as d:
            s = source(d, near=200, round=60, stay=10); asked = []
            crowd = [{"hex": f"h{i}", "flight": f"DAL{i}", "t": "B738", "lat": 42.4 + i / 100, "lon": -70.9, "alt_baro": 30000, "gs": 400, "track": 0} for i in range(1, 101)]
            async def ask(kind, what): asked.append((kind, what))
            async def go():
                async def get(url, **k): return {"ac": crowd}
                async def route(cs): asked.append(cs); s.store.keep_route(cs, None)
                async def airline(i): return None
                s.get, s.route, s.airline, s.radar_last = get, route, airline, -9
                await s.sky()
            asyncio.run(go()); self.assertEqual((len(s.state.planes), len(asked)), (100, 8)); self.assertEqual(sum(p["chosen"] for p in s.state.planes), 8)

    def test_landed_planes_do_not_fly_on(self):
        with tempfile.TemporaryDirectory() as d:
            s = source(d, near=200); at = lambda hex, north: {"hex": hex, "t": "B738", "lat": 42.37 + north / 69, "lon": -70.97, "alt_baro": 3000, "gs": 100, "track": 0}
            self.look(s, 1000, [at("by", 5), at("off", 100)]); self.assertEqual({p["hex"] for p in s.state.planes}, {"by", "off"})
            self.look(s, 1012, []); self.assertEqual({p["hex"] for p in s.state.planes}, {"off"})

    def test_a_heads_up_and_then_in_view(self):
        with tempfile.TemporaryDirectory() as d:
            s = source(d, view=["E"], near=8)
            def at(sec): return {"hex": "big", "t": "A388", "lat": 41.4 + 480 * 1.15078 / 69.09 * sec / 3600, "lon": -70.6, "alt_baro": 38000, "gs": 480, "track": 0}
            wide = self.look(s, 1000, [at(0)]); self.assertEqual(s.state.alerts, [])           # one look proves nothing
            close = self.look(s, 1012, []); self.assertGreater(wide, close)                      # not in the close look: it goes on in our head
            (scene, p, *_), = s.state.alerts; self.assertEqual(scene, "coming"); self.assertAlmostEqual(p["nearest"]["at"], 1435, delta=45); self.assertAlmostEqual(p["nearest"]["miles"], 19, delta=1.5); self.assertLess(p["coming"], p["nearest"]["at"])
            self.look(s, 1024, []); self.assertEqual(len(s.state.alerts), 1)
            s.state.alerts.clear(); self.look(s, 1400, [at(400)]); self.assertEqual([(a[0], a[1]["why"]) for a in s.state.alerts], [("rare", "A380 in view")]); self.assertNotIn("coming", s.state.planes[0])
            s.rest(); self.assertEqual((s.wide, s.expected), ((0, []), {}))

    def test_settings_from_before(self):
        with tempfile.TemporaryDirectory() as d:
            json.dump({"lat": 42, "lon": -71}, open(d + "/config.json", "w")); json.dump({"radius": 15, "kinds": {"jet": True, "x": 1}}, open(d + "/settings.json", "w"))
            was, server.DATA = server.DATA, d
            try:
                s = server.Wall().settings; self.assertEqual((s["near"], s["radius"], s["kinds"]["jet"], s["kinds"]["small"], "x" in s["kinds"]), (200, 150, True, False, False))
                json.dump({"radius": 60, "near": 5}, open(d + "/settings.json", "w")); s = server.Wall().settings; self.assertEqual((s["near"], s["radius"]), (5, 60))
            finally:
                server.DATA = was


class Sky(unittest.TestCase):
    def test_types_by_the_name_everybody_knows(self):
        for code, said, name in (("B738", "BOEING 737-800", "B737-800"), ("B38M", None, "B737 MAX 8"), ("A320", None, "A320"), ("A388", None, "A380"), ("E75L", "EMBRAER ERJ-170-200 (long wing)", "E175"), ("E290", None, "E190-E2"), ("CRJ7", None, "CRJ-700"),
                                 ("M20P", None, "Mooney M20"), ("C172", None, "Cessna 172"), ("GLF4", None, "Gulfstream IV"), ("EC45", None, "Airbus H145 heli"),
                                 ("X", "BOEING 737-800", "B737-800"), ("X", "AIRBUS A-321neo", "A321neo"), ("X", "Airbus  A220-300 ", "A220-300"), ("X", "EMBRAER ERJ-145", "E145"),      # not in the list: what the radar says
                                 ("X", "BOEING", "BOEING"), ("X", "BOEING E-3 Sentry", "BOEING E-3 Sentry"), ("X", "AIRBUS HELICOPTERS EC-145", "AIRBUS HELICOPTERS EC-145"), ("X", "EMBRAER EMB-505 Phenom 300", "EMBRAER EMB-505 Phenom 300"),
                                 ("X", "CESSNA 421 Golden Eagle", "CESSNA 421 Golden Eagle"), ("C421", None, "C421"), ("C421", " ", "C421"), (None, None, None)):
            self.assertEqual(planes.name(code, said), name)
        self.assertTrue(all(planes.NAMES.values()))

    def test_another_code_for_an_airport(self):
        self.assertEqual(server.codes({" jfk": "nyc ", "LHR": "LHR", "TOOLONG": "X", "BOS": "B", "CDG": "PAR", "DCA": None, "SFO": "FOUR", "": "ABC"}), {"JFK": "NYC", "CDG": "PAR"})
        for wrong in (None, [], "JFK=NYC", {}): self.assertEqual(server.codes(wrong), {})
        d = {"from": LHR, "to": JFK, "miles": 3}; out = server.renamed(d, {"JFK": "LHR", "LHR": "JFK"})      # a swap doesn't go round in circles
        self.assertEqual((out["from"]["code"], out["to"]["code"], out["to"]["city"]), ("JFK", "LHR", "New York")); self.assertEqual((d["from"], d["to"]), (LHR, JFK)); self.assertEqual(JFK["code"], "JFK")
        self.assertEqual(server.renamed({"rows": [], "code": "JFK"}, {"JFK": "NYC"})["code"], "NYC")
        for same in ({"from": None, "to": None}, {}, {"code": "48213907", "wifi": "x"}, {"from": {"code": None}}): self.assertEqual(server.renamed(same, {"JFK": "NYC", "48213907": "X"}), same)
        for a, b in (("WWW", "MMM"), ("WMW", "WWW")):       # the widest there can be still fits
            c = Canvas(); scenes.draw("overhead", c, 0, server.renamed({"from": LHR, "to": JFK, "miles": 3, "bearing": 0, "type_name": "A380"}, {"LHR": a, "JFK": b}), None)
            self.assertEqual([y for y in range(H) for x in range(W - scenes.M, W) if c.img.getpixel((x, y)) != (0, 0, 0)], [], (a, b))

    def test_a_made_up_callsign_is_none(self):
        for said in ("00000000", "0", "????????", "@@@@@@@@", "--------", "11111111", "12345678", "0-0", "  ", "", None):
            self.assertIsNone(planes.callsign(said), said)
        for said in ("BAW117 ", "N20689", "RCH285", "N1", "1200", "AAL1111"):
            self.assertEqual(planes.callsign(said), said.strip())

    def test_geo(self):
        self.assertAlmostEqual(miles(JFK["lat"], JFK["lon"], LHR["lat"], LHR["lon"]), 3451, delta=20)
        self.assertAlmostEqual(bearing(43, -70, 44, -70), 0, delta=.1)
        self.assertTrue(on_the_way(LHR, JFK, 43.8, -69.9)); self.assertFalse(on_the_way(JFK, {"lat": 25.8, "lon": -80.3}, 47, -60))
        self.assertAlmostEqual(flown(LHR, JFK, JFK["lat"], JFK["lon"]), 1, delta=.001)

    def test_only_what_is_over_the_house_and_home_stays_private(self):
        with tempfile.TemporaryDirectory() as d:
            s, asked = source(d), []
            async def get(url, **k):
                asked.append(url)
                return {"ac": [{"hex": "a1", "flight": "BAW117 ", "t": "B77W", "alt_baro": 36000, "lat": 42.42, "lon": -70.95, "gs": 480, "track": 230},
                               {"hex": "a2", "alt_baro": "ground", "lat": 42.37, "lon": -70.97}, {"hex": "a3", "alt_baro": 9000, "lat": 42.92, "lon": -70.97},
                               {"hex": "a4", "t": "K35R", "dbFlags": 1, "flight": "PINE51", "alt_baro": 20000, "lat": 42.38, "lon": -71.0}]}
            async def route(cs): return {"number": "BA117", "callsign": "BAW117", "airline": "British Airways", "icao": "BAW", "from": LHR, "to": JFK}
            async def airline(i): return None
            s.get, s.route, s.airline = get, route, airline
            asyncio.run(s.sky())
            self.assertEqual([p["hex"] for p in s.state.planes], ["a1", "a4"])
            self.assertNotIn("been", s.state.planes[0])
            self.assertEqual([a[1]["why"] for a in s.state.alerts], ["777 in view", "Military overhead"])
            self.assertNotIn("42.37/", asked[0]); self.assertIn("lat/42.362/lon/-71.0079/", asked[0])
            asyncio.run(s.sky()); self.assertEqual(len(s.state.alerts), 2)

    def test_asks_less_often_when_a_service_says_no(self):
        self.assertEqual([Sources.pause(12, n) for n in (0, 1, 2, 3, 4, 6, 50)], [12, 12, 12, 24, 48, 192, 600]); self.assertEqual(Sources.pause(3600, 9), 3600); self.assertEqual(Sources.pause(300, 1), 20)

    def test_weather_is_kept_through_a_restart_and_a_hiccup(self):
        with tempfile.TemporaryDirectory() as d:
            s = source(d); s.cfg["ha"] = {"weather": "weather.home"}
            answers = [{"state": "cloudy", "attributes": {"temperature": 45}}, {"state": "unavailable", "attributes": {}}]
            async def ha(e): return answers.pop(0)
            s.ha = ha
            asyncio.run(s.sky_report()); self.assertEqual(s.state.weather["temp"], 45)
            with self.assertRaises(ValueError): asyncio.run(s.sky_report())
            self.assertEqual(s.state.weather["sky"], "cloudy"); self.assertEqual(source(d).state.weather["temp"], 45)

    def test_a_plane_is_news_once(self):
        with tempfile.TemporaryDirectory() as d:
            s = source(d); p = lambda h, m=1, told=False: {"hex": h, "miles": m, "told": told}
            look = lambda *planes: (setattr(s.state, "planes", list(planes)), s.newcomers())
            look(p("a")); self.assertEqual(s.state.alerts, [])
            look(p("a"), p("b", told=True), p("c"), p("d")); look(p("a"), p("e")); self.assertEqual([a[1]["hex"] for a in s.state.alerts], ["c"])
            s.state.alerts.clear(); s.settings["show"]["new_plane"] = False; look(p("f")); self.assertEqual(s.state.alerts, [])

    def test_right_leg_of_a_route(self):
        TPA, RDU = {"code": "TPA", "lat": 27.98, "lon": -82.53}, {"code": "RDU", "lat": 35.88, "lon": -78.79}
        r = {"from": TPA, "to": RDU, "legs": [[TPA, RDU], [RDU, BOS]]}
        self.assertEqual(Sources.leg(r, 41.9, -71.3)["from"]["code"], "RDU"); self.assertEqual(Sources.leg(r, 30.0, -81.6)["to"]["code"], "RDU"); self.assertIsNone(Sources.leg(r, 47.6, -122.3))
        far = {"legs": [[TPA, JFK]]}; self.assertIsNone(Sources.leg(far, 42.4, -71.0, 1000)); self.assertIsNotNone(Sources.leg(far, 41.1, -73.3, 12000)); self.assertIsNotNone(Sources.leg(r, 42.4, -71.0, 1000))

    def test_there_and_back_again_shows_the_way_it_flies(self):
        DSM, MSP = {"code": "DSM", "lat": 41.53, "lon": -93.66}, {"code": "MSP", "lat": 44.88, "lon": -93.22}
        r = {"from": MSP, "to": DSM, "legs": [[MSP, DSM], [DSM, MSP]]}
        way = lambda *a: "-".join(Sources.leg(r, *a)[k]["code"] for k in ("from", "to"))
        self.assertEqual(way(41.93, -93.71, 12750, 357.7, 2000), "DSM-MSP")     # just left, still turning
        self.assertEqual(way(41.93, -93.36, 8000, 30, -1200), "MSP-DSM")          # coming down, turned away to line up
        self.assertEqual([way(43.2, -93.4, 34000, t, 0) for t in (30, 210)], ["DSM-MSP", "MSP-DSM"])
        self.assertEqual(way(43.2, -93.4, 34000), "MSP-DSM")                     # nothing to go by: the first

    def test_friend_in_that_plane(self):
        with tempfile.TemporaryDirectory() as d:
            s = source(d); s.state.people = [{"who": "Sarah", "callsign": "DAL225", "from": LHR, "to": JFK}]
            p = {"hex": "x", "callsign": "DAL225", "reg": None, "type": "A339", "miles": 2, "bearing": 10, "alt": 30000, "squawk": None, "military": False}
            s.notice(p, False); s.notice(p, False)
            self.assertEqual([(a[0], a[1]["who"]) for a in s.state.alerts], [("friend_overhead", "Sarah")])


class AtTheAirport(unittest.TestCase):
    def plane(self, callsign, away, alt, climb=0, **k):
        return {"hex": callsign.lower(), "flight": callsign + " ", "t": "E75L", "lat": 42.3643 + away / 69.1, "lon": -71.0052, "alt_baro": alt, "gs": 140, "baro_rate": climb, **k}

    def test_the_radar_sees_them_land_and_leave(self):
        with tempfile.TemporaryDirectory() as d:
            s = source(d); a, t0 = s.airport, time.time() - 1200
            self.assertEqual((a.near["code"], a.here["code"]), ("BOS", "BOS"))
            look = lambda sec, *planes: a.watch(list(planes), t0 + sec)
            look(0, self.plane("JIA5918", 9, 2800, -700), self.plane("ASH6136", 0.3, "ground"), self.plane("N123AB", 1, 900, -500), self.plane("UAL53", 2, 30000), self.plane("EDV5399", 6, 1700, -800), self.plane("SWA1", 1, "ground"))
            self.assertEqual([x["callsign"] for x in a.landing], ["EDV5399", "JIA5918"])
            look(120, self.plane("JIA5918", 0.4, "ground"), self.plane("ASH6136", 2, 1500, 2200), self.plane("EDV5399", 1.5, 500, -700), self.plane("SWA1", 1, "ground"), self.plane("MXY606", 4, 2500, 2000))
            look(150, self.plane("JIA5918", 0.4, "ground")); look(240); look(250)
            self.assertEqual([m["callsign"] for m in a.moves("in", 9999)], ["JIA5918", "EDV5399"]); self.assertEqual([m["callsign"] for m in a.moves("out", 9999)], ["ASH6136", "MXY606"])
            a.fill()
            self.assertEqual([(r["title"], r["flight"], r["status"]) for r in s.state.airport["in"]], [("American", "AA5918", "LANDED"), ("Delta", "DL5399", "LANDED")])
            self.assertEqual([r["title"] for r in s.state.airport["out"]], ["United", "Breeze"])
            s.settings["airport"] = "JFK"; self.assertEqual(a.moves("in", 9999), []); self.assertEqual(a.here["city"], "New York")

    def test_the_timetable_gives_names_and_what_is_next(self):
        with tempfile.TemporaryDirectory() as d:
            s, now = source(d), time.time(); a = s.airport
            iso = lambda minutes: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now + 60 * minutes))
            def out(n, city, plan, due, **k): return {"fa_flight_id": n, "ident": n, "ident_icao": n, "ident_iata": n.replace("JIA", "OH"), "operator_icao": n[:3], "codeshares_iata": ["AA" + n[3:]], "scheduled_out": iso(plan), "estimated_out": iso(due),
                                                      "destination": {"city": city}, "origin": {"timezone": "America/New_York"}, "gate_origin": "10", "cancelled": False, **k}
            pages = {"out": [out("JIA1", "Washington", -30, -30), out("JIA2", "Philadelphia", 10, 70), out("SWA3", "Baltimore", 20, 20), out("JIA4", "Charlotte", 90, 90, cancelled=True), out("JIA5", "Miami", 100, 100), out("JIA6", "Dallas", 200, 200)],
                     "in": [{"fa_flight_id": "x", "ident_icao": "EDV9", "ident_iata": "9E9", "operator_icao": "EDV", "codeshares_iata": ["AF1", "DL9"], "scheduled_in": iso(-10), "estimated_in": iso(-5), "origin": {"city": "New York"}, "registration": "N9"}, {"ident": "bad"}]}
            asked = []
            class Reply:
                status = 200
                def __init__(self, side): self.side = side
                async def __aenter__(self): return self
                async def __aexit__(self, *x): pass
                def raise_for_status(self): pass
                async def json(self, content_type=None): return {"total_cost": cost[0]} if self.side == "usage" else {"scheduled_arrivals" if self.side == "in" else "scheduled_departures": pages[self.side]}
            class Http:
                def get(self, url, params, headers):
                    if url.endswith("/account/usage"): self.params = params; return Reply("usage")
                    asked.append(url); return Reply("in" if "arrivals" in url else "out")
            cost = [0.005]
            s.http = Http()
            self.assertEqual(asyncio.run(a.timetable()), "no key yet"); self.assertEqual(asked, [])
            self.assertIn("doesn't look", asyncio.run(a.connect("x"))); self.assertIsNone(asyncio.run(a.connect("k" * 32))); self.assertEqual(os.stat(a.path).st_mode & 0o777, 0o600)
            for _ in range(4): asyncio.run(a.timetable())
            self.assertEqual([u.split("/")[-3:] for u in asked], [["KBOS", "flights", "scheduled_departures"], ["KBOS", "flights", "scheduled_arrivals"]]); self.assertEqual(a.used(), 2)
            a.watch([self.plane("JIA1", 3, 2000, 1500), self.plane("EDV9", 0.2, "ground", r="N9")], now - 700); a.watch([self.plane("XXX9", 0.2, "ground", r="N9")], now - 600)
            a.db.execute("insert into moves values('BOS','in',?,'EDV9','N9','E75L')", (now - 300,)); a.fill()
            o, i = s.state.airport["out"], s.state.airport["in"]
            self.assertEqual([(r["title"], r["flight"], r["status"]) for r in o], [("Washington", "AA1", "DEPARTED"), ("Baltimore", "SWA3", "ON TIME"), ("Philadelphia", "AA2", "DELAYED"), ("Charlotte", "AA4", "CANCELLED"), ("Miami", "AA5", "ON TIME")])
            self.assertEqual(o[1]["gate"], "GATE 10"); self.assertEqual([(r["title"], r["flight"], r["status"]) for r in i], [("New York", "DL9", "LANDED")])
            # a restart keeps it, another airport has its own, and the allowance is never passed
            b = source(d).airport; self.assertEqual((b.used(), len(b.times()["out"])), (2, 6))
            a.table["used"] = airport.MOST; asyncio.run(a.ask("out")); self.assertEqual(len(asked), 2)
            # FlightAware's own count holds when it is higher, also after ours was lost; a lower one (it lags behind) changes nothing
            a.table.update(used=2, checked=0); asyncio.run(a.compare()); self.assertEqual((a.used(), s.http.params["all_keys"], s.http.params["start"][-3:]), (2, "true", "-01"))
            cost[0] = 4.5; asyncio.run(a.compare()); self.assertEqual(a.used(), 2); a.table = {}; asyncio.run(a.timetable()); self.assertEqual((a.used(), len(asked)), (900, 2))
            a.table = {**b.table, "asked": {"in": now, "out": now}}
            self.assertEqual(a.about("JIA6", None), {"number": "AA6", "icao": "AAL", "airline": "American"}); self.assertEqual((a.about("XXX1", None), a.about(None, None)), ({}, {}))
            next(x for x in a.table["out"] if x["number"] == "AA6")["code"] = "DFW"; x = a.about("JIA6", None); self.assertEqual((x["from"]["code"], x["to"]["code"]), ("BOS", "DFW"))
            s.settings["airport"] = "JFK"; self.assertEqual(a.times(), {})

    def test_a_plane_that_flies_past_takes_longer(self):
        with tempfile.TemporaryDirectory() as d:
            def eta(track):
                a = source(d).airport; a.watch([self.plane("JIA7", 6, 2000, -500, track=track)]); return a.landing[0]["eta"] - time.time()
            self.assertTrue(eta(180) < eta(270) < eta(0))

    def test_a_whole_month_of_questions(self):
        with tempfile.TemporaryDirectory() as d:
            a = source(d).airport
            for pages, days in ((2, 31), (2, 30), (2, 28), (4, 31)):
                month = {31: 12, 30: 11, 28: 2}[days]
                t, end, log = datetime.datetime(2026, month, 1).timestamp(), datetime.datetime(2026, month, days, 23, 59).timestamp(), []
                a.used = lambda: sum(n for _, _, n in log)
                a.table = {"airport": "BOS", "asked": {"out": t - 9e4, "in": t - 9e4}, "whole": {}, "pages": {}}
                while t < end:
                    turn = a.turn(t)
                    if turn:
                        side, most = turn
                        log.append((t, side, pages if most > 1 else 1)); a.table["asked"][side] = t
                        if most > 1: a.table["whole"][side], a.table["pages"][side] = str(datetime.datetime.fromtimestamp(t).date()), pages
                    t += 60
                at = {s: [x for x, y, _ in log if y == s] for s in ("out", "in")}
                wait = {s: max(b - a for a, b in zip(v, v[1:]) if b - a < 3e4) / 60 for s, v in at.items()}
                print(f"{days} days, {pages} pages a morning each way: {a.used()} questions, ${a.used() * .005:.2f}; longest wait by day: departures {wait['out']:.0f} min, arrivals {wait['in']:.0f} min")
                self.assertLessEqual(a.used(), airport.MOST); self.assertLessEqual(wait["out"], 62); self.assertTrue({datetime.datetime.fromtimestamp(x).hour for x, _, _ in log} <= set(range(7, 21)))
                self.assertEqual(len({datetime.datetime.fromtimestamp(x).date() for x, _, n in log if n > 1}), days)

    def test_what_the_timetable_drops_leaves_the_board_but_keeps_its_name(self):
        with tempfile.TemporaryDirectory() as d:
            s, now = source(d), time.time(); a = s.airport; a.key = "k"
            flight = lambda n, minutes: {"fa_flight_id": n, "ident_icao": n, "ident_iata": n, "operator_icao": "AAL", "scheduled_out": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now + 60 * minutes)), "destination": {"city": "To " + n}}
            said = [flight(f"AAL{i}", 10 + 10 * i) for i in range(20)]
            class Reply:
                status = 200
                def __init__(self, n): self.n = n
                async def __aenter__(self): return self
                async def __aexit__(self, *x): pass
                def raise_for_status(self): pass
                async def json(self, content_type=None): return {"num_pages": -(-min(len(said), 15 * self.n) // 15), "scheduled_departures": said[:15 * self.n]}
            class Http:
                def get(self, url, params, headers): return Reply(int(params["max_pages"]))
            s.http = Http()
            asyncio.run(a.ask("out", 4)); self.assertEqual((a.used(), a.table["pages"]["out"], len(a.table["out"])), (2, 2, 20))
            del said[1]; asyncio.run(a.ask("out")); a.fill()
            self.assertEqual((a.used(), [x["id"] for x in a.table["out"] if x.get("gone")]), (3, ["AAL1"]))       # 19 is further off than this page: still on
            self.assertEqual([r["title"] for r in s.state.airport["out"]], ["To AAL0", "To AAL2", "To AAL3", "To AAL4", "To AAL5"]); self.assertEqual(a.planned("out", {"callsign": "AAL1", "at": now})["city"], "To AAL1")

    def test_the_radar_is_asked_once_a_second(self):
        with tempfile.TemporaryDirectory() as d:
            s, times = source(d), []
            async def get(url, **k): times.append(time.monotonic()); return {}
            s.get = get
            async def both(): await asyncio.gather(s.radar("a"), s.radar("b"))
            asyncio.run(both()); self.assertGreater(times[1] - times[0], 1.2)

    def test_the_radar_gets_its_rest_when_it_says_no(self):
        def no(status, **headers): return aiohttp.ClientResponseError(None, (), status=status, headers=headers)
        soon = lambda sec: time.strftime("%a, %d %b %Y %H:%M:%S GMT", time.gmtime(time.time() + sec))
        for headers, least, most in (({}, 0, 0), ({"Retry-After": "40"}, 40, 40), ({"Retry-After": soon(90)}, 88, 91), ({"Retry-After": "99999"}, 3600, 3600), ({"Retry-After": "soon"}, 0, 0), ({"Retry-After": "-5"}, 0, 0)):
            self.assertTrue(least <= Sources.retry_after(no(429, **headers)) <= most, headers)
        self.assertEqual(Sources.retry_after(TimeoutError()), 0)
        with tempfile.TemporaryDirectory() as d:
            s, asked, says = source(d), [], [None]
            async def get(url, **k):
                asked.append(url)
                if says[0]: raise says[0]
                return {}
            s.get = get
            def ask():
                s.radar_last = -9
                try: asyncio.run(s.radar("x")); return "ok"
                except Exception as e: return s.trouble(e)
            rests = []
            for says[0] in [no(429)] * 8:
                n = len(asked); self.assertEqual(ask(), "HTTP 429"); self.assertRegex(ask(), r"^HTTP 429, asking again in \d+ s$"); self.assertEqual(len(asked), n + 1)      # the second time nobody was asked
                rests.append(s.radar_rest - time.monotonic()); s.radar_rest = 0
            self.assertTrue(all(least - 1 <= r <= least + 5 for r, least in zip(rests, (10, 20, 40, 80, 160, 320, 600, 600))), rests)
            says[0] = no(429, **{"Retry-After": "300"}); s.radar_no = 0; ask(); self.assertTrue(299 <= s.radar_rest - time.monotonic() <= 305)
            s.radar_rest = 0; says[0] = None; self.assertEqual((ask(), s.radar_no), ("ok", 0))
            says[0] = no(404); self.assertEqual((ask(), ask(), s.radar_no), ("HTTP 404", "HTTP 404", 0))      # that plane isn't known: no reason to stop asking about others

    def test_the_planes_fly_on_while_the_radar_says_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            s, now, real = source(d, radius=20), [time.time()], time.time; self.addCleanup(setattr, time, "time", real); time.time = lambda: now[0]
            sky = {"ac": [{"hex": "a", "t": "B738", "alt_baro": 30000, "lat": 42.40, "lon": -70.97, "gs": 400, "track": 0}, {"hex": "b", "t": "B738", "alt_baro": 1500, "baro_rate": -700, "lat": 42.37, "lon": -71.0, "gs": 140, "track": 180}]}
            async def fine(path): return sky
            async def busy(path): raise aiohttp.ClientResponseError(None, (), status=429)
            s.radar = fine; asyncio.run(s.do("planes", s.sky)); far = lambda: {p["hex"]: p["miles"] for p in s.state.planes}
            first, seen = far(), s.store.counts()["today"]; self.assertEqual((set(first), s.state.health["planes"]["ok"]), ({"a", "b"}, True))
            s.radar = busy; now[0] += 60; self.assertFalse(asyncio.run(s.do("planes", s.sky)))
            self.assertAlmostEqual(far()["a"] - first["a"], 400 * 1.15078 / 60, delta=.1); self.assertEqual((set(far()), s.state.health["planes"]["note"], s.store.counts()["today"]), ({"a"}, "HTTP 429", seen))      # the one that was landing isn't kept in the air
            now[0] += 130; asyncio.run(s.do("planes", s.sky)); self.assertEqual(far(), {})
            s.radar = fine; self.assertTrue(asyncio.run(s.do("planes", s.sky))); self.assertEqual(set(far()), {"a", "b"})

    def test_a_copy_borrows_the_planes_and_asks_nobody(self):
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as e:
            real, copy, asked = source(d, radius=150, near=200), source(e, radius=150, near=200), []
            plane = lambda h, lat, **k: {"hex": h, "t": "B738", "flight": h.upper() + "1 ", "alt_baro": 30000, "lat": lat, "lon": -70.97, "gs": 400, "track": 90, **k}
            async def radar(path): return {"ac": [plane("a", 42.4)] if real.wide[0] else [plane("a", 42.4), plane("far", 43.9)]}
            async def get(url, **k): asked.append(url); return json.loads(json.dumps(real.looks()))
            real.radar, copy.get, copy.cfg["planes_from"] = radar, get, "https://wall.example.com/"
            for _ in range(2): asyncio.run(real.sky()); asyncio.run(copy.sky())
            self.assertEqual(sorted(p["hex"] for p in real.state.planes), ["a", "far"]); self.assertEqual([p["hex"] for p in copy.state.planes], [p["hex"] for p in real.state.planes])
            self.assertEqual(set(asked), {"https://wall.example.com/api/radar"})
            self.assertEqual([len(asyncio.run(copy.radar("v2/callsign/" + c))["ac"]) for c in ("FAR1", "XXX9")], [1, 0]); self.assertEqual(len(asked), 2)
            self.assertNotIn("42.37", json.dumps({**real.looks(), "ac": [], "wide": []}))
            real.near = (time.time() - 999, []); self.assertFalse(asyncio.run(copy.do("planes", copy.sky))); self.assertEqual(copy.state.planes, [])      # the wall is off: nothing to borrow

    def own(self, s, public, ours, clock=[0]):
        """One look with these planes on the public radar and those at our own receiver. An exception instead of a list: it doesn't answer."""
        async def get(url, **k):
            here = url.startswith("http://receiver/"); x = ours if here else public
            if here: self.assertEqual(url, "http://receiver/tar1090/data/aircraft.json"); clock[0] += 1
            if isinstance(x, Exception): raise x
            return {"now": clock[0], "aircraft": x} if here else {"ac": x}
        async def none(*a): return None
        s.receiver, s.get, s.route, s.airline, s.radar_last, s.radar_rest = "http://receiver/tar1090", get, none, none, -9, 0
        ok = asyncio.run(s.do("planes", s.sky)); return ok, {p["hex"]: (p["heard"], p["ours"]) for p in s.state.planes}

    def test_our_own_receiver(self):
        up = lambda hex, north=5, **k: {"hex": hex, "type": "adsb_icao", "seen": 1, "seen_pos": 2, "t": "C172", "alt_baro": 9000, "lat": 42.37 + north / 69, "lon": -70.97, "gs": 100, "track": 0, **k}
        with tempfile.TemporaryDirectory() as d:
            s, now, real = source(d, radius=150, near=200, kinds={}), [time.time()], time.time; self.addCleanup(setattr, time, "time", real); time.time = lambda: now[0]
            def look(public, ours, later=70): now[0] += later; return self.own(s, public, ours)
            self.assertEqual(look([], [up("aaaaaa", type="mlat")]), (True, {}))                       # maybe the public radar will have it in a moment
            self.assertEqual(look([], [up("aaaaaa", type="mlat")])[1], {"aaaaaa": (True, True)})         # it doesn't: ours, and it passes every filter
            self.assertEqual(look([up("aaaaaa")], [up("aaaaaa", type="mlat")])[1], {})                  # now it does: a plane like any other
            army = up("abcdef", t="C17", dbFlags=1); self.assertEqual(look([army], [])[1], {})
            self.assertEqual(look([army], [{**army, "type": "mlat"}])[1], {"abcdef": (True, True)})      # military we hear ourselves, also when others have it
            self.assertEqual(look([], [up("abcdef", 200, type="mlat", dbFlags=1)])[1], {"abcdef": (True, True)})      # from any distance
            look([up("cccccc", 200)], [up("bbbbbb", 200), up("cccccc", 200)]); self.assertEqual(look([up("cccccc", 200)], [up("bbbbbb", 200), up("cccccc", 200)])[1], {"bbbbbb": (True, True)})      # but only what others don't have
            self.assertEqual(look([], [up("bbbbbb", 330)])[1], {})                                       # nobody can say who has it out there
            s.settings["kinds"] = {"small": True}
            s.cfg["planes_from"] = "http://wall"; real_get = s.borrow
            async def borrow(): s.near = s.wide = (now[0], []); s.reach = (35, 55)
            s.borrow = borrow; look([], [up("aaaaaa"), up("bbbbbb", 100)]); self.assertEqual(look([], [up("aaaaaa"), up("bbbbbb", 100)])[1], {"aaaaaa": (True, True), "bbbbbb": (True, False)})      # nobody asked about that far
            del s.cfg["planes_from"]; s.borrow = real_get
            both = [up("aaaaaa"), up("bbbbbb"), up("cccccc"), up("dddddd"), up("eeeeee", lat=None)]
            ours = [up("aaaaaa", type="mode_s", lat=None, lon=None), up("bbbbbb", type="tisb_icao"), up("cccccc", seen=61), up("eeeeee"), up("ffffff", alt_baro="ground")]
            self.assertEqual(look(both, ours)[1], {"aaaaaa": (True, False), "bbbbbb": (False, False), "cccccc": (False, False), "dddddd": (False, False), "eeeeee": (True, False)})
            self.assertEqual(s.state.health["receiver"]["note"], "hears 3 planes")

    def test_when_one_of_the_two_radars_is_down(self):
        up = lambda hex: {"hex": hex, "type": "adsb_icao", "seen": 1, "t": "B738", "alt_baro": 30000, "lat": 42.4, "lon": -70.97, "gs": 0, "track": 0}
        with tempfile.TemporaryDirectory() as d:
            s, now, real = source(d, radius=20), [time.time()], time.time; self.addCleanup(setattr, time, "time", real); time.time = lambda: now[0]
            def look(public, ours, later=12): now[0] += later; return self.own(s, public, ours)
            self.assertEqual(look([up("aaaaaa")], [up("aaaaaa")]), (True, {"aaaaaa": (True, False)}))
            self.assertEqual(look([up("aaaaaa")], TimeoutError()), (True, {"aaaaaa": (True, False)}))       # no flicker
            self.assertFalse(s.state.health["receiver"]["ok"]); self.assertEqual(look([up("aaaaaa")], TimeoutError(), 60), (True, {"aaaaaa": (False, False)}))
            self.assertEqual(look(TimeoutError(), [up("bbbbbb")], 200), (False, {"bbbbbb": (True, False)}))      # the public one is long gone: ours goes on, and says nothing about who else has it
            self.assertEqual(look(TimeoutError(), TimeoutError(), 200), (False, {}))
            # what we hear goes before what we reckon, and a plane that landed is gone
            look([up("aaaaaa")], []); fast = {**up("aaaaaa"), "gs": 400}; look([fast], [])
            look(TimeoutError(), [{**up("aaaaaa"), "alt_baro": 1200}], 60); self.assertEqual([(p["alt"], round(p["miles"])) for p in s.state.planes], [(1200, 2)])
            self.assertEqual(look(TimeoutError(), [{**up("aaaaaa"), "alt_baro": "ground"}]), (False, {}))
            s.own_clock = 5
            async def stuck(url, **k): return {"now": 5, "aircraft": [up("aaaaaa")]}
            s.get = stuck; self.assertTrue(asyncio.run(s.do("receiver", s.listen))); now[0] += 11      # twice the same list is only trouble when it lasts
            self.assertFalse(asyncio.run(s.do("receiver", s.listen))); self.assertEqual(s.state.health["receiver"]["note"], "Stopped")

    def test_the_signal_is_of_this_moment(self):
        with tempfile.TemporaryDirectory() as d:
            s, now, real = source(d), [time.time()], time.time; self.addCleanup(setattr, time, "time", real); time.time = lambda: now[0]
            def listen(later, *planes):
                now[0] += later
                async def get(url, **k): return {"now": now[0], "aircraft": [{"hex": h, "type": "adsb_icao", "seen": seen, "rssi": db} for h, seen, db in planes]}
                s.receiver, s.get = "http://receiver", get; asyncio.run(s.do("receiver", s.listen)); return s.bars("aaaaaa")
            self.assertIsNone(s.bars("aaaaaa")); self.assertIsNone(listen(0, ("bbbbbb", 0, -5)))           # never had it
            self.assertEqual(listen(2, ("aaaaaa", 1, -12)), 3); self.assertEqual(listen(7, ("aaaaaa", 8, -12)), 3)      # a short gap
            self.assertEqual(listen(3, ("aaaaaa", 11, -12)), 0); self.assertEqual(listen(60), 0)                       # also when it is off its list
            self.assertEqual(listen(2, ("aaaaaa", 0, -24)), 1); now[0] += 9; self.assertEqual(s.bars("aaaaaa"), 1); now[0] += 7; self.assertIsNone(s.bars("aaaaaa"))       # the receiver is silent: nobody knows
            self.assertEqual(listen(1), 0); self.assertIsNone(listen(700)); listen(2, ("aaaaaa", 0, -5)); s.rest(); self.assertIsNone(s.bars("aaaaaa"))
            self.assertEqual([listen(2, ("aaaaaa", 0, -14.5 - i % 2)) for i in range(20)], [3] * 20)                   # it jumps about a line, the bars don't
            fades = [listen(2, ("aaaaaa", 0, -5 - i / 2)) for i in range(42)]; self.assertEqual((fades[-1], sorted(fades[8:], reverse=True)), (1, fades[8:])); self.assertEqual(set(fades), {1, 2, 3, 4})
            self.assertEqual(listen(20, ("aaaaaa", 0, -5)), 4); self.assertEqual(listen(2, ("aaaaaa", 0, None)), 4)      # back at once, and a receiver that doesn't say how strong

    def test_late_answers_and_a_clock_set_back(self):
        with tempfile.TemporaryDirectory() as d:
            s, now, real = source(d), [time.time()], time.time; self.addCleanup(setattr, time, "time", real); time.time = lambda: now[0]
            def listen(clock, *seen):
                async def get(url, **k): return {"now": clock, "aircraft": [{"hex": "aaaaaa", "type": "adsb_icao", "seen": x} for x in seen]}
                s.receiver, s.get = "http://receiver", get; self.assertTrue(asyncio.run(s.do("receiver", s.listen))); return s.bars("aaaaaa")
            self.assertEqual([listen(100, 0), listen(111, 11), listen(108, 8)], [4, 0, 0]); self.assertEqual(s.own_clock, 111)      # overtaken by a newer one
            self.assertEqual(listen(50, 0), 4); self.assertEqual(s.own_clock, 50)                 # the receiver's own clock was set back
            now[0] -= 3600; self.assertIsNone(s.bars("aaaaaa")); self.assertIsNone(listen(52))    # ours was: it is not heard until it really is
            now[0] += 3600; self.assertIsNone(listen(53.5)); self.assertEqual(listen(54, 1), 4)

    def test_looking_often_makes_no_plane_ours(self):
        up = {"hex": "aaaaaa", "type": "adsb_icao", "seen": 1, "t": "C172", "alt_baro": 9000, "lat": 42.44, "lon": -70.97, "gs": 0, "track": 0}
        with tempfile.TemporaryDirectory() as d:
            s, now, real = source(d, radius=150, near=200, kinds={}), [time.time()], time.time; self.addCleanup(setattr, time, "time", real); time.time = lambda: now[0]
            self.own(s, [], [])
            look = lambda later, ours: (now.__setitem__(0, now[0] + later), self.own(s, [], ours))[1][1]
            def between(ours):
                async def get(url, **k): return {"now": s.own_clock + .5, "aircraft": ours}
                now[0] += 2; s.get = get; self.assertTrue(asyncio.run(s.do("receiver", s.listen)))
            between([up]); self.assertEqual(look(70, [up]), {})      # just there: the public radar may know it a moment later, so the filters count
            self.assertEqual(look(70, [up]), {"aaaaaa": (True, True)}); between([]); self.assertEqual(look(12, [up]), {"aaaaaa": (True, True)})      # and a short gap between two looks is no news either

    def test_what_was_there_at_the_start_is_no_news(self):
        up = lambda hex: {"hex": hex, "type": "adsb_icao", "seen": 1, "t": "B738", "alt_baro": 30000, "lat": 42.4, "lon": -70.97, "gs": 0, "track": 0}
        with tempfile.TemporaryDirectory() as d:
            s = source(d); news = lambda: [a[1]["hex"] for a in s.state.alerts if a[0] == "new_plane"]
            self.own(s, TimeoutError(), [up("aaaaaa")]); self.own(s, [up("aaaaaa"), up("bbbbbb")], [up("aaaaaa")]); self.assertEqual(news(), [])
            self.own(s, [up("aaaaaa"), up("bbbbbb"), up("cccccc")], []); self.assertEqual(news(), ["cccccc"])

    def test_no_receiver_is_no_trouble(self):
        with tempfile.TemporaryDirectory() as d:
            s = source(d); self.assertEqual(s.receiver, ""); self.assertTrue(asyncio.run(s.do("receiver", s.listen))); self.assertTrue(s.state.health["receiver"]["off"])

    def test_nonsense_from_the_receiver_does_no_harm(self):
        good = {"hex": "aaaaaa", "type": "mlat", "seen": 1}
        self.assertEqual([sources.heard(x) for x in (None, [], {}, {**good, "hex": 5}, {**good, "hex": "~aaaaa"}, {**good, "type": ["mlat"]}, {**good, "seen": "1"}, {**good, "seen": float("nan")})], [None] * 8)
        self.assertEqual(sources.heard({**good, "gs": "fast", "track": float("nan"), "baro_rate": 1e308, "alt_baro": True, "flight": 7, "dbFlags": 1.5, "lat": 999, "lon": 5, "t": "C17", "x": 1}), {"hex": "aaaaaa", "seen": 1, "t": "C17"})
        self.assertEqual(sources.heard({**good, "alt_baro": "ground", "lat": 1, "lon": 2}), {"hex": "aaaaaa", "seen": 1, "alt_baro": "ground", "lat": 1, "lon": 2})

    def test_the_number_on_the_ticket(self):
        f = lambda call, iata, *sold: airport.ticket({"ident_icao": call, "ident_iata": iata, "operator_icao": call[:3], "codeshares_iata": list(sold)})
        self.assertEqual([f("RPA3705", "YX3705", "AC3567", "UA3705", "LH7"), f("PDT5918", "PT5918", "AS4362", "BA1", "AA5918"), f("ENY3478", "MQ3478"), f("RPA3501", "YX3501"), f("DAL1515", "DL1515", "AF9", "AA1"), f("SKW1", "OO1", "AC5", "DL9")],
                         ["UA3705", "AA5918", "AA3478", "YX3501", "DL1515", "DL9"])

    def test_every_airport(self):
        self.assertEqual((airport.find("bos")["icao"], airport.find("nope"), airport.nearest(51.5, -.3)["code"], airport.number("JIA5918"), airport.number("RPA12")), ("KBOS", None, "LHR", "AA5918", "RPA12"))
        self.assertEqual([airport.search(q)[0]["code"] for q in ("den", "Boston", "heathrow")], ["DEN", "BOS", "LHR"]); self.assertIn("LGW", [a["code"] for a in airport.search("london")]); self.assertEqual(airport.search("x"), [])


class InTurn(unittest.TestCase):
    def test_order(self):
        self.assertEqual(order(["home", "tracked", "nope", "airport", "tracked"]), ["tracked", "airport", "coming", "overhead"]); self.assertEqual(order("x"), TURNS)

    def test_the_line_goes_round_and_nobody_waits_twice(self):
        have = {"overhead": "abc", "home": "h", "tracked": "1234"}
        items = lambda k: [Screen(k, x) for x in have.get(k, "")]
        line = Line(); self.assertEqual("".join(line.next(TURNS + ["home"], items, {"tracked": 3}).id for _ in range(12)), "ab123hca412h")
        have.clear(); self.assertIsNone(line.next(TURNS + ["home"], items, {"tracked": 3}))
        have["home"] = "h"; self.assertEqual([line.next(TURNS + ["home"], items, {"tracked": 3}).key for _ in range(3)], ["home"] * 3)

    def wall(self, d, **settings):
        old, server.DATA = server.DATA, d
        self.addCleanup(setattr, server, "DATA", old)
        json.dump({"lat": 42.37, "lon": -70.97, "airport": BOS}, open(d + "/config.json", "w")); json.dump(settings, open(d + "/settings.json", "w"))
        w = server.Wall(); w.clock = 1e6; w.drew = []; draw = w.draw
        def drew(key, began, data): w.drew.append((key, w.clock - began)); return draw(key, began, data)
        w.draw = drew
        async def ready(data): pass
        w.ready = ready
        real = self.real_time = getattr(self, "real_time", time.time)
        self.addCleanup(setattr, time, "time", real)
        time.time = lambda: w.clock
        def go(seconds, step=.25):
            """The screens that come up in that time, with how long each was there."""
            seen, end = [], w.clock + seconds
            while w.clock < end - 1e-6:
                asyncio.run(w.step())
                if not seen or seen[-1][0] != (w.now.key, w.now.id, w.now.kind): seen.append([(w.now.key, w.now.id, w.now.kind), 0])
                seen[-1][1] += step; w.clock += step
            return [(k, i, kind[0], n) for (k, i, kind), n in seen]
        return w, go

    def test_news_jumps_the_line_and_the_line_goes_on(self):
        with tempfile.TemporaryDirectory() as d:
            w, go = self.wall(d, order=["tracked", "overhead"], stay=20, show={"airport": False})
            plane = lambda h: {"hex": h, "miles": 2, "bearing": 10, "type_name": "Boeing"}
            w.state.planes, w.state.people = [plane("a"), plane("b")], [ANN]
            self.assertEqual(w.settings["order"][:3], ["tracked", "overhead", "coming"]); self.assertEqual(w.round(), 60)
            self.assertEqual(go(28), [("tracked", "Ann DL9 TODAY", "l", 20), ("overhead", "a", "l", 8)])
            w.state.alert("rare", RARE, 9); w.state.alert("favorite", plane("a"), 12); began = w.now.began
            self.assertEqual(go(21 + 12 + 5), [("favorite", "a", "n", 12), ("rare", "", "n", 9), ("overhead", "a", "l", 12), ("overhead", "b", "l", 5)])
            # what went on under the news has the time it had left, and goes on at the same place
            self.assertEqual(began, 1e6 + 20)
            # a favorite also cuts into other news, which then comes back; a screen that lost its subject doesn't
            w.state.alert("rare", RARE, 9); go(4); w.state.alert("favorite", plane("a"), 12); w.state.planes = [plane("a")]
            self.assertEqual(go(12 + 5 + 2), [("favorite", "a", "n", 12), ("rare", "", "n", 5), ("tracked", "Ann DL9 TODAY", "l", 2)])

    def test_the_clock_only_when_there_are_no_planes(self):
        with tempfile.TemporaryDirectory() as d:
            w, go = self.wall(d, stay=10, show={"airport": False, "home": False}); plane = lambda h, **k: {"hex": h, "miles": 2, "bearing": 10, "type_name": "Boeing", **k}
            self.assertEqual(go(30), [("home", "", "l", 30)])                                # nothing else: it stays, whatever an old switch said
            w.state.planes = [plane("a"), plane("b")]; self.assertEqual(go(40), [("overhead", "a", "l", 10), ("overhead", "b", "l", 10)] * 2)      # it makes way at once
            w.state.planes = []; seen = go(20); self.assertEqual(seen[-1][0], "home")
            w.state.planes = [plane("c", coming=w.clock + 300, nearest={"at": w.clock + 400, "miles": 9, "bearing": 90})]; self.assertEqual({x[0] for x in go(30)}, {"coming"})
            w.state.planes, w.state.people = [], [ANN]; go(10); self.assertEqual({x[0] for x in go(40)}, {"tracked", "home"})      # with a friend in the air they take turns

    def test_a_round_never_takes_longer_than_asked(self):
        with tempfile.TemporaryDirectory() as d:
            w, go = self.wall(d, order=["overhead", "tracked"], stay=15, round=60, show={"airport": False})
            w.state.planes = [{"hex": str(i), "miles": 2, "bearing": 10, "type_name": "Boeing"} for i in range(40)]
            w.state.people = [ANN]
            self.assertEqual((w.fit()[0], w.fit()[1]["overhead"], w.round()), (15, 3, 60))
            self.assertEqual([x[:2] for x in go(119)], [("overhead", "0"), ("overhead", "1"), ("overhead", "2"), ("tracked", "Ann DL9 TODAY")] * 2)      # the first ones, not whoever waited longest
            w.settings["round"] = 180; self.assertEqual((w.fit()[1]["overhead"], w.round()), (11, 180))
            w.state.planes = w.state.planes[:2]; self.assertEqual(w.round(), 45)                       # few planes: a short round, nobody comes twice
            # so many other screens that they fill the round by themselves
            w.state.planes = [{"hex": str(i), "miles": 2, "bearing": 10} for i in range(40)]
            w.state.people = [{"who": "A" + str(i), "number": "X1", "day": "TODAY", "sort": 0, "part": .5} for i in range(5)]
            for whole in (60, 90, 120, 180):
                for stay in (5, 15, 60):
                    w.settings.update(round=whole, stay=stay); self.assertLessEqual(w.round(), whole, (whole, stay)); self.assertGreaterEqual(w.fit()[1]["overhead"], 1)

    def test_old_news_and_what_is_already_up_is_no_news(self):
        with tempfile.TemporaryDirectory() as d:
            w, go = self.wall(d, order=["overhead"], show={"airport": False, "home": False})
            a = {"hex": "a", "miles": 1, "bearing": 1}; w.state.planes = [a]
            self.assertEqual(go(40), [("overhead", "a", "l", 40)])              # nothing else to show: it stays, without starting over
            w.state.alert("new_plane", a, 15); go(1); self.assertEqual((w.now.kind, w.state.alerts), ("live", []))
            w.state.alert("new_plane", {**a, "hex": "gone"}, 15); w.state.alerts.append(("rare", RARE, 9, w.clock - 61)); go(1); self.assertEqual((w.now.kind, w.state.alerts), ("live", []))
            b = {**a, "hex": "b"}; w.state.planes.append(b); w.state.alert("new_plane", b, 15); w.state.alert("new_plane", a, 15)
            self.assertEqual(go(16)[0], ("new_plane", "b", "n", 15)); self.assertEqual(w.now.id, "a")
            w.settings["show"]["overhead"] = False; w.settled(); go(1); self.assertEqual(w.now.key, "home")

    def test_the_wall_is_off_at_set_hours(self):
        with tempfile.TemporaryDirectory() as d:
            w, go = self.wall(d, brightness=40); self.assertFalse(w.off())          # nobody asked for it
            def at(text, a, b):
                w.settings.update(off=True, off_from=a, off_to=b); w.clock = time.mktime(time.strptime("2026-12-23 " + text, "%Y-%m-%d %H:%M")); return w.off()
            self.assertEqual([at(t, "23:00", "07:00") for t in ("22:59", "23:00", "03:00", "06:59", "07:00", "12:00")], [False, True, True, True, False, False])
            self.assertEqual([at(t, "09:00", "17:30") for t in ("08:59", "09:00", "17:29", "17:30")], [False, True, True, False])
            self.assertFalse(at("09:00", "09:00", "09:00"))
            self.assertTrue(at("10:00", "09:00", "17:30")); self.assertEqual((w.light(), w.status()["off"]), (0, True))
            w.settings["off"] = False; self.assertEqual((w.light(), w.status()["off"]), (40, False))

    def test_nobody_is_asked_while_the_wall_is_off(self):
        with tempfile.TemporaryDirectory() as d:
            w, go = self.wall(d, off=True, off_from="23:00", off_to="07:00", order=["overhead", "home"], show={"airport": False}); s = w.src; asked = []
            at = lambda text: setattr(w, "clock", time.mktime(time.strptime("2026-12-23 " + text, "%Y-%m-%d %H:%M")))
            async def job(): asked.append(w.clock); return "fine"
            nap = asyncio.sleep
            async def loop(rounds):
                t = asyncio.create_task(s.keep_doing("weather", job, 5))
                for _ in range(rounds): await nap(0)
                t.cancel()
            async def quick(seconds): w.clock += seconds; await nap(0)
            def run():
                asyncio.sleep = quick
                try: asyncio.run(loop(60))
                finally: asyncio.sleep = nap
            # all night nothing, and from 7:00 on again
            at("06:59"); s.cfg["ha"] = {"url": "", "token": ""}; first = w.clock + 60
            s.state.planes = [{"hex": "a", "miles": 1, "bearing": 1}]; s.over, s.airport.craft = True, {"": "BOS", "x": {}}
            run(); self.assertTrue(asked and first <= asked[0] <= first + 2, (asked[:2], first)); self.assertGreater(len(asked), 5)
            self.assertEqual((s.state.planes, s.over, s.airport.craft), ([], None, {}))
            at("23:30"); w.now = None; self.assertEqual(go(30), [("home", "", "l", 30)])
            w.queue = samples.make("favorite"); self.assertEqual(go(9)[0], ("favorite", "", "s", 9))          # an example still shows on the page

    def test_the_real_wall_gets_nothing_but_black_while_it_is_off(self):
        from aiohttp.test_utils import TestClient, TestServer
        with tempfile.TemporaryDirectory() as d:
            w, go = self.wall(d, off=True, off_from="00:00", off_to="23:59", brightness=40); w.clock = time.mktime((2026, 12, 23, 12, 0, 0, 0, 0, -1)); w.frame = b"\x55" * 16384
            async def run():
                old, server.wall = server.wall, w
                app = server.web.Application(middlewares=[server.guard]); app.add_routes(server.routes)
                async with TestClient(TestServer(app)) as c:
                    async def look():
                        r = await c.get("/wall?id=abc"); b = await r.content.readexactly(4 + 11 + 3 + 8 + 16384); r.close(); return b[3], b[26:]
                    self.assertEqual(await look(), (0, bytes(16384)))
                    save = lambda b: c.post("/api/settings", json=b, headers={"X-Wall": "1"})
                    r = await save({"codes": {"jfk": "nyc"}}); self.assertEqual((await r.json())["settings"]["codes"], {"JFK": "NYC"}); self.assertEqual(server.Wall().settings["codes"], {"JFK": "NYC"})
                    r = await save({"stay": 15}); self.assertEqual((await r.json())["settings"]["codes"], {"JFK": "NYC"}); r = await save({"codes": {}}); self.assertEqual((await r.json())["settings"]["codes"], {})
                    s = await (await save({"off": False, "off_from": "25:00", "off_to": "6:00"})).json(); self.assertEqual([s["settings"][k] for k in ("off", "off_from", "off_to")], [False, "00:00", "23:59"])
                    self.assertEqual(await look(), (40, b"\x55" * 16384))
                    s = await (await save({"off": True, "off_from": "11:30", "off_to": "13:00"})).json(); self.assertTrue(s["off"]); self.assertEqual(json.load(open(d + "/settings.json"))["off_from"], "11:30")
                server.wall = old
            asyncio.run(run())

    def test_the_bars_change_while_the_plane_is_up(self):
        with tempfile.TemporaryDirectory() as d:
            w, _ = self.wall(d); p = {"hex": "aaaaaa", "alt": 9000, "miles": 4, "bearing": 90, "track": 0, "heard": True}
            def last(bars): w.src.bars = lambda hex: bars; return w.canvas("overhead", w.clock, p).img.tobytes()
            self.assertEqual(len({last(n) for n in (None, 0, 1, 2, 3, 4)}), 6); self.assertNotIn("bars", p)

    def test_the_page_lists_what_the_wall_shows(self):
        plane = lambda hex, away, **k: {"hex": hex, "callsign": hex, "reg": None, "type": "B738", "kind": "airliner", "miles": away, "bearing": 90, "alt": 30000, "squawk": None, "military": False, **k}
        with tempfile.TemporaryDirectory() as d:
            w, _ = self.wall(d); s = w.settings
            sky = [plane("com0", 90, type="B77W", coming=1, nearest={"at": 5}), plane("com1", 95, type="B77W", coming=1, nearest={"at": 3})] + [plane(f"p{i}", 10 + i) for i in range(9)]
            def look(**k):
                s["show"].update({k_: v for k_, v in k.items() if k_ in s["show"]}); s.update({k_: v for k_, v in k.items() if k_ not in s["show"]})
                w.state.around = sky; w.state.planes = w.src.preview()[0]
                on = w.preview()[0]; most = w.fit()[1]["overhead"]
                self.assertEqual({p["hex"] for p in on if p["up"]}, {x.id for x in w.screens("coming") + w.screens("overhead")[:most]}); return [p["hex"] for p in on if p["up"]], {p["hex"] for p in on if p["off"]}
            up, off = look(round=120, stay=20); self.assertEqual((up[:3], off), (["com0", "com1", "p0"], set())); self.assertLess(len(up), 11)
            look(round=60); self.assertEqual(look(coming=False)[1], {"com0", "com1"}); self.assertEqual(look(coming=True, overhead=False), (["com0", "com1"], {f"p{i}" for i in range(9)}))

    def test_a_long_line_goes_to_the_wall_once(self):
        from aiohttp.test_utils import TestClient, TestServer
        with tempfile.TemporaryDirectory() as d:
            w, go = self.wall(d, order=["overhead"], show={"airport": False}, stay=60)
            w.clock = time.time(); w.state.planes = [{"hex": "a", "miles": 1, "bearing": 1, "type_name": "Boeing 787-9 Dreamliner of the longest kind", "callsign": "X1"}]
            async def run():
                old, server.wall = server.wall, w
                app = server.web.Application(middlewares=[server.guard]); app.add_routes(server.routes)
                async with TestClient(TestServer(app)) as c:
                    async def listen(query, seconds):
                        got = {"F": 0, "S": []}
                        async with c.get("/wall?id=" + query) as r:
                            async def read():
                                while True:
                                    k, n = struct.unpack("<cH", await r.content.readexactly(3)); b = await r.content.readexactly(n)
                                    if k == b"F": got["F"] += 1
                                    if k == b"S": got["S"].append(b)
                            try: await asyncio.wait_for(read(), seconds)
                            except asyncio.TimeoutError: pass
                        return got
                    began, real = w.clock, time.monotonic(); time.time = lambda: began + time.monotonic() - real
                    loop = asyncio.create_task(w.run()); await asyncio.sleep(2.3)      # past the change of screens and the moment it stands still
                    new, before = await asyncio.gather(listen("new&slides=1", 2.5), listen("old", 2.5)); loop.cancel()
                    self.assertEqual((len(new["S"]), before["S"]), (1, [])); self.assertEqual(new["S"][0][0], 1); self.assertLess(new["F"], 4); self.assertGreater(before["F"], 15)
                server.wall = old
            asyncio.run(run())

    def test_screens_change_calmly_and_only_alerts_push(self):
        plane = {**samples.make("overhead")[0][1], "hex": "a1"}; other = {**samples.make("overhead")[1][1], "hex": "b2"}
        with tempfile.TemporaryDirectory() as d:
            for style in ("fade", "cross", "dissolve", "cut"):
                w, go = self.wall(d, change=style); w.state.planes[:] = [plane, other]
                go(1); self.assertEqual(w.changes, 0)                      # there was nothing before the first one
                go(20); self.assertEqual((w.style, w.changes), (style, 0 if style == "cut" else 1))
                w.state.alert("rare", {**other, "why": "Rare plane"}, 8); go(1); self.assertEqual((w.now.key, w.style), ("rare", "cut"))
                n = w.changes; go(9); self.assertEqual((w.now.key, w.style, w.changes), ("overhead", style, n + (style != "cut")))
                time.time = self.real_time
            # halfway through a fade the page is dark, while the wall already has all of the next screen
            w, go = self.wall(d, change="fade"); w.state.planes[:] = [plane, other]
            go(5); w.now.until = 0; asyncio.run(w.step()); w.clock += .5; asyncio.run(w.step())
            self.assertEqual(w.frame, bytes(W * H * 2)); self.assertGreater(len(set(w.rest)), 10)
            w.clock += .6; asyncio.run(w.step()); self.assertIsNone(w.before); self.assertEqual(w.frame, rgb565(w.canvas(*w.last).img))

    def test_each_alert_comes_in_the_way_the_page_says(self):
        plane = {**samples.make("overhead")[0][1], "hex": "a1"}
        news = {"favorite": {**plane, "favorite": "A380"}, "rare": {**plane, "why": "Rare plane"}, "friend_overhead": {**samples.make("friend_overhead")[0][1], "hex": "a1"}}
        with tempfile.TemporaryDirectory() as d:
            for key, data in news.items():
                for way, style in (("flash", "cut"), ("push", "push"), ("calm", "dissolve")):
                    w, go = self.wall(d, change="dissolve", alerts={key: way, "x": "flash", "rare" if key != "rare" else "favorite": "loud"}); w.state.planes[:] = [plane]
                    self.assertEqual((w.settings["alerts"][key], len(w.settings["alerts"]), "loud" in w.settings["alerts"].values()), (way, 3, False))
                    go(3); w.state.alert(key, data, 15); go(2); self.assertEqual((w.now.key, w.style), (key, style))
                    bright = []
                    for _ in range(80):
                        asyncio.run(w.step()); w.clock += .05; bright.append(sum(w.frame[1::2]) > 8192 * 128)
                    ups = sum(b and not a for a, b in zip(bright, bright[1:]))
                    self.assertEqual(ups > 0, way == "flash", (key, way)); self.assertLessEqual(ups, 4)
                    time.time = self.real_time
        for d in ({"why": "First one ever here", "type_name": "A very long aircraft name that never ends at all"}, {"why": "W" * 40, "type_name": None, "bearing": None}, {"squawk": "7700", "why": "Emergency"}):      # whatever it is called
            for t in (.1, .5, 3.1, 3.3): scenes.draw("rare", Canvas(), t, {**plane, "arrives": "flash", **d}, w.logos)

    def test_an_alert_with_an_opening(self):
        plane = {**samples.make("overhead")[0][1], "hex": "a1"}
        odd = [{}, {"why": "", "type_name": None, "bearing": None, "number": None}, {"why": "W" * 60, "type_name": "A very long name that never ends at all", "who": "Zoë 😀 " * 9, "favorite": "Ü" * 40}, {"who": "😀", "favorite": "", "why": "x"}]
        self.assertEqual(set(arrivals.STYLES), set(change.OPENINGS))
        with tempfile.TemporaryDirectory() as d:
            w, go = self.wall(d, change="dissolve", alerts={"rare": "board"}); w.state.planes[:] = [plane]
            go(3); w.state.alert("rare", {**plane, "why": "Rare plane"}, 15); go(2); self.assertEqual((w.now.key, w.style), ("rare", "cut"))
            for way in change.OPENINGS:
                for scene in change.ALERTS:
                    for more in odd:
                        for t in (0, .02, .4, 1.3, 2.9, 3.99, 4.01, 9):
                            c = Canvas(); scenes.draw(scene, c, t, {**plane, "who": "Sarah", "favorite": "A380", "why": "Rare plane", "arrives": way, **more}, w.logos); self.assertTrue(c.moving or t > 4)
                light = []              # of the wall as a whole and of each quarter: it may not go up and down by a tenth more than three times in any second
                for k in range(60):
                    c = Canvas(); scenes.draw("rare", c, k / 12, {**plane, "why": "Rare plane", "arrives": way}, w.logos)
                    g = c.img.convert("L"); light.append([ImageStat.Stat(g.crop(b)).mean[0] / 255 for b in ((0, 0, 128, 64), (0, 0, 64, 32), (64, 0, 128, 32), (0, 32, 64, 64), (64, 32, 128, 64))])
                for line in zip(*light):
                    turns, low, high, up = [], line[0], line[0], None
                    for k, v in enumerate(line):
                        low, high = min(low, v), max(high, v)
                        if up is not True and v - low >= .1: turns.append(k); up, high = True, v
                        elif up is not False and high - v >= .1: turns.append(k); up, low = False, v
                        if up: low = v if v > high - .001 else low
                    self.assertLessEqual(max([sum(a <= k < a + 12 for k in turns) for a in turns] or [0]), 6, way)
            red = Canvas(); scenes.draw("rare", red, .1, {**plane, "why": "Emergency", "squawk": "7700", "arrives": "board"}, w.logos); self.assertEqual(red.img.getpixel((1, 1)), scenes.RED)

    def test_nothing_is_cut_short_in_an_opening(self):
        """Every plane we have a name for, with what we say above and below it."""
        said = []
        class Listens(Canvas):
            def text(self, x, y, text, name="helvB08", color=(255, 255, 255), anchor="l", room=None):
                said.append((x, y, draw.fit(text, name, room) if room else text)); return super().text(x, y, text, name, color, anchor, room)
        cut = set()
        for name in sorted(set(planes.NAMES.values())):
            for top in ("First one ever here", "Military overhead", "Rare plane", "A380 in view", "Your favorite"):
                for way in ("sign", "runway", "radar", "contrails"):
                    said.clear(); arrivals.STYLES[way](Listens(), 1, top, name, "Look NW, 14 mi away")
                    if any("..." in s for *_, s in said) or way == "radar" and " ".join(s for *_, s in said) != f"{top} {name} Look NW, 14 mi away" or any(y > H - 2 for _, y, _ in said): cut.add((way, name, top))
        self.assertEqual(cut, set())

    def test_the_alert_says_why_only_once(self):
        d = {**samples.make("rare")[0][1], "bearing": 315}
        with tempfile.TemporaryDirectory() as folder:
            logos = Logos(folder)
            def said(**more):
                heard = []
                class Listens(Canvas):
                    def text(self, x, y, text, *a, **k): heard.append(text); return super().text(x, y, text, *a, **k)
                    def scroll(self, x, y, room, text, *a): heard.append(text); return super().scroll(x, y, room, text, *a)
                scenes.draw("rare", Listens(), 6, {**d, **more}, logos); return heard
            for way in ("flash", *change.OPENINGS):
                self.assertNotIn("Military overhead", said(arrives=way)); self.assertTrue({"RCH285", "KC-135 Stratotanker", "US Air Force"} <= set(said(arrives=way)))
                self.assertIn("Emergency", said(arrives=way, squawk="7700", why="Emergency"))
            for way in ("push", "calm"): self.assertIn("Military overhead", said(arrives=way))

    def test_a_rare_plane_stays_live_and_has_had_its_turn(self):
        a, b = ({**samples.make("overhead")[0][1], "hex": h, "miles": 5} for h in ("a1", "b2"))
        with tempfile.TemporaryDirectory() as d:
            w, go = self.wall(d); w.state.planes[:] = [b]; go(1); w.state.planes[:] = [a, b]
            w.line.last.clear(); w.line.shown("overhead", "b2"); w.clock += 1
            w.state.alert("rare", {**a, "why": "Rare plane"}, 15); go(6); self.assertEqual(w.now.key, "rare")
            w.state.planes[0] = {**a, "miles": 2, "squawk": "7700"}; now = w.fresh(w.now)
            self.assertEqual((now["miles"], now["why"], now.get("squawk")), (2, "Rare plane", a.get("squawk"))); self.assertGreater(w.line.last["overhead", "a1"], w.line.last["overhead", "b2"])

    def test_an_alert_that_comes_back_does_not_flash_again(self):
        plane = {**samples.make("overhead")[0][1], "hex": "a1", "favorite": "A380"}
        with tempfile.TemporaryDirectory() as d:
            w, go = self.wall(d); w.state.planes[:] = [plane]; seen = []; draw = w.canvas
            w.state.alert("rare", {**plane, "why": "Rare plane"}, 15); go(13); began = w.now.began
            w.state.alert("favorite", plane, 5); self.assertEqual([x[0] for x in go(5)], ["favorite"])
            w.canvas = lambda key, began, data: seen.append((key, w.clock - began)) or draw(key, began, data)
            self.assertEqual(go(4), [("rare", "a1", "n", 4)]); self.assertGreaterEqual(min(t for k, t in seen if k == "rare"), 12.9)

    def test_the_wall_is_told_how_to_change(self):
        from aiohttp.test_utils import TestClient, TestServer
        plane = {**samples.make("overhead")[0][1], "hex": "a1"}; other = {**samples.make("overhead")[1][1], "hex": "b2"}
        with tempfile.TemporaryDirectory() as d:
            w, go = self.wall(d); w.state.planes[:] = [plane, other]
            async def run():
                old, server.wall = server.wall, w
                app = server.web.Application(middlewares=[server.guard]); app.add_routes(server.routes)
                async with TestClient(TestServer(app)) as c:
                    async def listen(query, seconds):
                        got = []
                        async with c.get("/wall?id=" + query) as r:
                            async def read():
                                while True:
                                    k, n = struct.unpack("<cH", await r.content.readexactly(3)); got.append((k.decode(), await r.content.readexactly(n)))
                            try: await asyncio.wait_for(read(), seconds)
                            except asyncio.TimeoutError: pass
                        return got
                    began, real = w.clock, time.monotonic(); time.time = lambda: began + time.monotonic() - real
                    loop = asyncio.create_task(w.run()); await asyncio.sleep(1.5)
                    async def turn(): await asyncio.sleep(.5); w.now.until = 0
                    new, before, _ = await asyncio.gather(listen("new&slides=1&changes=1", 2), listen("old&slides=1", 2), turn()); loop.cancel()
                    kinds = "".join(k for k, _ in new)
                    self.assertEqual([b for k, b in new if k == "C"], [struct.pack("<BH", 1, 1000)]); self.assertRegex(kinds, "F.*CS?F"); self.assertLess(kinds.count("F"), 5)
                    self.assertNotIn("C", [k for k, _ in before])
                server.wall = old
            asyncio.run(run())

    def test_settings_from_before_it_was_planes_only(self):
        """A file (or a page left open) from when there were Plex, arrivals at home, dimming for the TV, Santa, snow, the doorbell and picking people up: what is gone is dropped, the rest stays."""
        from aiohttp.test_utils import TestClient, TestServer
        gone = {"dim_for_tv": True, "dim_to": 0, "names": {"pat": "Pat"}, "snow": True, "lights": False, "drive": 15, "curb": 15}
        show = {"playing": True, "board": True, "started": True, "arrived": False, "santa": True, "doorbell": True, "pickup": True, "home": False}
        with tempfile.TemporaryDirectory() as d:
            w, go = self.wall(d, order=["santa", "playing", "home", "board", "overhead"], show=show, stay=25, brightness=40, **gone)
            w.cfg.update({k: {"url": "http://nowhere", "key": "x"} for k in ("tautulli", "sonarr", "radarr", "stories")})
            self.assertEqual(w.settings["order"], ["overhead", "coming", "airport", "tracked"]); self.assertEqual(set(w.settings["show"]), set(TURNS + NEWS))
            self.assertEqual(("home" in w.settings["show"], w.settings["stay"], w.light()), (False, 25, 40)); self.assertFalse(set(gone) & set(w.settings))
            go(1); json.dumps(w.status())
            async def run():
                old, server.wall = server.wall, w
                app = server.web.Application(middlewares=[server.guard]); app.add_routes(server.routes)
                async with TestClient(TestServer(app)) as c:
                    r = await c.post("/api/settings", json={**gone, "show": show, "order": ["board", "overhead"], "stay": 30}, headers={"X-Wall": "1"}); self.assertEqual(r.status, 200)
                    self.assertEqual([(await c.post("/api/show/" + k, headers={"X-Wall": "1"})).status for k in ("playing", "started", "board", "arrived", "santa", "doorbell", "pickup", "overhead")], [404] * 7 + [200])
                server.wall = old
            asyncio.run(run()); kept = json.load(open(d + "/settings.json"))
            self.assertEqual((set(kept), kept["stay"], set(kept["show"])), (set(server.DEFAULTS), 30, set(TURNS + NEWS)))

    def test_only_our_own_names(self):
        for good in ("192.168.1.20:8770", "127.0.0.1", "[fd00::1]:8770", "[::1]", "nas:8770", "localhost:8770", "NAS.local:8770", "nas.lan", "nas.home.arpa", "wall.example.com", "Wall.Example.com:443", "wall.example.com."):
            self.assertTrue(server.ours(good, ["wall.example.com"]), good)
        for bad in ("evil.com", "evil.com:8770", "192.168.1.20.evil.com", "nas.local.evil.com", "xwall.example.com", "x.wall.example.com", "evil.com#.local", "a b", "", "evil.com:8770:1", "[evil.com]", "local.", "1.2.3.4.5"):
            self.assertEqual(server.ours(bad, ["wall.example.com"]), bad == "local.", bad)

    def test_says_when_it_isnt_well(self):
        from aiohttp.test_utils import TestClient, TestServer
        with tempfile.TemporaryDirectory() as d:
            w, go = self.wall(d); w.cfg = {**w.cfg, "hosts": ["wall.example.com"]}
            async def run():
                old, server.wall = server.wall, w
                app = server.web.Application(middlewares=[server.guard]); app.add_routes(server.routes)
                async with TestClient(TestServer(app)) as c:
                    async def ask(path="/healthz", **h):
                        r = await c.get(path, headers=h); return r.status, await r.text()
                    self.assertEqual((await ask())[0], 503)                     # nothing drawn yet
                    w.drawn = time.monotonic(); self.assertEqual(await ask(), (200, "ok"))
                    w.drawn -= server.SICK + 1; self.assertEqual(await ask(), (503, "no picture for 31 s"))
                    w.drawn = time.monotonic()
                    for path in ("/", "/api/status", "/frame", "/ws", "/healthz"):
                        self.assertEqual((await ask(path, Host="evil.com:8770"))[0], 403)
                    self.assertEqual((await ask("/api/status", Host="wall.example.com"))[0], 200)
                    async with c.get("/wall?id=abc&rssi=-50&heap=90000") as r:
                        await r.content.readexactly(10)
                        self.assertEqual((await ask("/alive?id=abc&rssi=-71&heap=80000&low=70000"))[0], 200); await ask("/alive?id=nobody&rssi=1"); await ask("/alive?id=abc&rssi=x")
                        self.assertEqual([(l["signal"], l["free"], l["low"]) for l in w.status()["walls"]], [(-71, 80000, 70000)])
                server.wall = old
            asyncio.run(run())

    def test_starts_over_when_no_picture_comes(self):
        code = "import threading,time\nfrom app import server\nclass W:\n  still=lambda s: 121\nserver.watch(W(), type('E',(),{'wait':lambda s,t: time.sleep(.01)})())"
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=20, cwd=os.path.join(os.path.dirname(__file__), ".."))
        self.assertEqual((r.returncode, r.stdout), (1, "no picture for 120 seconds, starting over\n"))

    def test_an_example_doesnt_cost_the_line_its_place(self):
        with tempfile.TemporaryDirectory() as d:
            w, go = self.wall(d, order=["tracked", "airport"], stay=10)
            w.state.airport = {"in": [{"title": "A", "when": "1:00P", "status": "LANDED"}], "out": [{"title": "B", "when": "1:00P", "status": "ON TIME", "gate": "GATE 1"}]}
            w.state.people = [ANN]; w.state.planes = [{"hex": "a", "miles": 1, "bearing": 1}]; w.settings["show"]["overhead"] = True
            go(3); w.queue = samples.make("favorite")
            self.assertEqual(go(9 + 7 + 10.5 + 14), [("favorite", "", "s", 9), ("tracked", "Ann DL9 TODAY", "l", 7), ("airport", "in", "l", 10.5), ("airport", "out", "l", 14)])
            w.settings["stay"] = 60; self.assertEqual([(s.seconds, round(s.data["every"], 1)) for s in w.screens("airport")], [(60, 6.7), (60, 7.5)])


class People(unittest.TestCase):
    def test_the_time_is_on_every_screen(self):
        with tempfile.TemporaryDirectory() as d:
            for name in samples.NAMES:
                for scene, data in samples.make(name):
                    if scene in ("home", "setup"): continue
                    corner = []
                    for now in (1798049400, 1798049460):       # one minute apart, at the same moment of the screen
                        c = Canvas(); scenes.draw(scene, c, 9.9, {**data, "now": now}, Logos(d)); corner.append(c.img.crop((scenes.TOP, 0, W, 13)))
                    self.assertNotEqual(corner[0].tobytes(), corner[1].tobytes(), name)

    def test_followed_flight(self):
        with tempfile.TemporaryDirectory() as d:
            s, now = source(d), time.time()
            async def route(cs): return {"number": "DL9", "callsign": "DAL9", "airline": "Delta", "icao": "DAL", "from": LHR, "to": BOS}
            async def airline(i): return None
            async def get(url, **k): return {"ac": [{"lat": 45.5, "lon": -66.0, "alt_baro": 34000, "gs": 440, "r": "N1", "t": "A339"}]}
            s.route, s.airline, s.get = route, airline, get
            json.dump([{"id": "1", "who": "Sarah", "flight": "DL9", "date": str(datetime.date.today())}, {"who": "Old", "flight": "DL9", "date": "2020-01-01"}, {"who": "Bad"}], open(d + "/flights.json", "w"))
            asyncio.run(s.people()); self.assertEqual(len(s.state.people), 1)
            p = s.state.people[0]
            self.assertGreater(p["part"], .85); self.assertTrue(now + 1500 < p["lands"] < now + 3600)

    def test_flighty_database(self):
        with tempfile.TemporaryDirectory() as d:
            now = int(time.time()); c = sqlite3.connect(d + "/f.db")
            c.executescript("""create table Airport(id,iata,city,latitude,longitude,timeZoneIdentifier); create table Airline(id,iata); create table Profile(userId,firstName,fullName);
              create table UserFlight(flightId,userId,deleted); create table ConnectedFriendRelationship(senderUserId,receiverUserId,deleted);
              create table Flight(id,number,airlineId,departureAirportId,scheduledArrivalAirportId,equipmentTailNumber,isCancelled,departureGate,arrivalGate,arrivalBaggageBelt,deleted,
                departureScheduleGateOriginal,departureScheduleGateEstimated,departureScheduleGateActual,arrivalScheduleGateOriginal,arrivalScheduleGateEstimated,arrivalScheduleGateActual);
              insert into Airport values('b','JFK','New York',40.64,-73.78,'America/New_York'),('l','LHR','London',51.47,-0.46,'Europe/London'); insert into Airline values('d','DL');
              insert into Profile values('s','Sarah','Sarah Example'); insert into ConnectedFriendRelationship values('me','s',null),('t','me',null);
              insert into UserFlight values('1','me',null),('2','s',null),('3','s',1);""")
            f = "insert into Flight values(?,?,'d',?,?,'N1',0,'C21','7','2',null,?,?,?,?,?,null)"
            c.execute(f, ("1", "58", "b", "l", now + 7200, now + 9000, None, now + 30000, None)); c.execute(f, ("2", "59", "l", "b", now - 7200, None, now - 7000, now + 20000, now + 21800)); c.execute(f, ("3", "60", "l", "b", now, None, None, now, None)); c.commit()
            out = subprocess.run([sys.executable, "tools/flighty_sync.py", d + "/o.json", "--db", d + "/f.db"], capture_output=True, text=True); self.assertEqual(out.stdout, "2 flights, Flighty is open\n", out.stderr)
            a, b = json.load(open(d + "/o.json"))["flights"]
            self.assertEqual((a["who"], a["flight"], a["late"]), ("Sarah", "DL59", 30)); self.assertEqual((b["who"], b["flight"], b["late"], b["gate"]), ("Me", "DL58", 30, "C21"))

    def test_times(self):
        n = datetime.datetime(2026, 12, 23, 9, 0)
        self.assertEqual([when(n.replace(hour=16, minute=5), n), when(n.replace(hour=0), n), when(n + datetime.timedelta(days=1), n), when(n + datetime.timedelta(days=9), n)], ["4:05P", "12:00A", "THU", "JAN01"])


if __name__ == "__main__":
    unittest.main()
