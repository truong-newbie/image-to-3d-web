import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from web_app.local_app import DEFAULT_FRONTEND_DIR, create_server  # noqa: E402


class LocalLibraryServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.storage_dir = Path(self.tmp_dir.name) / "saved_artifacts"
        self.server = create_server(
            host="127.0.0.1",
            port=0,
            frontend_dir=DEFAULT_FRONTEND_DIR,
            storage_dir=self.storage_dir,
        )
        self.port = self.server.server_address[1]
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.tmp_dir.cleanup()

    def _request(self, method: str, path: str, body: bytes = None, headers: dict = None):
        req = urllib.request.Request(
            f"{self.base_url}{path}",
            data=body,
            method=method,
            headers=headers or {},
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                headers_lower = {k.lower(): v for k, v in resp.headers.items()}
                return resp.status, headers_lower, resp.read()
        except urllib.error.HTTPError as exc:
            try:
                headers_lower = {k.lower(): v for k, v in exc.headers.items()}
                return exc.code, headers_lower, exc.read()
            finally:
                exc.close()

    def test_static_frontend_and_mjs_mime_type(self) -> None:
        status, headers, body = self._request("GET", "/index.html")
        self.assertEqual(status, 200)
        self.assertIn(b"Studio 3D", body)

        status_mjs, headers_mjs, _ = self._request("GET", "/solid_math.mjs")
        self.assertEqual(status_mjs, 200)
        self.assertIn("javascript", headers_mjs.get("content-type", "").lower())

    def test_full_crud_and_stale_input_cleanup(self) -> None:
        create_payload = json.dumps(
            {
                "name": "Tháp Chóp Đồng",
                "note": "Mẫu chụp 4 mặt",
                "kind": "pyramid",
                "preset": "pyramid",
                "solid_params": {"topRatio": 0.04, "depthRatio": 1.0},
                "dimensions_mm": [85.0, 100.0, 85.0],
                "input_faces": [
                    {"filename": "face_0.png", "quad": [{"x": 0.1, "y": 0.1}] * 4},
                    {"filename": "face_1.png", "quad": [{"x": 0.2, "y": 0.2}] * 4},
                ],
            }
        ).encode("utf-8")

        status, _, raw = self._request(
            "POST",
            "/api/library",
            body=create_payload,
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(status, 201)
        created = json.loads(raw.decode("utf-8"))
        artifact_id = created["id"]

        for rel, content in [
            ("model.glb", b"glTF-binary-mock"),
            ("thumb.png", b"\x89PNG-mock"),
            ("inputs/face_0.png", b"face0"),
            ("inputs/face_1.png", b"face1"),
        ]:
            up_status, _, _ = self._request(
                "PUT",
                f"/api/library/{artifact_id}/files/{rel}",
                body=content,
                headers={"Content-Type": "application/octet-stream"},
            )
            self.assertEqual(up_status, 200)

        list_status, _, list_raw = self._request("GET", "/api/library")
        self.assertEqual(list_status, 200)
        items = json.loads(list_raw.decode("utf-8"))["items"]
        self.assertEqual(len(items), 1)
        self.assertTrue(items[0]["has_model"])
        self.assertTrue(items[0]["has_thumb"])
        self.assertEqual(items[0]["name"], "Tháp Chóp Đồng")

        glb_status, glb_headers, glb_bytes = self._request(
            "GET", f"/api/library/{artifact_id}/files/model.glb"
        )
        self.assertEqual(glb_status, 200)
        self.assertEqual(glb_bytes, b"glTF-binary-mock")
        self.assertEqual(glb_headers.get("content-type"), "model/gltf-binary")

        # Patch name & note
        patch_status, _, patch_raw = self._request(
            "PATCH",
            f"/api/library/{artifact_id}",
            body=json.dumps({"name": "Tháp Chóp Mới", "note": "Đã chỉnh"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(patch_status, 200)
        self.assertEqual(json.loads(patch_raw.decode("utf-8"))["item"]["name"], "Tháp Chóp Mới")

        # Update dropping face_1.png should remove stale inputs/face_1.png on disk
        update_status, _, _ = self._request(
            "PUT",
            f"/api/library/{artifact_id}",
            body=json.dumps(
                {
                    "name": "Tháp Chóp Mới",
                    "kind": "pyramid",
                    "input_faces": [{"filename": "face_0.png", "quad": []}],
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(update_status, 200)
        self.assertTrue((self.storage_dir / artifact_id / "inputs" / "face_0.png").is_file())
        self.assertFalse((self.storage_dir / artifact_id / "inputs" / "face_1.png").exists())

        del_status, _, _ = self._request("DELETE", f"/api/library/{artifact_id}")
        self.assertEqual(del_status, 200)
        self.assertFalse((self.storage_dir / artifact_id).exists())

    def test_rejects_path_traversal_and_tolerates_corrupt_meta(self) -> None:
        bad_id_status, _, _ = self._request("GET", "/api/library/..%2Fsecret")
        self.assertEqual(bad_id_status, 400)

        status, _, raw = self._request(
            "POST",
            "/api/library",
            body=json.dumps({"name": "An toàn"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(status, 201)
        artifact_id = json.loads(raw.decode("utf-8"))["id"]

        bad_file_status, _, _ = self._request(
            "PUT",
            f"/api/library/{artifact_id}/files/inputs/../../evil.txt",
            body=b"nope",
        )
        self.assertEqual(bad_file_status, 400)

        dot_file_status, _, _ = self._request(
            "PUT",
            f"/api/library/{artifact_id}/files/inputs/.",
            body=b"nope",
        )
        self.assertEqual(dot_file_status, 400)

        # Corrupt folder should be skipped cleanly in GET /api/library
        corrupt_dir = self.storage_dir / "20261129-corrupt-0001"
        corrupt_dir.mkdir(parents=True, exist_ok=True)
        (corrupt_dir / "meta.json").write_text("{broken json", encoding="utf-8")

        list_status, _, list_raw = self._request("GET", "/api/library")
        self.assertEqual(list_status, 200)
        items = json.loads(list_raw.decode("utf-8"))["items"]
        self.assertEqual([item["id"] for item in items], [artifact_id])


if __name__ == "__main__":
    unittest.main()
