#include "net.h"
#include <esp_task_wdt.h>
#include "roots.h"
#include "words.h"

constexpr int KNOCK = 4, SHAKE = 8;          // seconds for reaching an https:// server, and for agreeing on the keys

bool netSafe(const String& address) {
  std::string host;
  uint16_t port;
  bool secure;
  return splitHost(address.c_str(), host, port, secure) && secure;
}

bool Link::connect(const String& address, int ms) {
  std::string host;
  uint16_t port;
  bool secure;
  stop();
  if (!splitHost(address.c_str(), host, port, secure)) return false;
  if (!secure) {
    if (!plain.connect(host.c_str(), port, ms)) return false;
    plain.setNoDelay(true);
    return true;
  }
  // The certificate has to be for this very name and lead to one of ROOTS. There is no way around it, and none back to plain.
  // This library doesn't look at the dates: the wall has no clock before it has heard its server.
  safe.reset(new WiFiClientSecure());
  safe->setCACert(ROOTS);
  safe->setTimeout(KNOCK);
  safe->setHandshakeTimeout(SHAKE);
  esp_task_wdt_reset();
  uint32_t start = millis();
  bool ok = safe->connect(host.c_str(), port);
  esp_task_wdt_reset();
  char why[80] = "";
  if (!ok) safe->lastError(why, sizeof why);
  Serial.printf("https %s: %s %s after %lu ms, %u bytes free, least ever %u, stack left %u\n", host.c_str(), ok ? "ok" : "failed", why, millis() - start, ESP.getFreeHeap(), ESP.getMinFreeHeap(), (unsigned)uxTaskGetStackHighWaterMark(nullptr));
  if (!ok) stop();
  return ok;
}

bool Link::say(const String& text) { return wire().write((const uint8_t*)text.c_str(), text.length()) == text.length(); }

void Link::stop() {
  if (safe) safe->stop();
  safe.reset();
  plain.stop();
}

int netGet(Link& net, const String& address, const String& path, int ms, long* length) {
  if (!net.connect(address, ms)) return 0;
  Reply reply;
  if (net.say("GET " + path + " HTTP/1.0\r\nHost: " + bareHost(address.c_str()).c_str() + "\r\n\r\n")) {
    uint32_t start = millis();
    while (!reply.done && !reply.bad && millis() - start < (uint32_t)ms) {
      uint8_t c;
      if (net.available()) { if (net.read(&c, 1) == 1) reply.take(c); }
      else if (!net.connected()) break;
      else delay(2);
    }
  }
  if (!reply.done || reply.bad) { net.stop(); return 0; }
  if (length) *length = reply.length;
  return reply.code;
}
