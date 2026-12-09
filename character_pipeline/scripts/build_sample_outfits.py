"""Generate aligned sample outfits (`ao_dai_sample.glb`, `vest_sample.glb`) in Blender headless.

Run with:
    blender -b --python character_pipeline/scripts/build_sample_outfits.py -- \
        --out-dir character_pipeline/assets/outfits
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import List, Tuple

try:
    import bmesh  # type: ignore
    import bpy  # type: ignore
except ImportError:  # pragma: no cover - only available inside Blender
    bmesh = None
    bpy = None


def _parse_args(argv: List[str]) -> argparse.Namespace:
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    parser = argparse.ArgumentParser(description="Build aligned CC0 sample outfits in Blender.")
    parser.add_argument(
        "--out-dir",
        default="character_pipeline/assets/outfits",
        help="Output directory for generated .glb garment assets.",
    )
    return parser.parse_args(argv)


def _clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _make_material(name: str, rgba: Tuple[float, float, float, float], roughness: float = 0.55):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf is not None:
        bsdf.inputs["Base Color"].default_value = rgba
        bsdf.inputs["Roughness"].default_value = roughness
    return mat


def _build_tube_part(
    bm,
    *,
    center_start: Tuple[float, float, float],
    center_end: Tuple[float, float, float],
    radius_start: float,
    radius_end: float,
    segments: int = 20,
    rings: int = 8,
    axis: str = "Z",
    aspect_xy: Tuple[float, float] = (1.0, 0.72),
) -> None:
    """Creates a segmented tubular garment shell in BMesh with loop cuts for clean deformation."""
    import math
    from mathutils import Vector  # type: ignore

    p0 = Vector(center_start)
    p1 = Vector(center_end)
    ring_verts = []
    for r_idx in range(rings + 1):
        t = r_idx / float(rings)
        center = p0.lerp(p1, t)
        radius = radius_start * (1.0 - t) + radius_end * t
        verts = []
        for s_idx in range(segments):
            theta = (2.0 * math.pi * s_idx) / segments
            if axis == "Z":
                offset = Vector(
                    (
                        math.cos(theta) * radius * aspect_xy[0],
                        math.sin(theta) * radius * aspect_xy[1],
                        0.0,
                    )
                )
            else:
                offset = Vector(
                    (
                        0.0,
                        math.cos(theta) * radius * aspect_xy[1],
                        math.sin(theta) * radius * aspect_xy[0],
                    )
                )
            verts.append(bm.verts.new(center + offset))
        ring_verts.append(verts)

    for r_idx in range(rings):
        r0 = ring_verts[r_idx]
        r1 = ring_verts[r_idx + 1]
        for s_idx in range(segments):
            nxt = (s_idx + 1) % segments
            bm.faces.new((r0[s_idx], r0[nxt], r1[nxt], r1[s_idx]))


def _create_garment_object(
    *,
    name: str,
    torso_bottom_z: float,
    torso_top_z: float,
    torso_bottom_radius: float,
    torso_top_radius: float,
    sleeve_length: float,
    sleeve_radius: float,
    main_color: Tuple[float, float, float, float],
    trim_color: Tuple[float, float, float, float],
):
    mesh = bpy.data.meshes.new(f"{name}_Mesh")
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)

    bm = bmesh.new()
    # Main torso shell aligned to MPFB2 default human (~1.72m tall, shoulders ~1.40m).
    _build_tube_part(
        bm,
        center_start=(0.0, 0.0, torso_bottom_z),
        center_end=(0.0, 0.0, torso_top_z),
        radius_start=torso_bottom_radius,
        radius_end=torso_top_radius,
        segments=24,
        rings=12,
        axis="Z",
        aspect_xy=(1.0, 0.68),
    )

    # Left and right sleeves angled gently downward in relaxed A-pose matching MPFB2 default rig.
    shoulder_z = torso_top_z - 0.07
    for sign in (-1.0, 1.0):
        _build_tube_part(
            bm,
            center_start=(sign * 0.16, 0.0, shoulder_z),
            center_end=(sign * (0.16 + sleeve_length * 0.88), 0.0, shoulder_z - sleeve_length * 0.48),
            radius_start=sleeve_radius,
            radius_end=sleeve_radius * 0.78,
            segments=16,
            rings=10,
            axis="X",
            aspect_xy=(1.0, 1.0),
        )

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()

    main_mat = _make_material(f"{name}_PrimaryMat", main_color, roughness=0.48)
    trim_mat = _make_material(f"{name}_TrimMat", trim_color, roughness=0.35)
    mesh.materials.append(main_mat)
    mesh.materials.append(trim_mat)

    for poly in mesh.polygons:
        poly.use_smooth = True
        if poly.center.z > torso_top_z - 0.04:
            poly.material_index = 1

    return obj


def _export_single_glb(obj, out_path: Path) -> None:
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    out_path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=str(out_path),
        use_selection=True,
        export_format="GLB",
        export_apply=True,
    )


def main(argv: List[str] | None = None) -> int:
    if bpy is None or bmesh is None:
        raise RuntimeError(
            "build_sample_outfits.py phải được chạy bên trong Blender headless: "
            "blender -b --python character_pipeline/scripts/build_sample_outfits.py -- --out-dir ..."
        )

    args = _parse_args(sys.argv[1:] if argv is None else argv)
    out_dir = Path(args.out_dir)

    _clear_scene()
    ao_dai = _create_garment_object(
        name="ao_dai_sample",
        torso_bottom_z=0.42,
        torso_top_z=1.46,
        torso_bottom_radius=0.25,
        torso_top_radius=0.20,
        sleeve_length=0.52,
        sleeve_radius=0.075,
        main_color=(0.68, 0.10, 0.14, 1.0),
        trim_color=(0.86, 0.68, 0.24, 1.0),
    )
    _export_single_glb(ao_dai, out_dir / "ao_dai_sample.glb")

    _clear_scene()
    vest = _create_garment_object(
        name="vest_sample",
        torso_bottom_z=0.78,
        torso_top_z=1.45,
        torso_bottom_radius=0.21,
        torso_top_radius=0.21,
        sleeve_length=0.50,
        sleeve_radius=0.080,
        main_color=(0.10, 0.14, 0.24, 1.0),
        trim_color=(0.90, 0.90, 0.92, 1.0),
    )
    _export_single_glb(vest, out_dir / "vest_sample.glb")

    print(f"[outfits] Exported sample garments to {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
