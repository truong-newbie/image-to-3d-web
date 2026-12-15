---
phase: 3
title: "Camera Kiosk and Virtual Mirror Web UI"
status: completed
priority: P1
effort: "4h"
dependencies: [2]
---

# Phase 3: Camera Kiosk and Virtual Mirror Web UI

## Goal
Nâng cấp giao diện `web_app/frontend` để người dùng có thể upload ảnh toàn thân hoặc chụp trực tiếp bằng camera (`getUserMedia`), chọn kiểu tóc preset + quần áo, xem ảnh 2D tức thì kiểu Gương thử đồ ảo và bấm 1 nút dựng tiếp mô hình 3D sang `Studio 3D`.

## Files to Create / Modify
- Create: `web_app/frontend/camera_capture.mjs` (thuần logic tính khung crop tỷ lệ 3:4, đếm ngược, kiểm tra hỗ trợ `getUserMedia` để test được bằng `node --test`)
- Create: `tests/virtual_mirror_ui.test.mjs`
- Modify: `web_app/frontend/index.html`
- Modify: `web_app/frontend/app.js`
- Modify: `web_app/frontend/styles.css` (style gọn cho khung camera overlay 3:4, preset grid tóc, thẻ so sánh 2D)

## Implementation Steps
1. Viết `web_app/frontend/camera_capture.mjs`:
   - `computeCoverCropRect(srcW, srcH, targetAspect = 0.75)`: tính vùng cắt center-crop tỷ lệ 3:4 từ video webcam độ phân giải bất kỳ.
   - `formatCountdownText(secondsLeft)`: helper trạng thái đếm ngược 3..2..1.
   - `captureVideoFrameToBlob(videoEl, canvasEl, opts)`: vẽ frame lật gương (mirror) đúng tỷ lệ 3:4 ra JPEG/PNG Blob chuẩn cho backend.
2. Cập nhật `web_app/frontend/index.html` (nhớ bump cache `?v=mirror-1` cho `app.js`):
   - Thêm workflow radio thứ 4: **`Gương thử đồ & đổi tóc 2D (Ảnh toàn thân / Camera — Colab L4)`** (`workflowType="mirror2d"`).
   - Trong `#mirror2dBox`:
     - Chọn nguồn ảnh người: **Tải ảnh toàn thân** (`#mirrorPersonInput`) hoặc **Mở Camera chụp (3 giây)** (`#openCameraBtn`, khung `<video>` có đường viền bóng dáng căn người đứng + nút chụp/chụp lại), hoặc dùng mẫu sẵn.
     - Chọn **Kiểu tóc preset** (`Giữ tóc gốc` + các nút thumbnail preset nạp từ `GET /hair-presets` kèm fallback static list).
     - Chọn **Trang phục** (lấy từ ảnh chính đang thả ở bước `1. Chọn ảnh đầu vào`, kèm nút chọn nhanh `sample_aodai_garment.png`) + `category`.
     - Nút chính: **`Thử Đồ & Tóc 2D (~10–15s)`** -> hiển thị kết quả ảnh 2D kèm 2 nút: **Tải ảnh 2D** và **Dựng mô hình 3D từ ảnh này (TRELLIS-MV)** (đẩy `mirror_id` hoặc file ảnh 2D vào `jobQueue` sang thẳng `Studio 3D`).
3. Nối sự kiện trong `web_app/frontend/app.js`, dọn stream `track.stop()` sạch sẽ khi đóng camera hoặc chuyển workflow để không giữ đèn webcam.
4. Viết unit test `tests/virtual_mirror_ui.test.mjs` cho `camera_capture.mjs`, chạy `node --check`, `node --test`, `python -m unittest`, và test thực tế trên Chrome + Colab L4.

## Todo
- [x] Tạo `web_app/frontend/camera_capture.mjs` và `tests/virtual_mirror_ui.test.mjs`
- [x] Cập nhật HTML/CSS/JS chế độ `mirror2d` (Camera Kiosk + Preset Hair + 2D Preview + nút Dựng 3D)
- [x] Kiểm tra Node test, unittest và chạy nghiệm thu thực tế trên Chrome + Colab L4

## Verification
```powershell
node --check web_app/frontend/app.js
node --check web_app/frontend/camera_capture.mjs
node --test tests/*.test.mjs
python -m unittest discover -s tests
```
