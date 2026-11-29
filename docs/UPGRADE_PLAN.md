# Kế hoạch nâng cấp Workbench

Nhánh gốc: `feat` tại `e235e4a`. Nhánh triển khai: `codex/3d-workbench-upgrade`.

## Hiện trạng

- FastAPI đã có một worker TRELLIS, `queue.Queue` giới hạn 8 job chờ, API `/jobs` và tải GLB/STL/OBJ/Gaussian PLY. Metadata job chỉ nằm trong RAM; trình duyệt gửi từng job và đợi xong trước khi gửi tiếp.
- Frontend là HTML/CSS/JS và Three.js. Có crop hình chữ nhật, nắn 4 góc, dựng frame/frustum/box từ ảnh, một mô hình Studio, transform và xuất GLB/STL.
- TRELLIS có `rembg` trong `preprocess_image`; không thêm model segmentation. `run` và `run_multi_image` nhận sampler params theo từng call. Mặc định lấy từ model config; các preset UI chỉ là cấu hình thử nghiệm.
- Notebook clone nhánh mặc định (`main`) nên không lấy tính năng `feat` khi khởi động mới.

## Thứ tự

1. Queue độc lập, IndexedDB, idempotent upload, hủy job chưa chạy, điều phối sức chứa backend, lưu metadata trong Colab runtime.
2. Mask đa vùng và điều chỉnh ảnh bằng Canvas; snapshot PNG RGBA gửi vào queue.
3. Scene nhiều object, primitive, chọn object, transform, plane cut thực, component removal, đo đạc, export.
4. Mesh Doctor dùng hình học tại trình duyệt cho inspection/sửa cơ bản; thao tác nâng cao chỉ mở sau khi kiểm chứng UV và vật liệu.
5. Material editor, projection và sculpt cơ bản; boolean chỉ khi thư viện được kiểm chứng ổn định.
6. Project ZIP và IndexedDB; lưu ảnh, queue, scene GLB, cấu hình.

Mỗi phase có test độc lập. Test inference thực cần Colab L4 nên phải báo rõ nếu chưa chạy. Giữ nguyên TRELLIS core.
