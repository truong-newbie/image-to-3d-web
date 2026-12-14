"""Pure-Python 3D rotation math, coordinate conversions, OneEuro smoothing, and WAV lip-sync."""

import math
import struct
import wave
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

QuatWXYZ = Tuple[float, float, float, float]
Vec3 = Tuple[float, float, float]


def vec_sub(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def vec_norm(v: Vec3) -> float:
    return math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])


def vec_normalize(v: Vec3) -> Vec3:
    n = vec_norm(v)
    if n <= 1e-12:
        return (0.0, 0.0, 0.0)
    return (v[0] / n, v[1] / n, v[2] / n)


def vec_dot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def vec_cross(a: Vec3, b: Vec3) -> Vec3:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def quat_normalize(q: Sequence[float]) -> QuatWXYZ:
    w, x, y, z = float(q[0]), float(q[1]), float(q[2]), float(q[3])
    n = math.sqrt(w * w + x * x + y * y + z * z)
    if n <= 1e-12:
        return (1.0, 0.0, 0.0, 0.0)
    return (w / n, x / n, y / n, z / n)


def quat_conjugate(q: Sequence[float]) -> QuatWXYZ:
    w, x, y, z = quat_normalize(q)
    return (w, -x, -y, -z)


def quat_multiply(a: Sequence[float], b: Sequence[float]) -> QuatWXYZ:
    aw, ax, ay, az = float(a[0]), float(a[1]), float(a[2]), float(a[3])
    bw, bx, by, bz = float(b[0]), float(b[1]), float(b[2]), float(b[3])
    return quat_normalize(
        (
            aw * bw - ax * bx - ay * by - az * bz,
            aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw,
        )
    )


def quat_slerp(a: Sequence[float], b: Sequence[float], t: float) -> QuatWXYZ:
    t = max(0.0, min(1.0, float(t)))
    qa = quat_normalize(a)
    qb = quat_normalize(b)
    dot = qa[0] * qb[0] + qa[1] * qb[1] + qa[2] * qb[2] + qa[3] * qb[3]
    if dot < 0.0:
        qb = (-qb[0], -qb[1], -qb[2], -qb[3])
        dot = -dot
    if dot > 0.9995:
        return quat_normalize(
            tuple(qa[i] + t * (qb[i] - qa[i]) for i in range(4))
        )
    theta_0 = math.acos(max(-1.0, min(1.0, dot)))
    theta = theta_0 * t
    sin_theta = math.sin(theta)
    sin_theta_0 = math.sin(theta_0)
    s0 = math.cos(theta) - dot * sin_theta / sin_theta_0
    s1 = sin_theta / sin_theta_0
    return quat_normalize(tuple(s0 * qa[i] + s1 * qb[i] for i in range(4)))


def quat_from_vectors(src: Vec3, dst: Vec3) -> QuatWXYZ:
    """Returns shortest-arc unit quaternion [w, x, y, z] rotating unit src onto dst."""
    u = vec_normalize(src)
    v = vec_normalize(dst)
    if vec_norm(u) <= 1e-9 or vec_norm(v) <= 1e-9:
        return (1.0, 0.0, 0.0, 0.0)
    dot = vec_dot(u, v)
    if dot < -0.999999:
        ortho = vec_cross((1.0, 0.0, 0.0), u)
        if vec_norm(ortho) <= 1e-6:
            ortho = vec_cross((0.0, 1.0, 0.0), u)
        ortho = vec_normalize(ortho)
        return (0.0, ortho[0], ortho[1], ortho[2])
    c = vec_cross(u, v)
    return quat_normalize((1.0 + dot, c[0], c[1], c[2]))


def quat_yup_to_blender_zup(q_xyzw: Sequence[float]) -> QuatWXYZ:
    """Converts a Y-up glTF/MediaPipe quaternion [x, y, z, w] to Blender Z-up [w, x, y, z].

    Basis transform rotates +Y up -> +Z up (+90 deg around X): (x, y, z)_yup -> (x, -z, y)_zup.
    """
    x, y, z, w = float(q_xyzw[0]), float(q_xyzw[1]), float(q_xyzw[2]), float(q_xyzw[3])
    return quat_normalize((w, x, -z, y))


