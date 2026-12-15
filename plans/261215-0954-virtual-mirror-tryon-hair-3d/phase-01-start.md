---
phase: 1
title: "Hair Presets Catalog and 2D Virtual Mirror Pipeline"
status: completed
priority: P1
effort: "4h"
dependencies: []
---

# Phase 1: Hair Presets Catalog and 2D Virtual Mirror Pipeline

## Goal
Xây dựng bộ preset kiểu tóc mẫu chuẩn hóa và module `character_pipeline/virtual_mirror_2d.py` thực hiện cắt/ghép vùng đầu cho `HairFastGAN`, hòa trộn mượt về ảnh toàn thân, rồi chạy `FASHN VTON v1.5` tuần tự trên Colab L4.

## Files to Create / Modify
- Create: `character_pipeline/assets/hair_presets/manifest.json` + ảnh chân dung preset chuẩn (vd: `long_straight.png`, `classic_bun.png`, `shoulder_bob.png`, `short_male_neat.png`, `side_part_male.png`) + thumbnail preview
- Create: `character_pipeline/virtual_mirror_2d.py`
- Create: `tests/test_virtual_mirror_2d.py`
- Reuse: `character_pipeline/static_garment_3d.py` (`prepare_square_rgba`, `VALID_CATEGORIES`)

## Implementation Steps
1. Tạo `character_pipeline/assets/hair_presets/manifest.json` khai báo `"keep"` (giữ tóc gốc) và 5 kiểu tóc preset (`id`, `label`, `gender`, `image`, `preview`) kèm ảnh chân dung chính diện ánh sáng studio đều (tạo bằng `image-generator` nếu chưa có sẵn).
2. Cài đặt helper hình học trong `virtual_mirror_2d.py`:
   - `compute_head_crop_box(width, height, face_box=None)`: tính vùng crop đầu + cổ (margin hợp lý cho tóc dài/phồng) trên ảnh toàn thân; hỗ trợ detect khuôn mặt bằng OpenCV Haar/MediaPipe nếu có và fallback tỷ lệ chuẩn toàn thân.
   - `blend_head_patch(full_image, edited_head, box, feather_px=18)`: ghép ngược vùng đầu đã thay tóc về ảnh toàn thân với alpha mask mềm (tránh viền cắt cứng ở vai/nền).
   - `list_hair_presets()` & `resolve_hair_preset(hair_id)`: xác thực `hair_id`, từ chối path traversal.
3. Cài đặt CLI & hàm điều phối `run_virtual_mirror_2d(...)`:
   - Nếu `hair_id != "keep"`: crop đầu -> gọi `HairFastGAN` (trực tiếp hoặc qua subprocess `HAIRFAST_PYTHON`) -> blend lại ảnh người -> giải phóng VRAM.
   - Chạy `FASHN VTON v1.5` (`TryOnPipeline`, `category` thuộc `one-pieces`/`tops`/`bottoms`) mặc đồ lên ảnh người đã xử lý tóc -> xuất `mirror_result.png` và `mirror_result_rgba.png`.
   - Hỗ trợ `--dry-run` xuất manifest kiểm tra tham số không cần GPU.
4. Viết unit test `tests/test_virtual_mirror_2d.py` kiểm tra preset resolution, head crop box clamping, feathered head blending (pixel khớp outside mask, thay đổi inside mask), và `--dry-run`.

## Todo
- [x] Tạo bộ preset tóc mẫu và `manifest.json` dưới `character_pipeline/assets/hair_presets/`
- [x] Cài đặt `character_pipeline/virtual_mirror_2d.py` (crop/blend đầu + HairFastGAN + FASHN VTON + CLI)
- [x] Viết và chạy pass `tests/test_virtual_mirror_2d.py`

## Verification
```powershell
python -m unittest tests/test_virtual_mirror_2d.py -v
```
