"""Canonical VRM Humanoid schema, licensing guardrails, and manifest validation."""

import math
from typing import Any, Dict, List

VRM_REQUIRED_BONES: tuple[str, ...] = (
    "hips",
    "spine",
    "chest",
    "neck",
    "head",
    "leftUpperArm",
    "leftLowerArm",
    "leftHand",
    "rightUpperArm",
    "rightLowerArm",
    "rightHand",
    "leftUpperLeg",
    "leftLowerLeg",
    "leftFoot",
    "rightUpperLeg",
    "rightLowerLeg",
    "rightFoot",
)

VRM_OPTIONAL_BODY_BONES: tuple[str, ...] = (
    "upperChest",
    "leftShoulder",
    "rightShoulder",
    "leftToes",
    "rightToes",
    "leftEye",
    "rightEye",
    "jaw",
)

_FINGER_PREFIXES = ("Thumb", "Index", "Middle", "Ring", "Little")
_FINGER_SEGMENTS = ("Proximal", "Intermediate", "Distal")
_THUMB_SEGMENTS = ("Metacarpal", "Proximal", "Distal")


def _build_finger_bones() -> tuple[str, ...]:
    bones: List[str] = []
    for side in ("left", "right"):
        for finger in _FINGER_PREFIXES:
            segs = _THUMB_SEGMENTS if finger == "Thumb" else _FINGER_SEGMENTS
            for seg in segs:
                bones.append(f"{side}{finger}{seg}")
    return tuple(bones)


VRM_FINGER_BONES: tuple[str, ...] = _build_finger_bones()
VRM_ALL_BONES: tuple[str, ...] = VRM_REQUIRED_BONES + VRM_OPTIONAL_BODY_BONES + VRM_FINGER_BONES

VRM_EXPRESSION_KEYS: tuple[str, ...] = (
    "blinkLeft",
    "blinkRight",
    "aa",
    "ih",
    "ou",
    "ee",
    "oh",
    "happy",
    "jawOpen",
)

ALLOWED_GEOMETRY_SOURCES = frozenset({"mpfb2", "custom_cc0", "artist_original"})
FORBIDDEN_MESH_SOURCES = ("smpl", "smplx", "smpl-x", "smplh", "smpl_x")


def _check_forbidden_source_string(label: str, raw_val: Any) -> None:
    text = str(raw_val or "").strip().lower()
    if text and any(marker in text for marker in FORBIDDEN_MESH_SOURCES):
        raise ValueError(
            f"{label} ({raw_val!r}) vi phạm giới hạn bản quyền SMPL/SMPL-X; "
            "chỉ dùng 'mpfb2' hoặc tài sản tự sở hữu (CC0/artist_original)."
        )


def validate_license_safe_manifest(manifest: Dict[str, Any]) -> None:
    """Rejects missing/unknown or non-commercial SMPL/SMPL-X geometry sources."""
    if not isinstance(manifest, dict):
        raise ValueError("Manifest phải là dict JSON hợp lệ.")

    geo_source = str(manifest.get("geometry_source", "")).strip().lower()
    _check_forbidden_source_string("Nguồn hình học", geo_source)
    if geo_source not in ALLOWED_GEOMETRY_SOURCES:
        raise ValueError(
            f"geometry_source '{geo_source}' không nằm trong danh sách hợp lệ: "
            f"{sorted(ALLOWED_GEOMETRY_SOURCES)}"
        )

    _check_forbidden_source_string("Đường dẫn head", manifest.get("head_path"))

    for outfit in manifest.get("outfits", []):
        src = str(outfit.get("source", "")).strip().lower()
        _check_forbidden_source_string(f"Trang phục '{outfit.get('name')}'", src)
        if src and src not in ALLOWED_GEOMETRY_SOURCES:
            raise ValueError(
                f"Trang phục '{outfit.get('name')}' có source '{src}' không hợp lệ: "
                f"{sorted(ALLOWED_GEOMETRY_SOURCES)}"
            )
        _check_forbidden_source_string(
            f"Đường dẫn trang phục '{outfit.get('name')}'",
            outfit.get("mesh_path"),
        )


def build_character_manifest(
    *,
    name: str,
    geometry_source: str = "mpfb2",
    head_path: str | None = None,
    outfits: List[Dict[str, Any]] | None = None,
    out_vrm: str | None = None,
    out_glb: str | None = None,
) -> Dict[str, Any]:
    """Builds and validates a canonical character packaging manifest."""
    clean_name = (name or "").strip()
    if not clean_name:
        raise ValueError("Tên nhân vật trong manifest không được để trống.")

    manifest: Dict[str, Any] = {
        "schema_version": "1.0",
        "name": clean_name,
        "geometry_source": geometry_source,
        "rig_standard": "vrm1_humanoid",
        "head_path": head_path,
        "outfits": outfits or [],
        "required_bones": list(VRM_REQUIRED_BONES),
        "finger_bones": list(VRM_FINGER_BONES),
        "expressions": list(VRM_EXPRESSION_KEYS),
        "outputs": {
            "vrm": out_vrm,
            "glb": out_glb,
        },
    }
    validate_license_safe_manifest(manifest)
    return manifest


def validate_motion_payload(payload: Dict[str, Any]) -> None:
    """Validates intermediate motion.json produced by extract_motion.py."""
    if not isinstance(payload, dict):
        raise ValueError("Motion payload phải là dict JSON.")
    fps = payload.get("fps")
    if isinstance(fps, bool) or not isinstance(fps, (int, float)) or not math.isfinite(fps) or fps <= 0 or fps > 240:
        raise ValueError(f"FPS không hợp lệ: {fps!r}")
    frames = payload.get("frames")
    if not isinstance(frames, list) or len(frames) == 0:
        raise ValueError("Motion payload phải có ít nhất 1 frame.")
    if "smpl_vertices" in payload or "vertices" in payload:
        raise ValueError("Motion payload chỉ lưu góc xoay khớp, không lưu mesh SMPL.")

    valid_bones = set(VRM_ALL_BONES)
    for idx, frame in enumerate(frames):
        if not isinstance(frame, dict):
            raise ValueError(f"Frame {idx} không hợp lệ.")
        if "smpl_vertices" in frame or "vertices" in frame:
            raise ValueError(f"Frame {idx}: không được chứa dữ liệu mesh/vertices.")
        rotations = frame.get("rotations", {})
        if not isinstance(rotations, dict):
            raise ValueError(f"Frame {idx}: rotations phải là dict.")
        for bone_name, quat in rotations.items():
            if bone_name not in valid_bones:
                raise ValueError(f"Frame {idx}: tên xương VRM không hợp lệ: {bone_name!r}")
            if not isinstance(quat, (list, tuple)) or len(quat) != 4:
                raise ValueError(f"Frame {idx} xương {bone_name}: quaternion phải gồm 4 số [w, x, y, z].")
            if any(isinstance(c, bool) or not isinstance(c, (int, float)) or not math.isfinite(c) for c in quat):
                raise ValueError(f"Frame {idx} xương {bone_name}: quaternion chứa giá trị không hợp lệ.")
