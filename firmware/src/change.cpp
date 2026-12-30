#include "change.h"
#include <stdlib.h>
#include <string.h>

// 0 to 255, in no order one can see: when this dot has its turn in a dissolve
static uint8_t grain(uint32_t x, uint32_t y) {
  uint32_t v = x * 374761393u + y * 668265263u;
  v = (v ^ v >> 13) * 1274126177u;
  return v >> 16;
}

static void split(uint16_t p, uint8_t* c) {
  int r = p >> 11, g = p >> 5 & 63, b = p & 31;
  c[0] = r << 3 | r >> 2; c[1] = g << 2 | g >> 4; c[2] = b << 3 | b >> 2;
}

void Change::start(const Canvas& c, uint8_t how, uint16_t length, uint32_t now) {
  if (how < FADE || how > PUSH || !length) { stop(); return; }
  if (ready()) {                                 // in the middle of one: go on from what is on the wall right now
    uint8_t rgb[W * 3];
    int part = at(now);
    for (int y = 0; y < H; y++) {                // from the top down: a push only looks at rows further down
      row(c, y, part, rgb);
      for (int x = 0; x < W; x++) old[y * W + x] = ::rgb(rgb[x * 3], rgb[x * 3 + 1], rgb[x * 3 + 2]);
    }
  } else if (!on) {
    old = (uint16_t*)malloc(sizeof c.px);
    if (!old) return;
    memcpy(old, c.px, sizeof c.px);
  }
  on = true; going = false; style = how; ms = length;
}

int Change::at(uint32_t now) const {
  uint32_t t = now - began;
  if (t >= ms) return 256;
  uint32_t p = t * 1024 / ms;                    // gently away, quickly through the middle, gently in
  return (uint64_t)p * p * (3 * 1024 - 2 * p) >> 22;
}

void Change::row(const Canvas& c, int y, int at, uint8_t* out) const {
  const uint16_t *a = old + y * W, *b = c.px[y];
  if (style == PUSH) {
    int from = y + (H * at >> 8);
    a = b = from < H ? old + from * W : c.px[from - H];
  }
  // Every color goes down by the same share, so they keep their hue. Only the darkest tenth can't on this panel, and a fade is through that at its fastest.
  int light = at < 128 ? 128 - at : at - 128;
  for (int x = 0; x < W; x++, out += 3) {
    if (style == FADE) {
      split(at < 128 ? a[x] : b[x], out);
      for (int i = 0; i < 3; i++) out[i] = out[i] * light >> 7;
    } else if (style == CROSS) {
      uint8_t q[3];
      split(a[x], out); split(b[x], q);
      for (int i = 0; i < 3; i++) out[i] = (out[i] * (256 - at) + q[i] * at) >> 8;
    } else {
      split(style == DISSOLVE && grain(x, y) >= at ? a[x] : b[x], out);
    }
  }
}

void Change::stop() {
  free(old);
  old = nullptr;
  on = going = false;
}
