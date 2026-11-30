import argparse
import datetime as dt
import functools
import http.server
import json
import mimetypes
import os
import re
import shutil
import tempfile
import threading
import urllib.parse
import uuid
from http import HTTPStatus
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

# Ensure ES modules (.mjs) always serve with JavaScript MIME type on Windows
mimetypes.add_type("application/javascript", ".mjs")
mimetypes.add_type("model/gltf-binary", ".glb")

WEB_APP_DIR = Path(__file__).resolve().parent
DEFAULT_FRONTEND_DIR = WEB_APP_DIR / "frontend"
DEFAULT_STORAGE_DIR = WEB_APP_DIR / "saved_artifacts"
MAX_FILE_BYTES = 100 * 1024 * 1024  # 100 MB per uploaded binary
SAFE_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{4,80}$")
SAFE_INPUT_NAME_RE = re.compile(r"^[a-zA-Z0-9._-]{1,80}$")

_storage_locks: Dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def _get_storage_lock(storage_dir: Path) -> threading.Lock:
    key = str(storage_dir.resolve())
    with _locks_guard:
        lock = _storage_locks.get(key)
        if lock is None:
            lock = threading.Lock()
            _storage_locks[key] = lock
        return lock


def _utc_now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _slugify(text: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "-", (text or "").strip().lower()).strip("-")
    return (cleaned[:32] or "artifact").strip("-") or "artifact"


