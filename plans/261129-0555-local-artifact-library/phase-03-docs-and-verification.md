---
phase: 3
title: "Phase 3: Docs, Full Test Suite & Verification"
status: in_progress
priority: P2
effort: "1h"
dependencies: [1, 2]
---

# Phase 3: Docs, Full Test Suite & Verification

## Overview

Cập nhật `web_app/README.md` hướng dẫn khởi chạy `python web_app/local_app.py` và sử dụng Thư viện hiện vật local, chạy toàn bộ bộ kiểm thử tự động và kiểm chứng vòng đời thực tế trên trình duyệt.

## Requirements

- [x] `web_app/README.md` hướng dẫn rõ cách chạy `python web_app/local_app.py` để bật tính năng lưu hiện vật vào `web_app/saved_artifacts/` (so với `python -m http.server 5500` chỉ xem tĩnh).
- [x] Toàn bộ test Python (`unittest`), test Node (`node --test`), `node --check` và `py_compile` đều pass.
- [ ] Kiểm thử thực tế trên trình duyệt: lưu 1 khối chóp 4 mặt 0đ GPU (và 1 model GLB/TRELLIS), khởi động lại `local_app.py`, mở lại từ thư viện xác nhận kích thước mm + ảnh gốc + 4 góc + thanh trượt được khôi phục nguyên vẹn, và kiểm tra mở bằng `python -m http.server 5500 -d web_app/frontend` không có lỗi console.

## Implementation Steps

1. Cập nhật `web_app/README.md` thêm mục chạy `python web_app/local_app.py` và hướng dẫn dùng **3. Thư viện hiện vật đã lưu**.
2. Chạy toàn bộ bộ kiểm tra tự động:
   - `python -m unittest tests/test_local_app.py`
   - `node --test tests/studio_math.test.mjs tests/perspective_math.test.mjs tests/solid_math.test.mjs`
   - `node --check web_app/frontend/app.js web_app/frontend/studio.js web_app/frontend/image_editor.js web_app/frontend/frame_builder.js web_app/frontend/perspective_math.mjs web_app/frontend/solid_math.mjs web_app/frontend/solid_builder.js web_app/frontend/library_client.js`
   - `python -m py_compile web_app/local_app.py web_app/backend/server.py web_app/smoke_test.py tests/test_local_app.py`
3. Kiểm thử thủ công trên trình duyệt (`http://localhost:5500` với `local_app.py` và `http.server`).

## Files to Create / Modify

- Modify: `web_app/README.md`

## Todo

- [x] Cập nhật `web_app/README.md`
- [x] Chạy toàn bộ automated checks (`unittest`, `node --test`, `node --check`, `py_compile`)
- [ ] Kiểm thử vòng đời lưu → tắt/bật lại server → mở lại & chế độ tĩnh trên trình duyệt

## Success Criteria

- Toàn bộ automated checks pass với exit code `0`.
- Kiểm thử trình duyệt xác nhận lưu/mở lại/cập nhật/xóa hoạt động bền vững qua các lần khởi động lại server.
