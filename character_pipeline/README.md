# Character Packaging & Video-Driven Animation Pipeline (R&D Open-Source)

Quy trình R&D độc lập (100% mã nguồn mở, không phụ thuộc bên thứ ba, tách biệt hoàn toàn khỏi `web_app/`) dùng để:
1. Tạo **Canonical Base Body** từ **MPFB2 (CC0)** chuẩn **VRM 1.0 Humanoid** (đủ xương cơ thể + 30 xương ngón tay + shapekeys mặt `blinkLeft`, `blinkRight`, `aa`, `jawOpen`, ...).
2. Đóng gói **Trang phục modular có thể hoán đổi** (`ao_dai`, `vest`, ...) vào chung `.vrm` / `.glb` bằng Blender Headless `Data Transfer` (chép weight) + `Mask` (ẩn phần da bị che dưới áo để tránh xuyên/clipping khi giơ tay).
3. Trích xuất chuyển động từ video người thật bằng **MediaPipe Holistic** hoặc **GVHMR** + **Audio WAV lip-sync** + lọc rung **OneEuroFilter** → xuất `motion.json` + `.bvh` (chỉ lưu góc xoay khớp, tuyệt đối không phân phối mesh SMPL/SMPL-X).
4. Retarget chuyển động, chọn trang phục mục tiêu, render nền trong suốt qua **Blender EEVEE** (kèm Depth pass tùy chọn) và ghép lên video nền thật bằng **FFmpeg** hoặc mở bằng **ComfyUI** (`comfy_workflows/relight_composite_template.json`).

---

## Cấu trúc thư mục

- `schema.py`: Hằng số xương VRM 1.0 (17 required + 8 optional + 30 finger bones), biểu cảm mặt, và bộ kiểm tra bản quyền (`validate_license_safe_manifest`, `validate_motion_payload`).
- `packaging.py`: Parser tham số đóng gói trang phục/mask và trình tạo `.manifest.json`.
- `motion_math.py`: Phép toán Quaternion, chuyển đổi Y-up ↔ Blender Z-up, bộ lọc mượt `OneEuroFilter`, đổi MediaPipe landmarks / SMPL pose → VRM quaternions, và phân tích WAV lip-sync.
- `bvh_writer.py`: Xuất `motion.json` sang định dạng `.bvh` chuẩn.
- `render_utils.py`: Chọn trang phục hiển thị (`outfit_<name>` + `Mask_<group>`), cấu hình EEVEE RGBA, và dựng lệnh FFmpeg composite.
- `scripts/`:
  - `setup_blender_colab.sh`: Cài Blender 4.2 LTS + FFmpeg + MPFB2 + VRM-Addon-for-Blender + MediaPipe trên Colab/Ubuntu.
  - `build_canonical_base.py`: Tạo `canonical_base.blend`.
  - `build_sample_outfits.py`: Tạo `ao_dai_sample.glb` & `vest_sample.glb` khớp T-pose MPFB2.
  - `package_character.py`: Đóng gói nhân vật (base + `--head` tùy chọn + nhiều `--outfit` + `--stress-test`) ra `.vrm` & `.glb`.
  - `extract_motion.py`: Trích xuất chuyển động từ video thật (`--backend mediapipe|gvhmr`) + audio thành `motion.json` / `.bvh`.
  - `retarget_and_render.py`: Chọn trang phục (`--outfit`), gắn `motion.json`, render EEVEE RGBA và ghép vào `--bg-video` bằng FFmpeg.
- `colab_pipeline.ipynb`: Notebook Colab chạy trọn bộ PoC 4 bước.
- `comfy_workflows/relight_composite_template.json`: Workflow mẫu cho ComfyUI khi cần relight nâng cao.

---

## Chạy kiểm thử unit test (Local Windows/Linux — không cần Blender)

```bash
python -m unittest tests/test_character_pipeline.py -v
```

## Quy trình chạy đầy đủ trên Linux / Google Colab (có Blender 4.2 + FFmpeg)

```bash
# 1. Cài đặt môi trường
bash character_pipeline/scripts/setup_blender_colab.sh

# 2. Tạo canonical base & 2 mẫu trang phục
blender -b --python character_pipeline/scripts/build_canonical_base.py -- \
  --out character_pipeline/assets/canonical_base.blend

blender -b --python character_pipeline/scripts/build_sample_outfits.py -- \
  --out-dir character_pipeline/assets/outfits

# 3. Đóng gói nhân vật đa trang phục + kiểm tra stress-test giơ tay 90-150°
blender -b --python character_pipeline/scripts/package_character.py -- \
  --base character_pipeline/assets/canonical_base.blend \
  --outfit ao_dai=character_pipeline/assets/outfits/ao_dai_sample.glb \
  --outfit vest=character_pipeline/assets/outfits/vest_sample.glb \
  --out-vrm character_pipeline/outputs/hero.vrm \
  --out-glb character_pipeline/outputs/hero.glb \
  --out-blend character_pipeline/outputs/hero.blend \
  --stress-test

# 4. Trích xuất cử chỉ từ video người thật
python character_pipeline/scripts/extract_motion.py \
  --video /path/to/actor.mp4 \
  --backend mediapipe \
  --out-motion character_pipeline/outputs/motion.json \
  --out-bvh character_pipeline/outputs/motion.bvh

# 5. Render trang phục `ao_dai` hoặc `vest` & ghép lên video nền
# (khuyên dùng hero.blend để giữ nguyên modifier Mask_* chuyển trang phục không phá hủy)
blender -b --python character_pipeline/scripts/retarget_and_render.py -- \
  --character character_pipeline/outputs/hero.blend \
  --motion character_pipeline/outputs/motion.json \
  --outfit ao_dai \
  --bg-video /path/to/background.mp4 \
  --out-video character_pipeline/outputs/composite_ao_dai.mp4
```

## Quy tắc bản quyền (Guardrail bắt buộc)

- Tài sản `.vrm`/`.glb` đầu ra **chỉ** dùng hình học **MPFB2 (CC0)** hoặc asset 3D nội bộ tự dựng (`custom_cc0`, `artist_original`).
- Tuyệt đối không gắn mesh `SMPL` / `SMPL-X` vào nhân vật xuất bản (pipeline kiểm tra và chặn ngay từ `schema.py` & `packaging.py`). Các mô hình mocap (`MediaPipe`, `GVHMR`) chỉ được phép trích xuất góc xoay khớp (`rotations`) và trọng số biểu cảm (`expressions`).