def _atomic_write_bytes(target: Path, data: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".tmp_", dir=str(target.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(tmp_path, target)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def _atomic_write_json(target: Path, payload: Dict[str, Any]) -> None:
    raw = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    _atomic_write_bytes(target, raw)


def _validate_artifact_id(artifact_id: str) -> Optional[str]:
    if not SAFE_ID_RE.fullmatch(artifact_id or ""):
        return None
    return artifact_id


def _resolve_artifact_file(artifact_dir: Path, rel_path: str) -> Optional[Path]:
    normalized = urllib.parse.unquote(rel_path).lstrip("/")
    if not normalized or "\\" in normalized or ".." in normalized.split("/"):
        return None
    if normalized in ("model.glb", "thumb.png"):
        return artifact_dir / normalized
    if normalized.startswith("inputs/"):
        filename = normalized[len("inputs/") :]
        if "/" in filename or filename in (".", "..") or not SAFE_INPUT_NAME_RE.fullmatch(filename):
            return None
        return artifact_dir / "inputs" / filename
    return None


def _media_type_for(file_path: Path) -> str:
    suffix = file_path.suffix.lower()
    if suffix == ".glb":
        return "model/gltf-binary"
    if suffix == ".png":
        return "image/png"
    if suffix in (".jpg", ".jpeg"):
        return "image/jpeg"
    if suffix == ".webp":
        return "image/webp"
    guessed, _ = mimetypes.guess_type(str(file_path))
    return guessed or "application/octet-stream"


def _read_item_meta(artifact_dir: Path) -> Optional[Dict[str, Any]]:
    meta_path = artifact_dir / "meta.json"
    if not meta_path.is_file():
        return None
    try:
        data = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    data["id"] = artifact_dir.name
    data["has_model"] = (artifact_dir / "model.glb").is_file()
    data["has_thumb"] = (artifact_dir / "thumb.png").is_file()
    return data


def _sanitize_meta_fields(body: Dict[str, Any], existing: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    now = _utc_now_iso()
    base: Dict[str, Any] = dict(existing or {})
    name = str(body.get("name", base.get("name", "")) or "").strip() or "Hiện vật 3D"
    note = str(body.get("note", base.get("note", "")) or "").strip()
    kind = str(body.get("kind", base.get("kind", "trellis")) or "trellis").strip()
    if kind not in ("trellis", "frame", "pyramid", "box"):
        kind = "trellis"

    meta: Dict[str, Any] = {
        "id": base.get("id", ""),
        "name": name[:120],
        "note": note[:500],
        "kind": kind,
        "preset": str(body.get("preset", base.get("preset", kind)) or kind),
        "solid_params": body.get("solid_params", base.get("solid_params")),
        "dimensions_mm": body.get("dimensions_mm", base.get("dimensions_mm")),
        "input_faces": body.get("input_faces", base.get("input_faces")) or [],
        "created_at": base.get("created_at") or now,
        "updated_at": now,
    }
    return meta


def _cleanup_unused_inputs(artifact_dir: Path, input_faces: Any) -> None:
    inputs_dir = artifact_dir / "inputs"
    if not inputs_dir.is_dir() or not isinstance(input_faces, list):
        return
    keep_names = {
        str(item.get("filename", "")).strip()
        for item in input_faces
        if isinstance(item, dict) and item.get("filename")
    }
    for existing in inputs_dir.iterdir():
        if existing.is_file() and existing.name not in keep_names:
            existing.unlink(missing_ok=True)


class LocalLibraryHandler(http.server.SimpleHTTPRequestHandler):
    storage_dir: Path = DEFAULT_STORAGE_DIR
    extensions_map = {
        **http.server.SimpleHTTPRequestHandler.extensions_map,
        ".mjs": "application/javascript",
        ".glb": "model/gltf-binary",
    }

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def _send_json(self, status: int, payload: Dict[str, Any]) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _send_error_json(self, status: int, message: str) -> None:
        self._send_json(status, {"detail": message})

    def _read_body_bytes(self, max_bytes: int) -> Optional[bytes]:
        raw_len = self.headers.get("Content-Length")
        if raw_len is None:
            self._send_error_json(HTTPStatus.LENGTH_REQUIRED, "Thiếu header Content-Length.")
            return None
        try:
            length = int(raw_len)
        except ValueError:
            self._send_error_json(HTTPStatus.BAD_REQUEST, "Content-Length không hợp lệ.")
            return None
        if length < 0 or length > max_bytes:
            self._send_error_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "Dữ liệu vượt quá giới hạn cho phép.")
            return None
        data = self.rfile.read(length)
        if len(data) != length:
            self._send_error_json(HTTPStatus.BAD_REQUEST, "Kết nối bị ngắt trước khi tải xong dữ liệu.")
            return None
        return data

    def _read_json_body(self) -> Optional[Dict[str, Any]]:
        raw = self._read_body_bytes(2 * 1024 * 1024)
        if raw is None:
            return None
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_error_json(HTTPStatus.BAD_REQUEST, "JSON không hợp lệ.")
            return None
        if not isinstance(parsed, dict):
            self._send_error_json(HTTPStatus.BAD_REQUEST, "Payload phải là JSON object.")
            return None
        return parsed

    def _parse_api_path(self) -> Tuple[str, ...]:
        parsed = urllib.parse.urlparse(self.path)
        return tuple(part for part in parsed.path.split("/") if part)

    def do_GET(self) -> None:  # noqa: N802
        parts = self._parse_api_path()
        if len(parts) >= 2 and parts[0] == "api" and parts[1] == "library":
            self._handle_library_get(parts[2:])
            return
        super().do_GET()

    def do_POST(self) -> None:  # noqa: N802
        parts = self._parse_api_path()
        if parts == ("api", "library"):
            self._handle_library_create()
            return
        self._send_error_json(HTTPStatus.NOT_FOUND, "Endpoint không tồn tại.")

    def do_PUT(self) -> None:  # noqa: N802
        parts = self._parse_api_path()
        if len(parts) == 3 and parts[:2] == ("api", "library"):
            self._handle_library_update(parts[2])
            return
        if len(parts) >= 5 and parts[:2] == ("api", "library") and parts[3] == "files":
            self._handle_file_upload(parts[2], "/".join(parts[4:]))
            return
        self._send_error_json(HTTPStatus.NOT_FOUND, "Endpoint không tồn tại.")

    def do_PATCH(self) -> None:  # noqa: N802
        parts = self._parse_api_path()
        if len(parts) == 3 and parts[:2] == ("api", "library"):
            self._handle_library_patch(parts[2])
            return
        self._send_error_json(HTTPStatus.NOT_FOUND, "Endpoint không tồn tại.")

    def do_DELETE(self) -> None:  # noqa: N802
        parts = self._parse_api_path()
        if len(parts) == 3 and parts[:2] == ("api", "library"):
            self._handle_library_delete(parts[2])
            return
        self._send_error_json(HTTPStatus.NOT_FOUND, "Endpoint không tồn tại.")

    def _handle_library_get(self, tail: Tuple[str, ...]) -> None:
        if len(tail) == 0:
            items = []
            with _get_storage_lock(self.storage_dir):
                if self.storage_dir.is_dir():
                    for entry in self.storage_dir.iterdir():
                        if entry.is_dir() and _validate_artifact_id(entry.name):
                            meta = _read_item_meta(entry)
                            if meta is not None:
                                items.append(meta)
            items.sort(key=lambda item: str(item.get("updated_at", "")), reverse=True)
            self._send_json(HTTPStatus.OK, {"items": items})
            return

        artifact_id = _validate_artifact_id(tail[0])
        if not artifact_id:
            self._send_error_json(HTTPStatus.BAD_REQUEST, "ID hiện vật không hợp lệ.")
            return
        artifact_dir = self.storage_dir / artifact_id

        if len(tail) == 1:
            with _get_storage_lock(self.storage_dir):
                meta = _read_item_meta(artifact_dir)
            if meta is None:
                self._send_error_json(HTTPStatus.NOT_FOUND, "Không tìm thấy hiện vật.")
                return
            self._send_json(HTTPStatus.OK, {"item": meta})
            return

        if len(tail) >= 3 and tail[1] == "files":
            target = _resolve_artifact_file(artifact_dir, "/".join(tail[2:]))
            if target is None:
                self._send_error_json(HTTPStatus.NOT_FOUND, "Không tìm thấy tệp của hiện vật.")
                return
            with _get_storage_lock(self.storage_dir):
                if not target.is_file():
                    self._send_error_json(HTTPStatus.NOT_FOUND, "Không tìm thấy tệp của hiện vật.")
                    return
                try:
                    data = target.read_bytes()
                except OSError:
                    self._send_error_json(HTTPStatus.NOT_FOUND, "Không đọc được tệp của hiện vật.")
                    return
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", _media_type_for(target))
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)
            return

        self._send_error_json(HTTPStatus.NOT_FOUND, "Endpoint không tồn tại.")

    def _handle_library_create(self) -> None:
        body = self._read_json_body()
        if body is None:
            return
        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        slug = _slugify(str(body.get("name", "")))
        artifact_id = f"{stamp}-{slug}-{uuid.uuid4().hex[:4]}"
        artifact_dir = self.storage_dir / artifact_id
        meta = _sanitize_meta_fields(body)
        meta["id"] = artifact_id

        with _get_storage_lock(self.storage_dir):
            artifact_dir.mkdir(parents=True, exist_ok=True)
            _atomic_write_json(artifact_dir / "meta.json", meta)

        self._send_json(HTTPStatus.CREATED, {"id": artifact_id, "item": meta})

    def _handle_library_update(self, raw_id: str) -> None:
        artifact_id = _validate_artifact_id(raw_id)
        if not artifact_id:
            self._send_error_json(HTTPStatus.BAD_REQUEST, "ID hiện vật không hợp lệ.")
            return
        body = self._read_json_body()
        if body is None:
            return

        artifact_dir = self.storage_dir / artifact_id
        with _get_storage_lock(self.storage_dir):
            existing = _read_item_meta(artifact_dir)
            if existing is None:
                self._send_error_json(HTTPStatus.NOT_FOUND, "Không tìm thấy hiện vật để cập nhật.")
                return
            meta = _sanitize_meta_fields(body, existing=existing)
            meta["id"] = artifact_id
            _atomic_write_json(artifact_dir / "meta.json", meta)
            _cleanup_unused_inputs(artifact_dir, meta.get("input_faces"))
            updated = _read_item_meta(artifact_dir) or meta

        self._send_json(HTTPStatus.OK, {"item": updated})

    def _handle_library_patch(self, raw_id: str) -> None:
        artifact_id = _validate_artifact_id(raw_id)
        if not artifact_id:
            self._send_error_json(HTTPStatus.BAD_REQUEST, "ID hiện vật không hợp lệ.")
            return
        body = self._read_json_body()
        if body is None:
            return

        artifact_dir = self.storage_dir / artifact_id
        with _get_storage_lock(self.storage_dir):
            existing = _read_item_meta(artifact_dir)
            if existing is None:
                self._send_error_json(HTTPStatus.NOT_FOUND, "Không tìm thấy hiện vật.")
                return
            patch_body = {
                "name": body["name"] if "name" in body else existing.get("name"),
                "note": body["note"] if "note" in body else existing.get("note"),
            }
            meta = _sanitize_meta_fields(patch_body, existing=existing)
            meta["id"] = artifact_id
            _atomic_write_json(artifact_dir / "meta.json", meta)
            updated = _read_item_meta(artifact_dir) or meta

        self._send_json(HTTPStatus.OK, {"item": updated})

    def _handle_file_upload(self, raw_id: str, rel_path: str) -> None:
        artifact_id = _validate_artifact_id(raw_id)
        if not artifact_id:
            self._send_error_json(HTTPStatus.BAD_REQUEST, "ID hiện vật không hợp lệ.")
            return
        artifact_dir = self.storage_dir / artifact_id
        target = _resolve_artifact_file(artifact_dir, rel_path)
        if target is None:
            self._send_error_json(HTTPStatus.BAD_REQUEST, "Đường dẫn tệp lưu trữ không hợp lệ.")
            return

        raw = self._read_body_bytes(MAX_FILE_BYTES)
        if raw is None:
            return

        with _get_storage_lock(self.storage_dir):
            if not (artifact_dir / "meta.json").is_file():
                self._send_error_json(HTTPStatus.NOT_FOUND, "Không tìm thấy hiện vật.")
                return
            _atomic_write_bytes(target, raw)

        self._send_json(HTTPStatus.OK, {"ok": True, "size": len(raw)})

    def _handle_library_delete(self, raw_id: str) -> None:
        artifact_id = _validate_artifact_id(raw_id)
        if not artifact_id:
            self._send_error_json(HTTPStatus.BAD_REQUEST, "ID hiện vật không hợp lệ.")
            return
        artifact_dir = self.storage_dir / artifact_id
        with _get_storage_lock(self.storage_dir):
            if not artifact_dir.is_dir():
                self._send_error_json(HTTPStatus.NOT_FOUND, "Không tìm thấy hiện vật.")
                return
            shutil.rmtree(artifact_dir)

        self._send_json(HTTPStatus.OK, {"ok": True})


def create_server(
    host: str = "127.0.0.1",
    port: int = 5500,
    frontend_dir: Path = DEFAULT_FRONTEND_DIR,
    storage_dir: Path = DEFAULT_STORAGE_DIR,
) -> http.server.ThreadingHTTPServer:
    storage_dir.mkdir(parents=True, exist_ok=True)
    handler_cls = type(
        "ConfiguredLocalLibraryHandler",
        (LocalLibraryHandler,),
        {"storage_dir": Path(storage_dir)},
    )
    bound_handler = functools.partial(handler_cls, directory=str(frontend_dir))
    return http.server.ThreadingHTTPServer((host, port), bound_handler)


def main() -> None:
    parser = argparse.ArgumentParser(description="Local web server + artifact library for TRELLIS Studio")
    parser.add_argument("--host", default="127.0.0.1", help="Bind address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=5500, help="Port to listen on (default: 5500)")
    parser.add_argument(
        "--storage-dir",
        type=Path,
        default=DEFAULT_STORAGE_DIR,
        help="Folder for saved 3D artifacts (default: web_app/saved_artifacts)",
    )
    args = parser.parse_args()

    server = create_server(
        host=args.host,
        port=args.port,
        frontend_dir=DEFAULT_FRONTEND_DIR,
        storage_dir=args.storage_dir,
    )
    actual_host, actual_port = server.server_address[:2]
    print(f"TRELLIS Local Studio: http://{actual_host}:{actual_port}")
    print(f"Thư mục lưu hiện vật: {Path(args.storage_dir).resolve()}")
    print("Nhấn Ctrl+C để dừng server.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nĐã dừng server.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
