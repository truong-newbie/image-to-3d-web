---
phase: 2
title: "Phase 2: Stage 1 — FASHN VTON v1.5 Virtual Try-On CLI"
status: in_progress
priority: P1
effort: "3h"
dependencies: [1]
---

# Phase 2: Stage 1 — FASHN VTON v1.5 Virtual Try-On CLI

## Overview

Xây dựng Stage 1 (`scripts/run_tryon.py` + helper thuần Python `tryon_utils.py`) dùng **FASHN VTON v1.5 (Apache 2.0)** để mặc thử hàng loạt trang phục (`ao_dai` thuộc nhóm `one-pieces`, `vest` thuộc nhóm `tops`, ...) lên cùng 1 ảnh nhân vật gốc, xuất ra bộ ảnh nhất quán khuôn mặt/tóc kèm `tryon_manifest.json`.

## Requirements

- [ ] Tạo `comfy_character_pipeline/tryon_utils.py` (thuần Python):
  - Parse danh sách `--garment name=path:category` (hỗ trợ mặc định suy đoán category theo tên: `ao_dai`/`dress` → `one-pieces`, `vest`/`shirt`/`jacket` → `tops`, `pants`/`skirt` → `bottoms`).
  - Chuẩn hóa kích thước ảnh đầu vào (khuyên dùng tỷ lệ 3:4 hoặc 9:16 sạch, bội số 16) và tạo `tryon_manifest.json` ghi rõ `person_image`, `model_id`, `license`, và đường dẫn từng ảnh kết quả `char_<outfit>.png`.
- [ ] Tạo `comfy_character_pipeline/scripts/run_tryon.py`:
  - Nhận `--person character_ref.png`, lặp `--garment ao_dai=ao_dai.png:one-pieces`, `--garment vest=vest.png:tops`, `--weights-dir`, `--out-dir`, `--seed`, `--steps`.
  - Import lazy `fashn_vton.TryOnPipeline` (chỉ yêu cầu khi chạy trên máy có GPU/FASHN VTON) và hỗ trợ `--dry-run` để kiểm tra toàn bộ tham số + ghi manifest kế hoạch mà không cần GPU.
- [ ] Mở rộng `tests/test_comfy_character_pipeline.py` kiểm thử parse `--garment`, tự nhận diện category, chặn backend phi thương mại và chạy `--dry-run` CLI.

## Implementation Steps

1. Viết `comfy_character_pipeline/tryon_utils.py` với đầy đủ validation cho đường dẫn, category và manifest.
2. Viết `comfy_character_pipeline/scripts/run_tryon.py` tích hợp `TryOnPipeline` từ `fashn-AI/fashn-vton-1.5` (giữ cố định seed giữa các bộ đồ để ổn định ánh sáng/vóc dáng).
3. Thêm unit tests cho `tryon_utils.py` và `run_tryon.py --dry-run` vào `tests/test_comfy_character_pipeline.py`.

## Files to Create / Modify

- Create: `comfy_character_pipeline/tryon_utils.py`
- Create: `comfy_character_pipeline/scripts/run_tryon.py`
- Modify: `tests/test_comfy_character_pipeline.py`

## Todo

- [x] Viết `tryon_utils.py` (parse garment specs, category inference, manifest builder)
- [x] Viết `scripts/run_tryon.py` chạy `FASHN VTON v1.5` + chế độ `--dry-run` (đã verify `--dry-run`; inference thật cần GPU L4/weights)
- [x] Bổ sung unit tests Stage 1 vào `tests/test_comfy_character_pipeline.py`

## Success Criteria

- `python -m unittest tests/test_comfy_character_pipeline.py` pass 100%.
- Trên Colab L4, chạy `python comfy_character_pipeline/scripts/run_tryon.py --person ... --garment ao_dai=... --garment vest=...` tạo được `char_ao_dai.png` và `char_vest.png` giữ nguyên khuôn mặt & tóc.