def vec_yup_to_blender_zup(v_xyz: Sequence[float]) -> Vec3:
    """Converts a Y-up 3D vector [x, y, z] to Blender Z-up (x, -z, y)."""
    return (float(v_xyz[0]), -float(v_xyz[2]), float(v_xyz[1]))


def quat_zup_to_yup(q_wxyz: Sequence[float]) -> QuatWXYZ:
    """Converts a Blender Z-up quaternion [w, x, y, z] back to Y-up [w, x, y, z]."""
    w, x, y, z = quat_normalize(q_wxyz)
    return quat_normalize((w, x, z, -y))


def vec_zup_to_yup(v_xyz: Sequence[float]) -> Vec3:
    """Converts a Blender Z-up 3D vector (x, y, z) back to Y-up (x, z, -y)."""
    return (float(v_xyz[0]), float(v_xyz[2]), -float(v_xyz[1]))


def mp_world_to_zup(pt: Sequence[float]) -> Vec3:
    """MediaPipe world coords (+X right, +Y down, +Z away) -> Blender Z-up (+X, +Z, -Y), det=+1."""
    return (float(pt[0]), float(pt[2]), -float(pt[1]))


class OneEuroFilter:
    """Adaptive low-pass filter that eliminates stationary jitter while keeping fast motion crisp."""

    def __init__(self, min_cutoff: float = 1.2, beta: float = 0.02, d_cutoff: float = 1.0) -> None:
        self.min_cutoff = float(min_cutoff)
        self.beta = float(beta)
        self.d_cutoff = float(d_cutoff)
        self._x_prev: float | None = None
        self._dx_prev: float = 0.0

    @staticmethod
    def _alpha(cutoff: float, dt: float) -> float:
        tau = 1.0 / (2.0 * math.pi * max(1e-6, cutoff))
        return 1.0 / (1.0 + tau / max(1e-6, dt))

    def filter(self, value: float, dt: float) -> float:
        val = float(value)
        if self._x_prev is None:
            self._x_prev = val
            self._dx_prev = 0.0
            return val
        dt = max(1e-4, float(dt))
        dx = (val - self._x_prev) / dt
        a_d = self._alpha(self.d_cutoff, dt)
        dx_hat = a_d * dx + (1.0 - a_d) * self._dx_prev
        cutoff = self.min_cutoff + self.beta * abs(dx_hat)
        a = self._alpha(cutoff, dt)
        x_hat = a * val + (1.0 - a) * self._x_prev
        self._x_prev = x_hat
        self._dx_prev = dx_hat
        return x_hat


def smooth_motion_frames(
    frames: List[Dict[str, Any]],
    fps: float,
    min_cutoff: float = 1.4,
    beta: float = 0.03,
) -> List[Dict[str, Any]]:
    """Applies per-component OneEuro smoothing + hemisphere continuity over bone quaternions."""
    if len(frames) <= 1:
        return frames
    dt = 1.0 / max(1e-3, float(fps))
    bone_filters: Dict[str, List[OneEuroFilter]] = {}
    last_seen_frame: Dict[str, int] = {}
    last_quats: Dict[str, QuatWXYZ] = {}
    expr_filters: Dict[str, OneEuroFilter] = {}
    smoothed: List[Dict[str, Any]] = []

    for frame_idx, frame in enumerate(frames):
        out_rots: Dict[str, List[float]] = {}
        for bone, raw_q in frame.get("rotations", {}).items():
            q = quat_normalize(raw_q)
            if bone in last_seen_frame and frame_idx - last_seen_frame[bone] > 3:
                bone_filters.pop(bone, None)
                last_quats.pop(bone, None)
            if bone in last_quats:
                prev = last_quats[bone]
                if sum(prev[i] * q[i] for i in range(4)) < 0.0:
                    q = (-q[0], -q[1], -q[2], -q[3])
            if bone not in bone_filters:
                bone_filters[bone] = [OneEuroFilter(min_cutoff, beta) for _ in range(4)]
            fq = quat_normalize([bone_filters[bone][i].filter(q[i], dt) for i in range(4)])
            last_quats[bone] = fq
            last_seen_frame[bone] = frame_idx
            out_rots[bone] = [round(c, 6) for c in fq]

        out_expr: Dict[str, float] = {}
        for key, val in frame.get("expressions", {}).items():
            if key not in expr_filters:
                expr_filters[key] = OneEuroFilter(min_cutoff=2.5, beta=0.05)
            clamped = max(0.0, min(1.0, expr_filters[key].filter(float(val), dt)))
            out_expr[key] = round(clamped, 4)

        next_frame = dict(frame)
        next_frame["rotations"] = out_rots
        next_frame["expressions"] = out_expr
        smoothed.append(next_frame)
    return smoothed


