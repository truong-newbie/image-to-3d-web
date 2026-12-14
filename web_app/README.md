# TRELLIS Image-to-3D Web App

Ứng dụng web tối giản gồm:
- **Backend (`backend/server.py`)**: FastAPI chạy trên Google Colab (GPU L4), hỗ trợ **1 ảnh** và **nhiều ảnh** (`run_multi_image`), xuất 4 định dạng `.glb`, `.stl` (Z-up), `.obj`, `.ply`, kèm scale kích thước theo `height_mm`.
- **Frontend (`frontend/`)**: HTML/CSS/JS thuần + Three.js Studio, hỗ trợ 2 chế độ nhiều ảnh (**Gộp nhiều góc → 1 mô hình 3D** và **Chuyển hàng loạt → mỗi ảnh 1 file 3D**), chỉnh kích thước, di chuyển, xoay, co giãn, hoàn tác/làm lại và xuất GLB/STL đã sửa.

## 1. Chạy thử nhanh (Local + Colab L4)

### Backend trên Colab L4
1. Mở [notebook mới nhất từ nhánh feat trên GitHub](https://colab.research.google.com/github/truong-newbie/image-to-3d-web/blob/feat/web_app/colab_backend.ipynb), chọn **Runtime → Change runtime type → L4 GPU**. [Bản sao trên Drive](https://colab.research.google.com/drive/1ib6fQUhcnrAMB4Sw5LTjteyt1aAGy4X0) có thể chưa đồng bộ với repo.
2. Chạy **Cell 1 → Cell 2 → Cell 3**. Colab clone nhánh `feat` của `truong-newbie/image-to-3d-web`, in mã commit đang chạy và khởi động `web_app/backend/server.py`. Cell 3 chuyển sang nhánh `feat` rồi cập nhật mã; nếu cập nhật lỗi, cell dừng và báo lỗi.
3. Copy link `https://xxxx.trycloudflare.com` ở cuối Cell 3. Cell này kết thúc sau khi tunnel sẵn sàng; backend tiếp tục chạy trong phiên Colab.
4. Chạy **Cell 4** để thử một ảnh, nhiều góc, chế độ hàng loạt và tải GLB/STL/OBJ/PLY. Bước này chạy model thật nên có thể mất vài phút.

### Frontend trên máy bạn

**Cách 1 (Khuyên dùng — có Thư viện lưu hiện vật 3D trên ổ cứng):**
```sh
python web_app/local_app.py
```
Server dùng thuần thư viện chuẩn Python (không cần `pip install`), mở `http://localhost:5500` và lưu các hiện vật bạn chọn vào `web_app/saved_artifacts/` để lần sau xem lại, chỉnh sửa tiếp kích thước hoặc góc ảnh mà không phải tạo lại từ đầu.

### Hàng đợi và xuất Google Drive

- Với TRELLIS, chọn một bộ ảnh rồi bấm **Thêm vào hàng đợi tạo 3D**. Vùng chọn ảnh được dọn để chọn bộ tiếp theo; Studio vẫn dùng được khi Colab xử lý. Job hoàn tất tự chuyển sang mục **Đã hoàn thành**, có nút **Tải STL gốc** và **Mở 3D**. Web tải sẵn GLB khi Colab xuất xong mô hình, nên mở lại thường nhanh hơn. Trong hàng đợi, kéo thả để đổi thứ tự các job cùng nhóm chờ gửi hoặc chờ GPU; job đang chạy không thể đổi thứ tự. **Đổi tên** job cũng đặt tên file GLB/STL tải từ Colab hoặc xuất từ Studio/Drive theo đúng tên mới (kèm phần mở rộng). **Hủy** giữ bản ghi đã hủy trong danh sách; **Xóa** bỏ bản ghi và dọn file tạm trên Colab. Lệnh GPU đang chạy sẽ được dọn sau khi lượt xử lý hiện tại kết thúc. Job đã gửi được nhớ khi tải lại trang, nhưng ảnh còn chờ gửi trong tab sẽ mất nếu đóng/tải lại trang. Colab xử lý tuần tự và tự xóa kết quả sau khoảng 1 giờ. Sau khi cập nhật code, cần chạy lại Cell 3 trước khi dùng các nút quản lý job mới; thao tác này đặt lại trạng thái job trong phiên Colab.
- Nút **Xuất STL đã sửa (mm) lên Google Drive và lấy link** tải mô hình đang mở (gồm các chỉnh sửa, trục Z hướng lên, đơn vị mm) vào thư mục [3D_file](https://drive.google.com/drive/folders/1-xk7EOsu9Najo4EmppgutwuS9OzPJ1pm), bật quyền **bất kỳ ai có link đều xem/tải được**, rồi hiện link file để copy. Với job trong hàng đợi, bấm **Mở 3D** rồi bấm nút xuất Drive này.
- Để bật nút Drive: trong [Google Cloud Console](https://console.cloud.google.com/apis/credentials), tạo hoặc chọn project, bật **Google Drive API**, cấu hình OAuth consent screen (thêm tài khoản của bạn vào **Test users** nếu app ở chế độ Testing), tạo OAuth Client ID loại **Web application** và thêm `http://localhost:5500` vào **Authorized JavaScript origins**. Mở web bằng đúng địa chỉ `http://localhost:5500`, điền Client ID dạng `...apps.googleusercontent.com` ở **Cấu hình Google Drive**, rồi bấm nút xuất và đăng nhập Google. Client ID là cấu hình công khai, được lưu trong trình duyệt; access token chỉ giữ trong bộ nhớ của trang đến khi gần hết hạn. Trong thời gian đó, các lần xuất tiếp theo dùng lại token và không mở hộp chọn tài khoản; sau khi tải lại trang, Google chỉ hỏi lại nếu cần. Bấm **Đổi tài khoản Google** trong phần cấu hình nếu muốn chọn tài khoản khác. Tài khoản đăng nhập cần có quyền thêm file vào thư mục đích.

**Cách 2 (Web tĩnh thuần, không lưu ổ cứng):**
```sh
python -m http.server 5500 -d web_app/frontend
```
Mở `http://localhost:5500`, dán link `https://xxxx.trycloudflare.com` **do Cell 3 in ra** vào ô **Link API từ Cell 3** → **Kiểm tra** → chọn 1 hoặc nhiều ảnh → **Process**. Link trang notebook `colab.research.google.com/drive/...` không phải link API. Colab phải đang chạy để tạo mô hình mới; nút **Thử mẫu 3D**, **Mở GLB từ máy**, chế độ **Khối 3D từ ảnh mặt phẳng (0đ GPU)** và **Thư viện đã lưu** (khi chạy `local_app.py`) đều dùng được mà không cần Colab.

### Chỉnh sửa trong Studio & Xử lý ảnh bảo tàng

- **Hiện vật trong tủ kính (chế độ Vật thể 3D — TRELLIS):** Trước khi bấm **Process**, kéo 4 góc trên khung **Cắt vùng hiện vật** để cắt bỏ viền tủ kính, đế gỗ và nền thừa xung quanh vật thể. Nếu chọn nhiều ảnh, bấm vào từng ảnh thu nhỏ để cắt riêng từng góc trước khi gửi lên Colab. Khi gộp nhiều góc (`multi_view`), nên chụp góc chéo ~45° thấy rõ 2 mặt kề nhau và có thể chọn thuật toán **Multidiffusion** để gộp đều giữa các góc hơn.
- **Tranh phẳng, khối chóp 4 mặt & khối hộp 3D (chế độ 0đ GPU trên trình duyệt):** Chọn **Khối 3D từ ảnh mặt phẳng (0đ GPU)**, chọn mẫu phù hợp (`Tranh đóng khung`, `Khối chóp 4 mặt` hoặc `Khối hộp / Bia 3D`), bấm từng ảnh (tối đa 4 ảnh theo thứ tự Trước → Phải → Sau → Trái) để kéo 4 góc `1 → 2 → 3 → 4` nắn phẳng, chỉnh `Độ thu đỉnh` / `Độ sâu khối` nếu cần, rồi bấm nút tạo khối để xem trong Studio và xuất `.GLB` / `.STL` ngay không cần kết nối Colab.
- Chọn **Di chuyển / Xoay / Co giãn**, rồi kéo các trục màu trên mô hình. Dùng **Hoàn tác / Làm lại** hoặc Ctrl+Z / Ctrl+Y.
- Nhập rộng, cao, sâu theo mm; bật **Giữ tỷ lệ** để đổi đều ba chiều. Mô hình TRELLIS được đặt cao 100 mm lúc mở vì model không biết kích thước thật của vật thể trong ảnh.
- **Xuất GLB đã sửa** giữ vật liệu và texture, dùng đơn vị mét theo glTF. **Xuất STL đã sửa** dùng mm và trục Z hướng lên để đưa vào phần mềm in 3D. Các nút ở phần **Tải file gốc từ Colab** lấy bản chưa chỉnh.
- Việc chỉnh sửa diễn ra trong trình duyệt. Hãy xuất file trước khi đóng trang hoặc tạo một mô hình mới.

API nhận tối đa 12 ảnh mỗi mô hình, 10 MB và 20 megapixel mỗi ảnh; tối đa 8 job chờ. Kết quả của job đã hoàn thành được giữ 1 giờ rồi xóa tự động. Nếu muốn kiểm tra riêng API sau khi Cell 3 chạy, dùng `/content/miniconda3/envs/trellis/bin/python /content/TRELLIS/web_app/smoke_test.py --full` ngay trong máy Colab.

## 2. Đưa giao diện Web lên Internet (miễn phí)

Thư mục `web_app/frontend` là web tĩnh thuần, có thể đưa lên Internet miễn phí bằng **Cloudflare Pages** hoặc **Vercel**:

- **Cách nhanh nhất (Cloudflare Pages — kéo thả không cần Git):**
  1. Vào [dash.cloudflare.com](https://dash.cloudflare.com/) → **Workers & Pages → Create → Pages → Upload assets**.
  2. Đặt tên dự án rồi kéo thả toàn bộ thư mục `web_app/frontend` lên → bấm **Deploy site**.
  3. Bạn sẽ có link công khai `https://ten-cua-ban.pages.dev`.

- **Chia sẻ cho người khác không cần tự dán link API:**
  - Sau khi dán link API Colab vào web, bấm nút **Copy link chia sẻ** trên thanh công cụ để lấy link dạng `https://ten-cua-ban.pages.dev/?api=https://xxxx.trycloudflare.com`. Người mở link đó sẽ tự động kết nối luôn.
  - *(Lưu ý: mỗi lần bật lại Colab, `trycloudflare.com` sẽ cấp link mới. Colab và Quick Tunnel phù hợp để thử nghiệm; nếu cần dịch vụ luôn sẵn sàng, cần chuyển backend sang máy chủ GPU và dùng địa chỉ API ổn định.)*

## Hướng dẫn viên 3D

Frontend có panel guide độc lập với Studio. Mô hình được tải trễ từ `frontend/assets/guide/guide.glb` khi người dùng cuộn tới panel; radio đổi Áo dài/Vest và các nút Đứng/Chào/Vẫy tay/Chỉ tay dùng cùng một `AnimationMixer` mà không tải lại trang.

Để build model, xem [hướng dẫn trong character_pipeline](../character_pipeline/README.md). Chạy bằng python web_app/local_app.py hoặc một web server HTTP; không mở index.html bằng file:// vì trình duyệt cần tải ES module và GLB.
