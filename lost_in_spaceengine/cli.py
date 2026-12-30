#!/usr/bin/env python3
"""CLI entrypoint for Lost in SpaceEngine."""

from __future__ import annotations

import argparse
import datetime
import json
import pathlib
import statistics
import sys
import time

import numpy as np
from PIL import Image

from .agents import BaseAgent, OpenAIVisionAgent, RandomBaselineAgent, ScriptedSmokeAgent
from .coords import DIFFICULTY_PRESETS, SpawnSpec, sample_spawn, score_episode
from .env import REPO_ROOT, SpaceEngineEnv
from .replay import write_batch_replay, write_episode_replay


def frame_diff_stats(p1: pathlib.Path, p2: pathlib.Path) -> dict:
    a = np.asarray(Image.open(p1), dtype=np.int16)
    b = np.asarray(Image.open(p2), dtype=np.int16)
    diff = np.abs(a - b)
    return {
        "mean_abs_diff": round(float(diff.mean()), 4),
        "pct_changed": round(float((diff.max(axis=-1) > 5).mean() * 100.0), 3),
        "prev_mean": round(float(a.mean()), 3),
        "curr_mean": round(float(b.mean()), 3),
    }


def _resolve_difficulty(args: argparse.Namespace) -> tuple[float, float, float, str]:
    preset = DIFFICULTY_PRESETS[args.difficulty]
    min_ly = args.min_ly if args.min_ly is not None else preset["min_ly"]
    max_ly = args.max_ly if args.max_ly is not None else preset["max_ly"]
    init_speed = getattr(args, "init_speed", None)
    if init_speed is None:
        init_speed = preset["init_speed"]
    return min_ly, max_ly, init_speed, args.difficulty


def run_single_episode(
    env: SpaceEngineEnv,
    agent: BaseAgent,
    spawn: SpawnSpec,
    run_dir: pathlib.Path,
    max_steps: int,
    min_ly: float,
    max_ly: float,
    model_name: str = "",
) -> dict:
    run_dir.mkdir(parents=True, exist_ok=True)
    frames_dir = run_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    actions_jsonl = run_dir / "actions.jsonl"
    if actions_jsonl.exists():
        actions_jsonl.unlink()

    print(
        f"[episode seed={spawn.seed} ({spawn.difficulty})] Booting 1080p SpaceEngine at {spawn.dist_sol_ly:.4f} ly from Sol...",
        flush=True,
    )
    boot_s = env.start(spawn)
    print(f"[episode seed={spawn.seed}] Ready in {boot_s:.1f}s.", flush=True)

    history: list[dict] = []
    declared_found = False
    prev_frame: pathlib.Path | None = None

    try:
        for step in range(max_steps):
            frame_path = frames_dir / f"step_{step:03d}.png"
            env.capture_frame(frame_path)
            diff = frame_diff_stats(prev_frame, frame_path) if prev_frame else None
            prev_frame = frame_path

            cur_speed = env.current_speed_ly_s
            cur_fov = env.current_fov_deg
            meta = {
                "step": step,
                "max_steps": max_steps,
                "speed_ly_s": cur_speed,
                "fov_deg": cur_fov,
                "min_ly": min_ly,
                "max_ly": max_ly,
            }
            t_act = time.time()
            try:
                action = agent.act(frame_path, step, meta, history)
            except Exception as exc:
                agent_s = time.time() - t_act
                err_meta = getattr(exc, "meta", {}) or {}
                record = {
                    "step": step,
                    "frame": frame_path.name,
                    "frame_diff_from_prev": diff,
                    "agent_latency_s": round(agent_s, 3),
                    "speed_ly_s": cur_speed,
                    "fov_deg": cur_fov,
                    "error": f"agent_error: {exc}",
                    "finish_reason": err_meta.get("finish_reason"),
                    "usage": err_meta.get("usage"),
                    "reasoning_text": err_meta.get("reasoning_text", ""),
                    "raw_response": err_meta.get("raw_response"),
                }
                history.append(record)
                with open(actions_jsonl, "a") as jf:
                    jf.write(json.dumps(record) + "\n")
                print(f"  step {step:02d}: agent error ({agent_s:.1f}s): {exc}", flush=True)
                continue
            agent_s = time.time() - t_act

            try:
                exec_res = env.execute_action(action)
            except Exception as exc:
                exec_res = {"action": action.get("action"), "status": "error", "error": str(exc)}

            record = {
                "step": step,
                "frame": frame_path.name,
                "frame_diff_from_prev": diff,
                "agent_latency_s": round(agent_s, 3),
                "speed_ly_s": cur_speed,
                "fov_deg": cur_fov,
                "action": {k: v for k, v in action.items() if not k.startswith("_")},
                "exec_result": exec_res,
                "finish_reason": action.get("_finish_reason"),
                "raw_response": action.get("_raw_response"),
                "reasoning_text": action.get("_reasoning_text", ""),
            }
            if "_usage" in action:
                record["usage"] = action["_usage"]
            if "_reasoning_chars" in action:
                record["reasoning_chars"] = action["_reasoning_chars"]
            history.append(record)
            with open(actions_jsonl, "a") as jf:
                jf.write(json.dumps(record) + "\n")

            thought = str(record["action"].get("thought") or record["action"].get("reasoning") or "")[:90]
            print(
                f"  step {step:02d}: {record['action'].get('action')} "
                f"({exec_res.get('status')}, {agent_s:.1f}s) | diff={diff['pct_changed'] if diff else '-'}% | {thought}",
                flush=True,
            )
            if exec_res.get("terminal"):
                declared_found = True
                break

        final_frame = frames_dir / f"step_{len(history):03d}_final.png"
        env.capture_frame(final_frame)
    finally:
        final_state = env.stop_and_read_state()

    score = score_episode(spawn, final_state, steps=len(history), declared_found=declared_found)
    total_cost = sum(float((r.get("usage") or {}).get("estimated_cost", 0.0) or 0.0) for r in history)
    valid_steps = sum(1 for r in history if "action" in r and not (r.get("error") and not r.get("action")))
    total_latency = sum(float(r.get("agent_latency_s", 0.0) or 0.0) for r in history)
    summary = {
        "timestamp": datetime.datetime.now().isoformat(),
        "model": model_name,
        "boot_seconds": round(boot_s, 2),
        "spawn": spawn.to_dict(),
        "score": score,
        "estimated_cost_usd": round(total_cost, 6),
        "valid_steps": valid_steps,
        "total_steps": len(history),
        "total_agent_latency_s": round(total_latency, 2),
        "frames_dir": str(frames_dir),
        "actions_count": len(history),
    }
    (run_dir / "episode.json").write_text(json.dumps(summary, indent=2))
    replay_path = write_episode_replay(run_dir, model=model_name)
    summary["replay_html"] = str(replay_path)
    (run_dir / "episode.json").write_text(json.dumps(summary, indent=2))
    return summary


