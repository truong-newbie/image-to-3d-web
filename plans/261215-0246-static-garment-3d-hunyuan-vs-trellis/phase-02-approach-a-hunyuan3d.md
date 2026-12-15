---
phase: 02
title: "Hướng 1 — Hunyuan3D-2 / 2.1 Static Dressed Human on Colab L4"
status: pending
---

# Phase 02: Hướng 1 — `FASHN VTON` → `Hunyuan3D-2` (Shape + PBR Texture)

## Mục tiêu
Thay `TRELLIS` bằng `Hunyuan3D-2` (hoặc `Hunyuan3D-2mini` + `Hunyuan3D-Paint`) để sinh tượng 3D tĩnh `.glb` sắc nét trong giới hạn **24 GB VRAM (L4)**.

## Các bước thực hiện
1. **Cài đặt tách biệt trên Colab (`colab_static_hunyuan.ipynb` hoặc `setup_hunyuan_colab.sh`)**:
   - Clone `tencent/Hunyuan3D-2` (hoặc cài qua `pip`/env riêng tránh xung đột với `transformers==4.49.0` của TRELLIS).
   - Bật chế độ tiết kiệm VRAM bắt buộc cho L4 24GB:
     - Chạy Shape stage (`Hunyuan3DDiTPipeline`) → lưu mesh thô `.glb` → **`del shape_pipe; torch.cuda.empty_cache()`** trước khi nạp Texture stage (`Hunyuan3DPaintPipeline`)!
     - Giảm `max_num_view=6`, `resolution=512` trên `Paint` nếu VRAM > 21 GB.
2. **Hậu xử lý & Chuẩn hóa `.glb` tĩnh**:
   - Xoay trục Y-up chuẩn glTF 2.0, đặt chân chạm mặt đất `y = 0`, chuẩn hóa chiều cao `1.70m` để mở vào `Studio 3D` khớp lưới nền.
   - Đóng gói texture JPEG/PNG vào `static_hunyuan.glb` (giữ <= `25 MB`).
3. **Kiểm chứng thực tế trên L4**:
   - Chạy thử `female_apose.png` + `sample_aodai_garment.png` và `male_apose.png` + 1 ảnh vest/áo.
   - Render hoặc chụp kiểm tra 3 góc (`front`, `side`, `back`), ghi log peak VRAM & thời gian chạy.

## Tiêu chí nghiệm thu
- Peak VRAM <= `23.0 GB` trên L4 (không bị OOM).
- `static_hunyuan.glb` mở được trong `Studio 3D` của `web_app`, khuôn mặt rõ hơn bản TRELLIS 1-ảnh trước đây (`preview_custom_rest.png`), cánh tay không bị bóp dẹt.
