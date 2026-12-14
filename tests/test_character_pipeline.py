import json
import math
import tempfile
import unittest
import wave
import struct
from pathlib import Path

from character_pipeline.bvh_writer import payload_to_bvh_text, write_bvh
from character_pipeline.motion_math import (
    OneEuroFilter,
    audio_wav_to_mouth_weights,
    clamp_quat_angle,
    landmarks_to_vrm_quats,
    mp_world_to_zup,
    quat_from_vectors,
    quat_multiply,
    quat_normalize,
    quat_slerp,
    quat_to_euler_zxy_deg,
    quat_yup_to_blender_zup,
    quat_zup_to_yup,
    rodrigues_to_quat,
    sanitize_motion_frames,
    smooth_motion_frames,
    smpl_pose_to_vrm_quats,
    vec_yup_to_blender_zup,
    vec_zup_to_yup,
)
from character_pipeline.packaging import (
    build_outfit_specs,
    check_non_smpl_path,
    create_packaging_manifest,
    resolve_manifest_path,
)
from character_pipeline.render_utils import (
    build_ffmpeg_composite_command,
    compute_eevee_render_config,
    resolve_outfit_visibility_plan,
)
from character_pipeline.schema import (
    VRM_FINGER_BONES,
    VRM_REQUIRED_BONES,
    build_character_manifest,
    validate_license_safe_manifest,
    validate_motion_payload,
)
from character_pipeline.scripts.extract_motion import main as extract_motion_main


class CharacterPipelineSchemaTests(unittest.TestCase):
    def test_vrm_finger_and_required_bone_counts(self) -> None:
        self.assertEqual(len(VRM_REQUIRED_BONES), 17)
        self.assertEqual(len(VRM_FINGER_BONES), 30)

    def test_rejects_smpl_geometry_for_licensing_safety(self) -> None:
        with self.assertRaises(ValueError):
            build_character_manifest(name="Test", geometry_source="smplx")

        with self.assertRaises(ValueError):
            validate_license_safe_manifest(
                {
                    "geometry_source": "mpfb2",
                    "outfits": [{"name": "coat", "source": "SMPL_X_cloth"}],
                }
            )

        manifest = build_character_manifest(
            name="BaoTangAvatar",
            geometry_source="mpfb2",
            outfits=[{"name": "ao_dai", "source": "custom_cc0"}],
        )
        self.assertEqual(manifest["rig_standard"], "vrm1_humanoid")

    def test_validate_motion_payload_rejects_smpl_mesh_fields(self) -> None:
        valid = {
            "fps": 30,
            "frames": [
                {
                    "frame_index": 0,
                    "rotations": {"hips": [1.0, 0.0, 0.0, 0.0], "head": [1.0, 0.0, 0.0, 0.0]},
                    "expressions": {"aa": 0.25},
                }
            ],
        }
        validate_motion_payload(valid)

        with self.assertRaises(ValueError):
            validate_motion_payload({**valid, "smpl_vertices": [[0, 0, 0]]})

        with self.assertRaises(ValueError):
            validate_motion_payload(
                {"fps": 30, "frames": [{"rotations": {"unknownBone": [1, 0, 0, 0]}}]}
            )

        with self.assertRaises(ValueError):
            validate_license_safe_manifest({"geometry_source": ""})

        with self.assertRaises(ValueError):
            validate_motion_payload({"fps": True, "frames": [{"rotations": {}}]})

        with self.assertRaises(ValueError):
            validate_motion_payload({"fps": float("nan"), "frames": [{"rotations": {}}]})

        with self.assertRaises(ValueError):
            check_non_smpl_path("base", "/assets/smplx_base.blend")


