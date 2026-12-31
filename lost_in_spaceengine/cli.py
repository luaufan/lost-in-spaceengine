#!/usr/bin/env python3
"""CLI entrypoint for Lost in SpaceEngine (async single-GPU multiplexer + 50-step Earth early-stop)."""

from __future__ import annotations

import argparse
import asyncio
import datetime
import json
import os
import pathlib
import shutil
import signal
import statistics
import sys
import time
from typing import Any, Optional

import numpy as np
from PIL import Image

from .agents import BaseAgent, InfraError, OpenAIVisionAgent, RandomBaselineAgent, ScriptedSmokeAgent
from .coords import (
    DIFFICULTY_PRESETS,
    EARTH_VIEW_AU_DEFAULT,
    GOAL_TIERS,
    CameraPose,
    SpawnSpec,
    apply_pose_action,
    check_earth_photo_goal,
    dist_earth_au,
    dist_sol_au,
    dist_sol_ly,
    sample_spawn,
    score_episode,
)
from .env import REPO_ROOT, SpaceEngineEnv
from .replay import write_batch_replay, write_episode_replay
from .video import render_episode_video
from .watcher import serve_watch_foreground, start_watch_server_background
from .reporting import (
    LiveObserver,
    atomic_write_json,
    detect_anomalies,
    git_commit_sha,
    make_run_id,
    rescore_batch,
    summarize_history_metrics,
    utc_now_iso,
    write_report_md,
)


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


def _make_agent(args: argparse.Namespace, ep_seed: int) -> BaseAgent:
    if args.agent == "scripted":
        return ScriptedSmokeAgent()
    if args.agent == "random":
        return RandomBaselineAgent(seed=ep_seed)
    if args.agent == "openai":
        return OpenAIVisionAgent(
            model=args.model,
            base_url=args.base_url,
            api_key_env=args.api_key_env,
            temperature=args.temperature,
            max_tokens=args.max_tokens,
            reasoning_effort=args.reasoning_effort,
            image_detail=args.image_detail,
            image_format=getattr(args, "image_format", "jpeg"),
            jpeg_quality=getattr(args, "jpeg_quality", 92),
            cache_window=getattr(args, "cache_window", 15),
            timeout_s=getattr(args, "timeout_s", 75),
        )
    raise ValueError(f"Unknown agent: {args.agent}")


