"""What a plane or helicopter looks like from above, for when there is no airline logo to show. Our own drawings, made from the
real measures in metres: `y` runs from the nose to the tail, `x` from the middle to the right, and the left side is its mirror.
A type gets its own outline, or the one of its family, or what the radar's category says."""
import math
import os
from functools import lru_cache

from PIL import Image, ImageDraw

from .draw import SOFT, on_black

FULL, DIM, GLASS = 255, 160, 70      # how bright: the plane itself, what turns, and windows


# ---- the parts: (brightness, points), later ones on top ---------------------------------------

def both(*pts, tone=FULL):
    """A shape on the right side, and its mirror."""
    return [(tone, pts), (tone, tuple((-x, y) for x, y in pts))]


def tube(y0, y1, w, nose=None, tail=None, x=0, end=.25, tone=FULL):
    """A body or an engine: round in front, narrower at the back. With an `x` there are two of them."""
    nose, tail, r = w if nose is None else nose, 2.5 * w if tail is None else tail, w / 2
    side = [(r * math.sin(a * math.pi / 16), y0 + nose * (1 - math.cos(a * math.pi / 16))) for a in range(9)]
    side += [(r * (1 - (1 - end) * (i / 6) ** 1.6), y1 - tail + tail * i / 6) for i in range(7)]
    pts = tuple((x + a, y) for a, y in side) + tuple((x - a, y) for a, y in reversed(side))
    return both(*pts, tone=tone) if x else [(tone, pts)]


def wing(y, chord, x, back, tip, crank=None):
    """From the middle to the tip at `x`, which lies `back` further to the back. `crank`: how far out the back edge runs straight."""
    straight = ((crank, y + chord),) if crank else ()
    return both((0, y), (x, y + back), (x, y + back + tip), *straight, (0, y + chord))


def spot(y, r, x=0, tone=FULL):
    pts = tuple((x + r * math.cos(a * math.pi / 12), y + r * math.sin(a * math.pi / 12)) for a in range(24))
    return both(*pts, tone=tone) if x else [(tone, pts)]


def prop(y, r, x=0, w=.35):
    """A propeller from above is a line across."""
    pts = ((x - r, y), (x + r, y), (x + r, y + w), (x - r, y + w))
    return both(*pts, tone=DIM) if x else [(DIM, pts)]


def rotor(y, r, blades, w, turn=0, x=0):
    out = []
    for i in range(blades):
        a = math.radians(turn + 360 * i / blades)
        s, c = math.sin(a), math.cos(a)
        pts = tuple((x + s * d + c * e, y - c * d + s * e) for d, e in ((0, -w / 2), (r, -w / 2), (r, w / 2), (0, w / 2)))
        out += both(*pts, tone=DIM) if x else [(DIM, pts)]
    return out


# ---- the families --------------------------------------------------------------------------------

def airliner(long, span, w, sweep=28, engines=(.33,), size=1.0, at=.315, chord=.185, high=False):
    """Engines under the wings; `engines` says how far out they hang."""
    half, c, e = span / 2, chord * span, .115 * span * size
    y, slope = at * long, math.tan(math.radians(sweep))
    parts = []
    for out in engines:
        x = out * half
        parts += tube(y + slope * x - .72 * e, y + slope * x + .4 * e, .56 * e, .3 * e, .5 * e, x, .6)
    parts += wing(y, c, half, slope * half, .042 * span, .36 * half) + tube(0, long, w, 1.3 * w, 3.6 * w, end=.15)
    return parts + (wing(.9 * long, .1 * span, .17 * span, .1 * span, .045 * span) if high else wing(.85 * long, .1 * span, .18 * span, .115 * span, .04 * span))


def tail_jet(long, span, w, sweep=25, at=.4, chord=.17, engine=.7, size=1.0, third=False):
    """Engines at the tail, and the tailplane on top of the fin."""
    half, e = span / 2, .15 * long * size
    parts = wing(at * long, chord * span, half, math.tan(math.radians(sweep)) * half, .055 * span, .33 * half)
    parts += tube(engine * long, engine * long + e, .33 * e, .15 * e, .4 * e, w / 2 + .33 * e, .6) + tube(0, long, w, 1.5 * w, 3.2 * w, end=.2)
    if third:
        parts += tube(.76 * long, long, .45 * e, .15 * e, .4 * e, end=.6)
    return parts + wing(.885 * long, .1 * span, .17 * span, .08 * span, .055 * span)


def light(long, span, w, chord, at=.24, high=False, tip=.75, back=0.0, tail=None, turbine=False, big=.32):
    """One propeller in front. With a high wing the window sits before it, with a low one the cabin is on top."""
    parts = prop(0, .13 * span) + wing(at * long, chord, span / 2, back, chord * tip) + tube(.02 * long, long, w, w * (1.6 if turbine else .7), .55 * long, end=.2)
    parts += wing(long * .86, .13 * long, big * span / 2, .02 * long, .1 * long) if tail is None else tail
    if high:
        return parts + [(GLASS, ((-.36 * w, at * long - .02 * long), (.36 * w, at * long - .02 * long), (.3 * w, at * long - .1 * long), (-.3 * w, at * long - .1 * long)))]
    y, r = (at + .03) * long, .3 * w
    return parts + [(GLASS, ((-.7 * r, y), (.7 * r, y), (r, y + .06 * long), (.8 * r, y + .2 * long), (-.8 * r, y + .2 * long), (-r, y + .06 * long)))]


