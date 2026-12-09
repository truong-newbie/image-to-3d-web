"""Pure-Python helpers for outfit selection, EEVEE settings, and FFmpeg video compositing."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence


def resolve_outfit_visibility_plan(
    object_names: Sequence[str],
    outfit_mask_map: Dict[str, str],
    active_outfit: Optional[str],
) -> Dict[str, Any]:
    """Determines which `outfit_*` objects and `Mask_*` body modifiers stay visible."""
    outfit_objs = sorted(name for name in object_names if name.startswith("outfit_"))
    available_outfits = [name[len("outfit_") :] for name in outfit_objs]

    if not outfit_objs:
        return {
            "active_outfit": None,
            "visible_objects": [],
            "hidden_objects": [],
            "active_mask_modifier": None,
        }

    chosen = active_outfit or available_outfits[0]
    if chosen not in available_outfits:
        raise ValueError(
            f"Trang phục '{chosen}' không tồn tại trong nhân vật "
            f"(danh sách hợp lệ: {available_outfits})."
        )

    target_obj = f"outfit_{chosen}"
    mask_group = outfit_mask_map.get(chosen)
    return {
        "active_outfit": chosen,
        "visible_objects": [target_obj],
        "hidden_objects": [obj for obj in outfit_objs if obj != target_obj],
        "active_mask_modifier": f"Mask_{mask_group}" if mask_group else None,
    }


def compute_eevee_render_config(
    *,
    width: int = 1080,
    height: int = 1920,
    fps: float = 30.0,
    samples: int = 16,
    render_depth: bool = False,
) -> Dict[str, Any]:
    """Builds deterministic transparent-RGBA EEVEE render parameters."""
    if width <= 0 or height <= 0:
        raise ValueError(f"Kích thước render không hợp lệ: {width}x{height}")
    if fps <= 0 or fps > 120:
        raise ValueError(f"FPS render không hợp lệ: {fps}")
    return {
        "width": int(width),
        "height": int(height),
        "fps": float(fps),
        "samples": max(1, int(samples)),
        "film_transparent": True,
        "color_mode": "RGBA",
        "file_format": "PNG",
        "render_depth": bool(render_depth),
    }


def build_ffmpeg_composite_command(
    *,
    bg_video: str | Path,
    fg_frames_dir: str | Path,
    out_video: str | Path,
    fps: float = 30.0,
    audio_source: Optional[str | Path] = None,
    scale_height: Optional[int] = None,
    x_expr: str = "(W-w)/2",
    y_expr: str = "H-h",
    ffmpeg_bin: str = "ffmpeg",
) -> List[str]:
    """Builds the FFmpeg filter_complex command to composite RGBA character PNGs onto bg_video."""
    fg_pattern = str(Path(fg_frames_dir) / "%05d.png")
    bg_path = str(bg_video)
    out_path = str(out_video)

    if scale_height is not None and scale_height > 0:
        filter_complex = (
            f"[1:v]scale=-1:{int(scale_height)}[fg];"
            f"[0:v][fg]overlay=x={x_expr}:y={y_expr}:shortest=1[vout]"
        )
    else:
        filter_complex = f"[0:v][1:v]overlay=x={x_expr}:y={y_expr}:shortest=1[vout]"

    cmd: List[str] = [
        ffmpeg_bin,
        "-y",
        "-i",
        bg_path,
        "-framerate",
        f"{float(fps):.3f}".rstrip("0").rstrip("."),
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
            out_path,
        ]
    )
    return cmd
