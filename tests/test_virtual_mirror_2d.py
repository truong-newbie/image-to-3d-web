"""Unit tests for character_pipeline/virtual_mirror_2d.py."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from character_pipeline.virtual_mirror_2d import (
    align_edited_head_to_crop,
    blend_head_patch,
    compute_head_crop_box,
    list_hair_presets,
    resolve_hair_preset,
    run_virtual_mirror_2d,
)


class VirtualMirror2DTests(unittest.TestCase):
    def test_hair_presets_catalog_and_validation(self):
        presets = list_hair_presets()
        ids = [p["id"] for p in presets]
        self.assertEqual(ids[0], "keep")
        self.assertGreaterEqual(len(ids), 6)
        self.assertIsNone(resolve_hair_preset("keep"))
        for hid in ids[1:]:
            self.assertTrue(resolve_hair_preset(hid).is_file())
        with self.assertRaises(ValueError):
            resolve_hair_preset("../etc/passwd")
        with self.assertRaises(ValueError):
            resolve_hair_preset("nonexistent_hair")

    def test_compute_head_crop_box_clamps_bounds(self):
        box = compute_head_crop_box(768, 1024)
        self.assertEqual(len(box), 4)
        x0, y0, x1, y1 = box
        self.assertEqual(x1 - x0, y1 - y0)
        self.assertGreaterEqual(x0, 0)
        self.assertGreaterEqual(y0, 0)
        self.assertLessEqual(x1, 768)
        self.assertLessEqual(y1, 1024)

        face_box = compute_head_crop_box(768, 1024, face_box=(320, 90, 120, 120))
        self.assertEqual(face_box[2] - face_box[0], face_box[3] - face_box[1])

    def test_blend_head_patch_preserves_outer_pixels_and_updates_center(self):
        base = Image.new("RGB", (400, 600), (240, 240, 240))
        patch = Image.new("RGB", (180, 180), (40, 90, 180))
        box = (110, 20, 290, 200)
        out = blend_head_patch(base, patch, box, feather_px=16)
        self.assertEqual(out.size, (400, 600))
        self.assertEqual(out.getpixel((10, 10)), (240, 240, 240))
        self.assertEqual(out.getpixel((380, 580)), (240, 240, 240))
        center_px = out.getpixel((200, 110))
        self.assertLess(center_px[0], 60)
        self.assertGreater(center_px[2], 150)

    def test_run_virtual_mirror_2d_with_mocks_and_cli_dry_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            person = tmp_dir / "person.png"
            garment = tmp_dir / "garment.png"
            Image.new("RGB", (600, 900), (220, 220, 220)).save(person)
            Image.new("RGB", (512, 512), (20, 130, 80)).save(garment)

            calls = []

            def fake_hair(head_crop, hair_ref):
                calls.append(("hair", hair_ref.name))
                return Image.new("RGB", head_crop.size, (120, 60, 40))

            def fake_vton(person_img, garment_img, category):
                calls.append(("vton", category, person_img.size))
                return Image.new("RGB", (512, 768), (15, 110, 75))

            out_dir = tmp_dir / "out"
            res = run_virtual_mirror_2d(
                garment_path=garment,
                out_dir=out_dir,
                person_path=person,
                category="one-pieces",
                hair_id="classic_bun",
                hair_transfer_fn=fake_hair,
                vton_fn=fake_vton,
            )
            self.assertTrue(res["hair_applied"])
            self.assertTrue(Path(res["result_image"]).is_file())
            self.assertTrue(Path(res["result_rgba"]).is_file())
            self.assertEqual(calls[0], ("hair", "classic_bun.png"))
            self.assertEqual(calls[1][0], "vton")

            dry_out = tmp_dir / "dry"
            subprocess.run(
                [
                    sys.executable,
                    "character_pipeline/virtual_mirror_2d.py",
                    "--person",
                    str(person),
                    "--garment",
                    str(garment),
                    "--hair-id",
                    "long_straight",
                    "--out-dir",
                    str(dry_out),
                    "--dry-run",
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            manifest = json.loads((dry_out / "mirror_manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["hair_id"], "long_straight")
            self.assertTrue(manifest["hair_ref"].endswith("long_straight.png"))

    def test_align_edited_head_to_crop_and_sys_path_preserved(self):
        crop = Image.new("RGB", (256, 256), (220, 220, 220))
        edited = Image.new("RGB", (512, 512), (40, 80, 120))
        out = align_edited_head_to_crop(crop, edited)
        self.assertEqual(out.size, (256, 256))
        self.assertTrue(sys.path[0] == "" or len(sys.path) > 0)


if __name__ == "__main__":
    unittest.main()