def twin_prop(long, span, w, chord, at=.3, out=.31, tip=.5, back=.03, nacelle=.24, r=.075, high=False, end_tail=False, big=.34):
    """A propeller on each wing."""
    half = span / 2
    x, y = out * half, at * long
    parts = prop(y - .55 * nacelle * long, r * span, x) + wing(y, chord, half, back * span, chord * tip, x if high else None)
    parts += tube(y - .52 * nacelle * long, y + .5 * nacelle * long + chord * .4, .042 * span, .1 * long * nacelle, .5 * long * nacelle, x, .4) + tube(0, long, w, 1.6 * w, .35 * long, end=.2)
    return parts + wing(long * (.9 if end_tail else .85), .095 * long, big * half, .035 * long, .06 * long)


def four_prop(long, span, w, chord, at=.33, outs=(.33, .66), back=.02, tip=.5, r=.065, tail=.38, nacelle=.17):
    parts = []
    for o in outs:
        x, y = o * span / 2, at * long + back * span * o
        parts += prop(y - .6 * nacelle * long, r * span, x, .6) + tube(y - .57 * nacelle * long, y + chord * .6, .042 * span, .02 * long, .06 * long, x, .4)
    return parts + wing(at * long, chord, span / 2, back * span, chord * tip) + tube(0, long, w, .9 * w, .4 * long, end=.15) + wing(.85 * long, .12 * long, tail * span / 2, .035 * long, .07 * long)


def heli(r, blades, w, nose, cabin, tail, fan=False, stab=1.2, plates=False, turn=None, wheels=0.0, quiet=False):
    """`y` counts from the hub here. `fan`: the tail rotor sits inside the fin; `plates`: small fins at the ends of the tailplane."""
    boom, thin = max(.42, .05 * r), max(.32, .05 * r)
    parts = rotor(0, r, blades, .085 * r, 180 / blades if turn is None else turn)
    if wheels:
        parts += tube(.1 * cabin, cabin, wheels, .5, .8, w / 2 + .3 * wheels, .5)
    parts += tube(-nose, cabin + .22 * (tail - cabin), w, .85 * w, .75 * cabin + .22 * (tail - cabin), end=.3)
    parts += both((0, cabin * .8), (.75 * boom, cabin * .8), (.5 * boom, tail), (0, tail))
    at = tail - (.2 if fan else .27) * (tail - cabin)
    parts += both((0, at), (stab, at + .08), (stab, at + .08 + .11 * r), (0, at + .12 * r))
    if plates:
        parts += both((stab - thin / 2, at - .1 * r), (stab + thin / 2, at - .1 * r), (stab + thin / 2, at + .2 * r), (stab - thin / 2, at + .2 * r))
    if fan:
        parts += tube(tail - .27 * r, tail, .125 * r, .1 * r, .1 * r, end=.6)
    elif not quiet:
        s, x = .19 * r, -.8 * boom
        parts += [(DIM, ((x - thin, tail - 1.6 * s), (x, tail - 1.6 * s), (x, tail + .4 * s), (x - thin, tail + .4 * s)))]
    y, g = -nose + .16 * w, .36 * w      # the windscreen
    return parts + [(GLASS, ((-.55 * g, y), (.55 * g, y), (g, y + .42 * w), (-g, y + .42 * w)))] + spot(0, .075 * r, tone=DIM)


def fighter(long, w, wings, tails, strake=(), wide=0.0, box=(), cockpit=.2):
    parts = both(*wings) + both(*tails) + (both(*strake) if strake else []) + tube(0, long * .97, w, 3 * w, 1.5 * w, end=.6)
    if box:
        parts += [(FULL, ((-wide, box[0] + 1.5), (-wide * .6, box[0]), (wide * .6, box[0]), (wide, box[0] + 1.5), (wide * .8, box[1]), (-wide * .8, box[1])))]
    return parts + tube(cockpit * long, (cockpit + .15) * long, .55 * w, tone=GLASS)


# ---- who looks like what: our name -> how to draw it, and the type codes ---------------------------

SHAPES, BY_TYPE = {}, {}


def shape(name, parts, codes=""):
    SHAPES[name] = parts
    for code in codes.split():
        assert code not in BY_TYPE, f"{code} is a {BY_TYPE[code]} already"
        BY_TYPE[code] = name


