import os

# Must be set before importing trellis modules
os.environ.setdefault("ATTN_BACKEND", "xformers")
os.environ.setdefault("SPCONV_ALGO", "native")

import asyncio
import gc
import io
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
import torch
import trimesh
from fastapi import Body, FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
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
VALID_GARMENT_MODES = {"", "hunyuan", "trellis_mv"}
MIRROR_ID_RE = re.compile(r"^mirror_[a-f0-9]{10}$")
gpu_lock = threading.Lock()
tryon_semaphore = threading.Semaphore(2)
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
JOB_TTL_SECONDS = 60 * 60
CLEANUP_INTERVAL_SECONDS = 5 * 60

pipeline: Optional[TrellisImageTo3DPipeline] = None
job_queue: "queue.Queue[dict]" = queue.Queue(maxsize=MAX_PENDING_JOBS)
jobs: Dict[str, dict] = {}
jobs_lock = threading.Lock()
cleanup_stop = threading.Event()


def _update_job(job_id: str, **fields) -> None:
    with jobs_lock:
        if job_id in jobs:
            jobs[job_id].update(fields)


def _cancel_requested(job_id: str) -> bool:
    with jobs_lock:
        return bool(jobs.get(job_id, {}).get("cancel_requested"))


def _safe_job_name(value: str, job_id: str) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(value or "")).strip().strip(".")
    name = re.sub(r"\.(?:glb|stl|obj|ply|png|jpe?g|webp)$", "", name, flags=re.IGNORECASE)
    return name[:120] or f"trellis_{job_id}"


@contextmanager
def _offload_trellis_to_cpu():
    """Temporarily move TRELLIS pipeline off CUDA so secondary GPU models have full VRAM."""
    moved = False
    if pipeline is not None and hasattr(pipeline, "cpu"):
        pipeline.cpu()
        moved = True
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    try:
        yield
    finally:
        if moved and pipeline is not None and hasattr(pipeline, "cuda"):
            pipeline.cuda()


def _extract_mesh_stats(mesh_obj) -> tuple:
    """Safely extract (extents_xyz, vertices, faces) from a Trimesh, Scene, or test fake."""
    raw_extents = getattr(mesh_obj, "extents", None)
    extents = [round(float(v), 5) for v in raw_extents] if raw_extents is not None else None
    verts = getattr(mesh_obj, "vertices", None)
    faces = getattr(mesh_obj, "faces", None)
    v_count = int(len(verts)) if verts is not None else None
    f_count = int(len(faces)) if faces is not None else None
    return extents, v_count, f_count


def _export_zup_stl(mesh_obj, out_stl: Path) -> None:
    """Rotate Y-up mesh (+pi/2 around X) to Z-up before exporting STL for 3D printing."""
    verts = getattr(mesh_obj, "vertices", None)
    faces = getattr(mesh_obj, "faces", None)
    if verts is not None and faces is not None and hasattr(trimesh, "Trimesh"):
        stl_mesh = trimesh.Trimesh(vertices=verts.copy(), faces=faces.copy())
        if hasattr(stl_mesh, "apply_transform") and hasattr(trimesh, "transformations"):
            stl_mesh.apply_transform(trimesh.transformations.rotation_matrix(np.pi / 2, [1, 0, 0]))
        stl_mesh.export(str(out_stl))
    else:
        mesh_obj.export(str(out_stl))