class CharacterMotionMathTests(unittest.TestCase):
    def test_yup_to_blender_zup_conversions(self) -> None:
        zup = vec_yup_to_blender_zup((1.0, 2.0, 3.0))
        self.assertEqual(zup, (1.0, -3.0, 2.0))
        self.assertEqual(vec_zup_to_yup(zup), (1.0, 2.0, 3.0))
        q = quat_yup_to_blender_zup((0.0, 0.0, 0.0, 1.0))
        self.assertAlmostEqual(q[0], 1.0)
        q_back = quat_zup_to_yup(quat_yup_to_blender_zup((0.2, 0.4, -0.3, 0.8)))
        self.assertAlmostEqual(abs(q_back[0]), abs(quat_normalize((0.8, 0.2, 0.4, -0.3))[0]), places=5)
        self.assertEqual(mp_world_to_zup((1.0, 2.0, 3.0)), (1.0, 3.0, -2.0))

    def test_quaternion_helpers_and_slerp(self) -> None:
        q = quat_from_vectors((1.0, 0.0, 0.0), (0.0, 1.0, 0.0))
        self.assertAlmostEqual(sum(c * c for c in q), 1.0, places=6)
        half = quat_slerp((1.0, 0.0, 0.0, 0.0), q, 0.5)
        doubled = quat_multiply(half, half)
        for a, b in zip(doubled, q):
            self.assertAlmostEqual(a, b, places=5)

    def test_one_euro_filter_reduces_stationary_jitter(self) -> None:
        flt = OneEuroFilter(min_cutoff=1.0, beta=0.01)
        noisy = [0.05 if i % 2 == 0 else -0.05 for i in range(20)]
        filtered = [flt.filter(v, dt=1.0 / 30.0) for v in noisy]
        self.assertLess(max(abs(v) for v in filtered[-5:]), 0.025)

    def test_clamp_quat_angle_and_sanitize_motion_frames(self) -> None:
        # 170-deg rotation on neck (max 50 deg) should clamp down to <= 50 deg
        half = math.radians(85.0)
        q_extreme = (math.cos(half), math.sin(half), 0.0, 0.0)
        q_clamped = clamp_quat_angle(q_extreme, 50.0)
        angle_deg = math.degrees(2.0 * math.acos(max(-1.0, min(1.0, q_clamped[0]))))
        self.assertAlmostEqual(angle_deg, 50.0, places=3)

        frames = [
            {
                "frame_index": 0,
                "rotations": {
                    "neck": list(q_extreme),
                    "leftIndexProximal": [0.9, 0.2, 0.0, 0.0],
                },
            }
        ]
        cleaned = sanitize_motion_frames(frames, drop_fingers=True, enforce_limits=True)
        self.assertNotIn("leftIndexProximal", cleaned[0]["rotations"])
        neck_deg = math.degrees(2.0 * math.acos(max(-1.0, min(1.0, cleaned[0]["rotations"]["neck"][0]))))
        self.assertLessEqual(neck_deg, 50.05)

    def test_smooth_motion_frames_handles_hemisphere_flip(self) -> None:
        frames = [
            {"rotations": {"head": [1.0, 0.0, 0.0, 0.0]}, "expressions": {"aa": 0.0}},
            {"rotations": {"head": [-0.999, -0.01, 0.0, 0.0]}, "expressions": {"aa": 0.8}},
        ]
        out = smooth_motion_frames(frames, fps=30.0)
        self.assertGreater(out[1]["rotations"]["head"][0], 0.5)
        self.assertGreater(out[1]["expressions"]["aa"], 0.0)

    def test_audio_wav_to_mouth_weights(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            wav_path = Path(tmp) / "speech.wav"
            sr = 16000
            total = sr  # 1 second
            samples = []
            for i in range(total):
                # Silent first half, loud sine second half
                amp = 0 if i < sr // 2 else int(12000 * math.sin(2 * math.pi * 440 * i / sr))
                samples.append(amp)
            with wave.open(str(wav_path), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sr)
                wf.writeframes(struct.pack(f"<{len(samples)}h", *samples))

            weights = audio_wav_to_mouth_weights(wav_path, fps=10.0)
            self.assertEqual(len(weights), 10)
            self.assertLess(weights[2], 0.05)
            self.assertGreater(weights[-2], 0.5)


class CharacterPackagingTests(unittest.TestCase):
    def test_build_outfit_specs_and_default_masks(self) -> None:
        specs = build_outfit_specs(
            ["ao_dai=/tmp/ao_dai.glb", "vest=/tmp/vest.glb"],
            ["vest=mask_arms"],
        )
        self.assertEqual([s.name for s in specs], ["ao_dai", "vest"])
        self.assertEqual(specs[0].mask_group, "mask_torso")
        self.assertEqual(specs[1].mask_group, "mask_arms")
        self.assertEqual(specs[0].object_name, "outfit_ao_dai")

    def test_rejects_smpl_paths_and_invalid_masks(self) -> None:
        with self.assertRaises(ValueError):
            build_outfit_specs(["coat=/assets/smplx_coat.glb"])

        with self.assertRaises(ValueError):
            build_outfit_specs(["ao_dai=/tmp/a.glb"], ["ao_dai=bad_group"])

        with self.assertRaises(ValueError):
            build_outfit_specs(["ao_dai=/tmp/a.glb"], ["vest=mask_torso"])

    def test_create_packaging_manifest_and_path_resolution(self) -> None:
        specs = build_outfit_specs(["ao_dai=assets/ao_dai.glb", "vest=assets/vest.glb"])
        manifest_path = resolve_manifest_path(out_vrm="outputs/hero.vrm", out_glb="outputs/hero.glb")
        self.assertEqual(manifest_path, Path("outputs/hero.manifest.json"))

        manifest = create_packaging_manifest(
            name="GuideHero",
            outfits=specs,
            out_vrm="outputs/hero.vrm",
            out_glb="outputs/hero.glb",
            stress_test_report={"passed": True, "poses": [{"pose": "arm_raise_90", "evaluated_ok": True}]},
        )
        self.assertEqual(len(manifest["outfits"]), 2)
        self.assertTrue(manifest["stress_test"]["passed"])


class CharacterMocapAndBvhTests(unittest.TestCase):
    def _write_test_wav(self, wav_path: Path, sr: int = 16000, seconds: float = 0.5) -> None:
        total = int(sr * seconds)
        samples = [int(10000 * math.sin(2 * math.pi * 300 * i / sr)) for i in range(total)]
        with wave.open(str(wav_path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(struct.pack(f"<{len(samples)}h", *samples))

    def test_landmarks_to_vrm_quats_and_finger_bones(self) -> None:
        pose = [(0.0, 0.0, 0.0) for _ in range(33)]
        # MP Y-down: y=-1 is up, x=+0.3 is left arm in MP world space
        pose[7] = (-0.08, -1.65, 0.0)
        pose[8] = (0.08, -1.65, 0.0)
        pose[11] = (0.18, -1.40, 0.0)
        pose[12] = (-0.18, -1.40, 0.0)
        pose[13] = (0.18, -1.70, 0.0)  # left elbow raised straight up!
        pose[15] = (0.18, -1.95, 0.0)  # left wrist straight up!
        pose[14] = (-0.45, -1.40, 0.0)
        pose[16] = (-0.70, -1.40, 0.0)
        pose[23] = (0.10, -0.90, 0.0)
        pose[24] = (-0.10, -0.90, 0.0)
        pose[25] = (0.10, -0.45, 0.0)
        pose[27] = (0.10, 0.0, 0.0)
        pose[26] = (-0.10, -0.45, 0.0)
        pose[28] = (-0.10, 0.0, 0.0)

        left_hand = [(0.0, 0.0, 0.0)] * 21
        left_hand[5] = (0.05, 0.0, 0.0)
        left_hand[6] = (0.09, 0.0, 0.0)
        left_hand[7] = (0.12, -0.02, 0.0)
        left_hand[8] = (0.14, -0.04, 0.0)

        rots = landmarks_to_vrm_quats(pose, left_hand=left_hand)
        self.assertIn("leftUpperArm", rots)
        self.assertIn("leftIndexProximal", rots)
        # Raised upper arm differs clearly from identity [1, 0, 0, 0]
        self.assertLess(abs(rots["leftUpperArm"][0]), 0.9)

    def test_rodrigues_euler_and_smpl_pose_mapping(self) -> None:
        q = rodrigues_to_quat((0.0, 0.0, math.pi / 2.0))
        rz, rx, ry = quat_to_euler_zxy_deg(q)
        self.assertAlmostEqual(rz, 90.0, places=2)
        self.assertAlmostEqual(abs(rx) + abs(ry), 0.0, places=2)

        # Gimbal-lock branch (rx = +90 deg, rz = +90 deg -> q = (0.5, 0.5, 0.5, 0.5))
        rz_g, rx_g, ry_g = quat_to_euler_zxy_deg((0.5, 0.5, 0.5, 0.5))
        self.assertAlmostEqual(rx_g, 90.0, places=2)
        self.assertAlmostEqual(rz_g, 90.0, places=2)
        self.assertAlmostEqual(ry_g, 0.0, places=2)

        body_21 = [[0.0, 0.0, 0.0] for _ in range(21)]
        body_21[15] = [0.5, 0.0, 0.0]
        rots = smpl_pose_to_vrm_quats(body_21)
        self.assertIn("leftUpperArm", rots)
        self.assertGreater(abs(rots["leftUpperArm"][1]), 0.2)

    def test_bvh_writer_and_extract_motion_gvhmr_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            gvhmr_json = tmp_dir / "gvhmr.json"
            wav_path = tmp_dir / "speech.wav"
            out_motion = tmp_dir / "motion.json"
            out_bvh = tmp_dir / "motion.bvh"

            self._write_test_wav(wav_path, seconds=0.5)
            body_pose = [[[0.0, 0.0, 0.0] for _ in range(21)] for _ in range(5)]
            body_pose[2][15] = [0.0, 0.6, 0.0]
            gvhmr_json.write_text(
                json.dumps(
                    {
                        "fps": 10.0,
                        "body_pose": body_pose,
                        "global_orient": [[0.0, 0.0, 0.0]] * 5,
                        "transl": [[0.0, 0.9, 0.0]] * 5,
                    }
                ),
                encoding="utf-8",
            )

            rc = extract_motion_main(
                [
                    "--video",
                    "dummy.mp4",
                    "--backend",
                    "gvhmr",
                    "--gvhmr-result",
                    str(gvhmr_json),
                    "--audio",
                    str(wav_path),
                    "--out-motion",
                    str(out_motion),
                    "--out-bvh",
                    str(out_bvh),
                ]
            )
            self.assertEqual(rc, 0)
            payload = json.loads(out_motion.read_text(encoding="utf-8"))
            validate_motion_payload(payload)
            self.assertEqual(len(payload["frames"]), 5)
            self.assertGreater(payload["frames"][2]["expressions"]["aa"], 0.1)

            bvh_text = payload_to_bvh_text(payload)
            self.assertIn("HIERARCHY", bvh_text)
            self.assertIn("Frames: 5", bvh_text)
            self.assertTrue(out_bvh.exists())


class CharacterRenderAndCompositeTests(unittest.TestCase):
    def test_resolve_outfit_visibility_plan(self) -> None:
        plan = resolve_outfit_visibility_plan(
            ["CanonicalArmature", "CanonicalBody", "outfit_ao_dai", "outfit_vest"],
            {"ao_dai": "mask_torso", "vest": "mask_arms"},
            "vest",
        )
        self.assertEqual(plan["active_outfit"], "vest")
        self.assertEqual(plan["visible_objects"], ["outfit_vest"])
        self.assertEqual(plan["hidden_objects"], ["outfit_ao_dai"])
        self.assertEqual(plan["active_mask_modifier"], "Mask_mask_arms")

        with self.assertRaises(ValueError):
            resolve_outfit_visibility_plan(["outfit_ao_dai"], {}, "missing")

    def test_ffmpeg_composite_command_and_eevee_config(self) -> None:
        cfg = compute_eevee_render_config(width=720, height=1280, fps=30.0, render_depth=True)
        self.assertTrue(cfg["film_transparent"])
        self.assertTrue(cfg["render_depth"])

        cmd = build_ffmpeg_composite_command(
            bg_video="bg.mp4",
            fg_frames_dir="fg",
            out_video="out.mp4",
            fps=30.0,
            audio_source="speech.wav",
            scale_height=1000,
        )
        joined = " ".join(cmd)
        self.assertIn("overlay=x=(W-w)/2:y=H-h:shortest=1[vout]", joined)
        self.assertIn("scale=-1:1000[fg]", joined)
        self.assertIn("2:a?", joined)

    def test_comfy_template_and_colab_notebook_valid_json(self) -> None:
        repo_root = Path(__file__).resolve().parents[1]
        comfy = json.loads(
            (repo_root / "character_pipeline/comfy_workflows/relight_composite_template.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertIn("1", comfy)
        nb = json.loads(
            (repo_root / "character_pipeline/colab_pipeline.ipynb").read_text(encoding="utf-8")
        )
        self.assertGreaterEqual(len(nb["cells"]), 4)


if __name__ == "__main__":
    unittest.main()
