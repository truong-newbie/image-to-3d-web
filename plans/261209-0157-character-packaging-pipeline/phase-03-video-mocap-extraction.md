---
phase: 3
title: "Phase 3: Open-Source Video Mocap Extraction CLI"
status: in_progress
priority: P1
effort: "4h"
dependencies: [1]
---

# Phase 3: Open-Source Video Mocap Extraction CLI

## Overview

Xây dựng `scripts/extract_motion.py` để trích xuất chuyển động toàn thân + 10 ngón tay + biểu cảm mặt cơ bản (nháy mắt, mở miệng) từ video người thật `.mp4` sang định dạng trung gian `motion.json` (+ `.bvh`), sử dụng hoàn toàn mô hình mở (`GVHMR` / `SMPL` rotation-only + `MediaPipe` Hands/FaceLandmarker) mà không rò rỉ mesh SMPL-X.

## Requirements

- [ ] `character_pipeline/scripts/extract_motion.py`:
  - Hỗ trợ 2 chế độ backend rõ ràng qua `--backend`:
    - `mediapipe` (nhẹ, chạy được cả CPU Windows lẫn Colab — trích xuất pose thân + 21 khớp mỗi bàn tay + hệ số `eyeBlinkLeft/Right`, `jawOpen` từ MediaPipe Face Landmarker).
    - `gvhmr` (khuyên dùng trên GPU NVIDIA 12–24 GB VRAM — chạy `GVHMR` cho góc xoay thân/chân ổn định theo thời gian, kết hợp `MediaPipe` cho ngón tay & nháy mắt/khẩu hình).
  - Bổ sung bộ lọc làm mượt chuyển động theo thời gian (`OneEuroFilter` hoặc Gaussian/Savitzky-Golay nhẹ trong `motion_math.py`) để triệt tiêu rung giật khi nhân vật đứng yên.
  - Hỗ trợ tùy chọn `--audio` (tính biên độ RMS theo frame để bù `jawOpen` / `aa` nếu video quay xa không thấy rõ miệng).
  - Xuất chuẩn `motion.json` (chỉ chứa góc xoay quaternion theo tên xương VRM Humanoid + tọa độ dịch chuyển `hips` + `expressions`, tuyệt đối không lưu đỉnh mesh SMPL-X).
- [x] Unit tests trong `tests/test_character_pipeline.py` kiểm thử bộ lọc làm mượt `OneEuroFilter`, nội suy theo FPS, tính toán khẩu hình RMS từ WAV, convert rotation matrix/landmark vectors → quaternion VRM, xuất BVH và chạy CLI `--backend gvhmr --gvhmr-result`.

## Implementation Steps

1. Bổ sung vào `character_pipeline/motion_math.py`: bộ lọc làm mượt `OneEuroFilter`, hàm chuyển vector xương tay/chân MediaPipe → local quaternion theo cây xương VRM, và hàm tính envelope âm thanh WAV → `aa`/`jawOpen`.
2. Viết `character_pipeline/scripts/extract_motion.py` tích hợp adapter `mediapipe`, adapter `gvhmr` (đọc output rotations từ `GVHMR` `.pt`/`.npz`), làm mượt và ghi `motion.json`.
3. Thêm unit test cho `OneEuroFilter`, vector→quaternion và WAV lip-sync vào `tests/test_character_pipeline.py`.

## Files to Create / Modify

- Modify: `character_pipeline/motion_math.py`
- Create: `character_pipeline/scripts/extract_motion.py`
- Modify: `tests/test_character_pipeline.py`

## Todo

- [x] Bổ sung `OneEuroFilter`, chuyển landmark→quaternion, `.bvh` writer và WAV RMS lip-sync vào `motion_math.py` & `bvh_writer.py`
- [x] Viết `extract_motion.py` hỗ trợ `--backend mediapipe|gvhmr` xuất `motion.json` (đã test E2E chế độ `--backend gvhmr`; chế độ `--backend mediapipe` cần Colab/môi trường cài `mediapipe` + `opencv`)
- [x] Viết unit test toán học chuyển động & lọc nhiễu trong `tests/test_character_pipeline.py`

## Success Criteria

- `python -m unittest tests/test_character_pipeline.py` pass 100%.
- Trên Colab/GPU (hoặc máy cài MediaPipe), `python character_pipeline/scripts/extract_motion.py --video sample.mp4 --out outputs/motion.json` xuất được `motion.json` hợp lệ khớp schema, FPS đồng bộ và không chứa mesh SMPL.
