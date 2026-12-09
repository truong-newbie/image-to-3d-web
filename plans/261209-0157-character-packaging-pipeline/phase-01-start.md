---
phase: 1
title: "Phase 1: Environment Bootstrap, Schema Contracts & Canonical Rig"
status: in_progress
priority: P1
effort: "4h"
dependencies: []
---

# Phase 1: Environment Bootstrap, Schema Contracts & Canonical Rig

## Overview

Thiết lập cấu trúc `character_pipeline/`, chuẩn bị script cài Blender 4.2 LTS + MPFB2 + VRM Add-on headless (cho Colab/Linux và hướng dẫn Windows), xây dựng module thuần Python định nghĩa schema/chuyển hệ trục tọa độ (kiểm thử được không cần Blender), và viết script dựng `canonical_human.blend`.

## Requirements

- [ ] Tạo cấu trúc thư mục `character_pipeline/` (`assets/base_rig/`, `assets/outfits/`, `scripts/`, `comfy_workflows/`, `outputs/`), thêm `character_pipeline/outputs/` và tải nặng vào `.gitignore` nếu cần.
- [x] `character_pipeline/schema.py` & `character_pipeline/motion_math.py` (Python thuần) — verified via `tests/test_character_pipeline.py`.
- [ ] `character_pipeline/scripts/setup_blender_colab.sh` [UNVERIFIED: phiên bản cụ thể URL tải Blender 4.2 LTS + ZIP addon MPFB2 & VRM-Addon-for-Blender cần kiểm chứng trực tiếp trên Ubuntu Colab]:
  - Tải Blender 4.2 LTS portable, FFmpeg, cài ZIP addon MPFB2 (kèm asset pack `faceunits01`, `visemes01`) và `VRM-Addon-for-Blender` bằng script Python không cần GUI.
- [ ] `character_pipeline/scripts/build_canonical_base.py`:
  - Chạy qua `blender -b -P` để tạo nhân vật MPFB2 CC0 ở tư thế A-pose/T-pose chuẩn, bake modelling shapekeys, gắn `faceunits01`/`visemes01`, tạo VRM Humanoid mapping + VRM Expression binds (`blink`, `aa`..`oh`), gán nhóm vertex `mask_torso`, `mask_arms`, `mask_legs` cho bước thay đồ, và lưu `assets/base_rig/canonical_human.blend`.

## Implementation Steps

1. Tạo `character_pipeline/__init__.py`, `schema.py`, `motion_math.py` và unit test đầu tiên `tests/test_character_pipeline.py` (test schema, quaternion Y-up→Z-up, kẹp góc, validation manifest).
2. Viết `character_pipeline/scripts/setup_blender_colab.sh` cài Blender 4.2 LTS headless + bật 2 addon (`mpfb`, `vrm`) tự động qua `--python-expr`.
3. Viết `character_pipeline/scripts/build_canonical_base.py` sinh `canonical_human.blend` và kiểm tra tự động sự tồn tại của đủ các xương VRM + shapekeys mặt.

## Files to Create / Modify

- Create: `character_pipeline/__init__.py`
- Create: `character_pipeline/schema.py`
- Create: `character_pipeline/motion_math.py`
- Create: `character_pipeline/scripts/setup_blender_colab.sh`
- Create: `character_pipeline/scripts/build_canonical_base.py`
- Create: `tests/test_character_pipeline.py`

## Todo

- [x] Viết `schema.py` và `motion_math.py` (pure Python + unit tests pass 100%)
- [ ] Chạy thử `setup_blender_colab.sh` trên Ubuntu Colab (script đã viết xong, chưa chạy trên môi trường Linux/Colab)
- [ ] Chạy thử `build_canonical_base.py` trên Blender 4.2 + addon để tạo `canonical_human.blend` (script + `py_compile` đã xong, chưa chạy Blender trên Windows local)

## Success Criteria

- `python -m unittest tests/test_character_pipeline.py` pass 100%.
- Trên máy có Blender LTS + addon, `blender -b -P character_pipeline/scripts/build_canonical_base.py` tạo được `canonical_human.blend` exit code `0`.
