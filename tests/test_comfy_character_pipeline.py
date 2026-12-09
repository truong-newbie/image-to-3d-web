"""Unit tests for the ComfyUI photorealistic character video pipeline."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from comfy_character_pipeline.chunking import (
    estimate_24gb_vram_safe,
    plan_frame_chunks,
)
from comfy_character_pipeline.composite_utils import (
    build_chromakey_composite_command,
    build_composite_manifest,
    build_rgba_composite_command,
)
from comfy_character_pipeline.schema import (
    AnimateJobConfig,
    OutfitTryOnSpec,
    validate_model_license,
)
from comfy_character_pipeline.scripts.run_animate import (
    _extract_output_video_relpath,
    main as run_animate_main,
)
from comfy_character_pipeline.scripts.run_tryon import main as run_tryon_main
from comfy_character_pipeline.tryon_utils import (
    infer_garment_category,
    parse_garment_args,
    resolve_tryon_output_path,
    snap_dimensions_16,
)
from comfy_character_pipeline.workflow_builder import (
    build_animate_prompt,
    build_chunked_animate_prompts,
    load_animate_template,
    validate_comfy_graph,
)


class ComfyPipelineSchemaAndChunkingTests(unittest.TestCase):
    def test_license_guardrails_block_noncommercial_by_default(self) -> None:
        validate_model_license("fashn-vton-1.5")
        validate_model_license("wan2_2-animate-14b-fp8")
        with self.assertRaises(ValueError):
            validate_model_license("catvton")
        with self.assertRaises(ValueError):
            OutfitTryOnSpec(name="ao_dai", garment_image="a.png", category="one-pieces", model_id="idm-vton")

        # Explicit R&D override allowed when requested
        validate_model_license("catvton", allow_noncommercial=True)

        # Cross-stage model rejection
        with self.assertRaises(ValueError):
            OutfitTryOnSpec(name="ao_dai", garment_image="a.png", category="one-pieces", model_id="birefnet")

    def test_animate_job_config_and_24gb_vram_limits(self) -> None:
        cfg = AnimateJobConfig(width=720, height=1280, chunk_frames=81, overlap_frames=8)
        estimate_24gb_vram_safe(
            width=cfg.width,
            height=cfg.height,
            chunk_frames=cfg.chunk_frames,
            precision=cfg.precision,
            enable_offload=cfg.enable_offload,
        )

        with self.assertRaises(ValueError):
            AnimateJobConfig(width=721, height=1280)  # not divisible by 16

        with self.assertRaises(ValueError):
            AnimateJobConfig(chunk_frames=120)  # exceeds 81-frame 24GB bound

        with self.assertRaises(ValueError):
            AnimateJobConfig(width=1280, height=1280, chunk_frames=81, enable_offload=True)

        with self.assertRaises(ValueError):
            AnimateJobConfig(width=720, height=1280, chunk_frames=41, enable_offload=False)

    def test_plan_frame_chunks_splits_with_overlap_and_safe_tail(self) -> None:
        single = plan_frame_chunks(60, chunk_frames=81, overlap_frames=8)
        self.assertEqual(len(single), 1)
        self.assertEqual(single[0].start_frame, 0)
        self.assertEqual(single[0].frame_load_cap, 60)

        # 150 frames -> chunk 0: 0..81 (trim=0), chunk 1: 73..150 (cap=77, trim=8)
        multi = plan_frame_chunks(150, chunk_frames=81, overlap_frames=8)
        self.assertEqual(len(multi), 2)
        self.assertEqual((multi[0].start_frame, multi[0].end_frame, multi[0].trim_leading), (0, 81, 0))
        self.assertEqual((multi[1].start_frame, multi[1].end_frame, multi[1].trim_leading), (73, 150, 8))

        # Tail shorter than 17 frames (81 + 73 = 154 -> remaining 5 frames from 146..151)
        short_tail = plan_frame_chunks(151, chunk_frames=81, overlap_frames=8)
        self.assertGreaterEqual(short_tail[-1].frame_load_cap, 17)
        self.assertEqual(short_tail[-1].end_frame, 151)


class ComfyPipelineTryOnTests(unittest.TestCase):
    def test_parse_garment_args_with_windows_paths_and_category_inference(self) -> None:
        self.assertEqual(infer_garment_category("ao_dai_do"), "one-pieces")
        self.assertEqual(infer_garment_category("vest_navy"), "tops")
        self.assertEqual(infer_garment_category("quan_au"), "bottoms")
        self.assertEqual(snap_dimensions_16(725, 1277), (720, 1280))

        specs = parse_garment_args(
            [
                r"ao_dai=D:\assets\ao_dai.png",
                r"vest=C:\assets\vest.png:tops",
            ]
        )
        self.assertEqual(specs[0].category, "one-pieces")
        self.assertEqual(specs[0].garment_image, r"D:\assets\ao_dai.png")
        self.assertEqual(specs[1].category, "tops")
        self.assertEqual(specs[1].garment_image, r"C:\assets\vest.png")

        with self.assertRaises(ValueError):
            resolve_tryon_output_path("out", "../evil")

    def test_run_tryon_dry_run_and_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "tryon_out"
            rc = run_tryon_main(
                [
                    "--person",
                    "char.png",
                    "--garment",
                    "ao_dai=ao_dai.png:one-pieces",
                    "--garment",
                    "vest=vest.png:tops",
                    "--out-dir",
                    str(out_dir),
                    "--dry-run",
                ]
            )
            self.assertEqual(rc, 0)
            manifest = json.loads((out_dir / "tryon_manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["license"], "Apache-2.0")
            self.assertEqual(len(manifest["results"]), 2)
            self.assertEqual(manifest["results"][0]["name"], "ao_dai")


class ComfyPipelineWorkflowTests(unittest.TestCase):
    def test_template_graph_integrity_and_broken_link_rejection(self) -> None:
        tpl = load_animate_template()
        validate_comfy_graph(tpl)

        broken = {
            "1": {"class_type": "LoadImage", "inputs": {"image": "a.png"}},
            "2": {"class_type": "WanVideoSampler", "inputs": {"model": ["999", 0]}},
        }
        with self.assertRaises(ValueError):
            validate_comfy_graph(broken)

        cyclic = {
            "1": {"class_type": "A", "inputs": {"in": ["2", 0]}},
            "2": {"class_type": "B", "inputs": {"in": ["1", 0]}},
        }
        with self.assertRaises(ValueError):
            validate_comfy_graph(cyclic)

        rel = _extract_output_video_relpath(
            {"outputs": {"13": {"gifs": [{"filename": "clip.mp4", "subfolder": "wan_chunks"}]}}}
        )
        self.assertEqual(rel, Path("wan_chunks/clip.mp4"))

    def test_build_chunked_prompts_and_dump_prompt_cli(self) -> None:
        cfg = AnimateJobConfig(width=720, height=1280, chunk_frames=81, overlap_frames=8)
        prompts = build_chunked_animate_prompts(
            cfg,
            reference_image="char_ao_dai.png",
            driving_video="actor.mp4",
            total_frames=140,
        )
        self.assertEqual(len(prompts), 2)
        self.assertEqual(prompts[0]["prompt"]["4"]["inputs"]["quantization"], "fp8_e4m3fn")
        self.assertEqual(prompts[1]["prompt"]["2"]["inputs"]["skip_first_frames"], 73)

        # Verify non-commercial custom model override does not KeyError in build_animate_prompt
        custom_cfg = AnimateJobConfig(model_id="custom_rd_model", allow_noncommercial=True)
        from comfy_character_pipeline.chunking import ChunkWindow

        custom_prompt = build_animate_prompt(
            custom_cfg,
            reference_image="ref.png",
            driving_video="drv.mp4",
            chunk=ChunkWindow(0, 0, 41, 0),
        )
        self.assertIn("4", custom_prompt)

        with tempfile.TemporaryDirectory() as tmp:
            dump_path = Path(tmp) / "prompts.json"
            rc = run_animate_main(
                [
                    "--reference",
                    "char_ao_dai.png",
                    "--driving",
                    "actor.mp4",
                    "--out-video",
                    "out.mp4",
                    "--total-frames",
                    "140",
                    "--dump-prompt",
                    str(dump_path),
                ]
            )
            self.assertEqual(rc, 0)
            dumped = json.loads(dump_path.read_text(encoding="utf-8"))
            self.assertEqual(len(dumped), 2)


class ComfyPipelineCompositeTests(unittest.TestCase):
    def test_ffmpeg_rgba_and_chromakey_commands(self) -> None:
        rgba_cmd = build_rgba_composite_command(
            bg_video="bg.mp4",
            fg_frames_dir="fg_rgba",
            out_video="final.mp4",
            fps=24.0,
            audio_source="actor.mp4",
            scale_height=1280,
        )
        joined_rgba = " ".join(rgba_cmd)
        self.assertIn("scale=-2:1280[fg]", joined_rgba)
        self.assertIn("2:a?", joined_rgba)

        chroma_cmd = build_chromakey_composite_command(
            fg_video="fg.mp4",
            bg_video="bg.mp4",
            out_video="final_chroma.mp4",
            audio_source="actor.mp4",
        )
        self.assertIn("colorkey=0x1e293b", " ".join(chroma_cmd))

        chroma_bg_audio = build_chromakey_composite_command(
            fg_video="fg.mp4",
            bg_video="bg.mp4",
            out_video="final_chroma.mp4",
        )
        self.assertIn("0:a?", " ".join(chroma_bg_audio))

        manifest = build_composite_manifest(
            fg_video="fg.mp4",
            bg_video="bg.mp4",
            out_video="final.mp4",
            matte_backend="birefnet",
            audio_source="actor.mp4",
        )
        self.assertEqual(manifest["license"], "MIT")

    def test_colab_notebook_json_and_4_cells(self) -> None:
        nb_path = Path(__file__).resolve().parents[1] / "comfy_character_pipeline" / "colab_comfy_character.ipynb"
        nb = json.loads(nb_path.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(nb["cells"]), 4)


if __name__ == "__main__":
    unittest.main()
