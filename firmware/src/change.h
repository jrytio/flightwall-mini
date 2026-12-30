// One screen makes way for the next. The server says how; the wall does every step itself, so it is smooth however slow the Wi-Fi is.
// The same sums are in app/change.py. Plain C++, so it can be tested without the wall.
#pragma once
#include "canvas.h"

enum Style : uint8_t { FADE = 1, CROSS, DISSOLVE, PUSH };

struct Change {
  bool on = false;           // the old picture is kept, and the wall is on its way to the new one (or waits for it to come in)

  // Keeps what is on the wall now. Without memory for that nothing happens: then the new picture is simply there.
  void start(const Canvas& c, uint8_t style, uint16_t ms, uint32_t now);
  void arrived(uint32_t now) { if (on && !going) { going = true; began = now; } }      // the new picture is in the canvas
  bool ready() const { return on && going; }
  int at(uint32_t now) const;                                      // 0 to 256, and 256 is the end
  void row(const Canvas& c, int y, int at, uint8_t* rgb) const;    // W times red, green, blue
  void stop();
  ~Change() { stop(); }

 private:
  uint16_t* old = nullptr;
  uint8_t style = 0;
  bool going = false;
  uint16_t ms = 0;
  uint32_t began = 0;
};
