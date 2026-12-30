// The wall: joins the Wi-Fi, shows what the server sends, and can be set up from a phone by scanning a code.
#include <Arduino.h>
#include <WiFi.h>
#include <esp_log.h>
#include <esp_task_wdt.h>
#include "canvas.h"
#include "change.h"
#include "feed.h"
#include "net.h"
#include "panel.h"
#include "portal.h"
#include "screens.h"
#include "store.h"
#include "update.h"
#include "words.h"

constexpr int BUTTON = 17;                  // S1 on the board
constexpr int SETUP_LIGHT = 30;
constexpr uint32_t MINUTE = 60000;
SET_LOOP_TASK_STACK_SIZE(12 * 1024);        // agreeing on the keys of an encrypted connection needs more than the usual 8

enum Mode { JOINING, LIVE, SETUP };
enum Why { NEW, ASKED, NO_WIFI, NO_SERVER };

static Canvas canvas;
static Feed feed(canvas);
static Change change;
static Link server;
static Mode mode;
static Why why;
static uint32_t since, lastData, lastTry, lastWifi, lastTold, noteUntil, clockAt;
static Phone shown = NOBODY;                 // what the setup screen says about a phone
static bool phoneLeft = false;
static bool fromServer = false;              // the picture on the wall came from the server
static volatile int reason = 0;             // why the last try to join failed

static void say(const char* title, const String& line1, const String& line2, uint16_t color, uint32_t ms = 0) {
  screenNote(canvas, title, line1.c_str(), line2.c_str(), color);
  panelShow(canvas);
  fromServer = false;
  noteUntil = ms ? millis() + ms : 0;
}

static void begin(const String& ssid, const String& pass) {
  reason = 0;
  WiFi.disconnect();
  WiFi.begin(ssid.c_str(), pass.length() ? pass.c_str() : nullptr);
}

static bool serverAnswers(const String& address) {
  Link net;
  if (netGet(net, address, "/healthz", 4000) != 200) return false;
  char text[3] = "";
  int have = 0;
  for (uint32_t t = millis(); have < 2 && millis() - t < 4000;) {
    if (net.available()) have += max(0, net.read((uint8_t*)text + have, 2 - have));
    else if (!net.connected()) break;
    else delay(2);
  }
  return !strcmp(text, "ok");
}

static void enterJoining() {
  mode = JOINING; since = lastTry = millis();
  portalStop();
  WiFi.mode(WIFI_STA);
  say("Joining Wi-Fi", saved.ssid, "Version " FW_VERSION, AMBER);
  begin(saved.ssid, saved.pass);
}

static void drawSetup() {
  static const char* TITLES[] = {"New here", "Set me up", "No Wi-Fi", "No server"};
  shown = portalPhone();
  if (shown == NOBODY) screenSetup(canvas, PORTAL_NAME, portalCode(), phoneLeft ? "Scan again" : TITLES[why]);
  else screenPhone(canvas, PORTAL_PAGE, shown == READING);
  phoneLeft = shown != NOBODY;
  panelLight(SETUP_LIGHT);
  panelShow(canvas);
  fromServer = false;
  noteUntil = 0;
}

static void enterSetup(Why w) {
  change.stop();
  server.stop();
  mode = SETUP; why = w; since = lastTry = millis();
  phoneLeft = false;
  WiFi.disconnect();
  panelLight(SETUP_LIGHT);
  say("One moment", "Looking for Wi-Fi", "", AMBER);
  portalStart();
  drawSetup();
}

static void enterLive() {
  portalStop();
  mode = LIVE; since = lastWifi = lastData = millis(); lastTry = 0;
  Serial.printf("on %s as %s, %d dBm, channel %d, access point %s\n", WiFi.SSID().c_str(), WiFi.localIP().toString().c_str(), (int)WiFi.RSSI(), (int)WiFi.channel(), WiFi.BSSIDstr().c_str());
}

// ---- setup: the phone's wish, and quietly trying the network we knew ----