def audio_wav_to_mouth_weights(wav_path: str | Path, fps: float) -> List[float]:
    """Computes normalized per-frame mouth openness weights [0..1] from a 16-bit PCM WAV."""
    path = Path(wav_path)
    with wave.open(str(path), "rb") as wf:
        sample_rate = wf.getframerate()
        n_channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        total_frames = wf.getnframes()
        raw = wf.readframes(total_frames)

    if sampwidth != 2:
        raise ValueError(f"Chỉ hỗ trợ WAV PCM 16-bit (nhận sampwidth={sampwidth}).")
    total_samples = len(raw) // 2
    if total_samples == 0:
        return []

    samples = struct.unpack(f"<{total_samples}h", raw)
    mono = (
        samples
        if n_channels == 1
        else [
            sum(samples[i + ch] for ch in range(n_channels)) / n_channels
            for i in range(0, total_samples, n_channels)
        ]
    )

    safe_fps = max(1.0, float(fps))
    total_video_frames = max(1, int(math.ceil(len(mono) * safe_fps / max(1, sample_rate))))
    rms_values: List[float] = []
    for frame_idx in range(total_video_frames):
        start = int(round(frame_idx * sample_rate / safe_fps))
        end = int(round((frame_idx + 1) * sample_rate / safe_fps))
        if start >= len(mono):
            break
        chunk = mono[start : max(start + 1, min(end, len(mono)))]
        rms = math.sqrt(sum((s / 32768.0) ** 2 for s in chunk) / len(chunk))
        rms_values.append(rms)

    peak = max(rms_values) if rms_values else 0.0
    if peak < 1e-4:
        return [0.0 for _ in rms_values]

    # Gentle attack/release smoothing with noise floor threshold
    weights: List[float] = []
    prev = 0.0
    for rms in rms_values:
        norm = max(0.0, (rms / peak) - 0.06) / 0.94
        norm = min(1.0, norm ** 0.75)
        smooth = 0.55 * norm + 0.45 * prev
        prev = smooth
        weights.append(round(smooth, 4))
    return weights


def rodrigues_to_quat(rotvec: Sequence[float]) -> QuatWXYZ:
    """Converts an axis-angle 3-vector (radians) into unit quaternion [w, x, y, z]."""
    rx, ry, rz = float(rotvec[0]), float(rotvec[1]), float(rotvec[2])
    angle = math.sqrt(rx * rx + ry * ry + rz * rz)
    if angle < 1e-8:
        return (1.0, 0.5 * rx, 0.5 * ry, 0.5 * rz)
    half = 0.5 * angle
    s = math.sin(half) / angle
    return quat_normalize((math.cos(half), rx * s, ry * s, rz * s))


def rot_matrix_to_quat(m: Sequence[Sequence[float]]) -> QuatWXYZ:
    """Converts a 3x3 proper rotation matrix into unit quaternion [w, x, y, z]."""
    m00, m01, m02 = float(m[0][0]), float(m[0][1]), float(m[0][2])
    m10, m11, m12 = float(m[1][0]), float(m[1][1]), float(m[1][2])
    m20, m21, m22 = float(m[2][0]), float(m[2][1]), float(m[2][2])
    trace = m00 + m11 + m22
    if trace > 0.0:
        s = math.sqrt(trace + 1.0) * 2.0
        return quat_normalize((0.25 * s, (m21 - m12) / s, (m02 - m20) / s, (m10 - m01) / s))
    if m00 > m11 and m00 > m22:
        s = math.sqrt(1.0 + m00 - m11 - m22) * 2.0
        return quat_normalize(((m21 - m12) / s, 0.25 * s, (m01 + m10) / s, (m02 + m20) / s))
    if m11 > m22:
        s = math.sqrt(1.0 + m11 - m00 - m22) * 2.0
        return quat_normalize(((m02 - m20) / s, (m01 + m10) / s, 0.25 * s, (m12 + m21) / s))
    s = math.sqrt(1.0 + m22 - m00 - m11) * 2.0
    return quat_normalize(((m10 - m01) / s, (m02 + m20) / s, (m12 + m21) / s, 0.25 * s))


