"""Minimal standard BVH exporter for validated VRM motion payloads."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

from character_pipeline.motion_math import quat_to_euler_zxy_deg, quat_zup_to_yup, vec_zup_to_yup
from character_pipeline.schema import validate_motion_payload

# Simplified humanoid hierarchy matching VRM bone names for external tools / Blender BVH import.
_BVH_TREE: Dict[str, Any] = {
    "name": "hips",
    "offset": (0.0, 0.95, 0.0),
    "channels": ("Xposition", "Yposition", "Zposition", "Zrotation", "Xrotation", "Yrotation"),
    "children": [
        {
            "name": "spine",
            "offset": (0.0, 0.12, 0.0),
            "children": [
                {
                    "name": "chest",
                    "offset": (0.0, 0.16, 0.0),
                    "children": [
                        {
                            "name": "head",
                            "offset": (0.0, 0.24, 0.0),
                            "end": (0.0, 0.20, 0.0),
                            "children": [],
                        },
                        {
                            "name": "leftUpperArm",
                            "offset": (0.18, 0.18, 0.0),
                            "children": [
                                {
                                    "name": "leftLowerArm",
                                    "offset": (0.28, 0.0, 0.0),
                                    "end": (0.25, 0.0, 0.0),
                                    "children": [],
                                }
                            ],
                        },
                        {
                            "name": "rightUpperArm",
                            "offset": (-0.18, 0.18, 0.0),
                            "children": [
                                {
                                    "name": "rightLowerArm",
                                    "offset": (-0.28, 0.0, 0.0),
                                    "end": (-0.25, 0.0, 0.0),
                                    "children": [],
                                }
                            ],
                        },
                    ],
                }
            ],
        },
        {
            "name": "leftUpperLeg",
            "offset": (0.10, -0.05, 0.0),
            "children": [
                {
                    "name": "leftLowerLeg",
                    "offset": (0.0, -0.42, 0.0),
                    "end": (0.0, -0.42, 0.0),
                    "children": [],
                }
            ],
        },
        {
            "name": "rightUpperLeg",
            "offset": (-0.10, -0.05, 0.0),
            "children": [
                {
                    "name": "rightLowerLeg",
                    "offset": (0.0, -0.42, 0.0),
                    "end": (0.0, -0.42, 0.0),
                    "children": [],
                }
            ],
        },
    ],
}


def _emit_joint_hierarchy(
    node: Dict[str, Any],
    depth: int,
    joint_order: List[str],
    lines: List[str],
    is_root: bool = False,
) -> None:
    indent = "  " * depth
    header = f"{indent}{'ROOT' if is_root else 'JOINT'} {node['name']}"
    lines.append(header)
    lines.append(f"{indent}{{")
    ox, oy, oz = node["offset"]
    lines.append(f"{indent}  OFFSET {ox:.4f} {oy:.4f} {oz:.4f}")
    channels = node.get("channels", ("Zrotation", "Xrotation", "Yrotation"))
    lines.append(f"{indent}  CHANNELS {len(channels)} {' '.join(channels)}")
    joint_order.append(node["name"])

    for child in node.get("children", []):
        _emit_joint_hierarchy(child, depth + 1, joint_order, lines, is_root=False)

    if not node.get("children"):
        ex, ey, ez = node.get("end", (0.0, 0.10, 0.0))
        lines.append(f"{indent}  End Site")
        lines.append(f"{indent}  {{")
        lines.append(f"{indent}    OFFSET {ex:.4f} {ey:.4f} {ez:.4f}")
        lines.append(f"{indent}  }}")

    lines.append(f"{indent}}}")


def payload_to_bvh_text(payload: Dict[str, Any]) -> str:
    """Converts a validated `motion.json` payload into BVH text."""
    validate_motion_payload(payload)
    fps = float(payload["fps"])
    frames: Sequence[Dict[str, Any]] = payload["frames"]

    lines: List[str] = ["HIERARCHY"]
    joint_order: List[str] = []
    _emit_joint_hierarchy(_BVH_TREE, 0, joint_order, lines, is_root=True)

    lines.append("MOTION")
    lines.append(f"Frames: {len(frames)}")
    lines.append(f"Frame Time: {1.0 / fps:.6f}")

    for frame in frames:
        rots = frame.get("rotations", {})
        tx, ty, tz = vec_zup_to_yup(frame.get("hips_translation", [0.0, 0.0, 0.0]))
        values: List[str] = [f"{tx:.4f}", f"{ty + 0.95:.4f}", f"{tz:.4f}"]
        for joint_name in joint_order:
            q_zup = rots.get(joint_name, (1.0, 0.0, 0.0, 0.0))
            rz, rx, ry = quat_to_euler_zxy_deg(quat_zup_to_yup(q_zup))
            values.extend([f"{rz:.3f}", f"{rx:.3f}", f"{ry:.3f}"])
        lines.append(" ".join(values))

    return "\n".join(lines) + "\n"


def write_bvh(payload: Dict[str, Any], out_path: str | Path) -> Path:
    """Writes a validated `motion.json` payload to a `.bvh` file on disk."""
    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(payload_to_bvh_text(payload), encoding="utf-8")
    return path
