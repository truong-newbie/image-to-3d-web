#!/usr/bin/env bash
# Headless setup for Blender 4.2 LTS + MPFB2 (CC0 human/faceunits) + VRM Add-on on Ubuntu/Colab GPU.
set -euo pipefail

INSTALL_ROOT="${CHARACTER_PIPELINE_ROOT:-/content/blender_tools}"
BLENDER_URL="${BLENDER_URL:-https://download.blender.org/release/Blender4.2/blender-4.2.0-linux-x64.tar.xz}"
BLENDER_DIR="$INSTALL_ROOT/blender"

mkdir -p "$INSTALL_ROOT" /tmp/char_addons

if ! command -v ffmpeg >/dev/null 2>&1; then
  apt-get update -qq && apt-get install -y -qq ffmpeg libxi6 libxxf86vm1 libxfixes3 libxrender1 libgl1
fi

if [ ! -x "$BLENDER_DIR/blender" ]; then
  echo "[1/4] Downloading Blender 4.2 LTS..."
  wget -q "$BLENDER_URL" -O /tmp/blender.tar.xz
  rm -rf "$BLENDER_DIR"
  mkdir -p "$BLENDER_DIR"
  tar -xf /tmp/blender.tar.xz -C "$BLENDER_DIR" --strip-components=1
  rm -f /tmp/blender.tar.xz
fi

ln -sf "$BLENDER_DIR/blender" /usr/local/bin/blender

resolve_latest_zip() {
  local repo="$1"
  python3 - "$repo" <<'PY'
import json, sys, urllib.request
repo = sys.argv[1]
url = f"https://api.github.com/repos/{repo}/releases/latest"
req = urllib.request.Request(url, headers={"User-Agent": "trellis-char-pipeline"})
with urllib.request.urlopen(req, timeout=20) as resp:
    data = json.load(resp)
for asset in data.get("assets", []):
    name = asset.get("name", "").lower()
    if name.endswith(".zip") and "source" not in name:
        print(asset["browser_download_url"])
        sys.exit(0)
sys.exit(1)
PY
}

echo "[2/4] Downloading VRM-Addon-for-Blender and MPFB2..."
VRM_ZIP_URL="${VRM_ZIP_URL:-$(resolve_latest_zip saturday06/VRM-Addon-for-Blender)}"
MPFB_ZIP_URL="${MPFB_ZIP_URL:-$(resolve_latest_zip makehumancommunity/mpfb2)}"

wget -q "$VRM_ZIP_URL" -O /tmp/char_addons/vrm_addon.zip
wget -q "$MPFB_ZIP_URL" -O /tmp/char_addons/mpfb2.zip

echo "[3/4] Installing and enabling Blender addons headlessly..."
"$BLENDER_DIR/blender" -b --python-expr "
import addon_utils, bpy, sys
for path in ['/tmp/char_addons/vrm_addon.zip', '/tmp/char_addons/mpfb2.zip']:
    bpy.ops.preferences.addon_install(filepath=path, overwrite=True)

discovered = [mod.__name__ for mod in addon_utils.modules()]
print('Discovered addons:', discovered)

vrm_ok = False
mpfb_ok = False
for mod_name in discovered:
    low = mod_name.lower()
    if 'vrm' in low or 'mpfb' in low:
        bpy.ops.preferences.addon_enable(module=mod_name)
        print('Enabled addon module:', mod_name)
        if 'vrm' in low:
            vrm_ok = True
        if 'mpfb' in low:
            mpfb_ok = True

bpy.ops.wm.save_userpref()
if not (vrm_ok and mpfb_ok):
    print(f'Missing required addons (vrm_ok={vrm_ok}, mpfb_ok={mpfb_ok})', file=sys.stderr)
    sys.exit(1)
"

echo "[4/4] Installing Python mocap dependencies (mediapipe + opencv)..."
pip install -q mediapipe opencv-python-headless numpy scipy

echo "Setup finished! Blender binary: $BLENDER_DIR/blender"
