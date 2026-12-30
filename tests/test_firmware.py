"""python -m unittest tests.test_firmware   (inside the builder image): the wall's own C++ against the server's side."""
import hashlib, os, random, re, ssl, struct, subprocess, tempfile, time, unittest
from types import SimpleNamespace as Line
from PIL import Image
from app import change, feed

HERE = os.path.dirname(__file__)
SRC = os.path.join(HERE, "..", "firmware")
FRAME = 128 * 64 * 2


class Firmware(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        cls.exe = os.path.join(cls.dir.name, "host")
        lib = os.path.join(SRC, "lib", "qrcodegen")
        flags = ["-g", "-O1", "-fsanitize=address,undefined", "-fno-sanitize-recover", "-Wall", "-I" + lib]
        subprocess.run(["gcc", *flags, "-c", os.path.join(lib, "qrcodegen.c"), "-o", cls.exe + ".qr.o"], check=True)
        subprocess.run(["g++", "-std=c++17", *flags, os.path.join(SRC, "test", "host.cpp"), *(os.path.join(SRC, "src", f) for f in ("canvas.cpp", "change.cpp", "screens.cpp", "feed.cpp", "words.cpp")), cls.exe + ".qr.o", "-o", cls.exe], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.dir.cleanup()

    def stream(self, data, seed=1, *after):
        out = os.path.join(self.dir.name, "out.raw")
        r = subprocess.run([self.exe, "stream", out, str(seed), *map(str, after)], input=data, capture_output=True)
        self.assertEqual(r.stderr, b"")
        if r.returncode:
            return r.returncode, None, None
        with open(out, "rb") as f:
            return 0, r.stdout.decode().split(), f.read()

    def test_words(self):
        self.assertEqual(subprocess.run([self.exe], capture_output=True).stdout, b"ok\n")

    def test_the_roots_are_whole_and_last(self):
        """A bad letter in one of them would leave the wall unable to reach any https:// server."""
        with open(os.path.join(SRC, "src", "roots.h")) as f:
            pem = "".join(re.findall(r'^  "(.*)\\n"', f.read(), re.M)).replace("-----BEGIN CERTIFICATE-----", "\n-----BEGIN CERTIFICATE-----\n").replace("-----END", "\n-----END").replace("-----END CERTIFICATE-----", "-----END CERTIFICATE-----\n")
        c = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        c.load_verify_locations(cadata=pem)
        names = {dict(x[0] for x in r["subject"])["commonName"]: ssl.cert_time_to_seconds(r["notAfter"]) for r in c.get_ca_certs()}
        self.assertEqual(set(names), {"ISRG Root X1", "ISRG Root X2", "Root YR", "Root YE"})
        self.assertGreater(min(names.values()), time.time() + 2 * 365 * 86400)      # time to bring out a firmware with new ones

    def test_pictures_arrive_whole_however_they_are_cut(self):
        rnd = random.Random(4)
        for seed in range(12):
            old, data, count = None, b"", 0
            new = rnd.randbytes(FRAME)
            for step in range(25):
                part = feed.picture(old, new)
                count += bool(part)
                data += part + (feed.clock(1798000000 + step, -18000) + feed.light(step * 4) + feed.message("Z", b"something newer") + feed.message("Y", b"") if step % 3 == 0 else b"")
                old, b = new, bytearray(new)
                for y in rnd.sample(range(64), rnd.choice((0, 1, 5, 64))):
                    b[y * 256 + rnd.randrange(256)] ^= 255
                new = bytes(b)
            sha = hashlib.sha256(b"x").hexdigest()
            code, said, got = self.stream(data + feed.offer("0.2.0", sha, 900000), seed)
            self.assertEqual((code, said), (0, [str(count), "1798000024", "-18000", "96", "0.2.0", sha, "900000"]))
            self.assertEqual(got, old)

    def test_small_changes_are_small(self):
        a = bytes(FRAME); b = bytearray(a); b[5 * 256 + 7] = 1
        self.assertEqual(len(feed.picture(a, bytes(b))), 3 + 8 + 256); self.assertEqual(feed.picture(a, a), b""); self.assertEqual(len(feed.picture(None, a)), 3 + 8 + FRAME)

    def test_nonsense_is_noticed_and_never_harmful(self):
        self.assertEqual(self.stream(feed.message("F", bytes(8 + 256)))[0], 3)          # says no rows, sends one
        self.assertEqual(self.stream(feed.message("F", b"abc"))[0], 3)
        rnd = random.Random(9)
        for seed in range(60):
            self.assertIn(self.stream(rnd.randbytes(6000), seed)[0], (0, 3))

    def line(self, rnd, **own):
        s = Line(**{"x": 38, "y": 40, "w": 90, "h": 11, "way": 211, "color": (176, 184, 196), "back": (0, 0, 0), "wait": 1.6, "speed": 26, **own})
        s.dots = [[rnd.random() < .5 for _ in range(s.way)] for _ in range(s.h)]
        s.bits = b"".join(int("".join("01"[d] for d in row).ljust((s.way + 7) // 8 * 8, "0"), 2).to_bytes((s.way + 7) // 8, "big") for row in s.dots)
        return s

    def with_line(self, picture, s, off):
        b, two = bytearray(picture), lambda c: struct.pack("<H", feed._565(c))
        for y in range(s.h):
            for x in range(s.w):
                b[at:at + 2] = two(s.color if s.dots[y][(off + x) % s.way] else s.back) if (at := ((s.y + y) * 128 + s.x + x) * 2) >= 0 else b""
        return bytes(b)

    def test_long_lines_slide_by_themselves(self):
        rnd = random.Random(5); picture = rnd.randbytes(FRAME)
        a, b = self.line(rnd), self.line(rnd, x=2, y=20, w=124, h=9, way=160, color=(255, 170, 20), back=(30, 34, 42), speed=13)
        for ms, going, off, off2 in ((0, 0, 0, 0), (1500, 0, 0, 0), (2620, 0, 26, 13), (1600 + 211 * 1000 // 26 + 5, 0, 0, 105), (1020, 1.6, 26, 13), (0, 1.6 + 5.02, 130, 65)):
            data = feed.picture(None, bytes(FRAME)) + feed.slides([(a, going), (b, going)]) + feed.picture(bytes(FRAME), picture)
            code, said, got = self.stream(data, ms, ms)
            self.assertEqual(code, 0); self.assertEqual(got, self.with_line(self.with_line(picture, a, off), b, off2), (ms, going))
        # one step at a time: 52 dots in two seconds, no redrawing in between
        code, said, got = self.stream(feed.slides([(a, 1.6)]) + feed.picture(None, picture), 1, 2010)
        self.assertEqual(said[0], "52")
        # when it goes, what it covered is as the server left it
        blank = bytearray(picture)
        for y in range(a.h): blank[((a.y + y) * 128 + a.x) * 2:((a.y + y) * 128 + a.x + a.w) * 2] = bytes(a.w * 2)
        self.assertEqual(self.stream(feed.slides([(a, 3)]) + feed.picture(None, bytes(blank)) + feed.slides([]), 2, 500)[2], bytes(blank))

    def test_lines_that_make_no_sense(self):
        rnd = random.Random(6); one = lambda **k: feed.slides([(self.line(rnd, **k), 0)])
        self.assertEqual(self.stream(one(), 1, 10)[0], 0)
        for bad in (one(x=39), one(y=60), one(w=0), one(h=0), one(way=89), one(speed=26)[:-1], one(h=64, y=0), feed.message("S", b""), feed.message("S", b"\x04"), feed.message("S", b"\x01abc"), feed.message("S", one()[3:-1]), feed.message("S", one()[3:] + b"x")):
            if len(bad) >= 3 + struct.unpack("<H", bad[1:3])[0]:
                self.assertEqual(self.stream(bad, 1, 10)[0], 3, bad[:20])
        for seed in range(60):
            n = rnd.randrange(1, 400); self.assertIn(self.stream(feed.message("S", bytes([rnd.randrange(4)]) + bytes(rnd.choice((1, 9, 40)) for _ in range(n))), seed, 3000)[0], (0, 3))

    def test_screens_change_the_way_the_server_draws_it(self):
        rnd = random.Random(7); wide = lambda p: bytes([(p >> 11) * 0x21 >> 2 & 255, (p >> 5 & 63) * 0x41 >> 4 & 255, (p & 31) * 0x21 >> 2 & 255])
        raw = [struct.pack("<8192H", *(rnd.choice((0, 0, 65535, rnd.randrange(65536))) for _ in range(8192))) for _ in range(3)]
        a, b, c = (Image.frombytes("RGB", (128, 64), b"".join(map(wide, struct.unpack("<8192H", r)))) for r in raw)
        def wall(style, ms, *more):
            r = subprocess.run([self.exe, "change", str(change.NUMBER[style]), str(ms)], input=b"".join((raw[0], raw[1], *more)), capture_output=True)
            self.assertEqual((r.returncode, r.stderr, len(r.stdout)), (0, b"", 128 * 64 * 3)); return r.stdout
        far = lambda x, y: max(abs(i - j) for i, j in zip(x, y))
        for style in change.NUMBER:
            self.assertEqual(wall(style, 0), a.tobytes()); self.assertEqual(wall(style, 1000), b.tobytes())
            for ms in (130, 375, 500, 640, 900):
                self.assertLessEqual(far(wall(style, ms), change.blend(style, a, b, ms / 1000).tobytes()), 0 if style in ("push", "dissolve") else 4, (style, ms))
            # another one in the middle goes on from there: no jump (the wall keeps 5 or 6 bits of each color)
            self.assertLessEqual(far(wall(style, 400, raw[2]), wall(style, 400)), 8, style)
        self.assertEqual(set(wall("fade", 500)), {0})
        self.assertEqual([min(change.GRAIN.tobytes()), max(change.GRAIN.tobytes())], [0, 255])

    def test_a_change_is_told_before_its_picture(self):
        x, y = bytes(FRAME), b"\x55" * FRAME
        code, said, got = self.stream(feed.picture(None, x) + feed.change("fade") + feed.picture(x, y) + feed.change("push") + feed.message("C", b"x") + feed.light(5), 3)
        self.assertEqual((code, said[:3], got), (0, ["change1,1000", "change4,600", "2"], y))

    def ask(self, question):
        r = subprocess.run([self.exe, "name"], input=question, capture_output=True)
        self.assertEqual((r.returncode, r.stderr), (0, b"")); return r.stdout

    def test_every_name_leads_to_the_setup_page(self):
        name = b"\x07captive\x05apple\x03com\x00"
        head = lambda flags=0x0100, one=1, more=0: struct.pack(">6H", 0x1234, flags, one, 0, 0, more)
        q = lambda kind: name + struct.pack(">2H", kind, 1)
        a = self.ask(head() + q(1))
        self.assertEqual(a, struct.pack(">6H", 0x1234, 0x8580, 1, 1, 0, 0) + q(1) + b"\xc0\x0c" + struct.pack(">2HIH", 1, 1, 5, 4) + bytes([192, 168, 4, 1]))
        # with the newer extras at the end the answer is the same: the library we had before said "no such name"
        self.assertEqual(self.ask(head(more=1) + q(1) + b"\x00" + struct.pack(">HHIH", 41, 1232, 0, 0)), a)
        for kind in (28, 65):                    # IPv6, and how to reach it over HTTPS: there is none
            self.assertEqual(self.ask(head() + q(kind)), struct.pack(">6H", 0x1234, 0x8580, 1, 0, 0, 0) + q(kind))
        for bad in (b"", head(), head() + name, head(0x8180) + q(1), head(0x2800) + q(1), head(one=2) + q(1) + q(1), head() + b"\xc0\x0c\x00\x01\x00\x01", head() + b"\x3f" + b"a" * 20):
            self.assertEqual(self.ask(bad), b"")
        rnd = random.Random(3)
        for _ in range(150):
            self.assertLessEqual(len(self.ask(head() + rnd.randbytes(rnd.randrange(1, 500)))), 540)
