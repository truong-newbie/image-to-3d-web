"""Blender headless retargeter & transparent EEVEE renderer + FFmpeg video composite.

Run inside Blender headless:
    blender -b --python character_pipeline/scripts/retarget_and_render.py -- \
        --character character_pipeline/outputs/hero.glb \
        --motion character_pipeline/outputs/motion.json \
        --outfit ao_dai \
        --bg-video background.mp4 \
        --out-video character_pipeline/outputs/composite_ao_dai.mp4
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from character_pipeline.blender_utils import (
    clear_scene_preserving_addons,
    ensure_addons_enabled,
)
from character_pipeline.render_utils import (
    build_ffmpeg_composite_command,
    compute_eevee_render_config,
    resolve_outfit_visibility_plan,
)
from character_pipeline.schema import validate_motion_payload

try:
    import bpy  # type: ignore
    from mathutils import Euler, Quaternion, Vector  # type: ignore
except ImportError:  # pragma: no cover - only available inside Blender
    bpy = None
    Euler = None
    Quaternion = None
    Vector = None

_MPFB_TO_VRM_FALLBACK_ALIASES: Dict[str, Tuple[str, ...]] = {
    "hips": ("hips", "root", "pelvis"),
    "spine": ("spine", "spine05", "spine04", "spine_01"),
    "chest": ("chest", "spine03", "spine02", "spine_02"),
    "upperChest": ("upperChest", "spine01", "spine02", "spine_03"),
    "neck": ("neck", "neck01"),
    "head": ("head",),
    "leftShoulder": ("leftShoulder", "clavicle.L", "clavicle_L", "shoulder01.L", "shoulder.L"),
    "leftUpperArm": ("leftUpperArm", "upperarm01.L", "upperarm_L", "upper_arm.L"),
    "leftLowerArm": ("leftLowerArm", "lowerarm01.L", "lowerarm_L", "forearm.L"),
    "leftHand": ("leftHand", "wrist.L", "hand_L", "hand.L"),
    "rightShoulder": ("rightShoulder", "clavicle.R", "clavicle_R", "shoulder01.R", "shoulder.R"),
    "rightUpperArm": ("rightUpperArm", "upperarm01.R", "upperarm_R", "upper_arm.R"),
    "rightLowerArm": ("rightLowerArm", "lowerarm01.R", "lowerarm_R", "forearm.R"),
    "rightHand": ("rightHand", "wrist.R", "hand_R", "hand.R"),
    "leftUpperLeg": ("leftUpperLeg", "upperleg01.L", "thigh_L", "thigh.L"),
    "leftLowerLeg": ("leftLowerLeg", "lowerleg01.L", "calf_L", "shin.L"),
    "leftFoot": ("leftFoot", "foot.L", "foot_L"),
    "leftToes": ("leftToes", "toe2-1.L", "toe1-1.L"),
    "rightUpperLeg": ("rightUpperLeg", "upperleg01.R", "thigh_R", "thigh.R"),
    "rightLowerLeg": ("rightLowerLeg", "lowerleg01.R", "calf_R", "shin.R"),
    "rightFoot": ("rightFoot", "foot.R", "foot_R"),
    "rightToes": ("rightToes", "toe2-1.R", "toe1-1.R"),
}

for _side_label, _dot_side in (("left", "L"), ("right", "R")):
    for _fnum, (_fname, _segs) in enumerate(
        (
            ("Thumb", ("Metacarpal", "Proximal", "Distal")),
            ("Index", ("Proximal", "Intermediate", "Distal")),
            ("Middle", ("Proximal", "Intermediate", "Distal")),
            ("Ring", ("Proximal", "Intermediate", "Distal")),
            ("Little", ("Proximal", "Intermediate", "Distal")),
        ),
        start=1,
    ):
        for _sidx, _seg in enumerate(_segs, start=1):
            _vrm_finger = f"{_side_label}{_fname}{_seg}"
            _MPFB_TO_VRM_FALLBACK_ALIASES[_vrm_finger] = (
                _vrm_finger,
                f"finger{_fnum}-{_sidx}.{_dot_side}",
            )


def _parse_args(argv: List[str]) -> argparse.Namespace:
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    parser = argparse.ArgumentParser(
        description="Retarget motion.json onto packaged character and composite over background video."
    )
    parser.add_argument("--character", required=True, help="Packaged .vrm or .glb character path.")
    parser.add_argument("--motion", required=True, help="Validated motion.json path.")
    parser.add_argument("--outfit", default=None, help="Outfit name to show (e.g., ao_dai, vest).")
    parser.add_argument("--manifest", default=None, help="Optional explicit manifest JSON path.")
    parser.add_argument("--bg-video", default=None, help="Optional background .mp4/.mov for composite.")
    parser.add_argument("--audio", default=None, help="Optional audio track for final composite.")
    parser.add_argument("--out-video", required=True, help="Final .mp4 composite (or FG preview) path.")
    parser.add_argument("--frames-dir", default=None, help="Optional directory to keep transparent RGBA PNGs.")
    parser.add_argument("--width", type=int, default=1080)
    parser.add_argument("--height", type=int, default=1920)
    parser.add_argument("--samples", type=int, default=16)
    parser.add_argument("--render-depth", action="store_true", help="Also emit normalized depth PNG pass.")
    return parser.parse_args(argv)


def _load_character(char_path: Path) -> None:
    ensure_addons_enabled("vrm", "mpfb")
    suffix = char_path.suffix.lower()
    if suffix == ".blend":
        bpy.ops.wm.open_mainfile(filepath=str(char_path))
        ensure_addons_enabled("vrm", "mpfb")
    elif suffix == ".vrm":
        clear_scene_preserving_addons()
        if hasattr(bpy.ops.import_scene, "vrm"):
            bpy.ops.import_scene.vrm(filepath=str(char_path))
        else:
            bpy.ops.import_scene.gltf(filepath=str(char_path))
    else:
        clear_scene_preserving_addons()
        bpy.ops.import_scene.gltf(filepath=str(char_path))


def _resolve_vrm_bone_map(armature: Any) -> Dict[str, str]:
    mapping: Dict[str, str] = {}
    pose_bones = armature.pose.bones

    vrm_ext = getattr(armature.data, "vrm_addon_extension", None)
    if vrm_ext is not None:
        try:
            human_bones = vrm_ext.vrm1.humanoid.human_bones
            for vrm_name in dir(human_bones):
                if vrm_name.startswith("_"):
                    continue
                entry = getattr(human_bones, vrm_name, None)
                node = getattr(entry, "node", None)
                bone_name = getattr(node, "bone_name", "")
                if bone_name and bone_name in pose_bones:
                    mapping[vrm_name] = bone_name
        except Exception:
            pass

    for vrm_name, candidates in _MPFB_TO_VRM_FALLBACK_ALIASES.items():
        if vrm_name in mapping:
            continue
        for cand in candidates:
            if cand in pose_bones:
                mapping[vrm_name] = cand
                break
    return mapping


def _apply_outfit_visibility(armature: Any, manifest_path: Optional[Path], active_outfit: Optional[str]) -> None:
    raw_map = armature.get("outfit_mask_map")
    outfit_mask_map: Dict[str, str] = json.loads(raw_map) if isinstance(raw_map, str) else {}
    if not outfit_mask_map and manifest_path and manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        for entry in manifest.get("outfits", []):
            if entry.get("name") and entry.get("mask_group"):
                outfit_mask_map[entry["name"]] = entry["mask_group"]

    plan = resolve_outfit_visibility_plan(
        [obj.name for obj in bpy.data.objects],
        outfit_mask_map,
        active_outfit,
    )
    for name in plan["visible_objects"]:
        obj = bpy.data.objects.get(name)
        if obj is not None:
            obj.hide_viewport = False
            obj.hide_render = False
    for name in plan["hidden_objects"]:
        obj = bpy.data.objects.get(name)
        if obj is not None:
            obj.hide_viewport = True
            obj.hide_render = True

    active_mask = plan["active_mask_modifier"]
    for obj in bpy.data.objects:
        if obj.type != "MESH":
            continue
        for mod in obj.modifiers:
            if mod.type == "MASK" and mod.name.startswith("Mask_"):
                enable = bool(active_mask and mod.name == active_mask)
                mod.show_viewport = enable
                mod.show_render = enable


_VRM_TPOSE_REST_AXES: Dict[str, Tuple[float, float, float]] = {
    "spine": (0.0, 0.0, 1.0),
    "chest": (0.0, 0.0, 1.0),
    "upperChest": (0.0, 0.0, 1.0),
    "neck": (0.0, 0.0, 1.0),
    "head": (0.0, 0.0, 1.0),
    "leftShoulder": (1.0, 0.0, 0.0),
    "leftUpperArm": (1.0, 0.0, 0.0),
    "leftLowerArm": (1.0, 0.0, 0.0),
    "leftHand": (1.0, 0.0, 0.0),
    "rightShoulder": (-1.0, 0.0, 0.0),
    "rightUpperArm": (-1.0, 0.0, 0.0),
    "rightLowerArm": (-1.0, 0.0, 0.0),
    "rightHand": (-1.0, 0.0, 0.0),
    "leftUpperLeg": (0.0, 0.0, -1.0),
    "leftLowerLeg": (0.0, 0.0, -1.0),
    "leftFoot": (0.0, -1.0, 0.0),
    "rightUpperLeg": (0.0, 0.0, -1.0),
    "rightLowerLeg": (0.0, 0.0, -1.0),
    "rightFoot": (0.0, -1.0, 0.0),
}

_VRM_PARENT_CHAIN: Tuple[Tuple[str, Optional[str]], ...] = (
    ("hips", None),
    ("spine", "hips"),
    ("chest", "spine"),
    ("upperChest", "chest"),
    ("neck", "upperChest"),
    ("head", "neck"),
    ("leftShoulder", "upperChest"),
    ("leftUpperArm", "leftShoulder"),
    ("leftLowerArm", "leftUpperArm"),
    ("leftHand", "leftLowerArm"),
    ("rightShoulder", "upperChest"),
    ("rightUpperArm", "rightShoulder"),
    ("rightLowerArm", "rightUpperArm"),
    ("rightHand", "rightLowerArm"),
    ("leftUpperLeg", "hips"),
    ("leftLowerLeg", "leftUpperLeg"),
    ("leftFoot", "leftLowerLeg"),
    ("rightUpperLeg", "hips"),
    ("rightLowerLeg", "rightUpperLeg"),
    ("rightFoot", "rightLowerLeg"),
)


def _world_delta_to_bone_local(pb: Any, quat_wxyz: List[float]) -> Any:
    """Converts a canonical world-axis rotation delta into pose bone local rest space."""
    q_world = Quaternion(quat_wxyz).normalized()
    rest_rot = pb.bone.matrix_local.to_3x3().to_quaternion()
    return rest_rot.inverted() @ q_world @ rest_rot


def _apply_motion_keyframes(armature: Any, payload: Dict[str, Any]) -> None:
    bone_map = _resolve_vrm_bone_map(armature)
    frames = payload["frames"]
    meshes_with_keys = [
        o for o in bpy.data.objects if o.type == "MESH" and o.data.shape_keys is not None
    ]

    for idx, frame in enumerate(frames):
        frame_num = idx + 1
        bpy.context.scene.frame_set(frame_num)

        rots = frame.get("rotations", {})
        # Build canonical world T-pose orientations down the VRM chain, then retarget by direction
        # alignment onto the Blender armature's actual A/T rest pose.
        vrm_global_q: Dict[str, Any] = {}
        for vrm_bone, vrm_parent in _VRM_PARENT_CHAIN:
            parent_q = vrm_global_q.get(vrm_parent, Quaternion((1.0, 0.0, 0.0, 0.0))) if vrm_parent else Quaternion((1.0, 0.0, 0.0, 0.0))
            local_raw = rots.get(vrm_bone)
            vrm_global_q[vrm_bone] = (parent_q @ Quaternion(local_raw).normalized()) if local_raw else parent_q

        arm_posed_global: Dict[str, Any] = {}
        for vrm_bone, _ in _VRM_PARENT_CHAIN:
            arm_bone_name = bone_map.get(vrm_bone)
            if not arm_bone_name:
                continue
            pb = armature.pose.bones[arm_bone_name]
            pb.rotation_mode = "QUATERNION"
            rest_global = pb.bone.matrix_local.to_3x3().to_quaternion()

            if vrm_bone in rots and vrm_bone in _VRM_TPOSE_REST_AXES:
                tpose_axis = Vector(_VRM_TPOSE_REST_AXES[vrm_bone]).normalized()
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
                pb.rotation_quaternion = (parent_posed @ rel_rest).inverted() @ desired_global
                arm_posed_global[pb.name] = parent_posed @ rel_rest @ pb.rotation_quaternion
            else:
                pb.rotation_quaternion = rest_global.inverted() @ desired_global
                arm_posed_global[pb.name] = desired_global
            pb.keyframe_insert(data_path="rotation_quaternion", frame=frame_num)

        for vrm_bone, quat_wxyz in rots.items():
            if any(b == vrm_bone for b, _ in _VRM_PARENT_CHAIN):
                continue
            arm_bone_name = bone_map.get(vrm_bone)
            if not arm_bone_name:
                continue
            pb = armature.pose.bones[arm_bone_name]
            pb.rotation_mode = "QUATERNION"
            pb.rotation_quaternion = _world_delta_to_bone_local(pb, quat_wxyz)
            pb.keyframe_insert(data_path="rotation_quaternion", frame=frame_num)

        if "hips" in bone_map and "hips_translation" in frame:
            hips_pb = armature.pose.bones[bone_map["hips"]]
            tx, ty, tz = frame["hips_translation"]
            local_offset = hips_pb.bone.matrix_local.to_3x3().inverted() @ Vector(
                (float(tx), float(ty), float(tz))
            )
            hips_pb.location = local_offset
            hips_pb.keyframe_insert(data_path="location", frame=frame_num)

        for expr_key, weight in frame.get("expressions", {}).items():
            for mesh_obj in meshes_with_keys:
                kb = mesh_obj.data.shape_keys.key_blocks.get(expr_key)
                if kb is not None:
                    kb.value = max(0.0, min(1.0, float(weight)))
                    kb.keyframe_insert(data_path="value", frame=frame_num)


def _setup_lighting_and_camera(scene: Any, cfg: Dict[str, Any], frames_dir: Path, depth_dir: Optional[Path]) -> None:
    scene.render.resolution_x = cfg["width"]
    scene.render.resolution_y = cfg["height"]
    scene.render.resolution_percentage = 100
    scene.render.fps = int(round(cfg["fps"]))
    scene.render.film_transparent = True
    scene.render.image_settings.file_format = cfg["file_format"]
    scene.render.image_settings.color_mode = cfg["color_mode"]
    # Explicit 5-digit frame mask so Blender emits 00001.png, matching FFmpeg `%05d.png`.
    scene.render.filepath = str(frames_dir / "#####")

    engine_items = {item.identifier for item in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items}
    scene.render.engine = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in engine_items else "BLENDER_EEVEE"
    if hasattr(scene, "eevee"):
        scene.eevee.taa_render_samples = cfg["samples"]

    cam_data = bpy.data.cameras.new("StageCam")
    cam_data.lens = 50.0
    cam_obj = bpy.data.objects.new("StageCam", cam_data)
    scene.collection.objects.link(cam_obj)
    cam_obj.location = (0.0, -3.0, 0.92)
    cam_obj.rotation_euler = Euler((math.radians(88.5), 0.0, 0.0), "XYZ")
    scene.camera = cam_obj

    for light_name, loc, energy in (
        ("KeyLight", (2.2, -2.2, 2.8), 180.0),
        ("FillLight", (-2.4, -1.8, 1.8), 75.0),
        ("RimLight", (0.2, 2.2, 2.5), 140.0),
    ):
        ldata = bpy.data.lights.new(light_name, type="AREA")
        ldata.energy = energy
        ldata.size = 1.5
        lobj = bpy.data.objects.new(light_name, ldata)
        lobj.location = loc
        scene.collection.objects.link(lobj)

    if depth_dir is not None:
        bpy.context.view_layer.use_pass_z = True
        scene.use_nodes = True
        tree = scene.node_tree
        tree.nodes.clear()
        rl = tree.nodes.new("CompositorNodeRLayers")
        comp = tree.nodes.new("CompositorNodeComposite")
        # Fixed [0.5m..8.0m] -> [1..0] MapRange prevents per-frame depth flicker.
        map_range = tree.nodes.new("CompositorNodeMapRange")
        map_range.use_clamp = True
        map_range.inputs["From Min"].default_value = 0.5
        map_range.inputs["From Max"].default_value = 8.0
        map_range.inputs["To Min"].default_value = 1.0
        map_range.inputs["To Max"].default_value = 0.0
        out_depth = tree.nodes.new("CompositorNodeOutputFile")
        out_depth.base_path = str(depth_dir)
        out_depth.file_slots[0].path = "depth_#####"
        tree.links.new(rl.outputs["Image"], comp.inputs["Image"])
        tree.links.new(rl.outputs["Depth"], map_range.inputs["Value"])
        tree.links.new(map_range.outputs["Value"], out_depth.inputs[0])


def _probe_video_height(video_path: Path) -> Optional[int]:
    ffprobe_bin = shutil.which("ffprobe")
    if not ffprobe_bin:
        return None
    proc = subprocess.run(
        [
            ffprobe_bin,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=height",
            "-of",
            "csv=p=0",
            str(video_path),
        ],
        capture_output=True,
        text=True,
    )
    if proc.returncode == 0 and proc.stdout.strip().isdigit():
        return int(proc.stdout.strip())
    return None


def main(argv: List[str] | None = None) -> int:
    if bpy is None:
        raise RuntimeError(
            "retarget_and_render.py phải được chạy bằng Blender headless: "
            "blender -b --python character_pipeline/scripts/retarget_and_render.py -- ..."
        )

    args = _parse_args(sys.argv[1:] if argv is None else argv)
    char_path = Path(args.character)
    motion_path = Path(args.motion)
    if not char_path.exists():
        raise FileNotFoundError(f"Không tìm thấy file nhân vật: {char_path}")
    if not motion_path.exists():
        raise FileNotFoundError(f"Không tìm thấy file motion.json: {motion_path}")

    payload = json.loads(motion_path.read_text(encoding="utf-8"))
    validate_motion_payload(payload)
    fps = float(payload["fps"])

    _load_character(char_path)
    armature = bpy.data.objects.get("CanonicalArmature") or next(
        (o for o in bpy.data.objects if o.type == "ARMATURE"),
        None,
    )
    if armature is None:
        raise RuntimeError("Nhân vật không chứa Armature nào.")

    manifest_path = Path(args.manifest) if args.manifest else char_path.with_suffix(".manifest.json")
    _apply_outfit_visibility(armature, manifest_path, args.outfit)
    _apply_motion_keyframes(armature, payload)

    cfg = compute_eevee_render_config(
        width=args.width,
        height=args.height,
        fps=fps,
        samples=args.samples,
        render_depth=args.render_depth,
    )

    scene = bpy.context.scene
    scene.frame_start = 1
    scene.frame_end = len(payload["frames"])

    out_video = Path(args.out_video)
    out_video.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp_str:
        frames_dir = Path(args.frames_dir) if args.frames_dir else Path(tmp_str) / "fg_rgba"
        frames_dir.mkdir(parents=True, exist_ok=True)
        if args.render_depth:
            depth_dir = (
                frames_dir.parent / "depth_pass"
                if args.frames_dir
                else out_video.parent / f"{out_video.stem}_depth"
            )
            depth_dir.mkdir(parents=True, exist_ok=True)
        else:
            depth_dir = None

        _setup_lighting_and_camera(scene, cfg, frames_dir, depth_dir)
        bpy.ops.render.render(animation=True)

        ffmpeg_bin = shutil.which("ffmpeg")
        if not ffmpeg_bin:
            raise RuntimeError("Thiếu `ffmpeg` để đóng gói chuỗi PNG thành MP4.")

        if args.bg_video:
            bg_path = Path(args.bg_video)
            if not bg_path.exists():
                raise FileNotFoundError(f"Không tìm thấy background video: {bg_path}")
            bg_height = _probe_video_height(bg_path)
            cmd = build_ffmpeg_composite_command(
                bg_video=bg_path,
                fg_frames_dir=frames_dir,
                out_video=out_video,
                fps=fps,
                audio_source=args.audio,
                scale_height=bg_height,
                ffmpeg_bin=ffmpeg_bin,
            )
        else:
            cmd = [
                ffmpeg_bin,
                "-y",
                "-framerate",
                f"{fps:.3f}".rstrip("0").rstrip("."),
                "-i",
                str(frames_dir / "%05d.png"),
            ]
            if args.audio:
                cmd.extend(["-i", str(args.audio), "-c:a", "aac", "-shortest"])
            cmd.extend(["-c:v", "libx264", "-pix_fmt", "yuv420p", str(out_video)])
        subprocess.run(cmd, check=True)
        print(f"[render] Rendered & composited -> {out_video}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
