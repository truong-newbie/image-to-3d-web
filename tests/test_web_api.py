"""API contract checks without downloading the TRELLIS model."""

import importlib.util
import io
import queue
import sys
import threading
import time
import types

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image


class FakeMesh:
    vertices = np.zeros((3, 3))
    faces = np.array([[0, 1, 2]])
    extents = np.array([1.0, 2.0, 3.0])

    def __init__(self, vertices=None, faces=None):
        pass

    def apply_transform(self, transform):
        pass

    def apply_scale(self, scale):
        pass

    def export(self, path):
        from pathlib import Path

        Path(path).write_bytes(b"glTF" if path.endswith(".glb") else b"mesh")


class FakeGaussian:
    def save_ply(self, path):
        from pathlib import Path

        Path(path).write_bytes(b"ply\n")


class FakePipeline:
    @classmethod
    def from_pretrained(cls, model_id):
        return cls()

    def cuda(self):
        return self

    def run(self, image, seed):
        return {"gaussian": [FakeGaussian()], "mesh": [FakeMesh()]}

    def run_multi_image(self, images, seed, mode):
        return self.run(images[0], seed)


@pytest.fixture
def api(tmp_path, monkeypatch):
    trimesh = types.ModuleType("trimesh")
    trimesh.Trimesh = FakeMesh
    trimesh.Scene = type("Scene", (), {})
    trimesh.load = lambda path: FakeMesh()
    trimesh.transformations = types.SimpleNamespace(rotation_matrix=lambda *args: None)
    pipelines = types.ModuleType("trellis.pipelines")
    pipelines.TrellisImageTo3DPipeline = FakePipeline
    utils = types.ModuleType("trellis.utils")
    utils.postprocessing_utils = types.SimpleNamespace(to_glb=lambda *args, **kwargs: FakeMesh())
    monkeypatch.setitem(sys.modules, "trimesh", trimesh)
    monkeypatch.setitem(sys.modules, "trellis.pipelines", pipelines)
    monkeypatch.setitem(sys.modules, "trellis.utils", utils)
    monkeypatch.setenv("TRELLIS_OUTPUT_DIR", str(tmp_path))

    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "web_app/backend/server.py"
    spec = importlib.util.spec_from_file_location("web_api_under_test", path)
    server = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(server)
    with TestClient(server.app) as client:
        yield client, server, tmp_path


def png_bytes():
    out = io.BytesIO()
    Image.new("RGB", (2, 2), "red").save(out, format="PNG")
    return out.getvalue()


def wait_done(client, job_id):
    for _ in range(100):
        response = client.get(f"/jobs/{job_id}")
        assert response.status_code == 200
        job = response.json()
        if job["status"] in ("done", "error"):
            return job
        time.sleep(0.01)
    pytest.fail("Job did not finish")


def test_health_single_multi_batch_and_downloads(api):
    client, _, _ = api
    assert client.get("/health").json()["model_loaded"] is True
    image = png_bytes()
    for count in (1, 2, 1, 1):
        files = [("files", (f"image_{i}.png", image, "image/png")) for i in range(count)]
        response = client.post("/jobs", files=files, data={"name": f"Mô hình {count}"})
        assert response.status_code == 200
        job = wait_done(client, response.json()["job_id"])
        assert job["status"] == "done"
        assert job["image_count"] == count
        assert job["name"] == f"Mô hình {count}"
        for fmt in ("glb", "stl", "obj", "ply"):
            download = client.get(job["downloads"][fmt])
            assert download.status_code == 200
            assert download.content
        assert client.get(job["downloads"]["stl"] + "?height_mm=100").status_code == 200


def test_upload_limits_and_full_queue(api, monkeypatch):
    client, server, _ = api
    image = png_bytes()
    monkeypatch.setattr(server, "MAX_UPLOAD_BYTES", 4)
    response = client.post("/jobs", files={"files": ("image.png", image, "image/png")})
    assert response.status_code == 413

    monkeypatch.setattr(server, "MAX_UPLOAD_BYTES", 10 * 1024 * 1024)
    monkeypatch.setattr(server, "MAX_IMAGE_PIXELS", 1)
    response = client.post("/jobs", files={"files": ("image.png", image, "image/png")})
    assert response.status_code == 413

    monkeypatch.setattr(server, "MAX_IMAGE_PIXELS", 20_000_000)
    monkeypatch.setattr(server.job_queue, "full", lambda: True)
    response = client.post("/jobs", files={"files": ("image.png", image, "image/png")})
    assert response.status_code == 429


def test_expired_results_are_deleted(api):
    _, server, output = api
    job_dir = output / "oldjob"
    job_dir.mkdir()
    (job_dir / "model.glb").write_bytes(b"glTF")
    server.jobs["oldjob"] = {"status": "done", "finished_at": 1.0}
    server._cleanup_expired_jobs(now=server.JOB_TTL_SECONDS + 2.0)
    assert "oldjob" not in server.jobs
    assert not job_dir.exists()


