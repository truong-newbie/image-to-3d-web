"""Create four guide actions from Quaternius UAL clips with procedural fallbacks."""

import argparse
import json
import math
import sys
import zipfile
from pathlib import Path

import bpy  # type: ignore
from mathutils import Euler, Matrix, Quaternion, Vector  # type: ignore

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from character_pipeline.guide_bone_map import resolve_bone_map  # noqa: E402
from character_pipeline.procedural_gestures import gesture_keys  # noqa: E402


ALIASES = {
    "idle": ("idle",),
    "greet": ("greet", "bow", "salute", "hello"),
    "wave": ("wave", "hello"),
    "point": ("point", "interact", "gesture"),
}


def _depth(bone):
    depth = 0
    while bone.parent:
        depth += 1
        bone = bone.parent
    return depth


def _source_action_for(name, actions):
    for alias in ALIASES[name]:
        matches = [action for action in actions if alias in action.name.lower()]
        if matches:
            return sorted(matches, key=lambda action: len(action.name))[0]
    return None


def _retarget_action(source_rig, source_action, target_rig, mapping, action_name, fps=30):
    source_rig.animation_data_create().action = source_action
    target_rig.animation_data_create().action = None
    source_names = set(source_rig.data.bones.keys())
    target_names = set(target_rig.data.bones.keys())
    resolved, missing = resolve_bone_map(source_names, target_names)
    if missing:
        return None
    mapping = resolved

    action = bpy.data.actions.new(action_name)
    target_rig.animation_data.action = action
    source_scene = bpy.context.scene
    start, end = (int(source_action.frame_range[0]), int(source_action.frame_range[1]))
    frame_end = max(start + 1, end)
    bone_pairs = sorted(
        mapping.items(),
        key=lambda pair: _depth(target_rig.data.bones[pair[1]]),
    )
    target_pose = target_rig.pose.bones
    source_pose = source_rig.pose.bones
    previous_quaternions = {}

    for frame in range(start, frame_end + 1, 2):
        source_scene.frame_set(frame)
        bpy.context.view_layer.update()
        for source_name, target_name in bone_pairs:
            src_bone = source_rig.data.bones[source_name]
            dst_bone = target_rig.data.bones[target_name]
            src_pose_bone = source_pose[source_name]
            dst_pose_bone = target_pose[target_name]
            source_rest = src_bone.matrix_local.to_3x3().normalized()
            source_current = src_pose_bone.matrix.to_3x3().normalized()
            target_rest = dst_bone.matrix_local.copy()
            delta = source_current @ source_rest.inverted()
            desired = (delta @ target_rest.to_3x3()).to_quaternion().normalized()
            desired_pose = target_rest.copy()
            desired_pose.translation = dst_bone.head_local
            desired_pose = Matrix.LocRotScale(
                desired_pose.translation,
                desired,
                target_rest.to_scale(),
            )
            parent = dst_bone.parent
            if parent:
                parent_pose = target_pose[parent.name].matrix
                parent_rest = parent.matrix_local
                parent_basis = parent_pose @ parent_rest.inverted() @ target_rest
            else:
                parent_basis = target_rest
            dst_pose_bone.rotation_mode = "QUATERNION"
            dst_pose_bone.matrix_basis = parent_basis.inverted() @ desired_pose
            bpy.context.view_layer.update()
            quaternion = dst_pose_bone.rotation_quaternion.copy()
            previous = previous_quaternions.get(target_name)
            if previous is not None and quaternion.dot(previous) < 0:
                quaternion = Quaternion(tuple(-value for value in quaternion))
                dst_pose_bone.rotation_quaternion = quaternion
            previous_quaternions[target_name] = quaternion.copy()
            dst_pose_bone.keyframe_insert(data_path="rotation_quaternion", frame=frame, group=target_name)

    action["source"] = "ual"
    action["frames"] = frame_end - start + 1
    return action


