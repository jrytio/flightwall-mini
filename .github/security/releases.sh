#!/usr/bin/env bash
# The images built from the last merges into main, as a JSON list like ["sha-1a2b3c4", ...].
#   releases.sh        the last five
#   releases.sh TAG    the newest security rebuild of that one, or the tag itself if there is none
set -euo pipefail
cd "$(dirname "$0")"
TAGS=$(skopeo list-tags docker://ghcr.io/jrytio/flightwall-mini | jq -r '.Tags[]')
if [ $# = 1 ]; then { echo "$1"; grep -E "^$1-cve-[0-9.]+$" <<<"$TAGS" || true; } | sort -V | tail -1; exit; fi
git rev-list --first-parent --abbrev-commit --abbrev=7 -100 origin/main | sed 's/^/sha-/' | { grep -xF "$(grep -E '^sha-[0-9a-f]{7}$' <<<"$TAGS")" || true; } | sed -n 1,5p | jq -Rnc '[inputs]'
