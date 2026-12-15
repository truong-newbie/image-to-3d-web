"""Build realistic non-anime 3D guide GLB/VRM models from Mixamo/Avaturn/RPM sample GLBs."""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from pathlib import Path

import bpy  # type: ignore
from mathutils import Vector  # type: ignore

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from character_pipeline.blender_utils import clear_scene_preserving_addons
from character_pipeline.guide_bone_map import HUMANOID_TO_GUIDE, MIXAMO_TO_GUIDE
from character_pipeline.scripts import export_guide, retarget_guide_animations

REALISTIC_SAMPLE_URLS = {
    "avaturn": "https://raw.githubusercontent.com/met4citizen/TalkingHead/main/avatars/avaturn.glb",
    "avatarsdk": "https://raw.githubusercontent.com/met4citizen/TalkingHead/main/avatars/avatarsdk.glb",
    "brunette": "https://raw.githubusercontent.com/met4citizen/TalkingHead/main/avatars/brunette.glb",
    "michelle": "https://raw.githubusercontent.com/mrdoob/three.js/dev/examples/models/gltf/Michelle.glb",
}


def ensure_sample_glb(name: str, downloads_dir: Path) -> Path:
    if name not in REALISTIC_SAMPLE_URLS:
        raise ValueError(f"Unknown sample {name!r}; expected one of {sorted(REALISTIC_SAMPLE_URLS)}")
    url = REALISTIC_SAMPLE_URLS[name]
    target = downloads_dir / f"{name}.glb"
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


def _decimate_budget(mesh_objs, max_total_triangles: int = 28500):
    counts = {obj: _mesh_triangles(obj) for obj in mesh_objs}
    total = sum(counts.values())
    if total <= max_total_triangles:
        return counts
    static_objs = [obj for obj in mesh_objs if not obj.data.shape_keys and counts[obj] > 400]
    static_total = sum(counts[obj] for obj in static_objs)
    if static_total <= 0:
        return counts
    need_reduce = total - max_total_triangles
    ratio = max(0.25, min(0.95, (static_total - need_reduce) / float(static_total) * 0.94))
    for obj in static_objs:
        mod = obj.modifiers.new("RealisticBudgetDecimate", "DECIMATE")
        mod.ratio = ratio
        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.modifier_apply(modifier=mod.name)
        obj.select_set(False)
        counts[obj] = _mesh_triangles(obj)
    return counts


def _normalize_mesh_names(mesh_objs):
    for obj in mesh_objs:
        low = obj.name.lower()
        if any(k in low for k in ("outfit_top", "avaturn_look")):
            obj.name = "Outfit_top"
        elif "outfit_bottom" in low:
            obj.name = "Outfit_bottom"
        elif any(k in low for k in ("footwear", "shoes")):
            obj.name = "Shoes"
        elif any(k in low for k in ("head", "face")) and "eye" not in low:
            obj.name = "Face"


