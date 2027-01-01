# Setting up the server

You need a computer that is always on and has Docker: a NAS, a mini PC, a Raspberry Pi with a 64-bit system.

## 1. Start it

```sh
git clone https://github.com/jrytio/flightwall-mini
cd flightwall-mini
mkdir data
cp config.example.json data/config.json
chmod 600 data/config.json
```

Edit `data/config.json`:

- Set `lat` and `lon` to your home. They stay on your server.
- **Delete `ha`** if you don't have Home Assistant. Planes and the clock don't need it.

The smallest file that works:

```json
{ "lat": 39.7392, "lon": -104.9903 }
```

Set your time zone in `docker-compose.yml`. The container runs as user 1000, which has to own the data folder.
If `id -u` says something else, change `user:` there too. Then:

```sh
docker compose up -d --build
```

Open `http://YOUR-SERVER:8770`. You see the wall's picture live, before you have touched any hardware.

**Your own domain** in front of it, like `wall.example.com`? Put it into `config.json`: `"hosts": ["wall.example.com"]`. The wall's page only
answers to plain addresses, names without a dot, names for home networks (`.local`, `.lan`, `.home.arpa`…) and the names listed there. That way
another website can't read it through your browser. There is no login, so don't put it on the internet without one in front.

## 2. Make it yours

Everything else is on the page:

- **Screens:** switch them on and off, drag them into your order, set how long each stays. The play button shows an example on the wall.
- **Flights:** follow a flight by its number.
- **Settings:** your airport (the nearest one to begin with), brightness, hours in which the wall is off (no service is asked anything then), which planes are neat enough to show from far away, which sides you can see, your favorites that make the wall flash, the filters for all other planes, and who gets a turn when not all fit in one round.
- **Connections:** what is connected, and what isn't answering.

## Connect more

After a change to `config.json`, restart the container: `docker compose restart`.

**Home Assistant** (`ha`), for the weather next to the clock: make a long-lived access token on your profile page, under Security, and name a
`weather` entity.

**Your own ADS-B receiver** (tar1090, as in ultrafeeder, readsb and most feeder images): put the address of its map into `WALL_RECEIVER` in
`docker-compose.yml`, like `http://192.168.1.40/tar1090`, and run `docker compose up -d`. Then:

- A small radio tower at the bottom of the screen marks the planes your antenna hears. That includes those whose position comes from MLAT: your antenna hears them,
  and other receivers help to work out where they are. What ground stations pass on (TIS-B, ADS-R) doesn't count.
- When your antenna hasn't heard the plane for 10 seconds, the waves of the tower go out and a red light comes on. They are back the moment it hears the plane again. The wall looks
  every 2 seconds. Without any tower, your antenna never had that plane, or the receiver doesn't answer.
- Planes that the public service doesn't have join the others. Those, and all military planes your antenna hears, pass every filter, come from any
  distance, and get their turn together with the neat planes. It takes up to a minute until it is certain that nobody else has one. To know, the wall asks the public
  service for everything within 250 nautical miles of the airport, once a minute.
- When the public plane service doesn't answer, the planes your receiver hears stay on the wall.

The wall only reads `data/aircraft.json` there, and sends nothing to it.

**The airport's timetable:** without a key the airport board knows what the free radar sees: landing, landed, taxiing, departed. Cities, gates,
delays and what leaves next come from [FlightAware AeroAPI](https://www.flightaware.com/commercial/aeroapi/).

1. Sign up for the Personal plan and make an API key in its portal.
2. Paste it on the wall's page under Connections, Airport timetable.

In December 2026 that plan was for personal use, with the first $5 of each month free, and a page of 15 flights cost $0.005. Check that this
still holds. The wall asks for the whole day at 7 AM and for changes every hour until 8 PM. Even at a small airport that comes close to $4.50 a month.
It compares its own count with FlightAware's and stops for the month at $4.50; a busy airport gets there sooner. Those limits are at the top of `app/airport.py`.

**Flighty** (your flights and those of your friends): needs a Mac that is always on, with the Flighty app open. The server reads the app's database
over SSH and changes nothing in it.

1. On the Mac: System Settings, General, Sharing, turn on **Remote Login**, and in its options allow **full disk access for remote users**.
2. Let the server sign in with a key: `ssh-keygen -t ed25519 -f ~/.ssh/mac` and `ssh-copy-id -i ~/.ssh/mac YOU@YOUR-MAC`.
3. Try it. `--me` is the name the wall uses for you:

   ```sh
   python3 tools/flighty_sync.py data/flighty.json --mac YOU@YOUR-MAC --key ~/.ssh/mac --me Alex
   ```

4. Let cron run it every 15 minutes:

   ```
   */15 * * * * python3 /path/to/flightwall-mini/tools/flighty_sync.py /path/to/flightwall-mini/data/flighty.json --mac YOU@YOUR-MAC --key /home/you/.ssh/mac --me Alex
   ```

5. In Flighty's Dock menu choose Options, **Open at Login**. It probably only gets news while it is open, and the page tells you when it isn't.

This reads another app's private files, so an update of Flighty can break it.

## Updating

```sh
git pull
docker compose up -d --build
```

The wall reconnects by itself within seconds.

## When something is wrong

- **"HTTP 429" at Planes:** the free plane service answers one question a second for everybody behind your internet connection, and something else there is asking as well. The wall leaves it
  alone for a while and tries again by itself; up to 3 minutes it shows where the planes should be by now. Are you running a second copy to try things out? Let it use the planes of the first:
  put `"planes_from": "http://address-of-the-first:8770"` into its `config.json`, and it never asks the service itself.
- **A connection says "Not answering":** the page shows the kind of error next to it. `HTTP 401` means a wrong key.
- **"The wall doesn't know itself by this name":** add the name to `hosts` in `config.json`, see [above](#1-start-it).
- **The container keeps restarting:** `docker logs flightwall`. Most often the data folder belongs to another user, or `config.json` has a comma too many.
- **The wall says "Waiting for server":** see [the wall's side](flashing.md#when-something-is-wrong).
