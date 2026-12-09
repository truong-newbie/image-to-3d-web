"""Pure-Python helpers for modular character packaging, outfit specs, and manifests."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from character_pipeline.schema import (
    FORBIDDEN_MESH_SOURCES,
    build_character_manifest,
    validate_license_safe_manifest,
)

DEFAULT_OUTFIT_MASKS: Dict[str, str] = {
    "ao_dai": "mask_torso",
    "vest": "mask_torso",
    "shirt": "mask_torso",
    "jacket": "mask_torso",
    "pants": "mask_legs",
    "trousers": "mask_legs",
    "gloves": "mask_arms",
}

DEFAULT_STRESS_TEST_POSES: Tuple[Tuple[str, Tuple[float, float, float]], ...] = (
    ("arm_raise_90", (90.0, 0.0, 0.0)),
    ("arm_raise_120_elbow_90", (120.0, 0.0, 90.0)),
    ("arm_raise_150_elbow_110", (150.0, 0.0, 110.0)),
)


@dataclass(frozen=True)
class OutfitSpec:
    """Validated outfit entry to attach to the canonical character."""

    name: str
    mesh_path: str
    mask_group: Optional[str] = None
    source: str = "artist_original"

    @property
    def object_name(self) -> str:
        return f"outfit_{self.name}"

    def to_manifest_dict(self) -> Dict[str, Any]:
        return asdict(self)


def parse_key_value_pairs(pairs: Sequence[str], flag_name: str) -> Dict[str, str]:
    """Parses repeated CLI `name=value` arguments into an ordered dict."""
    parsed: Dict[str, str] = {}
    for raw in pairs:
        item = (raw or "").strip()
        if "=" not in item:
            raise ValueError(
                f"Tham số {flag_name} không hợp lệ ({raw!r}); cần dạng `ten=gia_tri`."
            )
        key, value = item.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not key or not value:
            raise ValueError(
                f"Tham số {flag_name} không được để trống tên hoặc giá trị ({raw!r})."
            )
        if key in parsed:
            raise ValueError(f"Trùng tên '{key}' trong tham số {flag_name}.")
        parsed[key] = value
    return parsed


def check_non_smpl_path(label: str, path_str: Optional[str]) -> None:
    if not path_str:
        return
    lower = path_str.replace("\\", "/").lower()
    if any(marker in lower for marker in FORBIDDEN_MESH_SOURCES):
        raise ValueError(
            f"Đường dẫn {label} ({path_str!r}) chứa dấu hiệu mesh SMPL/SMPL-X "
            "bị cấm đóng gói thương mại; chỉ dùng asset MPFB2/CC0/tự sở hữu."
        )


_check_non_smpl_path = check_non_smpl_path


def build_outfit_specs(
    outfit_args: Sequence[str],
    mask_args: Sequence[str] = (),
    source_overrides: Optional[Dict[str, str]] = None,
) -> List[OutfitSpec]:
    """Builds validated OutfitSpec objects from CLI arguments."""
    outfit_map = parse_key_value_pairs(outfit_args, "--outfit")
    mask_map = parse_key_value_pairs(mask_args, "--mask")

    unknown_masks = set(mask_map) - set(outfit_map)
    if unknown_masks:
        raise ValueError(
            f"Tham số --mask tham chiếu trang phục chưa khai báo: {sorted(unknown_masks)}"
        )

    specs: List[OutfitSpec] = []
    for name, mesh_path in outfit_map.items():
        _check_non_smpl_path(f"trang phục '{name}'", mesh_path)
        mask_group = mask_map.get(name, DEFAULT_OUTFIT_MASKS.get(name.lower()))
        if mask_group is not None and not mask_group.startswith("mask_"):
            raise ValueError(
                f"Tên vertex group mask của '{name}' phải bắt đầu bằng 'mask_' "
                f"(nhận được {mask_group!r})."
            )
        source = (source_overrides or {}).get(name, "artist_original")
        specs.append(
            OutfitSpec(
                name=name,
                mesh_path=mesh_path,
                mask_group=mask_group,
                source=source,
            )
        )
    return specs


def resolve_manifest_path(
    *,
    out_vrm: Optional[str] = None,
    out_glb: Optional[str] = None,
    out_blend: Optional[str] = None,
    manifest_out: Optional[str] = None,
) -> Path:
    """Resolves destination JSON manifest path alongside the primary output."""
    if manifest_out:
        return Path(manifest_out)
    anchor = out_vrm or out_glb or out_blend
    if not anchor:
        raise ValueError("Cần chỉ định ít nhất một đầu ra `--out-vrm`, `--out-glb` hoặc `--out-blend`.")
    anchor_path = Path(anchor)
    return anchor_path.with_suffix(".manifest.json")


def create_packaging_manifest(
    *,
    name: str,
    geometry_source: str = "mpfb2",
    head_path: Optional[str] = None,
    outfits: Sequence[OutfitSpec] = (),
    out_vrm: Optional[str] = None,
    out_glb: Optional[str] = None,
    out_blend: Optional[str] = None,
    stress_test_report: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Creates and validates the character packaging manifest with optional QA telemetry."""
    check_non_smpl_path("head", head_path)
    manifest = build_character_manifest(
        name=name,
        geometry_source=geometry_source,
        head_path=head_path,
        outfits=[spec.to_manifest_dict() for spec in outfits],
        out_vrm=out_vrm,
        out_glb=out_glb,
    )
    if out_blend:
        manifest["outputs"]["blend"] = out_blend
    if stress_test_report is not None:
        manifest["stress_test"] = stress_test_report
    validate_license_safe_manifest(manifest)
    return manifest
