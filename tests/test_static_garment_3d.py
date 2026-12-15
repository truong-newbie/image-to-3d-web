import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from character_pipeline.static_garment_3d import (
    build_static_garment_manifest,
    generate_multiview_set,
    prepare_square_rgba,
    resolve_person_template,
    slice_zero123_grid,
    validate_static_garment_args,
)


class StaticGarment3DTests(unittest.TestCase):
    def test_validate_args_and_templates(self):
        self.assertEqual(
            validate_static_garment_args("Female", "ONE-PIECES", "BOTH"),
            ("female", "one-pieces", "both"),
        )
        self.assertTrue(resolve_person_template("female").is_file())
        self.assertTrue(resolve_person_template("male").is_file())
        with self.assertRaises(ValueError):
            validate_static_garment_args("other", "tops", "hunyuan")

    def test_prepare_square_rgba_crops_white_studio_background(self):
        img = Image.new("RGB", (300, 400), (255, 255, 255))
        for y in range(60, 340):
            for x in range(110, 190):
                img.putpixel((x, y), (40, 110, 180))
        out = prepare_square_rgba(img, size=512)
        self.assertEqual(out.mode, "RGBA")
        self.assertEqual(out.size, (512, 512))
        self.assertEqual(out.getpixel((5, 5))[3], 0)
        self.assertGreater(out.getpixel((256, 256))[3], 200)

    def test_slice_zero123_grid_and_multiview_set(self):
        portrait_sheet = Image.new("RGB", (640, 960), (255, 255, 255))
        portrait_tiles = slice_zero123_grid(portrait_sheet)
        self.assertEqual(len(portrait_tiles), 6)
        self.assertEqual(portrait_tiles[0].size, (320, 320))

        sheet = Image.new("RGB", (960, 640), (255, 255, 255))
        tiles = slice_zero123_grid(sheet)
        self.assertEqual(len(tiles), 6)
        self.assertEqual(tiles[0].size, (320, 320))

        class FakeZero123:
            def __call__(self, img, num_inference_steps=28):
                return type("Out", (), {"images": [portrait_sheet]})()

        front = Image.new("RGBA", (512, 512), (10, 20, 30, 255))
        views = generate_multiview_set(front, zero123_pipe=FakeZero123())
        self.assertEqual(len(views), 5)
        self.assertEqual(views[0].size, (512, 512))

    def test_cli_dry_run_writes_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "static_out"
            proc = subprocess.run(
                [
                    sys.executable,
                    "character_pipeline/static_garment_3d.py",
                    "--gender",
                    "female",
                    "--garment",
                    "character_pipeline/assets/templates/sample_aodai_garment.png",
                    "--category",
                    "one-pieces",
                    "--engine",
                    "both",
                    "--out-dir",
                    str(out_dir),
                    "--dry-run",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            manifest = json.loads((out_dir / "static_manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["engine"], "both")
            self.assertEqual(manifest["gender"], "female")


if __name__ == "__main__":
    unittest.main()