# airliners with two engines
shape("A320", airliner(37.6, 35.8, 4), "A320 A20N C919 MC23 SU95 E390 KC39 C1 AN72 A743 A148 A158 A178 J728 MRJ7 MRJ9 VF14 TU16")
shape("A319", airliner(33.8, 35.8, 4), "A318 A319 A19N")
shape("A321", airliner(44.5, 35.8, 4), "A321 A21N")
shape("A220", airliner(38.7, 35.1, 3.7, 27, at=.34), "BCS3")
shape("A220-100", airliner(35, 35.1, 3.7, 27, at=.33), "BCS1")
shape("B737", airliner(33.6, 35.8, 3.9), "B731 B732 B733 B735 B736 B737 B37M E737")
shape("B737-800", airliner(39.5, 35.9, 3.9), "B734 B738 B38M P8")
shape("B737-900", airliner(42.1, 35.9, 3.9), "B739 B39M B3XM")
shape("B757", airliner(47.3, 38, 3.9, 27, size=1.1, at=.34), "B752 T204")
shape("B757-300", airliner(54.4, 38, 3.9, 27, size=1.1, at=.35), "B753")
shape("B767", airliner(54.9, 47.6, 5.1, 33, at=.29), "B762 B763 KC46 E767")
shape("B767-400", airliner(61.4, 51.9, 5.1, 33, at=.31), "B764")
shape("B777", airliner(63.7, 62, 6.2, 33, size=1.05, at=.28), "B772 B77L")
shape("B777-300", airliner(73.9, 64.8, 6.2, 33, size=1.05, at=.31), "B773 B77W B778 B779")
shape("B787", airliner(60, 60.1, 5.8, 34, at=.28, chord=.18), "B788 B789 B783")
shape("B787-10", airliner(68.3, 60.1, 5.8, 34, at=.31, chord=.18), "B78X")
shape("A330", airliner(61, 60.3, 5.7, 32, at=.3), "A332 A333 A338 A339 A358")
shape("A350", airliner(66.8, 64.7, 6, 34, at=.29), "A359")
shape("A350-1000", airliner(73.8, 64.7, 6, 34, at=.31), "A35K")
shape("A300", airliner(54.1, 44.8, 5.7, 30, at=.31), "A306 A30B")
shape("A310", airliner(46.7, 43.9, 5.7, 30, at=.29), "A310")
shape("E190", airliner(37.5, 28.7, 3.2, 26, at=.35), "E190 E195 E290 E295")
shape("E175", airliner(30.8, 27.4, 3.1, 26, at=.34), "E170 E75L E75S E275")
# with four, or three
shape("B747", airliner(70.7, 64.4, 6.6, 40, (.37, .67), .85, at=.24, chord=.23), "B741 B742 B743 B744 B748 B74R B74S BLCF B74D BSCA")
shape("A380", airliner(72.7, 79.8, 7.6, 36, (.35, .65), .8, at=.24, chord=.225), "A388")
shape("A340", airliner(63.6, 60.3, 5.7, 32, (.32, .64), .75), "A342 A343")
shape("A340-600", airliner(75.4, 63.5, 5.7, 33, (.31, .62), .75, at=.33), "A345 A346")
shape("KC-135", airliner(41.5, 39.9, 4, 37, (.37, .65), .85, at=.27), "K35R K35E R135 C135 B701 B703 B720 E6 DC85 DC86 DC87 W135 KE3 VMT MYA4")
shape("E-3", airliner(46.6, 44.4, 4, 37, (.37, .65), .85, at=.27) + spot(31, 5.3, tone=0) + spot(31, 4.6, tone=DIM) + tube(26.4, 35.6, 1.4), "E3TF E3CF")
shape("BAe 146", airliner(28.6, 26.3, 3.6, 17, (.32, .58), .85, at=.33, high=True), "B461 B462 B463 RJ70 RJ85 RJ1H")
shape("C-17", airliner(53, 51.7, 7, 28, (.31, .6), .85, at=.31, chord=.2, high=True), "C17 IL76 A124 A50 Y20")
shape("C-5", airliner(75.3, 67.9, 7.6, 29, (.36, .63), .8, at=.32, chord=.19, high=True), "C5 C5M C141")
shape("A225", airliner(84, 88.4, 7, 35, (.22, .42, .62), .6, at=.33) + both((15.5, 70), (17, 70), (17, 80), (15.5, 80)), "A225")
shape("B-52", airliner(48.5, 56.4, 3.4, 37, (.33, .62), .75, at=.2, chord=.17) , "B52")
shape("MD-11", airliner(61.2, 51.7, 6, 35, at=.33) + tube(49, 60, 3, 1, 3, end=.6), "MD11 DC10 L101")
shape("B727", tail_jet(46.7, 32.9, 3.9, 34, .4, .2, .72, .8, True), "B721 B722 R722 T154 YK42 YK40 R721")
# engines at the tail
shape("MD-80", tail_jet(45, 32.9, 3.4, 26, .46, .17, .74, .8), "MD81 MD82 MD83 MD87 MD88 MD90 DC91 DC92 DC93 DC94 DC95 B712 F100 F70 F28 BA11 T134 AJ27 S210 T334")
shape("CRJ-900", tail_jet(36.2, 24.9, 2.7, 27, .46, .19, .74, .75), "CRJ7 CRJ9 CRJX")
shape("CRJ-200", tail_jet(26.8, 21.2, 2.7, 25, .43, .19, .7), "CRJ1 CRJ2")
shape("E145", tail_jet(29.9, 20, 2.3, 23, .47, .2, .74, .8), "E135 E145 E45X E35L")
shape("large jet", tail_jet(29.4, 28.5, 2.6, 30, .38, .19, .68, 1.0), "GLF2 GLF3 GLF4 GLF5 GLF6 GA5C GA6C GA7C GA8C GLEX GL5T GL7T GA4C FA6X")
shape("business jet", tail_jet(20.9, 20, 2.4, 25, .38, .18, .66, 1.05), "CL30 CL35 CL60 E545 E550 G280 GALX C680 C68A C700 C750 F2TH ASTR G150 WW23 WW24 SBR2 HF20 FA10 FA20 C650")
shape("light jet", tail_jet(15.6, 16.2, 1.8, 7, .43, .14, .64, 1.1), "C500 C501 C510 C525 C25A C25B C25C C25M C526 C550 C551 C560 C56X C55B E50P E55P PC24 PRM1 EA50 H25A H25B H25C HA4T BE40 MU30 SBR1 BE4W BE45 JCOM")
shape("Learjet", tail_jet(17, 13.4, 1.7, 13, .45, .19, .64, 1.0) + tube(6.8, 10.9, .7, .8, 1.6, 6.6), "LJ23 LJ24 LJ25 LJ28 LJ31 LJ35")
shape("Learjet 45", tail_jet(17.7, 14.6, 1.75, 14, .44, .19, .64, 1.0), "LJ40 LJ45 LJ55 LJ60 LJ70 LJ75")
shape("Falcon", tail_jet(22, 23, 2.4, 30, .36, .19, .67, .9, True), "F900 FA50 FA7X FA8X L29A L29B")
shape("HondaJet", wing(5.7, 2, 6.1, .9, .75) + tube(0, 13, 1.6, 2.4, 5.5) + tube(6.6, 9.8, 1.15, .4, 1.2, 1.9, .6) + wing(11.8, 1.1, 2.2, .8, .7), "HDJT")
shape("Vision Jet", wing(4, 1.6, 5.9, .4, .9) + tube(0, 9.2, 1.6, 2, 5) + tube(4.9, 7.6, .95, .4, .7, end=.7, tone=DIM) + both((.1, 7.5), (2.3, 8.7), (2.3, 9.4), (.1, 8.8)), "SF50")
# propellers
shape("high wing", light(8.3, 11, 1.25, 1.6, .25, True), "C120 C140 C150 C152 C162 C170 C72R C77R C172 C175 C177 C180 C182 C82R C82T C185 C205 C206 T206 C207 C210 T210 P210 DHC2 DHC3 M4 M5 M6 M7 CH7A CH7B BL8 GA8 C82S FDCT RS21 OSCR SVNH PIVI")
shape("taildragger", light(6.8, 10.7, .85, 1.6, .2, True, .95), "J3 PA11 PA12 PA14 PA16 PA18 PA20 PA22 AR11 CC11 HUSK S108 L5 ULAC CC19")
shape("low wing", light(7.3, 9.8, 1.2, 1.6, .28), "P28A P28B P28R P28T P28U P32R P32T PA24 PA32 PA38 BE23 BE24 BE33 BE36 M20P M20T TOBA TAMP TRIN AA1 AA5 RV4 RV6 RV7 RV8 RV9 RV10 RV12 RV14 NAVI CRUZ")
shape("Cirrus", light(7.9, 11.7, 1.3, 1.35, .29, tip=.6, back=.15), "SR20 SR22 S22T DA40 DV20 DA50 COL3 COL4 LNC2 LNC4 GLAS C240 LEG2")
shape("V-tail", light(8, 10.2, 1.2, 1.7, .27, tail=both((.1, 6.8), (1.75, 7.6), (1.75, 8.5), (.1, 7.9))), "BE35 WAIX")
shape("Caravan", light(11.5, 15.9, 1.6, 2, .29, True, .6, .15, turbine=True, big=.38), "C208 K100")
shape("PC-12", light(14.4, 16.3, 1.6, 1.9, .37, tip=.5, back=.2, turbine=True, tail=wing(13.3, 1.2, 2.6, .35, .75)), "PC12")
shape("TBM", light(10.7, 12.8, 1.3, 1.7, .36, tip=.55, back=.25, turbine=True, big=.38), "TBM7 TBM8 TBM9 PA46 P46T M600 EPIC")
shape("trainer", light(10.2, 10.2, 1.1, 2, .32, tip=.5, back=.45, turbine=True), "TEX2 PC21 PC9 PC7 TUCA E314")
shape("light twin", twin_prop(9.1, 11.5, 1.25, 1.7, .3, .32, .55, .03, .3, .085), "BE55 BE58 BE56 BE76 BE95 PA23 PA27 PA30 PA34 PA44 PA31 AEST C303 C310 C320 C335 C340 C402 C404 C414 C421 DA42 DA62 P68 BE60 BE65 BE80")
shape("high twin", twin_prop(11.8, 14, 1.6, 2, .32, .33, .7, .01, .26, high=True), "P212 BN2P BN2T AC50 AC68 AC90 AC95 DHC6 D228 MU2")
shape("King Air", twin_prop(13.3, 16.6, 1.55, 2.1, .33, .32, .4, .035, .3, .08, end_tail=True), "BE9L BE9T BE10 BE20 BE30 B350 BE99 B190 C441 C425 PAY1 PAY2 PAY3 PAY4 SW3 SW4 E110 E121")
shape("ATR", twin_prop(27.2, 27.1, 2.8, 2.6, .4, .3, .6, .005, .18, .072, high=True, end_tail=True, big=.29), "AT43 AT44 AT45 AT46 AT72 AT73 AT75 AT76 C295 CN35 AN24 AN26 F50 F27 C212 C27J G222 C160")
shape("Dash 8", twin_prop(32.8, 28.4, 2.7, 2.7, .41, .31, .55, .005, .21, .072, high=True, end_tail=True, big=.33), "DH8D")
shape("Dash 8 short", twin_prop(23.5, 26.5, 2.7, 2.7, .4, .3, .55, .005, .24, .075, high=True, end_tail=True, big=.33), "DH8A DH8B DH8C")
shape("Saab 340", twin_prop(19.7, 21.4, 2.3, 2.6, .36, .31, .45, .02, .24, .078, big=.43), "SF34 SB20 JS31 JS32 JS41 E120 D328 J328 S601")
shape("Hawkeye", twin_prop(17.6, 24.6, 2.4, 3.4, .27, .27, .55, .02, .3, .08) + both((3.4, 14), (4, 14), (4, 16.6), (3.4, 16.6)) + spot(7.6, 4.3, tone=0) + spot(7.6, 3.6, tone=DIM), "E2")
shape("DC-3", prop(3.1, 1.75, 2.9) + both((0, 5), (3.5, 5), (14.5, 8.6), (14.3, 9.4), (3.5, 9.4), (0, 9.4)) + tube(3.2, 9, 1.5, .4, 3, 2.9, .3) + tube(0, 19.7, 2.5, 2.5, 10) + wing(15.8, 2.6, 4.1, 1.1, 1), "DC3 DC3T C46")
shape("Skymaster", prop(0, 1) + prop(5.1, 1) + wing(2.4, 1.6, 5.8, 0, 1.1) + tube(.1, 5.1, 1.3, .7, 1.4, end=.5) + both((1.35, 3), (1.75, 3), (1.7, 9), (1.4, 9)) + both((0, 8), (1.6, 8), (1.6, 9), (0, 9)), "C336 C337 P337")
shape("Avanti", wing(7.4, 1.8, 7, .1, .6) + wing(1.1, .8, 1.7, 0, .6) + tube(6.4, 10, .75, .5, 1.2, 2.1, .5) + prop(10, 1.1, 2.1) + tube(0, 14.4, 1.8, 3.5, 5) + wing(12.8, 1.1, 2.1, .9, .7), "P180")
shape("canard", wing(3, 1.3, 4.2, 1.6, .6) + both((.4, 2.4), (1.3, 3.2), (1.3, 4.5), (.4, 4.5)) + wing(.6, .45, 1.8, 0, .4) + tube(0, 4.7, .9, 1.2, 1.2, end=.6) + prop(4.8, .85, w=.25) + tube(1.5, 2.8, .5, tone=GLASS), "LGEZ VEZE VELO COZY STAR VELT VLOT VLTT")
shape("biplane", prop(0, 1.2) + both((0, 1.4), (4.6, 1.5), (4.9, 2), (4.6, 2.6), (0, 2.6)) + both((0, 2.75), (4.4, 2.75), (4.5, 3.6), (4.2, 3.9), (0, 3.9), tone=DIM) + tube(.1, 7.4, 1, .5, 5) + tube(3.5, 4.8, .5, tone=GLASS) + wing(6.4, 1, 1.6, .1, .7), "ST75 PTS1 PTS2 PTSS AN2 WACO WACF G164 BU31 DH82 WAC9 WACC WACD WACE WACG WACM WACN WACT KR34")
shape("amphibian", wing(3, 1.7, 5.5, 0, 1.2) + tube(0, 8.2, 1.4, 1.8, 5.5) + tube(2.6, 4.6, .8, .4, .7, tone=DIM) + prop(4.8, 1) + both((3.6, 2.7), (4, 2.7), (4, 5), (3.6, 5)) + wing(7.2, 1.1, 1.7, .2, .8) + tube(.9, 2.4, .8, tone=GLASS), "LA4 LA8 A5 SREY G21 G44 CL2P CL2T CAT")
shape("glider", wing(2.1, 1.05, 8.6, .15, .6) + tube(0, 6.9, .75, 1.6, 4.6, end=.35) + wing(6.2, .6, 1.3, .1, .45), "GLID AS20 AS21 AS25 AS29 DISC DUOD VENT NIMB ARCE JANU LS8 G103 S10S S12 S12S DG80 DG1T DIMO")
shape("four props", four_prop(29.8, 40.4, 4.3, 4.9, .33), "C130 C30J AN12")
shape("A400M", four_prop(45.1, 42.4, 5.6, 5.8, .34, (.29, .58), .09, .4, .07, .43), "A400")
shape("P-3", four_prop(35.6, 30.4, 3.5, 5, .33, tail=.43), "P3 L188 IL18 DC4 DC6 DC7 CONI DHC7")
shape("B-17", four_prop(22.7, 31.6, 2.3, 5, .28, (.29, .57), .05, .4, .06, .41, .2), "B17 B24 B29 LANC")
shape("B-25", twin_prop(16.1, 20.6, 1.5, 3, .3, .28, .45, .01, .32, .09, big=.36) + both((3.4, 13.2), (3.9, 13.2), (3.9, 15.8), (3.4, 15.8)), "B25 B26 BE18")
shape("Mustang", light(9.8, 11.3, 1.2, 2.6, .28, tip=.5, back=.45, big=.35), "P51 P40 P47 ME09 T6 T28 YK52 HURI ZERO HCAT CORS")
shape("Spitfire", prop(0, 1.6) + both((0, 2.4), (2.5, 2.5), (4.4, 2.9), (5.5, 3.6), (5.6, 4), (4.6, 4.6), (2.7, 5.1), (0, 5.2)) + tube(.1, 9.1, 1.1, 1.4, 5.5) + both((0, 7.6), (1.3, 7.8), (1.6, 8.3), (1.2, 8.8), (0, 8.9)) + tube(3.9, 5.1, .55, tone=GLASS), "SPIT")
shape("gyrocopter", rotor(1.9, 4.2, 2, .4, 30) + tube(0, 3, .9, 1, 1, end=.6) + both((0, 2.5), (.15, 2.5), (.15, 4.6), (0, 4.6)) + wing(3.9, .8, 1.1, 0, .8) + prop(3, .9, w=.25) + tube(.5, 1.4, .5, tone=GLASS), "GYRO")
# military and odd
shape("F-15", fighter(19.4, 1.7, ((1.5, 7.4), (6.5, 12.2), (6.5, 13.3), (5.8, 14.2), (1.5, 14.6)), ((1.8, 15), (4.3, 17.5), (4.3, 19.4), (1.8, 18.6)), wide=2, box=(6, 18.4)), "F15 F14 SU27 S37 J8B MG25 MG29 MG31 SU57 T50S J20")
shape("F-16", fighter(15, 1.5, ((.6, 5.6), (4.7, 9.3), (4.7, 10.4), (.6, 10.7)), ((.6, 11.9), (2.8, 13.4), (2.8, 14.5), (.6, 14.6)), ((.3, 3), (1.1, 6.2), (.3, 6.5))), "F16 F1 MT2")
shape("F-18", fighter(18.3, 1.6, ((1.2, 8.4), (6.8, 10.7), (6.8, 12.4), (1.2, 13)), ((1.2, 14.6), (3.7, 16.7), (3.7, 18.3), (1.2, 17.4)), ((.4, 4), (1.8, 7), (1.8, 9), (.4, 9)), 1.7, (8, 17.4)), "F18 F18H F18S JAGR TOR MG44 SU24 F111 CKUO JH7 F5SA Y130 L15")
shape("F-35", fighter(15.7, 1.7, ((1.4, 5.6), (5.35, 9.6), (5.35, 10.4), (1.4, 12)), ((1, 11.8), (3.5, 14), (3.5, 15), (1, 15.6)), ((.4, 1.6), (1.8, 5), (1.8, 8), (.4, 8)), 1.8, (4.4, 14.2)), "F35 VF35")
shape("F-22", fighter(18.9, 1.8, ((1.5, 6.6), (6.8, 11.8), (6.8, 13), (5.4, 14.4), (1.5, 15)), ((1.4, 14.4), (4.4, 17), (4.4, 17.9), (2.4, 18.9), (1.4, 18)), ((.4, 2), (2, 5.6), (2, 8), (.4, 8)), 2.1, (5, 17)), "F22 KAAN KF21")
shape("A-10", wing(6.3, 3, 8.8, .5, 1.9) + tube(0, 15.6, 1.4, 1.6, 6, end=.4) + tube(8.8, 12.6, 1.5, .5, 1, 1.6, .7) + wing(13.7, 1.7, 2.9, .1, 1.5) + both((2.6, 13), (3.1, 13), (3.1, 16.2), (2.6, 16.2)) + tube(2.2, 4, .8, tone=GLASS), "A10")
shape("jet trainer", fighter(14.1, 1.4, ((.5, 6.4), (3.9, 8.6), (3.9, 9.4), (.5, 9.8)), ((.5, 11.4), (2.2, 12.6), (2.2, 13.5), (.5, 13.4)), ((.3, 4.2), (1, 6), (1, 12), (.3, 12))), "T38 F5 T7 F4 F104 L39 L159 HAWK AJET T33 T37 A37 T2 M346 S211 M339 A6 A3 BUC HUNT METR AT3 T4 E530 Q5 SU25 YURO CNBR S3 MG19 LTNG")
shape("delta", fighter(15.5, 1.7, ((.5, 5), (5.2, 12.6), (5.2, 13.4), (.5, 13.8)), ((.5, 2.8), (2, 4.4), (2, 5), (.5, 4.8))), "EUFI RFAL SB37 SB39 MIR2 J10 F106 A4 MRF1 KFIR J8A SU15")
shape("B-1", airliner(44.5, 41.8, 4.2, 17, (), at=.45, chord=.1) + both((0, 8), (5.2, 20), (5.2, 30), (2, 34), (0, 34)) + tube(26, 36, 3.4, 1, 3, 3.4, .7), "B1")
shape("B-2", both((0, 0), (26.2, 17.6), (23.8, 20), (15.8, 14.6), (9.7, 20.4), (4.9, 16.8), (0, 21)) + both((.4, 3.6), (1.7, 5), (1.5, 5.8), (.4, 5), tone=GLASS), "B2 B21")
shape("U-2", wing(7.8, 2.9, 15.7, 1.6, 1) + tube(0, 19.2, 1.7, 3.5, 7) + tube(6.4, 10.6, .8, 1.2, 1.2, 4.2) + wing(16.8, 1.5, 3.3, .5, .9), "U2 WB57 M55")
shape("drone", wing(5, 1.4, 10, .3, .6) + tube(0, 11, 1.1, 1.5, 5) + both((.1, 9.3), (3, 10.2), (3, 11), (.1, 10.5)) + prop(11, 1.4), "Q9 Q1 Q4 HRON")
shape("Concorde", both((0, 14), (1.6, 17), (3.2, 26), (6.2, 38), (12.8, 52), (12.8, 54.5), (0, 56)) + tube(0, 61.7, 2.9, 11, 14, end=.1) + tube(45, 57, 3.2, .6, 1, 5.3, .9), "CONC T144")
shape("Beluga", airliner(56.2, 44.8, 5.6, 30, at=.36) + tube(3.5, 46, 8.8, 7, 24, end=.3), "A3ST A337 SGUP")
shape("V-22", rotor(4.6, 5.8, 3, 1.1, 0, 7) + both((0, 5.4), (7, 4.8), (7, 7.3), (0, 7.9)) + tube(4.2, 9.2, 1.4, .8, 1.5, 7, .6) + tube(0, 17.5, 2.6, 2.6, 8.5, end=.3) + wing(15.2, 1.8, 2.8, 0, 1.8) + both((2.4, 14.6), (3, 14.6), (3, 17.7), (2.4, 17.7)) + tube(.8, 2.4, 1.6, tone=GLASS), "V22 B609 V280")
shape("airship", both((0, 40), (9.5, 49), (9.5, 55), (0, 56)) + tube(0, 58, 15, 17, 34, end=.12) + both((-.3, 4), (.3, 4), (.3, 50), (-.3, 50), tone=DIM), "SHIP")
shape("balloon", [(FULL, ((-1.6, 13.5), (1.6, 13.5), (6.9, 6.6), (-6.9, 6.6)))] + spot(7, 7) + both((1.8, .4), (3, 1), (3.9, 7), (1.2, 13.4), (.5, 13.4), (2.2, 7), tone=GLASS) + both((0, 15), (1.2, 15), (1, 17), (0, 17)), "BALL")
# helicopters: from the front of the hub to the tail
shape("H135", heli(5.1, 4, 1.95, 3.3, 1.9, 6.9, True, 1.3, True), "EC35 EC20")
shape("H145", heli(5.5, 4, 2.05, 3.7, 2.3, 7.4, stab=1.5, plates=True), "EC45 BK17 B105")
shape("H125", heli(5.35, 3, 1.85, 3.3, 1.7, 7.5, stab=1.25, turn=20), "AS50 AS55")
shape("H130", heli(5.35, 3, 2.05, 3.3, 1.7, 7.4, True, 1.35, turn=20), "EC30 GAZL")
shape("Dauphin", heli(6, 4, 2.05, 4.2, 2.6, 7.5, True, 1.7, True), "AS65 S360 H160 B222 B230 B430")
shape("H155", heli(6.3, 5, 2.1, 4.4, 2.8, 7.8, True, 1.8, True), "EC55 EC75 A149 A169 A189")
shape("Robinson", heli(5.03, 2, 1.35, 2.5, 1.4, 6.5, stab=.8, turn=35), "R22 R44 R66 H269 EN28 EN48 B47G G2CA")
shape("JetRanger", heli(5.1, 2, 1.45, 3.1, 1.8, 6.7, stab=1.1, turn=35), "B06 B06T B505")
shape("Bell 407", heli(5.35, 4, 1.55, 3.4, 1.9, 7.2, stab=1.25, plates=True), "B407 B427 B429")
shape("Huey", heli(7.3, 2, 2.5, 4.6, 2.3, 8.7, stab=1.5, turn=35), "UH1 B212 UH1Y")
shape("Bell 412", heli(7, 4, 2.5, 4.6, 2.3, 8.7, stab=1.6), "B412 B214")
shape("AW109", heli(5.5, 4, 1.6, 3.9, 2.4, 7.4, stab=1.4), "A109 A119 S76 WASP LYNX")
shape("AW139", heli(6.9, 5, 2.3, 5, 3, 9.6, stab=1.9, wheels=.8), "A139 S61 AS32 EC25 EH10 NH90 MI8 S92 KA27")
shape("Black Hawk", heli(8.2, 4, 2.5, 4.9, 4.2, 11.4, stab=2.2, wheels=.5), "H60")
shape("MD 500", heli(4.05, 5, 1.5, 2.1, 1.1, 4.9, stab=.8), "H500 EXPL")
shape("NOTAR", heli(4.2, 5, 1.5, 2.2, 1.1, 5.3, stab=1.2, plates=True, quiet=True), "MD52 MD60")
shape("Apache", both((0, .2), (2.6, .5), (2.6, 1.6), (0, 1.8)) + tube(-.3, 2.6, .55, .4, .6, 1.9, .7) + heli(7.3, 4, 1.5, 5.2, 2.6, 9, stab=1.6), "H64 TIGR A129 MI24 HUCO SUCO")
shape("CH-53", heli(12, 7, 3, 7.6, 7, 15.5, stab=2.6, wheels=1.4), "H53 H53S MI26")
shape("Chinook", rotor(0, 9.1, 3, .95, 60) + rotor(11.9, 9.1, 3, .95, 0) + tube(-2.6, 13.6, 3.2, 2.2, 2.5, end=.6) + tube(1.5, 11, .9, .6, 1, 1.8, .6) + tube(10.2, 12.6, 1.1, .4, .5, 1.6, .7) + spot(0, .8, tone=DIM) + spot(11.9, .8, tone=DIM) + [(GLASS, ((-.9, -2), (.9, -2), (1.2, -1.1), (-1.2, -1.1)))], "H47 H46")