def _render_previews(rig, actions, out_dir: Path, name: str):
    scene = bpy.context.scene
    cam_data = bpy.data.cameras.new(f"RealPreviewCam_{name}")
    cam = bpy.data.objects.new(f"RealPreviewCam_{name}", cam_data)
    scene.collection.objects.link(cam)
    cam.location = (0.0, -3.5, 0.90)
    cam.rotation_euler = (Vector((0.0, 0.0, 0.88)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam_data.type = "ORTHO"
    cam_data.ortho_scale = 2.05
    scene.camera = cam

    light_data = bpy.data.lights.new(f"RealPreviewLight_{name}", "AREA")
    light = bpy.data.objects.new(f"RealPreviewLight_{name}", light_data)
    scene.collection.objects.link(light)
    light.location = (0.5, -2.5, 2.3)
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
            bg.inputs["Color"].default_value = (0.93, 0.95, 0.97, 1.0)
            bg.inputs["Strength"].default_value = 0.85

    animation_data = rig.animation_data_create()
    for track in animation_data.nla_tracks:
        track.mute = True

    out_dir.mkdir(parents=True, exist_ok=True)
    for clip in ("idle", "greet", "wave"):
        act = actions.get(clip)
        if act is None:
            continue
        animation_data.action = act
        scene.frame_set(int(sum(act.frame_range) / 2))
        bpy.context.view_layer.update()
        scene.render.filepath = str(out_dir.resolve() / f"{name}_preview_{clip}.png")
        bpy.ops.render.render(write_still=True)

    animation_data.action = None
    for track in animation_data.nla_tracks:
        track.mute = False


def build_realistic(name: str, out_dir: Path, downloads_dir: Path, ual_file: Path, glb_override: Path | None = None):
    glb_path = glb_override or ensure_sample_glb(name, downloads_dir)
    clear_scene_preserving_addons()
    bpy.ops.import_scene.gltf(filepath=str(glb_path))

    armatures = [obj for obj in bpy.data.objects if obj.type == "ARMATURE"]
    if not armatures:
        raise RuntimeError(f"No Armature found in {glb_path}")
    rig = armatures[0]
    rig.name = "GuideArmature"

    for bone in list(rig.data.bones):
        clean = bone.name.replace("mixamorig:", "")
        if clean != bone.name:
            bone.name = clean
    for src_name, dst_name in MIXAMO_TO_GUIDE.items():
        bone = rig.data.bones.get(src_name)
        if bone is not None:
            bone.name = dst_name

    bones_present = {b.name for b in rig.data.bones}
    missing = sorted(set(HUMANOID_TO_GUIDE.values()) - bones_present)
    if missing:
        print(f"Warning: {name} rig missing optional bones: {missing}")

    mesh_objs = [obj for obj in bpy.data.objects if obj.type == "MESH"]
    for obj in mesh_objs:
        if obj.parent != rig:
            world = obj.matrix_world.copy()
            obj.parent = rig
            obj.matrix_world = world
    _normalize_mesh_names(mesh_objs)

    # Remove any bundled sample animations (e.g. Michelle SambaDance) before retargeting UAL.
    for act in list(bpy.data.actions):
        bpy.data.actions.remove(act)

    counts = _decimate_budget(mesh_objs, max_total_triangles=28500)
    mesh_report = {obj.name: count for obj, count in counts.items()}
    total_tris = sum(counts.values())

    out_dir.mkdir(parents=True, exist_ok=True)
    base_blend = out_dir / f"guide_{name}_base.blend"
    anim_blend = out_dir / f"guide_{name}_animated.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(base_blend))

    retarget_guide_animations.build(base_blend, anim_blend, ual_file=ual_file, render_previews=False)

    bpy.ops.wm.open_mainfile(filepath=str(anim_blend))
    rig = bpy.data.objects["GuideArmature"]
    actions = {
        track.name: track.strips[0].action
        for track in rig.animation_data.nla_tracks
        if track.strips and track.strips[0].action is not None
    }
    _render_previews(rig, actions, out_dir, name=name)
    bone_count = len(rig.data.bones)
    clip_names = sorted(actions.keys())

    export_guide.export(anim_blend, out_dir, prefix=f"guide_{name}", export_morph=True)

    report = {
        "name": name,
        "source_glb": str(glb_path),
        "total_triangles": total_tris,
        "meshes": mesh_report,
        "bone_count": bone_count,
        "glb_bytes": (out_dir / f"guide_{name}.glb").stat().st_size,
        "vrm_bytes": (out_dir / f"guide_{name}.vrm").stat().st_size,
        "clips": clip_names,
    }
    (out_dir / f"build_report_{name}.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return report


def main():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", default="all", choices=("avaturn", "avatarsdk", "brunette", "michelle", "all"))
    parser.add_argument("--out-dir", default="character_pipeline/outputs/guide_realistic", type=Path)
    parser.add_argument("--downloads-dir", default="character_pipeline/assets/guide/downloads/realistic", type=Path)
    parser.add_argument("--ual-file", default="character_pipeline/assets/guide/ual/UAL1_Standard.glb", type=Path)
    parser.add_argument("--glb-file", default=None, type=Path)
    args = parser.parse_args(argv)

    targets = ("avaturn", "avatarsdk", "brunette") if args.name == "all" else (args.name,)
    for target in targets:
        build_realistic(target, args.out_dir, args.downloads_dir, args.ual_file, glb_override=args.glb_file)


if __name__ == "__main__":
    main()