def _procedural_action(rig, name):
    gesture = gesture_keys(name)
    action = bpy.data.actions.new(name)
    rig.animation_data_create().action = action
    for pose_bone in rig.pose.bones:
        pose_bone.rotation_mode = "QUATERNION"
        pose_bone.rotation_quaternion = Quaternion((1, 0, 0, 0))
    for bone_name, keyframes in gesture["keys"].items():
        pose_bone = rig.pose.bones.get(bone_name)
        if pose_bone is None:
            raise RuntimeError(f"Procedural {name} refers to missing guide bone {bone_name}")
        for frame, degrees in keyframes:
            pose_bone.rotation_quaternion = Euler(tuple(math.radians(v) for v in degrees), "XYZ").to_quaternion()
            pose_bone.keyframe_insert(data_path="rotation_quaternion", frame=frame, group=bone_name)
    for curve in action.fcurves:
        for keyframe in curve.keyframe_points:
            keyframe.interpolation = "BEZIER"
    action["source"] = "procedural"
    action["frames"] = gesture["frames"]
    action["loop"] = gesture["loop"]
    return action


def _remove_imported_objects(keep):
    for obj in list(bpy.data.objects):
        if obj not in keep:
            bpy.data.objects.remove(obj, do_unlink=True)


def _render_previews(rig, actions, output_dir):
    scene = bpy.context.scene
    camera_data = bpy.data.cameras.new("GuidePreviewCamera")
    camera = bpy.data.objects.new("GuidePreviewCamera", camera_data)
    scene.collection.objects.link(camera)
    camera.location = (0, -4.0, 0.9)
    camera.rotation_euler = (Vector((0, 0, 0.9)) - camera.location).to_track_quat("-Z", "Y").to_euler()
    camera_data.type = "ORTHO"
    camera_data.ortho_scale = 2.0
    scene.camera = camera
    light_data = bpy.data.lights.new("GuidePreviewLight", "AREA")
    light = bpy.data.objects.new("GuidePreviewLight", light_data)
    scene.collection.objects.link(light)
    light.location = (0, -2.0, 2.8)
    light_data.energy = 450
    light_data.shape = "DISK"
    light_data.size = 3.0
    scene.render.engine = "BLENDER_EEVEE_NEXT"
    scene.render.resolution_x = 512
    scene.render.resolution_y = 768
    scene.render.resolution_percentage = 100
    output_dir.mkdir(parents=True, exist_ok=True)
    for name, action in actions.items():
        rig.animation_data.action = action
        scene.frame_set(int(sum(action.frame_range) / 2))
        bpy.context.view_layer.update()
        scene.render.filepath = str(output_dir / f"preview_{name}.png")
        try:
            bpy.ops.render.render(write_still=True)
        except Exception as exc:
            print(f"Preview render failed for {name}: {exc}")


def _ual_files(ual_file, extract_dir):
    if not ual_file:
        return []
    path = Path(ual_file)
    if path.is_dir():
        return sorted(file for file in path.rglob("*") if file.suffix.lower() in {".glb", ".fbx"})
    if path.suffix.lower() == ".zip":
        extract_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(path) as archive:
            root = extract_dir.resolve()
            for member in archive.infolist():
                target = (root / member.filename).resolve()
                if target != root and root not in target.parents:
                    raise ValueError(f"Unsafe path in UAL archive: {member.filename}")
            archive.extractall(root)
        return sorted(file for file in extract_dir.rglob("*") if file.suffix.lower() in {".glb", ".fbx"})
    if path.suffix.lower() in {".glb", ".fbx"}:
        return [path]
    raise ValueError("UAL input must be a .zip, directory, .glb, or .fbx")


