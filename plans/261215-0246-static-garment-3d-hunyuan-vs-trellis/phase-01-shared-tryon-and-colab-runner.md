---
phase: 01
title: "Shared Try-On Stage & Clean Input Preprocessing"
status: pending
---

# Phase 01: Dùng chung — Thử đồ `FASHN VTON` (không cần up ảnh người)

## Mục tiêu
Tạo đầu vào 2D đồng nhất, sạch nền cho cả **Hướng 1 (Hunyuan3D-2)** và **Hướng 3 (Multi-view TRELLIS)** từ đúng 1 ảnh quần áo người dùng gửi lên.

## Các bước thực hiện
1. **Giữ cố định 2 người mẫu chuẩn trong repo**:
   - `character_pipeline/assets/templates/female_apose.png`
   - `character_pipeline/assets/templates/male_apose.png`
2. **Tạo module `character_pipeline/scripts/run_static_garment_3d.py`** (CLI dùng chung cho Colab & backend):
   - Tham số: `--gender female|male`, `--garment <path>`, `--category one-pieces|tops|bottoms`, `--engine hunyuan|trellis_mv`, `--out-dir <dir>`.
   - Bước 1: Gọi `comfy_character_pipeline/scripts/run_tryon.py` (`FASHN VTON v1.5`) mặc áo lên `female_apose.png` / `male_apose.png` → sinh `char_custom.png`.
   - Bước 2: Dùng `rembg` (U2Net/BiRefNet) tách sạch nền trắng của `char_custom.png` thành RGBA chuẩn viền, căn giữa khung vuông `1024x1024` (giảm mất chi tiết đầu/giày ở mép ảnh).
3. **Unit test (`tests/test_static_garment_3d.py`)**:
   - Kiểm tra parse tham số, validate `--gender` / `--category` / `--engine`, kiểm tra đường dẫn template Nam/Nữ tồn tại và dry-run tạo manifest đúng schema.

## Tiêu chí nghiệm thu
- `python -m unittest tests/test_static_garment_3d.py -v` đạt 100%.
- Trên Colab L4, chạy `--dry-run` và try-on thật với `sample_aodai_garment.png` cho ra `char_custom_rgba.png` (`1024x1024`, viền người sạch, đủ đầu đến chân).