def _run_fashn_tryon_image(
    garment_path: Path,
    gender: str,
    category: str,
    job_dir: Path,
    person_path: Optional[Path] = None,
    seed: int = 42,
) -> Path:
    """Dress either `person_path` or the built-in template with `garment_path` and save 1024px RGBA."""
    from character_pipeline.static_garment_3d import prepare_square_rgba, resolve_person_template

    rgba_path = job_dir / "char_custom_rgba.png"
    target_person = Path(person_path) if person_path is not None else resolve_person_template(gender)
    weights_dir = Path(
        os.environ.get(
            "FASHN_WEIGHTS_DIR",
            str(TRELLIS_ROOT / "comfy_character_pipeline/weights/fashn_vton_1_5"),
        )
    )
    with _offload_trellis_to_cpu():
        try:
            from fashn_vton import TryOnPipeline  # type: ignore

            person_img = Image.open(target_person).convert("RGB")
            garment_img = Image.open(garment_path).convert("RGB")
            vton = TryOnPipeline(weights_dir=str(weights_dir))
            dressed_rgb = vton(
                person_image=person_img,
                garment_image=garment_img,
                category=category,
                num_timesteps=20,
                seed=int(seed),
            ).images[0]
            del vton
            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
            dressed_rgb.save(job_dir / "char_custom.png")
            prepare_square_rgba(dressed_rgb, size=1024).save(rgba_path)
            return rgba_path
        except ImportError:
            fashn_py = os.environ.get("FASHN_PYTHON", "/usr/bin/python3")
            if not Path(fashn_py).exists():
                raise RuntimeError("FASHN VTON chưa được cài trong môi trường hiện tại.")
            script = (
                "import sys; from pathlib import Path; from PIL import Image; "
                "fsrc = Path('/content/fashn-vton-1.5/src'); "
                "fsrc.exists() and sys.path.insert(0, str(fsrc)); "
                "from fashn_vton import TryOnPipeline; "
                "from character_pipeline.static_garment_3d import prepare_square_rgba; "
                f"vton = TryOnPipeline(weights_dir={str(weights_dir)!r}); "
                f"p = Image.open({str(target_person)!r}).convert('RGB'); "
                f"g = Image.open({str(garment_path)!r}).convert('RGB'); "
                f"img = vton(person_image=p, garment_image=g, category={category!r}, num_timesteps=20, seed={int(seed)}).images[0]; "
                f"img.save({str(job_dir / 'char_custom.png')!r}); "
                f"prepare_square_rgba(img, size=1024).save({str(rgba_path)!r})"
            )
            try:
                subprocess.run([fashn_py, "-c", script], cwd=str(TRELLIS_ROOT), capture_output=True, text=True, check=True)
            except subprocess.CalledProcessError as exc:
                tail = ((exc.stderr or "") + "\n" + (exc.stdout or "")).strip()[-600:]
                print(f"[FASHN VTON ERROR] exit={exc.returncode}\n{tail}", flush=True)
                raise RuntimeError(f"FASHN VTON lỗi (exit {exc.returncode}); xem log server hoặc thông báo ngắn: {tail[-240:]}") from exc
            return rgba_path


async def _read_validated_image_upload(up: UploadFile, label: str) -> Image.Image:
    """Validate byte size, pixel count, and Pillow integrity for an uploaded image."""
    raw_bytes = await up.read(MAX_UPLOAD_BYTES + 1)
    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail=f"{label} vượt quá giới hạn 10 MB.")
    try:
        img = Image.open(io.BytesIO(raw_bytes))
        if img.width * img.height > MAX_IMAGE_PIXELS:
            raise HTTPException(status_code=413, detail=f"{label} vượt quá giới hạn 20 megapixel.")
        img.verify()
        img = Image.open(io.BytesIO(raw_bytes))
        img.load()
        return img
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"{label} ({up.filename}) không hợp lệ: {exc}") from exc


def _run_mirror_2d_pipeline(
    garment_path: Path,
    mirror_dir: Path,
    person_path: Optional[Path],
    gender: str,
    category: str,
    hair_id: str,
    seed: int,
) -> dict:
    """Run optional HairFastGAN preset hair transfer + FASHN VTON sequentially for /tryon-2d."""
    from character_pipeline.virtual_mirror_2d import run_virtual_mirror_2d

    def _vton_via_env(dressed_head_person: Image.Image, _garment: Image.Image, cat: str) -> Image.Image:
        staged_person = mirror_dir / "mirror_person_ready.png"
        dressed_head_person.convert("RGB").save(staged_person)
        _run_fashn_tryon_image(
            garment_path=garment_path,
            gender=gender,
            category=cat,
            job_dir=mirror_dir,
            person_path=staged_person,
            seed=seed,
        )
        with Image.open(mirror_dir / "char_custom.png") as out_img:
            return out_img.convert("RGB")

    with gpu_lock, _offload_trellis_to_cpu():
        return run_virtual_mirror_2d(
            garment_path=garment_path,
            out_dir=mirror_dir,
            person_path=person_path,
            gender=gender,
            category=category,
            hair_id=hair_id,
            seed=seed,
            vton_fn=_vton_via_env,
        )


