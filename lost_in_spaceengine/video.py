"""Smooth 30 FPS 1080p MP4 replay video renderer for Lost in SpaceEngine episodes."""

from __future__ import annotations

import json
import math
import pathlib
import subprocess
import time
from typing import Any, Optional

from .coords import (
    DEFAULT_EPOCH,
    DIFFICULTY_PRESETS,
    CameraPose,
    SpawnSpec,
    apply_pose_action,
    dist_earth_au,
    dist_sol_ly,
    fmt_hex,
    ly_to_pc,
    quat_normalize,
    sample_spawn,
)
from .env import SpaceEngineEnv


def quat_slerp(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
    t: float,
) -> tuple[float, float, float, float]:
    """Shortest-arc spherical linear interpolation between unit quaternions."""
    aw, ax, ay, az = quat_normalize(a)
    bw, bx, by, bz = quat_normalize(b)
    dot = aw * bw + ax * bx + ay * by + az * bz
    if dot < 0.0:
        bw, bx, by, bz = -bw, -bx, -by, -bz
        dot = -dot
    if dot > 0.9995:
        return quat_normalize((aw + t * (bw - aw), ax + t * (bx - ax), ay + t * (by - ay), az + t * (bz - az)))
    theta0 = math.acos(max(-1.0, min(1.0, dot)))
    sin0 = math.sin(theta0)
    s0 = math.sin((1.0 - t) * theta0) / sin0
    s1 = math.sin(t * theta0) / sin0
    return quat_normalize((s0 * aw + s1 * bw, s0 * ax + s1 * bx, s0 * ay + s1 * by, s0 * az + s1 * bz))


