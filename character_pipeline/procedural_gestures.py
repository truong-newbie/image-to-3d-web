"""Original CC0 keyframes for guide gestures; angles are local XYZ degrees."""

from character_pipeline.guide_bone_map import HUMANOID_TO_GUIDE

_B = HUMANOID_TO_GUIDE
_GESTURES = {
    "idle": {
        "frames": 120,
        "loop": True,
        "keys": {
            _B["chest"]: [(1, (0, 0, 0)), (31, (1.5, 0, 0)), (61, (0, 0, 0)), (91, (-1.5, 0, 0)), (120, (0, 0, 0))],
            _B["head"]: [(1, (0, 0, 0)), (61, (0, 1.0, 0)), (120, (0, 0, 0))],
        },
    },
    "greet": {
        "frames": 60,
        "loop": False,
        "keys": {
            _B["head"]: [(1, (0, 0, 0)), (15, (8, 0, 0)), (38, (8, 0, 0)), (60, (0, 0, 0))],
            _B["chest"]: [(1, (0, 0, 0)), (15, (7, 0, 0)), (38, (7, 0, 0)), (60, (0, 0, 0))],
            _B["leftUpperArm"]: [(1, (0, 0, 0)), (15, (0, 0, -12)), (38, (0, 0, -12)), (60, (0, 0, 0))],
            _B["rightUpperArm"]: [(1, (0, 0, 0)), (15, (0, 0, 12)), (38, (0, 0, 12)), (60, (0, 0, 0))],
        },
    },
    "wave": {
        "frames": 72,
        "loop": True,
        "keys": {
            _B["rightUpperArm"]: [(1, (0, 0, 0)), (18, (0, 0, -80)), (54, (0, 0, -80)), (72, (0, 0, 0))],
            _B["rightLowerArm"]: [(1, (0, 0, 0)), (18, (0, 0, -60)), (54, (0, 0, -60)), (72, (0, 0, 0))],
            _B["rightHand"]: [(1, (0, 0, 0)), (24, (0, -25, 0)), (30, (0, 25, 0)), (36, (0, -25, 0)), (42, (0, 25, 0)), (48, (0, -25, 0)), (54, (0, 0, 0)), (72, (0, 0, 0))],
        },
    },
    "point": {
        "frames": 60,
        "loop": False,
        "keys": {
            _B["rightUpperArm"]: [(1, (0, 0, 0)), (12, (0, 0, -45)), (48, (0, 0, -45)), (60, (0, 0, 0))],
            _B["rightLowerArm"]: [(1, (0, 0, 0)), (12, (0, 0, -10)), (48, (0, 0, -10)), (60, (0, 0, 0))],
            _B["rightHand"]: [(1, (0, 0, 0)), (12, (0, 0, 8)), (48, (0, 0, 8)), (60, (0, 0, 0))],
        },
    },
}

for _finger in ("thumb", "middle", "ring", "little"):
    _guide_finger = {"little": "pinky"}.get(_finger, _finger)
    for _segment in range(1, 4):
        _bone = f"{_guide_finger}_{_segment:02d}_r"
        _GESTURES["point"]["keys"][_bone] = [
            (1, (0, 0, 0)), (12, (42, 0, 0)), (48, (42, 0, 0)), (60, (0, 0, 0))
        ]


def gesture_keys(name, side="right"):
    """Return a fresh gesture dictionary, optionally mirroring left/right bones."""
    if name not in _GESTURES:
        raise KeyError(f"Unknown guide gesture: {name}")
    if side not in {"left", "right"}:
        raise ValueError("side must be 'left' or 'right'")
    source = _GESTURES[name]
    keys = {}
    for bone, frames in source["keys"].items():
        target = bone.replace("_r", "_l") if side == "left" else bone
        keys[target] = [(frame, tuple(rotation)) for frame, rotation in frames]
    return {"frames": source["frames"], "loop": source["loop"], "keys": keys}
