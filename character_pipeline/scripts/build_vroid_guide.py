"""Build Female & Male 3D museum guide GLB/VRM bundles from commercial-allowed CC0/VRoid base avatars."""

from __future__ import annotations

import argparse
import json
import math
import sys
import urllib.request
from pathlib import Path

import bpy  # type: ignore
from mathutils import Euler, Vector  # type: ignore

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from character_pipeline.blender_utils import clear_scene_preserving_addons
from character_pipeline.guide_bone_map import HUMANOID_TO_GUIDE, VROID_TO_GUIDE
from character_pipeline.scripts import export_guide, retarget_guide_animations

VROID_SAMPLE_URLS = {
    "female": "https://raw.githubusercontent.com/madjin/vrm-samples/master/vroid/stable/AvatarSample_A.vrm",
    "male": "https://raw.githubusercontent.com/madjin/vrm-samples/master/vroid/stable/AvatarSample_C.vrm",
}


def ensure_vroid_sample(gender: str, downloads_dir: Path) -> Path:
    if gender not in VROID_SAMPLE_URLS:
        raise ValueError(f"Unsupported gender {gender!r}; expected 'female' or 'male'.")
    url = VROID_SAMPLE_URLS[gender]
    filename = Path(url).name
    target = downloads_dir / filename
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.is_file() or target.stat().st_size < 100 * 1024:
        print(f"Downloading {url} -> {target}")
        urllib.request.urlretrieve(url, target)
    return target


def _mesh_triangles(obj) -> int:
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    try:
        mesh.calc_loop_triangles()
        return len(mesh.loop_triangles)
    finally:
        evaluated.to_mesh_clear()


def _join_group(objs, new_name: str):
    if not objs:
        return None
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objs:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    if len(objs) > 1:
        bpy.ops.object.join()
    joined = bpy.context.view_layer.objects.active
    joined.name = new_name
    joined.data.name = new_name
    return joined


def _classify_material_group(obj) -> str:
    mat_names = " ".join(m.name for m in obj.data.materials if m)
    if "_SKIN" in mat_names:
        return "Body_core"
    if "_Tops_" in mat_names:
        return "Outfit_top"
    if "_Bottoms_" in mat_names:
        return "Outfit_bottom"
    if "_Shoes_" in mat_names:
        return "Shoes"
    return obj.name


def _tune_materials():
    clip_keywords = ("Hair", "HAIR", "Eyeline", "Eyelash", "Brow", "Tops", "Bottoms", "CLOTH")
    for mat in bpy.data.materials:
        if not mat.use_nodes:
            continue
        if any(k in mat.name for k in clip_keywords):
            if hasattr(mat, "blend_method"):
                mat.blend_method = "CLIP"
            if hasattr(mat, "alpha_threshold"):
                mat.alpha_threshold = 0.45
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        if bsdf is None:
            continue
        if "Roughness" in bsdf.inputs:
            bsdf.inputs["Roughness"].default_value = 0.55 if "HAIR" in mat.name else 0.72
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.18
        if "Emission Strength" in bsdf.inputs:
            bsdf.inputs["Emission Strength"].default_value = 0.18


