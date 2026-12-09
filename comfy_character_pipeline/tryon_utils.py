"""Pure-Python helpers for FASHN VTON v1.5 garment parsing, category inference, and manifests."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

from comfy_character_pipeline.schema import (
    COMMERCIAL_MODEL_REGISTRY,
    OutfitTryOnSpec,
    VALID_TRYON_CATEGORIES,
    validate_model_license,
)

_ONE_PIECE_KEYWORDS = ("ao_dai", "aodai", "dress", "gown", "robe", "jumpsuit", "kimono")
_BOTTOM_KEYWORDS = ("pant", "trouser", "jean", "skirt", "short", "quan")


def infer_garment_category(name: str) -> str:
    """Infers FASHN VTON category (`one-pieces`, `bottoms`, `tops`) from garment name."""
    low = (name or "").strip().lower()
    if any(k in low for k in _ONE_PIECE_KEYWORDS):
        return "one-pieces"
    if any(k in low for k in _BOTTOM_KEYWORDS):
        return "bottoms"
    return "tops"


def parse_garment_args(
    garment_args: Sequence[str],
    *,
    model_id: str = "fashn-vton-1.5",
    allow_noncommercial: bool = False,
) -> List[OutfitTryOnSpec]:
    """Parses repeated `--garment name=path[:category]` CLI arguments safely on Windows/POSIX."""
    if not garment_args:
        raise ValueError("Cần truyền ít nhất một `--garment ten=duong_dan[:category]`.")

    specs: List[OutfitTryOnSpec] = []
    seen_names: set[str] = set()
    for raw in garment_args:
        item = (raw or "").strip()
        if "=" not in item:
            raise ValueError(
                f"Tham số --garment không hợp lệ ({raw!r}); cần dạng `ten=duong_dan[:category]`."
            )
        name, rest = item.split("=", 1)
        name = name.strip()
        rest = rest.strip()
        if not name or not rest:
            raise ValueError(f"Tham số --garment không được để trống tên hoặc đường dẫn ({raw!r}).")
        if name in seen_names:
            raise ValueError(f"Trùng tên trang phục '{name}' trong --garment.")
        seen_names.add(name)

        # Handle optional `:category` suffix while preserving Windows drive letters like `D:\foo.png`.
        path_str = rest
        category: str | None = None
        if ":" in rest:
            prefix, maybe_cat = rest.rsplit(":", 1)
            # Only treat trailing `:xxx` as category delimiter when prefix isn't a 1-char drive letter.
            if len(prefix) > 1 and ("/" not in maybe_cat and "\\" not in maybe_cat):
                path_str = prefix.strip()
                category = maybe_cat.strip()

        if category is None:
            category = infer_garment_category(name)

        specs.append(
            OutfitTryOnSpec(
                name=name,
                garment_image=path_str,
                category=category,
                model_id=model_id,
                allow_noncommercial=allow_noncommercial,
            )
        )
    return specs


def snap_dimensions_16(width: int, height: int) -> Tuple[int, int]:
    """Rounds dimensions to nearest multiples of 16 >= 256."""
    w = max(256, int(round(width / 16.0)) * 16)
    h = max(256, int(round(height / 16.0)) * 16)
    return w, h


def build_tryon_manifest(
    *,
    person_image: str,
    outputs: List[Dict[str, Any]],
    weights_dir: str,
    model_id: str = "fashn-vton-1.5",
    seed: int = 42,
    allow_noncommercial: bool = False,
) -> Dict[str, Any]:
    """Builds and validates Stage 1 tryon_manifest.json."""
    validate_model_license(model_id, expected_stage="tryon", allow_noncommercial=allow_noncommercial)
    license_tag = COMMERCIAL_MODEL_REGISTRY.get(model_id.strip().lower(), {}).get(
        "license",
        "non-commercial-override",
    )
    return {
        "schema_version": "1.0",
        "stage": "virtual_tryon",
        "model_id": model_id,
        "license": license_tag,
        "person_image": str(person_image),
        "weights_dir": str(weights_dir),
        "seed": int(seed),
        "categories_supported": list(VALID_TRYON_CATEGORIES),
        "results": outputs,
    }


def resolve_tryon_output_path(out_dir: str | Path, outfit_name: str) -> Path:
    clean = (outfit_name or "").strip()
    if not clean or "/" in clean or "\\" in clean or ".." in clean:
        raise ValueError(f"Tên trang phục không hợp lệ: {outfit_name!r}")
    return Path(out_dir) / f"char_{clean}.png"
