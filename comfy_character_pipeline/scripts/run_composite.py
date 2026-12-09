"""Stage 3 CLI: BiRefNet (MIT) video matting + FFmpeg background compositing with audio."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import List, Optional

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from comfy_character_pipeline.composite_utils import (
    VALID_MATTE_BACKENDS,
    build_chromakey_composite_command,
    build_composite_manifest,
    build_rgba_composite_command,
)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run Stage 3 BiRefNet/chromakey background matting and FFmpeg video composite."
    )
    parser.add_argument("--fg-video", required=True, help="Animated character video from Stage 2.")
    parser.add_argument("--bg-video", required=True, help="Target real background video (.mp4).")
    parser.add_argument("--out-video", required=True, help="Final composited .mp4 output path.")
    parser.add_argument("--audio", default=None, help="Optional audio source (e.g. actor.mp4).")
    parser.add_argument(
        "--matte-backend",
        choices=VALID_MATTE_BACKENDS,
        default="birefnet",
        help="Matting backend: `birefnet` (MIT, crisp hair/cloth edges) or `chromakey`.",
    )
    parser.add_argument("--chroma-color", default="0x1e293b")
    parser.add_argument("--scale-height", type=int, default=None)
    parser.add_argument("--x-expr", default="(W-w)/2")
    parser.add_argument("--y-expr", default="H-h")
    parser.add_argument("--manifest-out", default=None)
    return parser


def _probe_video_meta(video_path: Path) -> tuple[float, Optional[int]]:
    ffprobe_bin = shutil.which("ffprobe")
    if not ffprobe_bin:
        return 24.0, None
    proc = subprocess.run(
        [
            ffprobe_bin,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=avg_frame_rate,r_frame_rate,height",
            "-of",
            "json",
            str(video_path),
        ],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        return 24.0, None
    try:
        stream = json.loads(proc.stdout)["streams"][0]
        height = int(stream.get("height")) if stream.get("height") else None
        avg_rate = str(stream.get("avg_frame_rate") or "")
        rate_str = avg_rate if avg_rate and avg_rate != "0/0" else str(stream.get("r_frame_rate", "24/1"))
        if "/" in rate_str:
            num, den = rate_str.split("/", 1)
            fps = float(num) / max(1.0, float(den))
        else:
            fps = float(rate_str)
        return fps, height
    except Exception:
        return 24.0, None


def _matte_frames_with_birefnet(fg_video: Path, rgba_dir: Path) -> None:
    try:
        import cv2  # type: ignore
        import numpy as np  # type: ignore
        import torch  # type: ignore
        from PIL import Image  # type: ignore
        from torchvision import transforms  # type: ignore
        from transformers import AutoModelForImageSegmentation  # type: ignore
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "Thiếu `torch`/`transformers`/`cv2` cho BiRefNet. "
            "Hãy chạy `setup_comfy_colab.sh` hoặc dùng `--matte-backend chromakey`."
        ) from exc

    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = AutoModelForImageSegmentation.from_pretrained(
        "ZhengPeng7/BiRefNet",
        trust_remote_code=True,
    ).to(device)
    model.eval()

    transform = transforms.Compose(
        [
            transforms.Resize((1024, 1024)),
            transforms.ToTensor(),
            transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
        ]
    )

    cap = cv2.VideoCapture(str(fg_video))
    if not cap.isOpened():
        raise RuntimeError(f"Không mở được fg-video: {fg_video}")

    rgba_dir.mkdir(parents=True, exist_ok=True)
    idx = 1
    try:
        with torch.no_grad():
            while True:
                ok, bgr = cap.read()
                if not ok:
                    break
                rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
                pil_img = Image.fromarray(rgb)
                inp = transform(pil_img).unsqueeze(0).to(device)
                if device == "cuda":
                    with torch.amp.autocast("cuda", dtype=torch.float16):
                        preds = model(inp)[-1].sigmoid().cpu()[0, 0].float().numpy()
                else:
                    preds = model(inp)[-1].sigmoid().cpu()[0, 0].float().numpy()
                mask = cv2.resize(preds, (rgb.shape[1], rgb.shape[0]), interpolation=cv2.INTER_LINEAR)
                alpha = (np.clip(mask, 0.0, 1.0) * 255.0).astype(np.uint8)
                rgba = np.dstack([rgb, alpha])
                Image.fromarray(rgba, mode="RGBA").save(rgba_dir / f"{idx:05d}.png")
                idx += 1
    finally:
        cap.release()
        del model
        if device == "cuda":
            torch.cuda.empty_cache()

    if idx == 1:
        raise RuntimeError(f"Video không có frame nào: {fg_video}")


def main(argv: List[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    fg_path = Path(args.fg_video)
    bg_path = Path(args.bg_video)
    out_path = Path(args.out_video)

    if not fg_path.exists():
        raise FileNotFoundError(f"Không tìm thấy fg-video: {fg_path}")
    if not bg_path.exists():
        raise FileNotFoundError(f"Không tìm thấy bg-video: {bg_path}")
    if args.audio and not Path(args.audio).exists():
        raise FileNotFoundError(f"Không tìm thấy audio source: {args.audio}")

    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("Thiếu `ffmpeg` để ghép video cuối.")

    fps, bg_height = _probe_video_meta(fg_path)
    if args.scale_height is None:
        _, bg_height = _probe_video_meta(bg_path)
    target_height = args.scale_height or bg_height
    out_path.parent.mkdir(parents=True, exist_ok=True)

    if args.matte_backend == "birefnet":
        with tempfile.TemporaryDirectory() as tmp_str:
            rgba_dir = Path(tmp_str) / "fg_rgba"
            _matte_frames_with_birefnet(fg_path, rgba_dir)
            cmd = build_rgba_composite_command(
                bg_video=bg_path,
                fg_frames_dir=rgba_dir,
                out_video=out_path,
                fps=fps,
                audio_source=args.audio,
                scale_height=target_height,
                x_expr=args.x_expr,
                y_expr=args.y_expr,
                ffmpeg_bin=ffmpeg_bin,
            )
            subprocess.run(cmd, check=True)
    else:
        cmd = build_chromakey_composite_command(
            fg_video=fg_path,
            bg_video=bg_path,
            out_video=out_path,
            chroma_color=args.chroma_color,
            audio_source=args.audio,
            scale_height=target_height,
            x_expr=args.x_expr,
            y_expr=args.y_expr,
            ffmpeg_bin=ffmpeg_bin,
        )
        subprocess.run(cmd, check=True)

    manifest = build_composite_manifest(
        fg_video=str(fg_path),
        bg_video=str(bg_path),
        out_video=str(out_path),
        matte_backend=args.matte_backend,
        audio_source=args.audio,
    )
    manifest_path = Path(args.manifest_out) if args.manifest_out else out_path.with_suffix(".manifest.json")
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[composite] Wrote final video -> {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