def run_single_episode_sync_xtest(
    env: SpaceEngineEnv,
    agent: BaseAgent,
    spawn: SpawnSpec,
    run_dir: pathlib.Path,
    max_steps: int,
    min_ly: float,
    max_ly: float,
    model_name: str = "",
    earth_view_au: float = EARTH_VIEW_AU_DEFAULT,
) -> dict:
    """Legacy sequential XTest key-holding mode (1 episode per SpaceEngine boot)."""
    run_dir.mkdir(parents=True, exist_ok=True)
    frames_dir = run_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    actions_jsonl = run_dir / "actions.jsonl"
    if actions_jsonl.exists():
        actions_jsonl.unlink()

    print(
        f"[episode seed={spawn.seed} ({spawn.difficulty}) sync-xtest] Booting 1080p SpaceEngine at {spawn.dist_sol_ly:.4f} ly from Sol...",
        flush=True,
    )
    boot_s = env.start(spawn)
    print(f"[episode seed={spawn.seed}] Ready in {boot_s:.1f}s.", flush=True)

    history: list[dict] = []
    declared_found = False
    prev_frame: Optional[pathlib.Path] = None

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
                "earth_view_au": earth_view_au,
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
                print(f"  [seed={spawn.seed}] step {step:02d}: agent error ({agent_s:.1f}s): {exc}", flush=True)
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
                f"  [seed={spawn.seed}] step {step:02d}: {record['action'].get('action')} "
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

    score = score_episode(
        spawn,
        final_state,
        steps=len(history),
        declared_found=declared_found,
        earth_view_au=earth_view_au,
    )
    total_cost = sum(float((r.get("usage") or {}).get("estimated_cost", 0.0) or 0.0) for r in history)
    valid_steps = sum(1 for r in history if "action" in r and not (r.get("error") and not r.get("action")))
    total_latency = sum(float(r.get("agent_latency_s", 0.0) or 0.0) for r in history)
    summary = {
        "timestamp": datetime.datetime.now().isoformat(),
        "model": model_name,
        "mode": "sync_xtest",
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


async def run_episode_multiplexed(
    env: SpaceEngineEnv,
    se_lock: asyncio.Lock,
    agent: BaseAgent,
    spawn: SpawnSpec,
    run_dir: pathlib.Path,
    max_steps: int,
    min_ly: float,
    max_ly: float,
    model_name: str,
    boot_s: float,
    earth_view_au: float = EARTH_VIEW_AU_DEFAULT,
    goal_tier: str = "earth_photo",
    on_episode_complete=None,
    trial_index: int = 0,
    observer: Optional[LiveObserver] = None,
    stop_event: Optional[asyncio.Event] = None,
    max_cost_usd: Optional[float] = None,
    stuck_threshold: int = 10,
    is_local_free: bool = False,
) -> dict:
    """Run one episode asynchronously on a shared SpaceEngine renderer via exact 128-bit GotoLocation multiplexing."""
    run_dir.mkdir(parents=True, exist_ok=True)
    frames_dir = run_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    actions_jsonl = run_dir / "actions.jsonl"
    if actions_jsonl.exists():
        actions_jsonl.unlink()

    pose = CameraPose.from_spawn(spawn)
    history: list[dict] = []
    declared_found = False
    early_stop_reason: Optional[str] = None
    episode_status = "completed"
    prev_frame: Optional[pathlib.Path] = None
    needs_render = True
    t_ep_start = time.time()
    started_at_utc = utc_now_iso()
    consecutive_stuck = 0
    last_stuck_sig: Optional[str] = None

    if observer is not None:
        observer.trial_started(trial_index=trial_index, seed=spawn.seed)

    print(
        f"[seed={spawn.seed} ({spawn.difficulty})] Started async episode at {spawn.dist_sol_ly:.4f} ly from Sol "
        f"(max_steps={max_steps}, earth_view_au={earth_view_au})",
        flush=True,
    )

    try:
        step = 0
        turns_used = 0
        while turns_used < max_steps:
            if stop_event is not None and stop_event.is_set():
                episode_status = "interrupted"
                early_stop_reason = "interrupted"
                break
            if max_cost_usd is not None and observer is not None and observer.cost_usd_so_far >= max_cost_usd:
                early_stop_reason = "budget_cap"
                break

            frame_path = frames_dir / f"step_{step:03d}.png"
            if needs_render or prev_frame is None:
                async with se_lock:
                    await asyncio.to_thread(env.render_pose, pose, frame_path)
            else:
                shutil.copy2(prev_frame, frame_path)

            diff = frame_diff_stats(prev_frame, frame_path) if prev_frame else None
            prev_frame = frame_path

            pre_sol_ly = dist_sol_ly(pose.abs_pos)
            pre_earth_au = dist_earth_au(pose.abs_pos)
            cur_speed = pose.velocity_ly_s
            cur_fov = pose.fov_deg
            meta = {
                "step": turns_used,
                "max_steps": max_steps,
                "speed_ly_s": cur_speed,
                "fov_deg": cur_fov,
                "min_ly": min_ly,
                "max_ly": max_ly,
                "earth_view_au": earth_view_au,
            }

            t_act = time.time()
            try:
                action = await agent.act_async(frame_path, turns_used, meta, history)
            except asyncio.CancelledError:
                episode_status = "interrupted"
                early_stop_reason = "interrupted"
                break
            except Exception as exc:
                agent_s = time.time() - t_act
                err_meta = getattr(exc, "meta", {}) or {}
                is_infra = isinstance(exc, InfraError)
                step_cost = float((err_meta.get("usage") or {}).get("estimated_cost") or 0.0)
                record = {
                    "step": step,
                    "turn": turns_used,
                    "timestamp_utc": utc_now_iso(),
                    "frame": frame_path.name,
                    "frame_diff_from_prev": diff,
                    "agent_latency_s": round(agent_s, 3),
                    "speed_ly_s": cur_speed,
                    "fov_deg": cur_fov,
                    "dist_sol_ly": round(pre_sol_ly, 6),
                    "dist_earth_au": round(pre_earth_au, 5),
                    "error": f"{'infra_error' if is_infra else 'agent_error'}: {exc}",
                    "error_kind": "infra_error" if is_infra else "model_error",
                    "api_retries": int(err_meta.get("api_retries") or 0),
                    "finish_reason": err_meta.get("finish_reason"),
                    "resolved_model": err_meta.get("resolved_model"),
                    "usage": err_meta.get("usage"),
                    "reasoning_text": err_meta.get("reasoning_text", ""),
                    "reasoning_source": "api_reasoning_content" if err_meta.get("reasoning_text") else None,
                    "raw_response": err_meta.get("raw_response"),
                }
                history.append(record)
                with open(actions_jsonl, "a", encoding="utf-8") as jf:
                    jf.write(json.dumps(record) + "\n")
                    jf.flush()
                if observer is not None:
                    observer.step_recorded(
                        trial_index=trial_index,
                        seed=spawn.seed,
                        step_index=step,
                        action_name=None,
                        step_cost_usd=step_cost,
                        retries=record["api_retries"],
                        infra_error=is_infra,
                        dist_sol_ly=round(pre_sol_ly, 6),
                        dist_earth_au=round(pre_earth_au, 5),
                    )
                needs_render = False
                step += 1
                if not is_infra:
                    turns_used += 1
                sig = f"err:{record['error_kind']}"
                consecutive_stuck = consecutive_stuck + 1 if sig == last_stuck_sig else 1
                last_stuck_sig = sig
                print(
                    f"  [seed={spawn.seed}] step {step - 1:02d} (turn {turns_used}/{max_steps}): {record['error_kind']} ({agent_s:.1f}s): {exc}",
                    flush=True,
                )
                if is_infra and consecutive_stuck >= 5:
                    episode_status = "infra_error"
                    early_stop_reason = "infra_error"
                    break
                if stuck_threshold > 0 and consecutive_stuck >= stuck_threshold:
                    early_stop_reason = "stuck_loop"
                    break
                continue
            agent_s = time.time() - t_act
            step += 1
            turns_used += 1

            try:
                pose, exec_res, needs_render = apply_pose_action(pose, action)
            except Exception as exc:
                exec_res = {"action": action.get("action"), "status": "error", "error": str(exc)}
                needs_render = False

            post_sol_ly = dist_sol_ly(pose.abs_pos)
            post_sol_au = dist_sol_au(pose.abs_pos)
            post_earth_au = dist_earth_au(pose.abs_pos)
            earth_photo = check_earth_photo_goal(pose)
            reached_goal_reason: Optional[str] = None
            if goal_tier == "earth_photo" and earth_photo["reached"]:
                reached_goal_reason = "earth_photo_10pct_fov"
            elif goal_tier == "earth" and earth_view_au > 0 and post_earth_au <= earth_view_au:
                reached_goal_reason = "earth_viewing_distance"
            elif goal_tier == "inner_solar_system" and post_sol_au <= 2.0:
                reached_goal_reason = "inner_solar_system_2_au"
            elif goal_tier == "solar_system" and post_sol_ly <= 0.01:
                reached_goal_reason = "solar_system_0_01_ly"
            reached_earth = reached_goal_reason is not None

            clean_action = {k: v for k, v in action.items() if not k.startswith("_")}
            step_cost = float((action.get("_usage") or {}).get("estimated_cost") or 0.0)
            record = {
                "step": step,
                "timestamp_utc": utc_now_iso(),
                "frame": frame_path.name,
                "frame_diff_from_prev": diff,
                "agent_latency_s": round(agent_s, 3),
                "speed_ly_s": cur_speed,
                "fov_deg": cur_fov,
                "dist_sol_ly": round(post_sol_ly, 6),
                "dist_earth_au": round(post_earth_au, 5),
                "earth_photo": earth_photo,
                "action": clean_action,
                "exec_result": exec_res,
                "finish_reason": action.get("_finish_reason"),
                "resolved_model": action.get("_resolved_model"),
                "api_retries": int(action.get("_api_retries") or 0),
                "raw_response": action.get("_raw_response"),
                "reasoning_text": action.get("_reasoning_text", ""),
                "reasoning_source": action.get("_reasoning_source"),
            }
            if "_usage" in action:
                record["usage"] = action["_usage"]
            if "_reasoning_chars" in action:
                record["reasoning_chars"] = action["_reasoning_chars"]
            if reached_earth:
                record["early_stop"] = reached_goal_reason
            history.append(record)
            with open(actions_jsonl, "a", encoding="utf-8") as jf:
                jf.write(json.dumps(record) + "\n")
                jf.flush()
            if observer is not None:
                observer.step_recorded(
                    trial_index=trial_index,
                    seed=spawn.seed,
                    step_index=step,
                    action_name=str(clean_action.get("action") or ""),
                    step_cost_usd=step_cost,
                    retries=record["api_retries"],
                    infra_error=False,
                    dist_sol_ly=round(post_sol_ly, 6),
                    dist_earth_au=round(post_earth_au, 5),
                )

            if exec_res.get("status") != "ok":
                sig = f"fail:{clean_action.get('action')}:{exec_res.get('error')}"
                consecutive_stuck = consecutive_stuck + 1 if sig == last_stuck_sig else 1
                last_stuck_sig = sig
            else:
                consecutive_stuck = 0
                last_stuck_sig = None

            thought = str(clean_action.get("thought") or clean_action.get("reasoning") or "")[:75]
            print(
                f"  [seed={spawn.seed}] step {step:02d}/{max_steps}: {clean_action.get('action')} "
                f"({exec_res.get('status')}, {agent_s:.1f}s) | sol={post_sol_ly:.4f}ly earth={post_earth_au:.3f}AU | {thought}",
                flush=True,
            )

            if reached_earth:
                early_stop_reason = reached_goal_reason
                print(
                    f"  [seed={spawn.seed}] EARLY STOP ({reached_goal_reason}): "
                    f"sol={post_sol_au:.3f} AU, earth={post_earth_au:.5f} AU at step {step + 1}!",
                    flush=True,
                )
                break
            if exec_res.get("terminal"):
                declared_found = True
                break
            if stuck_threshold > 0 and consecutive_stuck >= stuck_threshold:
                early_stop_reason = "stuck_loop"
                print(
                    f"  [seed={spawn.seed}] EARLY STOP: stuck_loop ({consecutive_stuck} consecutive identical errors).",
                    flush=True,
                )
                break
    except asyncio.CancelledError:
        episode_status = "interrupted"
        early_stop_reason = "interrupted"
    except Exception as exc:
        episode_status = "infra_error"
        early_stop_reason = f"infra_error: {exc}"
        print(f"  [seed={spawn.seed}] INFRA ERROR: {exc}", flush=True)

    if episode_status == "completed":
        final_frame = frames_dir / f"step_{len(history):03d}_final.png"
        if needs_render or prev_frame is None:
            try:
                async with se_lock:
                    await asyncio.to_thread(env.render_pose, pose, final_frame)
            except Exception:
                if prev_frame is not None:
                    shutil.copy2(prev_frame, final_frame)
        else:
            shutil.copy2(prev_frame, final_frame)

    score = score_episode(
        spawn,
        pose.to_save_state(),
        steps=len(history),
        declared_found=declared_found,
        early_stop_reason=early_stop_reason,
        earth_view_au=earth_view_au,
    )
    metrics = summarize_history_metrics(history, is_local_free=is_local_free)
    total_latency = sum(float(r.get("agent_latency_s", 0.0) or 0.0) for r in history)
    summary = {
        "timestamp": datetime.datetime.now().isoformat(),
        "started_at_utc": started_at_utc,
        "ended_at_utc": utc_now_iso(),
        "status": episode_status,
        "is_rescored": False,
        "model": model_name,
        "mode": "async_multiplexed",
        "boot_seconds": round(boot_s, 2),
        "wall_seconds": round(time.time() - t_ep_start, 2),
        "spawn": spawn.to_dict(),
        "score": score,
        "metrics": metrics,
        "estimated_cost_usd": metrics["cost_usd"]["total"] if metrics["cost_usd"]["total"] is not None else 0.0,
        "cost_status": metrics["cost_usd"]["status"],
        "valid_steps": metrics["valid_steps"],
        "total_steps": metrics["total_steps"],
        "total_agent_latency_s": round(total_latency, 2),
        "frames_dir": str(frames_dir),
        "actions_count": len(history),
    }
    atomic_write_json(run_dir / "episode.json", summary)
    replay_path = write_episode_replay(run_dir, model=model_name)
    summary["replay_html"] = str(replay_path)
    atomic_write_json(run_dir / "episode.json", summary)
    if observer is not None:
        observer.trial_finished(
            trial_index=trial_index,
            seed=spawn.seed,
            status=episode_status,
            final_dist_ly=score.get("final_dist_ly"),
        )
    if on_episode_complete is not None:
        on_episode_complete()
    return summary


async def _run_batch_async(
    args: argparse.Namespace,
    batch_dir: pathlib.Path,
    min_ly: float,
    max_ly: float,
    init_speed: float,
    diff_name: str,
    model_label: str,
    observer: LiveObserver,
) -> tuple[list[dict], bool]:
    start_ep = args.start_episode
    end_ep = min(args.episodes, args.end_episode) if args.end_episode is not None else args.episodes

    cached_by_ep: dict[int, dict] = {}
    todo: list[tuple[int, int, pathlib.Path, SpawnSpec]] = []

    for ep in range(args.episodes):
        ep_seed = args.seed + ep
        ep_dir = batch_dir / f"ep_{ep:02d}_seed{ep_seed}"
        ep_json = ep_dir / "episode.json"
        if ep < start_ep or ep >= end_ep:
            if ep_json.exists():
                cached_by_ep[ep] = json.loads(ep_json.read_text())
            continue
        if ep_json.exists() and not args.overwrite:
            prev = json.loads(ep_json.read_text())
            prev_status = prev.get("status", "completed")
            if prev_status == "completed" or (not args.retry_failed and prev_status not in ("interrupted", "infra_error")):
                print(f"[episode {ep:02d} seed={ep_seed}] Already complete, loading cached episode.json", flush=True)
                cached_by_ep[ep] = prev
                observer.completed += 1
                observer.cost_usd_so_far += float(prev.get("estimated_cost_usd") or 0.0)
                continue
            print(f"[episode {ep:02d} seed={ep_seed}] Retrying previous status={prev_status}", flush=True)
        spawn = sample_spawn(
            seed=ep_seed,
            min_ly=min_ly,
            max_ly=max_ly,
            velocity_ly_s=init_speed,
            fov_deg=args.init_fov,
            difficulty=diff_name,
        )
        todo.append((ep, ep_seed, ep_dir, spawn))

    observer.write_status()
    if not todo:
        return [cached_by_ep[k] for k in sorted(cached_by_ep)], False

    env = SpaceEngineEnv(display=args.display, vram_mb=args.vram_mb)
    concurrency = max(1, min(args.concurrency, len(todo)))
    print(
        f"[async batch] Booting single 1080p SpaceEngine for {len(todo)} episodes "
        f"(concurrency={concurrency}, max_steps={args.max_steps}, earth_view_au={args.earth_view_au})...",
        flush=True,
    )
    boot_s = env.start(todo[0][3])
    print(f"[async batch] SpaceEngine ready in {boot_s:.1f}s. Launching {concurrency} concurrent workers.", flush=True)

    se_lock = asyncio.Lock()
    sem = asyncio.Semaphore(concurrency)
    results_by_ep = dict(cached_by_ep)
    stop_event = asyncio.Event()
    interrupted_flag = False
    is_local_free = args.agent in ("scripted", "random")

    loop = asyncio.get_running_loop()

    def _handle_sig() -> None:
        nonlocal interrupted_flag
        interrupted_flag = True
        stop_event.set()
        print("\n[async batch] Interrupt received; stopping new steps and flushing active episodes...", flush=True)

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _handle_sig)
        except NotImplementedError:
            pass

    def _refresh_batch_replay() -> None:
        write_batch_replay(batch_dir, model=model_label)

    async def _worker(ep: int, ep_seed: int, ep_dir: pathlib.Path, spawn: SpawnSpec) -> None:
        async with sem:
            if stop_event.is_set():
                return
            agent = _make_agent(args, ep_seed)
            summary = await run_episode_multiplexed(
                env=env,
                se_lock=se_lock,
                agent=agent,
                spawn=spawn,
                run_dir=ep_dir,
                max_steps=args.max_steps,
                min_ly=min_ly,
                max_ly=max_ly,
                model_name=model_label,
                boot_s=boot_s,
                earth_view_au=args.earth_view_au,
                goal_tier=getattr(args, "goal_tier", "earth_photo"),
                on_episode_complete=_refresh_batch_replay,
                trial_index=ep,
                observer=observer,
                stop_event=stop_event,
                max_cost_usd=args.max_cost_usd,
                stuck_threshold=args.stuck_threshold,
                is_local_free=is_local_free,
            )
            results_by_ep[ep] = summary

    try:
        await asyncio.gather(*(_worker(ep, ep_seed, ep_dir, spawn) for ep, ep_seed, ep_dir, spawn in todo))
    finally:
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.remove_signal_handler(sig)
            except NotImplementedError:
                pass
        env.stop(graceful=True)

    return [results_by_ep[k] for k in sorted(results_by_ep)], interrupted_flag