def _load_zero123_pipeline():
    """Load Zero123++ multi-view diffusion pipeline cleanly when diffusers is installed."""
    try:
        from diffusers import DiffusionPipeline, EulerAncestralDiscreteScheduler  # type: ignore

        z123 = DiffusionPipeline.from_pretrained(
            "sudo-ai/zero123plus-v1.2",
            custom_pipeline="sudo-ai/zero123plus-pipeline",
            torch_dtype=torch.float16,
        )
        z123.scheduler = EulerAncestralDiscreteScheduler.from_config(
            z123.scheduler.config,
            timestep_spacing="trailing",
        )
        if torch.cuda.is_available():
            z123.to("cuda")
        return z123
    except Exception:
        return None


def _process_garment_job(task: dict) -> None:
    """Process a static garment-to-3D job using either Hunyuan3D-2 or Zero123++ + TRELLIS-MV."""
    from character_pipeline.static_garment_3d import run_hunyuan_static, run_trellis_multiview_static

    job_id = task["job_id"]
    job_dir = Path(task["job_dir"])
    garment_mode = task["garment_mode"]
    gender = task.get("model_gender", "female")
    category = task.get("garment_category", "one-pieces")
    simplify = float(task.get("simplify", 0.90))
    texture_size = int(task.get("texture_size", 2048))
    seed = int(task.get("seed", 1))
    multi_algo = task.get("multi_algo", "stochastic")

    prebuilt_rgba = task.get("prebuilt_rgba")
    if prebuilt_rgba and Path(prebuilt_rgba).is_file():
        rgba_path = Path(prebuilt_rgba)
        garment_path = next(
            (p for p in sorted(job_dir.iterdir()) if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}),
            rgba_path,
        )
    else:
        garment_path = next(
            (p for p in sorted(job_dir.iterdir()) if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}),
            None,
        )
        if garment_path is None:
            raise RuntimeError("Không tìm thấy ảnh trang phục đầu vào.")

        _update_job(job_id, status="processing", step="Đang thử đồ lên người mẫu (FASHN VTON)...")
        rgba_path = _run_fashn_tryon_image(garment_path, gender, category, job_dir, seed=seed)
    if _cancel_requested(job_id):
        return

    glb_path = job_dir / "model.glb"
    if garment_mode == "hunyuan":
        _update_job(job_id, status="processing", step="Đang dựng nhân vật 3D với Hunyuan3D-2...")
        hy_py = os.environ.get("HUNYUAN_PYTHON", "/content/miniconda3/envs/hunyuan/bin/python")
        with _offload_trellis_to_cpu():
            if Path(hy_py).exists():
                try:
                    subprocess.run(
                        [
                            hy_py,
                            "-m",
                            "character_pipeline.static_garment_3d",
                            "--gender",
                            gender,
                            "--category",
                            category,
                            "--garment",
                            str(garment_path),
                            "--dressed-rgba",
                            str(rgba_path),
                            "--engine",
                            "hunyuan",
                            "--out-dir",
                            str(job_dir),
                            "--seed",
                            str(seed),
                        ],
                        cwd=str(TRELLIS_ROOT),
                        capture_output=True,
                        text=True,
                        check=True,
                    )
                except subprocess.CalledProcessError as exc:
                    tail = ((exc.stderr or "") + "\n" + (exc.stdout or "")).strip()[-600:]
                    print(f"[HUNYUAN ERROR] exit={exc.returncode}\n{tail}", flush=True)
                    raise RuntimeError(f"Hunyuan3D-2 lỗi (exit {exc.returncode}): {tail[-240:]}") from exc
                produced_glb = job_dir / "static_hunyuan.glb"
                if not produced_glb.is_file():
                    raise RuntimeError("Hunyuan3D-2 chạy xong nhưng không tạo được file static_hunyuan.glb.")
                shutil.move(str(produced_glb), str(glb_path))
            else:
                dressed_rgba = Image.open(rgba_path).convert("RGBA")
                run_hunyuan_static(dressed_rgba, glb_path)
    else:
        _update_job(job_id, status="processing", step="Đang tạo đa góc nhìn (Zero123++) + TRELLIS...")
        z123 = None
        dressed_rgba = Image.open(rgba_path).convert("RGBA")
        try:
            if pipeline is not None and hasattr(pipeline, "cpu"):
                pipeline.cpu()
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            z123 = _load_zero123_pipeline()
            run_trellis_multiview_static(
                dressed_rgba,
                glb_path,
                trellis_pipeline=pipeline,
                zero123_pipe=z123,
                seed=seed,
                simplify=simplify,
                texture_size=texture_size,
                multi_algo=multi_algo,
            )
        finally:
            if z123 is not None:
                del z123
                gc.collect()
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            if pipeline is not None and hasattr(pipeline, "cuda"):
                pipeline.cuda()

    if _cancel_requested(job_id):
        return

    _update_job(job_id, status="processing", step="Đang xuất STL/OBJ/PLY...", preview_ready=True)
    mesh = trimesh.load(str(glb_path), force="mesh")
    _export_zup_stl(mesh, job_dir / "model.stl")
    for fmt in ("obj", "ply"):
        mesh.export(str(job_dir / f"model.{fmt}"))
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
    extents, v_count, f_count = _extract_mesh_stats(mesh)
    _update_job(
        job_id,
        status="done",
        step="Hoàn tất",
        extents_xyz=extents,
        vertices=v_count,
        faces=f_count,
        finished_at=time.time(),
        preview_ready=True,
    )