def quat_to_euler_zxy_deg(q: Sequence[float]) -> Tuple[float, float, float]:
    """Converts quaternion [w, x, y, z] to BVH Z-X-Y intrinsic Euler angles (degrees)."""
    w, x, y, z = quat_normalize(q)
    # R = Rz(rz) * Rx(rx) * Ry(ry)
    sin_x = max(-1.0, min(1.0, 2.0 * (w * x + y * z)))
    rx = math.asin(sin_x)
    if abs(math.cos(rx)) > 1e-6:
        rz = math.atan2(2.0 * (w * z - x * y), 1.0 - 2.0 * (x * x + z * z))
        ry = math.atan2(2.0 * (w * y - x * z), 1.0 - 2.0 * (x * x + y * y))
    else:
        rz = math.atan2(2.0 * (x * y + w * z), 1.0 - 2.0 * (y * y + z * z))
        ry = 0.0
    return (math.degrees(rz), math.degrees(rx), math.degrees(ry))


_mp_world_to_zup = mp_world_to_zup


def _midpoint(a: Vec3, b: Vec3) -> Vec3:
    return (0.5 * (a[0] + b[0]), 0.5 * (a[1] + b[1]), 0.5 * (a[2] + b[2]))


def _local_delta_quat(parent_global: QuatWXYZ, child_global: QuatWXYZ) -> List[float]:
    local = quat_multiply(quat_conjugate(parent_global), child_global)
    return [round(c, 6) for c in local]


