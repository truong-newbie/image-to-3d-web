import os

# Must be set before importing trellis modules
os.environ.setdefault("ATTN_BACKEND", "xformers")
os.environ.setdefault("SPCONV_ALGO", "native")

import io
import asyncio
import json
import math
import re
import unicodedata
import queue
import shutil
import sys
import threading
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
import torch
import trimesh
import rembg
from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from PIL import Image

TRELLIS_ROOT = Path(__file__).resolve().parents[2]
if str(TRELLIS_ROOT) not in sys.path:
    sys.path.insert(0, str(TRELLIS_ROOT))

from trellis.pipelines import TrellisImageTo3DPipeline  # noqa: E402
from trellis.utils import postprocessing_utils  # noqa: E402

MODEL_ID = os.environ.get("TRELLIS_MODEL_ID", "microsoft/TRELLIS-image-large")
OUTPUT_ROOT = Path(os.environ.get("TRELLIS_OUTPUT_DIR", str(TRELLIS_ROOT / "api_outputs")))
OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)

ALLOWED_FORMATS = {"glb", "stl", "obj", "ply"}
MEDIA_TYPES = {
    "glb": "model/gltf-binary",
    "stl": "model/stl",
    "obj": "text/plain; charset=utf-8",
    "ply": "application/octet-stream",
}
MAX_MULTI_IMAGES = 12
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_IMAGE_PIXELS = 20_000_000
MAX_PENDING_JOBS = 8
JOB_TTL_SECONDS = int(os.environ.get("TRELLIS_JOB_TTL_SECONDS", 60 * 60))
CLEANUP_INTERVAL_SECONDS = 5 * 60
SESSION_ID = uuid.uuid4().hex

pipeline: Optional[TrellisImageTo3DPipeline] = None
job_queue: "queue.Queue[dict]" = queue.Queue(maxsize=MAX_PENDING_JOBS)
jobs: Dict[str, dict] = {}
jobs_lock = threading.Lock()
cleanup_stop = threading.Event()
background_lock = threading.Lock()
request_ids: Dict[str, str] = {}


def _persist_job(job_id: str) -> None:
    """Keep completed job metadata across API restarts in the same Colab runtime."""
    with jobs_lock:
        job = dict(jobs.get(job_id, {}))
    if job:
        path = OUTPUT_ROOT / job_id / "job.json"
        path.write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")


def _safe_name(value: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^A-Za-z0-9_-]+", "_", ascii_name).strip("_")[:80] or "model"


def _update_job(job_id: str, **fields) -> None:
    with jobs_lock:
        if job_id in jobs:
            jobs[job_id].update(fields)
    if "status" in fields or "finished_at" in fields:
        _persist_job(job_id)


def _process_single_job(task: dict) -> None:
    job_id = task["job_id"]
    job_dir = Path(task["job_dir"])
    image_count = task["image_count"]
    multi_algo = task["multi_algo"]
    simplify = task["simplify"]
    texture_size = task["texture_size"]
    seed = task["seed"]
    sampler = task.get("sampler", {})

    with jobs_lock:
        if jobs[job_id]["status"] == "cancelled":
            return
        jobs[job_id].update(status="processing", started_at=time.time())
    _persist_job(job_id)

    images = [Image.open(job_dir / f"input_{idx}.png") for idx in range(image_count)]

    with background_lock:
        if image_count == 1:
            _update_job(job_id, status="processing", step="Đang tạo cấu trúc 3D từ ảnh...")
            outputs = pipeline.run(images[0], seed=seed, **sampler)
        else:
            _update_job(
                job_id,
                status="processing",
                step=f"Đang gộp {image_count} góc ảnh thành 3D ({multi_algo})...",
            )
            try:
                outputs = pipeline.run_multi_image(images, seed=seed, mode=multi_algo, **sampler)
            finally:
                # TRELLIS temporarily patches sampler methods for multi-view. Restore on failure.
                for sampler_obj in (pipeline.sparse_structure_sampler, pipeline.slat_sampler):
                    old = getattr(sampler_obj, "_old_inference_model", None)
                    if old is not None:
                        sampler_obj._inference_model = old
                        delattr(sampler_obj, "_old_inference_model")

    torch.cuda.empty_cache()

    _update_job(job_id, status="post_processing", step="Đang xuất lưới 3D và texture...")
    mesh = postprocessing_utils.to_glb(
        outputs["gaussian"][0],
        outputs["mesh"][0],
        simplify=simplify,
        texture_size=texture_size,
        verbose=False,
    )

    # 1. GLB (Y-up, có màu/texture để xem trên web & mở Blender)
    mesh.export(str(job_dir / "model.glb"))

    # 2. STL (xoay sang Z-up chuẩn phần mềm in 3D)
    stl_mesh = trimesh.Trimesh(vertices=mesh.vertices.copy(), faces=mesh.faces.copy())
    stl_mesh.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, [1, 0, 0]))
    stl_mesh.export(str(job_dir / "model.stl"))

    # 3. OBJ (mesh đơn tự chứa, không cần file .mtl đi kèm)
    obj_mesh = trimesh.Trimesh(vertices=mesh.vertices.copy(), faces=mesh.faces.copy())
    obj_mesh.export(str(job_dir / "model.obj"))

    # 4. PLY (3D Gaussian nguyên bản)
    outputs["gaussian"][0].save_ply(str(job_dir / "model.ply"))

    del outputs
    torch.cuda.empty_cache()

    # mesh.extents trong Y-up: [X=Rộng, Y=Cao, Z=Sâu]
    extents = [round(float(v), 5) for v in mesh.extents]
    _update_job(
        job_id,
        status="done",
        step="Hoàn tất!",
        extents_xyz=extents,
        vertices=int(len(mesh.vertices)),
        faces=int(len(mesh.faces)),
        finished_at=time.time(),
    )


