---
phase: 03
title: "Hướng 3 — Multi-View + TRELLIS & Web Integration"
status: pending
---

# Phase 03: Hướng 3 — `Multi-view + TRELLIS` & Tích hợp lên `web_app`

## Mục tiêu
Nâng cấp chất lượng dựng 3D tĩnh ngay trên `TRELLIS` sẵn có (100% MIT, tận dụng env `trellis` đã chạy trên `web_app/backend/server.py`), so sánh trực tiếp với Hướng 1 và nối lên giao diện Web.

## Các bước thực hiện
1. **Multi-view Conditioning cho `TRELLIS`**:
   - Sinh thêm góc nghiêng trái/phải/sau từ `char_custom_rgba.png` (dùng `Zero123++` / `SV3D` nhẹ trên L4) hoặc cho phép user tùy chọn gửi 1 ảnh áo (tự sinh góc phụ) vs nhiều góc.
   - Gọi `TrellisImageTo3DPipeline.run_multi_image(views, seed=1)` với thông số chất lượng cao cho mô hình tĩnh:
     - `simplify=0.88` (giữ nhiều tam giác hơn để mặt/tay/nếp áo không bị góc cạnh)
     - `texture_size=2048` (tăng gấp đôi độ nét hoa văn so với `1024`).
2. **Đánh giá so sánh Hướng 1 vs Hướng 3**:
   - Đặt 2 file `static_hunyuan.glb` và `static_trellis_mv.glb` cạnh nhau trong `Studio 3D` với cùng ảnh Áo dài & Vest.
   - Chọn engine mặc định đạt chất lượng tốt nhất (hoặc hỗ trợ chọn `--engine` trong backend).
3. **Tích hợp lên `web_app` (nếu user duyệt sau bước so sánh)**:
   - Thêm endpoint hoặc tham số `garment_tryon` (chọn mẫu **Nam/Nữ** + gửi ảnh áo) trong `web_app/backend/server.py` (chỉ đụng khi chốt hướng thắng).
   - Thêm thẻ chọn **"Thử đồ 3D tĩnh (Từ 1 ảnh áo)"** trong `web_app/frontend/` trả thẳng `.glb` vào **Studio 3D** + **Thư viện hiện vật**.

## Tiêu chí nghiệm thu
- `static_trellis_mv.glb` khắc phục lỗi tay mỏng/đứt so với bản 1-ảnh (`custom_character_static.glb`).
- Có báo cáo đối chiếu rõ ràng (ảnh 3 góc + thời gian + VRAM + bản quyền) giữa **Hướng 1** và **Hướng 3** để chốt tích hợp cuối.
- Toàn bộ `python -m unittest discover -s tests -v` và `node --test tests/*.test.mjs` pass 100%.
