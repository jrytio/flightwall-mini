// One connection to the server: plain, or encrypted when its address starts with https://.
#pragma once
#include <Arduino.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <memory>

// An encrypted connection takes about 45 KB, so there may only ever be one, and never next to the setup page.
class Link {
 public:
  bool connect(const String& address, int ms);
  bool say(const String& text);
  bool connected() { return wire().connected(); }
  int available() { return max(0, wire().available()); }          // an encrypted one says -1 when it breaks
  int read(uint8_t* into, size_t room) { return wire().read(into, room); }
  void stop();

 private:
  WiFiClient plain;
  std::unique_ptr<WiFiClientSecure> safe;                         // only there while it is needed: it is big
  WiFiClient& wire() { return safe ? *safe : plain; }
};

bool netSafe(const String& address);
// Asks for a path and reads the answer up to its body. The number the server says (200 is good), or 0 when it says nothing sensible.
int netGet(Link& net, const String& address, const String& path, int ms, long* length = nullptr);
