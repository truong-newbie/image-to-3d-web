# Kiến trúc

`frontend/app.js` nối UI; `generation/queue.js` quản lý queue và IndexedDB; `generation/queue_ui.js` hiển thị job; `generation/zip.mjs`/`zip_reader.mjs` lưu project và batch. `image_editor.js` giữ crop/quad cũ, `mask_editor.js` quản lý mask alpha, `image_adjustments.mjs` xử lý Canvas. `studio.js` quản lý scene Three.js và lệnh; `mesh_tools/mesh_math.mjs` chứa thuật toán tam giác có thể unit test. `backend/server.py` nhận job và chỉ chạy một inference worker.

Trạng thái queue trình duyệt: `draft → pending → uploading → queued → processing → post_processing → completed`; nhánh lỗi `failed`, `cancelled`, `interrupted`. Backend dùng `queued/processing/post_processing/done/error/cancelled/interrupted`. Queue có thể có nhiều job local hơn sức chứa 8 job backend; chỉ job đã được backend xác nhận mới tiếp tục khi đóng tab. Colab ngắt thì inference dừng.

IndexedDB lưu ảnh Blob, cấu hình, ID backend, kết quả cache tùy chọn và project ZIP gần nhất. Backend lưu `job.json` và output trong `api_outputs/{job_id}` của runtime Colab. API session ID phục vụ đối chiếu phiên; URL API đổi hoặc job 404 thành Interrupted. `client_request_id` chống tạo trùng nếu HTTP response thất lạc. Không có cơ sở dữ liệu, tài khoản, hay dịch vụ nền bổ sung.

Three.js dùng mét (Y-up); UI hiển thị mm; STL xuất tọa độ mm và Z-up. Gaussian PLY là output TRELLIS gốc, không tự đổi khi sửa mesh.

History Studio giữ tham chiếu object/geometry/material theo tối đa 30 trạng thái, chỉ tạo geometry mới khi sửa mesh. Khi trạng thái cũ bị loại, tài nguyên GPU không còn được tham chiếu sẽ được dispose. Scene và file gốc không bị ghi đè; project ZIP chứa snapshot scene GLB đã sửa.
