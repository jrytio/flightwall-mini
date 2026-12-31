#!/bin/sh
# The wall on this computer, for trying things out: http://localhost:8770
# Changes in app/ show up by themselves after a second or two. Settings live in data/, apart from those of the real one.
#   tools/local.sh         start it (again)
#   WALL_RECEIVER=http://192.168.1.40/tar1090 tools/local.sh   the same, with your own receiver
#   tools/local.sh stop    stop it
#   tools/local.sh logs    see what it says
set -e
cd "$(dirname "$0")/.."
case "$1" in
  stop) docker rm -f flightwall-local >/dev/null; echo "Stopped"; exit ;;
  logs) exec docker logs -f --tail 50 flightwall-local ;;
esac
[ -f data/config.json ] || { echo "First put a config.json in data/ (see config.example.json)"; exit 1; }
docker build -q -t flightwall:local . >/dev/null
docker rm -f flightwall-local >/dev/null 2>&1 || true
docker run -d --init --name flightwall-local -p 127.0.0.1:8770:8770 --user "$(id -u):$(id -g)" -e TZ="${TZ:-America/New_York}" -e WALL_RECEIVER="$WALL_RECEIVER" \
  -v "$PWD/data:/data" -v "$PWD/app:/srv/app:ro" -v "$PWD/tools:/srv/tools:ro" flightwall:local python -m tools.dev >/dev/null
echo "Running at http://localhost:8770"
