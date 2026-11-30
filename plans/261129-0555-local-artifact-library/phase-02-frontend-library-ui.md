---
phase: 2
title: "Phase 2: Studio/Editor Hooks & Frontend Library UI"
status: completed
priority: P1
effort: "2.5h"
dependencies: [1]
---

# Phase 2: Studio/Editor Hooks & Frontend Library UI

## Overview

Bổ sung các hook xuất GLB/thumbnail ở `studio.js`, đọc/khôi phục tọa độ 4 góc ở `image_editor.js`, tạo client lưu trữ hẹp `library_client.js` và tích hợp đầy đủ UI Lưu / Cập nhật / Lưu bản mới / Mở lại / Đổi tên / Xóa vào `index.html`, `styles.css`, `app.js`.

## Requirements

- [x] `web_app/frontend/studio.js`:
  - Tách `async toGlbBlob()` từ `exportGlb()` để tái sử dụng cho cả tải xuống và lưu vào thư viện.
  - Thêm `async captureThumbnailBlob(maxSize = 480)`: gọi `this.renderer.render(this.scene, this.camera)` ngay trước khi sao chép sang canvas phụ (tối đa `480px`) và xuất PNG `Blob` (tránh ảnh trắng do `preserveDrawingBuffer` mặc định là `false`).
- [x] `web_app/frontend/image_editor.js`:
  - Thêm `getQuad(file)` trả về bản sao 4 điểm chuẩn hóa `[{ x, y }, ...]`.
  - Thêm `setQuad(file, points)` kiểm tra hợp lệ 4 điểm trong `[0, 1]`, cập nhật `st.quad` và vẽ lại nếu `file === this.activeFile`.
- [x] `web_app/frontend/library_client.js`:
  - Đóng gói ranh giới lưu trữ hẹp gồm: `probeLibrary()`, `listArtifacts()`, `createArtifact(payload)`, `updateArtifact(id, payload)`, `renameArtifact(id, { name, note })`, `deleteArtifact(id)`, `artifactFileUrl(id, relPath)`.
  - Extension trace: nếu sau này bổ sung IndexedDB cho bản Cloudflare Pages hoặc cloud backend, chỉ cần thay/mở rộng trong `library_client.js` mà không sửa `app.js` hay cấu trúc `meta.json`.
- [x] `web_app/frontend/index.html` & `web_app/frontend/styles.css`:
  - Thêm thanh lưu hiện vật `#librarySaveBar` (trong `#resultSection`) gồm nút **Lưu hiện vật** (hoặc **Cập nhật bản lưu** + **Lưu bản mới** khi đang mở 1 hiện vật từ thư viện) và form gọn `#saveArtifactForm` nhập Tên + Ghi chú.
  - Thêm mục **3. Thư viện hiện vật đã lưu (Local)** (`#librarySection`) bên dưới 2 cột chính: nút Làm mới, thông báo gọn khi chạy ở chế độ web tĩnh (`404`), lưới thẻ hiện vật (thumbnail, tên, loại, ghi chú, ngày cập nhật, nút **Mở**, **Sửa tên**, **Xóa**).
- [x] `web_app/frontend/app.js`:
  - Theo dõi trạng thái nguồn mô hình hiện tại (`currentArtifactSource`: `{ kind: "trellis"|"frame"|"pyramid"|"box", preset, solidParams, sourceFiles }` và `activeLibraryId`).
  - Khi lưu mới hoặc cập nhật: xuất `model.glb` (`studio.toGlbBlob()`), `thumb.png` (`studio.captureThumbnailBlob()`), lưu `dimensions_mm` hiện tại, và nếu là khối 0đ GPU thì lưu kèm ảnh gốc (`face_0.png`..`face_3.png`) + tọa độ `quad` + `topRatio`/`depthRatio`.
  - Khi mở lại từ thư viện:
    - Model `trellis`: gọi `studio.loadFromUrl(url, { name, initialHeightMm: null })` để giữ đúng kích thước mm & góc xoay đã lưu (không gọi `restoreProjectState()` gây nhân đôi transform).
    - Khối 0đ GPU (`frame`/`pyramid`/`box`): nạp `model.glb` (`initialHeightMm: null`), đồng thời tải lại các file trong `inputs/` thành `File`, gán vào `selectedFiles`, chọn đúng `workflowType="frame"` + `solidPreset` + giá trị slider `topRatioInput`/`depthRatioInput`, khôi phục `regionEditor.setQuad(...)` cho từng mặt và cập nhật UI cột trái.
  - Khi chạy trên web tĩnh (`probeLibrary()` trả `false`): không ném lỗi console, ẩn nút lưu và hiển thị hướng dẫn chạy `python web_app/local_app.py`.

## Implementation Steps

1. Cập nhật `web_app/frontend/studio.js` thêm `toGlbBlob()` và `captureThumbnailBlob(maxSize = 480)`.
2. Cập nhật `web_app/frontend/image_editor.js` thêm `getQuad(file)` và `setQuad(file, points)`.
3. Tạo `web_app/frontend/library_client.js`.
4. Cập nhật `web_app/frontend/index.html` và `web_app/frontend/styles.css` thêm `#librarySaveBar`, `#saveArtifactForm`, và `#librarySection`.
5. Cập nhật `web_app/frontend/app.js` kết nối toàn bộ luồng lưu, cập nhật, lưu bản mới, mở lại (TRELLIS + 0đ GPU), sửa tên/ghi chú, xóa và fallback chế độ tĩnh.

## Files to Create / Modify

- Modify: `web_app/frontend/studio.js`
- Modify: `web_app/frontend/image_editor.js`
- Create: `web_app/frontend/library_client.js`
- Modify: `web_app/frontend/index.html`
- Modify: `web_app/frontend/styles.css`
- Modify: `web_app/frontend/app.js`

## Todo

- [x] Thêm `toGlbBlob()` và `captureThumbnailBlob()` vào `studio.js`
- [x] Thêm `getQuad()` và `setQuad()` vào `image_editor.js`
- [x] Tạo `web_app/frontend/library_client.js`
- [x] Thêm UI lưu & thư viện vào `index.html` và `styles.css`
- [x] Tích hợp luồng lưu/mở lại/sửa/xóa và chế độ tĩnh vào `app.js`

## Success Criteria

- `node --check` pass trên toàn bộ các file `.js` và `.mjs` trong `web_app/frontend/`.
- Lưu và mở lại model 0đ GPU khôi phục đầy đủ ảnh gốc, 4 góc, thông số slider và kích thước mm; mở lại model TRELLIS giữ đúng kích thước mm mà không nhân đôi transform.
