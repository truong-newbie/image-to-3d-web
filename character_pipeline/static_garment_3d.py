"""Shared static garment-to-3D pipeline: FASHN VTON try-on -> Hunyuan3D-2 / Multi-view TRELLIS."""

from __future__ import annotations

import argparse
import gc
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

TEMPLATE_PEOPLE: Dict[str, Path] = {
    "female": REPO_ROOT / "character_pipeline" / "assets" / "templates" / "female_apose.png",
    "male": REPO_ROOT / "character_pipeline" / "assets" / "templates" / "male_apose.png",
}
VALID_GENDERS = tuple(TEMPLATE_PEOPLE.keys())
VALID_CATEGORIES = ("one-pieces", "tops", "bottoms")
VALID_ENGINES = ("hunyuan", "trellis_mv", "both")


def resolve_person_template(gender: str) -> Path:
    key = (gender or "").strip().lower()
    if key not in TEMPLATE_PEOPLE:
        raise ValueError(f"Unsupported gender {gender!r}; expected one of {VALID_GENDERS}.")
    path = TEMPLATE_PEOPLE[key]
    if not path.is_file():
        raise FileNotFoundError(f"Built-in A-pose template not found: {path}")
    return path


def validate_static_garment_args(gender: str, category: str, engine: str) -> Tuple[str, str, str]:
    g = (gender or "").strip().lower()
    c = (category or "").strip().lower()
    e = (engine or "").strip().lower()
    if g not in VALID_GENDERS:
        raise ValueError(f"Unsupported gender {gender!r}; expected {VALID_GENDERS}.")
    if c not in VALID_CATEGORIES:
        raise ValueError(f"Unsupported category {category!r}; expected {VALID_CATEGORIES}.")
    if e not in VALID_ENGINES:
        raise ValueError(f"Unsupported engine {engine!r}; expected {VALID_ENGINES}.")
    return g, c, e