def _ease_in_out(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def _lerp_pos(a: tuple[int, int, int], b: tuple[int, int, int], u: float) -> tuple[int, int, int]:
    return (
        int(round(a[0] + (b[0] - a[0]) * u)),
        int(round(a[1] + (b[1] - a[1]) * u)),
        int(round(a[2] + (b[2] - a[2]) * u)),
    )


def _log_lerp_fov(a: float, b: float, u: float) -> float:
    if a <= 0 or b <= 0 or abs(a - b) < 1e-6:
        return b
    return a * ((b / a) ** u)


def extract_pose_segments(ep_dir: pathlib.Path) -> tuple[SpawnSpec, list[dict[str, Any]]]:
    """Reconstruct exact sub-action (start_pose -> end_pose) segments from episode.json + actions.jsonl."""
    ep_data = json.loads((ep_dir / "episode.json").read_text(encoding="utf-8"))
    sd = ep_data["spawn"]
    diff = str(sd.get("difficulty", "medium"))
    if diff in DIFFICULTY_PRESETS:
        preset = DIFFICULTY_PRESETS[diff]
        spawn = sample_spawn(
            seed=int(sd["seed"]),
            min_ly=preset["min_ly"],
            max_ly=preset["max_ly"],
            velocity_ly_s=float(sd["velocity_ly_s"]),
            fov_deg=float(sd["fov_deg"]),
            difficulty=diff,
        )
    else:
        abs_pos = tuple(int(str(x), 16) for x in sd["abs_pos_hex"]) if "abs_pos_hex" in sd else tuple(int(x) for x in sd["abs_pos"])
        orient = tuple(float(x) for x in (sd.get("orientation_wxyz") or sd.get("orientation")))
        spawn = SpawnSpec(
            seed=int(sd["seed"]),
            abs_pos=abs_pos,  # type: ignore[arg-type]
            orientation=orient,  # type: ignore[arg-type]
            velocity_ly_s=float(sd["velocity_ly_s"]),
            fov_deg=float(sd["fov_deg"]),
            dist_sol_ly=float(sd["dist_sol_ly"]),
            difficulty=diff,
        )

    actions_path = ep_dir / "actions.jsonl"
    history = [json.loads(l) for l in actions_path.read_text(encoding="utf-8").splitlines() if l.strip()]

    pose = CameraPose.from_spawn(spawn)
    segments: list[dict[str, Any]] = []
    for rec in history:
        act = rec.get("action")
        if not isinstance(act, dict):
            continue
        step_idx = int(rec.get("step", 0))
        thought = str(act.get("thought") or act.get("reasoning") or "")
        sub_list = act["actions"][:4] if isinstance(act.get("actions"), list) else [act]
        for sub in sub_list:
            if not isinstance(sub, dict):
                continue
            start_pose = pose
            try:
                next_pose, exec_res, changed = apply_pose_action(pose, sub)
            except Exception:
                continue
            pose = next_pose
            if not changed:
                continue
            kind = str(exec_res.get("action") or sub.get("action") or "")
            # Weight fly segments slightly longer than quick look/fov adjustments
            weight = 1.35 if kind == "fly" else (0.75 if kind == "set_fov" else 1.0)
            segments.append(
                {
                    "step": step_idx,
                    "kind": kind,
                    "weight": weight,
                    "thought": thought,
                    "start_pose": start_pose,
                    "end_pose": next_pose,
                }
            )
    return spawn, segments


def build_interpolated_frames(
    spawn: SpawnSpec,
    segments: list[dict[str, Any]],
    fps: int = 30,
    duration_s: float = 16.0,
    lead_hold_s: float = 0.6,
    end_hold_s: float = 2.2,
) -> list[dict[str, Any]]:
    """Sample smooth eased poses along all segments at `fps`."""
    frames: list[dict[str, Any]] = []
    start_pose = CameraPose.from_spawn(spawn)

    n_lead = max(1, int(round(lead_hold_s * fps)))
    for _ in range(n_lead):
        frames.append({"pose": start_pose, "step": 0, "kind": "spawn", "thought": ""})

    active_s = max(2.0, duration_s - lead_hold_s - end_hold_s)
    total_w = sum(seg["weight"] for seg in segments) or 1.0

    for seg in segments:
        seg_frames = max(3, int(round((seg["weight"] / total_w) * active_s * fps)))
        p0: CameraPose = seg["start_pose"]
        p1: CameraPose = seg["end_pose"]
        for i in range(1, seg_frames + 1):
            u = _ease_in_out(i / float(seg_frames))
            interp_pose = CameraPose(
                abs_pos=_lerp_pos(p0.abs_pos, p1.abs_pos, u),
                orientation=quat_slerp(p0.orientation, p1.orientation, u),
                velocity_ly_s=p1.velocity_ly_s,
                fov_deg=_log_lerp_fov(p0.fov_deg, p1.fov_deg, u),
            )
            frames.append(
                {
                    "pose": interp_pose,
                    "step": seg["step"] + 1,
                    "kind": seg["kind"],
                    "thought": seg["thought"],
                }
            )

    final_pose = segments[-1]["end_pose"] if segments else start_pose
    final_step = (segments[-1]["step"] + 1) if segments else 0
    n_end = max(1, int(round(end_hold_s * fps)))
    for _ in range(n_end):
        frames.append({"pose": final_pose, "step": final_step, "kind": "final", "thought": ""})
    return frames


def _build_realtime_script(frames: list[dict[str, Any]], step_wait_s: float = 0.04, pre_wait_s: float = 1.4) -> str:
    lines = [
        "StopMotion",
        "StopRotation",
        "StopTime",
        "Unselect",
        "HideAllDialogs",
        "HideAllToolbars",
    ]
    p0: CameraPose = frames[0]["pose"]
    px, py, pz = p0.abs_pos
    qw, qx, qy, qz = p0.orientation
    lines.append(
        f'GotoLocation {{ Body "Sun" Parent "Solar System" Date "{DEFAULT_EPOCH}" '
        f"Pos ({fmt_hex(px)} {fmt_hex(py)} {fmt_hex(pz)}) "
        f"Rot ({qw:.15g} {qx:.15g} {qy:.15g} {qz:.15g}) "
        f"Vel {ly_to_pc(p0.velocity_ly_s):.15g} BindMode 0 }}"
    )
    lines.append(f"FOV {p0.fov_deg:.5g}")
    lines.append(f"Wait {pre_wait_s:.3f}")

    for fr in frames:
        p: CameraPose = fr["pose"]
        px, py, pz = p.abs_pos
        qw, qx, qy, qz = p.orientation
        lines.append(
            f'GotoLocation {{ Body "Sun" Parent "Solar System" Date "{DEFAULT_EPOCH}" '
            f"Pos ({fmt_hex(px)} {fmt_hex(py)} {fmt_hex(pz)}) "
            f"Rot ({qw:.15g} {qx:.15g} {qy:.15g} {qz:.15g}) "
            f"Vel {ly_to_pc(p.velocity_ly_s):.15g} BindMode 0 }}"
        )
        lines.append(f"FOV {p.fov_deg:.5g}")
        lines.append(f"Wait {step_wait_s:.4f}")
    return "\n".join(lines) + "\n"


def render_episode_video(
    ep_dir: pathlib.Path,
    output_mp4: Optional[pathlib.Path] = None,
    fps: int = 30,
    duration_s: float = 16.0,
    display: str = ":99",
    vram_mb: int = 2800,
) -> pathlib.Path:
    """Boot SpaceEngine once and record a smooth 1080p MP4 flythrough of an episode."""
    ep_dir = ep_dir.resolve()
    out_path = (output_mp4 or (ep_dir / "replay.mp4")).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    spawn, segments = extract_pose_segments(ep_dir)
    if not segments:
        raise RuntimeError(f"No camera-moving actions found in {ep_dir}")

    # SpaceEngine processes each GotoLocation + Wait(0.04) in ~0.068s real time (~15 keyframes/s)
    script_rate = 15
    step_wait_s = 0.04
    frames = build_interpolated_frames(
        spawn,
        segments,
        fps=script_rate,
        duration_s=duration_s,
        lead_hold_s=0.4,
        end_hold_s=2.0,
    )
    est_real_s = len(frames) * 0.072 + 1.5
    pre_wait_s = 1.4
    script_body = _build_realtime_script(frames, step_wait_s=step_wait_s, pre_wait_s=pre_wait_s)

    env = SpaceEngineEnv(display=display, vram_mb=vram_mb)
    print(
        f"[video] Booting SpaceEngine for {ep_dir.name} ({len(segments)} segments -> {len(frames)} keyframes, recording {est_real_s:.1f}s @ {fps}fps)...",
        flush=True,
    )
    boot_s = env.start(spawn)
    print(f"[video] SpaceEngine ready in {boot_s:.1f}s. Starting real-time 1080p capture...", flush=True)

    try:
        script_path = env.profile_dir / "addons/scripts/v.se"
        script_path.parent.mkdir(parents=True, exist_ok=True)
        script_path.write_text(script_body, encoding="utf-8")

        env.x11.run_console_script_via_f12("v.se")
        time.sleep(max(0.3, pre_wait_s - 0.35))

        cmd = [
            "ffmpeg",
            "-y",
            "-loglevel",
            "warning",
            "-f",
            "x11grab",
            "-framerate",
            str(fps),
            "-video_size",
            "1920x1080",
            "-i",
            display,
            "-t",
            f"{est_real_s:.1f}",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(out_path),
        ]
        subprocess.run(cmd, check=True)
    finally:
        env.stop(graceful=True)

    size_mb = out_path.stat().st_size / (1024 * 1024)
    print(f"[video] Saved {out_path} ({size_mb:.2f} MB)", flush=True)
    return out_path
