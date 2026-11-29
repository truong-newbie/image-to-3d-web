# Kế hoạch kiểm thử

- Queue: 20 job local, định tuyến theo giới hạn 8 backend, hủy và retry, reload IndexedDB, ngắt backend, 429/timeout, idempotency key, ZIP.
- Ảnh: ba mask độc lập, alpha PNG, undo/redo, crop/perspective cũ, mỗi view sửa độc lập.
- Studio: tối thiểu năm object, chọn/group/transform, plane cut xuất GLB/STL có geometry thay đổi, component removal, undo/redo, đo mm/mét, ảnh tham chiếu, project load/save.
- Mesh Doctor: fixtures có rìa hở, face suy biến, component rời; sửa lỗi không ghi đè bản gốc và cảnh báo UV/material.
- Browser: mở local static server, kiểm tra thao tác thực và console; backend giả lập cho queue. `smoke_test.py` kiểm tra Colab API thật.
- Inference TRELLIS trên GPU L4 chỉ xác nhận khi có Colab session. Không coi mock là kiểm chứng inference.

## Kết quả tại thời điểm bàn giao nhánh

- Node unit: `web_app/tests/workbench.test.mjs` 6/6 pass cho queue routing, ZIP, connected components, cut/cap, vá lỗ phẳng nhỏ, smoothing và đơn vị.
- Browser mock: `web_app/tests/browser_smoke.cjs` pass với 20 job, HTTP 400/429, retry/cancel, reload IndexedDB, điều hướng workbench, ảnh tham chiếu/overlay, mobile không tràn ngang, scene 5 objects, Vertex/Edge click, simplify/undo, planar texture, cut/undo, project round-trip.
- Browser manual: 3 mask và PNG RGBA alpha đúng; face selection và xóa mặt; box crop cap watertight trên Box mẫu.
- Backend: `py_compile` pass; chưa chạy Colab L4 nên inference và rembg thực đánh dấu chưa kiểm chứng.