static bool waitForWifi(uint32_t ms) {
  uint32_t t = millis();
  while (millis() - t < ms) {
    esp_task_wdt_reset();
    portalRun();
    if (WiFi.status() == WL_CONNECTED && WiFi.localIP()) return true;
    delay(5);
  }
  return false;
}

static void tryWish(const Wish& w) {
  say("Joining", w.ssid, "", AMBER);
  portalQuiet();
  begin(w.ssid, w.pass);
  if (!waitForWifi(25000)) {
    int r = reason;
    bool key = r == WIFI_REASON_4WAY_HANDSHAKE_TIMEOUT || r == WIFI_REASON_HANDSHAKE_TIMEOUT || r == WIFI_REASON_AUTH_FAIL || r == WIFI_REASON_MIC_FAILURE;
    String text = key ? "That password didn't work for " + w.ssid + "." : r == WIFI_REASON_NO_AP_FOUND ? w.ssid + " wasn't found. The wall only sees 2.4 GHz networks." : "Couldn't join " + w.ssid + ". Check the password and try again.";
    WiFi.disconnect();
    portalSay("error", text);
    say(key ? "Wrong password" : "Couldn't join", w.ssid, "Try again on your phone", RED, 8000);
    return;
  }
  bool secure = netSafe(w.server);
  if (secure) {                             // there isn't enough memory for the setup page and an encrypted connection
    portalSay("busy", "The wall joined " + w.ssid + " and now checks the server. This page closes; the wall shows how it went.");
    say("Joined Wi-Fi", "Checking the server", "", AMBER);
    for (uint32_t t = millis(); millis() - t < 4000;) { portalRun(); esp_task_wdt_reset(); delay(5); }
    portalStop();
  }
  bool ok = serverAnswers(w.server);
  saved.ssid = w.ssid; saved.pass = w.pass; saved.server = w.server; saved.proven = ok;
  storeSave();
  if (!ok && secure) {
    say("No server", bareHost(w.server.c_str()).c_str(), "Check its address", RED);
    for (uint32_t t = millis(); millis() - t < 6000;) { esp_task_wdt_reset(); delay(5); }
    enterSetup(NO_SERVER);
    return;
  }
  if (!ok) {
    portalSay("error", "The wall joined " + w.ssid + ", but the server didn't answer at " + w.server + ". Check that address under More, and that this network is allowed to reach the server.");
    say("No server", w.server, "Check it on your phone", RED, 8000);
    why = NO_SERVER;
    return;
  }
  portalSay("done", "The wall is on " + w.ssid + ". You can close this page.");
  say("Connected", w.ssid, "", GREEN);
  uint32_t t = millis();                    // leave the phone a moment to read it
  while (millis() - t < 5000) { portalRun(); esp_task_wdt_reset(); delay(5); }
  enterLive();
}

static void runSetup() {
  Wish w;
  if (portalWish(w)) { tryWish(w); lastTry = millis(); return; }
  if (noteUntil ? millis() > noteUntil : portalPhone() != shown) drawSetup();
  // Go back by itself when the Wi-Fi returns, unless a phone is busy here.
  bool unsure = !saved.proven && netSafe(saved.server);      // trying that one closes the setup page, so not too often
  uint32_t pause = why == ASKED || unsure ? 5 * MINUTE : MINUTE;
  if (!saved.ssid.length() || shown != NOBODY || millis() - lastTry < pause) return;
  lastTry = millis();
  if (WiFi.status() != WL_CONNECTED) {
    if (!portalFinds(saved.ssid)) return;     // trying to join takes the radio away from a phone for much longer
    begin(saved.ssid, saved.pass);
  }
  if (waitForWifi(12000) && (saved.proven || unsure || serverAnswers(saved.server))) { enterLive(); return; }      // live tries it for two minutes
  WiFi.disconnect();
  lastTry = millis();
}

// ---- the link to the server ----

static unsigned wallId() { return ESP.getEfuseMac() >> 24 & 0xFFFFFF; }