def _process_single_job(task: dict) -> None:
    job_id = task["job_id"]
    job_dir = Path(task["job_dir"])
    image_count = task["image_count"]
    multi_algo = task["multi_algo"]
    simplify = task["simplify"]
    texture_size = task["texture_size"]
    seed = task["seed"]
    if task.get("garment_mode"):
        _process_garment_job(task)
        return

    images = []
    for idx in range(image_count):
        with Image.open(job_dir / f"input_{idx}.png") as source:
            images.append(source.copy())
    if _cancel_requested(job_id):
        return

    if image_count == 1:
        _update_job(job_id, status="processing", step="Đang tạo cấu trúc 3D từ ảnh...")
        outputs = pipeline.run(images[0], seed=seed)
    else:
        _update_job(
            job_id,
            status="processing",
            step=f"Đang gộp {image_count} góc ảnh thành 3D ({multi_algo})...",
        )
        outputs = pipeline.run_multi_image(images, seed=seed, mode=multi_algo)

    if _cancel_requested(job_id):
        return
    torch.cuda.empty_cache()

    _update_job(job_id, step="Đang xuất lưới 3D và texture...")
    mesh = postprocessing_utils.to_glb(
        outputs["gaussian"][0],
        outputs["mesh"][0],
        simplify=simplify,
        texture_size=texture_size,
        verbose=False,
    )
    if _cancel_requested(job_id):
        return

    # 1. GLB (Y-up, có màu/texture để xem trên web & mở Blender)
    mesh.export(str(job_dir / "model.glb"))
    _update_job(job_id, preview_ready=True, step="Mô hình 3D đã sẵn sàng; đang xuất các định dạng còn lại...")
    if _cancel_requested(job_id):
        return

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
    cutoff = (time.time() if now is None else now) - JOB_TTL_SECONDS
    with jobs_lock:
        expired = [
            job_id for job_id, job in jobs.items()
            if job["status"] in ("done", "error")
            and job["finished_at"] is not None
            and job["finished_at"] < cutoff
        ]
        for job_id in expired:
            del jobs[job_id]

    for job_id in expired:
        shutil.rmtree(OUTPUT_ROOT / job_id, ignore_errors=True)

    for mirror_dir in OUTPUT_ROOT.glob("mirror_*"):
        if mirror_dir.is_dir():
            try:
                if mirror_dir.stat().st_mtime < cutoff:
                    shutil.rmtree(mirror_dir, ignore_errors=True)
            except OSError:
                pass


