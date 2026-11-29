# Image to 3D Workbench

Workbench nội bộ dùng HTML/CSS/Vanilla JS + Three.js ở trình duyệt, FastAPI + TRELLIS trên Colab L4. Nhánh triển khai: `codex/3d-workbench-upgrade` (tạo từ `feat`). Các công cụ ảnh, primitive, Studio và Mesh Doctor cơ bản chạy local; **generation và tách nền tự động cần Colab**. Mã lõi TRELLIS được giữ nguyên.

## Chạy local và Colab

Nếu máy **chưa có repo**, mở PowerShell tại thư mục muốn chứa dự án:

```powershell
git clone --branch codex/3d-workbench-upgrade --single-branch https://github.com/truong-newbie/image-to-3d-web.git
cd image-to-3d-web
python -m http.server 5500 --directory web_app/frontend
```

Nếu **đã có repo** như máy hiện tại, mở PowerShell:

```powershell
cd D:\python\image-to-3d-web
git fetch origin
git switch codex/3d-workbench-upgrade
git pull --ff-only
python -m http.server 5500 --directory web_app/frontend
```

Nếu Windows nhận `py` thay vì `python`, dùng `py -m http.server 5500 --directory web_app/frontend`. Giữ cửa sổ PowerShell mở; nhấn Ctrl+C để dừng server. Mở `http://localhost:5500` trong trình duyệt. Chỉ phần frontend đang chạy local; tạo mô hình bằng TRELLIS cần backend Colab.

