---
phase: 1
title: "Phase 1: Foundation, License Guardrails & ComfyUI L4 Bootstrap"
status: in_progress
priority: P1
effort: "3h"
dependencies: []
---

# Phase 1: Foundation, License Guardrails & ComfyUI L4 Bootstrap

## Overview

Thiết lập cấu trúc `comfy_character_pipeline/`, module cấu hình & rào chắn bản quyền thuần Python (`schema.py`), bộ tính chunking frame cho GPU 24GB (`chunking.py`), và script cài đặt tự động ComfyUI + custom nodes + trọng số FP8 trên Colab L4 (`scripts/setup_comfy_colab.sh`).

## Requirements

- [ ] Tạo `comfy_character_pipeline/__init__.py` và `comfy_character_pipeline/schema.py`:
  - Khai báo registry model chuẩn thương mại (`fashn-vton-1.5` Apache 2.0, `Wan2_2-Animate-14B_fp8_e4m3fn_scaled_KJ.safetensors` Apache 2.0, `birefnet` MIT) và danh sách chặn phi thương mại mặc định (`catvton`, `idm-vton`, `fitdit`) trừ cờ `--allow-noncommercial`.
  - Khai báo `OutfitTryOnSpec` (`name`, `garment_image`, `category` thuộc `tops | bottoms | one-pieces`) và `AnimateJobConfig` (`width`, `height`, `fps`, `chunk_frames` 41–81, `overlap_frames`, `steps`, `cfg`, `precision` `fp8_e4m3fn | fp8_e5m2`).
- [ ] Tạo `comfy_character_pipeline/chunking.py`:
  - Hàm chia chuỗi video dài (>5s / >81 frames) thành các cửa sổ thời gian `(start_frame, end_frame)` có `overlap` (mặc định 8 frames) và hàm kiểm tra an toàn VRAM cho giới hạn 24GB (chặn cấu hình vượt ngưỡng `> 81 frames` / batch hoặc độ phân giải quá lớn gây OOM).
- [ ] Tạo `comfy_character_pipeline/scripts/setup_comfy_colab.sh` [UNVERIFIED: tên file cụ thể trên HuggingFace repo `Kijai/WanVideo_comfy_fp8_scaled` và `Comfy-Org` cần kiểm chứng live khi chạy trên Colab L4]:
  - Clone ComfyUI, cài `ComfyUI-WanVideoWrapper`, `ComfyUI-VideoHelperSuite`, `comfyui_controlnet_aux` (DWPose), `ComfyUI-RMBG` (BiRefNet), cài `fashn-vton-1.5`, và tải weights FP8 + UMT5-XXL FP8 + CLIP Vision H + Wan2.1 VAE vào đúng thư mục `ComfyUI/models/`.
- [ ] Thêm `comfy_character_pipeline/outputs/` và `comfy_character_pipeline/weights/` vào `.gitignore`.
- [ ] Viết unit test khởi đầu trong `tests/test_comfy_character_pipeline.py` kiểm thử schema bản quyền và chia chunk 24GB VRAM.

## Implementation Steps

1. Tạo `comfy_character_pipeline/__init__.py`, `schema.py`, `chunking.py` (thuần Python stdlib).
2. Viết `comfy_character_pipeline/scripts/setup_comfy_colab.sh` hỗ trợ biến môi trường `COMFY_DIR`, `WEIGHTS_DIR`, `HF_TOKEN` (tùy chọn) và tải không lặp lại nếu file đã tồn tại.
3. Cập nhật `.gitignore` bỏ qua `comfy_character_pipeline/outputs/` và `comfy_character_pipeline/weights/`.
4. Viết unit tests Phase 1 trong `tests/test_comfy_character_pipeline.py` và chạy `python -m unittest`.

## Files to Create / Modify

- Create: `comfy_character_pipeline/__init__.py`
- Create: `comfy_character_pipeline/schema.py`
- Create: `comfy_character_pipeline/chunking.py`
- Create: `comfy_character_pipeline/scripts/setup_comfy_colab.sh`
- Create: `tests/test_comfy_character_pipeline.py`
- Modify: `.gitignore`

## Todo

- [x] Viết `schema.py` và `chunking.py` (pure Python + guardrails bản quyền & 24GB VRAM)
- [ ] Chạy thử `setup_comfy_colab.sh` trên Colab Pro L4 cài ComfyUI + nodes + FASHN VTON v1.5 + Wan2.2-Animate FP8 (script đã xong; cần GPU L4/Linux để chạy thật)
- [x] Cập nhật `.gitignore` và viết unit tests Phase 1 trong `tests/test_comfy_character_pipeline.py`

## Success Criteria

- `python -m unittest tests/test_comfy_character_pipeline.py` pass 100%.
- Trên Colab L4, `bash comfy_character_pipeline/scripts/setup_comfy_colab.sh` cài xong ComfyUI, `fashn_vton` và các checkpoint FP8 exit code `0`.