def _cleanup_loop() -> None:
    while not cleanup_stop.wait(CLEANUP_INTERVAL_SECONDS):
        _cleanup_expired_jobs()


def _worker_loop() -> None:
    while True:
        task = job_queue.get()
        job_id = task["job_id"]
        with jobs_lock:
            job = jobs.get(job_id)
            if job is not None:
                job.update(status="processing", step="Đang chuẩn bị xử lý trên GPU...")
        try:
            if job is not None:
                with gpu_lock:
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
            with jobs_lock:
                cancelled = bool(jobs.get(job_id, {}).get("cancel_requested"))
            if cancelled:
                shutil.rmtree(OUTPUT_ROOT / job_id, ignore_errors=True)
                torch.cuda.empty_cache()
                with jobs_lock:
                    jobs.pop(job_id, None)
            job_queue.task_done()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global pipeline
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
    }


@app.get("/hair-presets")
def get_hair_presets() -> dict:
    from character_pipeline.virtual_mirror_2d import list_hair_presets

    return {"presets": list_hair_presets()}


@app.post("/tryon-2d")
async def create_tryon_2d(
    garment_image: UploadFile = File(...),
    person_image: Optional[UploadFile] = File(None),
    model_gender: str = Form("female"),
    garment_category: str = Form("one-pieces"),
    hair_id: str = Form("keep"),
    seed: int = Form(42),
) -> dict:
    from character_pipeline.static_garment_3d import validate_static_garment_args
    from character_pipeline.virtual_mirror_2d import resolve_hair_preset

    normalized_gender = str(model_gender or "female").strip().lower()
    normalized_category = str(garment_category or "one-pieces").strip().lower()
    normalized_hair = str(hair_id or "keep").strip().lower()
    try:
        validate_static_garment_args(normalized_gender, normalized_category, "trellis_mv")
        resolve_hair_preset(normalized_hair)
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if not tryon_semaphore.acquire(blocking=False):
        raise HTTPException(status_code=429, detail="Máy chủ đang xử lý nhiều lượt thử đồ, vui lòng thử lại sau.")

    try:
        garment_pil = await _read_validated_image_upload(garment_image, "Ảnh trang phục")
        person_pil = await _read_validated_image_upload(person_image, "Ảnh người") if person_image is not None else None

        await asyncio.to_thread(_cleanup_expired_jobs)
        mirror_id = f"mirror_{uuid.uuid4().hex[:10]}"
        mirror_dir = OUTPUT_ROOT / mirror_id
        mirror_dir.mkdir(parents=True, exist_ok=True)
        garment_path = mirror_dir / "garment.png"
        person_path: Optional[Path] = None

        def _write_inputs():
            garment_pil.save(garment_path, format="PNG")
            if person_pil is not None:
                p_out = mirror_dir / "person.png"
                person_pil.save(p_out, format="PNG")
                return p_out
            return None

        person_path = await asyncio.to_thread(_write_inputs)

        t0 = time.perf_counter()
        try:
            report = await asyncio.to_thread(
                _run_mirror_2d_pipeline,
                garment_path,
                mirror_dir,
                person_path,
                normalized_gender,
                normalized_category,
                normalized_hair,
                int(seed),
            )
        except Exception as exc:
            shutil.rmtree(mirror_dir, ignore_errors=True)
            print(f"[TRYON-2D ERROR] {exc}", flush=True)
            raise HTTPException(status_code=500, detail="Thử đồ / đổi tóc 2D thất bại trên GPU. Kiểm tra log Colab (/tmp/api.log).") from exc
    finally:
        tryon_semaphore.release()

    return {
        "mirror_id": mirror_id,
        "image_url": f"/tryon-2d/{mirror_id}/image",
        "rgba_url": f"/tryon-2d/{mirror_id}/rgba",
        "hair_id": report.get("hair_id", normalized_hair),
        "hair_applied": bool(report.get("hair_applied")),
        "elapsed_s": round(time.perf_counter() - t0, 2),
    }


