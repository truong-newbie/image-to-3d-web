"""Sequential 2D Virtual Mirror pipeline: HairFastGAN preset hair swap + FASHN VTON v1.5."""

from __future__ import annotations

import argparse
import gc
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

PKG_DIR = Path(__file__).resolve().parent
REPO_ROOT = PKG_DIR.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from character_pipeline.static_garment_3d import (
    VALID_CATEGORIES,
    VALID_GENDERS,
    prepare_square_rgba,
    resolve_person_template,
)

HAIR_PRESETS_DIR = REPO_ROOT / "character_pipeline" / "assets" / "hair_presets"
HAIR_MANIFEST_PATH = HAIR_PRESETS_DIR / "manifest.json"
DEFAULT_HAIR_ID = "keep"
SAFE_ID_RE = re.compile(r"^[a-z0-9_-]+$")


def list_hair_presets() -> List[Dict[str, Any]]:
    """Return all declared preset hairstyles (always keeping `'keep'` first)."""
    if not HAIR_MANIFEST_PATH.is_file():
        return [{"id": DEFAULT_HAIR_ID, "label": "Giữ nguyên tóc gốc", "gender": "any", "image": None, "preview": None}]
    payload = json.loads(HAIR_MANIFEST_PATH.read_text(encoding="utf-8"))
    presets = list(payload.get("presets", []))
    if not any(p.get("id") == DEFAULT_HAIR_ID for p in presets):
        presets.insert(0, {"id": DEFAULT_HAIR_ID, "label": "Giữ nguyên tóc gốc", "gender": "any", "image": None, "preview": None})
    return presets


def resolve_hair_preset(hair_id: Optional[str]) -> Optional[Path]:
    """Validate `hair_id` safely and return its portrait path, or `None` for `'keep'`."""
    key = (hair_id or DEFAULT_HAIR_ID).strip().lower()
    if not SAFE_ID_RE.fullmatch(key):
        raise ValueError(f"Invalid hair_id {hair_id!r}.")
    if key == DEFAULT_HAIR_ID:
        return None
    presets = {str(p.get("id", "")).lower(): p for p in list_hair_presets()}
    entry = presets.get(key)
    if entry is None:
        raise ValueError(f"Unsupported hair preset {hair_id!r}; expected one of {tuple(presets.keys())}.")
    rel = entry.get("image")
    if not rel:
        return None
    target = (HAIR_PRESETS_DIR / str(rel)).resolve()
    root_resolved = HAIR_PRESETS_DIR.resolve()
    if root_resolved not in target.parents:
        raise ValueError(f"Hair preset path escapes asset directory: {rel!r}")
    if not target.is_file():
        raise FileNotFoundError(f"Hair preset image not found: {target}")
    return target


def detect_face_box(image: Image.Image) -> Optional[Tuple[int, int, int, int]]:
    """Best-effort frontal face bounding box `(x, y, w, h)` using OpenCV Haar if installed."""
    try:
        import cv2  # type: ignore

        cascade_path = getattr(cv2.data, "haarcascades", "") + "haarcascade_frontalface_default.xml"
        if not Path(cascade_path).is_file():
            return None
        clf = cv2.CascadeClassifier(cascade_path)
        gray = cv2.cvtColor(np.asarray(image.convert("RGB")), cv2.COLOR_RGB2GRAY)
        faces = clf.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(40, 40))
        if len(faces) == 0:
            return None
        # Pick largest detected face box
        x, y, w, h = max(faces, key=lambda b: int(b[2]) * int(b[3]))
        return int(x), int(y), int(w), int(h)
    except Exception:
        return None


