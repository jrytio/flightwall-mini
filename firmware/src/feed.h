// Reads what the server sends. The stream is a row of messages: one letter, a length (2 bytes, low byte first), then that many bytes.
//   F  picture: 8 bytes saying which rows changed (bit 0 = top row), then 256 bytes (RGB565) for each of those rows
//   T  time: seconds since 1970 (4 bytes) and seconds to add for local time (4 bytes, signed)
//   L  brightness: 1 byte, 0 to 100
//   S  long lines the wall slides along by itself, in place of the ones before. How many (1 byte), then for each: x, y, width and height of
//      its place (1 byte each), dots until it starts over (2), milliseconds it waits before it moves (2), dots a second (1), milliseconds it
//      has been going (2), its color and the color behind it (RGB565), then its dots: one bit each, the left one highest, whole bytes a row
//   C  the next picture takes the place of this one gradually: how (1 byte, see change.h) and how many milliseconds that takes (2)
//   U  newest firmware: "version sha256 size"
// Letters the wall doesn't know are skipped, so the server can learn new ones first.
#pragma once
#include <stddef.h>
#include "canvas.h"

struct Slide {
  uint8_t x, y, w, h, speed;
  uint16_t way, wait, color, back;
  const uint8_t* dots;
  uint32_t began;            // the moment it stood still at its beginning
  int at;                    // how far it is on the wall now, -1 = not drawn yet
};

struct Feed {
  Canvas& canvas;
  uint32_t pictures = 0;     // how many whole pictures came in
  uint32_t epoch = 0;
  int32_t zone = 0;
  uint8_t style = 0;
  uint16_t styleMs = 0;
  uint8_t light = 70;
  char offer[112] = "";
  bool gotTime = false, gotLight = false, gotOffer = false, gotChange = false;  // the reader sets these back

  explicit Feed(Canvas& c) : canvas(c) {}
  void restart() { have = 0; kind = 0; sliding = 0; redraw = false; }
  // Takes bytes as they come. Stops after a whole picture so it can be shown, and before a change so the old one can be kept; gives back how many bytes it used, or -1 when the stream makes no sense.
  int take(const uint8_t* data, size_t n);
  bool halfway() const { return kind == 'F' || kind == 'S'; }      // part of a picture is in: not the moment to show it
  // Puts the long lines where they belong at this moment (in milliseconds). True when that changed the picture.
  bool slide(uint32_t now);

 private:
  uint8_t head[3], small[111], kind = 0;
  uint16_t length = 0, done = 0, have = 0;
  uint64_t mask = 0;
  int row = 0;
  Slide slides[3];
  uint8_t lines[1536];       // the last S message
  int sliding = 0;
  bool redraw = false, starting = false;
  bool finish();
  bool readSlides();
};
