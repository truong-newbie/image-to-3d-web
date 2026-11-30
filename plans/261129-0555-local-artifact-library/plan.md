---
title: "Local Artifact Library & Zero-Dependency Local Server"
description: "Bổ sung server Python local dùng thư viện chuẩn (`web_app/local_app.py`) và giao diện Thư viện hiện vật 3D đã lưu trên ổ cứng (`web_app/saved_artifacts/`) hỗ trợ mở lại, chỉnh sửa tiếp cho cả model TRELLIS và khối 0đ GPU."
status: in-progress
priority: P1
effort: "5h"
branch: feat
tags: [local-server, library, persistence, frontend, threejs]
created: 2026-11-29
---

# Local Artifact Library & Zero-Dependency Local Server

## Overview

Giải quyết vấn đề mất mô hình 3D sau khi đóng tab hoặc hết hạn 1 giờ trên Colab bằng một **Thư viện hiện vật 3D lưu trực tiếp trên ổ cứng máy tính**:
- **Local Python Server (`web_app/local_app.py`):** Chạy bằng thư viện chuẩn Python (không cần `pip install`, không dùng module `cgi` đã bị xóa từ Python 3.13), phục vụ `web_app/frontend/` và API `/api/library` lưu vào `web_app/saved_artifacts/` (được gitignore).
- **Frontend Library UI:** Cho phép lưu thủ công (đặt tên + ghi chú), **Cập nhật bản lưu** hoặc **Lưu bản mới**, đổi tên/ghi chú, xóa, và mở lại đầy đủ:
  - Model **TRELLIS**: nạp `model.glb` với `initialHeightMm: null` giữ nguyên kích thước mm & góc xoay đã chỉnh (không nhân đôi transform).
  - Khối **0đ GPU (`frame` / `pyramid` / `box`)**: khôi phục cả `model.glb` trong Studio lẫn 1–4 ảnh gốc (`inputs/`), tọa độ 4 góc (`quad`) và thanh trượt `topRatio` / `depthRatio` ở cột trái để tiếp tục chỉnh và dựng lại.
- **Tương thích ngược web tĩnh:** Khi mở bằng `python -m http.server` hoặc Cloudflare Pages (`/api/library` trả `404`), giao diện vẫn chạy bình thường không lỗi console và hiển thị 1 dòng hướng dẫn nhẹ.

## Goals

| # | Goal | Priority |
|---|---|---|
| 1 | Server Python stdlib `web_app/local_app.py` quản lý CRUD thư viện hiện vật trên ổ cứng an toàn, có unit test | P1 |
| 2 | Lưu, cập nhật, lưu bản mới, đổi tên, xóa và mở lại cả model TRELLIS lẫn dự án 0đ GPU trong trình duyệt | P1 |
| 3 | Tương thích ngược hoàn toàn với chế độ web tĩnh (Cloudflare Pages / `http.server`), cập nhật `web_app/README.md` | P2 |

## Scope & Constraints

- Frontend giữ thuần `HTML/CSS/Vanilla JS` + `three@0.180.0` (không `npm`/bundler).
- Local server chỉ dùng Python standard library (tương thích Python 3.9–3.13+, không dùng `cgi`).
- Không sửa `web_app/backend/server.py`, không thêm database/auth/cloud sync, không lưu file `.obj`/`.ply`.
- Thêm `web_app/saved_artifacts/` vào `.gitignore`.

## Phases

| # | Phase | Status |
|---|---|---|
| 1 | [Phase 1: Local Python Server & Storage API](./phase-01-start.md) | Pending |
| 2 | [Phase 2: Studio/Editor Hooks & Frontend Library UI](./phase-02-frontend-library-ui.md) | Pending |
| 3 | [Phase 3: Docs, Full Test Suite & Verification](./phase-03-docs-and-verification.md) | Pending |

## Success Criteria

- [ ] `python web_app/local_app.py` chạy trực tiếp không cần cài thêm thư viện và phục vụ `http://localhost:5500` cùng `/api/library`.
- [ ] `web_app/saved_artifacts/` nằm trong `.gitignore`.
- [ ] Lưu 1 model TRELLIS và 1 khối chóp 4 mặt 0đ GPU, tắt và bật lại server/trình duyệt, mở lại cả 2 khôi phục đúng kích thước mm (không nhân đôi transform) và khôi phục đủ ảnh gốc + 4 góc + thanh trượt cho khối 0đ GPU.
- [ ] Các thao tác Cập nhật bản lưu, Lưu bản mới, Đổi tên/ghi chú, Xóa hoạt động chính xác trên đĩa.
- [ ] Mở bằng `python -m http.server 5500 -d web_app/frontend` không có lỗi console.
- [ ] `python -m unittest tests/test_local_app.py`, `node --test`, `node --check`, `py_compile` đều pass.

<!-- slug: local-artifact-library -->
