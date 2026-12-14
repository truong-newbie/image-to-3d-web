#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
DOWNLOADS="$ROOT/character_pipeline/assets/guide/downloads"
mkdir -p "$DOWNLOADS"

fetch() {
  local url="$1" out="$2" fallback="${3:-}"
  if [ ! -s "$out" ]; then
    echo "Downloading $(basename "$out")"
    if ! curl --fail --location --retry 3 --output "$out" "$url"; then
      if [ -n "$fallback" ]; then
        echo "Primary failed, trying mirror $(basename "$out")"
        curl --fail --location --retry 3 --output "$out" "$fallback"
      else
        return 1
      fi
    fi
  fi
}

fetch "${MAKEHUMAN_SYSTEM_ASSETS_URL:-https://files.makehumancommunity.org/asset_packs/makehuman_system_assets/makehuman_system_assets_cc0.zip}" \
  "$DOWNLOADS/makehuman_system_assets_cc0.zip" \
  "https://files2.makehumancommunity.org/asset_packs/makehuman_system_assets/makehuman_system_assets_cc0.zip"
fetch "${MAKEHUMAN_DRESS01_URL:-https://files.makehumancommunity.org/asset_packs/dress01/dress01_cc0.zip}" \
  "$DOWNLOADS/dress01_cc0.zip" \
  "https://files2.makehumancommunity.org/asset_packs/dress01/dress01_cc0.zip"

# The free UAL is distributed through Quaternius' itch.io download endpoint.
# If itch.io changes the endpoint, download the free Standard ZIP from the
# official page and place it at downloads/ual/Universal Animation Library[Standard].zip.
UAL_DIR="$DOWNLOADS/ual"
mkdir -p "$UAL_DIR"
UAL_FILE="$UAL_DIR/Universal Animation Library[Standard].zip"
if [ ! -s "$UAL_FILE" ]; then
  python3 - "$UAL_FILE" <<'PY'
import json
import sys
import urllib.parse
import urllib.request

out = sys.argv[1]
url = "https://quaternius.itch.io/universal-animation-library/file/17958403?source=game_download&as_props=1"
request = urllib.request.Request(
    url,
    data=urllib.parse.urlencode({"csrf_token": ""}).encode(),
    headers={"User-Agent": "TRELLIS-guide-asset-fetch/1.0"},
)
try:
    with urllib.request.urlopen(request, timeout=60) as response:
        payload = json.load(response)
    download_url = payload.get("url")
    if not download_url:
        raise RuntimeError("itch.io did not return a free download URL")
    request = urllib.request.Request(download_url, headers={"User-Agent": "TRELLIS-guide-asset-fetch/1.0"})
    with urllib.request.urlopen(request, timeout=180) as response, open(out, "wb") as target:
        target.write(response.read())
except Exception as exc:
    print(
        f"UAL auto-download unavailable: {exc}. Procedural CC0 actions remain available. "
        "To use UAL, download the free Standard ZIP from "
        "https://quaternius.itch.io/universal-animation-library and place it at " + out
    )
PY
fi

echo "Downloaded guide assets under $DOWNLOADS"
