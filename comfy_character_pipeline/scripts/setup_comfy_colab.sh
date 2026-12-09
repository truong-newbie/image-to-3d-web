#!/usr/bin/env bash
# Bootstrap ComfyUI + FASHN VTON v1.5 (Apache 2.0) + Wan2.2-Animate-14B (FP8) + DWPose + BiRefNet on Colab Pro L4 (24GB).
set -euo pipefail

COMFY_DIR="${COMFY_DIR:-/content/ComfyUI}"
FASHN_DIR="${FASHN_DIR:-/content/fashn-vton-1.5}"
FASHN_WEIGHTS_DIR="${FASHN_WEIGHTS_DIR:-/content/TRELLIS/comfy_character_pipeline/weights/fashn_vton_1_5}"

echo "[1/5] Installing system tools (ffmpeg, git)..."
if ! command -v ffmpeg >/dev/null 2>&1; then
  apt-get update -qq && apt-get install -y -qq ffmpeg
fi

echo "[2/5] Cloning ComfyUI & required custom nodes..."
if [ ! -d "$COMFY_DIR" ]; then
  git clone -q https://github.com/comfyanonymous/ComfyUI.git "$COMFY_DIR"
fi
pip install -q -r "$COMFY_DIR/requirements.txt"

CUSTOM_DIR="$COMFY_DIR/custom_nodes"
mkdir -p "$CUSTOM_DIR"

clone_node() {
  local url="$1"
  local folder="$2"
  if [ ! -d "$CUSTOM_DIR/$folder" ]; then
    git clone -q --depth 1 "$url" "$CUSTOM_DIR/$folder"
  fi
  if [ -f "$CUSTOM_DIR/$folder/requirements.txt" ]; then
    pip install -q -r "$CUSTOM_DIR/$folder/requirements.txt"
  fi
}

clone_node "https://github.com/kijai/ComfyUI-WanVideoWrapper.git" "ComfyUI-WanVideoWrapper"
clone_node "https://github.com/Kosinkadink/ComfyUI-VideoHelperSuite.git" "ComfyUI-VideoHelperSuite"
clone_node "https://github.com/Fannovel16/comfyui_controlnet_aux.git" "comfyui_controlnet_aux"
clone_node "https://github.com/1038lab/ComfyUI-RMBG.git" "ComfyUI-RMBG"

echo "[3/5] Installing FASHN VTON v1.5 (Apache 2.0) & downloading weights (~2GB)..."
if [ ! -d "$FASHN_DIR" ]; then
  git clone -q --depth 1 https://github.com/fashn-AI/fashn-vton-1.5.git "$FASHN_DIR"
fi
pip install -q -e "$FASHN_DIR"
mkdir -p "$FASHN_WEIGHTS_DIR"
if [ ! -f "$FASHN_WEIGHTS_DIR/model.safetensors" ]; then
  python3 "$FASHN_DIR/scripts/download_weights.py" --weights-dir "$FASHN_WEIGHTS_DIR"
fi

echo "[4/5] Downloading Wan2.2-Animate-14B FP8 & supporting ComfyUI models..."
pip install -q "huggingface_hub>=0.25" transformers accelerate onnxruntime-gpu

WAN_PRECISION="${WAN_PRECISION:-fp8_e4m3fn}"
WAN_FILE="Wan2_2-Animate-14B_fp8_e4m3fn_scaled_KJ.safetensors"
if [ "$WAN_PRECISION" = "fp8_e5m2" ]; then
  WAN_FILE="Wan2_2-Animate-14B_fp8_e5m2_scaled_KJ.safetensors"
fi

python3 - "$COMFY_DIR" "$WAN_FILE" <<'PY'
import os, sys
from pathlib import Path
from huggingface_hub import hf_hub_download

comfy = Path(sys.argv[1])
wan_file = sys.argv[2]
models = comfy / "models"
for sub in ("diffusion_models", "text_encoders", "clip_vision", "vae"):
    (models / sub).mkdir(parents=True, exist_ok=True)

downloads = [
    ("Kijai/WanVideo_comfy_fp8_scaled", f"Wan22Animate/{wan_file}", models / "diffusion_models"),
    ("Comfy-Org/Wan_2.1_ComfyUI_repackaged", "split_files/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors", models / "text_encoders"),
    ("Comfy-Org/Wan_2.1_ComfyUI_repackaged", "split_files/clip_vision/clip_vision_h.safetensors", models / "clip_vision"),
    ("Comfy-Org/Wan_2.1_ComfyUI_repackaged", "split_files/vae/wan_2.1_vae.safetensors", models / "vae"),
]

token = os.environ.get("HF_TOKEN") or None
for repo_id, filename, dest_dir in downloads:
    target = dest_dir / Path(filename).name
    if target.exists():
        print(f"  Already present: {target}")
        continue
    print(f"  Downloading {repo_id}/{filename} -> {dest_dir}")
    downloaded = hf_hub_download(
        repo_id=repo_id,
        filename=filename,
        local_dir=str(dest_dir),
        token=token,
    )
    dl_path = Path(downloaded)
    if dl_path.resolve() != target.resolve() and dl_path.exists():
        dl_path.replace(target)
PY

echo "[5/5] Setup finished!"
echo "  COMFY_DIR=$COMFY_DIR"
echo "  FASHN_WEIGHTS_DIR=$FASHN_WEIGHTS_DIR"
