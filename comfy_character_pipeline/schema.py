"""Schema definitions, 24GB VRAM limits, and open-source commercial license guardrails."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any, Dict

COMMERCIAL_MODEL_REGISTRY: Dict[str, Dict[str, str]] = {
    "fashn-vton-1.5": {
        "license": "Apache-2.0",
        "repo": "fashn-AI/fashn-vton-1.5",
        "stage": "tryon",
    },
    "wan2_2-animate-14b-fp8": {
        "license": "Apache-2.0",
        "repo": "Kijai/WanVideo_comfy_fp8_scaled",
        "filename": "Wan2_2-Animate-14B_fp8_e4m3fn_scaled_KJ.safetensors",
        "stage": "animate",
    },
    "wan2_2-animate-14b-fp8-e5m2": {
        "license": "Apache-2.0",
        "repo": "Kijai/WanVideo_comfy_fp8_scaled",
        "filename": "Wan2_2-Animate-14B_fp8_e5m2_scaled_KJ.safetensors",
        "stage": "animate",
    },
    "dwpose": {
        "license": "Apache-2.0",
        "repo": "Fannovel16/comfyui_controlnet_aux",
        "stage": "pose",
    },
    "birefnet": {
        "license": "MIT",
        "repo": "ZhengPeng7/BiRefNet",
        "stage": "matte",
    },
}

NON_COMMERCIAL_MARKERS: tuple[str, ...] = (
    "catvton",
    "idm-vton",
    "idmvton",
    "fitdit",
    "smpl",
    "smplx",
    "smpl-x",
)

VALID_TRYON_CATEGORIES: tuple[str, ...] = ("tops", "bottoms", "one-pieces")
VALID_PRECISIONS: tuple[str, ...] = ("fp8_e4m3fn", "fp8_e5m2")


def validate_model_license(
    model_id: str,
    *,
    expected_stage: str | None = None,
    allow_noncommercial: bool = False,
) -> None:
    """Blocks non-commercial models by default unless `--allow-noncommercial` is explicitly set."""
    clean = (model_id or "").strip().lower()
    if not clean:
        raise ValueError("Model ID không được để trống.")
    if any(marker in clean for marker in NON_COMMERCIAL_MARKERS):
        if not allow_noncommercial:
            raise ValueError(
                f"Model '{model_id}' thuộc nhóm phi thương mại (CC BY-NC-SA / SMPL). "
                "Hãy dùng model Apache-2.0 (`fashn-vton-1.5`, `wan2_2-animate-14b-fp8`) "
                "hoặc truyền `--allow-noncommercial` nếu chỉ chạy R&D nội bộ."
            )
        return
    if clean not in COMMERCIAL_MODEL_REGISTRY:
        if allow_noncommercial:
            return
        raise ValueError(
            f"Model '{model_id}' chưa được đăng ký trong COMMERCIAL_MODEL_REGISTRY: "
            f"{sorted(COMMERCIAL_MODEL_REGISTRY)}"
        )
    if expected_stage and COMMERCIAL_MODEL_REGISTRY[clean]["stage"] != expected_stage:
        raise ValueError(
            f"Model '{model_id}' thuộc stage '{COMMERCIAL_MODEL_REGISTRY[clean]['stage']}', "
            f"không hợp lệ cho stage '{expected_stage}'."
        )


@dataclass(frozen=True)
class OutfitTryOnSpec:
    """Validated specification for Stage 1 virtual try-on garment."""

    name: str
    garment_image: str
    category: str = "tops"
    model_id: str = "fashn-vton-1.5"
    allow_noncommercial: bool = False

    def __post_init__(self) -> None:
        if not (self.name or "").strip():
            raise ValueError("Tên trang phục không được để trống.")
        if "/" in self.name or "\\" in self.name or ".." in self.name:
            raise ValueError(f"Tên trang phục không được chứa ký tự đường dẫn: {self.name!r}")
        if not (self.garment_image or "").strip():
            raise ValueError(f"Đường dẫn ảnh trang phục '{self.name}' không được để trống.")
        if self.category not in VALID_TRYON_CATEGORIES:
            raise ValueError(
                f"Category '{self.category}' không hợp lệ; phải thuộc {VALID_TRYON_CATEGORIES}."
            )
        validate_model_license(
            self.model_id,
            expected_stage="tryon",
            allow_noncommercial=self.allow_noncommercial,
        )

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class AnimateJobConfig:
    """Validated Stage 2 Wan2.2-Animate configuration bounded for 24GB VRAM."""

    width: int = 720
    height: int = 1280
    fps: float = 24.0
    chunk_frames: int = 81
    overlap_frames: int = 8
    steps: int = 20
    cfg: float = 4.5
    precision: str = "fp8_e4m3fn"
    seed: int = 42
    model_id: str = "wan2_2-animate-14b-fp8"
    enable_offload: bool = True
    allow_noncommercial: bool = False

    def __post_init__(self) -> None:
        validate_animate_config(self)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def validate_animate_config(cfg: AnimateJobConfig) -> None:
    """Validates resolution multiples, frame chunk bounds, and licensing."""
    for label, val in (("width", cfg.width), ("height", cfg.height)):
        if isinstance(val, bool) or not isinstance(val, int) or val < 256 or val > 1280:
            raise ValueError(f"{label} phải là số nguyên trong khoảng [256, 1280] (nhận {val!r}).")
        if val % 16 != 0:
            raise ValueError(f"{label}={val} phải chia hết cho 16 để tương thích Wan2.2 VAE.")

    if isinstance(cfg.fps, bool) or not isinstance(cfg.fps, (int, float)) or not math.isfinite(cfg.fps) or cfg.fps <= 0 or cfg.fps > 60:
        raise ValueError(f"FPS không hợp lệ: {cfg.fps!r}")

    if isinstance(cfg.chunk_frames, bool) or not isinstance(cfg.chunk_frames, int) or not (17 <= cfg.chunk_frames <= 81):
        raise ValueError(
            f"chunk_frames={cfg.chunk_frames} vượt giới hạn an toàn 24GB VRAM [17..81]."
        )

    if isinstance(cfg.overlap_frames, bool) or not isinstance(cfg.overlap_frames, int) or not (0 <= cfg.overlap_frames < cfg.chunk_frames):
        raise ValueError(
            f"overlap_frames={cfg.overlap_frames} phải nằm trong [0, chunk_frames-1]."
        )

    if cfg.precision not in VALID_PRECISIONS:
        raise ValueError(f"precision '{cfg.precision}' phải thuộc {VALID_PRECISIONS}.")

    if isinstance(cfg.steps, bool) or not isinstance(cfg.steps, int) or cfg.steps <= 0:
        raise ValueError(f"steps phải là số nguyên dương (nhận {cfg.steps!r}).")

    if isinstance(cfg.seed, bool) or not isinstance(cfg.seed, int):
        raise ValueError(f"seed phải là số nguyên (nhận {cfg.seed!r}).")

    if not cfg.enable_offload:
        raise ValueError(
            "Wan2.2-Animate-14B (FP8) bắt buộc bật `enable_offload=True` để chạy ổn định trên 24GB VRAM."
        )

    if cfg.width * cfg.height * cfg.chunk_frames > 85_000_000:
        raise ValueError(
            f"Tải {cfg.width}x{cfg.height}x{cfg.chunk_frames} vượt ngưỡng an toàn 24GB VRAM (85M pixel-frames)."
        )

    if isinstance(cfg.cfg, bool) or not isinstance(cfg.cfg, (int, float)) or not math.isfinite(cfg.cfg) or cfg.cfg <= 0:
        raise ValueError(f"CFG không hợp lệ: {cfg.cfg!r}")

    validate_model_license(
        cfg.model_id,
        expected_stage="animate",
        allow_noncommercial=cfg.allow_noncommercial,
    )
