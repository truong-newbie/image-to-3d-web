# Changelog

## Workbench upgrade (nhánh `codex/3d-workbench-upgrade`)

- Generation Queue độc lập, IndexedDB, 20+ job local, idempotent upload, retry/cancel, ZIP và cache kết quả.
- FastAPI lưu metadata job, hủy queued job, thêm generation settings và tách nền rembg; giữ một worker TRELLIS.
- Multi-mask Image Editor, Canvas enhancement và nhãn/sắp xếp góc ảnh.
- Studio nhiều object với Outliner, primitives, transform, plane/box cut thực, face/component selection, đo đạc, undo/redo và export.
- Mesh Doctor inspection, repair bản sao, target faces; material/texture editor có Box và planar projection, Sculpt Grab, Vertex/Edge selection, project ZIP/IndexedDB.
- Colab notebook clone đúng nhánh và thử lại Quick Tunnel nếu cấp URL lỗi.
- Bố cục workbench theo wireframe: điều hướng và scene ở trái, ảnh tham chiếu cạnh viewport, Properties bên phải, Queue phía dưới; responsive cho desktop/tablet/mobile.
- Test Node và browser mock; xem `docs/TASKS.md` để biết phần chưa kiểm chứng và giới hạn.
