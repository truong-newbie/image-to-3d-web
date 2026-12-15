---
title: "Gương Thử Đồ Ảo 2D + Thay Tóc Preset + Tùy Chọn Dựng 3D"
description: "Cho phép upload ảnh toàn thân hoặc chụp camera trực tiếp, chọn bộ kiểu tóc preset (HairFastGAN) + thay trang phục (FASHN VTON v1.5) ra ảnh 2D nhanh, kèm nút tùy chọn dựng tiếp mô hình 3D (.glb) qua Zero123++ + TRELLIS-MV."
status: completed
priority: P1
effort: "1d"
tags: [virtual-mirror, hairfastgan, fashn-vton, trellis, camera-kiosk]
created: 2026-12-15
---

# Gương Thử Đồ Ảo 2D + Thay Tóc Preset + Tùy Chọn Dựng 3D

## Brainstorm & Scope Summary

- **Outcome:** Người dùng chụp ảnh trực tiếp từ camera (khung căn dáng toàn thân + đếm ngược 3 giây) hoặc upload ảnh toàn thân -> chọn bộ kiểu tóc mẫu dựng sẵn + ảnh trang phục -> nhận ảnh 2D chân thực trong ~10–15s trên Colab L4 -> tùy chọn bấm dựng tiếp mô hình 3D (`.glb`) mở ngay trong `Studio 3D`.
- **Constraints:** 100% open-source trên Colab L4 (`24 GB VRAM`), tách env `hairfast` khỏi `trellis` để không xung đột thư viện, giải phóng VRAM tuần tự (`HairFastGAN -> empty_cache() -> FASHN VTON`), frontend giữ HTML/CSS/Vanilla JS + `three@0.180.0`, bảo vệ quyền riêng tư ảnh camera (xóa theo TTL / không lưu lâu dài).
- **Non-goals:** Không chạy try-on video live 30 FPS trên webcam, không gắn xương chuyển động (rigging) cho ảnh người thật vừa chụp, không hỗ trợ tải ảnh tóc tùy ý từ ngoài trong bản đầu (chỉ dùng bộ preset dựng sẵn để đảm bảo góc mặt chuẩn).
- **Acceptance Criteria:**
  1. CLI `character_pipeline/virtual_mirror_2d.py` hỗ trợ thay tóc từ catalog preset (`keep` + >= 5 preset) rồi mặc đồ `FASHN VTON`, pass toàn bộ `tests/test_virtual_mirror_2d.py`.
  2. Backend `POST /tryon-2d` trả ảnh 2D kết quả rõ mặt gốc và hỗ trợ đẩy tiếp ảnh đó sang `POST /jobs` (`garment_mode=trellis_mv` hoặc `hunyuan`) khi user bấm dựng 3D; `pytest tests/test_web_api.py` pass 100%.
  3. Web UI có khung chụp camera `getUserMedia` + chọn ảnh toàn thân + bộ chọn tóc preset + thử đồ 2D + nút "Dựng 3D từ ảnh này"; `node --test tests/*.test.mjs` và kiểm tra trình duyệt Chrome pass 0 console error.

## Architecture Flow

```mermaid
flowchart LR
    U["Ảnh toàn thân / Camera Kiosk (3:4)"] --> P1["Bước 1: Cắt vùng đầu + HairFastGAN (nếu chọn đổi tóc)"]
    H["Bộ Preset Tóc Mẫu (keep + 5–6 kiểu)"] --> P1
    P1 --> B["Ghép mềm đầu+tóc vào ảnh toàn thân"]
    G["Ảnh Quần / Áo"] --> VTON["Bước 2: FASHN VTON v1.5"]
    B --> VTON
    VTON --> M2D["Gương 2D (Ảnh kết quả ~10-15s)"]
    M2D -->|Tùy chọn| M3D["Bước 3: Zero123++ + TRELLIS-MV (POST /jobs)"]
    M3D --> S3D["2. Studio 3D (.glb)"]
```

## Extension Trace (Camera Snapshot vs Upload Ảnh vs Mẫu Sẵn)

- **Contract ổn định:** `POST /tryon-2d` nhận chung `person_image` (file PNG/JPG từ upload hoặc canvas chụp camera) + `garment_image` + `hair_id` + `category`.
- **Phần thay đổi theo biến thể:** Chỉ frontend chọn nguồn `personBlob` (file `<input>` hoặc `canvas.toBlob()` từ `getUserMedia`); backend và tầng 3D phía sau dùng chung hoàn toàn một luồng xử lý.

## Phases

| # | Phase | Status |
|---|-------|--------|
| 1 | [Hair Presets Catalog and 2D Virtual Mirror Pipeline](./phase-01-start.md) | Pending |
| 2 | [Backend TryOn2D API and Colab Hair Env](./phase-02-backend-tryon2d-api-and-colab-hair-env.md) | Pending |
| 3 | [Camera Kiosk and Virtual Mirror Web UI](./phase-03-camera-kiosk-and-virtual-mirror-web-ui.md) | Pending |

<!-- slug: virtual-mirror-tryon-hair-3d -->
