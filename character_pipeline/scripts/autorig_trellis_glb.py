"""Headless Blender auto-rig + UAL retargeting for static A-pose TRELLIS GLB characters."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import bpy  # type: ignore
from mathutils import Euler, Vector  # type: ignore

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from character_pipeline.autorig_math import (
    GUIDE_BONE_PARENTS,
    classify_vertex_region,
    compute_region_capsule_weights,
    detect_front_flip_needed,
    estimate_apose_landmarks,
)
from character_pipeline.blender_utils import clear_scene_preserving_addons
from character_pipeline.guide_bone_map import resolve_bone_map
from character_pipeline.scripts.build_guide_character import _decimate_to, _mesh_triangles
from character_pipeline.scripts.export_guide import _export_glb, _resize_textures
from character_pipeline.scripts.retarget_guide_animations import (
    _import_ual_bundle,
    _procedural_action,
    _remove_imported_objects,
    _retarget_action,
    _source_action_for,
)

DEFAULT_CLIPS = ("idle", "greet", "wave", "point", "walk", "dance")


def _import_and_normalize_mesh(input_glb: Path, target_height: float = 1.70):
    bpy.ops.import_scene.gltf(filepath=str(input_glb))
    meshes = [obj for obj in bpy.data.objects if obj.type == "MESH"]
    if not meshes:
        raise RuntimeError(f"No mesh found inside GLB: {input_glb}")

    bpy.ops.object.select_all(action="DESELECT")
    for obj in meshes:
        obj.parent = None
        obj.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    if len(meshes) > 1:
        bpy.ops.object.join()
    mesh_obj = bpy.context.view_layer.objects.active
    mesh_obj.name = "CustomGuideMesh"
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

    # Normalize height to target_height with min Z = 0, centered X/Y.
    world_coords = [mesh_obj.matrix_world @ v.co for v in mesh_obj.data.vertices]
    zs = [c.z for c in world_coords]
    min_z, max_z = min(zs), max(zs)
    span_z = max(0.1, max_z - min_z)
    scale = target_height / span_z

    xs = [c.x for c in world_coords]
    ys = [c.y for c in world_coords]
    mid_x = 0.5 * (min(xs) + max(xs))
    mid_y = 0.5 * (min(ys) + max(ys))
    for v in mesh_obj.data.vertices:
        c = mesh_obj.matrix_world @ v.co
        v.co = Vector(((c.x - mid_x) * scale, (c.y - mid_y) * scale, (c.z - min_z) * scale))
    mesh_obj.data.update()

    coords = [(v.co.x, v.co.y, v.co.z) for v in mesh_obj.data.vertices]
    if detect_front_flip_needed(coords, height=target_height):
        mesh_obj.rotation_euler = Euler((0.0, 0.0, 3.141592653589793), "XYZ")
        bpy.ops.object.select_all(action="DESELECT")
        mesh_obj.select_set(True)
        bpy.context.view_layer.objects.active = mesh_obj
        bpy.ops.object.transform_apply(location=False, rotation=True, scale=False)
        coords = [(v.co.x, v.co.y, v.co.z) for v in mesh_obj.data.vertices]

    # Enhance TRELLIS albedo material for clean studio lighting (non-metallic matte cloth/skin).
    for mat in mesh_obj.data.materials:
        if mat and mat.use_nodes:
            bsdf = mat.node_tree.nodes.get("Principled BSDF")
            if bsdf:
                if "Roughness" in bsdf.inputs:
                    bsdf.inputs["Roughness"].default_value = 0.72
                if "Specular IOR Level" in bsdf.inputs:
                    bsdf.inputs["Specular IOR Level"].default_value = 0.25

    return mesh_obj, coords


def _create_fitted_armature(landmarks):
    segments = landmarks["segments"]
    arm_data = bpy.data.armatures.new("GuideArmatureData")
    rig = bpy.data.objects.new("GuideArmature", arm_data)
    bpy.context.collection.objects.link(rig)
    bpy.ops.object.select_all(action="DESELECT")
    rig.select_set(True)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")

    edit_bones = arm_data.edit_bones
    created = {}
    for bone_name, parent_name in GUIDE_BONE_PARENTS.items():
        eb = edit_bones.new(bone_name)
        head, tail = segments[bone_name]
        eb.head = Vector(head)
        tail_v = Vector(tail)
        if (tail_v - eb.head).length < 0.02:
            tail_v = eb.head + Vector((0.0, 0.0, 0.05))
        eb.tail = tail_v
        eb.use_deform = True
        if any(k in bone_name for k in ("clavicle", "upperarm", "lowerarm", "hand")):
            eb.align_roll(Vector((0.0, 0.0, 1.0)))
        else:
            eb.align_roll(Vector((0.0, -1.0, 0.0)))
        created[bone_name] = eb

    for bone_name, parent_name in GUIDE_BONE_PARENTS.items():
        if parent_name and parent_name in created:
            created[bone_name].parent = created[parent_name]
            created[bone_name].use_connect = False

    bpy.ops.object.mode_set(mode="OBJECT")
    return rig


def _assign_capsule_weights(mesh_obj, rig, landmarks):
    segments = landmarks["segments"]
    groups = {bone_name: mesh_obj.vertex_groups.new(name=bone_name) for bone_name in GUIDE_BONE_PARENTS}
    for v in mesh_obj.data.vertices:
        coord = (v.co.x, v.co.y, v.co.z)
        region = classify_vertex_region(coord, landmarks)
        weights = compute_region_capsule_weights(coord, region, segments)
        for bone_name, w in weights.items():
            groups[bone_name].add([v.index], float(w), "REPLACE")

    mesh_obj.parent = rig
    mod = mesh_obj.modifiers.new(name="Armature", type="ARMATURE")
    mod.object = rig

    bpy.ops.object.select_all(action="DESELECT")
    mesh_obj.select_set(True)
    bpy.context.view_layer.objects.active = mesh_obj
    bpy.ops.object.mode_set(mode="WEIGHT_PAINT")
    bpy.ops.object.vertex_group_smooth(group_select_mode="ALL", factor=0.45, repeat=3)
    bpy.ops.object.mode_set(mode="OBJECT")


def _retarget_clips(rig, ual_file: Path, clips):
    actions = {}
    report = {}
    keep_objects = set(bpy.data.objects)
    imported_actions = []
    source_rig = None
    if ual_file.exists():
        imported = _import_ual_bundle(ual_file)
        imported_actions = imported[0] if isinstance(imported, tuple) else imported
        imported_rigs = [obj for obj in bpy.data.objects if obj not in keep_objects and obj.type == "ARMATURE"]
        dst_names = set(rig.data.bones.keys())
        for candidate in imported_rigs:
            _, missing_bones = resolve_bone_map(set(candidate.data.bones.keys()), dst_names)
            if not missing_bones:
                source_rig = candidate
                break

        if source_rig is not None:
            src_names = set(source_rig.data.bones.keys())
            mapping, _ = resolve_bone_map(src_names, dst_names)
            for name in clips:
                source_action = _source_action_for(name, imported_actions)
                if source_action is None:
                    continue
                action = _retarget_action(source_rig, source_action, rig, mapping, name)
                if action:
                    action["source"] = "ual"
                    action["source_clip"] = source_action.name
                    actions[name] = action
                    report[name] = {"frames": int(action.get("frames", 0)), "source": "ual"}
        _remove_imported_objects(keep_objects)
        for act in imported_actions:
            if act.users == 0:
                bpy.data.actions.remove(act)

    for name in ("idle", "greet", "wave", "point"):
        if name in clips and name not in actions:
            act = _procedural_action(rig, name)
            actions[name] = act
            report[name] = {"frames": int(act.get("frames", 0)), "source": act.get("source", "procedural")}

    animation_data = rig.animation_data_create()
    animation_data.action = None
    for name, action in actions.items():
        track = animation_data.nla_tracks.new()
        track.name = name
        strip = track.strips.new(name, 1, action)
        strip.name = name
        track.mute = False
    return actions, report


def _render_custom_previews(rig, actions, out_dir: Path):
    scene = bpy.context.scene
    camera_data = bpy.data.cameras.new("CustomPreviewCam")
    camera = bpy.data.objects.new("CustomPreviewCam", camera_data)
    scene.collection.objects.link(camera)
    camera.location = (0.0, -3.6, 0.90)
    camera.rotation_euler = (Vector((0.0, 0.0, 0.88)) - camera.location).to_track_quat("-Z", "Y").to_euler()
    camera_data.type = "ORTHO"
    camera_data.ortho_scale = 2.05
    scene.camera = camera

    light_data = bpy.data.lights.new("CustomKeyLight", "AREA")
    light = bpy.data.objects.new("CustomKeyLight", light_data)
    scene.collection.objects.link(light)
    light.location = (0.6, -2.5, 2.4)
    light.rotation_euler = (Vector((0.0, 0.0, 1.0)) - light.location).to_track_quat("-Z", "Y").to_euler()
    light_data.energy = 380
    light_data.size = 3.0

    scene.render.engine = "BLENDER_EEVEE_NEXT"
    scene.render.resolution_x = 576
    scene.render.resolution_y = 768
    scene.render.resolution_percentage = 100
    if scene.world and scene.world.use_nodes:
        bg = scene.world.node_tree.nodes.get("Background")
        if bg:
            bg.inputs["Color"].default_value = (0.94, 0.95, 0.97, 1.0)
            bg.inputs["Strength"].default_value = 0.85

    animation_data = rig.animation_data_create()
    for track in animation_data.nla_tracks:
        track.mute = True

    out_dir.mkdir(parents=True, exist_ok=True)
    # Render rest pose first, then animated frames.
    animation_data.action = None
    bpy.context.view_layer.update()
    scene.render.filepath = str(out_dir.resolve() / "preview_custom_rest.png")
    bpy.ops.render.render(write_still=True)

    for name in ("idle", "greet", "wave"):
        action = actions.get(name)
        if not action:
            continue
        animation_data.action = action
        scene.frame_set(int(sum(action.frame_range) / 2))
        bpy.context.view_layer.update()
        scene.render.filepath = str(out_dir.resolve() / f"preview_custom_{name}.png")
        bpy.ops.render.render(write_still=True)

    animation_data.action = None
    for track in animation_data.nla_tracks:
        track.mute = False


def autorig(input_glb: Path, out_glb: Path, ual_file: Path, clips, out_dir: Path, max_triangles: int = 28000):
    clear_scene_preserving_addons()
    mesh_obj, coords = _import_and_normalize_mesh(Path(input_glb))
    landmarks = estimate_apose_landmarks(coords, height=1.70)
    rig = _create_fitted_armature(landmarks)
    _assign_capsule_weights(mesh_obj, rig, landmarks)

    pre_tris = _mesh_triangles(mesh_obj)
    _decimate_to(mesh_obj, int(max_triangles))
    post_tris = _mesh_triangles(mesh_obj)

    actions, anim_report = _retarget_clips(rig, Path(ual_file), clips)
    _render_custom_previews(rig, actions, Path(out_dir))

    bpy.ops.object.select_all(action="DESELECT")
    rig.select_set(True)
    mesh_obj.select_set(True)
    bpy.context.view_layer.objects.active = rig
    _resize_textures(1024)
    Path(out_glb).parent.mkdir(parents=True, exist_ok=True)
    _export_glb(Path(out_glb), draco=True)

    report = {
        "input_glb": str(input_glb),
        "out_glb": str(out_glb),
        "out_bytes": Path(out_glb).stat().st_size,
        "triangles_before_decimate": pre_tris,
        "triangles_after_decimate": post_tris,
        "bone_count": len(rig.data.bones),
        "clips": anim_report,
    }
    report_path = Path(out_dir) / "autorig_report.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return report


def main():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="Auto-rig a static TRELLIS A-pose GLB and retarget UAL clips.")
    parser.add_argument("--input", required=True, help="Static GLB generated by TRELLIS.")
    parser.add_argument("--out-glb", required=True, help="Animated GLB output path.")
    parser.add_argument(
        "--ual-file",
        default="character_pipeline/assets/guide/ual/UAL1_Standard.glb",
        help="Path to UAL1_Standard.glb.",
    )
    parser.add_argument("--clips", default=",".join(DEFAULT_CLIPS), help="Comma-separated UAL clip names.")
    parser.add_argument("--out-dir", default="character_pipeline/outputs/custom_3d", help="Preview/report folder.")
    parser.add_argument("--max-triangles", type=int, default=28000)
    args = parser.parse_args(argv)
    clips = [c.strip() for c in args.clips.split(",") if c.strip()]
    autorig(Path(args.input), Path(args.out_glb), Path(args.ual_file), clips, Path(args.out_dir), args.max_triangles)


if __name__ == "__main__":
    main()
