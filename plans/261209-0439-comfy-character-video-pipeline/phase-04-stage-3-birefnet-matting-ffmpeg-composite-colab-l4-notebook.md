---
phase: 4
title: "Phase 4: Stage 3 — BiRefNet Matting, FFmpeg Composite & Colab L4 Notebook"
status: in_progress
priority: P1
effort: "3h"
dependencies: [1, 2, 3]
---

# Phase 4: Stage 3 — BiRefNet Matting, FFmpeg Composite & Colab L4 Notebook

## Overview

Hoàn thiện giai đoạn cuối: tách nền mượt viền tóc/áo bằng **BiRefNet / RMBG-2.0**, ghép lên video nền `bg.mp4` kèm âm thanh gốc từ `actor.mp4` bằng **FFmpeg**, đóng gói Notebook **Colab Pro L4 24GB** chạy trọn bộ 4 cell và viết `comfy_character_pipeline/README.md`.

## Requirements

- [ ] Tạo `comfy_character_pipeline/composite_utils.py` (thuần Python):
  - Dựng lệnh FFmpeg ghép chuỗi khung hình RGBA (hoặc video + alpha matte) đè lên `bg.mp4` theo đúng chiều cao nền, căn giữa hoặc lệch tọa độ (`--offset-x`, `--offset-y`), hòa ánh sáng nhẹ tùy chọn (`eq`/`colorbalance`) và mux âm thanh gốc từ `actor.mp4` (`-shortest`).
- [ ] Tạo `comfy_character_pipeline/scripts/run_composite.py`:
  - Hỗ trợ 2 chế độ tách nền: `--matte-backend birefnet` (dùng `transformers` / `BiRefNet` tạo alpha mask mịn từng frame trên GPU) hoặc `--matte-backend chromakey` (fallback nhẹ khi video nền đơn sắc).
  - Xuất ra `final_<outfit>.mp4` chuẩn H.264 `yuv420p` + AAC audio.
- [ ] Tạo `comfy_character_pipeline/colab_comfy_character.ipynb` (4 cell rõ ràng cho Colab L4 24GB):
  - Cell 1: Clone/pull nhánh `feat` + chạy `setup_comfy_colab.sh` cài ComfyUI, FASHN VTON v1.5, Wan2.2-Animate FP8 & chạy `unittest`.
  - Cell 2: Upload/chuẩn bị `character_ref.png`, `ao_dai.png`, `vest.png` → chạy Stage 1 `run_tryon.py` tạo `char_ao_dai.png` & `char_vest.png` + hiển thị ảnh đối chiếu ngay trên notebook.
  - Cell 3: Bật ComfyUI headless nền (`127.0.0.1:8188`) + chạy Stage 2 `run_animate.py` trên `actor.mp4` cho cả `ao_dai` và `vest`.
  - Cell 4: Chạy Stage 3 `run_composite.py` tách nền BiRefNet + ghép lên `bg.mp4` giữ tiếng → xuất `final_ao_dai.mp4` & `final_vest.mp4` kèm widget phát video ngay trên Colab.
- [ ] Viết `comfy_character_pipeline/README.md` hướng dẫn vận hành, cấu trúc thư mục weights, lưu ý VRAM 24GB và tùy chọn nối thêm `LatentSync`.
- [ ] Chạy kiểm chứng toàn bộ (`python -m unittest tests/test_comfy_character_pipeline.py`, `py_compile`, validate JSON cho workflow & notebook).

## Implementation Steps

1. Viết `comfy_character_pipeline/composite_utils.py` và `comfy_character_pipeline/scripts/run_composite.py`.
2. Tạo `comfy_character_pipeline/colab_comfy_character.ipynb` và `comfy_character_pipeline/README.md`.
3. Mở rộng `tests/test_comfy_character_pipeline.py` test `composite_utils.py`, cấu trúc JSON notebook và chạy toàn bộ test suite + `py_compile`.

## Files to Create / Modify

- Create: `comfy_character_pipeline/composite_utils.py`
- Create: `comfy_character_pipeline/scripts/run_composite.py`
- Create: `comfy_character_pipeline/colab_comfy_character.ipynb`
- Create: `comfy_character_pipeline/README.md`
- Modify: `tests/test_comfy_character_pipeline.py`

## Todo

- [x] Viết `composite_utils.py` và `scripts/run_composite.py` (BiRefNet/chromakey matting + FFmpeg composite + audio)
- [x] Tạo `colab_comfy_character.ipynb` (4 cell Colab L4) và `comfy_character_pipeline/README.md`
- [x] Hoàn thiện unit tests Stage 3 và chạy full verification (`unittest`, `py_compile`, JSON check pass)

## Success Criteria

- Toàn bộ `unittest`, `py_compile` và JSON validation pass 100% không lỗi.
- Chạy `colab_comfy_character.ipynb` trên Colab L4 24GB xuất ra 2 video `final_ao_dai.mp4` và `final_vest.mp4` giống người thật, cử chỉ/ngón tay mượt, ghép nền sạch có tiếng.