def cmd_smoke(args: argparse.Namespace) -> int:
    min_ly, max_ly, init_speed, diff_name = _resolve_difficulty(args)
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir = pathlib.Path(args.output_dir).resolve() / f"smoke_{ts}_seed{args.seed}"
    spawn = sample_spawn(
        seed=args.seed, min_ly=min_ly, max_ly=max_ly, velocity_ly_s=init_speed, fov_deg=45.0, difficulty=diff_name
    )
    env = SpaceEngineEnv(display=args.display, vram_mb=args.vram_mb)
    agent = ScriptedSmokeAgent()
    if args.sync_xtest:
        summary = run_single_episode_sync_xtest(
            env, agent, spawn, run_dir, max_steps=6, min_ly=min_ly, max_ly=max_ly, model_name="scripted-smoke"
        )
    else:
        async def _run() -> dict:
            boot_s = env.start(spawn)
            try:
                return await run_episode_multiplexed(
                    env=env,
                    se_lock=asyncio.Lock(),
                    agent=agent,
                    spawn=spawn,
                    run_dir=run_dir,
                    max_steps=6,
                    min_ly=min_ly,
                    max_ly=max_ly,
                    model_name="scripted-smoke",
                    boot_s=boot_s,
                )
            finally:
                env.stop(graceful=True)

        summary = asyncio.run(_run())
    print(json.dumps(summary, indent=2))
    return 0 if summary["score"].get("ok") else 1