def _cleanup_expired_jobs(now: Optional[float] = None) -> None:
    current_time = time.time() if now is None else now
    with jobs_lock:
        expired = [
            job_id for job_id, job in jobs.items()
            if job["status"] in ("done", "error", "cancelled", "interrupted")
            and job["finished_at"] is not None
            and job["finished_at"] < current_time - job.get("ttl_seconds", JOB_TTL_SECONDS)
        ]
        for job_id in expired:
            client_id = jobs[job_id].get("client_request_id")
            if client_id:
                request_ids.pop(client_id, None)
            del jobs[job_id]

    for job_id in expired:
        shutil.rmtree(OUTPUT_ROOT / job_id, ignore_errors=True)


def _cleanup_loop() -> None:
    while not cleanup_stop.wait(CLEANUP_INTERVAL_SECONDS):
        _cleanup_expired_jobs()


def _worker_loop() -> None:
    while True:
        task = job_queue.get()
        job_id = task["job_id"]
        try:
            _process_single_job(task)
        except Exception as exc:
            torch.cuda.empty_cache()
            _update_job(
                job_id,
                status="error",
                step="Xử lý thất bại",
                error=str(exc),
                finished_at=time.time(),
            )
        finally:
            job_queue.task_done()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global pipeline
    for path in OUTPUT_ROOT.glob("*/job.json"):
        try:
            job = json.loads(path.read_text(encoding="utf-8"))
            if job["status"] in ("queued", "processing", "post_processing"):
                job.update(status="interrupted", step="Phiên backend đã khởi động lại", finished_at=time.time())
            jobs[job["job_id"]] = job
            if job.get("client_request_id"):
                request_ids[job["client_request_id"]] = job["job_id"]
        except (OSError, ValueError, KeyError):
            continue
    pipeline = TrellisImageTo3DPipeline.from_pretrained(MODEL_ID)
    pipeline.cuda()
    worker = threading.Thread(target=_worker_loop, daemon=True)
    worker.start()
    cleanup_stop.clear()
    cleaner = threading.Thread(target=_cleanup_loop, daemon=True)
    cleaner.start()
    try:
        yield
    finally:
        cleanup_stop.set()


