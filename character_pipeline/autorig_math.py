"""Pure-Python geometric landmark extraction and branch-aware capsule skinning for A-pose 3D meshes."""

from __future__ import annotations

import math
from typing import Dict, Iterable, List, Sequence, Tuple

Vec3 = Tuple[float, float, float]

GUIDE_BONE_PARENTS: Dict[str, str | None] = {
    "pelvis": None,
    "spine_01": "pelvis",
    "spine_02": "spine_01",
    "spine_03": "spine_02",
    "neck_01": "spine_03",
    "head": "neck_01",
    "clavicle_l": "spine_03",
    "upperarm_l": "clavicle_l",
    "lowerarm_l": "upperarm_l",
    "hand_l": "lowerarm_l",
    "clavicle_r": "spine_03",
    "upperarm_r": "clavicle_r",
    "lowerarm_r": "upperarm_r",
    "hand_r": "lowerarm_r",
    "thigh_l": "pelvis",
    "calf_l": "thigh_l",
    "foot_l": "calf_l",
    "thigh_r": "pelvis",
    "calf_r": "thigh_r",
    "foot_r": "calf_r",
}

REGION_BONES: Dict[str, Tuple[str, ...]] = {
    "arm_l": ("clavicle_l", "upperarm_l", "lowerarm_l", "hand_l"),
    "arm_r": ("clavicle_r", "upperarm_r", "lowerarm_r", "hand_r"),
    "leg_l": ("pelvis", "thigh_l", "calf_l", "foot_l"),
    "leg_r": ("pelvis", "thigh_r", "calf_r", "foot_r"),
    "torso_head": ("pelvis", "spine_01", "spine_02", "spine_03", "neck_01", "head", "clavicle_l", "clavicle_r"),
}


def _mean_point(points: Sequence[Vec3], fallback: Vec3) -> Vec3:
    if not points:
        return fallback
    n = float(len(points))
    return (
        sum(p[0] for p in points) / n,
        sum(p[1] for p in points) / n,
        sum(p[2] for p in points) / n,
    )


def _dist_sq_point_to_segment(p: Vec3, a: Vec3, b: Vec3) -> Tuple[float, float]:
    abx, aby, abz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    apx, apy, apz = p[0] - a[0], p[1] - a[1], p[2] - a[2]
    ab_len_sq = abx * abx + aby * aby + abz * abz
    if ab_len_sq <= 1e-10:
        return apx * apx + apy * apy + apz * apz, 0.0
    t = max(0.0, min(1.0, (apx * abx + apy * aby + apz * abz) / ab_len_sq))
    cx = a[0] + t * abx - p[0]
    cy = a[1] + t * aby - p[1]
    cz = a[2] + t * abz - p[2]
    return cx * cx + cy * cy + cz * cz, math.sqrt(ab_len_sq)


