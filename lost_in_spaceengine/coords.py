"""Exact SpaceEngine 128-bit fixed-point coordinate math, difficulty presets, spawn sampling, and scoring."""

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

DIFFICULTY_PRESETS: dict[str, dict[str, float]] = {
    "easy": {"min_ly": 0.5, "max_ly": 2.0, "init_speed": 0.25},
    "medium": {"min_ly": 3.0, "max_ly": 8.0, "init_speed": 0.5},
    "hard": {"min_ly": 10.0, "max_ly": 25.0, "init_speed": 1.5},
}


@dataclasses.dataclass(frozen=True)
class SpawnSpec:
    seed: int
    abs_pos: tuple[int, int, int]
    orientation: tuple[float, float, float, float]  # (x, y, z, w)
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
            "orientation_xyzw": [round(v, 8) for v in self.orientation],
            "velocity_ly_s": self.velocity_ly_s,
            "fov_deg": self.fov_deg,
            "dist_sol_ly": round(self.dist_sol_ly, 6),
        }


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


def dist_between_ly(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    ax, ay, az = pos_to_ly(a)
    bx, by, bz = pos_to_ly(b)
    return math.sqrt((ax - bx) ** 2 + (ay - by) ** 2 + (az - bz) ** 2)


def ly_to_pc(ly: float) -> float:
    return ly / LY_PER_PC


def random_unit_quaternion(rng: random.Random) -> tuple[float, float, float, float]:
    """Uniform random unit quaternion (x, y, z, w) on SO(3) via Shoemake's method."""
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
    qx, qy, qz, qw = spawn.orientation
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
        f"\tOrientation ({qx:.15e}, {qy:.15e}, {qz:.15e}, {qw:.15e})\n"
        f"\tVelocity    {vel_pc:.15e}\n"
        "\tTimeScale   0\n"
        f"\tTime        {DEFAULT_TIME_HEX}\n"
        f'\tDate        "{DEFAULT_EPOCH}"\n'
        "}\n"
    )


def build_teleport_script(spawn: SpawnSpec) -> str:
    px, py, pz = spawn.abs_pos
    qx, qy, qz, qw = spawn.orientation
    vel_pc = ly_to_pc(spawn.velocity_ly_s)
    return (
        "GotoLocation\n"
        "{\n"
        '\tBody "Sun"\n'
        '\tParent "Solar System"\n'
        f'\tDate "{DEFAULT_EPOCH}"\n'
        f"\tPos ({fmt_hex(px)} {fmt_hex(py)} {fmt_hex(pz)})\n"
        f"\tRot ({qx:.15g} {qy:.15g} {qz:.15g} {qw:.15g})\n"
        f"\tVel {vel_pc:.15g}\n"
        "\tBindMode 0\n"
        "}\n"
        f"FOV {spawn.fov_deg:.4g}\n"
        "StopMotion\n"
        "StopRotation\n"
        "StopTime\n"
        "Unselect\n"
        "HideAllDialogs\n"
        "HideAllToolbars\n"
    )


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
) -> dict:
    if final_state is None:
        return {
            "ok": False,
            "error": "Missing final save-user.cfg state",
            "steps": steps,
            "declared_found": declared_found,
        }
    start_ly = spawn.dist_sol_ly
    end_ly = final_state.dist_sol_ly
    end_au = final_state.dist_sol_au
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

    return {
        "ok": True,
        "steps": steps,
        "declared_found": declared_found,
        "start_dist_ly": round(start_ly, 6),
        "final_dist_ly": round(end_ly, 6),
        "final_dist_au": round(end_au, 3),
        "displacement_ly": round(moved_ly, 6),
        "closest_segment_ly": round(closest_seg_ly, 6),
        "aim_error_deg": aim_error_deg,
        "progress_pct": round(progress_pct, 2),
        "final_pos_ly": [round(v, 6) for v in p1],
        "final_orientation_xyzw": [round(v, 8) for v in final_state.orientation],
        "final_ref_body": final_state.ref_body,
        "tiers": {
            "within_0_5_ly": end_ly <= 0.5,
            "solar_system_0_01_ly": end_ly <= 0.01,
            "inner_solar_system_2_au": end_au <= 2.0,
        },
    }
