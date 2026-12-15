"""Humanoid bone aliases for the MPFB2 game_engine guide rig."""

REQUIRED_HUMANOID = (
    "hips", "spine", "chest", "upperChest", "neck", "head",
    "leftShoulder", "leftUpperArm", "leftLowerArm", "leftHand",
    "rightShoulder", "rightUpperArm", "rightLowerArm", "rightHand",
    "leftUpperLeg", "leftLowerLeg", "leftFoot",
    "rightUpperLeg", "rightLowerLeg", "rightFoot",
)
OPTIONAL_HUMANOID = frozenset({"upperChest"})

HUMANOID_TO_GUIDE = {
    "hips": "pelvis", "spine": "spine_01", "chest": "spine_02",
    "upperChest": "spine_03", "neck": "neck_01", "head": "head",
    "leftShoulder": "clavicle_l", "leftUpperArm": "upperarm_l",
    "leftLowerArm": "lowerarm_l", "leftHand": "hand_l",
    "rightShoulder": "clavicle_r", "rightUpperArm": "upperarm_r",
    "rightLowerArm": "lowerarm_r", "rightHand": "hand_r",
    "leftUpperLeg": "thigh_l", "leftLowerLeg": "calf_l", "leftFoot": "foot_l",
    "rightUpperLeg": "thigh_r", "rightLowerLeg": "calf_r", "rightFoot": "foot_r",
}

_FINGER_NAMES = {
    "thumb": ("Thumb", "thumb"),
    "index": ("Index", "index"),
    "middle": ("Middle", "middle"),
    "ring": ("Ring", "ring"),
    "little": ("Little", "pinky"),
}
for _side, _suffix in (("left", "l"), ("right", "r")):
    for _finger, (_vrm_finger, _guide_finger) in _FINGER_NAMES.items():
        for _segment, _vrm_joint in ((1, "Proximal"), (2, "Intermediate"), (3, "Distal")):
            _canonical = f"{_side}{_vrm_finger}{_vrm_joint}"
            HUMANOID_TO_GUIDE[_canonical] = f"{_guide_finger}_{_segment:02d}_{_suffix}"

HUMANOID_TO_UAL = {
    "hips": ("Hips", "hips", "pelvis", "root"),
    "spine": ("Spine", "spine", "spine_01"),
    "chest": ("Chest", "chest", "spine_02"),
    "upperChest": ("UpperChest", "upperChest", "spine_03"),
    "neck": ("Neck", "neck", "neck_01"),
    "head": ("Head", "head"),
    "leftShoulder": ("LeftShoulder", "Shoulder_L", "clavicle_l"),
    "leftUpperArm": ("LeftArm", "UpperArm_L", "upperarm_l"),
    "leftLowerArm": ("LeftForeArm", "LowerArm_L", "lowerarm_l"),
    "leftHand": ("LeftHand", "Hand_L", "hand_l"),
    "rightShoulder": ("RightShoulder", "Shoulder_R", "clavicle_r"),
    "rightUpperArm": ("RightArm", "UpperArm_R", "upperarm_r"),
    "rightLowerArm": ("RightForeArm", "LowerArm_R", "lowerarm_r"),
    "rightHand": ("RightHand", "Hand_R", "hand_r"),
    "leftUpperLeg": ("LeftUpLeg", "UpperLeg_L", "thigh_l"),
    "leftLowerLeg": ("LeftLeg", "LowerLeg_L", "calf_l"),
    "leftFoot": ("LeftFoot", "Foot_L", "foot_l"),
    "rightUpperLeg": ("RightUpLeg", "UpperLeg_R", "thigh_r"),
    "rightLowerLeg": ("RightLeg", "LowerLeg_R", "calf_r"),
    "rightFoot": ("RightFoot", "Foot_R", "foot_r"),
}
for _side, _suffix, _title in (("left", "l", "Left"), ("right", "r", "Right")):
    for _finger, (_vrm_finger, _guide_finger) in _FINGER_NAMES.items():
        for _segment, _vrm_joint in ((1, "Proximal"), (2, "Intermediate"), (3, "Distal")):
            _canonical = f"{_side}{_vrm_finger}{_vrm_joint}"
            _guide = f"{_guide_finger}_{_segment:02d}_{_suffix}"
            _aliases = (
                f"{_title}Hand{_vrm_finger}{_segment}",
                f"{_title}{_vrm_finger}{_segment}",
                _guide,
            )
            HUMANOID_TO_UAL[_canonical] = _aliases


