# ComfyUI Photorealistic Character Video Pipeline (Method A)

Pipeline R&D **100% mã nguồn mở, an toàn thương mại (Apache 2.0 / MIT)** chạy trên **Google Colab Pro (L4 24GB)** hoặc GPU 24GB tự host, thay thế render manơcanh 3D thô bằng **Video Diffusion + Virtual Try-On**:

1. **Stage 1 — Thay trang phục thật (`FASHN VTON v1.5`, Apache 2.0):**
   Nhận 1 ảnh nhân vật gốc + ảnh trang phục (`ao_dai`, `vest`) → tạo ra ảnh nhân vật mặc đồ mới giữ đúng khuôn mặt, tóc, da và nếp vải thật.
2. **Stage 2 — Diễn hoạt cử chỉ, ngón tay & biểu cảm (`ComfyUI + Wan2.2-Animate-14B FP8 + DWPose`):**
   Trích xuất bộ khung toàn thân + 21 khớp tay + khuôn mặt bằng DWPose từ `actor.mp4`, chạy `Wan2_2-Animate-14B_fp8_e4m3fn_scaled_KJ.safetensors` kèm CPU offloading & chia cửa sổ 81 frame cho GPU 24GB VRAM.
3. **Stage 3 — Tách nền sạch & ghép video nền (`BiRefNet + FFmpeg`):**
   Tách nền từng frame bằng `ZhengPeng7/BiRefNet` (MIT) → ghép đè lên `bg.mp4` kèm âm thanh gốc từ `actor.mp4`.

---

## Cấu trúc thư mục

- `schema.py`: Registry model thương mại & rào chắn bản quyền (chặn `CatVTON`, `IDM-VTON`, `FitDiT`, `SMPL-X` trừ khi truyền `--allow-noncommercial`), kiểm tra cấu hình 24GB (`width`/`height` chia hết cho 16, `chunk_frames <= 81`).
- `chunking.py`: Chia video dài (>81 frames) thành các chunk có overlap (`plan_frame_chunks`) và kiểm tra ngân sách pixel-frame 24GB VRAM.
- `tryon_utils.py`: Parse `--garment name=path[:category]`, tự nhận diện `one-pieces`/`tops`/`bottoms` (hỗ trợ đường dẫn Windows) và xuất `tryon_manifest.json`.
- `workflow_builder.py` & `workflows/wan22_animate_fp8_template.json`: Sinh prompt ComfyUI API động theo chunk và validate toàn vẹn đồ thị node.
- `composite_utils.py`: Dựng lệnh FFmpeg overlay RGBA / chromakey + mux âm thanh.
- `scripts/`:
  - `setup_comfy_colab.sh`: Cài ComfyUI, `ComfyUI-WanVideoWrapper`, `ComfyUI-VideoHelperSuite`, `comfyui_controlnet_aux`, `ComfyUI-RMBG`, `fashn-vton-1.5` và tải weights FP8 trên Colab L4.
  - `run_tryon.py`: CLI Stage 1 (hỗ trợ `--dry-run` để kiểm tra offline).
  - `run_animate.py`: CLI Stage 2 giao tiếp ComfyUI API (`/prompt` + `/history`) + nối chunk FFmpeg (hỗ trợ `--dump-prompt` để kiểm thử offline).
  - `run_composite.py`: CLI Stage 3 tách nền BiRefNet (hoặc `--matte-backend chromakey`) + ghép FFmpeg.
- `colab_comfy_character.ipynb`: Notebook Colab L4 24GB chạy trọn bộ 4 cell.

---

## Kiểm thử trên máy Local (không cần GPU)

```bash
python -m unittest discover -s tests -p "test_comfy_character_pipeline.py" -v
```

## Ghi chú mở rộng

- **Nối thêm Lip-Sync chuẩn từng âm tiết:** Có thể chèn `LatentSync` sau đầu ra Stage 2 (`animated_<outfit>.mp4`) trước khi chạy `run_composite.py` nếu cần khớp khẩu hình nói tiếng Việt sát tuyệt đối.
- **Giữ pipeline 3D cũ:** `character_pipeline/` (Blender + MPFB2 + VRM) vẫn được giữ nguyên độc lập nếu sau này cần xuất `.vrm`/`.glb` tương tác xoay 360° trên web.