def landmarks_to_vrm_quats(
    pose_landmarks: Sequence[Vec3],
    left_hand: Optional[Sequence[Vec3]] = None,
    right_hand: Optional[Sequence[Vec3]] = None,
    pose_visibilities: Optional[Sequence[float]] = None,
) -> Dict[str, List[float]]:
    """Converts MediaPipe 33-pt Pose (+ optional 21-pt Hands) into VRM bone quaternions [w,x,y,z].

    When `pose_visibilities` is supplied, off-screen limbs (visibility < 0.45) remain upright
    in standing rest pose rather than applying MediaPipe hallucinations.
    """
    if len(pose_landmarks) < 29:
        raise ValueError(f"Cần tối thiểu 29 pose landmarks (nhận {len(pose_landmarks)}).")

    def _vis_ok(*indices: int, threshold: float = 0.45) -> bool:
        if pose_visibilities is None:
            return True
        return all(
            idx < len(pose_visibilities) and float(pose_visibilities[idx]) >= threshold
            for idx in indices
        )

    pts = [_mp_world_to_zup(p) for p in pose_landmarks]
    hip_center = _midpoint(pts[23], pts[24])
    shoulder_center = _midpoint(pts[11], pts[12])
    ear_center = _midpoint(pts[7], pts[8])

    if _vis_ok(11, 12, 23, 24, threshold=0.35):
        torso_dir = vec_normalize(vec_sub(shoulder_center, hip_center))
        q_hips = quat_from_vectors((0.0, 0.0, 1.0), torso_dir) if vec_norm(torso_dir) > 1e-5 else (1.0, 0.0, 0.0, 0.0)
    else:
        q_hips = (1.0, 0.0, 0.0, 0.0)

    head_dir = vec_normalize(vec_sub(ear_center, shoulder_center))
    q_head_world = quat_from_vectors((0.0, 0.0, 1.0), head_dir) if vec_norm(head_dir) > 1e-5 else q_hips

    q_ul_world = (
        quat_from_vectors((1.0, 0.0, 0.0), vec_sub(pts[13], pts[11]))
        if _vis_ok(11, 13, threshold=0.35)
        else quat_from_vectors((1.0, 0.0, 0.0), (0.65, 0.0, -0.76))
    )
    q_ll_world = (
        quat_from_vectors((1.0, 0.0, 0.0), vec_sub(pts[15], pts[13]))
        if _vis_ok(13, 15, threshold=0.35)
        else q_ul_world
    )
    q_ur_world = (
        quat_from_vectors((-1.0, 0.0, 0.0), vec_sub(pts[14], pts[12]))
        if _vis_ok(12, 14, threshold=0.35)
        else quat_from_vectors((-1.0, 0.0, 0.0), (-0.65, 0.0, -0.76))
    )
    q_lr_world = (
        quat_from_vectors((-1.0, 0.0, 0.0), vec_sub(pts[16], pts[14]))
        if _vis_ok(14, 16, threshold=0.35)
        else q_ur_world
    )

    q_lul_world = quat_from_vectors((0.0, 0.0, -1.0), vec_sub(pts[25], pts[23])) if _vis_ok(23, 25) else (1.0, 0.0, 0.0, 0.0)
    q_lll_world = quat_from_vectors((0.0, 0.0, -1.0), vec_sub(pts[27], pts[25])) if _vis_ok(25, 27) else q_lul_world
    q_rul_world = quat_from_vectors((0.0, 0.0, -1.0), vec_sub(pts[26], pts[24])) if _vis_ok(24, 26) else (1.0, 0.0, 0.0, 0.0)
    q_rll_world = quat_from_vectors((0.0, 0.0, -1.0), vec_sub(pts[28], pts[26])) if _vis_ok(26, 28) else q_rul_world

    rotations: Dict[str, List[float]] = {
        "hips": [round(c, 6) for c in q_hips],
        "spine": [1.0, 0.0, 0.0, 0.0],
        "head": _local_delta_quat(q_hips, q_head_world),
        "leftUpperArm": _local_delta_quat(q_hips, q_ul_world),
        "leftLowerArm": _local_delta_quat(q_ul_world, q_ll_world),
        "rightUpperArm": _local_delta_quat(q_hips, q_ur_world),
        "rightLowerArm": _local_delta_quat(q_ur_world, q_lr_world),
        "leftUpperLeg": _local_delta_quat(q_hips, q_lul_world),
        "leftLowerLeg": _local_delta_quat(q_lul_world, q_lll_world),
        "rightUpperLeg": _local_delta_quat(q_hips, q_rul_world),
        "rightLowerLeg": _local_delta_quat(q_rul_world, q_rll_world),
    }

    # Optional 21-point hand landmark chain (thumb=1..4, index=5..8, middle=9..12, ring=13..16, little=17..20)
    finger_specs = (
        ("Thumb", (1, 2, 3, 4), ("Metacarpal", "Proximal", "Distal")),
        ("Index", (5, 6, 7, 8), ("Proximal", "Intermediate", "Distal")),
        ("Middle", (9, 10, 11, 12), ("Proximal", "Intermediate", "Distal")),
        ("Ring", (13, 14, 15, 16), ("Proximal", "Intermediate", "Distal")),
        ("Little", (17, 18, 19, 20), ("Proximal", "Intermediate", "Distal")),
    )
    for side_prefix, hand_pts, parent_q, rest_axis in (
        ("left", left_hand, q_ll_world, (1.0, 0.0, 0.0)),
        ("right", right_hand, q_lr_world, (-1.0, 0.0, 0.0)),
    ):
        if not hand_pts or len(hand_pts) < 21:
            continue
        h_zup = [_mp_world_to_zup(p) for p in hand_pts]
        for fname, indices, seg_names in finger_specs:
            prev_q = parent_q
            base_idx = 0 if fname == "Thumb" else indices[0]
            first_seg = vec_sub(h_zup[indices[0]], h_zup[0]) if fname == "Thumb" else vec_sub(h_zup[indices[1]], h_zup[base_idx])
            seg_vectors = [
                first_seg,
                vec_sub(h_zup[indices[2]], h_zup[indices[1]]),
                vec_sub(h_zup[indices[3]], h_zup[indices[2]]),
            ]
            for seg_name, seg_vec in zip(seg_names, seg_vectors):
                world_q = quat_from_vectors(rest_axis, seg_vec) if vec_norm(seg_vec) > 1e-5 else prev_q
                rotations[f"{side_prefix}{fname}{seg_name}"] = _local_delta_quat(prev_q, world_q)
                prev_q = world_q

    return rotations


_SMPL_BODY_INDEX_TO_VRM: Tuple[Tuple[int, str], ...] = (
    (0, "leftUpperLeg"),
    (1, "rightUpperLeg"),
    (2, "spine"),
    (3, "leftLowerLeg"),
    (4, "rightLowerLeg"),
    (5, "chest"),
    (6, "leftFoot"),
    (7, "rightFoot"),
    (8, "upperChest"),
    (9, "leftToes"),
    (10, "rightToes"),
    (11, "neck"),
    (12, "leftShoulder"),
    (13, "rightShoulder"),
    (14, "head"),
    (15, "leftUpperArm"),
    (16, "rightUpperArm"),
    (17, "leftLowerArm"),
    (18, "rightLowerArm"),
    (19, "leftHand"),
    (20, "rightHand"),
)