def _aggregate_tokens_and_timing(results: list[dict], is_local_free: bool) -> tuple[dict, str, Optional[float], dict]:
    in_unc = cached = cache_w = out_vis = out_rea = tot = 0
    has_in = has_cached = has_cache_w = has_out = has_rea = False
    peak_ctx = 0
    lat_p50s: list[float] = []
    lat_p95s: list[float] = []
    cost_statuses: set[str] = set()
    total_cost = 0.0
    has_cost = False

    for r in results:
        m = r.get("metrics") or {}
        tok = m.get("tokens") or {}
        if tok.get("input_uncached") is not None:
            has_in = True
            in_unc += int(tok["input_uncached"])
        if tok.get("input_cached_read") is not None:
            has_cached = True
            cached += int(tok["input_cached_read"])
        if tok.get("input_cache_write") is not None:
            has_cache_w = True
            cache_w += int(tok["input_cache_write"])
        if tok.get("output_visible") is not None:
            has_out = True
            out_vis += int(tok["output_visible"])
        if tok.get("output_reasoning") is not None:
            has_rea = True
            out_rea += int(tok["output_reasoning"])
        if tok.get("total") is not None:
            tot += int(tok["total"])
        if tok.get("peak_context_tokens") is not None:
            peak_ctx = max(peak_ctx, int(tok["peak_context_tokens"]))

        tm = m.get("timing") or {}
        if tm.get("llm_latency_ms_p50") is not None:
            lat_p50s.append(float(tm["llm_latency_ms_p50"]))
        if tm.get("llm_latency_ms_p95") is not None:
            lat_p95s.append(float(tm["llm_latency_ms_p95"]))

        cu = m.get("cost_usd") or {}
        if cu.get("status"):
            cost_statuses.add(str(cu["status"]))
        if cu.get("total") is not None:
            has_cost = True
            total_cost += float(cu["total"])
        elif r.get("estimated_cost_usd") is not None and not is_local_free:
            total_cost += float(r["estimated_cost_usd"])

    if is_local_free:
        cost_status = "local_free"
        cost_out: Optional[float] = 0.0
    elif cost_statuses == {"exact"}:
        cost_status = "exact"
        cost_out = round(total_cost, 6)
    elif has_cost and total_cost > 0:
        cost_status = "estimated"
        cost_out = round(total_cost, 6)
    else:
        cost_status = "unknown"
        cost_out = None

    tokens = {
        "input_uncached": in_unc if has_in else None,
        "input_cached_read": cached if has_cached else None,
        "input_cache_write": cache_w if has_cache_w else None,
        "output_visible": out_vis if has_out else None,
        "output_reasoning": out_rea if has_rea else None,
        "total": tot if (has_in or has_out) else None,
        "peak_context_tokens": peak_ctx if has_in else None,
    }
    timing = {
        "llm_latency_ms_p50": round(statistics.median(lat_p50s), 1) if lat_p50s else None,
        "llm_latency_ms_p95": round(max(lat_p95s), 1) if lat_p95s else None,
        "ttft_ms_p50": None,
    }
    return tokens, cost_status, cost_out, timing


