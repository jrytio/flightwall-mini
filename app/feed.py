"""What the server tells the real wall. The other end is firmware/src/feed.h; the messages are described there."""
import struct

from .change import NUMBER, SECONDS

ROW, ROWS = 256, 64


def message(kind, body):
    return struct.pack("<cH", kind.encode(), len(body)) + body


def picture(old, new):
    """Only the rows that differ from what the wall already has. Nothing changed: no bytes."""
    rows = [y for y in range(ROWS) if old is None or old[y * ROW:(y + 1) * ROW] != new[y * ROW:(y + 1) * ROW]]
    if not rows:
        return b""
    return message("F", struct.pack("<Q", sum(1 << y for y in rows)) + b"".join(new[y * ROW:(y + 1) * ROW] for y in rows))


def _565(color):
    r, g, b = color
    return (r & 0xF8) << 8 | (g & 0xFC) << 3 | b >> 3


def slides(lines):
    """The long lines the wall slides along by itself: [(Slide, seconds it has been going)]. They take the place of the ones before; none is fine too."""
    out = bytes([len(lines)])
    for s, t in lines:
        round_ = s.wait + s.way / s.speed
        out += struct.pack("<4BHHBHHH", s.x, s.y, s.w, s.h, s.way, int(s.wait * 1000), s.speed, int(t % round_ * 1000), _565(s.color), _565(s.back)) + s.bits
    return message("S", out)


def change(style):
    """The picture that follows takes the place of the one before in this way."""
    return message("C", struct.pack("<BH", NUMBER[style], int(SECONDS[style] * 1000)))


def clock(epoch, zone):
    return message("T", struct.pack("<Ii", int(epoch), int(zone)))


def light(percent):
    return message("L", bytes([max(0, min(100, int(percent)))]))


def offer(version, sha256, size):
    return message("U", f"{version} {sha256} {size}".encode())
