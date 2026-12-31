#!/usr/bin/env bash
# Rebuild a released image with every CVE fix there is, and test it.
#   rebuild.sh sha-1a2b3c4 OUT     leaves OUT/image.tar.gz, OUT/tag and OUT/fixes.txt if that fixes something
# Only the base image and the Python packages change. The app and the wall's firmware are taken from the image, so
# neither newer code nor other firmware comes along. Publishes nothing.
set -euo pipefail
cd "$(dirname "$0")/../.."
HERE=$PWD/.github/security
RELEASE=$1; mkdir -p "$2"; OUT=$(cd "$2" && pwd)
WORK=$(mktemp -d); NAME=flightwall-cve-$$
trap 'docker rm -f $NAME-old $NAME-new $NAME-smoke >/dev/null 2>&1 || true; rm -rf "$WORK" || true' EXIT
GRYPE=anchore/grype:v0.124.0@sha256:4a04a5aa499cf7b31034a7a64adc098d642ab35b76535db878503dfacf8e9a77

scan() { docker save "$1" -o "$WORK/scan.tar"; docker run --rm -v "$WORK":/w -v flightwall-grype:/db -e GRYPE_DB_CACHE_DIR=/db "$GRYPE" -q docker-archive:/w/scan.tar -o json --file "/w/$2"; }

OLD=ghcr.io/jrytio/flightwall-mini:$("$HERE/releases.sh" "$RELEASE")
echo "from: $OLD"
docker pull -q --platform linux/amd64 "$OLD" >/dev/null
scan "$OLD" old.json

# The image's own files, on top of the commit it was built from (for the Dockerfile and the tests).
REV=$(docker inspect -f '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$OLD")
[[ $REV =~ ^[0-9a-f]{40}$ && sha-${REV:0:7} = "$RELEASE" ]] || { echo "::error::$OLD says it was built from '$REV'"; exit 1; }
mkdir "$WORK/src"; git archive "$REV" | tar -x -C "$WORK/src"
docker create --platform linux/amd64 --name $NAME-old "$OLD" >/dev/null
docker cp -q $NAME-old:/srv "$WORK/old"
for d in "$WORK"/old/*/; do rm -rf "${WORK:?}/src/$(basename "$d")"; done
cp -R "$WORK/old/." "$WORK/src/"

python3 "$HERE/fixes.py" bump "$WORK/old.json" "$WORK/src/requirements.txt"
diff "$WORK/old/requirements.txt" "$WORK/src/requirements.txt" || true
docker build -q --pull --no-cache --platform linux/amd64 -t $NAME \
  --label org.opencontainers.image.revision="$REV" \
  --label org.opencontainers.image.source=https://github.com/jrytio/flightwall-mini "$WORK/src" >/dev/null
scan $NAME new.json

python3 "$HERE/fixes.py" compare "$WORK/old.json" "$WORK/new.json" > "$WORK/fixes.txt"
echo '{"matches": []}' > "$WORK/none.json"
python3 "$HERE/fixes.py" compare "$WORK/new.json" "$WORK/none.json" | sed -n '/./s/^/::notice::fixed upstream, but not in a version this image can take: /p'
if ! grep -q . "$WORK/fixes.txt"; then echo "Nothing to fix today."; exit 0; fi
echo "fixes:"; cat "$WORK/fixes.txt"

echo "The app, and the wall's firmware in it, are the same"
docker create --platform linux/amd64 --name $NAME-new $NAME >/dev/null
docker cp -q $NAME-new:/srv "$WORK/new"
diff -r -x requirements.txt "$WORK/old" "$WORK/new"
[ -s "$WORK/new/app/firmware/wall.bin" ]

# Starts now and is asked below, after the tests.
mkdir "$WORK/data"
echo '{"lat": 39.7392, "lon": -104.9903}' > "$WORK/data/config.json"
echo '{"off": true, "off_from": "00:00", "off_to": "23:59"}' > "$WORK/data/settings.json"
chmod -R a+rwX "$WORK/data"
docker run -d --platform linux/amd64 --name $NAME-smoke --read-only --cap-drop ALL --security-opt no-new-privileges --user 1000:1000 --memory 384m -v "$WORK/data":/data $NAME >/dev/null

echo "The server's own tests"      # they expect no bundled firmware
rm -rf "$WORK/src/app/firmware"
docker run --rm --platform linux/amd64 --network none --user 0 -v "$WORK/src":/srv:ro $NAME python -W ignore -m unittest tests.test_wall

echo "It starts and answers, locked down"
for i in $(seq 60); do
  docker exec $NAME-smoke python -c "import urllib.request as u; [u.urlopen('http://127.0.0.1:8770' + p, timeout=4).read() for p in ('/healthz', '/api/status', '/', '/firmware.bin')]" 2>/dev/null && break
  [ "$i" -lt 60 ] || { docker logs --tail 30 $NAME-smoke; echo "::error::the rebuilt image doesn't come up"; exit 1; }
  sleep 1
done

docker tag $NAME "flightwall-tested:$RELEASE"
docker save "flightwall-tested:$RELEASE" | gzip -1 > "$OUT/image.tar.gz"
cp "$WORK/fixes.txt" "$OUT/fixes.txt"
echo "$RELEASE" > "$OUT/tag"
echo "Ready to publish."