app = FastAPI(title="TRELLIS Image-to-3D API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)


@app.get("/health")
def health() -> dict:
    gpu_name = torch.cuda.get_device_name(0) if torch.cuda.is_available() else "CPU"
    return {
        "status": "ok",
        "model_loaded": pipeline is not None,
        "gpu": gpu_name,
        "queue_size": job_queue.qsize(),
        "queue_capacity": MAX_PENDING_JOBS,
        "session_id": SESSION_ID,
        "retention_seconds": JOB_TTL_SECONDS,
    }


@app.post("/images/remove-background")
async def remove_background(file: UploadFile = File(...)) -> Response:
    """Use TRELLIS's existing rembg dependency; return alpha PNG for manual refinement."""
    raw = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Ảnh vượt quá 10 MB.")
    try:
        image = Image.open(io.BytesIO(raw))
        if image.width * image.height > MAX_IMAGE_PIXELS:
            raise HTTPException(status_code=413, detail="Ảnh vượt quá 20 megapixel.")
        image.load()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Ảnh không hợp lệ: {exc}") from exc

    def run_rembg() -> bytes:
        with background_lock:
            if pipeline is None:
                raise RuntimeError("Model chưa sẵn sàng.")
            if pipeline.rembg_session is None:
                pipeline.rembg_session = rembg.new_session("u2net")
            result = rembg.remove(image.convert("RGB"), session=pipeline.rembg_session).convert("RGBA")
            output = io.BytesIO()
            result.save(output, format="PNG")
            return output.getvalue()

    try:
        png = await asyncio.to_thread(run_rembg)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Không tách được nền: {exc}") from exc
    return Response(content=png, media_type="image/png")


@app.post("/jobs")
async def create_job(
    files: Optional[List[UploadFile]] = File(None),
    file: Optional[UploadFile] = File(None),
    multi_algo: str = Form("stochastic"),
    simplify: float = Form(0.95),
    texture_size: int = Form(1024),
    seed: int = Form(1),
    client_request_id: Optional[str] = Form(None),
    artifact_name: str = Form("model"),
    retention_hours: float = Form(1.0),
    sparse_steps: Optional[int] = Form(None),
    sparse_guidance: Optional[float] = Form(None),
    slat_steps: Optional[int] = Form(None),
    slat_guidance: Optional[float] = Form(None),
) -> dict:
    if pipeline is None:
        raise HTTPException(status_code=503, detail="Model chưa tải xong, vui lòng đợi thêm.")

    if client_request_id:
        if len(client_request_id) > 100:
            raise HTTPException(status_code=400, detail="client_request_id quá dài.")
        with jobs_lock:
            existing_id = request_ids.get(client_request_id)
            existing = jobs.get(existing_id) if existing_id else None
        if existing:
            return {"job_id": existing_id, "status": existing["status"], "reused": True}

    uploads: List[UploadFile] = []
    if files:
        uploads.extend(files)
    if file is not None:
        uploads.append(file)

    if not uploads:
        raise HTTPException(status_code=400, detail="Chưa có file ảnh nào được gửi lên.")
    if len(uploads) > MAX_MULTI_IMAGES:
        raise HTTPException(
            status_code=400,
            detail=f"Chỉ hỗ trợ tối đa {MAX_MULTI_IMAGES} ảnh cho mỗi mô hình.",
        )

    if job_queue.full():
        raise HTTPException(status_code=429, detail="Hàng đợi đã đầy, vui lòng thử lại sau.")

    algo = multi_algo.strip().lower()
    if algo not in ("stochastic", "multidiffusion"):
        algo = "stochastic"

    parsed_images: List[Image.Image] = []
    for idx, up in enumerate(uploads):
        raw_bytes = await up.read(MAX_UPLOAD_BYTES + 1)
        if len(raw_bytes) > MAX_UPLOAD_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"Ảnh thứ {idx + 1} vượt quá giới hạn 10 MB.",
            )
        try:
            img = Image.open(io.BytesIO(raw_bytes))
            if img.width * img.height > MAX_IMAGE_PIXELS:
                raise HTTPException(
                    status_code=413,
                    detail=f"Ảnh thứ {idx + 1} vượt quá giới hạn 20 megapixel.",
                )
            img.verify()
            img = Image.open(io.BytesIO(raw_bytes))
            img.load()
            parsed_images.append(img)
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=400,
                detail=f"File ảnh thứ {idx + 1} ({up.filename}) không hợp lệ: {exc}",
            ) from exc

    _cleanup_expired_jobs()
    if not math.isfinite(simplify) or not math.isfinite(retention_hours):
        raise HTTPException(status_code=400, detail="Thông số simplify/retention không hợp lệ.")
    simplify_clamped = max(0.5, min(0.98, float(simplify)))
    tex_size = int(texture_size) if int(texture_size) in (512, 1024, 2048) else 1024
    if not (0 <= seed <= 2**32 - 1):
        raise HTTPException(status_code=400, detail="Seed phải nằm trong khoảng 0 đến 2^32-1.")
    sampler = {}
    for key, steps, guidance in (
        ("sparse_structure_sampler_params", sparse_steps, sparse_guidance),
        ("slat_sampler_params", slat_steps, slat_guidance),
    ):
        params = {}
        if steps is not None:
            if not 1 <= steps <= 100:
                raise HTTPException(status_code=400, detail="Sampling steps phải từ 1 đến 100.")
            params["steps"] = steps
        if guidance is not None:
            if not math.isfinite(guidance) or not 0 <= guidance <= 20:
                raise HTTPException(status_code=400, detail="Guidance strength phải từ 0 đến 20.")
            params["cfg_strength"] = guidance
        if params:
            sampler[key] = params

    job_id = uuid.uuid4().hex[:10]
    job_dir = OUTPUT_ROOT / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    for idx, img in enumerate(parsed_images):
        img.save(job_dir / f"input_{idx}.png", format="PNG")

    with jobs_lock:
        # A second tab may submit the same key while the first request is parsing images.
        if client_request_id and client_request_id in request_ids:
            existing_id = request_ids[client_request_id]
            existing = jobs.get(existing_id)
            if existing:
                shutil.rmtree(job_dir, ignore_errors=True)
                return {"job_id": existing_id, "status": existing["status"], "reused": True}
        jobs[job_id] = {
            "job_id": job_id,
            "status": "queued",
            "mode": "multi_view" if len(parsed_images) > 1 else "single",
            "image_count": len(parsed_images),
            "step": "Đang chờ trong hàng đợi...",
            "error": None,
            "extents_xyz": None,
            "vertices": None,
            "faces": None,
            "created_at": time.time(),
            "started_at": None,
            "finished_at": None,
            "client_request_id": client_request_id,
            "artifact_name": artifact_name[:120],
            "seed": seed,
            "ttl_seconds": int(max(1, min(24, retention_hours)) * 3600),
        }
        if client_request_id:
            request_ids[client_request_id] = job_id

    try:
        job_queue.put_nowait(
            {
                "job_id": job_id,
                "job_dir": str(job_dir),
                "image_count": len(parsed_images),
                "multi_algo": algo,
                "simplify": simplify_clamped,
                "texture_size": tex_size,
                "seed": int(seed),
                "sampler": sampler,
            }
        )
    except queue.Full as exc:
        with jobs_lock:
            jobs.pop(job_id, None)
            if client_request_id:
                request_ids.pop(client_request_id, None)
        shutil.rmtree(job_dir, ignore_errors=True)
        raise HTTPException(
            status_code=429, detail="Hàng đợi đã đầy, vui lòng thử lại sau."
        ) from exc

    _persist_job(job_id)
    return {
        "job_id": job_id,
        "status": "queued",
        "mode": "multi_view" if len(parsed_images) > 1 else "single",
        "image_count": len(parsed_images),
    }