Trên Colab, mở [notebook đúng nhánh](https://colab.research.google.com/github/truong-newbie/image-to-3d-web/blob/codex/3d-workbench-upgrade/web_app/colab_backend.ipynb), chọn **Runtime → Change runtime type → L4 GPU**. Với runtime mới, chạy Cell 1 → 2 → 3 theo thứ tự; Cell 2 cài môi trường có thể mất nhiều phút. Cell 1 clone đúng nhánh; Cell 3 fetch/checkout nhánh rồi in commit đang chạy và link `https://...trycloudflare.com`. Dán **link API từ Cell 3** vào web và bấm **Kiểm tra**. Link trang notebook không phải link API. Cell 4 là smoke test inference thật, có tiêu tốn compute units.

Khi chỉ cập nhật mã mà **runtime Colab còn hoạt động**, chạy lại **Cell 3** để fetch commit mới và khởi động lại API; không cần cài lại ở Cell 2. Khi runtime đã ngắt/mất môi trường, chạy lại Cell 1 → 2 → 3. Mỗi lần Cell 3 tạo Quick Tunnel mới, dán lại link API mới vào web. Cell 3 thử lại Quick Tunnel tối đa 3 lần khi việc cấp link lỗi. Queue browser không giữ GPU sống. Chỉ job đã được upload và backend xác nhận mới tiếp tục chạy nếu đóng tab trong khi Colab vẫn hoạt động.

## Generation Queue

1. Chọn nhiều ảnh. Với nhiều góc cùng một hiện vật chọn **Gộp nhiều góc** (tối đa 12 ảnh/job); với nhiều hiện vật chọn **Chuyển hàng loạt** để tạo một job/ảnh.
2. Dùng Crop hoặc Image Editor, đặt tên và cấu hình Seed, Best-of-N, Texture, Simplify, sampler params nếu cần. Preset Fast/High Quality là cấu hình thử nghiệm, không bảo đảm chất lượng cao hơn; Balanced để TRELLIS dùng mặc định model.
3. Bấm **Thêm vào hàng đợi** để lưu job, hoặc **Process** để thêm và chạy. Có thể kéo thả đổi thứ tự job pending, sửa cấu hình trước upload, duplicate, hủy job chưa chạy, pause/resume, retry lỗi, thêm job khi queue đang chạy.
4. Queue lưu ảnh Blob và metadata trong IndexedDB. Reload web sẽ đối chiếu job với backend, không tự chạy lại job đã hoàn thành. Backend chỉ chạy một inference worker. Frontend gửi theo sức chứa 8 job chờ của backend; danh sách local có thể dài hơn.
5. Job hoàn thành **không tự ghi đè Studio**. Bấm **Mở Studio**, **Tải GLB**, **Lưu output local**, hoặc **Batch Export ZIP**. Mỗi job có thời gian giữ kết quả 1–24 giờ trên backend; tải hoặc lưu local trước khi hết hạn. Khi runtime Colab mất, file backend cũng mất trừ khi đã tải/lưu local.

Các trạng thái hiển thị là bước thực tế do API báo; không có phần trăm giả. Pause chỉ ngừng gửi job tiếp theo, không ngắt inference hiện hành. Hủy trên backend chỉ dành cho job còn queued.

## Image Editor

- Crop hình chữ nhật và nắn bốn góc của chế độ dựng khối từ ảnh vẫn hoạt động.
- Tạo nhiều mask độc lập trên một ảnh. Rectangle, polygon (bấm đúp để khép), lasso, brush thêm/xóa, invert, feather, expand/shrink, undo/redo, zoom/pan. Xuất vùng thành PNG RGBA hoặc đưa từng mask vào queue. Ảnh gốc không bị sửa.
- **Tách nền tự động** gọi `rembg` đã có trong TRELLIS qua Colab; xem trước kết quả alpha, bấm áp rồi chỉnh tay. Endpoint dùng cùng phiên rembg, có thể đợi khi inference đang chạy.
- Image Enhancement dùng Canvas: brightness, contrast, gamma, saturation, white balance, sharpen, resize, rotate, flip; xem Before/After. Crop/mask và enhancement được snapshot vào file PNG của job. Mỗi ảnh có thể gắn nhãn góc Front/Back/Left/Right/Top/Bottom và kéo thả đổi thứ tự.

## 3D Studio

- Bố cục workbench: menu Workspace ở trái; danh sách Scene Objects ngay dưới menu; ảnh tham chiếu cạnh viewport; Properties bên phải; Generation Queue phía dưới. **Generate** và **Image Editor** mở bảng công cụ ảnh dạng ngăn kéo, đóng bằng `×` hoặc Escape. **File** chứa Save/Open Project và Export Scene GLB; **Projects** mở cùng menu này.
- Chọn ảnh tham chiếu ở khung bên trái để xem cạnh mô hình. Tùy chọn **Phủ ảnh lên viewport** trong nhóm *Ảnh tham chiếu & Đo đạc* mới hiển thị overlay; Split View vẫn dùng được khi cần.
- Mở nhiều GLB, thêm kết quả queue hoặc tạo Box/Cylinder/Sphere/Plane/Cone/Torus/Lathe tại trình duyệt. Frame/frustum/box từ ảnh ở luồng dựng khối cũ vẫn dùng được. Outliner chọn nhiều object (Ctrl+click), đổi tên, ẩn, khóa, duplicate, delete, group/ungroup, isolate, focus.
- Translate/rotate/scale bằng gizmo hoặc ô số; local/world, grid/rotation snap, auto center, drop to ground, align, reset transform. Kích thước UI và vị trí nhập theo **mm**, glTF dùng **mét**. Reference Scale: chọn hai điểm trên mesh rồi nhập khoảng cách thật.
- Plane Cut có preview clipping và **Apply tạo geometry thật**; giữ phía dương/âm hoặc tách đôi. Cap chỉ dùng cho mesh kín, đơn giản/convex. Box Crop giữ phần trong sáu mặt phẳng và cập nhật geometry thật. Face click, box và lasso chọn faces; Vertex/Edge click chọn và tô sáng phần tử gần điểm bấm để xem vị trí/chiều dài, chưa chỉnh sửa topology ở mức Vertex/Edge. Có thể xóa faces hoặc chọn connected component trong danh sách. Undo/Redo dùng các snapshot tham chiếu geometry với giới hạn 30 bước.
- Reference image overlay/split, opacity, camera perspective/orthographic, sáu view, texture/solid/wireframe/normal/x-ray, grid, fullscreen, đo bounding box, distance, angle và area. Mesh Doctor báo lỗi đo được, không chấm điểm chất lượng giả.
- Material editor hỗ trợ màu, roughness, metalness, opacity, preset trực quan và texture ảnh; Box primitive có thể áp texture từng mặt. Planar projection tạo UV mới theo trục local X/Y/Z trên toàn mesh đã chọn; có thể giới hạn cạnh dài texture xuống 512/1024/2048px. Sculpt Smooth/Inflate/Deflate/Flatten/Grab có giới hạn 50.000 vertices/mesh; Grab kéo khi con trỏ còn chạm bề mặt mesh.

**Phím tắt:** Ctrl+Z undo; Ctrl+Y hoặc Ctrl+Shift+Z redo; W/E/R move/rotate/scale; Delete xóa object; F focus; Escape bỏ công cụ. Phím tắt không chạy khi đang nhập.

## Mesh Doctor và export

Inspect: vertices/faces, components, boundary/non-manifold edges, watertight, degenerate/duplicate faces, winding conflicts, UV/texture, area và volume khi mesh kín. Repair cơ bản: normals, degenerate/duplicate faces, merge vertices có xét UV seam, vá lỗ nhỏ phẳng và convex, Laplacian/Taubin smooth, simplify. Các nút repair mặc định tạo bản sao; có thể tắt tùy chọn này và dùng Undo để quay lại. Simplify hỗ trợ reduction % hoặc target faces gần đúng; luôn tạo bản copy đặt cạnh bản gốc trong cùng viewport/camera, giới hạn 20.000 faces/mesh để tránh treo UI. Dung lượng file thực tế hiển thị sau khi export. Các thao tác này không đảm bảo biến mesh thành watertight hoặc giữ texture hoàn hảo; nên kiểm tra bản xuất.

**Export Scene GLB** lưu cả scene, vật liệu, texture và transform. **Xuất object đã chọn** lưu một GLB. STL đã sửa đổi trục sang Z-up và tọa độ thành mm; STL không có texture. OBJ exporter hiện chỉ xuất mesh, **không có MTL/texture**. Gaussian PLY từ backend là dữ liệu TRELLIS gốc; cắt/sửa GLB không làm thay đổi PLY. Screenshot xuất PNG viewport.

**Save Project ZIP** chứa manifest JSON, ảnh gốc, mask, ảnh input job, output lấy được từ backend, và scene GLB đã chỉnh. ZIP đồng thời được lưu vào IndexedDB nếu còn dung lượng; dùng **Open Saved Local** hoặc **Open Project** để mở lại. File output chưa tải được sẽ được ghi cảnh báo trong manifest; cần tải trước khi Colab cleanup.

## Kiểm thử

```powershell
node --test web_app/tests/workbench.test.mjs
python -m py_compile web_app/backend/server.py
```

Browser smoke test dùng Chrome và `playwright-core` **chỉ cho kiểm thử** (không phải dependency runtime). Chạy static server trước, sau đó:

```powershell
node web_app/tests/browser_smoke.cjs <đường-dẫn-playwright-core> <đường-dẫn-chrome.exe>
```

Test này dùng mock API, kiểm tra 20 job, 429/retry, upload lỗi, reload queue, Studio, cut/undo và project ZIP. Để thử inference thật trên Colab sau Cell 3:

```bash
/content/miniconda3/envs/trellis/bin/python /content/TRELLIS/web_app/smoke_test.py --full
```

Không có phiên GPU trong môi trường local hiện tại nên inference TRELLIS và endpoint `rembg` trên Colab chưa được kiểm chứng tại đây.

## Giới hạn hiện tại

- Một ảnh đơn không tái dựng chính xác phần bị che hoặc kích thước thật; dùng nhiều góc và số đo thật.
- Cap theo fan cho mặt cắt convex; mesh lõm/phức tạp có thể cần sửa bằng Blender/Trimesh. Box Crop là giữ vùng trong hộp, chưa phải Boolean Difference.
- Chưa có chỉnh sửa Vertex/Edge ở mức topology, projection painting chỉ lên một vùng tùy ý, Boolean Union/Difference/Intersection và camera calibration tự động. Planar projection hiện áp lên toàn mesh và có thể làm mất UV cũ; nên tạo bản sao trước. Đây là các hạng mục cần kiểm chứng thêm về topology, UV và độ ổn định trước khi bật trong UI. Fill Small Holes chỉ hỗ trợ lỗ nhỏ phẳng và convex.
- Colab Quick Tunnel là link tạm, không bảo đảm uptime. Không có auth hay hệ thống hosting GPU liên tục.

Xem [kế hoạch](../docs/UPGRADE_PLAN.md), [kiến trúc](../docs/ARCHITECTURE.md), [tiến độ](../docs/TASKS.md) và [test plan](../docs/TEST_PLAN.md).
