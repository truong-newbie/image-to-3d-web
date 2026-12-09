"""Stage 1 CLI: Virtual Try-On with FASHN VTON v1.5 (Apache 2.0).

Example:
    python comfy_character_pipeline/scripts/run_tryon.py \
        --person character_ref.png \
        --garment ao_dai=ao_dai.png:one-pieces \
        --garment vest=vest.png:tops \
        --weights-dir comfy_character_pipeline/weights/fashn_vton_1_5 \
        --out-dir comfy_character_pipeline/outputs/tryon
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from comfy_character_pipeline.schema import validate_model_license
from comfy_character_pipeline.tryon_utils import (
    build_tryon_manifest,
    parse_garment_args,
    resolve_tryon_output_path,
)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run Stage 1 Virtual Try-On (FASHN VTON v1.5) for multiple garments."
    )
    parser.add_argument("--person", required=True, help="Reference character image (.png/.jpg/.webp).")
    parser.add_argument(
        "--garment",
        action="append",
        default=[],
        help="Repeatable garment spec `name=path[:tops|bottoms|one-pieces]`.",
    )
    parser.add_argument(
        "--weights-dir",
        default="comfy_character_pipeline/weights/fashn_vton_1_5",
        help="Directory holding downloaded FASHN VTON v1.5 weights.",
    )
    parser.add_argument(
        "--out-dir",
        default="comfy_character_pipeline/outputs/tryon",
        help="Output directory for generated `char_<name>.png` and `tryon_manifest.json`.",
    )
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--steps", type=int, default=20)
    parser.add_argument("--model-id", default="fashn-vton-1.5")
    parser.add_argument("--allow-noncommercial", action="store_true")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate specs and write tryon_manifest.json without running GPU inference.",
    )
    return parser


def main(argv: List[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    validate_model_license(args.model_id, allow_noncommercial=args.allow_noncommercial)
    specs = parse_garment_args(
        args.garment,
        model_id=args.model_id,
        allow_noncommercial=args.allow_noncommercial,
    )

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    person_path = Path(args.person)

    if not args.dry_run:
        if not person_path.exists():
            raise FileNotFoundError(f"Không tìm thấy ảnh nhân vật gốc: {person_path}")
        for spec in specs:
            if not Path(spec.garment_image).exists():
                raise FileNotFoundError(f"Không tìm thấy ảnh trang phục '{spec.name}': {spec.garment_image}")
        try:
            from fashn_vton import TryOnPipeline  # type: ignore
            from PIL import Image  # type: ignore
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError(
                "Thiếu gói `fashn-vton` hoặc `Pillow`. "
                "Hãy chạy `bash comfy_character_pipeline/scripts/setup_comfy_colab.sh` trên Colab GPU."
            ) from exc

        pipeline = TryOnPipeline(weights_dir=str(args.weights_dir))
        person_img = Image.open(person_path).convert("RGB")
    else:
        pipeline = None
        person_img = None

    results: List[Dict[str, Any]] = []
    for spec in specs:
        out_img_path = resolve_tryon_output_path(out_dir, spec.name)
        if not args.dry_run and pipeline is not None and person_img is not None:
            from PIL import Image  # type: ignore

            garment_img = Image.open(spec.garment_image).convert("RGB")
            output = pipeline(
                person_image=person_img,
                garment_image=garment_img,
                category=spec.category,
                num_timesteps=int(args.steps),
                seed=int(args.seed),
            )
            output.images[0].save(out_img_path)
            print(f"[tryon] Saved {spec.name} ({spec.category}) -> {out_img_path}")

        results.append(
            {
                "name": spec.name,
                "category": spec.category,
                "garment_image": spec.garment_image,
                "output_image": str(out_img_path),
            }
        )

    manifest = build_tryon_manifest(
        person_image=str(person_path),
        outputs=results,
        weights_dir=args.weights_dir,
        model_id=args.model_id,
        seed=args.seed,
        allow_noncommercial=args.allow_noncommercial,
    )
    manifest_path = out_dir / "tryon_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[tryon] Wrote manifest -> {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
