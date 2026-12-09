"""Pure-Python FFmpeg command builders for BiRefNet RGBA and chromakey video compositing."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

VALID_MATTE_BACKENDS = ("birefnet", "chromakey")


def build_rgba_composite_command(
    *,
    bg_video: str | Path,
    fg_frames_dir: str | Path,
    out_video: str | Path,
    fps: float = 24.0,
    audio_source: Optional[str | Path] = None,
    scale_height: Optional[int] = None,
    x_expr: str = "(W-w)/2",
    y_expr: str = "H-h",
    ffmpeg_bin: str = "ffmpeg",
) -> List[str]:
    """Builds FFmpeg command overlaying RGBA PNG sequence (`%05d.png`) over `bg_video`."""
    fg_pattern = str(Path(fg_frames_dir) / "%05d.png")
    fps_str = f"{float(fps):.3f}".rstrip("0").rstrip(".")

    if scale_height is not None and scale_height > 0:
        filter_complex = (
            f"[1:v]scale=-2:{int(scale_height)}[fg];"
            f"[0:v][fg]overlay=x={x_expr}:y={y_expr}:shortest=1[vout]"
        )
    else:
        filter_complex = f"[0:v][1:v]overlay=x={x_expr}:y={y_expr}:shortest=1[vout]"

    cmd: List[str] = [
        ffmpeg_bin,
        "-y",
        "-i",
        str(bg_video),
        "-framerate",
        fps_str,
        "-i",
        fg_pattern,
    ]
    if audio_source is not None:
        cmd.extend(["-i", str(audio_source)])

    cmd.extend(
        [
            "-filter_complex",
            filter_complex,
            "-map",
            "[vout]",
            "-map",
            "2:a?" if audio_source is not None else "0:a?",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            str(out_video),
        ]
    )
    return cmd


def build_chromakey_composite_command(
    *,
    fg_video: str | Path,
    bg_video: str | Path,
    out_video: str | Path,
    chroma_color: str = "0x1e293b",
    similarity: float = 0.12,
    blend: float = 0.08,
    audio_source: Optional[str | Path] = None,
    scale_height: Optional[int] = None,
    x_expr: str = "(W-w)/2",
    y_expr: str = "H-h",
    ffmpeg_bin: str = "ffmpeg",
) -> List[str]:
    """Builds lightweight FFmpeg colorkey composite command without GPU matting."""
    key_chain = f"[1:v]colorkey={chroma_color}:{similarity}:{blend}[fg_key]"
    if scale_height is not None and scale_height > 0:
        filter_complex = (
            f"{key_chain};[fg_key]scale=-2:{int(scale_height)}[fg];"
            f"[0:v][fg]overlay=x={x_expr}:y={y_expr}:shortest=1[vout]"
        )
    else:
        filter_complex = f"{key_chain};[0:v][fg_key]overlay=x={x_expr}:y={y_expr}:shortest=1[vout]"

    cmd: List[str] = [ffmpeg_bin, "-y", "-i", str(bg_video), "-i", str(fg_video)]
    if audio_source is not None:
        cmd.extend(["-i", str(audio_source)])

    cmd.extend(
        [
            "-filter_complex",
            filter_complex,
            "-map",
            "[vout]",
            "-map",
            "2:a?" if audio_source is not None else "0:a?",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            str(out_video),
        ]
    )
    return cmd


def build_composite_manifest(
    *,
    fg_video: str,
    bg_video: str,
    out_video: str,
    matte_backend: str,
    audio_source: Optional[str] = None,
) -> Dict[str, Any]:
    if matte_backend not in VALID_MATTE_BACKENDS:
        raise ValueError(f"matte_backend '{matte_backend}' phải thuộc {VALID_MATTE_BACKENDS}.")
    return {
        "schema_version": "1.0",
        "stage": "composite",
        "matte_backend": matte_backend,
        "license": "MIT" if matte_backend == "birefnet" else "LGPL/GPL-ffmpeg",
        "fg_video": fg_video,
        "bg_video": bg_video,
        "audio_source": audio_source,
        "out_video": out_video,
    }
