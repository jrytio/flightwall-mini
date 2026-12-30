#include "feed.h"
#include <string.h>

static uint32_t u32(const uint8_t* p) { return p[0] | p[1] << 8 | p[2] << 16 | (uint32_t)p[3] << 24; }

int Feed::take(const uint8_t* data, size_t n) {
  size_t i = 0;
  while (i < n) {
    if (!kind) {
      head[have++] = data[i++];
      if (have < 3) continue;
      kind = head[0]; length = head[1] | head[2] << 8; done = have = 0;
      if (kind == 'F' && (length < 8 || (length - 8) % 256)) return -1;
      if (kind == 'S' && (!length || length > sizeof lines)) return -1;
      if (length) continue;
    }
    if (kind == 'F' && done >= 8) {
      size_t at = (done - 8) % 256, some = 256 - at;
      if (some > n - i) some = n - i;
      memcpy((uint8_t*)canvas.px[row] + at, data + i, some);
      i += some; done += some;
      if (at + some == 256) {
        canvas.changed |= 1ull << row;
        if (done < length) do row++; while (!(mask >> row & 1));
      }
    } else if (done < length) {
      if (kind == 'S') lines[done] = data[i];
      else if (done < sizeof small) small[done] = data[i];
      i++; done++;
      if (kind == 'F' && done == 8) {
        mask = u32(small) | (uint64_t)u32(small + 4) << 32;
        if (__builtin_popcountll(mask) * 256 + 8 != length) return -1;
        row = mask ? __builtin_ctzll(mask) : 0;
      }
    }
    if (done == length && kind == 'S' && !readSlides()) return -1;
    if (done == length && finish()) return i;
  }
  return i;
}

bool Feed::finish() {
  uint8_t k = kind;
  kind = 0;
  if (k == 'F') { pictures++; redraw = true; return true; }     // it may have gone over a long line
  if (k == 'T' && length == 8) { epoch = u32(small); zone = (int32_t)u32(small + 4); gotTime = true; }
  if (k == 'L' && length == 1) { light = small[0] > 100 ? 100 : small[0]; gotLight = true; }
  if (k == 'C' && length == 3) { style = small[0]; styleMs = small[1] | small[2] << 8; gotChange = true; return true; }
  if (k == 'U' && length < sizeof offer) { memcpy(offer, small, length); offer[length] = 0; gotOffer = true; }
  return false;
}

static uint16_t u16(const uint8_t* p) { return p[0] | p[1] << 8; }

bool Feed::readSlides() {
  // the old ones go: the picture has only the color behind them there
  for (int i = 0; i < sliding; i++) canvas.box(slides[i].x, slides[i].y, slides[i].w, slides[i].h, slides[i].back);
  sliding = 0;
  int many = lines[0];
  size_t at = 1;
  if (many > 3) return false;
  for (int i = 0; i < many; i++) {
    if (length - at < 15) return false;
    const uint8_t* p = lines + at;
    Slide& s = slides[i];
    s.x = p[0]; s.y = p[1]; s.w = p[2]; s.h = p[3]; s.way = u16(p + 4); s.wait = u16(p + 6); s.speed = p[8]; s.began = u16(p + 9); s.color = u16(p + 11); s.back = u16(p + 13);
    s.dots = p + 15; s.at = -1;
    at += 15;
    size_t size = (size_t)(s.way + 7) / 8 * s.h;
    if (!s.w || !s.h || s.x + s.w > W || s.y + s.h > H || s.way < s.w || !s.speed || length - at < size) return false;
    at += size;
  }
  if (at != length) return false;
  sliding = many;
  redraw = starting = true;
  return true;
}

bool Feed::slide(uint32_t now) {
  if (kind == 'F' || kind == 'S') return false;      // half a picture is in: wait for the rest
  if (starting) for (int i = 0; i < sliding; i++) slides[i].began = now - slides[i].began;
  bool changed = redraw;
  for (int i = 0; i < sliding; i++) {
    Slide& s = slides[i];
    uint32_t t = (now - s.began) % (s.wait + s.way * 1000u / s.speed);
    int at = t < s.wait ? 0 : (t - s.wait) * s.speed / 1000 % s.way;
    if (at == s.at && !redraw) continue;
    s.at = at; changed = true;
    size_t row = (s.way + 7) / 8;
    for (int y = 0; y < s.h; y++) {
      const uint8_t* d = s.dots + y * row;
      uint16_t* p = &canvas.px[s.y + y][s.x];
      for (int x = 0, k = at; x < s.w; x++, k = k + 1 == s.way ? 0 : k + 1) p[x] = d[k >> 3] >> (7 - (k & 7)) & 1 ? s.color : s.back;
      canvas.changed |= 1ull << (s.y + y);
    }
  }
  redraw = starting = false;
  return changed;
}
