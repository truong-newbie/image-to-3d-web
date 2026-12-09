---
phase: 2
title: "Phase 2: Modular Outfit Packaging & Skin-Masking CLI"
status: in_progress
priority: P1
effort: "4h"
dependencies: [1]
---

# Phase 2: Modular Outfit Packaging & Skin-Masking CLI

## Overview

Xây dựng bộ tạo/chuẩn hóa trang phục mẫu (`ao_dai`, `vest`) cùng tư thế với `canonical_human.blend` và CLI `scripts/package_character.py` chạy Blender headless để ghép đầu + thân + trang phục, truyền trọng số xương tự động (`Data Transfer`), ẩn vùng da bị che (`Mask Modifier`), kiểm tra clipping ở góc tay `90°–150°` và xuất `.vrm` + `.glb`.

## Requirements

- [ ] `character_pipeline/scripts/build_sample_outfits.py`:
  - Tạo 2 bộ đồ kiểm thử đầu tiên (`assets/outfits/ao_dai_sample.glb` và `vest_sample.glb`) ôm khớp tỉ lệ & tư thế gốc của `canonical_human.blend` (để PoC chạy được ngay từ đầu không phụ thuộc file ngoài, đồng thời làm chuẩn tham chiếu để họa sĩ 3D/team dựng đồ thật đưa vào).
- [ ] `character_pipeline/scripts/package_character.py`:
  - Nhận tham số CLI: `--head` (tùy chọn `.glb` đầu cá nhân hóa hoặc dùng đầu mặc định của `canonical_human`), `--outfit` (1 hoặc nhiều tên/đường dẫn `.glb`), `--out-vrm`, `--out-glb`, `--mode` (`single` hoặc `multi-slot` bật/tắt nhiều bộ đồ trên cùng Armature).
  - Truyền trọng số xương tự động từ mesh thân chuẩn sang từng mesh trang phục bằng `Data Transfer` (`VERT_DATA`, `VGROUP_WEIGHTS`, `NEAREST_FACE_INTERP` / `POLYINTERP_NEAREST`).
  - Tự tính vùng da bị trang phục che (raycast/proximity theo khoảng cách gần bề mặt áo hoặc theo tag vùng áo) để gắn `Mask Modifier` ẩn phần da bên trong.
  - Chạy **kiểm thử tư thế tự động trước khi xuất** (pose tay phải/trái nâng `90°` và `150°`, gập khuỷu `90°`), xác nhận không có đỉnh da trần lọt ra ngoài mesh trang phục ở vùng thân, rồi trả về rest pose và xuất `.vrm` + `.glb`.
- [x] Hỗ trợ kiểm thử đơn vị trong `tests/test_character_pipeline.py` cho trình kiểm tra hình học/manifest gói đóng gói (kiểm tra tên slot, kiểm tra không có `SMPL` vertex count/license flag).

## Implementation Steps

1. Viết `character_pipeline/scripts/build_sample_outfits.py` sinh `ao_dai_sample.glb` và `vest_sample.glb` căn theo bounding box thân chuẩn từ `canonical_human.blend`.
2. Viết `character_pipeline/scripts/package_character.py` hoàn chỉnh cho chế độ `single` (xuất 1 bộ) và `multi-slot` (đóng gói nhiều trang phục dùng chung 1 skeleton), kèm `Data Transfer`, `Mask`, và stress-test pose `90°–150°`.
3. Mở rộng `tests/test_character_pipeline.py` test parse CLI args, build manifest, và kiểm tra rào chắn bản quyền (không nhận `SMPL-X` body mesh làm base).

## Files to Create / Modify

- Create: `character_pipeline/scripts/build_sample_outfits.py`
- Create: `character_pipeline/scripts/package_character.py`
- Modify: `tests/test_character_pipeline.py`

## Todo

- [ ] Chạy thử `build_sample_outfits.py` trên Blender 4.2 tạo bộ đồ mẫu `ao_dai` và `vest` (script + `py_compile` đã xong)
- [ ] Chạy thử `package_character.py` trên Blender 4.2 (gắn đầu + Data Transfer + Mask + stress-test pose + xuất `.vrm`/`.glb`/`.blend`; script + `py_compile` đã xong)
- [x] Bổ sung unit tests cho packaging CLI & manifest (`tests/test_character_pipeline.py` pass)

## Success Criteria

- `blender -b -P character_pipeline/scripts/package_character.py -- --outfit ao_dai_sample vest_sample --out-vrm character_pipeline/outputs/char.vrm --out-glb character_pipeline/outputs/char.glb` tạo được cả `.vrm` và `.glb` không lỗi, stress-test `90°–150°` pass sạch.
- `python -m unittest tests/test_character_pipeline.py` pass 100%.
