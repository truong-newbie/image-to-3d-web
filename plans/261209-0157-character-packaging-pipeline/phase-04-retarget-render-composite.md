---
phase: 4
title: "Phase 4: Retargeting, EEVEE Render & Video Compositing"
status: in_progress
priority: P1
effort: "4h"
dependencies: [1, 2, 3]
---

# Phase 4: Retargeting, EEVEE Render & Video Compositing

## Overview

Hoàn thiện khâu cuối của pipeline R&D: `scripts/retarget_and_render.py` nạp `.vrm`/`.glb` đã đóng gói + `motion.json`, áp keyframe toàn thân/ngón tay/shapekey mặt trong Blender headless, render nhanh bằng Blender EEVEE nền trong suốt (RGBA + Depth pass), ghép vào video nền bằng `FFmpeg`, kèm notebook Colab chạy end-to-end và workflow mẫu ComfyUI relighting.

## Requirements

- [ ] `character_pipeline/scripts/retarget_and_render.py`:
  - Nạp nhân vật `.vrm` hoặc `.glb`, chọn bộ đồ hiển thị (`--active-outfit`), gán keyframe từ `motion.json` vào các xương VRM (xử lý căn rest-pose delta tránh lật trục vai/cổ tay) và gán keyframe cho các `ShapeKeys` mặt (`blink`, `aa`, `jawOpen`).
  - Thiết lập cảnh render chuẩn **Blender EEVEE** với `film_transparent = True`, xuất chuỗi ảnh PNG RGBA (và tùy chọn pass `Depth` để phục vụ relight trên ComfyUI).
  - Gọi `ffmpeg` ghép chuỗi PNG RGBA (cộng âm thanh gốc nếu có) đè lên `--bg background.mp4` với scale/vị trí tùy chỉnh (`--scale`, `--offset-x`, `--offset-y`) ra file `final.mp4`.
- [ ] `character_pipeline/comfy_workflows/README.md` + `relight_composite_template.json`: tài liệu hướng dẫn đưa chuỗi RGBA + Depth từ Blender vào ComfyUI (`IC-Light` / Depth ControlNet) nếu muốn hòa màu ánh sáng nâng cao.
- [ ] `character_pipeline/colab_pipeline.ipynb` + `character_pipeline/README.md`: notebook & hướng dẫn chạy đầy đủ PoC từ đầu tới cuối trên GPU Colab (Cell 1 cài Blender + addon + mocap deps → Cell 2 dựng base + package 2 bộ đồ → Cell 3 trích xuất mocap từ video 5–10s → Cell 4 render EEVEE + ghép FFmpeg ra `.mp4`).
- [x] Kiểm thử toàn bộ unit test `tests/test_character_pipeline.py` và chạy `py_compile` trên toàn bộ script Python.

## Implementation Steps

1. Viết `character_pipeline/scripts/retarget_and_render.py` (retarget keyframe + render EEVEE RGBA/Depth + FFmpeg composite).
2. Tạo `character_pipeline/comfy_workflows/relight_composite_template.json` và `character_pipeline/README.md`.
3. Tạo `character_pipeline/colab_pipeline.ipynb` ghép đủ 4 bước PoC để chạy thực tế trên Colab GPU 12–24 GB VRAM.
4. Chạy `python -m unittest tests/test_character_pipeline.py`, `python -m py_compile` và xác nhận JSON hợp lệ cho `colab_pipeline.ipynb`.

## Files to Create / Modify

- Create: `character_pipeline/scripts/retarget_and_render.py`
- Create: `character_pipeline/comfy_workflows/relight_composite_template.json`
- Create: `character_pipeline/colab_pipeline.ipynb`
- Create: `character_pipeline/README.md`

## Todo

- [ ] Chạy thử `retarget_and_render.py` trên Blender 4.2 + FFmpeg (render EEVEE RGBA/Depth + composite MP4; `render_utils.py` & `py_compile` đã xong & pass unittest)
- [x] Tạo `comfy_workflows/relight_composite_template.json` và `character_pipeline/README.md`
- [x] Tạo `colab_pipeline.ipynb` và chạy full verification (`unittest`, `py_compile`, JSON check pass)

## Success Criteria

- Toàn bộ `unittest` và `py_compile` pass không lỗi.
- Chạy `colab_pipeline.ipynb` từ Cell 1 đến Cell 4 trên GPU Colab tạo ra được `char.vrm`, `char.glb` (đổi được 2 đồ `ao_dai` và `vest`) và video ghép `final.mp4` hoàn chỉnh không gọi API ngoài.
