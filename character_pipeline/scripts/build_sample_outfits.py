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


def _build_polyline_tube(
    bm,
    *,
    points: List[Tuple[Tuple[float, float, float], float]],
    segments: int = 20,
    sub_steps: int = 4,
    aspect_xy: Tuple[float, float] = (1.0, 1.0),
) -> List[Any]:
    """Builds a smooth 3D tube along arbitrary (point, radius) keypoints perpendicular to tangent."""
    import math
    from mathutils import Vector  # type: ignore

    samples: List[Tuple[Vector, float]] = []
    for idx in range(len(points) - 1):
        p0 = Vector(points[idx][0])
        r0 = float(points[idx][1])
        p1 = Vector(points[idx + 1][0])
        r1 = float(points[idx + 1][1])
        steps = sub_steps
        for s in range(steps + (1 if idx == len(points) - 2 else 0)):
            t = s / float(steps)
            samples.append((p0.lerp(p1, t), r0 * (1.0 - t) + r1 * t))

    ring_verts = []
    for i, (center, radius) in enumerate(samples):
        if i == 0:
            tangent = (samples[1][0] - samples[0][0]).normalized()
        elif i == len(samples) - 1:
            tangent = (samples[-1][0] - samples[-2][0]).normalized()
        else:
            tangent = (samples[i + 1][0] - samples[i - 1][0]).normalized()

        ref = Vector((0.0, 1.0, 0.0)) if abs(tangent.y) < 0.9 else Vector((1.0, 0.0, 0.0))
        u = tangent.cross(ref).normalized()
        v = tangent.cross(u).normalized()

        verts = []
        for s_idx in range(segments):
            theta = (2.0 * math.pi * s_idx) / segments
            offset = u * (math.cos(theta) * radius * aspect_xy[0]) + v * (math.sin(theta) * radius * aspect_xy[1])
            verts.append(bm.verts.new(center + offset))
        ring_verts.append(verts)

    created_faces = []
    for r_idx in range(len(ring_verts) - 1):
        r0 = ring_verts[r_idx]
        r1 = ring_verts[r_idx + 1]
        for s_idx in range(segments):
            nxt = (s_idx + 1) % segments
            created_faces.append(bm.faces.new((r0[s_idx], r0[nxt], r1[nxt], r1[s_idx])))
    return created_faces


def _create_garment_object(
    *,
    name: str,
    torso_profile: List[Tuple[Tuple[float, float, float], float]],
    sleeve_radius_shoulder: float,
    sleeve_radius_wrist: float,
    main_color: Tuple[float, float, float, float],
    trim_color: Tuple[float, float, float, float],
    pants_color: Tuple[float, float, float, float],
):
    mesh = bpy.data.meshes.new(f"{name}_Mesh")
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)

    bm = bmesh.new()
    # 1. Contoured torso aligned to MPFB2 default human (1.659m height) with clean shell clearance
    torso_faces = _build_polyline_tube(
        bm,
        points=torso_profile,
        segments=28,
        sub_steps=3,
        aspect_xy=(1.0, 0.78),
    )

    # 2. Sleeves following exact MPFB2 shoulder -> elbow -> wrist joints
    sleeve_faces = []
    for sign in (-1.0, 1.0):
        sleeve_faces.extend(
            _build_polyline_tube(
                bm,
                points=[
                    ((sign * 0.145, -0.022, 1.318), sleeve_radius_shoulder),
                    ((sign * 0.331, -0.022, 1.140), sleeve_radius_shoulder * 0.88),
                    ((sign * 0.442, -0.168, 1.026), sleeve_radius_wrist),
                ],
                segments=18,
                sub_steps=4,
                aspect_xy=(1.0, 1.0),
            )
        )

    # 3. Full trousers fitted over MPFB2 upperleg -> lowerleg -> ankle joints (tucked at waist)
    pants_faces = []
    for sign in (-1.0, 1.0):
        pants_faces.extend(
            _build_polyline_tube(
                bm,
                points=[
                    ((sign * 0.105, -0.022, 0.820), 0.130),
                    ((sign * 0.125, -0.034, 0.650), 0.128),
                    ((sign * 0.145, -0.042, 0.450), 0.098),
                    ((sign * 0.176, -0.028, 0.105), 0.074),
                ],
                segments=18,
                sub_steps=3,
                aspect_xy=(1.0, 1.0),
            )
        )

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    top_z = torso_profile[-1][0][2]
    for f in torso_faces:
        f.smooth = True
        f.material_index = 1 if f.calc_center_median().z > top_z - 0.045 else 0
    for f in sleeve_faces:
        f.smooth = True
        f.material_index = 0
    for f in pants_faces:
        f.smooth = True
        f.material_index = 2

    bm.to_mesh(mesh)
    bm.free()

    mesh.materials.append(_make_material(f"{name}_PrimaryMat", main_color, roughness=0.48))
    mesh.materials.append(_make_material(f"{name}_TrimMat", trim_color, roughness=0.35))
    mesh.materials.append(_make_material(f"{name}_PantsMat", pants_color, roughness=0.58))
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
        torso_profile=[
            ((0.0, -0.022, 0.45), 0.235),
            ((0.0, -0.022, 0.80), 0.195),
            ((0.0, -0.020, 1.00), 0.165),
            ((0.0, -0.022, 1.24), 0.192),
            ((0.0, -0.022, 1.350), 0.118),
        ],
        sleeve_radius_shoulder=0.070,
        sleeve_radius_wrist=0.052,
        main_color=(0.74, 0.10, 0.15, 1.0),
        trim_color=(0.90, 0.72, 0.22, 1.0),
        pants_color=(0.92, 0.91, 0.88, 1.0),
    )
    _export_single_glb(ao_dai, out_dir / "ao_dai_sample.glb")

    _clear_scene()
    vest = _create_garment_object(
        name="vest_sample",
        torso_profile=[
            ((0.0, -0.022, 0.76), 0.195),
            ((0.0, -0.020, 1.00), 0.168),
            ((0.0, -0.022, 1.24), 0.196),
            ((0.0, -0.022, 1.350), 0.122),
        ],
        sleeve_radius_shoulder=0.072,
        sleeve_radius_wrist=0.054,
        main_color=(0.11, 0.16, 0.28, 1.0),
        trim_color=(0.92, 0.92, 0.94, 1.0),
        pants_color=(0.09, 0.11, 0.17, 1.0),
    )
    _export_single_glb(vest, out_dir / "vest_sample.glb")

    print(f"[outfits] Exported sample garments to {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
