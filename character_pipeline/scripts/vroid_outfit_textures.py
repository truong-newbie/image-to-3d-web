"""Generate UV-matched Museum Vest and Ao Dai texture presets from VRoid cloth UV maps."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Literal, Tuple

import numpy as np

OutfitStyle = Literal["vest", "aodai"]
GarmentPart = Literal["top", "bottom"]


def recolor_garment_rgba(
    rgba: np.ndarray,
    part: GarmentPart,
    style: OutfitStyle,
    gender: str = "female",
) -> np.ndarray:
    """Transform a VRoid RGBA cloth texture into `vest` or `aodai` while preserving folds and alpha."""
    if rgba.ndim != 3 or rgba.shape[2] != 4:
        raise ValueError("Expected HxWx4 RGBA numpy array.")

    out = rgba.astype(np.float32).copy()
    h, w, _ = out.shape
    lum = (0.299 * out[:, :, 0] + 0.587 * out[:, :, 1] + 0.114 * out[:, :, 2]) / 255.0
    # Boost fold contrast cleanly without crushing dark fabrics into solid black.
    shade = np.clip(0.45 + 0.60 * lum, 0.35, 1.12)
    alpha = rgba[:, :, 3]

    yy, xx = np.mgrid[0:h, 0:w]
    u = xx / max(1.0, float(w - 1))
    v = yy / max(1.0, float(h - 1))

    if part == "bottom":
        base_rgb = (36.0, 40.0, 50.0) if style == "vest" else (240.0, 237.0, 228.0)
        for ch, val in enumerate(base_rgb):
            out[:, :, ch] = np.clip(val * shade, 0.0, 255.0)
    else:
        if style == "vest":
            # Museum Navy jacket with crisp white shirt V-placket & gold badge.
            r = 24.0 * shade
            g = 52.0 * shade
            b = 96.0 * shade

            v_top, v_bot = (0.44, 0.78) if gender == "female" else (0.22, 0.54)
            shirt_progress = np.clip((v - v_top) / max(1e-5, v_bot - v_top), 0.0, 1.0)
            placket_half_w = 0.068 * (1.0 - 0.78 * shirt_progress)
            shirt_mask = (v >= v_top) & (v <= v_bot) & (np.abs(u - 0.5) <= placket_half_w)
            tie_mask = (v >= v_top + 0.03) & (v <= v_bot - 0.02) & (np.abs(u - 0.5) <= 0.011)
            badge_mask = ((u - 0.555) ** 2 + (v - (v_top + 0.11)) ** 2) <= (0.011**2)

            r = np.where(shirt_mask, 238.0 * shade, r)
            g = np.where(shirt_mask, 241.0 * shade, g)
            b = np.where(shirt_mask, 246.0 * shade, b)

            r = np.where(tie_mask, 150.0 * shade, r)
            g = np.where(tie_mask, 32.0 * shade, g)
            b = np.where(tie_mask, 48.0 * shade, b)

            r = np.where(badge_mask, 225.0, r)
            g = np.where(badge_mask, 185.0, g)
            b = np.where(badge_mask, 78.0, b)
        else:
            # Crimson Vietnamese silk uniform with crisp gold star-diamond chest emblem & gold cuff stripe.
            r = 172.0 * shade
            g = 24.0 * shade
            b = 42.0 * shade

            cu, cv = (0.57, 0.65) if gender == "female" else (0.545, 0.36)
            du = (u - cu) / 0.022
            dv = (v - cv) / 0.022
            emblem = (np.abs(du) + np.abs(dv) <= 1.0) & (np.abs(du) * np.abs(dv) <= 0.22)
            cuff_v = (0.41, 0.425) if gender == "female" else (0.205, 0.218)
            cuff = (v >= cuff_v[0]) & (v <= cuff_v[1]) & ((u <= 0.30) | (u >= 0.70))
            accent = emblem | cuff
            r = np.where(accent, 228.0 * shade, r)
            g = np.where(accent, 186.0 * shade, g)
            b = np.where(accent, 82.0 * shade, b)

        out[:, :, 0] = np.clip(r, 0.0, 255.0)
        out[:, :, 1] = np.clip(g, 0.0, 255.0)
        out[:, :, 2] = np.clip(b, 0.0, 255.0)

    out[:, :, 3] = alpha.astype(np.float32)
    return out.astype(np.uint8)


def generate_outfit_presets(
    top_png: Path,
    bottom_png: Path,
    out_dir: Path,
    gender: str = "female",
    size: Tuple[int, int] = (1024, 1024),
) -> list[Path]:
    """Write `<gender>_{vest,aodai}_{top,bottom}.png` files using Pillow."""
    from PIL import Image  # type: ignore

    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for part, src_path in (("top", top_png), ("bottom", bottom_png)):
        img = Image.open(src_path).convert("RGBA").resize(size, Image.Resampling.LANCZOS)
        arr = np.asarray(img)
        for style in ("vest", "aodai"):
            recolored = recolor_garment_rgba(arr, part=part, style=style, gender=gender)  # type: ignore[arg-type]
            dst = out_dir / f"{gender}_{style}_{part}.png"
            Image.fromarray(recolored, mode="RGBA").save(dst)
            written.append(dst)
    return written


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate UV-matched Vest and Ao Dai presets from VRoid PNGs.")
    parser.add_argument("--top", required=True)
    parser.add_argument("--bottom", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--gender", default="female", choices=("female", "male"))
    args = parser.parse_args()
    paths = generate_outfit_presets(Path(args.top), Path(args.bottom), Path(args.out_dir), gender=args.gender)
    for p in paths:
        print(f"Wrote {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