@app.get("/tryon-2d/{mirror_id}/{kind}")
def get_tryon_2d_asset(mirror_id: str, kind: str) -> FileResponse:
    if not MIRROR_ID_RE.fullmatch(mirror_id):
        raise HTTPException(status_code=400, detail="mirror_id không hợp lệ.")
    filename = {"image": "mirror_result.png", "rgba": "mirror_result_rgba.png"}.get(kind)
    if filename is None:
        raise HTTPException(status_code=400, detail="Loại ảnh chỉ hỗ trợ image hoặc rgba.")
    asset_path = (OUTPUT_ROOT / mirror_id / filename).resolve()
    if not asset_path.is_file():
        raise HTTPException(status_code=404, detail="Ảnh thử đồ không tồn tại hoặc đã hết hạn.")
    return FileResponse(path=str(asset_path), media_type="image/png", filename=f"{mirror_id}_{kind}.png")


@app.post("/jobs")
async def create_job(
    files: Optional[List[UploadFile]] = File(None),
    file: Optional[UploadFile] = File(None),
    name: str = Form(""),
    multi_algo: str = Form("stochastic"),
    simplify: float = Form(0.95),
    texture_size: int = Form(1024),
    seed: int = Form(1),
    garment_mode: str = Form(""),
    model_gender: str = Form("female"),
    garment_category: str = Form("one-pieces"),
    mirror_id: str = Form(""),
) -> dict:
    if pipeline is None:
        raise HTTPException(status_code=503, detail="Model chưa tải xong, vui lòng đợi thêm.")

    normalized_mirror_id = str(mirror_id or "").strip()
    source_mirror_rgba: Optional[Path] = None
    if normalized_mirror_id:
        if not MIRROR_ID_RE.fullmatch(normalized_mirror_id):
            raise HTTPException(status_code=400, detail="mirror_id không hợp lệ.")
        candidate = (OUTPUT_ROOT / normalized_mirror_id / "mirror_result_rgba.png").resolve()
        if not candidate.is_file():
            raise HTTPException(status_code=404, detail="Ảnh thử đồ 2D không tồn tại hoặc đã hết hạn.")
        source_mirror_rgba = candidate

    normalized_garment_mode = str(garment_mode or "").strip().lower()
    if source_mirror_rgba is not None and not normalized_garment_mode:
        normalized_garment_mode = "trellis_mv"
    if normalized_garment_mode not in VALID_GARMENT_MODES:
        raise HTTPException(status_code=400, detail="garment_mode không hợp lệ (hunyuan hoặc trellis_mv).")
    normalized_gender = str(model_gender or "female").strip().lower()
    normalized_category = str(garment_category or "one-pieces").strip().lower()
    if normalized_garment_mode:
        from character_pipeline.static_garment_3d import validate_static_garment_args

        try:
            validate_static_garment_args(normalized_gender, normalized_category, normalized_garment_mode)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    uploads: List[UploadFile] = []
    if files:
        uploads.extend(files)
    if file is not None:
        uploads.append(file)

    if not uploads and source_mirror_rgba is None:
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

    parsed_images: List[Image.Image] = [
        await _read_validated_image_upload(up, f"Ảnh thứ {idx + 1}") for idx, up in enumerate(uploads)
    ]

    _cleanup_expired_jobs()
    job_id = uuid.uuid4().hex[:10]
    safe_name = _safe_job_name(name, job_id)
    job_dir = OUTPUT_ROOT / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    for idx, img in enumerate(parsed_images):
        img.save(job_dir / f"input_{idx}.png", format="PNG")
    prebuilt_rgba: Optional[str] = None
    if source_mirror_rgba is not None:
        copied_rgba = job_dir / "char_custom_rgba.png"
        shutil.copyfile(str(source_mirror_rgba), str(copied_rgba))
        prebuilt_rgba = str(copied_rgba)
        if not parsed_images:
            with Image.open(copied_rgba) as m_img:
                m_img.convert("RGB").save(job_dir / "input_0.png", format="PNG")

    simplify_clamped = max(0.5, min(0.98, float(simplify)))
    tex_size = int(texture_size) if int(texture_size) in (512, 1024, 2048) else 1024
    img_count = len(parsed_images) or (1 if prebuilt_rgba else 0)

    with jobs_lock:
        jobs[job_id] = {
            "job_id": job_id,
            "name": safe_name,
            "status": "queued",
            "mode": "multi_view" if img_count > 1 else "single",
            "image_count": img_count,
            "step": "Đang chờ trong hàng đợi...",
            "error": None,
            "preview_ready": False,
            "extents_xyz": None,
            "vertices": None,
            "faces": None,
            "created_at": time.time(),
            "finished_at": None,
        }

    try:
        job_queue.put_nowait(
            {
                "job_id": job_id,
                "job_dir": str(job_dir),
                "image_count": img_count,
                "multi_algo": algo,
                "simplify": simplify_clamped,
                "texture_size": tex_size,
                "seed": int(seed),
                "garment_mode": normalized_garment_mode,
                "model_gender": normalized_gender,
                "garment_category": normalized_category,
                "prebuilt_rgba": prebuilt_rgba,
            }
        )
    except queue.Full as exc:
        with jobs_lock:
            jobs.pop(job_id, None)
        shutil.rmtree(job_dir, ignore_errors=True)
        raise HTTPException(
            status_code=429, detail="Hàng đợi đã đầy, vui lòng thử lại sau."
        ) from exc

    return {
        "job_id": job_id,
        "name": safe_name,
        "status": "queued",
        "mode": "multi_view" if img_count > 1 else "single",
        "image_count": img_count,
    }


