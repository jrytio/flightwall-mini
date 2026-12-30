// Runs the wall's own code on a computer: the picture stream, the screens it draws itself and the text helpers.
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <unistd.h>
#include "../src/change.h"
#include "../src/feed.h"
#include "../src/screens.h"
#include "../src/trial.h"
#include "../src/words.h"

static Canvas c;

static void save(const char* path) {
  FILE* f = fopen(path, "wb");
  fwrite(c.px, 1, sizeof c.px, f);
  fclose(f);
}

int main(int n, char** a) {
  if (n > 2 && !strcmp(a[1], "stream")) {       // stdin -> parser in pieces of random size -> last picture to a file
    static Feed feed(c);
    static unsigned char buf[2048];
    srand(atoi(a[3]));
    c.clear();
    for (;;) {
      ssize_t got = read(0, buf, 1 + rand() % sizeof buf);
      if (got <= 0) break;
      for (int at = 0; at < got;) {
        int used = feed.take(buf + at, got - at);
        if (used < 0) { printf("broken\n"); return 3; }
        assert(used > 0);
        if (feed.gotChange) { feed.gotChange = false; printf("change%d,%d ", feed.style, feed.styleMs); }
        at += used;
      }
    }
    if (n > 4) {                                 // and then this many milliseconds go by, in steps
      uint32_t now = 0xFFFFFF00u, end = now + atoi(a[4]);      // the clock of the wall starts over every 49 days
      unsigned steps = 0;
      feed.slide(now);
      while (now != end) { now += end - now < 7 ? end - now : 7; steps += feed.slide(now); }
      printf("%u ", steps);
    }
    save(a[2]);
    printf("%u %u %d %d %s\n", feed.pictures, feed.epoch, feed.zone, feed.light, feed.offer);
    return 0;
  }
  if (n > 3 && !strcmp(a[1], "change")) {        // two pictures on stdin -> what is on the wall after this many milliseconds of a second. A third one: it is asked for in the middle
    static Canvas old, next;
    static Change change;
    int style = atoi(a[2]), ms = atoi(a[3]);
    uint32_t now = 0xFFFFFF00u;
    assert(fread(old.px, 1, sizeof old.px, stdin) == sizeof old.px && fread(c.px, 1, sizeof c.px, stdin) == sizeof c.px);
    change.start(old, style, 1000, now);
    assert(change.on && !change.ready());
    change.arrived(now += 40);
    assert(change.ready() && change.at(now) == 0 && change.at(now + 999) < 256 && change.at(now + 1000) == 256);
    if (fread(next.px, 1, sizeof next.px, stdin) == sizeof next.px) { change.start(c, style, 1000, now + ms); c = next; change.arrived(now); ms = 0; }
    for (int y = 0; y < H; y++) { unsigned char out[W * 3]; change.row(c, y, change.at(now + ms), out); fwrite(out, 1, sizeof out, stdout); }
    change.stop(); change.stop();
    change.start(c, 9, 1000, now); assert(!change.on);
    change.start(c, 1, 0, now); assert(!change.on);
    return 0;
  }
  if (n > 2 && !strcmp(a[1], "screens")) {
    auto to = [&](const char* s) { static char p[300]; snprintf(p, sizeof p, "%s/%s.raw", a[2], s); save(p); };
    screenSetup(c, "Wall-Setup", "48213907", "New here"); to("setup");
    screenSetup(c, "Wall-Setup", "00000000", "Set me up"); to("setup2");
    screenPhone(c, "192.168.4.1", false); to("phone");
    screenPhone(c, "192.168.4.1", true); to("reading");
    screenNote(c, "Joining Wi-Fi", "A network with a very long name", "", AMBER); to("joining");
    screenNote(c, "Wrong password", "Café Wi-Fi", "Try again on your phone", RED); to("wrong");
    screenNote(c, "No server", "192.168.1.20:8770", "Check it on your phone", RED); to("notower");
    screenAway(c, 1000000 * 86400L + 12 * 3600 + 5 * 60, true, "Waiting for server"); to("away");
    screenAway(c, 0, false, "Waiting for server"); to("away0");
    screenUpdate(c, 62); to("update");
    return 0;
  }
  if (n > 1 && !strcmp(a[1], "name")) {          // one question on stdin -> the answer
    static unsigned char q[600], out[540];
    const unsigned char ip[4] = {192, 168, 4, 1};
    size_t got = fread(q, 1, sizeof q, stdin);
    unsigned char* exact = (unsigned char*)malloc(got + !got);      // so that reading too far is noticed
    memcpy(exact, q, got);
    fwrite(out, 1, nameReply(exact, got, out, ip), stdout);
    free(exact);
    return 0;
  }
  Trial t;                                       // not new: nothing to decide
  assert(!t.failed(99 * 60000) && !t.passed(1000) && !t.passed(99 * 60000));
  t = Trial(); t.on = true;                      // never hears the server
  assert(!t.failed(5 * 60000) && t.failed(6 * 60000 + 1));
  t = Trial(); t.on = true;                      // hears it after 20 seconds: five minutes later it may stay
  for (uint32_t s = 20; s < 320; s += 5) assert(!t.passed(s * 1000) && !t.failed(s * 1000));
  assert(t.passed(320 * 1000));
  t = Trial(); t.on = true;                      // hears it once and never again
  assert(!t.passed(20000) && !t.failed(6 * 60000 + 1) && t.failed(20001 + 6 * 60000));
  std::string h, v, s;
  uint16_t p;
  bool safe;
  uint32_t size;
  assert(splitHost("192.168.1.20:8770", h, p, safe) && h == "192.168.1.20" && p == 8770 && !safe);
  assert(splitHost("server.local", h, p, safe) && p == 8770);
  assert(splitHost("a:1", h, p, safe) && p == 1);
  for (const char* bad : {"", ":80", "a b", "a/b", "a:", "a:0", "a:70000", "a:8x", "a\r\nX: y", "a:80:90"}) assert(!splitHost(bad, h, p, safe));
  assert(splitHost("https://wall.example.com", h, p, safe) && h == "wall.example.com" && p == 443 && safe);
  assert(splitHost("https://a:8443", h, p, safe) && h == "a" && p == 8443 && safe);
  for (const char* bad : {"https://", "https://:443", "https://a/b", "https://https://a", "http://a", "ftp://a", "https:/a", "https://a@b"}) assert(!splitHost(bad, h, p, safe));
  assert(tidyHost(" HTTPS://wall.example.com/ ") == "https://wall.example.com" && tidyHost("Http://a:1") == "a:1");      // never quietly less than asked for
  assert(bareHost("https://a:8443") == "a:8443" && bareHost("a:1") == "a:1");
  auto reply = [](const std::string& t) { Reply r; for (char c : t) r.take(c); return r; };
  Reply r = reply("HTTP/1.0 200 OK\r\nServer: x\r\nContent-LENGTH: 865712\r\n\r\nHTTP/1.0 500");
  assert(r.done && !r.bad && r.code == 200 && r.length == 865712);
  r = reply("HTTP/1.1 404 Not Found\r\n\r\n"); assert(r.done && r.code == 404 && r.length == -1);
  r = reply("HTTP/1.0 200 OK\r\nContent-Length: 5\r\n"); assert(!r.done && !r.bad);
  for (std::string bad : {std::string("\r\n"), std::string("hello\r\n"), std::string("HTTP/1.0 2x\r\n"), std::string(5000, 'a'), "HTTP/1.0 200 OK\r\n" + std::string(5000, 'a')}) { r = reply(bad); assert(r.bad && !r.done); }
  assert(jsonText("a\"b\\c\n<é") == "\"a\\\"b\\\\c\\u000a\\u003cé\"");
  std::string form = "ssid=My+Caf%C3%A9+%26+Bar&pass=a%2Bb%3D%25c%&server=+http%3A%2F%2F10.0.0.5%3A8770%2F";
  assert(formValue(form, "ssid") == "My Café & Bar" && formValue(form, "pass") == "a+b=%c%" && tidyHost(formValue(form, "server")) == "10.0.0.5:8770");
  assert(formValue(form, "sid") == "" && formValue("", "ssid") == "" && formValue("pass=", "pass") == "" && formValue("xssid=1&ssid=2", "ssid") == "2" && formValue("ssid=%4", "ssid") == "%4");
  assert(tidyHost(" / ") == "" && tidyHost("wall.local") == "wall.local");
  std::string sha(64, 'a');
  assert(readOffer(("0.2.0 " + sha + " 900000").c_str(), v, s, size) && v == "0.2.0" && s == sha && size == 900000);
  for (std::string bad : {std::string(""), std::string("0.2.0 abc 900000"), "0.2.0 " + sha + " 5", "0.2.0 " + sha + " 99999999", "0.2.0 " + sha, "0.2.0 " + std::string(64, 'z') + " 900000"}) assert(!readOffer(bad.c_str(), v, s, size));
  puts("ok");
}
