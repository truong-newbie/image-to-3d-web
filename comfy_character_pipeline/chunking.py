"""24GB VRAM frame-window chunking planner and memory safety guardrails."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Dict, List

from comfy_character_pipeline.schema import VALID_PRECISIONS

# Safe empirical upper bound for Wan2.2-Animate-14B FP8 on 24GB L4/4090 with CPU offload:
# 720 * 1280 * 81 = 74,649,600 pixel-frames (~75M). Allow slight headroom up to 85M.
MAX_24GB_PIXEL_FRAMES = 85_000_000


@dataclass(frozen=True)
class ChunkWindow:
    """Single video processing chunk with overlap metadata for seamless stitching."""

    index: int
    start_frame: int
    frame_load_cap: int
    trim_leading: int

    @property
    def end_frame(self) -> int:
        return self.start_frame + self.frame_load_cap

    def to_dict(self) -> Dict[str, Any]:
        return {**asdict(self), "end_frame": self.end_frame}


def estimate_24gb_vram_safe(
    *,
    width: int,
    height: int,
    chunk_frames: int,
    precision: str = "fp8_e4m3fn",
    enable_offload: bool = True,
) -> None:
    """Rejects settings likely to OOM on a 24GB VRAM GPU."""
    if precision not in VALID_PRECISIONS:
        raise ValueError(f"Precision không hợp lệ: {precision!r}")
    if not enable_offload:
        raise ValueError(
            "Wan2.2-Animate-14B (FP8) bắt buộc bật `enable_offload=True` để chạy ổn định trên 24GB VRAM."
        )
    pixel_frames = int(width) * int(height) * int(chunk_frames)
    if pixel_frames > MAX_24GB_PIXEL_FRAMES:
        raise ValueError(
            f"Tải {width}x{height}x{chunk_frames} = {pixel_frames:,} pixel-frames vượt ngưỡng "
            f"an toàn 24GB VRAM ({MAX_24GB_PIXEL_FRAMES:,}). Hãy giảm chunk_frames hoặc độ phân giải."
        )


def plan_frame_chunks(
    total_frames: int,
    *,
    chunk_frames: int = 81,
    overlap_frames: int = 8,
) -> List[ChunkWindow]:
    """Splits a driving video of `total_frames` into overlapping windows <= 81 frames."""
    if isinstance(total_frames, bool) or not isinstance(total_frames, int) or total_frames <= 0:
        raise ValueError(f"total_frames phải là số nguyên dương (nhận {total_frames!r}).")
    if chunk_frames < 17 or chunk_frames > 81:
        raise ValueError(f"chunk_frames={chunk_frames} phải nằm trong [17, 81].")
    if overlap_frames < 0 or overlap_frames >= chunk_frames:
        raise ValueError(f"overlap_frames={overlap_frames} phải nằm trong [0, {chunk_frames - 1}].")

    if total_frames <= chunk_frames:
        return [ChunkWindow(index=0, start_frame=0, frame_load_cap=total_frames, trim_leading=0)]

    windows: List[ChunkWindow] = []
    stride = chunk_frames - overlap_frames
    start = 0
    idx = 0
    while start < total_frames:
        cap = min(chunk_frames, total_frames - start)
        # Ensure final short tail still has enough context by shifting start backward if needed
        if cap < 17 and start > 0:
            shift = 17 - cap
            adjusted_start = max(0, start - shift)
            trim = (windows[-1].end_frame) - adjusted_start if windows else 0
            windows.append(
                ChunkWindow(
                    index=idx,
                    start_frame=adjusted_start,
                    frame_load_cap=total_frames - adjusted_start,
                    trim_leading=max(0, trim),
                )
            )
            break

        trim = 0 if idx == 0 else overlap_frames
        windows.append(
            ChunkWindow(
                index=idx,
                start_frame=start,
                frame_load_cap=cap,
                trim_leading=trim,
            )
        )
        if start + cap >= total_frames:
            break
        start += stride
        idx += 1

    return windows