def _render_gender_previews(rig, actions, out_dir: Path, gender: str, outfits_dir: Path | None = None):
    scene = bpy.context.scene
    camera_data = bpy.data.cameras.new(f"VroidPreviewCam_{gender}")
    camera = bpy.data.objects.new(f"VroidPreviewCam_{gender}", camera_data)
    scene.collection.objects.link(camera)
    camera.location = (0.0, -3.4, 0.86)
    camera.rotation_euler = (Vector((0.0, 0.0, 0.84)) - camera.location).to_track_quat("-Z", "Y").to_euler()
    camera_data.type = "ORTHO"
    camera_data.ortho_scale = 1.95
    scene.camera = camera

    light_data = bpy.data.lights.new(f"VroidPreviewLight_{gender}", "AREA")
    light = bpy.data.objects.new(f"VroidPreviewLight_{gender}", light_data)
    scene.collection.objects.link(light)
    light.location = (0.5, -2.4, 2.3)
    light.rotation_euler = (Vector((0.0, 0.0, 0.9)) - light.location).to_track_quat("-Z", "Y").to_euler()
    light_data.energy = 380
    light_data.size = 3.0

    scene.render.engine = "BLENDER_EEVEE_NEXT"
    scene.render.resolution_x = 576
    scene.render.resolution_y = 768
    scene.render.resolution_percentage = 100
    if scene.world and scene.world.use_nodes:
        bg = scene.world.node_tree.nodes.get("Background")
        if bg:
            bg.inputs["Color"].default_value = (0.93, 0.95, 0.98, 1.0)
            bg.inputs["Strength"].default_value = 0.85

    animation_data = rig.animation_data_create()
    for track in animation_data.nla_tracks:
        track.mute = True

    out_dir.mkdir(parents=True, exist_ok=True)
    for name in ("idle", "greet", "wave"):
        act = actions.get(name)
        if act is None:
            continue
        animation_data.action = act
        scene.frame_set(int(sum(act.frame_range) / 2))
        bpy.context.view_layer.update()
        scene.render.filepath = str(out_dir.resolve() / f"{gender}_preview_{name}.png")
        bpy.ops.render.render(write_still=True)

    # Render Vest & Ao Dai preset texture previews if preset PNGs exist on disk.
    if outfits_dir and outfits_dir.is_dir() and "idle" in actions:
        animation_data.action = actions["idle"]
        scene.frame_set(int(sum(actions["idle"].frame_range) / 2))
        bpy.context.view_layer.update()
        top_obj = bpy.data.objects.get("Outfit_top")
        bot_obj = bpy.data.objects.get("Outfit_bottom")
        for style in ("vest", "aodai"):
            top_png = outfits_dir / f"{gender}_{style}_top.png"
            bot_png = outfits_dir / f"{gender}_{style}_bottom.png"
            if not (top_png.is_file() and bot_png.is_file() and top_obj and bot_obj):
                continue
            for obj, png_path in ((top_obj, top_png), (bot_obj, bot_png)):
                img = bpy.data.images.load(str(png_path), check_existing=True)
                for mat in obj.data.materials:
                    if not mat or not mat.use_nodes:
                        continue
                    for node in mat.node_tree.nodes:
                        if node.type == "TEX_IMAGE":
                            node.image = img
            scene.render.filepath = str(out_dir.resolve() / f"{gender}_preview_{style}.png")
            bpy.ops.render.render(write_still=True)

    animation_data.action = None
    for track in animation_data.nla_tracks:
        track.mute = False