def test_glb_can_be_prefetched_while_other_formats_are_exporting(api):
    client, server, output = api
    job_dir = output / "earlyglb"
    job_dir.mkdir()
    (job_dir / "model.glb").write_bytes(b"glTF")
    server.jobs["earlyglb"] = {"status": "processing", "preview_ready": False}
    assert client.get("/jobs/earlyglb/download/glb").status_code == 409
    server.jobs["earlyglb"]["preview_ready"] = True
    assert client.get("/jobs/earlyglb/download/glb").content == b"glTF"
    assert client.get("/jobs/earlyglb/download/stl").status_code == 409
    assert client.get("/jobs/earlyglb/download/glb?height_mm=100").status_code == 409


def test_job_rename_reorder_and_delete(api, monkeypatch):
    client, server, output = api
    pending = queue.Queue(maxsize=8)
    monkeypatch.setattr(server, "job_queue", pending)
    for job_id in ("one", "two", "three"):
        job_dir = output / job_id
        job_dir.mkdir()
        (job_dir / "model.stl").write_bytes(b"mesh")
        server.jobs[job_id] = {"job_id": job_id, "name": job_id, "status": "queued"}
        pending.put_nowait({"job_id": job_id})

    response = client.put("/jobs/order", json={"job_ids": ["three", "one", "two"]})
    assert response.status_code == 200
    assert response.json()["job_ids"] == ["three", "one", "two"]
    response = client.patch("/jobs/two", json={"name": "Mẫu STL.stl"})
    assert response.json() == {"name": "Mẫu STL"}
    response = client.delete("/jobs/two")
    assert response.json() == {"status": "deleted"}
    assert pending.qsize() == 2
    assert not (output / "two").exists()
    assert client.get("/jobs/two").status_code == 404

    server.jobs["running"] = {"job_id": "running", "name": "running", "status": "processing"}
    response = client.delete("/jobs/running")
    assert response.json() == {"status": "cancel_requested"}
    assert server.jobs["running"]["cancel_requested"] is True


def test_renamed_job_sets_download_filename(api):
    client, server, output = api
    job_dir = output / "named"
    job_dir.mkdir()
    (job_dir / "model.stl").write_bytes(b"mesh")
    server.jobs["named"] = {"job_id": "named", "name": "Mẫu in 3D", "status": "done"}
    response = client.get("/jobs/named/download/stl")
    assert response.status_code == 200
    assert "M%E1%BA%ABu%20in%203D.stl" in response.headers["content-disposition"]


def test_cancelling_running_job_cleans_up_after_gpu_returns(api):
    client, server, output = api
    started = threading.Event()
    release = threading.Event()

    def blocked_run(image, seed):
        started.set()
        if not release.wait(5):
            raise TimeoutError("GPU test was not released")
        return FakePipeline().run(image, seed)

    server.pipeline = types.SimpleNamespace(run=blocked_run)
    response = client.post("/jobs", files={"files": ("image.png", png_bytes(), "image/png")})
    job_id = response.json()["job_id"]
    try:
        assert started.wait(3)
        assert client.delete(f"/jobs/{job_id}").json() == {"status": "cancel_requested"}
    finally:
        release.set()
    for _ in range(100):
        if client.get(f"/jobs/{job_id}").status_code == 404:
            break
        time.sleep(0.01)
    assert client.get(f"/jobs/{job_id}").status_code == 404
    assert not (output / job_id).exists()