def compute_head_crop_box(
    width: int,
    height: int,
    face_box: Optional[Tuple[int, int, int, int]] = None,
) -> Tuple[int, int, int, int]:
    """Compute a clamped square `(x0, y0, x1, y1)` region covering head, hair, and upper neck."""
    if width <= 0 or height <= 0:
        raise ValueError(f"Invalid image dimensions: {width}x{height}")

    if face_box is not None:
        fx, fy, fw, fh = face_box
        cx = fx + fw * 0.5
        cy = fy + fh * 0.42
        side = max(64, int(round(max(fw, fh) * 2.55)))
    else:
        cx = width * 0.5
        cy = height * 0.17
        side = max(64, int(round(min(width, height * 0.36))))

    side = min(side, width, height)
    half = side * 0.5
    x0 = int(round(max(0.0, min(float(width - side), cx - half))))
    y0 = int(round(max(0.0, min(float(height - side), cy - half))))
    return x0, y0, x0 + side, y0 + side


def blend_head_patch(
    full_image: Image.Image,
    edited_head: Image.Image,
    box: Tuple[int, int, int, int],
    feather_px: int = 18,
) -> Image.Image:
    """Feather-blend an edited square head patch seamlessly back onto `full_image`."""
    base = full_image.convert("RGB")
    x0, y0, x1, y1 = [int(v) for v in box]
    pw = max(1, x1 - x0)
    ph = max(1, y1 - y0)
    patch = edited_head.convert("RGB").resize((pw, ph), Image.Resampling.LANCZOS)

    mask = Image.new("L", (pw, ph), 0)
    pad = max(2, min(pw // 6, ph // 6, int(feather_px)))
    draw = ImageDraw.Draw(mask)
    draw.ellipse((pad, pad, max(pad + 1, pw - pad), max(pad + 1, ph - pad)), fill=255)
    blur_radius = max(1.0, min(pw, ph) * 0.06, float(feather_px) * 0.45)
    mask = mask.filter(ImageFilter.GaussianBlur(radius=blur_radius))

    out = base.copy()
    out.paste(patch, (x0, y0), mask)
    return out


def align_edited_head_to_crop(target_crop: Image.Image, edited_head: Image.Image) -> Image.Image:
    """Re-register HairFastGAN's aligned portrait back onto `target_crop`'s eye/face geometry."""
    dst_box = detect_face_box(target_crop)
    src_box = detect_face_box(edited_head)
    if dst_box is None or src_box is None:
        return edited_head.resize(target_crop.size, Image.Resampling.LANCZOS)

    dx, dy, dw, dh = dst_box
    sx, sy, sw, sh = src_box
    if sw <= 8 or sh <= 8 or dw <= 8 or dh <= 8:
        return edited_head.resize(target_crop.size, Image.Resampling.LANCZOS)

    scale = 0.5 * ((dw / float(sw)) + (dh / float(sh)))
    new_w = max(16, int(round(edited_head.width * scale)))
    new_h = max(16, int(round(edited_head.height * scale)))
    scaled = edited_head.convert("RGB").resize((new_w, new_h), Image.Resampling.LANCZOS)

    dst_cx = dx + dw * 0.5
    dst_cy = dy + dh * 0.5
    src_cx = (sx + sw * 0.5) * scale
    src_cy = (sy + sh * 0.5) * scale
    ox = int(round(dst_cx - src_cx))
    oy = int(round(dst_cy - src_cy))

    canvas = target_crop.convert("RGB").copy()
    mask = Image.new("L", (new_w, new_h), 0)
    pad = max(2, min(new_w // 8, new_h // 8))
    ImageDraw.Draw(mask).ellipse((pad, pad, max(pad + 1, new_w - pad), max(pad + 1, new_h - pad)), fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(radius=max(2.0, min(new_w, new_h) * 0.05)))
    canvas.paste(scaled, (ox, oy), mask)
    return canvas


def run_hairfast_transfer(
    face_crop: Image.Image,
    hair_ref_path: Path,
    work_dir: Path,
    hairfast_python: Optional[str] = None,
    hairfast_dir: Optional[str] = None,
) -> Image.Image:
    """Execute HairFastGAN in its isolated environment and return edited RGB crop."""
    py_bin = hairfast_python or os.environ.get("HAIRFAST_PYTHON", "/content/miniconda3/envs/hairfast/bin/python")
    repo_dir = Path(hairfast_dir or os.environ.get("HAIRFAST_DIR", "/content/HairFastGAN"))

    if not Path(py_bin).exists() or not repo_dir.exists():
        raise RuntimeError(
            "HairFastGAN chưa được cài trên môi trường hiện tại. Hãy bật ENABLE_HAIR_TRANSFER=True trong colab_backend.ipynb."
        )

    work_dir.mkdir(parents=True, exist_ok=True)
    in_face = work_dir / "hair_in_face.png"
    out_face = work_dir / "hair_out_face.png"
    face_crop.convert("RGB").save(in_face)

    script = (
        "import gc, sys, torch; "
        f"sys.path.insert(0, {str(repo_dir)!r}); "
        "from PIL import Image; "
        "from torchvision.utils import save_image; "
        "from hair_swap import HairFast, get_parser; "
        "args = get_parser().parse_args([]); "
        "hf = HairFast(args); "
        f"out = hf.swap(face_img={str(in_face)!r}, shape_img={str(hair_ref_path)!r}, color_img={str(hair_ref_path)!r}, align=True); "
        "img_out = out[0] if isinstance(out, (tuple, list)) else out; "
        f"img_out.save({str(out_face)!r}) if isinstance(img_out, Image.Image) else save_image(img_out.clamp(0, 1) if hasattr(img_out, 'clamp') else img_out, {str(out_face)!r}); "
        "del hf; gc.collect(); "
        "torch.cuda.empty_cache() if torch.cuda.is_available() else None"
    )
    sub_env = os.environ.copy()
    py_dir = str(Path(py_bin).resolve().parent)
    sub_env["PATH"] = f"{py_dir}{os.pathsep}{sub_env.get('PATH', '')}"
    try:
        subprocess.run(
            [py_bin, "-c", script],
            cwd=str(repo_dir),
            env=sub_env,
            capture_output=True,
            text=True,
            check=True,
        )
    except subprocess.CalledProcessError as exc:
        tail = ((exc.stderr or "") + "\n" + (exc.stdout or "")).strip()[-800:]
        raise RuntimeError(f"HairFastGAN lỗi (exit {exc.returncode}): {tail}") from exc
    with Image.open(out_face) as edited:
        return edited.convert("RGB")


def run_virtual_mirror_2d(
    garment_path: Path,
    out_dir: Path,
    person_path: Optional[Path] = None,
    gender: str = "female",
    category: str = "one-pieces",
    hair_id: str = DEFAULT_HAIR_ID,
    weights_dir: str = "comfy_character_pipeline/weights/fashn_vton_1_5",
    seed: int = 42,
    hair_transfer_fn: Optional[Callable[[Image.Image, Path], Image.Image]] = None,
    vton_fn: Optional[Callable[[Image.Image, Image.Image, str], Image.Image]] = None,
) -> Dict[str, Any]:
    """Run sequential hair swap (optional) + FASHN VTON v1.5 garment try-on on real or template person."""
    norm_cat = (category or "").strip().lower()
    if norm_cat not in VALID_CATEGORIES:
        raise ValueError(f"Unsupported category {category!r}; expected {VALID_CATEGORIES}.")
    norm_gender = (gender or "female").strip().lower()
    if norm_gender not in VALID_GENDERS:
        raise ValueError(f"Unsupported gender {gender!r}; expected {VALID_GENDERS}.")

    hair_ref = resolve_hair_preset(hair_id)
    src_person_path = Path(person_path) if person_path is not None else resolve_person_template(norm_gender)
    if not src_person_path.is_file():
        raise FileNotFoundError(f"Person image not found: {src_person_path}")
    if not Path(garment_path).is_file():
        raise FileNotFoundError(f"Garment image not found: {garment_path}")

    out_dir.mkdir(parents=True, exist_ok=True)
    with Image.open(src_person_path) as p_im:
        person_img = p_im.convert("RGB")
    with Image.open(garment_path) as g_im:
        garment_img = g_im.convert("RGB")

    hair_applied = False
    if hair_ref is not None:
        face_box = detect_face_box(person_img)
        crop_box = compute_head_crop_box(person_img.width, person_img.height, face_box=face_box)
        head_crop = person_img.crop(crop_box)
        if hair_transfer_fn is not None:
            swapped_head = hair_transfer_fn(head_crop, hair_ref)
        else:
            swapped_head = run_hairfast_transfer(head_crop, hair_ref, out_dir)
        aligned_head = align_edited_head_to_crop(head_crop, swapped_head)
        person_img = blend_head_patch(person_img, aligned_head, crop_box)
        hair_applied = True
        person_img.save(out_dir / "mirror_hair_step.png")

    if vton_fn is not None:
        dressed_rgb = vton_fn(person_img, garment_img, norm_cat).convert("RGB")
    else:
        import torch  # type: ignore
        from fashn_vton import TryOnPipeline  # type: ignore

        vton = TryOnPipeline(weights_dir=str(weights_dir))
        dressed_rgb = vton(
            person_image=person_img,
            garment_image=garment_img,
            category=norm_cat,
            num_timesteps=20,
            seed=int(seed),
        ).images[0].convert("RGB")
        del vton
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()

    result_path = out_dir / "mirror_result.png"
    rgba_path = out_dir / "mirror_result_rgba.png"
    dressed_rgb.save(result_path)
    prepare_square_rgba(dressed_rgb, size=1024).save(rgba_path)

    return {
        "person_image": str(src_person_path),
        "garment_image": str(garment_path),
        "category": norm_cat,
        "hair_id": (hair_id or DEFAULT_HAIR_ID).strip().lower(),
        "hair_applied": hair_applied,
        "result_image": str(result_path),
        "result_rgba": str(rgba_path),
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="2D Virtual Mirror (Hair preset swap + FASHN VTON v1.5).")
    parser.add_argument("--person", type=Path, default=None, help="Full-body person photo (defaults to gender template).")
    parser.add_argument("--gender", default="female", choices=VALID_GENDERS)
    parser.add_argument("--garment", required=True, type=Path, help="Garment photo path.")
    parser.add_argument("--category", default="one-pieces", choices=VALID_CATEGORIES)
    parser.add_argument("--hair-id", default=DEFAULT_HAIR_ID, help="Hair preset ID or 'keep'.")
    parser.add_argument("--out-dir", default=Path("character_pipeline/outputs/virtual_mirror"), type=Path)
    parser.add_argument("--weights-dir", default="comfy_character_pipeline/weights/fashn_vton_1_5")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    hair_ref = resolve_hair_preset(args.hair_id)
    person_path = args.person or resolve_person_template(args.gender)
    args.out_dir.mkdir(parents=True, exist_ok=True)

    if args.dry_run:
        manifest = {
            "person_image": str(person_path),
            "garment_image": str(args.garment),
            "category": args.category,
            "hair_id": args.hair_id,
            "hair_ref": str(hair_ref) if hair_ref else None,
            "out_dir": str(args.out_dir),
        }
        out_manifest = args.out_dir / "mirror_manifest.json"
        out_manifest.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"[virtual_mirror_2d] Dry-run manifest -> {out_manifest}")
        return 0

    report = run_virtual_mirror_2d(
        garment_path=args.garment,
        out_dir=args.out_dir,
        person_path=person_path,
        gender=args.gender,
        category=args.category,
        hair_id=args.hair_id,
        weights_dir=args.weights_dir,
        seed=args.seed,
    )
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.path[:] = [p for p in sys.path if Path(p or ".").resolve() != PKG_DIR]
    raise SystemExit(main())
