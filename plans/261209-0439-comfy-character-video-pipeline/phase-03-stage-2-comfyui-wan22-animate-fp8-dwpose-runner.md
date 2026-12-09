---
phase: 3
title: "Phase 3: Stage 2 — ComfyUI Wan2.2-Animate FP8 & DWPose Runner"
status: in_progress
priority: P1
effort: "4h"
dependencies: [1, 2]
---

# Phase 3: Stage 2 — ComfyUI Wan2.2-Animate FP8 & DWPose Runner

## Overview

Xây dựng workflow API ComfyUI chuẩn cho **Wan2.2-Animate-14B (FP8 scaled)** kết hợp **DWPose** (toàn thân + 21 khớp mỗi bàn tay + khuôn mặt) cùng CLI `scripts/run_animate.py` gửi job qua ComfyUI HTTP API (`http://127.0.0.1:8188/prompt`), hỗ trợ chia chunk thời gian cho clip dài hơn 81 frame và ghép mượt không OOM trên GPU 24GB.

## Requirements

- [ ] Tạo `comfy_character_pipeline/workflow_builder.py` (thuần Python):
  - Sinh và điền tham số động cho graph ComfyUI API `wan22_animate_fp8`: đường dẫn `reference_image`, `driving_video`, `diffusion_model` (`Wan2_2-Animate-14B_fp8_e4m3fn_scaled_KJ.safetensors`), `text_encoder` (UMT5-XXL FP8), `clip_vision`, `vae`, `width`, `height`, `frame_load_cap`, `skip_first_images`, `steps`, `cfg`, `seed`, bật `DWPose` (body + hand + face) và `block_swap`/CPU offload cho 24GB VRAM.
  - Validate tính toàn vẹn đồ thị ComfyUI (mọi tham chiếu `["node_id", slot]` đều trỏ tới node tồn tại, không thiếu input bắt buộc).
- [ ] Tạo template chuẩn `comfy_character_pipeline/workflows/wan22_animate_fp8_template.json` có thể mở trực tiếp trên giao diện web ComfyUI lẫn chạy headless qua API.
- [ ] Tạo `comfy_character_pipeline/scripts/run_animate.py`:
  - Hỗ trợ khởi động/kiểm tra server ComfyUI (`--comfy-url http://127.0.0.1:8188`), upload ảnh/video vào `ComfyUI/input/` (hoặc qua `/upload/image`), gửi từng chunk qua `/prompt`, poll `/history/{prompt_id}` đến khi xong, và ghép các chunk thành 1 clip `animated_<outfit>.mp4` có cross-fade nhẹ vùng overlap nếu >1 chunk.
  - Hỗ trợ `--dump-prompt out_prompt.json` (chạy offline không cần ComfyUI server) để kiểm thử đồ thị & tham số trên máy local.
- [ ] Bổ sung unit tests trong `tests/test_comfy_character_pipeline.py` cho `workflow_builder.py`, graph integrity, và `run_animate.py --dump-prompt`.

## Implementation Steps

1. Viết `comfy_character_pipeline/workflows/wan22_animate_fp8_template.json` với đầy đủ các node `LoadImage`, `VHS_LoadVideo`, `DWPreprocessor` (detect_hand=enable, detect_body=enable, detect_face=enable), `WanVideoModelLoader` (fp8_e4m3fn + offload), `WanVideoSampler`, `WanVideoDecode`, `VHS_VideoCombine`.
2. Viết `comfy_character_pipeline/workflow_builder.py` đọc/build & validate prompt JSON động theo `AnimateJobConfig` + từng chunk.
3. Viết `comfy_character_pipeline/scripts/run_animate.py` giao tiếp ComfyUI HTTP API bằng `urllib.request` thuần stdlib (không thêm dependency nặng), kèm hỗ trợ `--dump-prompt`.
4. Thêm unit tests cho workflow graph & chunked prompt generation vào `tests/test_comfy_character_pipeline.py`.

## Files to Create / Modify

- Create: `comfy_character_pipeline/workflows/wan22_animate_fp8_template.json`
- Create: `comfy_character_pipeline/workflow_builder.py`
- Create: `comfy_character_pipeline/scripts/run_animate.py`
- Modify: `tests/test_comfy_character_pipeline.py`

## Todo

- [x] Tạo `workflows/wan22_animate_fp8_template.json` và `workflow_builder.py` (kèm validator đồ thị & chống vòng lặp)
- [x] Viết `scripts/run_animate.py` điều khiển ComfyUI HTTP API + chia chunk 24GB + `--dump-prompt` (đã verify `--dump-prompt` offline; render GPU thật cần Colab L4)
- [x] Bổ sung unit tests Stage 2 vào `tests/test_comfy_character_pipeline.py`

## Success Criteria

- `python -m unittest tests/test_comfy_character_pipeline.py` pass 100% (bao gồm kiểm tra đồ thị JSON & `--dump-prompt`).
- Trên Colab L4 24GB, `run_animate.py` sinh được video nhân vật cử động mượt với bàn tay rõ ràng, không OOM.