def build_gender(
    gender: str,
    out_dir: Path,
    downloads_dir: Path,
    ual_file: Path,
    outfits_dir: Path | None = None,
    vrm_override: Path | None = None,
) -> dict:
    vrm_path = vrm_override or ensure_vroid_sample(gender, downloads_dir)
    clear_scene_preserving_addons()
    bpy.ops.import_scene.gltf(filepath=str(vrm_path))

    armatures = [obj for obj in bpy.data.objects if obj.type == "ARMATURE"]
    if not armatures:
        raise RuntimeError(f"No Armature found after importing {vrm_path}")
    rig = armatures[0]
    rig.name = "GuideArmature"

    # Unparent rig from any glTF root empty while preserving transform, and purge non-mesh helper empties.
    if rig.parent is not None:
        world = rig.matrix_world.copy()
        rig.parent = None
        rig.matrix_world = world

    # Rename VRoid J_Bip_* bones to canonical GuideArmature names cleanly.
    for src_name, dst_name in VROID_TO_GUIDE.items():
        bone = rig.data.bones.get(src_name)
        if bone is not None:
            bone.name = dst_name

    bones_present = {b.name for b in rig.data.bones}
    missing = sorted(set(HUMANOID_TO_GUIDE.values()) - bones_present)
    if missing:
        print(f"Warning: {gender} rig missing optional bones: {missing}")

    # Remove secondary spring-collider empties that are neither ARMATURE nor MESH.
    for obj in list(bpy.data.objects):
        if obj.type not in {"ARMATURE", "MESH"}:
            bpy.data.objects.remove(obj, do_unlink=True)

    # Identify and cleanly separate Body into Skin / Tops / Bottoms / Shoes, keeping Face morphs untouched.
    body_candidates = [obj for obj in bpy.data.objects if obj.type == "MESH" and "Body" in obj.name]
    face_candidates = [obj for obj in bpy.data.objects if obj.type == "MESH" and "Face" in obj.name]
    hair_candidates = [obj for obj in bpy.data.objects if obj.type == "MESH" and "Hair" in obj.name]

    _join_group(face_candidates, "Face")
    _join_group(hair_candidates, "Hair")

    grouped = {"Body_core": [], "Outfit_top": [], "Outfit_bottom": [], "Shoes": []}
    for body_obj in body_candidates:
        bpy.ops.object.select_all(action="DESELECT")
        body_obj.select_set(True)
        bpy.context.view_layer.objects.active = body_obj
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.mesh.separate(type="MATERIAL")
        bpy.ops.object.mode_set(mode="OBJECT")
        for piece in list(bpy.context.selected_objects):
            if piece.type != "MESH":
                continue
            # Remove unused material slots left behind after material separation.
            used_slots = {poly.material_index for poly in piece.data.polygons}
            for slot_idx in range(len(piece.data.materials) - 1, -1, -1):
                if slot_idx not in used_slots:
                    bpy.ops.object.select_all(action="DESELECT")
                    piece.select_set(True)
                    bpy.context.view_layer.objects.active = piece
                    piece.active_material_index = slot_idx
                    bpy.ops.object.material_slot_remove()
            target_group = _classify_material_group(piece)
            grouped.setdefault(target_group, []).append(piece)

    mesh_objs = []
    for name in ("Body_core", "Outfit_top", "Outfit_bottom", "Shoes"):
        joined = _join_group(grouped.get(name, []), name)
        if joined is not None:
            mesh_objs.append(joined)
    for name in ("Face", "Hair"):
        obj = bpy.data.objects.get(name)
        if obj is not None:
            mesh_objs.append(obj)

    for obj in mesh_objs:
        if obj.parent != rig:
            world = obj.matrix_world.copy()
            obj.parent = rig
            obj.matrix_world = world

    # VRM 0.x models face -Z in glTF (+Y in Blender); rotate 180 deg so front faces -Y camera & UAL rig.
    rig.rotation_mode = "XYZ"
    rig.rotation_euler = Euler((0.0, 0.0, math.pi), "XYZ")
    bpy.context.view_layer.update()

    _tune_materials()

    out_dir.mkdir(parents=True, exist_ok=True)
    base_blend = out_dir / f"guide_{gender}_base.blend"
    anim_blend = out_dir / f"guide_{gender}_animated.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(base_blend))

    triangle_breakdown = {obj.name: _mesh_triangles(obj) for obj in mesh_objs}
    total_tris = sum(triangle_breakdown.values())

    retarget_guide_animations.build(base_blend, anim_blend, ual_file=ual_file, render_previews=False)

    # Open animated blend, render gender previews (original + vest + aodai), and export GLB + VRM.
    bpy.ops.wm.open_mainfile(filepath=str(anim_blend))
    rig = bpy.data.objects["GuideArmature"]
    actions = {
        track.name: track.strips[0].action
        for track in rig.animation_data.nla_tracks
        if track.strips and track.strips[0].action is not None
    }
    _render_gender_previews(rig, actions, out_dir, gender=gender, outfits_dir=outfits_dir)
    bone_count = len(rig.data.bones)
    clip_names = sorted(actions.keys())

    export_guide.export(anim_blend, out_dir, prefix=f"guide_{gender}", export_morph=True)

    report = {
        "gender": gender,
        "source_vrm": str(vrm_path),
        "license": "VRoid Sample (commercialUsage=Allow, allowedUser=Everyone)",
        "total_triangles": total_tris,
        "triangles": triangle_breakdown,
        "bone_count": bone_count,
        "glb_bytes": (out_dir / f"guide_{gender}.glb").stat().st_size,
        "vrm_bytes": (out_dir / f"guide_{gender}.vrm").stat().st_size,
        "clips": clip_names,
    }
    (out_dir / f"build_report_{gender}.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return report


def main():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gender", default="all", choices=("female", "male", "all"))
    parser.add_argument("--out-dir", default="character_pipeline/outputs/guide_vroid", type=Path)
    parser.add_argument("--downloads-dir", default="character_pipeline/assets/guide/downloads/vroid", type=Path)
    parser.add_argument("--ual-file", default="character_pipeline/assets/guide/ual/UAL1_Standard.glb", type=Path)
    parser.add_argument("--outfits-dir", default="web_app/frontend/assets/guide/outfits", type=Path)
    parser.add_argument("--vrm-file", default=None, type=Path)
    args = parser.parse_args(argv)

    genders = ("female", "male") if args.gender == "all" else (args.gender,)
    for g in genders:
        build_gender(
            g,
            args.out_dir,
            args.downloads_dir,
            args.ual_file,
            outfits_dir=args.outfits_dir,
            vrm_override=args.vrm_file,
        )


if __name__ == "__main__":
    main()
