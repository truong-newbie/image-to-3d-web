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

from character_pipeline.guide_bone_map import (  # noqa: E402
    HUMANOID_TO_GUIDE,
    VRM_PARENT_CHAIN,
    VRM_TPOSE_REST_AXES,
    parse_motion_specs,
    resolve_bone_map,
)
from character_pipeline.procedural_gestures import gesture_keys  # noqa: E402
from character_pipeline.schema import validate_motion_payload  # noqa: E402


GUIDE_CLIP_ALIASES = {
    "idle": ("idle_loop", "idle"),
    "greet": ("idle_talking", "talk", "greet", "bow", "salute", "hello"),
    "point": ("interact", "point", "gesture"),
    "sit_enter": ("sitting_enter",),
    "sit_idle": ("sitting_idle",),
    "sit_talk": ("sitting_talking",),
    "sit_exit": ("sitting_exit",),
    "wave": ("walk_formal", "wave", "hello"),
    "walk": ("walk_loop", "walk"),
    "jog": ("jog_fwd", "jog"),
    "crouch_idle": ("crouch_idle",),
    "crouch_walk": ("crouch_fwd",),
    "jump_start": ("jump_start",),
    "jump_land": ("jump_land",),
    "pickup": ("pickup_table", "pickup"),
    "dance": ("dance_loop", "dance"),
}
ALIASES = GUIDE_CLIP_ALIASES
CORE_CLIPS = ("idle", "greet", "wave", "point")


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


def _anatomical_world_dir(arm_rot, bone):
    """Infer limb direction from joint->child head so glTF stub tails never flip limbs 180 deg."""
    children = list(bone.children)
    if not children:
        return None
    name_low = bone.name.lower()
    if any(k in name_low for k in ("hips", "pelvis", "root")):
        preferred = next((c for c in children if "spine" in c.name.lower()), None)
    elif any(k in name_low for k in ("chest", "spine_03", "upperchest")):
        preferred = next((c for c in children if any(k in c.name.lower() for k in ("neck", "upperchest", "chest", "spine"))), None)
    elif "hand" in name_low:
        preferred = next((c for c in children if "middle_01" in c.name or "Middle1" in c.name), None)
    else:
        preferred = None
    if preferred is None:
        preferred = next(
            (c for c in children if not any(f in c.name for f in ("thumb_", "index_", "middle_", "ring_", "pinky_", "Thumb", "Index", "Middle", "Ring", "Little"))),
            children[0],
        )
    delta = arm_rot @ (preferred.head_local - bone.head_local)
    return delta.normalized() if delta.length > 1e-4 else None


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
        (
            (src_name, dst_name)
            for src_name, dst_name in mapping.items()
            if not any(f in dst_name for f in ("thumb_", "index_", "middle_", "ring_", "pinky_"))
        ),
        key=lambda pair: _depth(target_rig.data.bones[pair[1]]),
    )
    target_pose = target_rig.pose.bones
    source_pose = source_rig.pose.bones
    previous_quaternions = {}
    src_arm_rot = source_rig.matrix_world.to_3x3().normalized()
    dst_arm_rot = target_rig.matrix_world.to_3x3().normalized()

    # Precompute constant T-to-A + local bone-roll offset in world space so glTF/VRM rigs never flip limbs.
    roll_offsets = {}
    for source_name, target_name in bone_pairs:
        src_bone = source_rig.data.bones[source_name]
        dst_bone = target_rig.data.bones[target_name]
        src_rest_w = src_arm_rot @ src_bone.matrix_local.to_3x3().normalized()
        dst_rest_w = dst_arm_rot @ dst_bone.matrix_local.to_3x3().normalized()
        src_dir = _anatomical_world_dir(src_arm_rot, src_bone)
        dst_dir = _anatomical_world_dir(dst_arm_rot, dst_bone)
        t_to_a = src_dir.rotation_difference(dst_dir).to_matrix() if (src_dir and dst_dir) else Matrix.Identity(3)
        roll_offsets[target_name] = (t_to_a @ src_rest_w).inverted() @ dst_rest_w

    for frame in range(start, frame_end + 1, 2):
        source_scene.frame_set(frame)
        bpy.context.view_layer.update()
        for source_name, target_name in bone_pairs:
            dst_bone = target_rig.data.bones[target_name]
            src_pose_bone = source_pose[source_name]
            dst_pose_bone = target_pose[target_name]

            src_cur_w = src_arm_rot @ src_pose_bone.matrix.to_3x3().normalized()
            desired_w = src_cur_w @ roll_offsets[target_name]

            parent = dst_bone.parent
            if parent:
                parent_pose = target_pose[parent.name].matrix
                parent_rest = parent.matrix_local
                parent_basis = parent_pose @ parent_rest.inverted() @ dst_bone.matrix_local
            else:
                parent_basis = dst_bone.matrix_local
            parent_basis_w = dst_arm_rot @ parent_basis.to_3x3().normalized()
            dst_pose_bone.rotation_mode = "QUATERNION"
            dst_pose_bone.location = (0.0, 0.0, 0.0)
            quaternion = (parent_basis_w.inverted() @ desired_w).to_quaternion().normalized()
            previous = previous_quaternions.get(target_name)
            if previous is not None and quaternion.dot(previous) < 0:
                quaternion = Quaternion(tuple(-value for value in quaternion))
            dst_pose_bone.rotation_quaternion = quaternion
            bpy.context.view_layer.update()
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