def _preflight_dry_run(args: argparse.Namespace, min_ly: float, max_ly: float, init_speed: float, diff_name: str) -> int:
    """Validate environment, API credentials, and seeded spawns with zero LLM calls and without booting SpaceEngine."""
    from .env import (
        discover_deps_root,
        discover_proton_dir,
        discover_spaceengine_dir,
        discover_steam_dir,
        resolve_binary,
    )

    errors: list[str] = []
    warnings: list[str] = []
    paths: dict[str, Any] = {}
    try:
        steam_dir = discover_steam_dir()
        paths["steam_dir"] = str(steam_dir)
        paths["spaceengine_dir"] = str(discover_spaceengine_dir(steam_dir))
        paths["proton_dir"] = str(discover_proton_dir(steam_dir))
    except FileNotFoundError as exc:
        errors.append(str(exc))
    deps_root = discover_deps_root()
    paths["deps_root"] = str(deps_root) if deps_root else None
    for bin_name in ("Xvfb", "ffmpeg", "xwininfo"):
        try:
            paths[bin_name] = resolve_binary(bin_name, deps_root)
        except FileNotFoundError as exc:
            errors.append(str(exc))
    if args.agent == "openai":
        if not args.model:
            errors.append("--model is required when --agent=openai")
        if not os.environ.get(args.api_key_env):
            errors.append(f"Environment variable {args.api_key_env} is not set")
    if args.max_steps < 50:
        warnings.append(f"--max-steps={args.max_steps} is below the recommended 50+ turn budget.")
    if args.max_tokens is not None and args.max_tokens <= 4096:
        warnings.append(f"--max-tokens={args.max_tokens} may truncate reasoning traces; omit to use provider defaults.")

    spawns = [
        sample_spawn(
            seed=args.seed + ep,
            min_ly=min_ly,
            max_ly=max_ly,
            velocity_ly_s=init_speed,
            fov_deg=args.init_fov,
            difficulty=diff_name,
        )
        for ep in range(args.episodes)
    ]
    report = {
        "dry_run": True,
        "ok": len(errors) == 0,
        "harness_commit": git_commit_sha(REPO_ROOT),
        "agent": args.agent,
        "model": args.model or args.agent,
        "difficulty": diff_name,
        "shell_ly": [min_ly, max_ly],
        "episodes": args.episodes,
        "concurrency": 1 if args.sync_xtest else args.concurrency,
        "max_steps": args.max_steps,
        "max_tokens": args.max_tokens,
        "temperature": args.temperature,
        "reasoning_effort": args.reasoning_effort,
        "earth_view_au": args.earth_view_au,
        "max_cost_usd": args.max_cost_usd,
        "paths": {k: str(v) for k, v in paths.items()},
        "sample_spawns": [{"seed": s.seed, "dist_sol_ly": round(s.dist_sol_ly, 4)} for s in spawns],
        "warnings": warnings,
        "errors": errors,
    }
    print(json.dumps(report, indent=2))
    return 0 if report["ok"] else 1