def test_garment_mode_validation_and_dispatch(api, monkeypatch):
    from pathlib import Path

    client, server, output = api
    bad = client.post(
        "/jobs",
        files={"files": ("garment.png", png_bytes(), "image/png")},
        data={"garment_mode": "invalid_engine"},
    )
    assert bad.status_code == 400

    bad_gender = client.post(
        "/jobs",
        files={"files": ("garment.png", png_bytes(), "image/png")},
        data={"garment_mode": "hunyuan", "model_gender": "alien"},
    )
    assert bad_gender.status_code == 400

    calls = []

    def fake_vton(garment_path, gender, category, job_dir, **_kwargs):
        calls.append(("vton", gender, category))
        out = job_dir / "char_custom_rgba.png"
        out.write_bytes(png_bytes())
        return out

    def fake_hunyuan(rgba, out_glb):
        calls.append(("hunyuan", str(out_glb)))
        out_glb.parent.mkdir(parents=True, exist_ok=True)
        out_glb.write_bytes(b"glTF-hunyuan")
        return out_glb

    def fake_trellis_mv(rgba, out_glb, **kwargs):
        calls.append(("trellis_mv", str(out_glb)))
        out_glb.parent.mkdir(parents=True, exist_ok=True)
        out_glb.write_bytes(b"glTF-trellis-mv")
        return out_glb

    class FakeLoadedMesh:
        vertices = [0] * 12
        faces = [0] * 8
        extents = [1.0, 1.7, 0.4]

        def export(self, path):
            Path(path).write_bytes(b"exported")

    import character_pipeline.static_garment_3d as sg

    rotations = []
    monkeypatch.setattr(server.trimesh.transformations, "rotation_matrix", lambda ang, axis: rotations.append((ang, list(axis))), raising=False)
    monkeypatch.setattr(server, "_run_fashn_tryon_image", fake_vton)
    monkeypatch.setattr(server, "_load_zero123_pipeline", lambda: None)
    monkeypatch.setattr(server, "HUNYUAN_PYTHON", "/nonexistent/python", raising=False)
    monkeypatch.setattr(server.trimesh, "load", lambda *a, **kw: FakeLoadedMesh(), raising=False)
    monkeypatch.setattr(sg, "run_hunyuan_static", fake_hunyuan)
    monkeypatch.setattr(sg, "run_trellis_multiview_static", fake_trellis_mv)

    # Ensure HUNYUAN_PYTHON env var doesn't bypass monkeypatched run_hunyuan_static
    monkeypatch.setenv("HUNYUAN_PYTHON", str(output / "missing_hy_python"))

    for mode in ("hunyuan", "trellis_mv"):
        res = client.post(
            "/jobs",
            files={"files": ("garment.png", png_bytes(), "image/png")},
            data={
                "name": f"Áo dài {mode}",
                "garment_mode": mode,
                "model_gender": "female",
                "garment_category": "one-pieces",
            },
        )
        assert res.status_code == 200
        job = wait_done(client, res.json()["job_id"])
        assert job["status"] == "done", f"{mode} failed: {job.get('error')}"
        assert job["vertices"] == 12
        assert job["faces"] == 8
        assert job["extents_xyz"] == [1.0, 1.7, 0.4]
        assert client.get(job["downloads"]["glb"]).status_code == 200
        assert client.get(job["downloads"]["stl"]).status_code == 200

    assert any(c[0] == "hunyuan" for c in calls)
    assert any(c[0] == "trellis_mv" for c in calls)
    assert len(rotations) >= 2


def test_hair_presets_and_tryon_2d_handoff(api, monkeypatch):
    from pathlib import Path

    client, server, output = api
    presets_res = client.get("/hair-presets")
    assert presets_res.status_code == 200
    presets = presets_res.json()["presets"]
    assert presets[0]["id"] == "keep"
    assert any(p["id"] == "classic_bun" for p in presets)

    bad_hair = client.post(
        "/tryon-2d",
        files={"garment_image": ("garment.png", png_bytes(), "image/png")},
        data={"hair_id": "../bad"},
    )
    assert bad_hair.status_code == 400

    def fake_mirror_pipeline(garment_path, mirror_dir, person_path, gender, category, hair_id, seed):
        assert garment_path.is_file()
        assert person_path is not None and person_path.is_file()
        (mirror_dir / "mirror_result.png").write_bytes(png_bytes())
        (mirror_dir / "mirror_result_rgba.png").write_bytes(png_bytes())
        return {"hair_id": hair_id, "hair_applied": hair_id != "keep"}

    class FakeLoadedMesh:
        def export(self, path):
            Path(path).write_bytes(b"exported")

    import character_pipeline.static_garment_3d as sg

    monkeypatch.setattr(server, "_run_mirror_2d_pipeline", fake_mirror_pipeline)
    monkeypatch.setattr(server, "_load_zero123_pipeline", lambda: None)
    monkeypatch.setattr(server.trimesh, "load", lambda *a, **kw: FakeLoadedMesh(), raising=False)
    trellis_calls = []
    monkeypatch.setattr(
        sg,
        "run_trellis_multiview_static",
        lambda rgba, out_glb, **kw: (trellis_calls.append(out_glb), out_glb.write_bytes(b"glTF-mv"), out_glb)[2],
    )

    tryon = client.post(
        "/tryon-2d",
        files={
            "garment_image": ("garment.png", png_bytes(), "image/png"),
            "person_image": ("camera.png", png_bytes(), "image/png"),
        },
        data={"model_gender": "female", "garment_category": "one-pieces", "hair_id": "classic_bun"},
    )
    assert tryon.status_code == 200
    payload = tryon.json()
    assert payload["hair_id"] == "classic_bun"
    assert payload["hair_applied"] is True
    assert client.get(payload["image_url"]).status_code == 200
    assert client.get(payload["rgba_url"]).status_code == 200

    # Handoff mirror_id directly to POST /jobs (skips duplicate FASHN VTON and runs TRELLIS-MV)
    job_res = client.post(
        "/jobs",
        data={"name": "Từ Gương 2D", "mirror_id": payload["mirror_id"], "garment_mode": "trellis_mv"},
    )
    assert job_res.status_code == 200
    job = wait_done(client, job_res.json()["job_id"])
    assert job["status"] == "done", job.get("error")
    assert len(trellis_calls) == 1
