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

## Guide character (hướng dẫn viên 3D)

Nhân vật guide là pipeline riêng, dùng MPFB2/MakeHuman CC0, hai outfit MHCLO,
bốn action Humanoid, GLB/VRM và panel three.js. Tài sản tải về không commit;
nguồn và license nằm trong `assets/guide/LICENSES.md`.

### Build trên Google Colab

Máy Windows không tương thích với instruction set của Blender cục bộ có thể build
trên Colab bằng notebook `colab_guide_character.ipynb`:

1. Chạy `scripts/make-guide-colab-bundle.ps1` trong PowerShell tại repo.
2. Mở notebook Colab, upload `outputs/guide/guide-colab-source.zip`, rồi chạy các cell theo thứ tự.
3. Notebook tải các pack MakeHuman CC0, cài Blender 4.2/MPFB2/VRM, build và validate artifact.
4. Tải `guide-character-artifacts.zip` từ cell cuối; chép `guide.glb` vào `web_app/frontend/assets/guide/guide.glb`.

### Build thủ công

```bash
bash character_pipeline/scripts/setup_blender_colab.sh
bash character_pipeline/scripts/fetch_guide_assets.sh
blender -b -P character_pipeline/scripts/build_guide_character.py -- --out-dir character_pipeline/outputs/guide
blender -b -P character_pipeline/scripts/retarget_guide_animations.py -- --in character_pipeline/outputs/guide/guide_base.blend --out character_pipeline/outputs/guide/guide_animated.blend
blender -b -P character_pipeline/scripts/export_guide.py -- --in character_pipeline/outputs/guide/guide_animated.blend --out-dir character_pipeline/outputs/guide
blender -b -P character_pipeline/scripts/validate_guide.py -- --blend character_pipeline/outputs/guide/guide_animated.blend --glb character_pipeline/outputs/guide/guide.glb --vrm character_pipeline/outputs/guide/guide.vrm --report character_pipeline/outputs/guide/validate_report.json
```

Quaternius UAL là nguồn CC0 tùy chọn cho retarget. Nếu không tải được archive hoặc
không có clip phù hợp, pipeline tự tạo các action CC0 trong
`procedural_gestures.py`. Không dùng mocap/video.

### Dùng trên web và Unity

- Chạy `python web_app/local_app.py`, cuộn tới “3. Hướng dẫn viên 3D”:
  - Chọn **Áo dài** / **Vest** (đã giữ đủ bắp tay và giày), hoặc **Áp ảnh vải / áo** để phủ họa tiết tức thì (0 GPU) với tùy chọn cắt tâm 60%, lặp UV `1–8x` và màu pha.
  - Bấm chọn **16 clip mocap thật** từ `UAL1_Standard.glb` hoặc ghép **Playlist** chạy nối tiếp nhiều hành động.
  - Bấm **Mở .glb từ máy** để xem trực tiếp các model custom đã rig (ví dụ từ Mixamo).
- Unity: cài UniVRM, kéo `guide.vrm` vào Assets và dùng prefab được import; VRM chứa mapping Humanoid. Với `guide_nodraco.glb`, dùng glTFast để import mesh/skinning/animation. Dùng VRM khi cần Avatar Humanoid trực tiếp.
- Khi tự đổi outfit trong Unity, bật một trong `Outfit_vest`/`Outfit_aodai` và ẩn `Body_covered`.

### Phương án 3 — Đồ dáng lạ (`colab_custom_outfit_3d.ipynb`: FASHN VTON -> TRELLIS -> Mixamo)

Khi cần tạo trang phục có phom cắt may hoàn toàn khác (quân phục, cổ trang, áo khoác…), chạy `character_pipeline/colab_custom_outfit_3d.ipynb` trên Colab GPU để mặc ảnh đồ lên ảnh người mẫu A-pose bằng FASHN VTON -> xuất `custom_character_static.glb` bằng TRELLIS -> kéo lên `mixamo.com` gắn xương trong ~1 phút rồi mở lại trên web hoặc Unity.

### Hướng 2 — Nạp chuyển động thật từ video (`colab_gvhmr_guide.ipynb` + `--motion`)

Để giữ nguyên nhân vật thay đồ (`Outfit_vest`, `Outfit_aodai`) nhưng thay chuyển động cứng bằng clip quay từ người thật:

- Mở `character_pipeline/colab_gvhmr_guide.ipynb` trên Google Colab (chạy tuần tự Cell 1 -> Cell 5):
  - Mặc định chạy `extract_motion.py --backend mediapipe` đã bật **khóa góc khớp sinh học** và mặc định giữ bàn tay tự nhiên (`sanitize_motion_frames`).
  - Hoặc bật `USE_GVHMR = True` (khi đã đặt `SMPLX_NEUTRAL.npz` và `SMPL_NEUTRAL.pkl` vào `/content/GVHMR/inputs/checkpoints/body_models/`) để tách dáng 3D bằng **GVHMR** rồi nạp trực tiếp qua `--motion <clip>=actor_motion.json` vào `retarget_guide_animations.py`.