def cmd_smoke(args: argparse.Namespace) -> int:
    min_ly, max_ly, init_speed, diff_name = _resolve_difficulty(args)
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir = pathlib.Path(args.output_dir).resolve() / f"smoke_{ts}_seed{args.seed}"
    spawn = sample_spawn(
        seed=args.seed, min_ly=min_ly, max_ly=max_ly, velocity_ly_s=init_speed, fov_deg=45.0, difficulty=diff_name
    )
    env = SpaceEngineEnv(display=args.display, vram_mb=args.vram_mb)
    agent = ScriptedSmokeAgent()
    summary = run_single_episode(
        env, agent, spawn, run_dir, max_steps=6, min_ly=min_ly, max_ly=max_ly, model_name="scripted-smoke"
    )
    print(json.dumps(summary, indent=2))
    return 0 if summary["score"].get("ok") else 1


def cmd_run(args: argparse.Namespace) -> int:
    min_ly, max_ly, init_speed, diff_name = _resolve_difficulty(args)
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    batch_dir = (
        pathlib.Path(args.batch_dir).resolve()
        if args.batch_dir
        else (pathlib.Path(args.output_dir).resolve() / f"run_{ts}_{args.agent}")
    )
    batch_dir.mkdir(parents=True, exist_ok=True)

    if args.agent == "scripted":
        agent: BaseAgent = ScriptedSmokeAgent()
    elif args.agent == "random":
        agent = RandomBaselineAgent(seed=args.seed)
    elif args.agent == "openai":
        if not args.model:
            print("ERROR: --model is required when --agent=openai", file=sys.stderr)
            return 2
        agent = OpenAIVisionAgent(
            model=args.model,
            base_url=args.base_url,
            api_key_env=args.api_key_env,
            temperature=args.temperature,
            max_tokens=args.max_tokens,
            reasoning_effort=args.reasoning_effort,
            image_detail=args.image_detail,
        )
    else:
        print(f"ERROR: unknown agent {args.agent}", file=sys.stderr)
        return 2

    env = SpaceEngineEnv(display=args.display, vram_mb=args.vram_mb)
    results = []
    start_ep = args.start_episode
    end_ep = min(args.episodes, args.end_episode) if args.end_episode is not None else args.episodes
    model_label = args.model or args.agent

    for ep in range(args.episodes):
        ep_seed = args.seed + ep
        ep_dir = batch_dir / f"ep_{ep:02d}_seed{ep_seed}"
        ep_json = ep_dir / "episode.json"
        if ep < start_ep or ep >= end_ep:
            if ep_json.exists():
                results.append(json.loads(ep_json.read_text()))
            continue
        if ep_json.exists() and not args.overwrite:
            print(f"[episode {ep:02d} seed={ep_seed}] Already complete, loading cached episode.json", flush=True)
            results.append(json.loads(ep_json.read_text()))
            continue
        spawn = sample_spawn(
            seed=ep_seed,
            min_ly=min_ly,
            max_ly=max_ly,
            velocity_ly_s=init_speed,
            fov_deg=args.init_fov,
            difficulty=diff_name,
        )
        summary = run_single_episode(
            env,
            agent,
            spawn,
            ep_dir,
            max_steps=args.max_steps,
            min_ly=min_ly,
            max_ly=max_ly,
            model_name=model_label,
        )
        results.append(summary)
        write_batch_replay(batch_dir, model=model_label)

    n = max(1, len(results))
    batch_replay = write_batch_replay(batch_dir, model=model_label)
    progs = [r["score"].get("progress_pct", 0.0) for r in results]
    aims = [r["score"]["aim_error_deg"] for r in results if r["score"].get("aim_error_deg") is not None]
    aggregate = {
        "batch_dir": str(batch_dir),
        "replay_html": str(batch_replay),
        "agent": args.agent,
        "model": model_label,
        "difficulty": diff_name,
        "shell_ly": [min_ly, max_ly],
        "max_steps": args.max_steps,
        "reasoning_effort": getattr(args, "reasoning_effort", None),
        "episodes": len(results),
        "mean_start_dist_ly": round(sum(r["score"].get("start_dist_ly", 0.0) for r in results) / n, 4),
        "mean_final_dist_ly": round(sum(r["score"].get("final_dist_ly", 0.0) for r in results) / n, 4),
        "mean_displacement_ly": round(sum(r["score"].get("displacement_ly", 0.0) for r in results) / n, 4),
        "mean_progress_pct": round(statistics.mean(progs), 2) if progs else 0.0,
        "median_progress_pct": round(statistics.median(progs), 2) if progs else 0.0,
        "mean_aim_error_deg": round(statistics.mean(aims), 2) if aims else None,
        "total_cost_usd": round(sum(r.get("estimated_cost_usd", 0.0) for r in results), 6),
        "tier_counts": {
            "within_0_5_ly": sum(1 for r in results if r["score"].get("tiers", {}).get("within_0_5_ly")),
            "solar_system_0_01_ly": sum(1 for r in results if r["score"].get("tiers", {}).get("solar_system_0_01_ly")),
            "inner_solar_system_2_au": sum(1 for r in results if r["score"].get("tiers", {}).get("inner_solar_system_2_au")),
        },
        "results": results,
    }
    (batch_dir / "summary.json").write_text(json.dumps(aggregate, indent=2))
    print(json.dumps(aggregate, indent=2))
    return 0