def cmd_run(args: argparse.Namespace) -> int:
    min_ly, max_ly, init_speed, diff_name = _resolve_difficulty(args)
    if args.dry_run:
        return _preflight_dry_run(args, min_ly, max_ly, init_speed, diff_name)

    if args.agent == "openai" and not args.model:
        print("ERROR: --model is required when --agent=openai", file=sys.stderr)
        return 2

    model_label = args.model or args.agent
    is_local_free = args.agent in ("scripted", "random")
    harness_commit = git_commit_sha(REPO_ROOT)
    config_payload = {
        "agent": args.agent,
        "model": model_label,
        "base_url": args.base_url if args.agent == "openai" else None,
        "difficulty": diff_name,
        "shell_ly": [min_ly, max_ly],
        "episodes": args.episodes,
        "seed": args.seed,
        "max_steps": args.max_steps,
        "earth_view_au": args.earth_view_au,
        "reasoning_effort": args.reasoning_effort,
        "temperature": args.temperature,
        "max_tokens": args.max_tokens,
        "harness_commit": harness_commit,
    }
    run_id = make_run_id(model_label, diff_name, config_payload)

    target_dir_arg = args.resume or args.batch_dir
    batch_dir = (
        pathlib.Path(target_dir_arg).resolve()
        if target_dir_arg
        else (pathlib.Path(args.output_dir).resolve() / run_id)
    )
    batch_dir.mkdir(parents=True, exist_ok=True)

    started_at_utc = utc_now_iso()
    manifest_path = batch_dir / "manifest.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text())
        run_id = manifest.get("run_id", run_id)
    else:
        manifest = {
            "run_id": run_id,
            "created_at_utc": started_at_utc,
            "harness_commit": harness_commit,
            "config": config_payload,
            "argv": sys.argv,
        }
        atomic_write_json(manifest_path, manifest)

    observer = LiveObserver(batch_dir=batch_dir, run_id=run_id, total_trials=args.episodes)
    observer.emit("run_started", model=model_label, difficulty=diff_name, episodes=args.episodes, max_steps=args.max_steps)
    observer.write_status()

    watch_srv = None
    if getattr(args, "watch_port", 0):
        watch_srv = start_watch_server_background(batch_dir, port=args.watch_port)
        print(f"[live watch] Open http://127.0.0.1:{args.watch_port}/ to watch episodes and POV frames live.", flush=True)
    else:
        print(f"[live watch] Run in another terminal: python3 se_bench.py watch {batch_dir} --port 8766", flush=True)

    t_batch_start = time.time()
    interrupted = False

    try:
        if args.sync_xtest:
            env = SpaceEngineEnv(display=args.display, vram_mb=args.vram_mb)
            results = []
            start_ep = args.start_episode
            end_ep = min(args.episodes, args.end_episode) if args.end_episode is not None else args.episodes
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
                agent = _make_agent(args, ep_seed)
                summary = run_single_episode_sync_xtest(
                    env,
                    agent,
                    spawn,
                    ep_dir,
                    max_steps=args.max_steps,
                    min_ly=min_ly,
                    max_ly=max_ly,
                    model_name=model_label,
                    earth_view_au=args.earth_view_au,
                )
                results.append(summary)
                write_batch_replay(batch_dir, model=model_label)
        else:
            results, interrupted = asyncio.run(
                _run_batch_async(
                    args=args,
                    batch_dir=batch_dir,
                    min_ly=min_ly,
                    max_ly=max_ly,
                    init_speed=init_speed,
                    diff_name=diff_name,
                    model_label=model_label,
                    observer=observer,
                )
            )
    finally:
        if watch_srv is not None:
            watch_srv.shutdown()
            watch_srv.server_close()

    completed = [r for r in results if r.get("status", "completed") == "completed"]
    infra_failed = [r for r in results if r.get("status") == "infra_error"]
    interrupted_eps = [r for r in results if r.get("status") == "interrupted"]
    n = max(1, len(completed))
    batch_replay = write_batch_replay(batch_dir, model=model_label)
    progs = [r["score"].get("progress_pct", 0.0) for r in completed if r.get("score")]
    aims = [r["score"]["aim_error_deg"] for r in completed if r.get("score") and r["score"].get("aim_error_deg") is not None]
    earth_aus = [r["score"]["final_dist_earth_au"] for r in completed if r.get("score") and r["score"].get("final_dist_earth_au") is not None]
    tokens, cost_status, total_cost_usd, timing = _aggregate_tokens_and_timing(results, is_local_free=is_local_free)

    resume_cmd = (
        f"python3 se_bench.py run --agent {args.agent}"
        + (f" --model {args.model}" if args.model else "")
        + f" --resume {batch_dir}"
    )
    rescore_cmd = f"python3 se_bench.py rescore {batch_dir}"

    aggregate = {
        "run_id": run_id,
        "started_at_utc": started_at_utc,
        "ended_at_utc": utc_now_iso(),
        "harness_commit": harness_commit,
        "is_rescored": False,
        "batch_dir": str(batch_dir),
        "replay_html": str(batch_replay),
        "resume_command": resume_cmd,
        "rescore_command": rescore_cmd,
        "mode": "sync_xtest" if args.sync_xtest else "async_multiplexed",
        "concurrency": 1 if args.sync_xtest else args.concurrency,
        "wall_seconds": round(time.time() - t_batch_start, 2),
        "agent": args.agent,
        "model": model_label,
        "difficulty": diff_name,
        "shell_ly": [min_ly, max_ly],
        "max_steps": args.max_steps,
        "max_tokens": args.max_tokens,
        "temperature": args.temperature,
        "earth_view_au": args.earth_view_au,
        "max_cost_usd": args.max_cost_usd,
        "budget_cap_reached": bool(args.max_cost_usd is not None and observer.cost_usd_so_far >= args.max_cost_usd),
        "reasoning_effort": getattr(args, "reasoning_effort", None),
        "episodes": len(results),
        "completed_episodes": len(completed),
        "infra_error_episodes": len(infra_failed),
        "interrupted_episodes": len(interrupted_eps),
        "mean_start_dist_ly": round(sum(r["score"].get("start_dist_ly", 0.0) for r in completed) / n, 4) if completed else None,
        "mean_final_dist_ly": round(sum(r["score"].get("final_dist_ly", 0.0) for r in completed) / n, 4) if completed else None,
        "mean_final_dist_earth_au": round(statistics.mean(earth_aus), 4) if earth_aus else None,
        "mean_displacement_ly": round(sum(r["score"].get("displacement_ly", 0.0) for r in completed) / n, 4) if completed else None,
        "mean_progress_pct": round(statistics.mean(progs), 2) if progs else 0.0,
        "median_progress_pct": round(statistics.median(progs), 2) if progs else 0.0,
        "mean_aim_error_deg": round(statistics.mean(aims), 2) if aims else None,
        "early_stops": sum(1 for r in completed if r["score"].get("early_stop_reason") == "earth_viewing_distance"),
        "cost_status": cost_status,
        "total_cost_usd": total_cost_usd,
        "tokens": tokens,
        "timing": timing,
        "tier_counts": {
            "within_0_5_ly": sum(1 for r in completed if r["score"].get("tiers", {}).get("within_0_5_ly")),
            "solar_system_0_01_ly": sum(1 for r in completed if r["score"].get("tiers", {}).get("solar_system_0_01_ly")),
            "inner_solar_system_2_au": sum(1 for r in completed if r["score"].get("tiers", {}).get("inner_solar_system_2_au")),
            "earth_viewing_distance": sum(1 for r in completed if r["score"].get("tiers", {}).get("earth_viewing_distance")),
        },
        "results": results,
    }
    aggregate["anomalies"] = detect_anomalies(aggregate)
    atomic_write_json(batch_dir / "summary.json", aggregate)
    report_path = write_report_md(batch_dir, aggregate, resume_cmd=resume_cmd, rescore_cmd=rescore_cmd)
    observer.run_finished(state="interrupted" if interrupted else "completed")

    print(f"\nReport: {report_path}", flush=True)
    print(f"Replay: {batch_replay}", flush=True)
    print(f"Resume: {resume_cmd}", flush=True)
    print(f"Rescore: {rescore_cmd}", flush=True)
    print(json.dumps(aggregate, indent=2))
    return 130 if interrupted else 0