def resolve_bone_map(src_bones, dst_bones):
    """Return (source-to-destination map, missing canonical humanoid names)."""
    src_names, dst_names = set(src_bones), set(dst_bones)
    mapping = {}
    missing = []
    for humanoid in REQUIRED_HUMANOID:
        destination = HUMANOID_TO_GUIDE[humanoid]
        source = next((name for name in HUMANOID_TO_UAL[humanoid] if name in src_names), None)
        if source is None or destination not in dst_names:
            if humanoid not in OPTIONAL_HUMANOID:
                missing.append(humanoid)
        else:
            mapping[source] = destination
    for humanoid, destination in HUMANOID_TO_GUIDE.items():
        if humanoid in REQUIRED_HUMANOID or destination not in dst_names:
            continue
        source = next((name for name in HUMANOID_TO_UAL[humanoid] if name in src_names), None)
        if source:
            mapping[source] = destination
    return mapping, missing


def validate_bone_map(src_bones, dst_bones):
    """Return the required Humanoid names that cannot be mapped."""
    return resolve_bone_map(src_bones, dst_bones)[1]


VRM_TPOSE_REST_AXES = {
    "spine": (0.0, 0.0, 1.0),
    "chest": (0.0, 0.0, 1.0),
    "upperChest": (0.0, 0.0, 1.0),
    "neck": (0.0, 0.0, 1.0),
    "head": (0.0, 0.0, 1.0),
    "leftShoulder": (1.0, 0.0, 0.0),
    "leftUpperArm": (1.0, 0.0, 0.0),
    "leftLowerArm": (1.0, 0.0, 0.0),
    "leftHand": (1.0, 0.0, 0.0),
    "rightShoulder": (-1.0, 0.0, 0.0),
    "rightUpperArm": (-1.0, 0.0, 0.0),
    "rightLowerArm": (-1.0, 0.0, 0.0),
    "rightHand": (-1.0, 0.0, 0.0),
    "leftUpperLeg": (0.0, 0.0, -1.0),
    "leftLowerLeg": (0.0, 0.0, -1.0),
    "leftFoot": (0.0, -1.0, 0.0),
    "rightUpperLeg": (0.0, 0.0, -1.0),
    "rightLowerLeg": (0.0, 0.0, -1.0),
    "rightFoot": (0.0, -1.0, 0.0),
}

VRM_PARENT_CHAIN = (
    ("hips", None),
    ("spine", "hips"),
    ("chest", "spine"),
    ("upperChest", "chest"),
    ("neck", "upperChest"),
    ("head", "neck"),
    ("leftShoulder", "upperChest"),
    ("leftUpperArm", "leftShoulder"),
    ("leftLowerArm", "leftUpperArm"),
    ("leftHand", "leftLowerArm"),
    ("rightShoulder", "upperChest"),
    ("rightUpperArm", "rightShoulder"),
    ("rightLowerArm", "rightUpperArm"),
    ("rightHand", "rightLowerArm"),
    ("leftUpperLeg", "hips"),
    ("leftLowerLeg", "leftUpperLeg"),
    ("leftFoot", "leftLowerLeg"),
    ("rightUpperLeg", "hips"),
    ("rightLowerLeg", "rightUpperLeg"),
    ("rightFoot", "rightLowerLeg"),
)

