import json
import struct
import unittest
from pathlib import Path

from character_pipeline.guide_bone_map import (
    HUMANOID_TO_GUIDE,
    REQUIRED_HUMANOID,
    parse_motion_specs,
    validate_bone_map,
)
from character_pipeline.guide_checks import (
    JSON_CHUNK,
    MAX_GLB_BYTES,
    MAX_TRIANGLES,
    mesh_primitive_count,
    read_glb_json,
    skinned_mesh_skin_indices,
    validate_limits,
)
from character_pipeline.procedural_gestures import gesture_keys


class GuideBoneMapTests(unittest.TestCase):
    def test_map_covers_required_bones_without_duplicates(self):
        self.assertTrue(set(REQUIRED_HUMANOID).issubset(HUMANOID_TO_GUIDE))
        self.assertEqual(len(set(HUMANOID_TO_GUIDE.values())), len(HUMANOID_TO_GUIDE))

    def test_validate_bone_map_reports_missing_names(self):
        src = [names[0] for names in (
            ("Hips",), ("Spine",), ("Chest",), ("UpperChest",), ("Neck",), ("Head",),
            ("LeftShoulder",), ("LeftArm",), ("LeftForeArm",), ("LeftHand",),
            ("RightShoulder",), ("RightArm",), ("RightForeArm",), ("RightHand",),
            ("LeftUpLeg",), ("LeftLeg",), ("LeftFoot",),
            ("RightUpLeg",), ("RightLeg",), ("RightFoot",),
        )]
        dst = list(HUMANOID_TO_GUIDE.values())
        self.assertEqual(validate_bone_map(src, dst), [])
        self.assertEqual(validate_bone_map(src[:-1], dst), ["rightFoot"])

    def test_parse_motion_specs_and_validation(self):
        parsed = parse_motion_specs(["wave=outputs/wave.json", "greet=outputs/greet.json"])
        self.assertEqual(parsed, {"wave": "outputs/wave.json", "greet": "outputs/greet.json"})
        with self.assertRaises(ValueError):
            parse_motion_specs(["invalid_missing_equals"])

    def test_colab_gvhmr_guide_notebook_valid_json(self):
        nb_path = Path("character_pipeline/colab_gvhmr_guide.ipynb")
        nb = json.loads(nb_path.read_text(encoding="utf-8"))
        self.assertEqual(nb.get("nbformat"), 4)
        code_cells = [c for c in nb.get("cells", []) if c.get("cell_type") == "code"]
        self.assertEqual(len(code_cells), 5)
        joined = "\n".join("".join(c.get("source", [])) for c in code_cells)
        self.assertIn("extract_motion.py", joined)
        self.assertIn("retarget_guide_animations.py", joined)
        self.assertIn("--motion", joined)
        self.assertIn("validate_guide.py", joined)

    def test_colab_custom_outfit_3d_notebook_valid_json(self):
        nb_path = Path("character_pipeline/colab_custom_outfit_3d.ipynb")
        nb = json.loads(nb_path.read_text(encoding="utf-8"))
        self.assertEqual(nb.get("nbformat"), 4)
        code_cells = [c for c in nb.get("cells", []) if c.get("cell_type") == "code"]
        self.assertEqual(len(code_cells), 4)
        joined = "\n".join("".join(c.get("source", [])) for c in code_cells)
        self.assertIn("run_tryon.py", joined)
        self.assertIn("TrellisImageTo3DPipeline", joined)
        self.assertIn("mixamo.com", joined.lower())


class GuideGestureTests(unittest.TestCase):
    def test_gestures_use_guide_bones_and_valid_angles(self):
        guide_bones = set(HUMANOID_TO_GUIDE.values())
        for name in ("idle", "greet", "wave", "point"):
            gesture = gesture_keys(name)
            self.assertTrue(set(gesture["keys"]).issubset(guide_bones))
            for keyframes in gesture["keys"].values():
                for frame, angles in keyframes:
                    self.assertGreaterEqual(frame, 1)
                    self.assertTrue(all(-180 <= angle <= 180 for angle in angles))

    def test_looping_wave_returns_to_rest_pose(self):
        wave = gesture_keys("wave")
        self.assertEqual(wave["keys"]["upperarm_r"][0][1], wave["keys"]["upperarm_r"][-1][1])
        self.assertEqual(wave["keys"]["hand_r"][0][1], wave["keys"]["hand_r"][-1][1])


class GuideChecksTests(unittest.TestCase):
    def test_reads_minimal_glb_json_chunk(self):
        encoded = json.dumps({"asset": {"version": "2.0"}}).encode("utf-8")
        encoded += b" " * ((4 - len(encoded) % 4) % 4)
        glb = struct.pack("<4sII", b"glTF", 2, 20 + len(encoded))
        glb += struct.pack("<II", len(encoded), JSON_CHUNK) + encoded
        self.assertEqual(read_glb_json(glb)["asset"]["version"], "2.0")

    def test_rejects_bad_glb_header(self):
        with self.assertRaises(ValueError):
            read_glb_json(b"invalid")

    def test_checks_limits(self):
        self.assertEqual(
            validate_limits(MAX_GLB_BYTES, MAX_TRIANGLES, ["idle", "greet", "wave", "point"]),
            {"file_size": True, "triangles": True, "clips": True},
        )

    def test_counts_indexed_and_nonindexed_triangle_primitives(self):
        payload = {
            "accessors": [{"count": 6}, {"count": 4}],
            "meshes": [
                {"primitives": [
                    {"indices": 0, "attributes": {"POSITION": 1}},
                    {"attributes": {"POSITION": 1}},
                ]}
            ],
        }
        self.assertEqual(mesh_primitive_count(payload), 3)

    def test_finds_skin_for_named_mesh_nodes(self):
        payload = {
            "meshes": [{"name": "Outfit_vest"}, {"name": "Body_core"}],
            "nodes": [
                {"name": "Outfit_vest", "mesh": 0, "skin": 0},
                {"name": "Body_core", "mesh": 1, "skin": 0},
            ],
            "skins": [{"joints": [0, 1]}],
        }
        self.assertEqual(
            skinned_mesh_skin_indices(payload, {"Outfit_vest", "Body_core"}),
            [("Outfit_vest", 0), ("Body_core", 0)],
        )
        self.assertEqual(
            validate_limits(MAX_GLB_BYTES + 1, MAX_TRIANGLES + 1, ["idle"]),
            {"file_size": False, "triangles": False, "clips": False},
        )

    @unittest.skipUnless(
        Path("character_pipeline/outputs/guide/guide.glb").exists(),
        "guide.glb is generated by the Blender build phase",
    )
    def test_built_guide_glb_acceptance_names(self):
        payload = read_glb_json(Path("character_pipeline/outputs/guide/guide.glb").read_bytes())
        self.assertTrue({"idle", "greet", "wave", "point"}.issubset({a["name"] for a in payload.get("animations", [])}))
        names = {mesh.get("name") for mesh in payload.get("meshes", [])} | {
            node.get("name") for node in payload.get("nodes", [])
        }
        self.assertTrue({"Outfit_vest", "Outfit_aodai"}.issubset(names))


if __name__ == "__main__":
    unittest.main()