def _motion_json_action(rig, name, motion_path, target_fps=30):
    """Retargets a validated VRM motion.json clip (GVHMR or MediaPipe) onto GuideArmature."""
    payload = json.loads(Path(motion_path).read_text(encoding="utf-8"))
    validate_motion_payload(payload)
    frames = payload["frames"]
    src_fps = float(payload.get("fps") or target_fps)
    backend = str(payload.get("backend", "mocap"))

    action = bpy.data.actions.new(name)
    rig.animation_data_create().action = action
    for pb in rig.pose.bones:
        pb.rotation_mode = "QUATERNION"
        pb.rotation_quaternion = Quaternion((1.0, 0.0, 0.0, 0.0))

    rig_bones = set(rig.data.bones.keys())
    previous_quats = {}
    max_frame = 1

    for idx, frame_data in enumerate(frames):
        frame_num = max(1, int(round(idx * (target_fps / max(1e-3, src_fps)))) + 1)
        max_frame = max(max_frame, frame_num)
        rots = frame_data.get("rotations", {})

        vrm_global_q = {}
        for vrm_bone, vrm_parent in VRM_PARENT_CHAIN:
            parent_q = (
                vrm_global_q.get(vrm_parent, Quaternion((1.0, 0.0, 0.0, 0.0)))
                if vrm_parent
                else Quaternion((1.0, 0.0, 0.0, 0.0))
            )
            local_raw = rots.get(vrm_bone)
            vrm_global_q[vrm_bone] = (parent_q @ Quaternion(local_raw).normalized()) if local_raw else parent_q

        arm_posed_global = {}
        for vrm_bone, _ in VRM_PARENT_CHAIN:
            guide_bone = HUMANOID_TO_GUIDE.get(vrm_bone)
            if not guide_bone or guide_bone not in rig_bones:
                continue
            pb = rig.pose.bones[guide_bone]
            rest_global = pb.bone.matrix_local.to_3x3().to_quaternion()

            if vrm_bone in rots and backend != "gvhmr" and vrm_bone in VRM_TPOSE_REST_AXES:
                tpose_axis = Vector(VRM_TPOSE_REST_AXES[vrm_bone]).normalized()
                desired_dir = (vrm_global_q[vrm_bone] @ tpose_axis).normalized()
                rest_dir = (rest_global @ Vector((0.0, 1.0, 0.0))).normalized()
                desired_global = rest_dir.rotation_difference(desired_dir) @ rest_global
            elif vrm_bone in rots:
                desired_global = Quaternion(rots[vrm_bone]).normalized() @ rest_global
            else:
                desired_global = rest_global

            if pb.parent is not None:
                parent_rest = pb.parent.bone.matrix_local.to_3x3().to_quaternion()
                parent_posed = arm_posed_global.get(pb.parent.name, parent_rest)
                rel_rest = parent_rest.inverted() @ rest_global
                q_local = (parent_posed @ rel_rest).inverted() @ desired_global
                arm_posed_global[pb.name] = parent_posed @ rel_rest @ q_local
            else:
                q_local = rest_global.inverted() @ desired_global
                arm_posed_global[pb.name] = desired_global

            q_local = q_local.normalized()
            prev = previous_quats.get(guide_bone)
            if prev is not None and q_local.dot(prev) < 0.0:
                q_local = Quaternion(tuple(-c for c in q_local))
            previous_quats[guide_bone] = q_local.copy()
            pb.rotation_quaternion = q_local
            pb.keyframe_insert(data_path="rotation_quaternion", frame=frame_num, group=guide_bone)

    for curve in action.fcurves:
        for kf in curve.keyframe_points:
            kf.interpolation = "BEZIER"
    action["source"] = f"motion:{backend}"
    action["frames"] = max_frame
    action["loop"] = False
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
    hidden_prev = []
    for obj_name in ("Outfit_aodai", "Body_covered", "Body_arms"):
        obj = bpy.data.objects.get(obj_name)
        if obj is not None:
            hidden_prev.append((obj, obj.hide_render))
            obj.hide_render = True
    try:
        for name in ("idle", "greet", "point"):
            action = actions.get(name)
            if not action:
                continue
            rig.animation_data.action = action
            scene.frame_set(int(sum(action.frame_range) / 2))
            bpy.context.view_layer.update()
            scene.render.filepath = str(output_dir.resolve() / f"preview_{name}.png")
            try:
                bpy.ops.render.render(write_still=True)
            except Exception as exc:
                print(f"Preview render failed for {name}: {exc}")
        vest = bpy.data.objects.get("Outfit_vest")
        aodai = bpy.data.objects.get("Outfit_aodai")
        arms = bpy.data.objects.get("Body_arms")
        if vest and aodai and "idle" in actions:
            vest_prev, aodai_prev = vest.hide_render, aodai.hide_render
            arms_prev = arms.hide_render if arms else None
            vest.hide_render = True
            aodai.hide_render = False
            if arms:
                arms.hide_render = False
            rig.animation_data.action = actions["idle"]
            scene.frame_set(int(sum(actions["idle"].frame_range) / 2))
            bpy.context.view_layer.update()
            scene.render.filepath = str(output_dir.resolve() / "preview_aodai.png")
            try:
                bpy.ops.render.render(write_still=True)
            except Exception as exc:
                print(f"Preview render failed for aodai: {exc}")
            vest.hide_render, aodai.hide_render = vest_prev, aodai_prev
            if arms and arms_prev is not None:
                arms.hide_render = arms_prev
    finally:
        for obj, prev_state in hidden_prev:
            obj.hide_render = prev_state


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