# ---- which one -----------------------------------------------------------------------------------

@lru_cache(maxsize=1)
def classes():
    """Type code -> engines, what kind of engines, what kind of craft and how heavy, like "2TLL"; see tools/type_list.py."""
    with open(os.path.join(os.path.dirname(__file__), "types.txt"), encoding="utf-8") as f:
        return {code: line.split()[0] for line in f if line[0] != "#" for code in line.split()[1:]}


def family(c):
    """The outline for a class of types. In "2JLMA" the A says that the engines are at the tail; "-" is what nobody wrote down."""
    engines, kind, craft, weight, tail = c[0], c[1], c[2], c[3], c[4:]
    if craft == "H":
        return "Robinson" if kind in "PE" else "H125" if engines == "1" else "AW139" if weight in "MH" else "Bell 407"
    if craft in "GTAS":
        return {"G": "gyrocopter", "T": "V-22", "A": "amphibian", "S": "amphibian"}[craft]
    if craft != "L":
        return None
    if kind in "JR":
        if engines in "34":
            return ("MD-11" if weight == "H" else "B727") if engines == "3" else "A340" if weight == "H" else "KC-135"
        if engines == "1":
            return "jet trainer"
        return "B767" if weight in "HJ" else "light jet" if weight == "L" else "business jet" if tail else "A320"
    if engines in "34C":
        return "four props" if kind == "T" else "P-3"
    if engines == "2":
        return "light twin" if kind != "T" else "ATR" if weight in "MH" else "King Air"
    return "TBM" if kind == "T" else "low wing"


