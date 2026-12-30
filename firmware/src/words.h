// Small text helpers, kept apart from the chip so they can be tested.
#pragma once
#include <stddef.h>
#include <stdint.h>
#include <string>

std::string jsonText(const std::string& s);                              // "..." with everything risky escaped
// "192.168.1.5:8770" or "server.local", which means port 8770, or "https://wall.example.com", which means encrypted and port 443
bool splitHost(const std::string& s, std::string& host, uint16_t& port, bool& secure);
std::string bareHost(const std::string& s);                               // without the https://
std::string formValue(const std::string& body, const std::string& name); // from "ssid=My+Wi-Fi&pass=..."
std::string tidyHost(std::string s);                                      // " http://server:8770/" -> "server:8770". https:// stays
// Answers a phone that asks for the address behind any name: ours. `out` needs 540 bytes. 0: nothing to say.
size_t nameReply(const uint8_t* question, size_t n, uint8_t* out, const uint8_t ip[4]);
bool readOffer(const char* s, std::string& version, std::string& sha, uint32_t& size);

// The start of a server's answer, a letter at a time, up to the empty line before the body.
struct Reply {
  int code = 0;
  long length = -1;                        // of the body, -1 when the server doesn't say
  bool done = false, bad = false;
  void take(char c);

 private:
  std::string line;
  size_t total = 0;
};