@app.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: str) -> dict:
    with jobs_lock:
        job = jobs.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Không tìm thấy job.")
        if job["status"] != "queued":
            raise HTTPException(status_code=409, detail="Chỉ hủy được job chưa bắt đầu inference.")
        job.update(status="cancelled", step="Đã hủy trước khi chạy", finished_at=time.time())
    _persist_job(job_id)
    return {"job_id": job_id, "status": "cancelled"}


@app.get("/jobs/{job_id}")
def get_job(job_id: str) -> dict:
    with jobs_lock:
        job = jobs.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Không tìm thấy job.")
        result = dict(job)

    if result["status"] == "done":
        result["downloads"] = {
            fmt: f"/jobs/{job_id}/download/{fmt}" for fmt in ("glb", "stl", "obj", "ply")
        }
    return result


@app.get("/jobs/{job_id}/download/{fmt}")
def download_model(
    job_id: str,
    fmt: str,
    height_mm: float = Query(0.0, ge=0.0, le=10000.0),
) -> FileResponse:
    fmt = fmt.lower().strip()
    if fmt not in ALLOWED_FORMATS:
        raise HTTPException(status_code=400, detail="Định dạng không hỗ trợ (chỉ glb, stl, obj, ply).")

    with jobs_lock:
        job = jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Không tìm thấy job.")
    if job["status"] != "done":
        raise HTTPException(status_code=409, detail="Mô hình chưa xử lý xong.")

    job_dir = OUTPUT_ROOT / job_id
    download_name = f"{_safe_name(job.get('artifact_name', 'model'))}_{job_id}"
    src_path = job_dir / f"model.{fmt}"
    if not src_path.exists():
        raise HTTPException(status_code=404, detail="Không tìm thấy file đầu ra.")

    # PLY là 3D Gaussian splats nên trả nguyên bản
    if height_mm <= 0 or fmt == "ply":
        return FileResponse(
            path=str(src_path),
            media_type=MEDIA_TYPES[fmt],
            filename=f"{download_name}.{fmt}",
        )

    size_tag = f"{height_mm:g}".replace(".", "_")
    scaled_path = job_dir / f"model_{size_tag}mm.{fmt}"
    if not scaled_path.exists():
        loaded = trimesh.load(str(src_path))
        if isinstance(loaded, trimesh.Scene):
            bounds = loaded.bounds
            cur_height = float(bounds[1][1] - bounds[0][1])
        elif fmt == "stl":
            # STL đã xoay sang Z-up nên chiều cao là trục Z (index 2)
            cur_height = float(loaded.extents[2])
        else:
            # GLB/OBJ dùng Y-up nên chiều cao là trục Y (index 1)
            cur_height = float(loaded.extents[1])

        if cur_height <= 0:
            raise HTTPException(status_code=500, detail="Kích thước lưới không hợp lệ.")
        loaded.apply_scale(height_mm / cur_height)
        loaded.export(str(scaled_path))

    return FileResponse(
        path=str(scaled_path),
        media_type=MEDIA_TYPES[fmt],
        filename=f"{download_name}_{size_tag}mm.{fmt}",
    )
