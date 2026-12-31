"""Draws the sample screens onto one picture, as LEDs, to look them over (and for the README).
   docker run --rm --user 0 -v "$PWD":/srv -v /your/data:/data flightwall python -m tools.sheet out.png /data [scene ...]"""
import os
import sys

from PIL import Image

from app import samples, scenes
from app.draw import H, W, Canvas
from app.logos import Logos


def leds(img, k):
    """Every dot becomes k by k pixels, with dark lines and corners in between."""
    dot = Image.new("L", (k, k), 255)
    for x in range(k):
        for y in range(k):
            if x == 0 and y == 0 or x == k - 1 or y == k - 1:
                dot.putpixel((x, y), 60)
    grid = Image.new("L", (W * k, H * k))
    for x in range(W):
        for y in range(H):
            grid.paste(dot, (x * k, y * k))
    return Image.composite(img.resize((W * k, H * k), Image.NEAREST), Image.new("RGB", (W * k, H * k)), grid)


out, data, names = sys.argv[1], sys.argv[2], sys.argv[3:] or samples.NAMES
logos = Logos(os.path.join(data, "logos"))
shots = []
for n in names:
    for scene, d in samples.make(n):
        c = Canvas()
        scenes.draw(scene, c, 3.0 if scene == "favorite" else 1.0, {**d, "arrives": "flash" if scene == "favorite" else None}, logos)
        shots.append(c.img)
k, gap = 5, 12
cols = 3
rows = (len(shots) + cols - 1) // cols
sheet = Image.new("RGB", (cols * (W * k + gap) + gap, rows * (H * k + gap) + gap), (40, 42, 48))
for i, s in enumerate(shots):
    sheet.paste(leds(s, k), (gap + i % cols * (W * k + gap), gap + i // cols * (H * k + gap)))
sheet.save(out)
print(sheet.size, len(shots))