def cmd_panorama(args: argparse.Namespace) -> int:
    min_ly, max_ly, init_speed, diff_name = _resolve_difficulty(args)
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir = pathlib.Path(args.output_dir).resolve() / f"panorama_{ts}_seed{args.seed}"
    out_dir.mkdir(parents=True, exist_ok=True)
    spawn = sample_spawn(
        seed=args.seed, min_ly=min_ly, max_ly=max_ly, velocity_ly_s=init_speed, fov_deg=args.fov, difficulty=diff_name
    )
    env = SpaceEngineEnv(display=args.display, vram_mb=args.vram_mb)
    try:
        boot_s = env.start(spawn)
        print(f"Loaded in {boot_s:.1f}s at {spawn.dist_sol_ly:.4f} ly from Sol", flush=True)
        views = [
            ("00_front.png", None),
            ("01_right90.png", {"action": "look", "yaw_deg": 90.0}),
            ("02_back180.png", {"action": "look", "yaw_deg": 90.0}),
            ("03_left270.png", {"action": "look", "yaw_deg": 90.0}),
            ("04_up.png", {"action": "look", "yaw_deg": 90.0, "pitch_deg": 75.0}),
            ("05_down.png", {"action": "look", "pitch_deg": -150.0}),
        ]
        for fname, act in views:
            if act:
                env.execute_action(act)
            p = env.capture_frame(out_dir / fname)
            print(f"Captured {p}", flush=True)
    finally:
        env.stop(graceful=True)
    (out_dir / "spawn.json").write_text(json.dumps(spawn.to_dict(), indent=2))
    return 0