VROID_TO_GUIDE = {
    "J_Bip_C_Hips": HUMANOID_TO_GUIDE["hips"],
    "J_Bip_C_Spine": HUMANOID_TO_GUIDE["spine"],
    "J_Bip_C_Chest": HUMANOID_TO_GUIDE["chest"],
    "J_Bip_C_UpperChest": HUMANOID_TO_GUIDE["upperChest"],
    "J_Bip_C_Neck": HUMANOID_TO_GUIDE["neck"],
    "J_Bip_C_Head": HUMANOID_TO_GUIDE["head"],
    "J_Bip_L_Shoulder": HUMANOID_TO_GUIDE["leftShoulder"],
    "J_Bip_L_UpperArm": HUMANOID_TO_GUIDE["leftUpperArm"],
    "J_Bip_L_LowerArm": HUMANOID_TO_GUIDE["leftLowerArm"],
    "J_Bip_L_Hand": HUMANOID_TO_GUIDE["leftHand"],
    "J_Bip_R_Shoulder": HUMANOID_TO_GUIDE["rightShoulder"],
    "J_Bip_R_UpperArm": HUMANOID_TO_GUIDE["rightUpperArm"],
    "J_Bip_R_LowerArm": HUMANOID_TO_GUIDE["rightLowerArm"],
    "J_Bip_R_Hand": HUMANOID_TO_GUIDE["rightHand"],
    "J_Bip_L_UpperLeg": HUMANOID_TO_GUIDE["leftUpperLeg"],
    "J_Bip_L_LowerLeg": HUMANOID_TO_GUIDE["leftLowerLeg"],
    "J_Bip_L_Foot": HUMANOID_TO_GUIDE["leftFoot"],
    "J_Bip_R_UpperLeg": HUMANOID_TO_GUIDE["rightUpperLeg"],
    "J_Bip_R_LowerLeg": HUMANOID_TO_GUIDE["rightLowerLeg"],
    "J_Bip_R_Foot": HUMANOID_TO_GUIDE["rightFoot"],
}
for _side, _vroid_side, _guide_side in (("left", "L", "l"), ("right", "R", "r")):
    for _finger, (_vroid_finger, _guide_finger) in _FINGER_NAMES.items():
        for _segment, _vrm_joint in ((1, "Proximal"), (2, "Intermediate"), (3, "Distal")):
            _canonical = f"{_side}{_vroid_finger}{_vrm_joint}"
            VROID_TO_GUIDE[f"J_Bip_{_vroid_side}_{_vroid_finger}{_segment}"] = HUMANOID_TO_GUIDE[_canonical]

MIXAMO_TO_GUIDE = {
    "Hips": HUMANOID_TO_GUIDE["hips"],
    "Spine": HUMANOID_TO_GUIDE["spine"],
    "Spine1": HUMANOID_TO_GUIDE["chest"],
    "Spine2": HUMANOID_TO_GUIDE["upperChest"],
    "Neck": HUMANOID_TO_GUIDE["neck"],
    "Head": HUMANOID_TO_GUIDE["head"],
    "LeftShoulder": HUMANOID_TO_GUIDE["leftShoulder"],
    "LeftArm": HUMANOID_TO_GUIDE["leftUpperArm"],
    "LeftForeArm": HUMANOID_TO_GUIDE["leftLowerArm"],
    "LeftHand": HUMANOID_TO_GUIDE["leftHand"],
    "RightShoulder": HUMANOID_TO_GUIDE["rightShoulder"],
    "RightArm": HUMANOID_TO_GUIDE["rightUpperArm"],
    "RightForeArm": HUMANOID_TO_GUIDE["rightLowerArm"],
    "RightHand": HUMANOID_TO_GUIDE["rightHand"],
    "LeftUpLeg": HUMANOID_TO_GUIDE["leftUpperLeg"],
    "LeftLeg": HUMANOID_TO_GUIDE["leftLowerLeg"],
    "LeftFoot": HUMANOID_TO_GUIDE["leftFoot"],
    "RightUpLeg": HUMANOID_TO_GUIDE["rightUpperLeg"],
    "RightLeg": HUMANOID_TO_GUIDE["rightLowerLeg"],
    "RightFoot": HUMANOID_TO_GUIDE["rightFoot"],
}
for _side, _mix_side in (("left", "Left"), ("right", "Right")):
    for _finger, (_mix_finger, _) in _FINGER_NAMES.items():
        _cap = "Pinky" if _finger == "little" else _mix_finger
        for _segment, _vrm_joint in ((1, "Proximal"), (2, "Intermediate"), (3, "Distal")):
            _canonical = f"{_side}{_mix_finger}{_vrm_joint}"
            MIXAMO_TO_GUIDE[f"{_mix_side}Hand{_cap}{_segment}"] = HUMANOID_TO_GUIDE[_canonical]


def parse_motion_specs(specs):
    """Parses `--motion clip_name=path/to/motion.json` arguments into a dict."""
    parsed = {}
    for raw in specs or ():
        if "=" not in raw:
            raise ValueError(f"Expected clip=path/to/motion.json, got: {raw!r}")
        clip, path_str = raw.split("=", 1)
        clip = clip.strip()
        path_str = path_str.strip()
        if not clip or not path_str:
            raise ValueError(f"Empty clip name or path in --motion: {raw!r}")
        parsed[clip] = path_str
    return parsed