// How the wall is doing: signal, free memory and the least there ever was. On its own connection, because the feed only goes one way.
// Not at an https:// address: there is no memory for a second one of those. There the server hears it whenever the wall connects.
static void tellServer() {
  if (netSafe(saved.server)) return;
  char path[96];
  snprintf(path, sizeof path, "/alive?id=%06x&rssi=%d&heap=%u&low=%u", wallId(), (int)WiFi.RSSI(), (unsigned)ESP.getFreeHeap(), (unsigned)ESP.getMinFreeHeap());
  Link net;
  netGet(net, saved.server, path, 1000);
  net.stop();
}

static bool openFeed() {
  char path[160];
  snprintf(path, sizeof path, "/wall?id=%06x&v=%s&rssi=%d&heap=%u&slides=1&changes=1&starts=%s", wallId(), FW_VERSION, (int)WiFi.RSSI(), (unsigned)ESP.getFreeHeap(), storeNote("why").c_str());
  if (netGet(server, saved.server, path, 4000) != 200) { server.stop(); return false; }
  feed.restart(); lastData = millis(); storeNote("why", "");
  return true;
}

// What came from the server, or this moment of the way there.
static void show() {
  if (change.on && !change.ready()) return;      // the new picture is still coming in
  if (change.ready() && change.at(millis()) >= 256) { change.stop(); canvas.changed = ~0ull; }
  panelShow(canvas, change.on ? &change : nullptr);
}

static void runLive() {
  uint32_t now = millis();
  if (WiFi.status() == WL_CONNECTED) lastWifi = now;
  else if (now - lastWifi > 2 * MINUTE) { enterSetup(NO_WIFI); return; }
  else if (now - lastWifi > 15000 && now - lastTry > 20000) { lastTry = now; begin(saved.ssid, saved.pass); }

  static uint8_t buf[2048];
  if (server.connected() || server.available()) {
    int n = server.available() ? server.read(buf, sizeof buf) : 0;
    if (n > 0) lastData = now;
    for (int at = 0; at < n;) {
      uint32_t before = feed.pictures;
      int used = feed.take(buf + at, n - at);
      if (used < 0) { Serial.println("the stream makes no sense, starting over"); server.stop(); return; }
      at += used;
      if (feed.gotChange) { feed.gotChange = false; if (fromServer) change.start(canvas, feed.style, feed.styleMs, millis()); }
      if (feed.pictures == before) continue;
      change.arrived(millis());
      if (!fromServer) { fromServer = true; panelLight(feed.light); }
      feed.slide(millis());
      show();
      if (!saved.proven) { saved.proven = true; storeSave(); }
    }
    if (feed.gotTime) { feed.gotTime = false; clockAt = now; if (fromServer) updateWorks(); }      // comes every 5 seconds
    if (feed.gotLight) { feed.gotLight = false; panelLight(feed.light); }
    if (feed.gotOffer) {
      feed.gotOffer = false;
      if (updateWanted(feed.offer)) { server.stop(); change.stop(); updateInstall(feed.offer, canvas); lastTry = 0; fromServer = false; return; }
    }
    if (now - lastData > 15000) server.stop();
    if (!n && !change.on && now - lastTold > 5 * MINUTE) { lastTold = now; tellServer(); }
    if (fromServer && (feed.slide(millis()) || (change.on && !feed.halfway()))) show();       // the long lines and a change of screens go on by themselves
    if (!n) delay(2);
    return;
  }

  if (change.on) { change.stop(); canvas.changed = ~0ull; panelShow(canvas); }      // connecting again needs that memory

  // No link: keep the last picture for a moment, then show our own clock.
  if (now - lastData > 12000) {
    static uint32_t drawn = 0;
    if (fromServer || now - drawn > 1000) {
      drawn = now;
      screenAway(canvas, feed.epoch + feed.zone + (now - clockAt) / 1000, feed.epoch, WiFi.status() == WL_CONNECTED ? "Waiting for server" : "Waiting for Wi-Fi");
      panelShow(canvas);
      fromServer = false;
    }
    if (!saved.proven && now - since > 2 * MINUTE) { enterSetup(NO_SERVER); return; }
  }
  if (WiFi.status() == WL_CONNECTED && (!lastTry || now - lastTry > (netSafe(saved.server) ? 10000 : 3000))) { openFeed(); lastTry = millis(); }
  delay(5);
}