def prepare_square_rgba(image: Image.Image, size: int = 1024, rembg_session: Any = None) -> Image.Image:
    """Remove studio white background (if opaque) and center subject inside a square RGBA canvas."""
    has_meaningful_alpha = False
    if image.mode == "RGBA":
        alpha_arr = np.asarray(image)[:, :, 3]
        if np.any(alpha_arr < 245):
            has_meaningful_alpha = True

    if has_meaningful_alpha:
        rgba = image.convert("RGBA")
    else:
        rgb = image.convert("RGB")
        removed: Optional[Image.Image] = None
        try:
            import rembg  # type: ignore

            sess = rembg_session or rembg.new_session("u2net")
            removed = rembg.remove(rgb, session=sess).convert("RGBA")
        except Exception:
            removed = None

        if removed is not None:
            rgba = removed
        else:
            # Lightweight near-white studio background fallback when rembg isn't installed.
            arr = np.asarray(rgb, dtype=np.uint8)
            is_white = np.all(arr >= 242, axis=2)
            out_arr = np.dstack([arr, np.where(is_white, 0, 255).astype(np.uint8)])
            rgba = Image.fromarray(out_arr, mode="RGBA")

    arr = np.asarray(rgba)
    ys, xs = np.where(arr[:, :, 3] > 24)
    if len(xs) == 0 or len(ys) == 0:
        return rgba.resize((size, size), Image.Resampling.LANCZOS)

    x0, x1 = int(xs.min()), int(xs.max()) + 1
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    cropped = rgba.crop((x0, y0, x1, y1))
    cw, ch = cropped.size
    inner_target = max(16, int(round(size * 0.86)))
    scale = inner_target / float(max(cw, ch))
    nw, nh = max(1, int(round(cw * scale))), max(1, int(round(ch * scale)))
    resized = cropped.resize((nw, nh), Image.Resampling.LANCZOS)

    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    canvas.paste(resized, ((size - nw) // 2, (size - nh) // 2), resized)
    return canvas


def slice_zero123_grid(
    grid_image: Image.Image,
    cols: Optional[int] = None,
    rows: Optional[int] = None,
) -> List[Image.Image]:
    """Crop a Zero123++ output sheet (default 2x3 portrait or 3x2 landscape) into individual views."""
    w, h = grid_image.size
    if cols is None or rows is None:
        if h >= w:
            cols, rows = 2, 3
        else:
            cols, rows = 3, 2
    tile_w = max(1, w // cols)
    tile_h = max(1, h // rows)
    views: List[Image.Image] = []
    for r in range(rows):
        for c in range(cols):
            views.append(grid_image.crop((c * tile_w, r * tile_h, (c + 1) * tile_w, (r + 1) * tile_h)))
    return views


def normalize_mesh_upright(mesh: Any, target_height: float = 1.70) -> Any:
    """Center a static trimesh/Scene on X/Z, place bottom at Y=0, and scale height cleanly."""
    bounds = getattr(mesh, "bounds", None)
    if bounds is None or len(bounds) != 2:
        return mesh
    bmin, bmax = np.asarray(bounds[0], dtype=float), np.asarray(bounds[1], dtype=float)
    span = bmax - bmin
    height = float(span[1])
    if height <= 1e-4:
        return mesh
    scale = float(target_height) / height
    cx = 0.5 * float(bmin[0] + bmax[0])
    cz = 0.5 * float(bmin[2] + bmax[2])
    mat = np.eye(4, dtype=float)
    mat[0, 0] = scale
    mat[1, 1] = scale
    mat[2, 2] = scale
    mat[0, 3] = -cx * scale
    mat[1, 3] = -float(bmin[1]) * scale
    mat[2, 3] = -cz * scale
    mesh.apply_transform(mat)
    return mesh


def generate_multiview_set(
    front_rgba: Image.Image,
    zero123_pipe: Any = None,
    steps: int = 28,
) -> List[Image.Image]:
    """Return [front_rgba, +selected Zero123++ views] on white/RGBA canvas for TRELLIS multi-image."""
    if zero123_pipe is None:
        return [front_rgba]
    rgb_white = Image.new("RGB", front_rgba.size, (255, 255, 255))
    rgb_white.paste(front_rgba, (0, 0), front_rgba)
    sheet = zero123_pipe(rgb_white, num_inference_steps=int(steps)).images[0]
    tiles = slice_zero123_grid(sheet)
    rembg_sess = None
    try:
        import rembg  # type: ignore

        rembg_sess = rembg.new_session("u2net")
    except Exception:
        rembg_sess = None
    # Use front input plus azimuth 30/90/210/270 tiles prepared cleanly as RGBA.
    selected = [front_rgba]
    for idx in (0, 1, 3, 4):
        if idx < len(tiles):
            selected.append(prepare_square_rgba(tiles[idx], size=518, rembg_session=rembg_sess))
    return selected


def run_hunyuan_static(
    dressed_rgba: Image.Image,
    out_glb: Path,
    model_id: str = "tencent/Hunyuan3D-2",
    steps: int = 30,
) -> Path:
    """Run Hunyuan3D-2 Shape -> free VRAM -> Paint PBR Texture -> normalized static GLB."""
    import torch  # type: ignore
    from hy3dgen.shapegen import Hunyuan3DDiTFlowMatchingPipeline  # type: ignore
    from hy3dgen.texgen import Hunyuan3DPaintPipeline  # type: ignore

    out_glb.parent.mkdir(parents=True, exist_ok=True)
    shape_pipe = Hunyuan3DDiTFlowMatchingPipeline.from_pretrained(model_id)
    mesh = shape_pipe(image=dressed_rgba, num_inference_steps=int(steps))[0]
    del shape_pipe
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()

    paint_pipe = Hunyuan3DPaintPipeline.from_pretrained(model_id)
    textured = paint_pipe(mesh, image=dressed_rgba)
    del paint_pipe
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()

    normalize_mesh_upright(textured, target_height=1.70)
    textured.export(str(out_glb))
    return out_glb


def run_trellis_multiview_static(
    dressed_rgba: Image.Image,
    out_glb: Path,
    trellis_pipeline: Any = None,
    zero123_pipe: Any = None,
    seed: int = 1,
    simplify: float = 0.88,
    texture_size: int = 2048,
    multi_algo: str = "stochastic",
) -> Path:
    """Synthesize multi-view projections with Zero123++ (if given) and run high-detail TRELLIS."""
    import torch  # type: ignore
    from trellis.pipelines import TrellisImageTo3DPipeline  # type: ignore
    from trellis.utils import postprocessing_utils  # type: ignore

    if zero123_pipe is not None and trellis_pipeline is not None and hasattr(trellis_pipeline, "cpu"):
        trellis_pipeline.cpu()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()

    views = generate_multiview_set(dressed_rgba, zero123_pipe=zero123_pipe)
    if zero123_pipe is not None and hasattr(zero123_pipe, "to"):
        try:
            zero123_pipe.to("cpu")
        except Exception:
            pass
        if torch.cuda.is_available():
            torch.cuda.empty_cache()

    pipe = trellis_pipeline or TrellisImageTo3DPipeline.from_pretrained("microsoft/TRELLIS-image-large")
    if hasattr(pipe, "cuda"):
        pipe.cuda()
    if len(views) > 1:
        outputs = pipe.run_multi_image(views, seed=int(seed), mode=multi_algo)
    else:
        outputs = pipe.run(views[0], seed=int(seed))

    if torch.cuda.is_available():
        torch.cuda.empty_cache()

    glb = postprocessing_utils.to_glb(
        outputs["gaussian"][0],
        outputs["mesh"][0],
        simplify=float(simplify),
        texture_size=int(texture_size),
        verbose=False,
    )
    normalize_mesh_upright(glb, target_height=1.70)
    out_glb.parent.mkdir(parents=True, exist_ok=True)
    glb.export(str(out_glb))
    del outputs
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
    return out_glb


def build_static_garment_manifest(
    gender: str,
    garment_path: Path,
    category: str,
    engine: str,
    out_dir: Path,
    tryon_image: Optional[Path] = None,
    outputs: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    return {
        "gender": gender,
        "person_template": str(resolve_person_template(gender)),
        "garment_image": str(garment_path),
        "category": category,
        "engine": engine,
        "out_dir": str(out_dir),
        "tryon_image": str(tryon_image) if tryon_image else None,
        "outputs": outputs or {},
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Static garment-to-3D CLI (FASHN VTON -> Hunyuan3D-2 / TRELLIS-MV).")
    parser.add_argument("--gender", default="female", choices=VALID_GENDERS)
    parser.add_argument("--garment", required=True, help="Input 2D garment image path.")
    parser.add_argument("--category", default="one-pieces", choices=VALID_CATEGORIES)
    parser.add_argument("--engine", default="both", choices=VALID_ENGINES)
    parser.add_argument("--out-dir", default="character_pipeline/outputs/static_garment", type=Path)
    parser.add_argument("--weights-dir", default="comfy_character_pipeline/weights/fashn_vton_1_5")
    parser.add_argument("--dressed-rgba", type=Path, default=None, help="Optional pre-generated dressed RGBA image (skips VTON).")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    g, c, e = validate_static_garment_args(args.gender, args.category, args.engine)
    garment_path = Path(args.garment)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    if args.dry_run:
        manifest = build_static_garment_manifest(g, garment_path, c, e, out_dir)
        manifest_path = out_dir / "static_manifest.json"
        manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"[static_garment] Dry-run manifest -> {manifest_path}")
        return 0

    import torch  # type: ignore

    if args.dressed_rgba is not None and Path(args.dressed_rgba).is_file():
        tryon_path = Path(args.dressed_rgba)
        dressed_rgba = Image.open(tryon_path).convert("RGBA")
    else:
        if not garment_path.is_file():
            raise FileNotFoundError(f"Garment image not found: {garment_path}")
        from fashn_vton import TryOnPipeline  # type: ignore

        person_img = Image.open(resolve_person_template(g)).convert("RGB")
        garment_img = Image.open(garment_path).convert("RGB")
        vton = TryOnPipeline(weights_dir=str(args.weights_dir))
        dressed_rgb = vton(person_image=person_img, garment_image=garment_img, category=c, num_timesteps=20, seed=int(args.seed)).images[0]
        del vton
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()

        tryon_path = out_dir / "char_custom.png"
        dressed_rgb.save(tryon_path)
        dressed_rgba = prepare_square_rgba(dressed_rgb, size=1024)
        dressed_rgba.save(out_dir / "char_custom_rgba.png")

    produced: Dict[str, str] = {}
    if e in ("hunyuan", "both"):
        hun_path = run_hunyuan_static(dressed_rgba, out_dir / "static_hunyuan.glb")
        produced["hunyuan"] = str(hun_path)
    if e in ("trellis_mv", "both"):
        z123 = None
        try:
            from diffusers import DiffusionPipeline, EulerAncestralDiscreteScheduler  # type: ignore

            z123 = DiffusionPipeline.from_pretrained(
                "sudo-ai/zero123plus-v1.2",
                custom_pipeline="sudo-ai/zero123plus-pipeline",
                torch_dtype=torch.float16,
            )
            z123.scheduler = EulerAncestralDiscreteScheduler.from_config(z123.scheduler.config, timestep_spacing="trailing")
            z123.to("cuda")
        except Exception as exc:
            print(f"[static_garment] Zero123++ unavailable ({exc}); falling back to single-view TRELLIS 2048px.")
        tre_path = run_trellis_multiview_static(
            dressed_rgba,
            out_dir / "static_trellis_mv.glb",
            zero123_pipe=z123,
            seed=args.seed,
        )
        if z123 is not None:
            del z123
            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        produced["trellis_mv"] = str(tre_path)

    manifest = build_static_garment_manifest(g, garment_path, c, e, out_dir, tryon_image=tryon_path, outputs=produced)
    manifest_path = out_dir / "static_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(manifest, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
