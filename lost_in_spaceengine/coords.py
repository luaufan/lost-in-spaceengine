"""Exact SpaceEngine 128-bit fixed-point coordinate math, quaternion kinematics, spawn sampling, and scoring."""

from __future__ import annotations

import dataclasses
import math
import pathlib
import random
import re
from typing import Optional

# SpaceEngine universal coordinates: Sol (Sun) is at (0, 0, 0); 1 parsec = 2^80 units.
PC_UNIT: int = 1 << 80
LY_PER_PC: float = 3.2615637771674336
AU_PER_PC: float = 206264.80624709636
AU_PER_LY: float = AU_PER_PC / LY_PER_PC
DEFAULT_EPOCH: str = "2026.03.04 13:55:12.75"
DEFAULT_TIME_HEX: str = "+258DB0147B748B3CD55388C528"

# Exact 128-bit center of Earth at DEFAULT_EPOCH (TimeScale=0), measured directly from SpaceEngine 0.991
# (|Earth - Sol| = 0.99257175 AU on 2026-03-04 13:55:12.75 UTC).
EARTH_ABS_POS: tuple[int, int, int] = (
    1472672515530645248,
    639199667622802816,
    -5591598307556031488,
)
EARTH_VIEW_AU_DEFAULT: float = 0.05  # ~7.5 million km (~20x lunar distance); Earth visibly resolvable

DIFFICULTY_PRESETS: dict[str, dict[str, float]] = {
    "easy": {"min_ly": 0.5, "max_ly": 2.0, "init_speed": 0.25},
    "medium": {"min_ly": 3.0, "max_ly": 8.0, "init_speed": 0.5},
    "hard": {"min_ly": 15.0, "max_ly": 30.0, "init_speed": 2.0},
    "local_bubble": {"min_ly": 70.0, "max_ly": 110.0, "init_speed": 10.0},
    "galactic": {"min_ly": 15000.0, "max_ly": 35000.0, "init_speed": 5000.0},
    "intergalactic": {"min_ly": 500_000_000.0, "max_ly": 700_000_000.0, "init_speed": 100_000_000.0},
}

UNIT_TO_LY: dict[str, float] = {
    "au": 1.0 / AU_PER_LY,
    "ly": 1.0,
    "pc": LY_PER_PC,
    "kly": 1_000.0,
    "mly": 1_000_000.0,
}

EARTH_RADIUS_KM: float = 6371.0
KM_PER_AU: float = 149_597_870.7
EARTH_RADIUS_AU: float = EARTH_RADIUS_KM / KM_PER_AU
EARTH_MIN_FOV_FRACTION_DEFAULT: float = 0.10
EARTH_MIN_SUN_SEP_DEG_DEFAULT: float = 15.0

GOAL_TIERS = ("earth_photo", "earth", "inner_solar_system", "solar_system", "none")


@dataclasses.dataclass(frozen=True)
class SpawnSpec:
    seed: int
    abs_pos: tuple[int, int, int]
    orientation: tuple[float, float, float, float]  # SpaceEngine (w, x, y, z)
    velocity_ly_s: float
    fov_deg: float
    dist_sol_ly: float
    difficulty: str = "medium"

    def to_dict(self) -> dict:
        x_ly, y_ly, z_ly = pos_to_ly(self.abs_pos)
        return {
            "seed": self.seed,
            "difficulty": self.difficulty,
            "abs_pos_hex": [fmt_hex(v) for v in self.abs_pos],
            "pos_ly": [round(x_ly, 6), round(y_ly, 6), round(z_ly, 6)],
            "orientation_wxyz": [round(v, 8) for v in self.orientation],
            "velocity_ly_s": self.velocity_ly_s,
            "fov_deg": self.fov_deg,
            "dist_sol_ly": round(self.dist_sol_ly, 6),
            "dist_earth_au": round(dist_earth_au(self.abs_pos), 3),
        }


