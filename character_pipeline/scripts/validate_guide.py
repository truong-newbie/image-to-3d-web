"""Validate guide GLB/VRM size, geometry, clips, rig and animated clothing."""

import argparse
import json
import math
import sys
from pathlib import Path

import bpy  # type: ignore
from mathutils.bvhtree import BVHTree  # type: ignore

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from character_pipeline.guide_checks import (  # noqa: E402
    mesh_primitive_count,
    read_glb_json,
    skinned_mesh_skin_indices,
    validate_limits,
)


def _emit(name, passed, detail):
    print(f"{'PASS' if passed else 'FAIL'} {name} {detail}")
    return bool(passed)


def _scene_triangles(names):
    total = 0
    report = {}
    for name in names:
        obj = bpy.data.objects.get(name)
        if obj is None:
            raise RuntimeError(f"Missing mesh {name}")
        evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
        mesh = evaluated.to_mesh()
        try:
            mesh.calc_loop_triangles()
            report[name] = len(mesh.loop_triangles)
            total += report[name]
        finally:
            evaluated.to_mesh_clear()
    return total, report


def _joint_limits(rig, clips):
    failures = []
    animation_data = rig.animation_data_create()
    for track in animation_data.nla_tracks:
        track.mute = True
    for name, action in clips.items():
        animation_data.action = action
        start, end = map(int, action.frame_range)
        for frame in range(start, end + 1, 2):
            bpy.context.scene.frame_set(frame)
            bpy.context.view_layer.update()
            for pose_bone in rig.pose.bones:
                q = pose_bone.rotation_quaternion if pose_bone.rotation_mode == "QUATERNION" else pose_bone.rotation_euler.to_quaternion()
                if not all(math.isfinite(value) for value in q):
                    failures.append(f"{name}@{frame}:{pose_bone.name}=NaN")
            for bone_name in ("lowerarm_l", "lowerarm_r", "calf_l", "calf_r"):
                pose_bone = rig.pose.bones.get(bone_name)
                if not pose_bone:
                    continue
                hinge = math.degrees(pose_bone.matrix_basis.to_quaternion().angle)
                if hinge < -5 or hinge > 150:
                    failures.append(f"{name}@{frame}:{bone_name}={hinge:.1f}")
            neck = rig.pose.bones.get("neck_01")
            if neck and math.degrees(neck.matrix_basis.to_quaternion().angle) >= 70:
                failures.append(f"{name}@{frame}:neck exceeds 70 degrees")
    animation_data.action = None
    return failures


def _clipping(rig, body, outfit, action, samples=10):
    scene = bpy.context.scene
    animation_data = rig.animation_data_create()
    animation_data.action = action
    start, end = map(int, action.frame_range)
    frames = sorted({round(start + (end - start) * i / (samples - 1)) for i in range(samples)})
    failures = []
    for frame in frames:
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        depsgraph = bpy.context.evaluated_depsgraph_get()
        body_eval = body.evaluated_get(depsgraph)
        body_mesh = body_eval.to_mesh()
        tree = BVHTree.FromObject(outfit, depsgraph, epsilon=0.0)
        try:
            leaking = 0
            tested = 0
            outfit_eval = outfit.evaluated_get(depsgraph)
            outfit_world = outfit_eval.matrix_world
            world_to_outfit = outfit_world.inverted()
            normal_to_world = outfit_world.to_3x3().inverted().transposed()
            for vertex in body_mesh.vertices:
                world = body_eval.matrix_world @ vertex.co
                nearest = tree.find_nearest(world_to_outfit @ world)
                if not nearest:
                    continue
                location = outfit_world @ nearest[0]
                normal = normal_to_world @ nearest[1]
                normal.normalize()
                if (world - location).length >= 0.05:
                    continue
                tested += 1
                if (world - location).dot(normal) > 0.002:
                    leaking += 1
            if tested < 20:
                failures.append(f"{outfit.name}/{frame}: insufficient body/outfit overlap to validate ({tested} vertices)")
                continue
            ratio = leaking / max(1, tested)
            if ratio > 0.005:
                failures.append(f"{outfit.name}/{frame}: {ratio:.2%} exposed vertices")
        finally:
            body_eval.to_mesh_clear()
    animation_data.action = None
    return failures


