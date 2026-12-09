---
title: "ComfyUI Photorealistic Character Video Pipeline (Method A)"
description: "Pipeline R&D mã nguồn mở 100% (tự chủ trên Colab L4 24GB / RTX 4090) dùng FASHN VTON v1.5 (Apache 2.0) thay trang phục thật + ComfyUI Wan2.2-Animate-14B (FP8) & DWPose diễn hoạt cử chỉ/ngón tay/biểu cảm + BiRefNet/FFmpeg ghép nền video thật."
status: in_progress
priority: P1
effort: "2d"
branch: feat
tags: [comfyui, wan22-animate, fashn-vton, dwpose, birefnet, ffmpeg, colab-l4]
created: 2026-12-09
---

# ComfyUI Photorealistic Character Video Pipeline (Method A)

## Overview

Xây dựng pipeline mã nguồn mở độc lập tại `comfy_character_pipeline/` (tách biệt hoàn toàn khỏi `web_app/`, `trellis/` và giữ nguyên `character_pipeline/` 3D làm phương án dự phòng) nhằm giải quyết triệt để hạn chế "manơcanh đất sét & ngón tay co quắp" của render 3D thuần:
1. **Stage 1 — Thay trang phục thật (`FASHN VTON v1.5`, Apache 2.0):** Nhận 1 ảnh nhân vật gốc (`character_ref.png`) + ảnh trang phục (`ao_dai.png`, `vest.png`) → xuất ảnh nhân vật mặc đồ mới giữ nguyên khuôn mặt, tóc, màu da và nếp vải thật.
2. **Stage 2 — Diễn hoạt cử chỉ, ngón tay & biểu cảm (`ComfyUI + Wan2.2-Animate-14B FP8 + DWPose`):** Trích xuất bộ khung toàn thân + 21 khớp bàn tay + khuôn mặt bằng DWPose từ `actor.mp4` và sinh video người thật bằng `Wan2_2-Animate-14B_fp8_e4m3fn_scaled_KJ.safetensors` với CPU offloading & context window cho GPU 24GB VRAM.
3. **Stage 3 — Tách nền sạch & ghép video nền (`BiRefNet / RMBG-2.0 + FFmpeg`):** Tách viền tóc/áo sạch, ghép lên `bg.mp4` và giữ nguyên audio gốc từ `actor.mp4` (kèm tùy chọn bật `LatentSync` nếu cần khớp khẩu hình theo âm thanh).

## Goals

| # | Goal | Priority |
|---|---|---|
| 1 | Khung cấu hình, rào chắn bản quyền thương mại (Apache 2.0 / MIT) & script cài ComfyUI L4 24GB | P1 |
| 2 | CLI `run_tryon.py` thay tối thiểu 2 trang phục (`ao_dai` `one-pieces`, `vest` `tops`) bằng `FASHN VTON v1.5` | P1 |
| 3 | Workflow JSON + CLI `run_animate.py` gọi ComfyUI API chạy `Wan2.2-Animate-14B FP8` + `DWPose` có chia chunk 24GB VRAM | P1 |
| 4 | CLI `run_composite.py` tách nền `BiRefNet` + ghép FFmpeg giữ tiếng + Notebook Colab L4 chạy trọn bộ 4 cell | P1 |

## Scope & Constraints

- Độc lập trong `comfy_character_pipeline/` và `tests/test_comfy_character_pipeline.py`; **không sửa `web_app/`, `trellis/` hay `character_pipeline/`**.
- **Rào chắn bản quyền:** Mặc định chỉ cho phép model mở thương mại (`fashn-vton-1.5` Apache 2.0, `Wan2.2-Animate-14B` Apache 2.0, `BiRefNet` MIT); chặn các model phi thương mại (`catvton`, `idm-vton`, `fitdit`) trừ khi người dùng truyền cờ `--allow-noncommercial` rõ ràng cho R&D nội bộ.
- **Hạ tầng:** Chạy vừa **Colab Pro L4 24GB / A100** (2–5 phút/clip 5s ở ~720p dùng FP8 + CPU offload + frame chunking); toàn bộ lớp config, workflow builder, chunk planner, FFmpeg builder và kiểm tra bản quyền phải test được bằng Python thuần (`python -m unittest`) không cần GPU.
- **Extension trace:** Tách rõ hợp đồng JSON giữa Stage 1 (`tryon_manifest.json`) → Stage 2 (ComfyUI API prompt JSON) → Stage 3 (`composite_manifest.json`) để dễ đổi model video (VD: `Wan2.2-Animate` ↔ `MimicMotion` / `LightX2V LoRA`) hoặc nối thêm `LatentSync` về sau.

## Phases

| # | Phase | Status |
|---|---|---|
| 1 | [Phase 1: Foundation, License Guardrails & ComfyUI L4 Bootstrap](./phase-01-start.md) | In Progress |
| 2 | [Phase 2: Stage 1 — FASHN VTON v1.5 Virtual Try-On CLI](./phase-02-stage-1-fashn-vton-v15-virtual-try-on-cli.md) | In Progress |
| 3 | [Phase 3: Stage 2 — ComfyUI Wan2.2-Animate FP8 & DWPose Runner](./phase-03-stage-2-comfyui-wan22-animate-fp8-dwpose-runner.md) | In Progress |
| 4 | [Phase 4: Stage 3 — BiRefNet Matting, FFmpeg Composite & Colab L4 Notebook](./phase-04-stage-3-birefnet-matting-ffmpeg-composite-colab-l4-notebook.md) | In Progress |

## Success Criteria

- [x] Toàn bộ unit tests Python thuần (`tests/test_comfy_character_pipeline.py`), `py_compile` và JSON validation cho workflow + notebook pass 100% trên máy local.
- [ ] Trên Colab Pro L4 24GB, chạy notebook `colab_comfy_character.ipynb` từ Cell 1 đến Cell 4 tạo ra 2 ảnh mặc đồ thật (`char_ao_dai.png`, `char_vest.png`) giữ đúng mặt & tóc nhân vật.
- [ ] Sinh được 2 video ghép nền (`final_ao_dai.mp4`, `final_vest.mp4`, ~720p, có audio gốc), cử chỉ & ngón tay tự nhiên không co quắp, không OOM trên 24GB VRAM, không gọi API bên thứ ba.

<!-- slug: comfy-character-video-pipeline -->