@dataclasses.dataclass
class CameraPose:
    """Exact live 128-bit SpaceEngine camera state used by the async multiplexer."""

    abs_pos: tuple[int, int, int]
    orientation: tuple[float, float, float, float]  # SpaceEngine (w, x, y, z)
    velocity_ly_s: float
    fov_deg: float

    @classmethod
    def from_spawn(cls, spawn: SpawnSpec) -> "CameraPose":
        return cls(
            abs_pos=spawn.abs_pos,
            orientation=quat_normalize(spawn.orientation),
            velocity_ly_s=spawn.velocity_ly_s,
            fov_deg=spawn.fov_deg,
        )

    def to_save_state(self) -> "SaveState":
        return SaveState(
            abs_pos=self.abs_pos,
            orientation=self.orientation,
            velocity_pc_s=ly_to_pc(self.velocity_ly_s),
            ref_body="Sun",
        )


def fmt_hex(value: int) -> str:
    return ("+" if value >= 0 else "-") + format(abs(int(value)), "X")


def ly_to_pos(x_ly: float, y_ly: float, z_ly: float) -> tuple[int, int, int]:
    scale = PC_UNIT / LY_PER_PC
    return (int(round(x_ly * scale)), int(round(y_ly * scale)), int(round(z_ly * scale)))


def pos_to_ly(pos: tuple[int, int, int]) -> tuple[float, float, float]:
    scale = LY_PER_PC / float(PC_UNIT)
    return (pos[0] * scale, pos[1] * scale, pos[2] * scale)


def dist_sol_ly(pos: tuple[int, int, int]) -> float:
    x, y, z = pos_to_ly(pos)
    return math.sqrt(x * x + y * y + z * z)


def dist_sol_au(pos: tuple[int, int, int]) -> float:
    return dist_sol_ly(pos) * AU_PER_LY


