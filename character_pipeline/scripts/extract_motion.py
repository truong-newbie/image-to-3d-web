"""Open-source video mocap extraction CLI (MediaPipe Holistic + optional GVHMR + WAV lip-sync).

Produces license-safe VRM rotation timelines (`motion.json`) and optional `.bvh`
without ever emitting or storing SMPL/SMPL-X body meshes.

Example:
    python character_pipeline/scripts/extract_motion.py \
        --video sample_speaker.mp4 \
        --backend mediapipe \
        --out-motion character_pipeline/outputs/motion.json \
        --out-bvh character_pipeline/outputs/motion.bvh
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from character_pipeline.bvh_writer import write_bvh
from character_pipeline.motion_math import (
    audio_wav_to_mouth_weights,
    landmarks_to_vrm_quats,
    mp_world_to_zup,
    sanitize_motion_frames,
    smooth_motion_frames,
    smpl_pose_to_vrm_quats,
    vec_yup_to_blender_zup,
)
from character_pipeline.schema import validate_motion_payload


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Extract full-body, finger, and mouth/blink motion from real video."
    )
    parser.add_argument("--video", required=True, help="Input real human video (.mp4/.mov).")
    parser.add_argument(
        "--backend",
        choices=("mediapipe", "gvhmr"),
        default="mediapipe",
        help="Open mocap backend: 'mediapipe' (fast/CPU) or 'gvhmr' (GPU gravity-aware).",
    )
    parser.add_argument(
        "--out-motion",
        required=True,
        help="Destination path for intermediate motion.json.",
    )
    parser.add_argument("--out-bvh", default=None, help="Optional .bvh output path.")
    parser.add_argument(
        "--audio",
        default=None,
        help="Optional explicit 16-bit WAV audio file for lip-sync (auto-extracted via ffmpeg if omitted).",
    )
    parser.add_argument("--fps", type=float, default=None, help="Override target FPS.")
    parser.add_argument(
        "--gvhmr-result",
        default=None,
        help="Optional precomputed GVHMR .pt/.npz/--json pose dump containing body_pose & global_orient.",
    )
    parser.add_argument(
        "--keep-fingers",
        action="store_true",
        help="Keep noisy finger bone rotations instead of keeping hands in natural relaxed pose.",
    )
    parser.add_argument(
        "--no-joint-limits",
        action="store_true",
        help="Disable anatomical quaternion angle clamping on extracted body joints.",
    )
    return parser


def _maybe_extract_wav_from_video(video_path: Path, tmp_dir: Path) -> Optional[Path]:
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        return None
    wav_path = tmp_dir / "extracted_audio.wav"
    cmd = [
        ffmpeg_bin,
        "-y",
        "-i",
        str(video_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-sample_fmt",
        "s16",
        str(wav_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode == 0 and wav_path.exists() and wav_path.stat().st_size > 44:
        return wav_path
    return None


def _landmark_list_to_tuples(lm_list: Any) -> List[Tuple[float, float, float]]:
    return [(float(p.x), float(p.y), float(p.z)) for p in lm_list.landmark]


def _extract_mediapipe_frames(video_path: Path, target_fps: Optional[float]) -> Tuple[float, List[Dict[str, Any]]]:
    try:
        import cv2  # type: ignore
        import mediapipe as mp  # type: ignore
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "Thiếu `opencv-python-headless` hoặc `mediapipe`. "
            "Hãy chạy `pip install mediapipe opencv-python-headless` hoặc dùng setup_blender_colab.sh."
        ) from exc

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"Không mở được video: {video_path}")

    src_fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
    fps = float(target_fps or src_fps or 30.0)
    next_target_time = 0.0

    mp_holistic = mp.solutions.holistic
    frames: List[Dict[str, Any]] = []
    raw_idx = 0
    out_idx = 0

    with mp_holistic.Holistic(
        static_image_mode=False,
        model_complexity=1,
        refine_face_landmarks=True,
        min_detection_confidence=0.5,
        min_tracking_confidence=0.5,
    ) as holistic:
        while True:
            ok, bgr = cap.read()
            if not ok:
                break
            cur_time = raw_idx / max(1e-3, src_fps)
            raw_idx += 1
            if target_fps and cur_time + 1e-6 < next_target_time:
                continue
            next_target_time += 1.0 / max(1e-3, fps)

            img_h, img_w = bgr.shape[:2]
            aspect = float(img_h) / max(1.0, float(img_w))
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            res = holistic.process(rgb)

            rotations: Dict[str, List[float]] = {"hips": [1.0, 0.0, 0.0, 0.0]}
            hips_trans = [0.0, 0.0, 0.0]

            if res.pose_world_landmarks is not None:
                pose_pts = _landmark_list_to_tuples(res.pose_world_landmarks)
                pose_vis = [float(getattr(p, "visibility", 1.0)) for p in res.pose_world_landmarks.landmark]
                left_hand = _landmark_list_to_tuples(res.left_hand_landmarks) if res.left_hand_landmarks else None
                right_hand = _landmark_list_to_tuples(res.right_hand_landmarks) if res.right_hand_landmarks else None
                rotations = landmarks_to_vrm_quats(
                    pose_pts,
                    left_hand=left_hand,
                    right_hand=right_hand,
                    pose_visibilities=pose_vis,
                )
                hip_mid = (
                    0.5 * (pose_pts[23][0] + pose_pts[24][0]),
                    0.5 * (pose_pts[23][1] + pose_pts[24][1]),
                    0.5 * (pose_pts[23][2] + pose_pts[24][2]),
                )
                hips_trans = (
                    [round(v, 5) for v in mp_world_to_zup(hip_mid)]
                    if min(pose_vis[23], pose_vis[24]) >= 0.45
                    else [0.0, 0.0, 0.0]
                )

            expressions: Dict[str, float] = {}
            if res.face_landmarks is not None and len(res.face_landmarks.landmark) >= 387:
                lm = res.face_landmarks.landmark
                mouth_open = (abs(lm[14].y - lm[13].y) * aspect) / max(1e-4, abs(lm[152].y - lm[10].y) * aspect)
                left_eye = (abs(lm[145].y - lm[159].y) * aspect) / max(1e-4, abs(lm[133].x - lm[33].x))
                right_eye = (abs(lm[374].y - lm[386].y) * aspect) / max(1e-4, abs(lm[263].x - lm[362].x))
                expressions["aa"] = round(max(0.0, min(1.0, (mouth_open - 0.015) * 8.0)), 4)
                expressions["jawOpen"] = expressions["aa"]
                expressions["blinkLeft"] = round(max(0.0, min(1.0, 1.0 - left_eye * 3.5)), 4)
                expressions["blinkRight"] = round(max(0.0, min(1.0, 1.0 - right_eye * 3.5)), 4)

            frames.append(
                {
                    "frame_index": out_idx,
                    "rotations": rotations,
                    "hips_translation": hips_trans,
                    "expressions": expressions,
                }
            )
            out_idx += 1

    cap.release()
    if not frames:
        raise RuntimeError(f"Video không đọc được frame nào: {video_path}")
    return fps, frames


def _extract_gvhmr_frames(
    video_path: Path,
    target_fps: Optional[float],
    gvhmr_result_path: Optional[str],
) -> Tuple[float, List[Dict[str, Any]]]:
    """Converts GVHMR SMPL pose predictions (rotations only, zero mesh) to VRM timeline."""
    fps = float(target_fps or 30.0)
    if not gvhmr_result_path:
        raise RuntimeError(
            "Backend `gvhmr` cần `--gvhmr-result <path/to/hmr4d_results.pt|.json>` từ môi trường GPU GVHMR "
            "(hoặc dùng `--backend mediapipe` để chạy trực tiếp không cần cài GVHMR)."
        )

    res_path = Path(gvhmr_result_path)
    if not res_path.exists():
        raise FileNotFoundError(f"Không tìm thấy GVHMR result file: {res_path}")

    if res_path.suffix.lower() == ".json":
        raw = json.loads(res_path.read_text(encoding="utf-8"))
        body_poses = raw["body_pose"]
        global_orients = raw.get("global_orient")
        trans_list = raw.get("transl")
        fps = float(raw.get("fps", fps))
    else:
        try:
            import torch  # type: ignore
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError("Cần PyTorch (`torch`) để đọc GVHMR `.pt` result.") from exc
        data = torch.load(str(res_path), map_location="cpu")
        smpl_params = data.get("smpl_params_global", data.get("smpl_params_incam", data))
        body_poses = smpl_params["body_pose"].reshape(-1, 21, 3).tolist()
        global_orients = (
            smpl_params["global_orient"].reshape(-1, 3).tolist()
            if "global_orient" in smpl_params
            else None
        )
        trans_list = smpl_params["transl"].reshape(-1, 3).tolist() if "transl" in smpl_params else None

    frames: List[Dict[str, Any]] = []
    for idx, pose_21 in enumerate(body_poses):
        g_orient = global_orients[idx] if global_orients is not None else None
        rots = smpl_pose_to_vrm_quats(pose_21, global_orient_3=g_orient)
        raw_t = trans_list[idx] if trans_list is not None else (0.0, 0.0, 0.0)
        zup_t = vec_yup_to_blender_zup((float(raw_t[0]), float(raw_t[1]), float(raw_t[2])))
        frames.append(
            {
                "frame_index": idx,
                "rotations": rots,
                "hips_translation": [round(v, 5) for v in zup_t],
                "expressions": {},
            }
        )
    return fps, frames


def _apply_wav_lipsync(frames: List[Dict[str, Any]], wav_path: Path, fps: float) -> None:
    mouth_weights = audio_wav_to_mouth_weights(wav_path, fps=fps)
    for idx, frame in enumerate(frames):
        if idx >= len(mouth_weights):
            break
        audio_aa = mouth_weights[idx]
        expr = frame.setdefault("expressions", {})
        # Blend FaceMesh mouth openness with audio envelope so closed-jaw audio still animates.
        existing = float(expr.get("aa", 0.0))
        combined = round(max(existing, audio_aa), 4)
        expr["aa"] = combined
        expr["jawOpen"] = combined


def main(argv: List[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    video_path = Path(args.video)
    if args.backend == "mediapipe" and not video_path.exists():
        raise FileNotFoundError(f"Không tìm thấy video đầu vào: {video_path}")

    if args.backend == "mediapipe":
        fps, frames = _extract_mediapipe_frames(video_path, args.fps)
    else:
        fps, frames = _extract_gvhmr_frames(video_path, args.fps, args.gvhmr_result)

    with tempfile.TemporaryDirectory() as tmp_str:
        wav_path: Optional[Path] = Path(args.audio) if args.audio else None
        if wav_path is None and video_path.exists():
            wav_path = _maybe_extract_wav_from_video(video_path, Path(tmp_str))
        if wav_path is not None and wav_path.exists():
            _apply_wav_lipsync(frames, wav_path, fps=fps)

    smoothed = smooth_motion_frames(frames, fps=fps)
    smoothed = sanitize_motion_frames(
        smoothed,
        drop_fingers=not args.keep_fingers,
        enforce_limits=not args.no_joint_limits,
    )
    payload: Dict[str, Any] = {
        "schema_version": "1.0",
        "backend": args.backend,
        "source_video": str(video_path),
        "fps": fps,
        "frames": smoothed,
    }
    validate_motion_payload(payload)

    out_motion = Path(args.out_motion)
    out_motion.parent.mkdir(parents=True, exist_ok=True)
    out_motion.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"[mocap] Wrote {len(smoothed)} frames @ {fps:.2f} fps -> {out_motion}")

    if args.out_bvh:
        bvh_path = write_bvh(payload, args.out_bvh)
        print(f"[mocap] Wrote BVH -> {bvh_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