@app.put("/jobs/order")
def reorder_jobs(job_ids: List[str] = Body(..., embed=True)) -> dict:
    with job_queue.mutex:
        queued = list(job_queue.queue)
        by_id = {task["job_id"]: task for task in queued}
        ordered = [by_id[job_id] for job_id in dict.fromkeys(job_ids) if job_id in by_id]
        ordered_ids = {task["job_id"] for task in ordered}
        job_queue.queue.clear()
        job_queue.queue.extend(ordered + [task for task in queued if task["job_id"] not in ordered_ids])
        return {"job_ids": [task["job_id"] for task in job_queue.queue]}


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


@app.patch("/jobs/{job_id}")
def rename_job(job_id: str, name: str = Body(..., embed=True)) -> dict:
    with jobs_lock:
        job = jobs.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy job.")
        job["name"] = _safe_job_name(name, job_id)
        return {"name": job["name"]}


@app.delete("/jobs/{job_id}")
def delete_job(job_id: str) -> dict:
    with jobs_lock:
        job = jobs.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy job.")
        if job["status"] == "processing":
            job["cancel_requested"] = True
            return {"status": "cancel_requested"}
        jobs.pop(job_id)

    # A queued task can still be in the worker queue. Remove it to free a slot.
    removed_from_queue = False
    with job_queue.not_full:
        for task in job_queue.queue:
            if task["job_id"] == job_id:
                job_queue.queue.remove(task)
                job_queue.not_full.notify()
                removed_from_queue = True
                break
    if removed_from_queue:
        job_queue.task_done()
    shutil.rmtree(OUTPUT_ROOT / job_id, ignore_errors=True)
    return {"status": "deleted"}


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
    if job["status"] != "done" and not (fmt == "glb" and height_mm <= 0 and job.get("preview_ready")):
        raise HTTPException(status_code=409, detail="Mô hình chưa xử lý xong.")

    job_dir = OUTPUT_ROOT / job_id
    src_path = job_dir / f"model.{fmt}"
    if not src_path.exists():
        raise HTTPException(status_code=404, detail="Không tìm thấy file đầu ra.")

    # PLY là 3D Gaussian splats nên trả nguyên bản
    if height_mm <= 0 or fmt == "ply":
        return FileResponse(
            path=str(src_path),
            media_type=MEDIA_TYPES[fmt],
            filename=f"{_safe_job_name(job.get('name'), job_id)}.{fmt}",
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
        tmp_scaled = job_dir / f".tmp_{size_tag}mm_{uuid.uuid4().hex[:6]}.{fmt}"
        loaded.export(str(tmp_scaled))
        os.replace(str(tmp_scaled), str(scaled_path))

    return FileResponse(
        path=str(scaled_path),
        media_type=MEDIA_TYPES[fmt],
        filename=f"{_safe_job_name(job.get('name'), job_id)}_{size_tag}mm.{fmt}",
    )