def _import_ual_bundle(path):
    """Imports a UAL GLB/FBX once and returns (imported_rigs, imported_actions, cleanup_actions)."""
    before_actions = set(bpy.data.actions)
    try:
        if path.suffix.lower() == ".glb":
            bpy.ops.import_scene.gltf(filepath=str(path))
        else:
            bpy.ops.import_scene.fbx(filepath=str(path))
    except Exception as exc:
        print(f"UAL import failed for {path.name}: {exc}")
        return [], [], []
    imported_actions = [action for action in bpy.data.actions if action not in before_actions]
    return imported_actions


def build(input_blend, output_blend, ual_file=None, motion_specs=None, render_previews=True):
    bpy.ops.wm.open_mainfile(filepath=str(input_blend))
    rig = bpy.data.objects.get("GuideArmature")
    if rig is None or rig.type != "ARMATURE":
        raise RuntimeError("guide_base.blend has no GuideArmature")
    scene = bpy.context.scene
    scene.render.fps = 30
    out = Path(output_blend)
    motion_map = parse_motion_specs(motion_specs)
    ual_paths = _ual_files(ual_file, out.parent / "ual_extracted")
    in_place_ual = [path for path in ual_paths if "_rm" not in path.stem.lower()] or ual_paths
    prefer_glb = [path for path in in_place_ual if path.suffix.lower() == ".glb"] or in_place_ual
    action_names = set()
    if ual_file and not ual_paths:
        print(f"No GLB/FBX animation files found in UAL input: {ual_file}")

    actions = {}
    report = {}
    for name in GUIDE_CLIP_ALIASES:
        if name in motion_map:
            action = _motion_json_action(rig, name, motion_map[name], target_fps=30)
            actions[name] = action
            report[name] = {"frames": action.get("frames", 0), "source": action.get("source", "motion")}

    keep_objects = set(bpy.data.objects)
    imported_action_pool = []
    for candidate in prefer_glb:
        missing_clips = [name for name in GUIDE_CLIP_ALIASES if name not in actions]
        if not missing_clips:
            break
        imported_actions = _import_ual_bundle(candidate)
        imported_action_pool.extend(imported_actions)
        action_names.update(action.name for action in imported_actions)
        imported_rigs = [obj for obj in bpy.data.objects if obj not in keep_objects and obj.type == "ARMATURE"]
        if imported_rigs and imported_actions:
            source_rig = imported_rigs[-1]
            mapping, missing_bones = resolve_bone_map(source_rig.data.bones.keys(), rig.data.bones.keys())
            if not missing_bones:
                for name in missing_clips:
                    source_action = _source_action_for(name, imported_actions)
                    if source_action is None and len(imported_actions) == 1 and any(
                        alias in candidate.stem.lower() for alias in GUIDE_CLIP_ALIASES[name]
                    ):
                        source_action = imported_actions[0]
                    if source_action is None:
                        continue
                    source_name = source_action.name
                    action = _retarget_action(source_rig, source_action, rig, mapping, name)
                    if action:
                        action["source_clip"] = source_name
                        action["source"] = "ual"
                        actions[name] = action
                        report[name] = {"frames": action.get("frames", 0), "source": "ual"}
        _remove_imported_objects(keep_objects)

    for imported_action in imported_action_pool:
        if imported_action.users == 0:
            bpy.data.actions.remove(imported_action)

    for name in CORE_CLIPS:
        if name not in actions:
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
    parser.add_argument(
        "--motion",
        action="append",
        default=[],
        help="Optional clip=path/to/motion.json from extract_motion.py (GVHMR or MediaPipe).",
    )
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--skip-previews", action="store_true", help="Skip slow headless renders")
    args = parser.parse_args(argv)
    build(args.input_blend, args.out, args.ual, motion_specs=args.motion, render_previews=not args.skip_previews)


if __name__ == "__main__":
    main()
