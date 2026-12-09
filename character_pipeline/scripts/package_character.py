"""Blender headless character packager: base body + optional head + modular outfits.

Run inside Blender headless:
    blender -b --python character_pipeline/scripts/package_character.py -- \
        --base character_pipeline/assets/canonical_base.blend \
        --outfit ao_dai=character_pipeline/assets/outfits/ao_dai_sample.glb \
        --outfit vest=character_pipeline/assets/outfits/vest_sample.glb \
        --out-vrm character_pipeline/outputs/hero.vrm \
        --out-glb character_pipeline/outputs/hero.glb \
        --stress-test
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from character_pipeline.blender_utils import (
    clear_scene_preserving_addons,
    ensure_addons_enabled,
)
from character_pipeline.packaging import (
    DEFAULT_STRESS_TEST_POSES,
    OutfitSpec,
    build_outfit_specs,
    check_non_smpl_path,
    create_packaging_manifest,
    resolve_manifest_path,
)
from character_pipeline.schema import ALLOWED_GEOMETRY_SOURCES

try:
    import bpy  # type: ignore
    from mathutils import Euler  # type: ignore
except ImportError:  # pragma: no cover - only available inside Blender
    bpy = None
    Euler = None


def _parse_args(argv: List[str]) -> argparse.Namespace:
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    parser = argparse.ArgumentParser(
        description="Package canonical base, head, and modular outfits into VRM/GLB."
    )
    parser.add_argument("--base", required=True, help="Path to canonical_base.blend or .glb")
    parser.add_argument("--head", default=None, help="Optional custom head/bust .glb/.fbx")
    parser.add_argument(
        "--outfit",
        action="append",
        default=[],
        help="Repeatable outfit specification `name=/path/to/outfit.glb`",
    )
    parser.add_argument(
        "--mask",
        action="append",
        default=[],
        help="Optional skin mask override `outfit_name=mask_vgroup`",
    )
    parser.add_argument("--name", default="CanonicalCharacter", help="Character manifest name")
    parser.add_argument(
        "--geometry-source",
        default="mpfb2",
        help="Allowed geometry license tag: mpfb2 | custom_cc0 | artist_original",
    )
    parser.add_argument("--out-vrm", default=None, help="Output .vrm path")
    parser.add_argument("--out-glb", default=None, help="Output .glb path")
    parser.add_argument(
        "--out-blend",
        default=None,
        help="Optional non-destructive .blend output preserving Mask_* modifiers for multi-outfit switching.",
    )
    parser.add_argument("--manifest-out", default=None, help="Optional manifest JSON path")
    parser.add_argument(
        "--stress-test",
        action="store_true",
        help="Run 90-150 deg shoulder/elbow bend check for arm weight / clipping QA.",
    )
    return parser.parse_args(argv)


def _import_asset(path_str: str) -> List[Any]:
    path = Path(path_str)
    if not path.exists():
        raise FileNotFoundError(f"Không tìm thấy asset: {path}")
    before = set(bpy.data.objects)
    suffix = path.suffix.lower()
    if suffix in {".glb", ".gltf", ".vrm"}:
        bpy.ops.import_scene.gltf(filepath=str(path))
    elif suffix == ".fbx":
        bpy.ops.import_scene.fbx(filepath=str(path))
    elif suffix == ".obj":
        bpy.ops.wm.obj_import(filepath=str(path))
    else:
        raise ValueError(f"Định dạng asset không hỗ trợ: {suffix}")
    return [obj for obj in bpy.data.objects if obj not in before]


def _find_canonical_rig_and_body() -> Tuple[Any, Any]:
    armature = bpy.data.objects.get("CanonicalArmature")
    body = bpy.data.objects.get("CanonicalBody")
    if armature is None:
        armature = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
    if body is None:
        body = next((o for o in bpy.data.objects if o.type == "MESH"), None)
    if armature is None or body is None:
        raise RuntimeError("Base asset thiếu CanonicalArmature hoặc CanonicalBody.")
    return armature, body


def _merge_imported_meshes(imported_objs: List[Any], target_name: str) -> Any:
    meshes = [o for o in imported_objs if o.type == "MESH"]
    extras = [o for o in imported_objs if o.type != "MESH"]
    if not meshes:
        for extra in extras:
            bpy.data.objects.remove(extra, do_unlink=True)
        raise RuntimeError(f"Asset '{target_name}' không chứa mesh nào.")

    # Preserve world-space transform from any imported Empty/Armature parents before removing them.
    bpy.ops.object.select_all(action="DESELECT")
    for obj in meshes:
        if obj.parent is not None:
            obj.select_set(True)
    if any(obj.select_get() for obj in meshes):
        bpy.ops.object.parent_clear(type="CLEAR_KEEP_TRANSFORM")

    for extra in extras:
        bpy.data.objects.remove(extra, do_unlink=True)

    bpy.ops.object.select_all(action="DESELECT")
    for obj in meshes:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    if len(meshes) > 1:
        bpy.ops.object.join()
    merged = bpy.context.view_layer.objects.active
    merged.name = target_name
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    return merged


def _transfer_weights_and_bind(source_body: Any, armature: Any, mesh_obj: Any) -> None:
    """Copies skinning weights from CanonicalBody via DATA_TRANSFER and binds ARMATURE."""
    for mod in list(mesh_obj.modifiers):
        if mod.type in {"ARMATURE", "DATA_TRANSFER"}:
            mesh_obj.modifiers.remove(mod)
    mesh_obj.vertex_groups.clear()

    for vg in source_body.vertex_groups:
        mesh_obj.vertex_groups.new(name=vg.name)

    dt_mod = mesh_obj.modifiers.new(name="WeightTransfer", type="DATA_TRANSFER")
    dt_mod.object = source_body
    dt_mod.use_vert_data = True
    dt_mod.data_types_verts = {"VGROUP_WEIGHTS"}
    dt_mod.vert_mapping = "POLYINTERP_NEAREST"
    dt_mod.layers_vgroup_select_src = "ALL"
    dt_mod.layers_vgroup_select_dst = "NAME"
    dt_mod.use_object_transform = True

    bpy.ops.object.select_all(action="DESELECT")
    mesh_obj.select_set(True)
    bpy.context.view_layer.objects.active = mesh_obj
    bpy.ops.object.datalayout_transfer(modifier=dt_mod.name)
    bpy.ops.object.modifier_apply(modifier=dt_mod.name)

    mesh_obj.parent = armature
    arm_mod = mesh_obj.modifiers.new(name="Armature", type="ARMATURE")
    arm_mod.object = armature


def _attach_custom_head(head_path: str, armature: Any, body: Any) -> Any:
    imported = _import_asset(head_path)
    head_obj = _merge_imported_meshes(imported, "CustomHead")
    head_obj["manifest_role"] = "custom_head"
    _transfer_weights_and_bind(body, armature, head_obj)
    if "mask_head" in body.vertex_groups and body.modifiers.get("Mask_mask_head") is None:
        mod = body.modifiers.new(name="Mask_mask_head", type="MASK")
        mod.vertex_group = "mask_head"
        mod.invert_vertex_group = True
        mod.show_viewport = True
        mod.show_render = True
    return head_obj


def _attach_outfit(spec: OutfitSpec, armature: Any, body: Any) -> Any:
    imported = _import_asset(spec.mesh_path)
    outfit_obj = _merge_imported_meshes(imported, spec.object_name)
    outfit_obj["manifest_outfit_name"] = spec.name
    if spec.mask_group:
        outfit_obj["manifest_mask_group"] = spec.mask_group

    collection_name = f"Outfit_{spec.name}"
    col = bpy.data.collections.get(collection_name) or bpy.data.collections.new(collection_name)
    if col.name not in bpy.context.scene.collection.children:
        bpy.context.scene.collection.children.link(col)
    for old_col in list(outfit_obj.users_collection):
        old_col.objects.unlink(outfit_obj)
    col.objects.link(outfit_obj)

    _transfer_weights_and_bind(body, armature, outfit_obj)
    return outfit_obj


def _configure_body_mask_modifiers(body: Any, specs: List[OutfitSpec]) -> Dict[str, str]:
    """Attaches non-destructive MASK modifiers on CanonicalBody for each outfit mask."""
    mask_map: Dict[str, str] = {}
    unique_groups = sorted({s.mask_group for s in specs if s.mask_group})
    for vg_name in unique_groups:
        if vg_name not in body.vertex_groups:
            continue
        mod_name = f"Mask_{vg_name}"
        if body.modifiers.get(mod_name) is None:
            mod = body.modifiers.new(name=mod_name, type="MASK")
            mod.vertex_group = vg_name
            mod.invert_vertex_group = True
            # Enable primary outfit mask by default so GLB/VRM exports hide covered chest skin.
            mod.show_viewport = vg_name == unique_groups[0]
            mod.show_render = mod.show_viewport
    for spec in specs:
        if spec.mask_group:
            mask_map[spec.name] = spec.mask_group
    return mask_map


def _run_arm_stress_test(armature: Any, outfit_objs: List[Any]) -> Dict[str, Any]:
    """Poses shoulders/elbows through 90-150 deg and verifies vertex displacement."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    pose_bones = armature.pose.bones
    bone_candidates = {
        "upper_l": (
            "upperarm01.L",
            "upperarm_L",
            "upper_arm.L",
            "LeftUpperArm",
            "leftUpperArm",
            "upperarm.l",
        ),
        "lower_l": (
            "lowerarm01.L",
            "lowerarm_L",
            "forearm.L",
            "LeftLowerArm",
            "leftLowerArm",
            "lowerarm.l",
        ),
        "upper_r": (
            "upperarm01.R",
            "upperarm_R",
            "upper_arm.R",
            "RightUpperArm",
            "rightUpperArm",
            "upperarm.r",
        ),
    }

    def find_pb(candidates: Tuple[str, ...]):
        for name in candidates:
            if name in pose_bones:
                return pose_bones[name]
        return None

    pb_ul = find_pb(bone_candidates["upper_l"])
    pb_ll = find_pb(bone_candidates["lower_l"])
    pb_ur = find_pb(bone_candidates["upper_r"])
    if pb_ul is None and pb_ur is None:
        sample = list(pose_bones.keys())[:25]
        raise RuntimeError(
            f"Không tìm thấy xương upper arm để chạy stress test; pose_bones mẫu: {sample}"
        )

    rest_samples: Dict[str, List[Tuple[int, Tuple[float, float, float]]]] = {}
    depsgraph.update()
    for outfit_obj in outfit_objs:
        eval_obj = outfit_obj.evaluated_get(depsgraph)
        eval_mesh = eval_obj.to_mesh()
        n = len(eval_mesh.vertices)
        if n > 0:
            step = max(1, n // 200)
            rest_samples[outfit_obj.name] = [
                (idx, (eval_mesh.vertices[idx].co.x, eval_mesh.vertices[idx].co.y, eval_mesh.vertices[idx].co.z))
                for idx in range(0, n, step)
            ]
        eval_obj.to_mesh_clear()

    results: List[Dict[str, Any]] = []
    for pose_label, (ul_deg, _unused, ll_deg) in DEFAULT_STRESS_TEST_POSES:
        if pb_ul is not None:
            pb_ul.rotation_mode = "XYZ"
            pb_ul.rotation_euler = Euler((math.radians(ul_deg), 0.0, 0.0), "XYZ")
        if pb_ur is not None:
            pb_ur.rotation_mode = "XYZ"
            pb_ur.rotation_euler = Euler((math.radians(ul_deg), 0.0, 0.0), "XYZ")
        if pb_ll is not None:
            pb_ll.rotation_mode = "XYZ"
            pb_ll.rotation_euler = Euler((0.0, 0.0, math.radians(ll_deg)), "XYZ")

        depsgraph.update()
        evaluated_ok = True
        vertex_stats = {}
        max_shifts = {}
        for outfit_obj in outfit_objs:
            eval_obj = outfit_obj.evaluated_get(depsgraph)
            eval_mesh = eval_obj.to_mesh()
            n = len(eval_mesh.vertices)
            vertex_stats[outfit_obj.name] = n
            if n == 0:
                evaluated_ok = False
            elif outfit_obj.name in rest_samples:
                max_shift = 0.0
                for idx, rc in rest_samples[outfit_obj.name]:
                    v = eval_mesh.vertices[idx].co
                    dist = math.sqrt((v.x - rc[0]) ** 2 + (v.y - rc[1]) ** 2 + (v.z - rc[2]) ** 2)
                    if dist > max_shift:
                        max_shift = dist
                max_shifts[outfit_obj.name] = round(max_shift, 5)
                if max_shift < 1e-4:
                    evaluated_ok = False
            eval_obj.to_mesh_clear()

        results.append(
            {
                "pose": pose_label,
                "evaluated_ok": evaluated_ok,
                "outfit_vertex_counts": vertex_stats,
                "max_vertex_shift_m": max_shifts,
            }
        )

    for pb in (pb_ul, pb_ll, pb_ur):
        if pb is not None:
            pb.rotation_euler = Euler((0.0, 0.0, 0.0), "XYZ")
    depsgraph.update()

    return {
        "passed": all(r["evaluated_ok"] for r in results),
        "poses": results,
    }


def main(argv: List[str] | None = None) -> int:
    if bpy is None:
        raise RuntimeError(
            "package_character.py phải được chạy bằng Blender headless: "
            "blender -b --python character_pipeline/scripts/package_character.py -- ..."
        )

    args = _parse_args(sys.argv[1:] if argv is None else argv)
    geo_src = (args.geometry_source or "").strip().lower()
    if geo_src not in ALLOWED_GEOMETRY_SOURCES:
        raise ValueError(
            f"--geometry-source '{args.geometry_source}' không hợp lệ; chỉ chấp nhận {sorted(ALLOWED_GEOMETRY_SOURCES)}."
        )
    check_non_smpl_path("base", args.base)
    check_non_smpl_path("head", args.head)
    specs = build_outfit_specs(args.outfit, args.mask)
    manifest_path = resolve_manifest_path(
        out_vrm=args.out_vrm,
        out_glb=args.out_glb,
        out_blend=args.out_blend,
        manifest_out=args.manifest_out,
    )

    # Validate full manifest contract BEFORE importing/writing outputs.
    manifest = create_packaging_manifest(
        name=args.name,
        geometry_source=geo_src,
        head_path=args.head,
        outfits=specs,
        out_vrm=args.out_vrm,
        out_glb=args.out_glb,
        out_blend=args.out_blend,
        stress_test_report=None,
    )

    base_path = Path(args.base)
    if not base_path.exists():
        raise FileNotFoundError(f"Không tìm thấy canonical base: {base_path}")

    ensure_addons_enabled("vrm", "mpfb")
    if base_path.suffix.lower() == ".blend":
        bpy.ops.wm.open_mainfile(filepath=str(base_path))
        ensure_addons_enabled("vrm", "mpfb")
    else:
        clear_scene_preserving_addons()
        _import_asset(str(base_path))

    armature, body = _find_canonical_rig_and_body()

    if args.head:
        _attach_custom_head(args.head, armature, body)

    outfit_objs = [_attach_outfit(spec, armature, body) for spec in specs]
    mask_map = _configure_body_mask_modifiers(body, specs)
    armature["outfit_mask_map"] = json.dumps(mask_map)

    stress_report: Optional[Dict[str, Any]] = None
    if args.stress_test and outfit_objs:
        stress_report = _run_arm_stress_test(armature, outfit_objs)
        if not stress_report["passed"]:
            raise RuntimeError(f"Stress test deformation thất bại: {stress_report}")
        manifest["stress_test"] = stress_report

    if args.out_blend:
        out_blend = Path(args.out_blend)
        out_blend.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.wm.save_as_mainfile(filepath=str(out_blend.resolve()))

    if args.out_vrm:
        out_vrm = Path(args.out_vrm)
        out_vrm.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.vrm(filepath=str(out_vrm))

    if args.out_glb:
        out_glb = Path(args.out_glb)
        out_glb.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(
            filepath=str(out_glb),
            export_format="GLB",
            export_extras=True,
            export_skins=True,
            export_morph=True,
        )

    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[package] Wrote manifest -> {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