CATEGORY = {"A1": "low wing", "A2": "business jet", "A3": "A320", "A4": "B757", "A5": "B767", "A6": "F-16", "A7": "Bell 407", "B1": "glider", "B2": "balloon", "B4": "taildragger", "B6": "drone"}


def find(code, category=None, military=False):
    """The name of the outline: the type's own, else its family's, else what the plane says about itself."""
    code = (code or "").upper()
    if code in BY_TYPE:
        return BY_TYPE[code]
    c = classes().get(code)
    by_class = family(c) if c else None
    if by_class == "A320" and military and category != "A3" or by_class and c[1] == "J" and category == "A6":
        return "F-18"       # a jet of the air force that is no airliner
    if by_class == "low wing" and category == "B1":
        return "glider"     # one with a motor
    # an old radio says the wrong category now and then, so the type goes first
    return by_class or CATEGORY.get(category) or "A320"


# ---- the picture ---------------------------------------------------------------------------------

def middle(points):
    """The smallest circle around it with its middle on the line from nose to tail: so it fits whichever way it points."""
    low, high = min(y for _, y in points), max(y for _, y in points)
    reach = lambda c: max(math.hypot(x, y - c) for x, y in points)
    for _ in range(40):
        a, b = low + (high - low) / 3, high - (high - low) / 3
        low, high = (low, b) if reach(a) < reach(b) else (a, high)
    return low, reach(low)


@lru_cache(maxsize=256)
def picture(name, color=SOFT, heading=45, size=36):
    """The outline as LEDs: `size` pixels, the nose along `heading`."""
    parts, big = SHAPES[name], 8
    s = size * big
    centre, r = middle([p for _, pts in parts for p in pts])
    k = (size / 2 - .6) * big / r
    turn = 0 if name == "balloon" else math.radians(heading)
    sin, cos = math.sin(turn), math.cos(turn)
    at = lambda x, y: (s / 2 + k * (x * cos - (y - centre) * sin), s / 2 + k * (x * sin + (y - centre) * cos))
    light = Image.new("L", (s, s))
    d = ImageDraw.Draw(light)
    for tone, pts in parts:
        pts = [at(*p) for p in pts]
        d.polygon(pts, fill=tone)
        if tone == FULL:        # a little fatter than real, or thin wings go dark
            d.line(pts + pts[:2], fill=tone, width=round(.5 * big), joint="curve")
    light = light.resize((size, size), Image.BOX)
    out = Image.new("RGBA", (size, size), color + (0,))
    out.putalpha(light)
    return on_black(out)
