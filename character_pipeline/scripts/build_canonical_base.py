"""Blender headless script to generate a canonical CC0 VRM-ready MPFB2 base character.

Usage:
    blender -b -P character_pipeline/scripts/build_canonical_base.py -- \
        --out character_pipeline/assets/base_rig/canonical_human.blend
"""

import argparse
import importlib
import sys
from pathlib import Path

import bpy  # type: ignore

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from character_pipeline.schema import VRM_EXPRESSION_KEYS  # noqa: E402


def _clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _find_mpfb_module():
    candidates = ["mpfb"]
    for mod_name in list(bpy.context.preferences.addons.keys()):
        if "mpfb" in mod_name.lower() and mod_name not in candidates:
            candidates.append(mod_name)

    for pkg in candidates:
        try:
            hs_mod = importlib.import_module(f"{pkg}.services.humanservice")
            ts_mod = importlib.import_module(f"{pkg}.services.targetservice")
            return hs_mod.HumanService, ts_mod.TargetService
        except ImportError:
            continue

    raise RuntimeError(
        "Không tìm thấy addon MPFB2 (hoặc bl_ext.*.mpfb) trong Blender. "
        "Hãy chạy setup_blender_colab.sh trước."
    )


def _ensure_required_shapekeys(mesh_obj) -> None:
    if mesh_obj.data.shape_keys is None:
        mesh_obj.shape_key_add(name="Basis", from_mix=False)
    existing = mesh_obj.data.shape_keys.key_blocks
    verts = mesh_obj.data.vertices
    zs = [v.co.z for v in verts] if verts else [0.0]
    min_z, max_z = min(zs), max(zs)
    span = max(1e-4, max_z - min_z)

    for key in VRM_EXPRESSION_KEYS:
        if key in existing:
            continue
        kb = mesh_obj.shape_key_add(name=key, from_mix=False)
        # Apply gentle geometric facial proxy deltas so blink/jaw/mouth animate visibly on base MPFB2.
        for idx, basis_v in enumerate(verts):
            hz = (basis_v.co.z - min_z) / span
            x, y, z = basis_v.co.x, basis_v.co.y, basis_v.co.z
            if key in {"aa", "jawOpen", "ou", "oh"} and 0.86 <= hz <= 0.90 and y < -0.06 and abs(x) < 0.055:
                kb.data[idx].co = (x, y + 0.004, z - 0.016)
            elif key in {"ih", "ee", "happy"} and 0.87 <= hz <= 0.91 and y < -0.06 and abs(x) < 0.06:
                kb.data[idx].co = (x * 1.06, y, z + 0.004)
            elif key == "blinkLeft" and 0.92 <= hz <= 0.95 and 0.015 < x < 0.065 and y < -0.06:
                kb.data[idx].co = (x, y, z - 0.008)
            elif key == "blinkRight" and 0.92 <= hz <= 0.95 and -0.065 < x < -0.015 and y < -0.06:
                kb.data[idx].co = (x, y, z - 0.008)


def _assign_mask_vertex_groups(mesh_obj) -> None:
    """Creates fallback vertex groups by normalized Z height for clean garment masking."""
    verts = mesh_obj.data.vertices
    if not verts:
        return
    zs = [v.co.z for v in verts]
    min_z, max_z = min(zs), max(zs)
    span = max(1e-4, max_z - min_z)

    groups = {
        "mask_torso": [],
        "mask_arms": [],
        "mask_legs": [],
        "mask_head": [],
    }
    for v in verts:
        hz = (v.co.z - min_z) / span
        if 0.48 <= hz <= 0.84 and abs(v.co.x) <= 0.21:
            groups["mask_torso"].append(v.index)
        if 0.36 <= hz <= 0.85 and abs(v.co.x) > 0.21:
            groups["mask_arms"].append(v.index)
        if 0.03 <= hz < 0.50 and abs(v.co.x) <= 0.25:
            groups["mask_legs"].append(v.index)
        if hz > 0.855:
            groups["mask_head"].append(v.index)

    for grp_name, indices in groups.items():
        vg = mesh_obj.vertex_groups.get(grp_name) or mesh_obj.vertex_groups.new(name=grp_name)
        if indices:
            vg.add(indices, 1.0, "REPLACE")


def _configure_vrm_metadata(armature_obj, mesh_obj) -> None:
    """Applies VRM 1.0 Humanoid bone mapping & basic facial expression bindings if addon loaded."""
    if not hasattr(armature_obj.data, "vrm_addon_extension"):
        print("Cảnh báo: Chưa bật VRM Add-on, bỏ qua ghi VRM Humanoid mapping.")
        return

    ext = armature_obj.data.vrm_addon_extension
    ext.spec_version = "1.0"
    try:
        bpy.ops.vrm.assign_vrm1_humanoid_human_bones_automatically(
            armature_object_name=armature_obj.name
        )
    except Exception as exc:
        print(f"Cảnh báo auto-assign VRM bones: {exc}")

    # Map blink / mouth shapekeys to VRM 1.0 preset expressions when matching blocks exist
    shape_blocks = mesh_obj.data.shape_keys.key_blocks if mesh_obj.data.shape_keys else {}
    vrm1 = getattr(ext, "vrm1", None)
    if vrm1 and hasattr(vrm1, "expressions"):
        preset_map = {
            "blink_left": "blinkLeft",
            "blink_right": "blinkRight",
            "aa": "aa",
            "ih": "ih",
            "ou": "ou",
            "ee": "ee",
            "oh": "oh",
            "happy": "happy",
        }
        preset = vrm1.expressions.preset
        for vrm_slot, key_name in preset_map.items():
            expr = getattr(preset, vrm_slot, None)
            if expr is not None and key_name in shape_blocks:
                bind = expr.morph_target_binds.add()
                bind.node.mesh_object_name = mesh_obj.name
                bind.index = key_name
                bind.weight = 1.0


def build_canonical_base(out_path: Path, gender: float = 0.5) -> None:
    _clear_scene()
    HumanService, TargetService = _find_mpfb_module()

    basemesh = HumanService.create_human(scale=1.0, feet_on_ground=True)
    if not basemesh:
        raise RuntimeError("MPFB2 không tạo được basemesh.")
    basemesh.name = "CanonicalBody"

    macro = TargetService.get_default_macro_info_dict()
    macro["gender"] = float(gender)
    macro["age"] = 0.5
    HumanService.apply_macro_details(basemesh, macro)

    rig_obj = HumanService.add_builtin_rig(basemesh, "default")
    rig_obj.name = "CanonicalArmature"

    _ensure_required_shapekeys(basemesh)
    _assign_mask_vertex_groups(basemesh)
    _configure_vrm_metadata(rig_obj, basemesh)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(out_path.resolve()))
    print(f"Đã tạo nhân vật chuẩn MPFB2 tại: {out_path}")


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="Build canonical MPFB2 VRM base .blend")
    parser.add_argument(
        "--out",
        type=Path,
        default=ROOT_DIR / "character_pipeline" / "assets" / "base_rig" / "canonical_human.blend",
    )
    parser.add_argument("--gender", type=float, default=0.5, help="0.0=Female, 0.5=Neutral, 1.0=Male")
    args = parser.parse_args(argv)
    build_canonical_base(args.out, gender=args.gender)


if __name__ == "__main__":
    main()