def dist_between_ly(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    scale = LY_PER_PC / float(PC_UNIT)
    dx = (a[0] - b[0]) * scale
    dy = (a[1] - b[1]) * scale
    dz = (a[2] - b[2]) * scale
    return math.sqrt(dx * dx + dy * dy + dz * dz)


def dist_earth_au(pos: tuple[int, int, int]) -> float:
    """Exact distance in AU from `pos` to Earth's 128-bit center at DEFAULT_EPOCH."""
    scale = AU_PER_PC / float(PC_UNIT)
    dx = (pos[0] - EARTH_ABS_POS[0]) * scale
    dy = (pos[1] - EARTH_ABS_POS[1]) * scale
    dz = (pos[2] - EARTH_ABS_POS[2]) * scale
    return math.sqrt(dx * dx + dy * dy + dz * dz)


def ly_to_pc(ly: float) -> float:
    return ly / LY_PER_PC


# ---- SpaceEngine Quaternion Kinematics (empirically calibrated against SpaceEngine 0.991) ----
# SpaceEngine stores Orientation/Rot in (w, x, y, z) order with OpenGL right-handed camera axes:
#   local right   = (+1,  0,  0)  [D]
#   local up      = ( 0, +1,  0)  [R]
#   local forward = ( 0,  0, -1)  [W]
# Intrinsic camera rotations right-multiply q_new = quat_mul(q, q_delta):
#   yaw_deg   > 0 (turn right, L):  rotate by -yaw_deg   about local +Y
#   pitch_deg > 0 (pitch up,   I):  rotate by +pitch_deg about local +X
#   roll_deg  > 0 (roll CW,    E):  rotate by -roll_deg  about local +Z


def quat_normalize(q: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    w, x, y, z = q
    n = math.sqrt(w * w + x * x + y * y + z * z)
    if n < 1e-15:
        return (1.0, 0.0, 0.0, 0.0)
    return (w / n, x / n, y / n, z / n)


def quat_conj(q: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    return (q[0], -q[1], -q[2], -q[3])


def check_earth_photo_goal(
    pose: CameraPose,
    min_fov_fraction: float = EARTH_MIN_FOV_FRACTION_DEFAULT,
    min_sun_sep_deg: float = EARTH_MIN_SUN_SEP_DEG_DEFAULT,
) -> dict:
    """Exact 3D geometric check: Earth is in the 16:9 frame, fills >= min_fov_fraction of vertical FOV,
    and is >= min_sun_sep_deg away from the Sun so solar glare/rays do not block it.
    """
    scale_au = AU_PER_PC / float(PC_UNIT)
    # Vector camera -> Earth (in AU)
    ex = (EARTH_ABS_POS[0] - pose.abs_pos[0]) * scale_au
    ey = (EARTH_ABS_POS[1] - pose.abs_pos[1]) * scale_au
    ez = (EARTH_ABS_POS[2] - pose.abs_pos[2]) * scale_au
    d_earth_au = math.sqrt(ex * ex + ey * ey + ez * ez)
    d_earth_km = d_earth_au * KM_PER_AU

    # Vector camera -> Sol (in AU)
    sx = -pose.abs_pos[0] * scale_au
    sy = -pose.abs_pos[1] * scale_au
    sz = -pose.abs_pos[2] * scale_au
    d_sun_au = math.sqrt(sx * sx + sy * sy + sz * sz)

    if d_earth_au <= EARTH_RADIUS_AU:
        angular_deg = 180.0
    else:
        angular_deg = math.degrees(2.0 * math.asin(min(1.0, EARTH_RADIUS_AU / d_earth_au)))

    vfov = max(0.5, float(pose.fov_deg))
    hfov = math.degrees(2.0 * math.atan(math.tan(math.radians(vfov * 0.5)) * (16.0 / 9.0)))
    fov_fraction = angular_deg / vfov

    # Transform camera -> Earth unit vector into camera-local frame (forward = -Z, right = +X, up = +Y)
    in_frame = False
    off_center_deg = 180.0
    if d_earth_au > 1e-12:
        ue = (ex / d_earth_au, ey / d_earth_au, ez / d_earth_au)
        lx, ly, lz = quat_rotate(quat_conj(pose.orientation), ue)
        if lz < 0.0:
            ang_x = abs(math.degrees(math.atan2(lx, -lz)))
            ang_y = abs(math.degrees(math.atan2(ly, -lz)))
            off_center_deg = math.degrees(math.acos(max(-1.0, min(1.0, -lz))))
            # Keep Earth's center comfortably inside the frame (at least half its disk inside viewport)
            in_frame = (ang_y <= vfov * 0.48) and (ang_x <= hfov * 0.48)

    # Angular separation between camera->Earth and camera->Sol (rejects Sun behind/beside Earth glaring it out)
    sun_sep_deg = 180.0
    if d_earth_au > 1e-12 and d_sun_au > 1e-12:
        cos_sep = (ex * sx + ey * sy + ez * sz) / (d_earth_au * d_sun_au)
        sun_sep_deg = math.degrees(math.acos(max(-1.0, min(1.0, cos_sep))))

    sun_clear = sun_sep_deg >= min_sun_sep_deg
    size_ok = (d_earth_au > EARTH_RADIUS_AU) and (fov_fraction >= min_fov_fraction)
    reached = bool(in_frame and size_ok and sun_clear)
    return {
        "reached": reached,
        "in_frame": in_frame,
        "size_ok": size_ok,
        "sun_clear": sun_clear,
        "earth_angular_deg": round(angular_deg, 4),
        "fov_fraction": round(fov_fraction, 4),
        "sun_sep_deg": round(sun_sep_deg, 2),
        "off_center_deg": round(off_center_deg, 2),
        "dist_earth_au": round(d_earth_au, 6),
        "dist_earth_km": round(d_earth_km, 1),
    }


def quat_mul(
    a: tuple[float, float, float, float], b: tuple[float, float, float, float]
) -> tuple[float, float, float, float]:
    aw, ax, ay, az = a
    bw, bx, by, bz = b
    return (
        aw * bw - ax * bx - ay * by - az * bz,
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
    )


def quat_rotate(q: tuple[float, float, float, float], v: tuple[float, float, float]) -> tuple[float, float, float]:
    """Rotate local 3-vector `v` into world space via q * (0, v) * q*."""
    w, x, y, z = q
    vx, vy, vz = v
    tx = 2.0 * (y * vz - z * vy)
    ty = 2.0 * (z * vx - x * vz)
    tz = 2.0 * (x * vy - y * vx)
    return (
        vx + w * tx + (y * tz - z * ty),
        vy + w * ty + (z * tx - x * tz),
        vz + w * tz + (x * ty - y * tx),
    )


def apply_look(
    pose: CameraPose, yaw_deg: float = 0.0, pitch_deg: float = 0.0, roll_deg: float = 0.0
) -> CameraPose:
    q = pose.orientation
    if abs(yaw_deg) > 1e-6:
        half = math.radians(-yaw_deg) * 0.5
        q = quat_mul(q, (math.cos(half), 0.0, math.sin(half), 0.0))
    if abs(pitch_deg) > 1e-6:
        half = math.radians(pitch_deg) * 0.5
        q = quat_mul(q, (math.cos(half), math.sin(half), 0.0, 0.0))
    if abs(roll_deg) > 1e-6:
        half = math.radians(-roll_deg) * 0.5
        q = quat_mul(q, (math.cos(half), 0.0, 0.0, math.sin(half)))
    return CameraPose(
        abs_pos=pose.abs_pos,
        orientation=quat_normalize(q),
        velocity_ly_s=pose.velocity_ly_s,
        fov_deg=pose.fov_deg,
    )


_LOCAL_FLY_DIRS: dict[str, tuple[float, float, float]] = {
    "forward": (0.0, 0.0, -1.0),
    "back": (0.0, 0.0, 1.0),
    "right": (1.0, 0.0, 0.0),
    "left": (-1.0, 0.0, 0.0),
    "up": (0.0, 1.0, 0.0),
    "down": (0.0, -1.0, 0.0),
}


def apply_fly_distance(pose: CameraPose, direction: str, dist_ly: float) -> tuple[CameraPose, float]:
    local_dir = _LOCAL_FLY_DIRS.get(direction)
    if local_dir is None:
        raise ValueError(f"Invalid fly direction: {direction!r}")
    dist_ly = max(1e-12, min(1e9, float(dist_ly)))
    wx, wy, wz = quat_rotate(pose.orientation, local_dir)
    dx, dy, dz = ly_to_pos(wx * dist_ly, wy * dist_ly, wz * dist_ly)
    new_pos = (pose.abs_pos[0] + dx, pose.abs_pos[1] + dy, pose.abs_pos[2] + dz)
    return (
        CameraPose(
            abs_pos=new_pos,
            orientation=pose.orientation,
            velocity_ly_s=pose.velocity_ly_s,
            fov_deg=pose.fov_deg,
        ),
        dist_ly,
    )


def apply_fly(pose: CameraPose, direction: str, duration_s: float) -> tuple[CameraPose, float]:
    return apply_fly_distance(pose, direction, duration_s * pose.velocity_ly_s)


def _apply_single_pose_action(pose: CameraPose, action: dict) -> tuple[CameraPose, dict, bool]:
    if isinstance(action.get("action"), dict):
        action = action["action"]
    kind = str(action.get("action", "")).strip().lower()
    result: dict = {"action": kind, "status": "ok"}

    if kind == "look":
        yaw = max(-180.0, min(180.0, float(action.get("yaw_deg", 0.0))))
        pitch = max(-90.0, min(90.0, float(action.get("pitch_deg", 0.0))))
        roll = max(-180.0, min(180.0, float(action.get("roll_deg", 0.0))))
        new_pose = apply_look(pose, yaw_deg=yaw, pitch_deg=pitch, roll_deg=roll)
        result.update({"yaw_deg": yaw, "pitch_deg": pitch, "roll_deg": roll})
        return new_pose, result, True

    if kind == "fly":
        direction = str(action.get("direction", "forward")).strip().lower()
        dist_ly: Optional[float] = None
        if action.get("distance") is not None:
            unit = str(action.get("unit", "ly")).strip().lower()
            if unit not in UNIT_TO_LY:
                raise ValueError(f"Unsupported fly unit {unit!r}; expected one of {list(UNIT_TO_LY)}")
            dist_ly = float(action["distance"]) * UNIT_TO_LY[unit]
            result.update({"distance": float(action["distance"]), "unit": unit})
        elif action.get("distance_au") is not None:
            dist_ly = float(action["distance_au"]) * UNIT_TO_LY["au"]
            result.update({"distance": float(action["distance_au"]), "unit": "au"})
        elif action.get("distance_ly") is not None:
            dist_ly = float(action["distance_ly"])
            result.update({"distance": float(action["distance_ly"]), "unit": "ly"})
        elif action.get("distance_kly") is not None:
            dist_ly = float(action["distance_kly"]) * 1_000.0
            result.update({"distance": float(action["distance_kly"]), "unit": "kly"})
        elif action.get("distance_mly") is not None:
            dist_ly = float(action["distance_mly"]) * 1_000_000.0
            result.update({"distance": float(action["distance_mly"]), "unit": "mly"})

        if dist_ly is not None:
            new_pose, actual_ly = apply_fly_distance(pose, direction, dist_ly)
            result.update({"direction": direction, "approx_distance_ly": round(actual_ly, 9)})
        else:
            duration = max(0.05, min(8.0, float(action.get("duration_s", 1.0))))
            new_pose, actual_ly = apply_fly(pose, direction, duration)
            result.update(
                {
                    "direction": direction,
                    "duration_s": duration,
                    "approx_distance_ly": round(actual_ly, 9),
                }
            )
        return new_pose, result, True

    if kind == "set_speed":
        clamped = max(1e-10, min(1e9, float(action.get("ly_per_sec", 0.5))))
        new_pose = CameraPose(
            abs_pos=pose.abs_pos,
            orientation=pose.orientation,
            velocity_ly_s=clamped,
            fov_deg=pose.fov_deg,
        )
        result["ly_per_sec"] = clamped
        return new_pose, result, False

    if kind == "set_fov":
        clamped = max(0.5, min(110.0, float(action.get("fov_deg", 45.0))))
        new_pose = CameraPose(
            abs_pos=pose.abs_pos,
            orientation=pose.orientation,
            velocity_ly_s=pose.velocity_ly_s,
            fov_deg=clamped,
        )
        result["fov_deg"] = clamped
        return new_pose, result, True

    if kind == "wait":
        duration = max(0.05, min(5.0, float(action.get("duration_s", 0.5))))
        result["duration_s"] = duration
        return pose, result, False

    if kind == "declare_found":
        result["reasoning"] = str(action.get("reasoning", ""))
        result["terminal"] = True
        return pose, result, False

    raise ValueError(f"Unknown action type: {kind!r}")


def apply_pose_action(pose: CameraPose, action: dict) -> tuple[CameraPose, dict, bool]:
    """Apply a single action or compound `{"actions": [...]}` sequence (up to 4 sub-actions) to `pose`.

    Returns `(new_pose, exec_result, needs_rerender)`.
    """
    if isinstance(action.get("actions"), list):
        sub_actions = action["actions"][:4]
        if not sub_actions:
            raise ValueError("Empty compound 'actions' list")
        cur = pose
        sub_results = []
        any_render = False
        terminal = False
        for sub in sub_actions:
            if not isinstance(sub, dict):
                raise ValueError(f"Compound sub-action must be a JSON object, got {type(sub).__name__}")
            cur, res, nr = _apply_single_pose_action(cur, sub)
            sub_results.append(res)
            any_render = any_render or nr
            if res.get("terminal"):
                terminal = True
                break
        out: dict = {"action": "compound", "status": "ok", "steps": sub_results}
        if terminal:
            out["terminal"] = True
        return cur, out, any_render
    return _apply_single_pose_action(pose, action)


def random_unit_quaternion(rng: random.Random) -> tuple[float, float, float, float]:
    """Uniform random unit quaternion on SO(3) via Shoemake's method (deterministic with existing seeds)."""
    u1 = rng.random()
    u2 = rng.random() * 2.0 * math.pi
    u3 = rng.random() * 2.0 * math.pi
    sq1 = math.sqrt(1.0 - u1)
    sq2 = math.sqrt(u1)
    return (sq1 * math.sin(u2), sq1 * math.cos(u2), sq2 * math.sin(u3), sq2 * math.cos(u3))


def sample_spawn(
    seed: int,
    min_ly: float = 3.0,
    max_ly: float = 8.0,
    velocity_ly_s: float = 0.5,
    fov_deg: float = 45.0,
    difficulty: str = "medium",
) -> SpawnSpec:
    """Deterministically sample a point on the spherical shell [min_ly, max_ly] from Sol."""
    if min_ly <= 0 or max_ly < min_ly:
        raise ValueError(f"Invalid distance range: [{min_ly}, {max_ly}]")
    rng = random.Random(seed)
    z = rng.uniform(-1.0, 1.0)
    phi = rng.uniform(0.0, 2.0 * math.pi)
    r_xy = math.sqrt(max(0.0, 1.0 - z * z))
    ux, uy, uz = r_xy * math.cos(phi), r_xy * math.sin(phi), z
    radius_ly = rng.uniform(min_ly, max_ly)
    abs_pos = ly_to_pos(ux * radius_ly, uy * radius_ly, uz * radius_ly)
    quat = random_unit_quaternion(rng)
    return SpawnSpec(
        seed=seed,
        abs_pos=abs_pos,
        orientation=quat,
        velocity_ly_s=velocity_ly_s,
        fov_deg=fov_deg,
        dist_sol_ly=dist_sol_ly(abs_pos),
        difficulty=difficulty,
    )


def build_save_user_cfg(spawn: SpawnSpec) -> str:
    px, py, pz = spawn.abs_pos
    qw, qx, qy, qz = spawn.orientation
    vel_pc = ly_to_pc(spawn.velocity_ly_s)
    return (
        'UserName    "BenchAgent"\n'
        "LastMode    0\n\n"
        "Planetarium\n"
        "{\n"
        "\tMoveMode    1\n"
        "\tBindMode    0\n"
        '\tRefBody     "Sun"\n'
        '\tRefParent   ""\n'
        f"\tAbsPosition ({fmt_hex(px)}, {fmt_hex(py)}, {fmt_hex(pz)})\n"
        "\tRelPosition (+0, +0, +0)\n"
        f"\tOrientation ({qw:.15e}, {qx:.15e}, {qy:.15e}, {qz:.15e})\n"
        f"\tVelocity    {vel_pc:.15e}\n"
        "\tTimeScale   0\n"
        f"\tTime        {DEFAULT_TIME_HEX}\n"
        f'\tDate        "{DEFAULT_EPOCH}"\n'
        "}\n"
    )


def build_pose_teleport_script(pose: CameraPose) -> str:
    px, py, pz = pose.abs_pos
    qw, qx, qy, qz = pose.orientation
    vel_pc = ly_to_pc(pose.velocity_ly_s)
    return (
        "GotoLocation\n"
        "{\n"
        '\tBody "Sun"\n'
        '\tParent "Solar System"\n'
        f'\tDate "{DEFAULT_EPOCH}"\n'
        f"\tPos ({fmt_hex(px)} {fmt_hex(py)} {fmt_hex(pz)})\n"
        f"\tRot ({qw:.15g} {qx:.15g} {qy:.15g} {qz:.15g})\n"
        f"\tVel {vel_pc:.15g}\n"
        "\tBindMode 0\n"
        "}\n"
        f"FOV {pose.fov_deg:.4g}\n"
        "StopMotion\n"
        "StopRotation\n"
        "StopTime\n"
        "Unselect\n"
        "HideAllDialogs\n"
        "HideAllToolbars\n"
    )


def build_teleport_script(spawn: SpawnSpec) -> str:
    return build_pose_teleport_script(CameraPose.from_spawn(spawn))


@dataclasses.dataclass
class SaveState:
    abs_pos: tuple[int, int, int]
    orientation: tuple[float, float, float, float]
    velocity_pc_s: float
    ref_body: str

    @property
    def dist_sol_ly(self) -> float:
        return dist_sol_ly(self.abs_pos)

    @property
    def dist_sol_au(self) -> float:
        return self.dist_sol_ly * AU_PER_LY

    @property
    def dist_earth_au(self) -> float:
        return dist_earth_au(self.abs_pos)

    @property
    def velocity_ly_s(self) -> float:
        return self.velocity_pc_s * LY_PER_PC


def parse_save_cfg(path: pathlib.Path) -> Optional[SaveState]:
    if not path.exists():
        return None
    txt = path.read_text(errors="ignore")
    m_pos = re.search(
        r"AbsPosition\s*\(\s*([+-][0-9A-Fa-f]+)\s*,\s*([+-][0-9A-Fa-f]+)\s*,\s*([+-][0-9A-Fa-f]+)\s*\)",
        txt,
    )
    m_rot = re.search(
        r"Orientation\s*\(\s*([^,]+),\s*([^,]+),\s*([^,]+),\s*([^)]+)\)",
        txt,
    )
    m_vel = re.search(r"Velocity\s+(\S+)", txt)
    m_ref = re.search(r'RefBody\s+"([^"]*)"', txt)
    if not (m_pos and m_rot and m_vel):
        return None
    return SaveState(
        abs_pos=tuple(int(g, 16) for g in m_pos.groups()),
        orientation=tuple(float(g) for g in m_rot.groups()),
        velocity_pc_s=float(m_vel.group(1)),
        ref_body=m_ref.group(1) if m_ref else "",
    )


def score_episode(
    spawn: SpawnSpec,
    final_state: Optional[SaveState],
    steps: int,
    declared_found: bool,
    early_stop_reason: Optional[str] = None,
    earth_view_au: float = EARTH_VIEW_AU_DEFAULT,
) -> dict:
    if final_state is None:
        return {
            "ok": False,
            "error": "Missing final state",
            "steps": steps,
            "declared_found": declared_found,
            "early_stop_reason": early_stop_reason,
        }
    start_ly = spawn.dist_sol_ly
    end_ly = final_state.dist_sol_ly
    end_au = final_state.dist_sol_au
    end_earth_au = final_state.dist_earth_au
    moved_ly = dist_between_ly(spawn.abs_pos, final_state.abs_pos)
    progress_pct = ((start_ly - end_ly) / start_ly * 100.0) if start_ly > 0 else 0.0

    # Compute aim error (angle between displacement vector and true direction to Sol) + closest segment approach.
    p0 = pos_to_ly(spawn.abs_pos)
    p1 = pos_to_ly(final_state.abs_pos)
    dv = [p1[i] - p0[i] for i in range(3)]
    dn = math.sqrt(sum(x * x for x in dv))
    if dn > 1e-9 and start_ly > 1e-9:
        cos_sim = sum(dv[i] * (-p0[i]) for i in range(3)) / (dn * start_ly)
        aim_error_deg: Optional[float] = round(math.degrees(math.acos(max(-1.0, min(1.0, cos_sim)))), 2)
        t = max(0.0, min(1.0, sum((-p0[i]) * dv[i] for i in range(3)) / (dn * dn)))
        closest_seg_ly = math.sqrt(sum((p0[i] + t * dv[i]) ** 2 for i in range(3)))
    else:
        aim_error_deg = None
        closest_seg_ly = start_ly

    final_pose = CameraPose(
        abs_pos=final_state.abs_pos,
        orientation=quat_normalize(final_state.orientation),
        velocity_ly_s=final_state.velocity_ly_s,
        fov_deg=spawn.fov_deg,
    )
    ep_photo = check_earth_photo_goal(final_pose)

    return {
        "ok": True,
        "steps": steps,
        "declared_found": declared_found,
        "early_stop_reason": early_stop_reason,
        "earth_view_au_threshold": earth_view_au,
        "start_dist_ly": round(start_ly, 6),
        "final_dist_ly": round(end_ly, 6),
        "final_dist_au": round(end_au, 3),
        "final_dist_earth_au": round(end_earth_au, 5),
        "displacement_ly": round(moved_ly, 6),
        "closest_segment_ly": round(closest_seg_ly, 6),
        "aim_error_deg": aim_error_deg,
        "progress_pct": round(progress_pct, 2),
        "final_pos_ly": [round(v, 6) for v in p1],
        "final_orientation_wxyz": [round(v, 8) for v in final_state.orientation],
        "final_ref_body": final_state.ref_body,
        "earth_photo": ep_photo,
        "tiers": {
            "within_0_5_ly": end_ly <= 0.5,
            "solar_system_0_01_ly": end_ly <= 0.01,
            "inner_solar_system_2_au": end_au <= 2.0,
            "earth_viewing_distance": end_earth_au <= earth_view_au,
            "earth_photo_10pct_fov": ep_photo["reached"] or early_stop_reason == "earth_photo_10pct_fov",
        },
    }