def smpl_pose_to_vrm_quats(
    body_pose_21x3: Sequence[Sequence[float]],
    global_orient_3: Optional[Sequence[float]] = None,
) -> Dict[str, List[float]]:
    """Maps GVHMR/SMPL 21-joint Y-up axis-angle vectors (NO mesh) to Blender Z-up VRM quats."""
    if len(body_pose_21x3) < 21:
        raise ValueError(f"Cần 21 vector body_pose SMPL (nhận {len(body_pose_21x3)}).")
    rotations: Dict[str, List[float]] = {}
    if global_orient_3 is not None:
        qg = rodrigues_to_quat(global_orient_3)
        qz = quat_yup_to_blender_zup((qg[1], qg[2], qg[3], qg[0]))
        rotations["hips"] = [round(c, 6) for c in qz]
    else:
        rotations["hips"] = [1.0, 0.0, 0.0, 0.0]

    for idx, vrm_bone in _SMPL_BODY_INDEX_TO_VRM:
        q = rodrigues_to_quat(body_pose_21x3[idx])
        qz = quat_yup_to_blender_zup((q[1], q[2], q[3], q[0]))
        rotations[vrm_bone] = [round(c, 6) for c in qz]
    return rotations


JOINT_MAX_ANGLE_DEG: Dict[str, float] = {
    "spine": 35.0,
    "chest": 35.0,
    "upperChest": 25.0,
    "neck": 50.0,
    "head": 60.0,
    "leftShoulder": 35.0,
    "rightShoulder": 35.0,
    "leftUpperArm": 135.0,
    "rightUpperArm": 135.0,
    "leftLowerArm": 145.0,
    "rightLowerArm": 145.0,
    "leftHand": 65.0,
    "rightHand": 65.0,
    "leftUpperLeg": 115.0,
    "rightUpperLeg": 115.0,
    "leftLowerLeg": 145.0,
    "rightLowerLeg": 145.0,
    "leftFoot": 50.0,
    "rightFoot": 50.0,
}

_FINGER_KEYWORDS = ("Thumb", "Index", "Middle", "Ring", "Little")


def clamp_quat_angle(q: Sequence[float], max_deg: float) -> QuatWXYZ:
    """Clamps a quaternion's shortest geodesic rotation angle from identity to `max_deg`."""
    w, x, y, z = quat_normalize(q)
    if not (math.isfinite(w) and math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
        return (1.0, 0.0, 0.0, 0.0)
    if w < 0.0:
        w, x, y, z = -w, -x, -y, -z
    angle = 2.0 * math.acos(max(-1.0, min(1.0, w)))
    max_rad = math.radians(max(0.0, float(max_deg)))
    if angle <= max_rad or angle <= 1e-8:
        return (w, x, y, z)
    sin_half = math.sqrt(max(0.0, 1.0 - w * w))
    if sin_half <= 1e-8:
        return (1.0, 0.0, 0.0, 0.0)
    new_half = 0.5 * max_rad
    scale = math.sin(new_half) / sin_half
    return quat_normalize((math.cos(new_half), x * scale, y * scale, z * scale))


def sanitize_motion_frames(
    frames: List[Dict[str, Any]],
    *,
    drop_fingers: bool = True,
    enforce_limits: bool = True,
) -> List[Dict[str, Any]]:
    """Strips noisy finger rotations (optional) and enforces biological joint angle limits."""
    sanitized: List[Dict[str, Any]] = []
    for frame in frames:
        clean_rots: Dict[str, List[float]] = {}
        for bone, raw_q in frame.get("rotations", {}).items():
            if drop_fingers and any(kw in bone for kw in _FINGER_KEYWORDS):
                continue
            q = quat_normalize(raw_q)
            if enforce_limits and bone in JOINT_MAX_ANGLE_DEG:
                q = clamp_quat_angle(q, JOINT_MAX_ANGLE_DEG[bone])
            clean_rots[bone] = [round(c, 6) for c in q]
        next_frame = dict(frame)
        next_frame["rotations"] = clean_rots
        sanitized.append(next_frame)
    return sanitized
