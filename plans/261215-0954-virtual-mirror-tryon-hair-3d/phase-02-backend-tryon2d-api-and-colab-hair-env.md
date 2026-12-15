---
phase: 2
title: "Backend TryOn2D API and Colab Hair Env"
status: completed
priority: P1
effort: "4h"
dependencies: [1]
---

# Phase 2: Backend TryOn2D API and Colab Hair Env

## Goal
Mở rộng `web_app/backend/server.py` và `web_app/colab_backend.ipynb` để phục vụ endpoint thử đồ + thay tóc 2D (`POST /tryon-2d`), hỗ trợ truyền ảnh người thật + preset tóc, giữ nguyên tương thích 100% với luồng dựng 3D (`POST /jobs`).

## Files to Create / Modify
- Modify: `web_app/backend/server.py`
- Modify: `web_app/colab_backend.ipynb`
- Modify: `tests/test_web_api.py`

## Implementation Steps
1. Trong `web_app/backend/server.py`, thêm:
   - `GET /hair-presets`: trả danh sách preset tóc từ `character_pipeline/assets/hair_presets/manifest.json` (fallback an toàn nếu thiếu ảnh).
   - `POST /tryon-2d`: nhận `person_image` (tùy chọn — fallback sang `female_apose.png` / `male_apose.png` theo `model_gender`), `garment_image`, `hair_id` (`keep` mặc định), `garment_category` (`one-pieces`/`tops`/`bottoms`), `seed`.
   - Quản lý tài nguyên & TTL: lưu kết quả tạm vào `OUTPUT_ROOT / f"mirror_{id}"`, tái sử dụng `_cleanup_expired_jobs` hoặc TTL dọn ảnh sau 60 phút để không rò ảnh camera của khách; trả `{"mirror_id", "image_url": "/tryon-2d/{id}/image", "rgba_url": "/tryon-2d/{id}/rgba", "hair_id", "elapsed_s"}`.
   - Đảm bảo chạy tuần tự trên L4: gọi `HAIRFAST_PYTHON` (`/content/miniconda3/envs/hairfast/bin/python`) xong mới chạy `_run_fashn_tryon_image` và `torch.cuda.empty_cache()`.
2. Cho phép `POST /jobs` (tùy chọn nâng cao 3D) nhận thêm `dressed_image` hoặc `mirror_id` (khi `garment_mode=trellis_mv` / `hunyuan`) để **bỏ qua bước FASHN VTON lặp lại**, dựng 3D trực tiếp từ ảnh 2D đã thử vừa tạo.
3. Cập nhật `web_app/colab_backend.ipynb` Cell 3: bổ sung khối `ENABLE_HAIR_TRANSFER = False` (cài repo `AIRI-Institute/HairFastGAN` + checkpoint vào `/content/miniconda3/envs/hairfast` và đặt `env.setdefault("HAIRFAST_PYTHON", ...)`), hoàn toàn không ảnh hưởng thời gian khởi động mặc định khi tắt.
4. Bổ sung test trong `tests/test_web_api.py`: mock `virtual_mirror_2d`, kiểm tra `GET /hair-presets`, `POST /tryon-2d` (có upload `person_image` + `hair_id` + validation 400 cho `hair_id` sai), và `POST /jobs` dùng `mirror_id` để dựng tiếp 3D.

## Todo
- [x] Thêm `GET /hair-presets` và `POST /tryon-2d` vào `web_app/backend/server.py`
- [x] Hỗ trợ `mirror_id` bypass VTON khi đẩy tiếp sang 3D ở `POST /jobs`
- [x] Cập nhật `web_app/colab_backend.ipynb` cài env `hairfast` khi bật cờ
- [x] Bổ sung và verify `tests/test_web_api.py`

## Verification
```powershell
python -m py_compile web_app/backend/server.py character_pipeline/virtual_mirror_2d.py
# Trên Colab / env có torch:
python -m pytest tests/test_web_api.py -v
```
