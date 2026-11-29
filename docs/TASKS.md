# Tiến độ

| Phase | Phạm vi | Trạng thái |
|---|---|---|
| 0 | Đọc mã, kiến trúc, kế hoạch và test plan | Hoàn thành |
| 1 | Queue, IndexedDB, API idempotency, settings, ZIP | Đã triển khai; mock browser test đạt, Colab inference chưa kiểm chứng |
| 2 | Multi-mask, enhancement, multi-view labels | Đã triển khai; alpha PNG test đạt, rembg Colab chưa kiểm chứng |
| 3 | Multi-object Studio, primitives, cut, measurement | Đã triển khai phần cốt lõi; box/plane cut và undo test đạt |
| 4 | Mesh Doctor | Inspection, sửa cơ bản, target faces và so sánh bản gốc/copy trong cùng viewport; LOD nâng cao còn thiếu |
| 5 | Material/texture/sculpt/boolean | Material, box/planar texture, giới hạn kích thước texture, sculpt cơ bản đã có; boolean còn thiếu |
| 6 | Project workspace/export | Project ZIP, IndexedDB và export đã có; test round-trip đạt |

Chỉ chuyển phase thành hoàn thành sau khi test tương ứng chạy được. Các trường hợp cần Colab GPU vẫn là chưa kiểm chứng nếu không có phiên GPU.

## Chưa triển khai / chưa kiểm chứng

- Chỉnh sửa topology ở mức Vertex/Edge, boolean union/difference/intersection, projection painting lên riêng một vùng mesh. Vertex/Edge click đã có chọn, tô sáng và hiển thị đo đạc.
- LOD tự động nhiều mức, phân tích độ mờ/ảnh gần trùng đáng tin cậy. Fill Small Holes chỉ xử lý lỗ phẳng convex nhỏ; Grab cần con trỏ chạm mesh trong khi kéo.
- Cap mặt cắt chỉ an toàn với mesh convex kín; cần thuật toán triangulation robust cho mesh lõm. Box Crop chỉ giữ phần trong hộp.
- Backend GPU L4, rembg endpoint, sampler presets và tunnel retry chỉ kiểm tra cú pháp/luồng tích hợp; chưa chạy inference thực trong phiên Colab của người dùng.
- Không có callback từ TRELLIS nên tiến độ là tên bước, không có %.

## Đã kiểm thử

- `node --test web_app/tests/workbench.test.mjs`: 6/6 pass.
- `web_app/tests/browser_smoke.cjs`: 20 job, cancel/retry, HTTP 400/429, reload IndexedDB, Studio 5 objects, Vertex/Edge click, simplify/undo, planar texture, cut/undo, project ZIP đạt với mock API.
- Browser manual: 3 mask độc lập, PNG RGBA alpha 0–255; Box Crop/Plane Cut xuất geometry có thể undo; console không lỗi.
- `python -m py_compile web_app/backend/server.py`: pass. Notebook Cell 3 syntax: pass.