def detect_front_flip_needed(coords: Sequence[Vec3], height: float = 1.70) -> bool:
    """Return True if toes extend toward +Y (needs 180-deg Z rotation to face -Y front)."""
    if not coords:
        return False
    foot_pts = [p for p in coords if p[2] <= 0.07 * height]
    ankle_pts = [p for p in coords if 0.09 * height <= p[2] <= 0.16 * height]
    if len(foot_pts) < 6 or len(ankle_pts) < 4:
        return False
    ankle_y = sum(p[1] for p in ankle_pts) / len(ankle_pts)
    foot_ys = sorted(p[1] for p in foot_pts)
    k = max(1, len(foot_ys) // 8)
    neg_ext = ankle_y - (sum(foot_ys[:k]) / k)
    pos_ext = (sum(foot_ys[-k:]) / k) - ankle_y
    return pos_ext > neg_ext + 0.015


def _slice_band(coords: Sequence[Vec3], z_lo: float, z_hi: float) -> List[Vec3]:
    return [p for p in coords if z_lo <= p[2] <= z_hi]


def _arm_points(arm_pts: Sequence[Vec3], sign: float, h: float) -> Tuple[Vec3, Vec3, Vec3, Vec3]:
    sh_def = (sign * 0.105 * h, 0.0, 0.815 * h)
    el_def = (sign * 0.220 * h, 0.0, 0.690 * h)
    wr_def = (sign * 0.320 * h, 0.0, 0.575 * h)
    tp_def = (sign * 0.380 * h, 0.0, 0.515 * h)
    if len(arm_pts) < 12:
        return sh_def, el_def, wr_def, tp_def

    mags = sorted(abs(p[0]) for p in arm_pts)
    x_lo = mags[0]
    x_hi = mags[-1]
    span = x_hi - x_lo
    if span < 0.14 * h:
        return sh_def, el_def, wr_def, tp_def

    def _band(t0: float, t1: float, fallback: Vec3) -> Vec3:
        lo, hi = x_lo + t0 * span, x_lo + t1 * span
        pts = [p for p in arm_pts if lo <= abs(p[0]) <= hi]
        return _mean_point(pts, fallback)

    sh = _band(0.0, 0.18, sh_def)
    el = _band(0.36, 0.54, el_def)
    wr = _band(0.72, 0.86, wr_def)
    tp = _band(0.88, 1.0, tp_def)
    return sh, el, wr, tp


def estimate_apose_landmarks(coords: Sequence[Vec3], height: float = 1.70) -> Dict[str, object]:
    """Fit GuideArmature bone head/tail coordinates to a normalized Z-up, -Y-front A-pose mesh."""
    h = float(height)
    xs = [p[0] for p in coords]
    z_max = max((p[2] for p in coords), default=h)
    h = max(0.5, z_max)

    # Narrow torso median X keeps asymmetrical hems from drifting the spine.
    torso_mid = _slice_band(coords, 0.55 * h, 0.78 * h)
    torso_xs = sorted(p[0] for p in torso_mid if abs(p[0]) < 0.22 * h)
    cx = torso_xs[len(torso_xs) // 2] if torso_xs else (sum(xs) / len(xs) if xs else 0.0)
    centered = [(p[0] - cx, p[1], p[2]) for p in coords]

    # Estimate neck height as narrowest slice in [0.79H, 0.88H].
    neck_z = 0.835 * h
    best_width = float("inf")
    neck_y = 0.0
    for step in range(9):
        z = (0.79 + 0.01 * step) * h
        band = [p for p in _slice_band(centered, z - 0.012 * h, z + 0.012 * h) if abs(p[0]) < 0.12 * h]
        if len(band) >= 6:
            w = max(p[0] for p in band) - min(p[0] for p in band)
            if w < best_width:
                best_width = w
                neck_y = sum(p[1] for p in band) / len(band)
                neck_z = z
    shoulder_z = min(neck_z - 0.04 * h, 0.805 * h)

    # Estimate torso half-width at chest/ribcage to separate arms cleanly.
    chest_band = [p for p in _slice_band(centered, 0.65 * h, 0.76 * h) if abs(p[0]) < 0.18 * h]
    if len(chest_band) >= 8:
        chest_xs = sorted(abs(p[0]) for p in chest_band)
        torso_half_w = max(0.08 * h, chest_xs[int(0.9 * (len(chest_xs) - 1))])
    else:
        torso_half_w = 0.105 * h
    arm_x_cutoff = torso_half_w + 0.015 * h

    arm_l_pts = [p for p in centered if p[0] >= arm_x_cutoff and 0.42 * h <= p[2] <= 0.88 * h]
    arm_r_pts = [p for p in centered if p[0] <= -arm_x_cutoff and 0.42 * h <= p[2] <= 0.88 * h]
    sh_l, el_l, wr_l, tp_l = _arm_points(arm_l_pts, 1.0, h)
    sh_r, el_r, wr_r, tp_r = _arm_points(arm_r_pts, -1.0, h)

    # Crotch height stays inside anatomical bounds so long áo dài skirts don't collapse legs.
    crotch_z = 0.47 * h
    for step in range(8):
        z = (0.43 + 0.01 * step) * h
        band = _slice_band(centered, z - 0.012 * h, z + 0.012 * h)
        if len(band) >= 12:
            mid = [p for p in band if abs(p[0]) <= 0.012 * h]
            if len(mid) / float(len(band)) > 0.14 and step > 0:
                crotch_z = z - 0.008 * h
                break
    crotch_z = max(0.43 * h, min(0.50 * h, crotch_z))

    def _y_center(z0: float, z1: float, fallback_y: float = 0.0) -> float:
        band = [p for p in _slice_band(centered, z0, z1) if abs(p[0]) <= 0.12 * h]
        return (sum(p[1] for p in band) / len(band)) if band else fallback_y

    pelvis_y = _y_center(crotch_z, crotch_z + 0.08 * h, 0.0)
    spine_y = _y_center(0.56 * h, 0.66 * h, pelvis_y)
    chest_y = _y_center(0.68 * h, 0.78 * h, spine_y)
    head_band = [p for p in _slice_band(centered, neck_z + 0.03 * h, h) if abs(p[0]) < 0.11 * h]
    head_y = (sum(p[1] for p in head_band) / len(head_band)) if head_band else neck_y

    def _leg_points(sign: float) -> Tuple[Vec3, Vec3, Vec3, Vec3]:
        side_pts = [p for p in centered if p[2] < crotch_z and p[0] * sign > 0.005]
        hip_def = (sign * 0.058 * h, pelvis_y, crotch_z + 0.015 * h)
        knee_def = (sign * 0.056 * h, pelvis_y - 0.005, 0.275 * h)
        ankle_def = (sign * 0.054 * h, pelvis_y + 0.005, 0.055 * h)
        toe_def = (sign * 0.054 * h, pelvis_y - 0.08 * h, 0.015 * h)
        if len(side_pts) < 12:
            return hip_def, knee_def, ankle_def, toe_def

        def _leg_band(z_frac: float, fallback: Vec3) -> Vec3:
            zc = z_frac * h
            pts = [p for p in side_pts if zc - 0.03 * h <= p[2] <= zc + 0.03 * h]
            return _mean_point(pts, fallback)

        hip = _leg_band(crotch_z / h - 0.02, hip_def)
        hip = (hip[0], hip[1], crotch_z + 0.012 * h)
        knee = _leg_band(0.275, knee_def)
        ankle = _leg_band(0.055, ankle_def)
        toe = (ankle[0], ankle[1] - 0.085 * h, 0.015 * h)
        return hip, knee, ankle, toe

    hip_l, knee_l, ankle_l, toe_l = _leg_points(1.0)
    hip_r, knee_r, ankle_r, toe_r = _leg_points(-1.0)

    # Shift landmarks back by cx so coordinates align with the mesh in world space.
    def _uncenter(p: Vec3) -> Vec3:
        return (p[0] + cx, p[1], p[2])

    clav_l_head = _uncenter((0.025 * h, chest_y, shoulder_z))
    clav_r_head = _uncenter((-0.025 * h, chest_y, shoulder_z))
    sh_l_u = _uncenter(sh_l)
    sh_r_u = _uncenter(sh_r)
    el_l_u = _uncenter(el_l)
    el_r_u = _uncenter(el_r)
    wr_l_u = _uncenter(wr_l)
    wr_r_u = _uncenter(wr_r)
    tp_l_u = _uncenter(tp_l)
    tp_r_u = _uncenter(tp_r)

    pelvis_head = _uncenter((0.0, pelvis_y, crotch_z + 0.025 * h))
    spine01_head = _uncenter((0.0, spine_y, crotch_z + 0.095 * h))
    spine02_head = _uncenter((0.0, spine_y, crotch_z + 0.175 * h))
    spine03_head = _uncenter((0.0, chest_y, shoulder_z - 0.03 * h))
    neck_head = _uncenter((0.0, neck_y, neck_z - 0.015 * h))
    head_base = _uncenter((0.0, head_y, neck_z + 0.04 * h))
    head_top = _uncenter((0.0, head_y, h))

    segments: Dict[str, Tuple[Vec3, Vec3]] = {
        "pelvis": (pelvis_head, spine01_head),
        "spine_01": (spine01_head, spine02_head),
        "spine_02": (spine02_head, spine03_head),
        "spine_03": (spine03_head, neck_head),
        "neck_01": (neck_head, head_base),
        "head": (head_base, head_top),
        "clavicle_l": (clav_l_head, sh_l_u),
        "upperarm_l": (sh_l_u, el_l_u),
        "lowerarm_l": (el_l_u, wr_l_u),
        "hand_l": (wr_l_u, tp_l_u),
        "clavicle_r": (clav_r_head, sh_r_u),
        "upperarm_r": (sh_r_u, el_r_u),
        "lowerarm_r": (el_r_u, wr_r_u),
        "hand_r": (wr_r_u, tp_r_u),
        "thigh_l": (_uncenter(hip_l), _uncenter(knee_l)),
        "calf_l": (_uncenter(knee_l), _uncenter(ankle_l)),
        "foot_l": (_uncenter(ankle_l), _uncenter(toe_l)),
        "thigh_r": (_uncenter(hip_r), _uncenter(knee_r)),
        "calf_r": (_uncenter(knee_r), _uncenter(ankle_r)),
        "foot_r": (_uncenter(ankle_r), _uncenter(toe_r)),
    }
    return {
        "segments": segments,
        "center_x": cx,
        "crotch_z": crotch_z,
        "arm_x_cutoff": arm_x_cutoff,
        "shoulder_z": shoulder_z,
        "height": h,
    }


def classify_vertex_region(coord: Vec3, landmarks: Dict[str, object]) -> str:
    """Partition an A-pose vertex cleanly into arm_l, arm_r, leg_l, leg_r, or torso_head."""
    cx = float(landmarks["center_x"])
    arm_cutoff = float(landmarks["arm_x_cutoff"])
    crotch_z = float(landmarks["crotch_z"])
    shoulder_z = float(landmarks["shoulder_z"])
    segments = landmarks["segments"]  # type: ignore[assignment]

    x_rel = coord[0] - cx
    z = coord[2]
    if z <= shoulder_z + 0.08:
        if x_rel >= arm_cutoff:
            arm_d = min(
                _dist_sq_point_to_segment(coord, *segments[b])[0]  # type: ignore[index]
                for b in ("upperarm_l", "lowerarm_l", "hand_l")
            )
            if arm_d < 0.045:
                return "arm_l"
        elif x_rel <= -arm_cutoff:
            arm_d = min(
                _dist_sq_point_to_segment(coord, *segments[b])[0]  # type: ignore[index]
                for b in ("upperarm_r", "lowerarm_r", "hand_r")
            )
            if arm_d < 0.045:
                return "arm_r"

    if z < crotch_z:
        return "leg_l" if x_rel >= 0.0 else "leg_r"
    return "torso_head"


def compute_region_capsule_weights(
    coord: Vec3,
    region: str,
    segments: Dict[str, Tuple[Vec3, Vec3]],
    sigma: float = 0.09,
    max_influences: int = 4,
) -> Dict[str, float]:
    """Return normalized RBF capsule weights restricted to `region` bones."""
    bone_names = REGION_BONES[region]
    scored: List[Tuple[str, float]] = []
    for name in bone_names:
        head, tail = segments[name]
        dist_sq, seg_len = _dist_sq_point_to_segment(coord, head, tail)
        s = max(sigma, 0.35 * seg_len)
        w = math.exp(-dist_sq / (2.0 * s * s))
        scored.append((name, w))

    scored.sort(key=lambda item: item[1], reverse=True)
    top = scored[:max_influences]
    total = sum(w for _, w in top)
    if total <= 1e-12:
        return {bone_names[0]: 1.0}
    return {name: w / total for name, w in top if w > 1e-6}
