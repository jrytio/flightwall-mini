# FlightWall Mini, run by your own server

New firmware for a retail **FlightWall Mini** (a 128 x 64 LED wall) and a small server that decides what it shows:
the planes over your house, the interesting ones on their way, your airport's board, and flights you follow.

![The screens, with made-up data](docs/screens.png)

A fork of [pbarcio/flightwall-mini](https://github.com/pbarcio/flightwall-mini) that keeps only what is about planes. New here: unusual planes are
announced from far away, favorites and filters decide what else gets a turn, the wall slides long lines and fades between screens by itself,
and it can reach its server over HTTPS.

## Philosophy

- **Only planes.** Everything on the wall is about flights. The clock and weather are just what it shows while the sky is empty.
- **Worth looking up for.** A wall that shows everything is soon ignored. The big and unusual types you pick are announced from far away, with
  the time and the direction to look; rare and military planes when they come close. Everyday traffic has to pass your filters.
- **Calm.** Screens fade from one to the next. Only an alert may flash.
- **Yours.** It runs at home, without an account, and the plane service never hears where you live. The original software is saved first, and one
  command puts it back.

## Architecture

The server is the brain, and the wall works like a small web browser: it opens a connection and shows what it is sent.

```
 plane positions,          +------------------+  one open connection  +--------------+
 routes, timetable  -----> |    the server    | --------------------> |   the wall   |
                           |  (one container) |   changed rows,       |  (ESP32-S3)  |
 your phone or PC   <----> |                  |   brightness, time    |              |
 (live picture, settings)  +------------------+   new firmware        +--------------+
```

- **The server** (Python) asks for the planes nearby, picks the ones worth showing, decides whose turn it is and draws every screen. It
  also serves the web page with the live picture and all settings. New screens and rules never need new firmware.
- **The wall** (C++) keeps one connection open and gets only the rows of the picture that changed. With an `https://` address it checks the server's
  certificate and never falls back to plain.
- **What has to be smooth happens on the wall:** it slides long lines and fades between screens by itself, so Wi-Fi can't make them stutter.
- **Updates come over the same address.** The server offers new firmware, the wall checks its checksum and tries it for five minutes. If it
  crashes or can't hear the server, the wall goes back to the old one.

| Folder | What |
| --- | --- |
| `app/` | The server. `sources.py` and `airport.py` get the news, `watch.py` picks the planes, `turns.py` decides whose turn it is, `scenes.py` draws |
| `firmware/` | The wall's own program (PlatformIO), `build.sh` to compile it and `usb.sh` to install it |
| `docs/` | [Setting up the server](docs/setup.md), [flashing the wall](docs/flashing.md) |
| `tests/` | `test_wall.py` for the server, `test_firmware.py` runs the wall's own C++ against it |
| `tools/` | `local.sh` to try changes on your computer, the Flighty reader, and what makes the generated files |

## Set it up

1. **[Start the server](docs/setup.md)** and look at the live picture on its page. No wall needed for this.
2. **[Open the wall and put the firmware on it](docs/flashing.md).** You need a screwdriver, a USB-A to USB-A data cable and a Linux computer with Docker.
3. **Scan the QR code** on the wall with your phone and pick your Wi-Fi.

Before you start:

- It is made for the Huidu **HD-WF2** board (rev V7.2, **ESP32-S3**) and was tested on two walls that have it. Newer Minis with USB-C ports may
  be different inside. Look before you flash.
- Opening the wall probably ends your warranty, and you do all this at your own risk.
- This is a hobby project. It has nothing to do with the makers of FlightWall.

## What it shows

| Screen | Needs |
| --- | --- |
| Big and unusual planes on their way: when they are nearest and where to look | nothing |
| Favorites: the wall flashes when a type, flight number or registration of yours is coming | nothing |
| Planes overhead: airline, route, type, height, distance and direction | nothing |
| Rare and military planes, and the first of a type ever seen at your place | nothing |
| A small radio tower on planes your own antenna hears, and planes only it hears | your own ADS-B receiver with tar1090 |
| Airport board: landed, landing, taxiing and departed | nothing |
| ...with cities, gates, delays and what leaves next | a FlightAware AeroAPI key |
| Followed flights: when they leave, where they are, when they land | a flight number, or the Flighty app on a Mac |
| Clock and weather, while there are no planes | Home Assistant, for the weather |

## Privacy

- Your position stays on your server. The plane service is only asked about the area around the nearest airport.
- Keys stay in the data folder. The page takes keys but never shows them again.
- The page has no sign-in. Keep it inside your home network, or put it behind a proxy that asks who you are. Don't open port 8770 to the internet.

## Thanks to

- [pbarcio/flightwall-mini](https://github.com/pbarcio/flightwall-mini), which this is a fork of: the first server, the firmware and the way to put it on the wall.
- [TheFlightWall_OSS](https://github.com/AxisNimble/TheFlightWall_OSS), which gave the idea. No code of it is used here.
- [mattackerman808/flightwall](https://github.com/mattackerman808/flightwall), who showed that a retail Mini can be flashed and brought back.
- [HD-WF1-WF2-LED-MatrixPanel-DMA](https://github.com/mrcodetastic/HD-WF1-WF2-LED-MatrixPanel-DMA) for the pins of the board, and
  [ESP32-HUB75-MatrixPanel-DMA](https://github.com/mrcodetastic/ESP32-HUB75-MatrixPanel-DMA) for driving the panel.
- [adsb.fi](https://adsb.fi/) for plane positions (free for personal use), [adsbdb](https://www.adsbdb.com/) and
  [VRS standing data](https://github.com/vradarserver/standing-data) for routes and for what kind of aircraft a type is,
  [airline-logos](https://github.com/Jxck-S/airline-logos), [OurAirports](https://ourairports.com/data/) for the list of airports.
- [flighty-mcp](https://github.com/LukasHaas/flighty-mcp) for how to read Flighty's database.
- [QR Code generator](https://www.nayuki.io/page/qr-code-generator-library) by Project Nayuki (MIT, in `firmware/lib`), and the X11
  bitmap fonts in `app/fonts/` (their terms are at the top of each file).

The rest is under the [MIT License](LICENSE). Airline and app names and logos belong to their owners.
