---
title: "Static Garment-to-3D Human Pipeline: Hướng 1 (Hunyuan3D-2) vs Hướng 3 (Multi-View TRELLIS)"
status: pending
mode: two
created: 2026-12-15
---

# Plan: Static Garment-to-3D Human (`Ảnh quần áo -> Mô hình 3D tĩnh Người thật mặc đồ`)

## 1. Objective & Outcome
- **Outcome:** Người dùng chỉ cần chọn mẫu người (**Nam** `male_apose.png` hoặc **Nữ** `female_apose.png`, **không cần up ảnh người**) và upload **1 ảnh quần áo bất kỳ** → hệ thống Colab L4 (24 GB VRAM) tự động thử đồ 2D sắc nét bằng **FASHN VTON v1.5**, sau đó dựng thành **1 mô hình 3D tĩnh `.glb`** hiển thị được trong **Studio 3D** của `web_app` (mặt rõ, tay đầy đặn, nếp áo & hoa văn khớp ảnh thử đồ).
- **Out of Scope:** Gắn xương (Blender rigging), retargeting animation UAL, xuất VRM Humanoid cho Unity, tạo video AI (`comfy_character_pipeline/`).
- **Constraints:**
  - Chạy trọn vẹn trong giới hạn **Colab L4 (24 GB VRAM)**; không đòi A100 80GB.
  - Giữ nguyên cấu trúc giao diện tĩnh Vanilla JS + `three@0.180.0` của `web_app/frontend/`.
  - Ghi rõ điều khoản giấy phép (**Hunyuan3D Community License** cho Hướng 1 vs **MIT** cho Hướng 3 `TRELLIS`).
- **Done means:**
  1. Có notebook / script Colab chạy 1-click nhận `MODEL_GENDER` (`female` | `male`) + `garment.png` → xuất đồng thời `char_tryon.png` và file `.glb` tĩnh.
  2. Chạy thử thực tế trên cùng ảnh [sample_aodai_garment.png](file:///d:/Thu_muc_C/TRELLIS/character_pipeline/assets/templates/sample_aodai_garment.png) + [female_apose.png](file:///d:/Thu_muc_C/TRELLIS/character_pipeline/assets/templates/female_apose.png) cho cả **Hướng 1 (`Hunyuan3D-2`)** và **Hướng 3 (`Multi-view TRELLIS`)**, chụp/xem ảnh kết quả từ 3 góc (`front`, `side`, `back`) và đo dung lượng + VRAM + thời gian chạy.
  3. Tích hợp luồng thắng cuộc (hoặc chọn mode trong `web_app/backend/server.py` + nút **Thử đồ 3D tĩnh** trên `web_app/frontend/`), toàn bộ `unittest` & `node --test` đạt `100%`.

---

## 2. So sánh 2 Hướng (Trade-offs)

| Tiêu chí | Hướng 1: `FASHN VTON → Hunyuan3D-2 / 2.1` | Hướng 3: `FASHN VTON → Multi-view + TRELLIS` |
|---|---|---|
| **Kiến trúc** | `run_tryon.py` → `Hunyuan3D-DiT` (Shape ~6GB) → `Hunyuan3D-Paint` (PBR Texture ~16–24GB) | `run_tryon.py` → `Zero123++ / MV-Adapter` (sinh 4 góc) → `TrellisImageTo3DPipeline.run_multi_image` (`simplify=0.88`, `texture_size=2048`) |
| **Chất lượng bề mặt & Vải** | Cao hơn rõ rệt về độ nét texture PBR (albedo/roughness) và khối 3D tĩnh | Khắc phục được tay mỏng/dẹt của 1-ảnh nhờ 4 góc, tận dụng đúng GPU TRELLIS có sẵn |
| **Giả định dễ gãy nhất** | `Hunyuan3D-Paint` trên L4 24GB có thể OOM nếu bật độ phân giải texture cao cùng lúc với shape model | Model sinh góc nhìn phụ (`Zero123++`) dễ bị lệch khuôn mặt hoặc vẽ sai hoa văn mặt sau làm `TRELLIS` bị bóng ma |
| **Thời gian chạy / áo (L4)** | ~90–150 giây (nếu offload shape trước khi chạy paint) | ~60–110 giây (tận dụng `pipeline` TRELLIS đã nạp sẵn) |
| **Bản quyền** | Tencent Hunyuan 3D Community License (cần kiểm tra điều khoản thương mại) | MIT (`TRELLIS`) + Apache 2.0 (`FASHN VTON`) — sạch hoàn toàn |

**Khuyến nghị mặc định:** Triển khai **cả hai** trên 1 benchmark Colab dùng chung Pha 1 (`FASHN VTON`), ưu tiên chốt **Hướng 1** nếu `Hunyuan3D-2` chạy vừa L4 24GB và cho khuôn mặt/tà áo sạch hơn; chọn **Hướng 3** nếu cần giấy phép MIT 100% hoặc tận dụng lại backend `TRELLIS` đang chạy sẵn trên `web_app/backend/server.py`.

---

## 3. Lộ trình thực hiện (Phases)

| Phase | Tên | Mục tiêu chính | File |
|---|---|---|---|
| **01** | Pha dùng chung: Try-On + Chuẩn bị ảnh nền sạch | Chuẩn hóa `run_tryon_static.py` dùng `male_apose.png` / `female_apose.png`, tự crop & kiểm tra độ phân giải trước khi dựng 3D | [phase-01-shared-tryon-and-colab-runner.md](./phase-01-shared-tryon-and-colab-runner.md) |
| **02** | Hướng 1: `Hunyuan3D-2 / 2.1` trên Colab L4 | Cài & chạy `Hunyuan3D-2` (offload từng bước giữ VRAM < 22GB), xuất `static_hunyuan.glb` + render 3 góc kiểm chứng | [phase-02-approach-a-hunyuan3d.md](./phase-02-approach-a-hunyuan3d.md) |
| **03** | Hướng 3: `Multi-view TRELLIS` & Tích hợp Web | Sinh multi-view + `run_multi_image(simplify=0.88, texture_size=2048)` → `static_trellis_mv.glb`, so sánh đối chiếu với Hướng 1 và nối backend/frontend `web_app` | [phase-03-approach-b-trellis-multiview-and-web.md](./phase-03-approach-b-trellis-multiview-and-web.md) |
