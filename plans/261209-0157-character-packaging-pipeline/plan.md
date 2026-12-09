---
title: "Self-Hosted 3D Character Packaging & Video Mocap Pipeline"
description: "Pipeline R&D độc lập (`character_pipeline/`) dùng Blender headless (`bpy`) + MPFB2 (CC0) + chuẩn VRM Humanoid để đóng gói nhân vật thay trang phục (`.vrm`/`.glb`), trích xuất cử chỉ thân/tay/mặt từ video bằng AI mở và render ghép vào video nền."
status: in_progress
priority: P1
effort: "2d"
branch: feat
tags: [blender-headless, mpfb2, vrm, mocap, ffmpeg, comfyui, character-3d]
created: 2026-12-09
---

# Self-Hosted 3D Character Packaging & Video Mocap Pipeline

## Overview

Xây dựng bộ công cụ dòng lệnh (`character_pipeline/`) tách biệt hoàn toàn khỏi `web_app/` để làm chủ quy trình:
1. **Đóng gói tài sản 3D chuẩn mở:** Tạo thân người chuẩn mã nguồn mở bằng **MPFB2 (CC0)** có đủ xương toàn thân, 10 ngón tay và shapekey mặt (nháy mắt, mở miệng `viseme`), ánh xạ sang **VRM Humanoid**.
2. **Thay trang phục sạch không xuyên da:** Script Blender headless (`bpy`) truyền trọng số xương (`Data Transfer Modifier`) + ẩn lưới da bị che (`Mask Modifier`) cho ít nhất 2 bộ đồ (`ao_dai`, `vest`), xuất thành `.vrm` và `.glb`.
3. **Trích xuất & áp cử chỉ từ video thật:** Tách rạch ròi mô hình mocap (`GVHMR`/`SMPLer-X` + `MediaPipe`) ra định dạng trung gian `motion.json` + `.bvh` (tuyệt đối không xuất mesh SMPL-X thương mại bị hạn chế bản quyền).
4. **Render & ghép video:** Render Blender EEVEE nền trong suốt (RGBA + Depth) → ghép lên video nền bằng `FFmpeg` (kèm workflow tham chiếu ComfyUI relighting nếu cần).

## Goals

| # | Goal | Priority |
|---|---|---|
| 1 | Chuẩn hóa `canonical_human.blend` (`MPFB2` CC0 + `VRM` Humanoid + 10 ngón tay + blendshape mặt) | P1 |
| 2 | CLI `package_character.py` thay tối thiểu 2 trang phục (`ao_dai`, `vest`) không xuyên da khi giơ tay | P1 |
| 3 | CLI `extract_motion.py` + `retarget_and_render.py` áp cử chỉ video 5–10s và ghép thành `.mp4` không dùng API ngoài | P1 |
| 4 | Notebook Colab / script setup headless + bộ test đơn vị cho schema, math và packaging | P2 |

## Scope & Constraints

- Độc lập trong `character_pipeline/` và `tests/`; **không sửa `web_app/` hay `trellis/`**.
- **Bản quyền:** Chỉ dùng `MPFB2` (CC0) làm hình học nhân vật đóng gói; AI mocap (`GVHMR`/`SMPLer-X`) chỉ lấy thông số góc xoay khớp, không đóng gói mesh `SMPL-X`.
- Chạy dòng lệnh headless cho dev Python/Web trên **Colab / GPU NVIDIA 12–24 GB VRAM** (hỗ trợ chạy test toán/schema bằng `python -m unittest` không cần GPU).
- Extension trace: tách hợp đồng trung gian `motion.json` (tọa độ VRM Humanoid chuẩn + map shapekey) giúp đổi backend mocap (`MediaPipe` ↔ `GVHMR` ↔ `SMPLer-X`) hoặc nối vào `web_app/` về sau qua `@pixiv/three-vrm` mà không sửa `package_character.py`.

## Phases

| # | Phase | Status |
|---|---|---|
| 1 | [Phase 1: Environment Bootstrap, Schema Contracts & Canonical Rig](./phase-01-start.md) | In Progress |
| 2 | [Phase 2: Modular Outfit Packaging & Skin-Masking CLI](./phase-02-outfit-packaging-cli.md) | In Progress |
| 3 | [Phase 3: Open-Source Video Mocap Extraction CLI](./phase-03-video-mocap-extraction.md) | In Progress |
| 4 | [Phase 4: Retargeting, EEVEE Render & Video Compositing](./phase-04-retarget-render-composite.md) | In Progress |

## Success Criteria

- [ ] CLI đóng gói xuất được `.vrm` và `.glb` từ `canonical_human` + ít nhất 2 bộ đồ (`ao_dai`, `vest`) không lộ da xuyên vải khi kiểm tra gập tay/giơ vai `90°–150°`.
- [ ] Video người thật 5–10s được trích xuất cử chỉ thân/tay/mặt cơ bản, áp vào nhân vật đóng gói và render ghép lên video nền `.mp4` thành công không qua SaaS ngoài.
- [ ] Toàn bộ test Python (`tests/test_character_pipeline.py`) pass và pipeline smoke test headless trên Colab/GPU đạt exit code `0`.

<!-- slug: character-packaging-pipeline -->
