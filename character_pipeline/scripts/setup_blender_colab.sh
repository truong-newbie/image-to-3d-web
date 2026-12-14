#!/usr/bin/env bash
# Headless setup for Blender 4.2 LTS + MPFB2 (CC0) + VRM Add-on on Ubuntu/Colab GPU.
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

resolve_addon_zip() {
  local ext_id="$1"
  local gh_repo="$2"
  python3 - "$ext_id" "$gh_repo" <<'PY'
import json, sys, urllib.request

ext_id, gh_repo = sys.argv[1], sys.argv[2]

# 1. Prefer official Blender 4.2+ Extensions Platform API (no GitHub API rate limit, exact Extension format)
try:
    req = urllib.request.Request(
        "https://extensions.blender.org/api/v1/extensions/",
        headers={"User-Agent": "trellis-char-pipeline"},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        catalog = json.load(resp)
    for item in catalog.get("data", []):
        if str(item.get("id", "")).lower() == ext_id.lower() and item.get("archive_url"):
            print(item["archive_url"])
            sys.exit(0)
except Exception as exc:
    print(f"Extensions API lookup note ({ext_id}): {exc}", file=sys.stderr)

# 2. Fallback: scan GitHub releases (handles repos whose newest tag omits binary zip assets)
try:
    req = urllib.request.Request(
        f"https://api.github.com/repos/{gh_repo}/releases",
        headers={"User-Agent": "trellis-char-pipeline"},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        releases = json.load(resp)
    for rel in releases:
        assets = rel.get("assets", [])
        # Prefer Extension zip for Blender 4.2+ if available
        sorted_assets = sorted(
            assets,
            key=lambda a: ("extension" not in a.get("name", "").lower(), a.get("name", "")),
        )
        for asset in sorted_assets:
            name = asset.get("name", "").lower()
            if name.endswith(".zip") and "source" not in name:
                print(asset["browser_download_url"])
                sys.exit(0)
except Exception as exc:
    print(f"GitHub fallback lookup note ({gh_repo}): {exc}", file=sys.stderr)

sys.exit(1)
PY
}

echo "[2/4] Downloading VRM-Addon-for-Blender and MPFB2..."
VRM_ZIP_URL="${VRM_ZIP_URL:-$(resolve_addon_zip vrm saturday06/VRM-Addon-for-Blender)}"
MPFB_ZIP_URL="${MPFB_ZIP_URL:-$(resolve_addon_zip mpfb makehumancommunity/mpfb2)}"

echo "  VRM_ZIP_URL=$VRM_ZIP_URL"
echo "  MPFB_ZIP_URL=$MPFB_ZIP_URL"
wget -q "$VRM_ZIP_URL" -O /tmp/char_addons/vrm_addon.zip
wget -q "$MPFB_ZIP_URL" -O /tmp/char_addons/mpfb2.zip

echo "[3/4] Installing and enabling Blender addons headlessly..."
"$BLENDER_DIR/blender" --python-exit-code 1 -b --python-expr "
import addon_utils, bpy, importlib, sys, zipfile

for path in ['/tmp/char_addons/vrm_addon.zip', '/tmp/char_addons/mpfb2.zip']:
    with zipfile.ZipFile(path, 'r') as zf:
        has_manifest = any(name.endswith('blender_manifest.toml') for name in zf.namelist())
    if has_manifest and hasattr(bpy.ops, 'extensions'):
        print('Installing as Blender 4.2 extension:', path)
        bpy.ops.extensions.package_install_files(
            filepath=path,
            repo='user_default',
            enable_on_install=True,
        )
    else:
        print('Installing as legacy addon:', path)
        bpy.ops.preferences.addon_install(filepath=path, overwrite=True)

discovered = [mod.__name__ for mod in addon_utils.modules()]
print('Discovered modules:', [m for m in discovered if 'vrm' in m.lower() or 'mpfb' in m.lower()])

vrm_ok = False
mpfb_modules = []
for mod_name in discovered:
    low = mod_name.lower()
    if 'vrm' in low or 'mpfb' in low:
        try:
            bpy.ops.preferences.addon_enable(module=mod_name)
        except Exception:
            addon_utils.enable(mod_name, default_set=True, persistent=True)
        print('Enabled module:', mod_name)
        if 'vrm' in low:
            vrm_ok = True
        if 'mpfb' in low:
            mpfb_modules.append(mod_name)

bpy.ops.wm.save_userpref()

mpfb_import_ok = False
for pkg in ['mpfb'] + mpfb_modules:
    try:
        importlib.import_module(f'{pkg}.services.humanservice')
        mpfb_import_ok = True
        print('Verified MPFB2 import via:', pkg)
        break
    except Exception as exc:
        print('Import probe failed for', pkg, ':', exc)

if not (vrm_ok and mpfb_import_ok):
    print(f'Setup check failed: vrm_ok={vrm_ok}, mpfb_import_ok={mpfb_import_ok}', file=sys.stderr)
    sys.exit(1)
"

if [ "${INSTALL_MOCAP_DEPS:-1}" = "1" ]; then
  echo "[4/4] Installing optional video-mocap Python dependencies..."
  if python3 -c "import sys; sys.exit(0 if sys.version_info < (3, 13) else 1)"; then
    pip install -q "mediapipe>=0.10.14,<0.10.30" "opencv-python-headless<4.12" "numpy<2" scipy
  else
    echo "Python >= 3.13 detected; creating isolated Python 3.12 venv at /content/mp_venv for MediaPipe 0.10.x..."
    pip install -q uv
    uv venv -q -p 3.12 /content/mp_venv
    uv pip install -q --python /content/mp_venv/bin/python "mediapipe>=0.10.14,<0.10.30" "opencv-python-headless<4.12" "numpy<2" scipy
  fi
else
  echo "[4/4] Skipping video-mocap dependencies (not needed for guide character)."
fi

echo "Setup finished! Blender binary: $BLENDER_DIR/blender"