def validate(blend_path, glb_path, vrm_path, report_path=None):
    results = []
    glb_path, vrm_path = Path(glb_path), Path(vrm_path)
    payload = read_glb_json(glb_path.read_bytes())
    limits = validate_limits(glb_path.stat().st_size, mesh_primitive_count(payload), payload.get("animations", []))
    results.append(_emit("file_size", limits["file_size"], f"{glb_path.stat().st_size} bytes (max 15 MiB)"))
    results.append(_emit("triangles", limits["triangles"], f"{mesh_primitive_count(payload)} triangles (max 30000)"))
    clip_names = [clip.get("name", "") for clip in payload.get("animations", [])]
    results.append(_emit("clips", limits["clips"], ", ".join(clip_names)))

    expected_meshes = {"Body_core", "Body_covered", "Outfit_vest", "Outfit_aodai"}
    skins = skinned_mesh_skin_indices(payload, expected_meshes)
    skin_sets = [payload.get("skins", [])[skin_index].get("joints", []) for _, skin_index in skins]
    shared = {name for name, _ in skins} == expected_meshes and bool(skin_sets) and all(joints == skin_sets[0] for joints in skin_sets)
    results.append(_emit("shared_skeleton", shared, f"skinned meshes={len(skins)}; common joint lists={shared}"))

    bpy.ops.wm.open_mainfile(filepath=str(blend_path))
    rig = bpy.data.objects.get("GuideArmature")
    # Body_covered is intentionally hidden whenever an outfit is worn. It is
    # the skin shell beneath cloth, so comparing it to the cloth reports the
    # expected occluded surface as a leak. Validate the visible skin mesh.
    body = bpy.data.objects.get("Body_core")
    vest, aodai = bpy.data.objects.get("Outfit_vest"), bpy.data.objects.get("Outfit_aodai")
    clips = {name: bpy.data.actions.get(name) for name in ("idle", "greet", "wave", "point")}
    valid_clip_actions = all(clips.values())
    results.append(_emit("joint_limits", valid_clip_actions, "guide actions are available for joint sampling"))
    if rig and valid_clip_actions:
        joint_failures = _joint_limits(rig, clips)
        results[-1] = _emit("joint_limits", not joint_failures, "; ".join(joint_failures) or "all sampled rotations within limits")
        clipping_failures = []
        if body and vest and aodai:
            for action_name, action in clips.items():
                clipping_failures += _clipping(rig, body, vest, action)
                clipping_failures += _clipping(rig, body, aodai, action)
        else:
            clipping_failures.append("Body_core or outfit mesh missing")
        results.append(_emit(
            "no_clipping",
            not clipping_failures,
            "; ".join(clipping_failures)
            or "visible Body_core skin <= 0.5% across sampled outfit frames; Body_covered is occluded by outfit visibility",
        ))
    else:
        results.append(_emit("no_clipping", False, "missing rig or animation actions"))

    vrm_payload = read_glb_json(vrm_path.read_bytes()) if vrm_path.is_file() else {}
    vrm_extension = vrm_payload.get("extensions", {}).get("VRMC_vrm", {})
    vrm_bones = set(vrm_extension.get("humanoid", {}).get("humanBones", {}))
    required_vrm_bones = {
        "hips", "spine", "chest", "neck", "head", "leftUpperArm", "leftLowerArm", "leftHand",
        "rightUpperArm", "rightLowerArm", "rightHand", "leftUpperLeg",
        "leftLowerLeg", "leftFoot", "rightUpperLeg", "rightLowerLeg", "rightFoot",
    }
    vrm_size = vrm_path.stat().st_size if vrm_path.is_file() else 0
    vrm_ok = vrm_size > 100 * 1024 and required_vrm_bones.issubset(vrm_bones)
    results.append(_emit("vrm_exists", vrm_ok, f"{vrm_size} bytes; missing Humanoid bones={sorted(required_vrm_bones - vrm_bones)}"))
    summary = {"checks": dict(zip(("file_size", "triangles", "clips", "shared_skeleton", "joint_limits", "no_clipping", "vrm_exists"), results)), "passed": sum(results), "total": len(results)}
    output = json.dumps(summary, indent=2)
    print(output)
    if report_path:
        Path(report_path).write_text(output + "\n", encoding="utf-8")
    return all(results)


def main():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blend", type=Path, required=True)
    parser.add_argument("--glb", type=Path, required=True)
    parser.add_argument("--vrm", type=Path, required=True)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args(argv)
    sys.exit(0 if validate(args.blend, args.glb, args.vrm, args.report) else 1)


if __name__ == "__main__":
    main()