// ---- start ----

static void watchButton() {
  static uint32_t down = 0;
  static bool works = false;                // a line that never goes up isn't a button
  if (digitalRead(BUTTON)) { works = true; down = 0; return; }
  if (!works) return;
  if (!down) down = millis();
  if (millis() - down > 3000 && mode != SETUP) { down = 0; enterSetup(ASKED); }
}

void setup() {
  Serial.setTxTimeoutMs(0);                 // never wait for a computer that isn't there
  Serial.begin(115200);
  pinMode(BUTTON, INPUT_PULLUP);
  storeLoad();
  updateBoot();
  bool asked = storeThirdQuickStart();
  canvas.clear();
  if (!panelStart()) Serial.println("the panel didn't start: not enough memory?");
  panelLight(SETUP_LIGHT);
  say("Starting", "", "Version " FW_VERSION, WHITE);           // before the radio, which draws the most power: a black wall then means no power at all
  // why it started, once for every start since the server last heard from us (one hex digit each)
  String starts = storeNote("why") + String((int)esp_reset_reason() & 15, HEX);
  storeNote("why", starts.substring(starts.length() > 24 ? starts.length() - 24 : 0));
  esp_task_wdt_init(40, true);
  esp_task_wdt_add(nullptr);
  WiFi.persistent(false);
  WiFi.setHostname("flightwall");
  WiFi.setSleep(false);
  // With several access points of one name, join the strongest. By itself it takes the first one it hears, however weak.
  WiFi.setScanMethod(WIFI_ALL_CHANNEL_SCAN);
  WiFi.setSortMethod(WIFI_CONNECT_AP_BY_SIGNAL);
  WiFi.onEvent([](arduino_event_id_t, arduino_event_info_t info) {
    int r = info.wifi_sta_disconnected.reason;
    if (r != WIFI_REASON_ASSOC_LEAVE) reason = r;
    Serial.printf("wifi: not joined, reason %d\n", r);
  }, ARDUINO_EVENT_WIFI_STA_DISCONNECTED);
  // what a phone does on our own network, for the USB log
  WiFi.onEvent([](arduino_event_id_t e, arduino_event_info_t) {
    const char* what = e == ARDUINO_EVENT_WIFI_AP_START ? "network is up" : e == ARDUINO_EVENT_WIFI_AP_STOP ? "network is down" : e == ARDUINO_EVENT_WIFI_AP_STACONNECTED ? "phone joined" : e == ARDUINO_EVENT_WIFI_AP_STADISCONNECTED ? "phone left" : e == ARDUINO_EVENT_WIFI_AP_STAIPASSIGNED ? "phone got an address" : nullptr;
    if (what) Serial.printf("setup %lu: %s\n", millis(), what);
  });
  esp_log_level_set("wifi", ESP_LOG_INFO);
  Serial.printf("wall %s, %u bytes free\n", FW_VERSION, ESP.getFreeHeap());
  if (!saved.ssid.length()) enterSetup(NEW);
  else if (asked) enterSetup(ASKED);
  else enterJoining();
}

void loop() {
  esp_task_wdt_reset();
  watchButton();
  static bool calm = false;
  if (!calm && millis() > 10000) { calm = true; storeCalm(); }
  updateMind();
  portalRun();
  if (mode == LIVE) { runLive(); return; }
  if (mode == SETUP) { runSetup(); delay(2); return; }
  if (WiFi.status() == WL_CONNECTED && WiFi.localIP()) { enterLive(); return; }
  if (millis() - since > 2 * MINUTE) { enterSetup(NO_WIFI); return; }
  if (millis() - lastTry > 20000) { lastTry = millis(); begin(saved.ssid, saved.pass); }
  delay(20);
}
