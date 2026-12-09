"""Stage 2 CLI: Execute Wan2.2-Animate-14B (FP8) + DWPose through ComfyUI HTTP API.

Supports `--dump-prompt <path>` for offline verification without a running ComfyUI server.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from comfy_character_pipeline.schema import AnimateJobConfig
from comfy_character_pipeline.workflow_builder import build_chunked_animate_prompts


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run Stage 2 ComfyUI Wan2.2-Animate-14B FP8 + DWPose with 24GB chunking."
    )
    parser.add_argument("--reference", required=True, help="Try-on character image (e.g. char_ao_dai.png).")
    parser.add_argument("--driving", required=True, help="Real human driving video (e.g. actor.mp4).")
    parser.add_argument("--out-video", required=True, help="Final stitched animated .mp4 output path.")
    parser.add_argument("--comfy-url", default="http://127.0.0.1:8188", help="ComfyUI server base URL.")
    parser.add_argument("--comfy-input-dir", default=None, help="Optional ComfyUI/input folder path.")
    parser.add_argument("--comfy-output-dir", default=None, help="Optional ComfyUI/output folder path.")
    parser.add_argument("--total-frames", type=int, default=None, help="Override frame count (else ffprobe).")
    parser.add_argument("--width", type=int, default=720)
    parser.add_argument("--height", type=int, default=1280)
    parser.add_argument("--fps", type=float, default=24.0)
    parser.add_argument("--chunk-frames", type=int, default=81)
    parser.add_argument("--overlap-frames", type=int, default=8)
    parser.add_argument("--steps", type=int, default=20)
    parser.add_argument("--cfg", type=float, default=4.5)
    parser.add_argument("--precision", default="fp8_e4m3fn", choices=("fp8_e4m3fn", "fp8_e5m2"))
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--no-offload", action="store_true")
    parser.add_argument("--allow-noncommercial", action="store_true")
    parser.add_argument(
        "--dump-prompt",
        default=None,
        help="Offline mode: write planned chunked ComfyUI API prompts JSON and exit without server.",
    )
    return parser


def _probe_video_frames(video_path: Path) -> int:
    ffprobe_bin = shutil.which("ffprobe")
    if ffprobe_bin:
        proc = subprocess.run(
            [
                ffprobe_bin,
                "-v",
                "error",
                "-count_frames",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=nb_read_frames",
                "-of",
                "csv=p=0",
                str(video_path),
            ],
            capture_output=True,
            text=True,
        )
        out = proc.stdout.strip()
        if proc.returncode == 0 and out.isdigit() and int(out) > 0:
            return int(out)

    try:
        import cv2  # type: ignore

        cap = cv2.VideoCapture(str(video_path))
        if cap.isOpened():
            count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            cap.release()
            if count > 0:
                return count
    except Exception:
        pass

    print(
        f"[animate] Warning: không đếm được số frame của {video_path} (thiếu ffprobe/cv2); dùng mặc định 81 frames.",
        file=sys.stderr,
    )
    return 81


def _submit_comfy_prompt(comfy_url: str, prompt: Dict[str, Any]) -> str:
    payload = json.dumps({"prompt": prompt}).encode("utf-8")
    req = urllib.request.Request(
        f"{comfy_url.rstrip('/')}/prompt",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.load(resp)
    prompt_id = data.get("prompt_id")
    if not prompt_id:
        raise RuntimeError(f"ComfyUI không trả về prompt_id: {data}")
    return str(prompt_id)


def _poll_comfy_history(comfy_url: str, prompt_id: str, timeout_s: float = 1800.0) -> Dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    hist_url = f"{comfy_url.rstrip('/')}/history/{urllib.parse.quote(prompt_id)}"
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(hist_url, timeout=15) as resp:
                history = json.load(resp)
            if prompt_id in history:
                entry = history[prompt_id]
                if entry.get("status", {}).get("status_str") == "error":
                    raise RuntimeError(f"ComfyUI job lỗi: {entry.get('status')}")
                if entry.get("outputs"):
                    return entry
        except urllib.error.URLError:
            pass
        time.sleep(2.0)
    raise TimeoutError(f"ComfyUI prompt {prompt_id} quá thời gian chờ {timeout_s}s.")


def _extract_output_video_relpath(history_entry: Dict[str, Any]) -> Optional[Path]:
    for node_out in history_entry.get("outputs", {}).values():
        for key in ("gifs", "videos"):
            items = node_out.get(key) or []
            for item in items:
                if item.get("filename"):
                    subfolder = str(item.get("subfolder") or "").strip("/\\")
                    return Path(subfolder) / str(item["filename"]) if subfolder else Path(str(item["filename"]))
    return None


def _stitch_chunks_ffmpeg(chunk_videos: List[Path], trim_leadings: List[int], out_video: Path) -> None:
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("Thiếu `ffmpeg` để nối các chunk video.")
    out_video.parent.mkdir(parents=True, exist_ok=True)
    if len(chunk_videos) == 1 and trim_leadings[0] == 0:
        shutil.copy2(chunk_videos[0], out_video)
        return

    # Uniformly trim and re-encode via FFmpeg concat filter so chunk timebases always match.
    cmd: List[str] = [ffmpeg_bin, "-y"]
    for vid in chunk_videos:
        cmd.extend(["-i", str(vid)])

    filter_parts: List[str] = []
    concat_inputs: List[str] = []
    for idx, trim in enumerate(trim_leadings):
        if trim > 0:
            filter_parts.append(f"[{idx}:v]trim=start_frame={int(trim)},setpts=PTS-STARTPTS[v{idx}]")
        else:
            filter_parts.append(f"[{idx}:v]setpts=PTS-STARTPTS[v{idx}]")
        concat_inputs.append(f"[v{idx}]")

    filter_complex = ";".join(filter_parts) + f";{''.join(concat_inputs)}concat=n={len(chunk_videos)}:v=1:a=0[vout]"
    cmd.extend(
        [
            "-filter_complex",
            filter_complex,
            "-map",
            "[vout]",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(out_video),
        ]
    )
    subprocess.run(cmd, check=True)


def main(argv: List[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    cfg = AnimateJobConfig(
        width=args.width,
        height=args.height,
        fps=args.fps,
        chunk_frames=args.chunk_frames,
        overlap_frames=args.overlap_frames,
        steps=args.steps,
        cfg=args.cfg,
        precision=args.precision,
        seed=args.seed,
        enable_offload=not args.no_offload,
        allow_noncommercial=args.allow_noncommercial,
    )

    ref_path = Path(args.reference)
    drv_path = Path(args.driving)
    total_frames = args.total_frames or (_probe_video_frames(drv_path) if drv_path.exists() else 81)

    prompts = build_chunked_animate_prompts(
        cfg,
        reference_image=ref_path.name if args.comfy_input_dir else str(ref_path),
        driving_video=drv_path.name if args.comfy_input_dir else str(drv_path),
        total_frames=total_frames,
        prefix_base=Path(args.out_video).stem,
    )

    if args.dump_prompt:
        dump_path = Path(args.dump_prompt)
        dump_path.parent.mkdir(parents=True, exist_ok=True)
        dump_path.write_text(json.dumps(prompts, indent=2), encoding="utf-8")
        print(f"[animate] Dumped {len(prompts)} chunk prompt(s) -> {dump_path}")
        return 0

    if not ref_path.exists():
        raise FileNotFoundError(f"Không tìm thấy reference image: {ref_path}")
    if not drv_path.exists():
        raise FileNotFoundError(f"Không tìm thấy driving video: {drv_path}")

    if args.comfy_input_dir:
        in_dir = Path(args.comfy_input_dir)
        in_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ref_path, in_dir / ref_path.name)
        shutil.copy2(drv_path, in_dir / drv_path.name)

    chunk_files: List[Path] = []
    trim_leadings: List[int] = []
    default_comfy_out = Path(os.environ.get("COMFY_DIR", "/content/ComfyUI")) / "output"
    comfy_out_dir = Path(args.comfy_output_dir) if args.comfy_output_dir else default_comfy_out

    for entry in prompts:
        prompt_id = _submit_comfy_prompt(args.comfy_url, entry["prompt"])
        print(f"[animate] Submitted chunk {entry['chunk']['index']} -> prompt_id={prompt_id}")
        history = _poll_comfy_history(args.comfy_url, prompt_id)
        rel_out = _extract_output_video_relpath(history)
        if not rel_out:
            raise RuntimeError(f"ComfyUI không trả file video đầu ra cho chunk {prompt_id}.")
        chunk_files.append(comfy_out_dir / rel_out)
        trim_leadings.append(int(entry["chunk"]["trim_leading"]))

    _stitch_chunks_ffmpeg(chunk_files, trim_leadings, Path(args.out_video))
    print(f"[animate] Wrote stitched animation -> {args.out_video}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