def _import_retarget_file(path, name, target_rig, keep_objects, action_names):
    before_actions = set(bpy.data.actions)
    try:
        if path.suffix.lower() == ".glb":
            bpy.ops.import_scene.gltf(filepath=str(path))
        else:
            bpy.ops.import_scene.fbx(filepath=str(path))
    except Exception as exc:
        print(f"UAL import failed for {path.name}; using procedural fallback: {exc}")
        _remove_imported_objects(keep_objects)
        for action in list(bpy.data.actions):
            if action not in before_actions and action.users == 0:
                bpy.data.actions.remove(action)
        return None
    imported_rigs = [obj for obj in bpy.data.objects if obj not in keep_objects and obj.type == "ARMATURE"]
    imported_actions = [action for action in bpy.data.actions if action not in before_actions]
    action_names.update(action.name for action in imported_actions)
    if imported_rigs:
        source_rig = imported_rigs[-1]
        source_action = _source_action_for(name, imported_actions)
        if source_action is None and len(imported_actions) == 1:
            source_action = imported_actions[0]
        action_matches = source_action is not None and any(
            alias in source_action.name.lower() for alias in ALIASES[name]
        )
        path_matches = any(alias in path.stem.lower() for alias in ALIASES[name])
        if source_action is not None and (action_matches or path_matches):
            source_name = source_action.name
            source_action.name = f"UAL_Source_{name}"
            mapping, missing = resolve_bone_map(source_rig.data.bones.keys(), target_rig.data.bones.keys())
            if not missing:
                action = _retarget_action(source_rig, source_action, target_rig, mapping, name)
                if action:
                    action["source_clip"] = source_name
                    action["source"] = "ual"
                    result = action
                else:
                    result = None
            else:
                result = None
        else:
            result = None
    else:
        result = None
    _remove_imported_objects(keep_objects)
    for imported_action in imported_actions:
        if imported_action.users == 0:
            bpy.data.actions.remove(imported_action)
    return result


def build(input_blend, output_blend, ual_file=None, render_previews=True):
    bpy.ops.wm.open_mainfile(filepath=str(input_blend))
    rig = bpy.data.objects.get("GuideArmature")
    if rig is None or rig.type != "ARMATURE":
        raise RuntimeError("guide_base.blend has no GuideArmature")
    scene = bpy.context.scene
    scene.render.fps = 30
    out = Path(output_blend)
    ual_paths = _ual_files(ual_file, out.parent / "ual_extracted")
    action_names = set()
    if ual_file and not ual_paths:
        print(f"No GLB/FBX animation files found in UAL input: {ual_file}")

    actions = {}
    report = {}
    for name in ("idle", "greet", "wave", "point"):
        action = None
        candidates = [
            path for path in ual_paths
            if any(alias in path.stem.lower() for alias in ALIASES[name])
        ]
        if not candidates and len(ual_paths) == 1:
            candidates = ual_paths
        keep_objects = set(bpy.data.objects)
        for candidate in candidates:
            action = _import_retarget_file(candidate, name, rig, keep_objects, action_names)
            if action:
                break
        if action is None:
            action = _procedural_action(rig, name)
        actions[name] = action
        report[name] = {"frames": action.get("frames", 0), "source": action.get("source", "procedural")}

    if ual_file:
        actions_path = Path(ual_file) if Path(ual_file).is_dir() else Path(ual_file).parent
        (actions_path / "actions.txt").write_text("\n".join(sorted(action_names)) + "\n", encoding="utf-8")
    animation_data = rig.animation_data_create()
    animation_data.action = None
    for name, action in actions.items():
        track = animation_data.nla_tracks.new()
        track.name = name
        strip = track.strips.new(name, 1, action)
        strip.name = name
        track.mute = False
    for track in animation_data.nla_tracks:
        track.mute = True
    if render_previews:
        _render_previews(rig, actions, out.parent)
    for track in animation_data.nla_tracks:
        track.mute = False
    animation_data.action = None
    out.parent.mkdir(parents=True, exist_ok=True)
    (out.parent / "animation_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    bpy.ops.wm.save_as_mainfile(filepath=str(out))
    print(json.dumps(report))


def main():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--in", dest="input_blend", required=True, type=Path)
    parser.add_argument("--ual", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--skip-previews", action="store_true", help="Skip slow headless renders")
    args = parser.parse_args(argv)
    build(args.input_blend, args.out, args.ual, render_previews=not args.skip_previews)


if __name__ == "__main__":
    main()
