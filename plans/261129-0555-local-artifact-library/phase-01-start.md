---
phase: 1
title: "Phase 1: Local Python Server & Storage API"
status: completed
priority: P1
effort: "1.5h"
dependencies: []
---

# Phase 1: Local Python Server & Storage API

## Overview

Xây dựng server local thuần thư viện chuẩn Python (`web_app/local_app.py`) phục vụ đồng thời frontend tĩnh và REST API `/api/library` lưu dữ liệu hiện vật vào `web_app/saved_artifacts/`, cập nhật `.gitignore` và viết bộ test tự động `tests/test_local_app.py`.

## Requirements

- [x] `web_app/local_app.py` chỉ dùng Python standard library (`http.server`, `json`, `pathlib`, `shutil`, `re`, `uuid`, `datetime`, `mimetypes`, `argparse`, `os`), không dùng `cgi` hay package bên ngoài.
- [x] Phục vụ `web_app/frontend/` tại `/` với MIME type chuẩn cho `.mjs` (`application/javascript`).
- [x] Cung cấp API lưu trữ trên `web_app/saved_artifacts/<id>/`:
  - `GET /api/library`: trả về `{ items: [...] }` sắp xếp theo `updated_at` giảm dần; bỏ qua an toàn các thư mục có `meta.json` lỗi mà không làm sập endpoint.
  - `POST /api/library`: nhận JSON metadata (`name`, `note`, `kind`, `preset`, `solid_params`, `dimensions_mm`, `input_faces`), sinh `<id>` an toàn (`YYYYMMDD-HHMMSS-<slug>-<4hex>`), ghi `meta.json` atomic (`tmp` + `os.replace`), trả `201 { id, item }`.
  - `PUT /api/library/<id>`: cập nhật `meta.json` (`updated_at` mới, giữ `created_at`), dọn các file trong `inputs/` không còn nằm trong `input_faces` (nếu có), trả `200 { item }`.
  - `PATCH /api/library/<id>`: chỉ cập nhật `name` và/hoặc `note` + `updated_at` trong `meta.json`, trả `200 { item }`.
  - `PUT /api/library/<id>/files/<relpath>`: ghi raw binary cho `model.glb`, `thumb.png`, hoặc `inputs/<safe-filename>` bằng ghi file tạm + `os.replace`, kiểm tra giới hạn kích thước (`MAX_FILE_BYTES = 100 MB`) và chống path traversal (`..`, ký tự lạ).
  - `GET /api/library/<id>/files/<relpath>`: trả file với `Content-Type` phù hợp và header `Cache-Control: no-store`.
  - `DELETE /api/library/<id>`: xác thực `<id>` khớp `^[a-zA-Z0-9_-]{4,80}$` rồi xóa thư mục hiện vật, trả `200 { ok: true }`.
- [x] Thêm `web_app/saved_artifacts/` vào `.gitignore`.
- [x] `tests/test_local_app.py` kiểm thử toàn bộ vòng đời CRUD, bảo mật path traversal, MIME `.mjs`, và khả năng chịu lỗi khi `meta.json` hỏng.

## Implementation Steps

1. Cập nhật `.gitignore`: thêm `web_app/saved_artifacts/` ngay trong nhóm `# TRELLIS web app & Python cache`.
2. Tạo `web_app/local_app.py`:
   - Tách hàm `create_server(host, port, frontend_dir, storage_dir)` để `tests/test_local_app.py` có thể khởi chạy trên port `0` và `tempfile.TemporaryDirectory()`.
   - Khai báo `mimetypes.add_type("application/javascript", ".mjs")`.
   - Cài đặt validation đường dẫn chặt chẽ cho `<id>` và `<relpath>` (`model.glb`, `thumb.png`, `inputs/<safe_name>`).
   - Dùng ghi file tạm + `os.replace()` cho cả `meta.json` lẫn binary uploads.
3. Tạo `tests/test_local_app.py` dùng `unittest` + `urllib.request` để kiểm thử đầy đủ mọi endpoint và trường hợp biên.

## Files to Create / Modify

- Modify: `.gitignore`
- Create: `web_app/local_app.py`
- Create: `tests/test_local_app.py`

## Todo

- [x] Thêm `web_app/saved_artifacts/` vào `.gitignore`
- [x] Cài đặt `web_app/local_app.py`
- [x] Viết unit test `tests/test_local_app.py`

## Success Criteria

- `python -m unittest tests/test_local_app.py` pass 100%.
- `python -m py_compile web_app/local_app.py tests/test_local_app.py` exit code `0`.