def cmd_replay(args: argparse.Namespace) -> int:
    target = pathlib.Path(args.path).resolve()
    out = write_batch_replay(target, model=args.model)
    print(f"Wrote replay viewer: {out}")
    if args.serve:
        import functools
        import http.server

        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(target))
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", args.serve), handler)
        print(f"Serving replay at http://127.0.0.1:{args.serve}/replay.html (Ctrl+C to stop)")
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description="Lost in SpaceEngine: 1920x1080 VLM celestial navigation benchmark")
    p.add_argument("--display", default=":99", help="Isolated Xvfb display number (default: :99)")
    p.add_argument("--vram-mb", type=int, default=2800, help="SpaceEngine VRAM cap in MB (default: 2800)")
    p.add_argument("--output-dir", default=str(REPO_ROOT / "runs"), help="Root directory for run outputs")
    sub = p.add_subparsers(dest="cmd", required=True)

    ps = sub.add_parser("smoke", help="Run a deterministic 5-step end-to-end verification")
    ps.add_argument("--seed", type=int, default=42)
    ps.add_argument("--difficulty", choices=list(DIFFICULTY_PRESETS), default="medium")
    ps.add_argument("--min-ly", type=float, default=None)
    ps.add_argument("--max-ly", type=float, default=None)
    ps.set_defaults(func=cmd_smoke)

    pr = sub.add_parser("run", help="Run benchmark episodes with an agent")
    pr.add_argument("--agent", choices=["openai", "scripted", "random"], default="openai")
    pr.add_argument("--model", default="", help="Vision model ID (for --agent openai)")
    pr.add_argument("--base-url", default="https://api.openai.com/v1", help="OpenAI-compatible base URL")
    pr.add_argument("--api-key-env", default="OPENAI_API_KEY", help="Env var holding API key")
    pr.add_argument("--temperature", type=float, default=0.2)
    pr.add_argument("--max-tokens", type=int, default=16384)
    pr.add_argument("--reasoning-effort", choices=["low", "medium", "high", "max", "none"], default="high")
    pr.add_argument("--image-detail", choices=["high", "low", "auto"], default="high")
    pr.add_argument("--episodes", type=int, default=5)
    pr.add_argument("--batch-dir", default="", help="Optional fixed output directory for resumable runs")
    pr.add_argument("--start-episode", type=int, default=0)
    pr.add_argument("--end-episode", type=int, default=None)
    pr.add_argument("--overwrite", action="store_true")
    pr.add_argument("--max-steps", type=int, default=15)
    pr.add_argument("--seed", type=int, default=100)
    pr.add_argument("--difficulty", choices=list(DIFFICULTY_PRESETS), default="medium")
    pr.add_argument("--min-ly", type=float, default=None)
    pr.add_argument("--max-ly", type=float, default=None)
    pr.add_argument("--init-speed", type=float, default=None)
    pr.add_argument("--init-fov", type=float, default=45.0)
    pr.set_defaults(func=cmd_run)

    pp = sub.add_parser("panorama", help="Capture 6 directional 1080p frames from a seeded spawn point")
    pp.add_argument("--seed", type=int, default=42)
    pp.add_argument("--difficulty", choices=list(DIFFICULTY_PRESETS), default="medium")
    pp.add_argument("--min-ly", type=float, default=None)
    pp.add_argument("--max-ly", type=float, default=None)
    pp.add_argument("--fov", type=float, default=75.0)
    pp.set_defaults(func=cmd_panorama)

    pre = sub.add_parser("replay", help="Generate (and optionally serve) an interactive HTML replay viewer")
    pre.add_argument("path", help="Episode or batch run directory")
    pre.add_argument("--model", default="", help="Optional model label override")
    pre.add_argument("--serve", type=int, default=0, help="Serve locally on this port (e.g. 8765)")
    pre.set_defaults(func=cmd_replay)

    args = p.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
