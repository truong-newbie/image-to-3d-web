"""ComfyUI API workflow builder and graph integrity validator for Wan2.2-Animate FP8."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, Dict, List

from comfy_character_pipeline.chunking import (
    ChunkWindow,
    estimate_24gb_vram_safe,
    plan_frame_chunks,
)
from comfy_character_pipeline.schema import (
    AnimateJobConfig,
    COMMERCIAL_MODEL_REGISTRY,
    validate_animate_config,
)

_DEFAULT_TEMPLATE_PATH = (
    Path(__file__).resolve().parent / "workflows" / "wan22_animate_fp8_template.json"
)


def load_animate_template(template_path: str | Path | None = None) -> Dict[str, Any]:
    path = Path(template_path) if template_path else _DEFAULT_TEMPLATE_PATH
    return json.loads(path.read_text(encoding="utf-8"))


def validate_comfy_graph(graph: Dict[str, Any]) -> None:
    """Validates node IDs, link references (`[node_id, slot]`), non-negative slots, and DAG acyclicity."""
    if not isinstance(graph, dict) or not graph:
        raise ValueError("ComfyUI workflow graph phải là JSON dict không rỗng.")

    node_ids = set(graph.keys())
    deps: Dict[str, List[str]] = {nid: [] for nid in node_ids}
    for node_id, node in graph.items():
        if not isinstance(node, dict) or "class_type" not in node or "inputs" not in node:
            raise ValueError(f"Node '{node_id}' thiếu `class_type` hoặc `inputs`.")
        inputs = node["inputs"]
        if not isinstance(inputs, dict):
            raise ValueError(f"Node '{node_id}': `inputs` phải là dict.")
        for key, val in inputs.items():
            if isinstance(val, list):
                if (
                    len(val) != 2
                    or not isinstance(val[0], str)
                    or not isinstance(val[1], int)
                    or isinstance(val[1], bool)
                    or val[1] < 0
                ):
                    raise ValueError(
                        f"Node '{node_id}' input '{key}' có link không hợp lệ: {val!r}"
                    )
                if val[0] not in node_ids:
                    raise ValueError(
                        f"Node '{node_id}' input '{key}' trỏ tới node không tồn tại '{val[0]}'."
                    )
                if val[0] == node_id:
                    raise ValueError(f"Node '{node_id}' input '{key}' tự tham chiếu chính nó.")
                deps[node_id].append(val[0])

    # Detect multi-node cycles via 3-color DFS
    state: Dict[str, int] = {}  # 1=visiting, 2=visited

    def _visit(nid: str) -> None:
        st = state.get(nid, 0)
        if st == 1:
            raise ValueError(f"ComfyUI workflow chứa vòng lặp phụ thuộc tại node '{nid}'.")
        if st == 2:
            return
        state[nid] = 1
        for dep in deps[nid]:
            _visit(dep)
        state[nid] = 2

    for nid in node_ids:
        if state.get(nid, 0) == 0:
            _visit(nid)


def build_animate_prompt(
    cfg: AnimateJobConfig,
    *,
    reference_image: str,
    driving_video: str,
    chunk: ChunkWindow,
    filename_prefix: str = "wan_animate_chunk",
    template_path: str | Path | None = None,
) -> Dict[str, Any]:
    """Builds a validated single-chunk ComfyUI API prompt dict."""
    validate_animate_config(cfg)
    estimate_24gb_vram_safe(
        width=cfg.width,
        height=cfg.height,
        chunk_frames=chunk.frame_load_cap,
        precision=cfg.precision,
        enable_offload=cfg.enable_offload,
    )

    graph = copy.deepcopy(load_animate_template(template_path))
    model_meta = COMMERCIAL_MODEL_REGISTRY.get(cfg.model_id.strip().lower(), {})
    checkpoint_name = model_meta.get(
        "filename",
        "Wan2_2-Animate-14B_fp8_e4m3fn_scaled_KJ.safetensors",
    )

    fps_val = round(float(cfg.fps), 3)
    graph["1"]["inputs"]["image"] = str(reference_image)
    graph["14"]["inputs"]["width"] = int(cfg.width)
    graph["14"]["inputs"]["height"] = int(cfg.height)

    graph["2"]["inputs"]["video"] = str(driving_video)
    graph["2"]["inputs"]["force_rate"] = fps_val
    graph["2"]["inputs"]["frame_load_cap"] = int(chunk.frame_load_cap)
    graph["2"]["inputs"]["skip_first_frames"] = int(chunk.start_frame)

    graph["15"]["inputs"]["width"] = int(cfg.width)
    graph["15"]["inputs"]["height"] = int(cfg.height)

    graph["3"]["inputs"]["resolution"] = min(int(cfg.width), int(cfg.height))
    graph["4"]["inputs"]["model"] = checkpoint_name
    graph["4"]["inputs"]["quantization"] = cfg.precision
    graph["4"]["inputs"]["load_device"] = "offload_device" if cfg.enable_offload else "main_device"

    graph["10"]["inputs"]["width"] = int(cfg.width)
    graph["10"]["inputs"]["height"] = int(cfg.height)
    graph["10"]["inputs"]["num_frames"] = int(chunk.frame_load_cap)
    graph["10"]["inputs"]["frame_window_size"] = min(77, int(chunk.frame_load_cap))

    graph["11"]["inputs"]["steps"] = int(cfg.steps)
    graph["11"]["inputs"]["cfg"] = float(cfg.cfg)
    graph["11"]["inputs"]["seed"] = int(cfg.seed) + int(chunk.index)

    graph["13"]["inputs"]["frame_rate"] = fps_val
    graph["13"]["inputs"]["filename_prefix"] = filename_prefix

    validate_comfy_graph(graph)
    return graph


def build_chunked_animate_prompts(
    cfg: AnimateJobConfig,
    *,
    reference_image: str,
    driving_video: str,
    total_frames: int,
    prefix_base: str = "wan_animate",
    template_path: str | Path | None = None,
) -> List[Dict[str, Any]]:
    """Plans 24GB-safe chunks and returns one validated prompt payload per chunk."""
    chunks = plan_frame_chunks(
        total_frames,
        chunk_frames=cfg.chunk_frames,
        overlap_frames=cfg.overlap_frames,
    )
    entries: List[Dict[str, Any]] = []
    for chunk in chunks:
        prefix = f"{prefix_base}_chunk_{chunk.index:02d}"
        prompt = build_animate_prompt(
            cfg,
            reference_image=reference_image,
            driving_video=driving_video,
            chunk=chunk,
            filename_prefix=prefix,
            template_path=template_path,
        )
        entries.append({"chunk": chunk.to_dict(), "prompt": prompt})
    return entries