def cmd_rescore(args: argparse.Namespace) -> int:
    target = pathlib.Path(args.path).resolve()
    agg = rescore_batch(target, earth_view_au=args.earth_view_au)
    print(f"Re-scored {agg['completed_episodes']}/{agg['episodes']} episodes offline -> {target / 'report.md'}")
    return 0


def cmd_watch(args: argparse.Namespace) -> int:
    target = pathlib.Path(args.path).resolve()
    serve_watch_foreground(target, port=args.port, host=args.host)
    return 0


def cmd_video(args: argparse.Namespace) -> int:
    target = pathlib.Path(args.path).resolve()
    out = pathlib.Path(args.out).resolve() if args.out else None
    render_episode_video(
        ep_dir=target,
        output_mp4=out,
        fps=args.fps,
        duration_s=args.duration,
        display=args.display,
        vram_mb=args.vram_mb,
    )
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
        pose = CameraPose.from_spawn(spawn)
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
                pose, _, _ = apply_pose_action(pose, act)
            p = env.render_pose(pose, out_dir / fname)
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
    ps.add_argument("--sync-xtest", action="store_true", help="Use legacy sequential XTest key-hold mode")
    ps.set_defaults(func=cmd_smoke)

    pr = sub.add_parser("run", help="Run benchmark episodes with an agent")
    pr.add_argument("--agent", choices=["openai", "scripted", "random"], default="openai")
    pr.add_argument("--model", default="", help="Vision model ID (for --agent openai)")
    pr.add_argument("--base-url", default="https://api.openai.com/v1", help="OpenAI-compatible base URL")
    pr.add_argument("--api-key-env", default="OPENAI_API_KEY", help="Env var holding API key")
    pr.add_argument("--temperature", type=float, default=None, help="Optional sampling temperature (omitted by default for reasoning models)")
    pr.add_argument("--max-tokens", type=int, default=None, help="Optional output token cap (omitted by default so provider ceilings apply)")
    pr.add_argument("--reasoning-effort", choices=["low", "medium", "high", "max", "none"], default="high")
    pr.add_argument("--image-detail", choices=["high", "low", "auto"], default="high")
    pr.add_argument("--image-format", choices=["jpeg", "png"], default="jpeg", help="API upload image format (default: jpeg q=92 for fast uploads)")
    pr.add_argument("--jpeg-quality", type=int, default=92, help="JPEG quality when --image-format=jpeg (default: 92)")
    pr.add_argument("--cache-window", type=int, default=15, help="Multi-turn conversation turns before checkpoint compaction (default: 15; 0 = legacy stateless)")
    pr.add_argument("--timeout-s", type=int, default=75, help="Per-attempt HTTP timeout in seconds (default: 75)")
    pr.add_argument("--goal-tier", choices=list(GOAL_TIERS), default="earth_photo", help="Automatic early-stop goal zone (default: earth_photo = Earth in frame >=10% vertical FOV with Sun >=15 deg off-axis)")
    pr.add_argument("--episodes", type=int, default=5)
    pr.add_argument("--concurrency", type=int, default=5, help="Concurrent async episodes multiplexed on 1 SpaceEngine (default: 5)")
    pr.add_argument("--batch-dir", default="", help="Optional fixed output directory for resumable runs")
    pr.add_argument("--resume", default="", help="Resume an existing run directory (skips completed episodes, retries interrupted/infra_error)")
    pr.add_argument("--retry-failed", action="store_true", help="Retry previous interrupted or infra_error episodes when resuming")
    pr.add_argument("--dry-run", action="store_true", help="Validate environment, credentials, and spawns without booting SpaceEngine or calling LLMs")
    pr.add_argument("--watch-port", type=int, default=0, help="Start a read-only live-watch web dashboard on this loopback port during the run (e.g. 8766)")
    pr.add_argument("--max-cost-usd", type=float, default=None, help="Optional suite spend guardrail in USD")
    pr.add_argument("--stuck-threshold", type=int, default=10, help="Stop an episode after N consecutive identical failing steps (0 disables)")
    pr.add_argument("--start-episode", type=int, default=0)
    pr.add_argument("--end-episode", type=int, default=None)
    pr.add_argument("--overwrite", action="store_true")
    pr.add_argument("--max-steps", type=int, default=50, help="Max turns per episode (default: 50)")
    pr.add_argument(
        "--earth-view-au",
        type=float,
        default=EARTH_VIEW_AU_DEFAULT,
        help=f"Auto-stop episode as success when within this distance of Earth in AU (default: {EARTH_VIEW_AU_DEFAULT}; 0 disables)",
    )
    pr.add_argument("--sync-xtest", action="store_true", help="Disable async multiplexing and run legacy sequential XTest key-hold mode")
    pr.add_argument("--seed", type=int, default=100)
    pr.add_argument("--difficulty", choices=list(DIFFICULTY_PRESETS), default="medium")
    pr.add_argument("--min-ly", type=float, default=None)
    pr.add_argument("--max-ly", type=float, default=None)
    pr.add_argument("--init-speed", type=float, default=None)
    pr.add_argument("--init-fov", type=float, default=45.0)
    pr.set_defaults(func=cmd_run)

    prs = sub.add_parser("rescore", help="Re-score a saved batch directory offline with zero LLM API calls")
    prs.add_argument("path", help="Saved batch run directory containing ep_* subdirectories")
    prs.add_argument("--earth-view-au", type=float, default=None, help="Optional override for Earth viewing-distance threshold (AU)")
    prs.set_defaults(func=cmd_rescore)

    pw = sub.add_parser("watch", help="Launch read-only live-watch dashboard for an active or completed run")
    pw.add_argument("path", help="Batch run directory containing live_status.json and ep_* subdirectories")
    pw.add_argument("--port", type=int, default=8766, help="Loopback HTTP port (default: 8766)")
    pw.add_argument("--host", default="127.0.0.1", help="Bind address (default: 127.0.0.1)")
    pw.set_defaults(func=cmd_watch)

    pv = sub.add_parser("video", help="Render a smooth 30fps 1080p MP4 flythrough of a saved episode")
    pv.add_argument("path", help="Episode directory containing episode.json and actions.jsonl")
    pv.add_argument("--out", default="", help="Output MP4 path (default: <ep_dir>/replay.mp4)")
    pv.add_argument("--fps", type=int, default=30, help="Frame rate (default: 30)")
    pv.add_argument("--duration", type=float, default=16.0, help="Target video duration in seconds (default: 16.0)")
    pv.set_defaults(func=cmd_video)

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
