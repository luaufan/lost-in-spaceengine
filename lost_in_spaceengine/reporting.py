"""Observability, atomic persistence, anomaly detection, markdown reporting, and offline re-scoring."""

from __future__ import annotations

import datetime
import hashlib
import json
import math
import os
import pathlib
import statistics
import subprocess
import time
from collections import Counter
from typing import Any, Optional

from .coords import EARTH_VIEW_AU_DEFAULT, CameraPose, SpawnSpec, apply_pose_action, score_episode


def utc_now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def atomic_write_text(path: pathlib.Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, path)


def atomic_write_json(path: pathlib.Path, data: Any) -> None:
    atomic_write_text(path, json.dumps(data, indent=2) + "\n")


def git_commit_sha(repo_root: pathlib.Path) -> Optional[str]:
    try:
        res = subprocess.run(
            ["git", "-C", str(repo_root), "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
        if res.returncode == 0:
            return res.stdout.strip() or None
    except Exception:
        pass
    return None


def make_run_id(model: str, difficulty: str, config_payload: dict[str, Any]) -> str:
    ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    h = hashlib.sha256(json.dumps(config_payload, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:8]
    safe_model = "".join(c if c.isalnum() or c in "-_." else "_" for c in (model or "agent"))[:28]
    return f"{ts}-{safe_model}-{difficulty}-{h}"


def _percentile(values: list[float], p: float) -> Optional[float]:
    if not values:
        return None
    ordered = sorted(values)
    k = (len(ordered) - 1) * (p / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return ordered[int(k)]
    return ordered[f] * (c - k) + ordered[c] * (k - f)


class LiveObserver:
    """Writes flushed append-only events.jsonl and atomic live_status.json for third-party observers."""

    def __init__(self, batch_dir: pathlib.Path, run_id: str, total_trials: int) -> None:
        self.batch_dir = batch_dir
        self.run_id = run_id
        self.events_path = batch_dir / "events.jsonl"
        self.status_path = batch_dir / "live_status.json"
        self.started_at = time.time()
        self.state = "running"
        self.total_trials = total_trials
        self.completed = 0
        self.infra_error = 0
        self.interrupted = 0
        self.active_trials: dict[int, dict[str, Any]] = {}
        self.cost_usd_so_far = 0.0
        self.api_retries_total = 0

    def emit(self, event: str, **fields: Any) -> None:
        rec = {
            "timestamp_utc": utc_now_iso(),
            "run_id": self.run_id,
            "event": event,
            **fields,
        }
        self.batch_dir.mkdir(parents=True, exist_ok=True)
        with open(self.events_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, default=str) + "\n")
            fh.flush()

    def write_status(self) -> None:
        elapsed = max(0.0, time.time() - self.started_at)
        done = self.completed + self.infra_error + self.interrupted
        in_flight = len(self.active_trials)
        queued = max(0, self.total_trials - done - in_flight)
        eta = None
        if done > 0 and queued + in_flight > 0:
            eta = round((elapsed / done) * (queued + in_flight), 1)
        payload = {
            "run_id": self.run_id,
            "state": self.state,
            "heartbeat_utc": utc_now_iso(),
            "pid": os.getpid(),
            "counts": {
                "total": self.total_trials,
                "completed": self.completed,
                "in_flight": in_flight,
                "queued": queued,
                "infra_error": self.infra_error,
                "interrupted": self.interrupted,
            },
            "active_trials": sorted(self.active_trials.values(), key=lambda x: x["trial_index"]),
            "cost_usd_so_far": round(self.cost_usd_so_far, 6),
            "api_retries_total": self.api_retries_total,
            "elapsed_seconds": round(elapsed, 2),
            "eta_seconds": eta,
        }
        atomic_write_json(self.status_path, payload)

    def trial_started(self, trial_index: int, seed: int) -> None:
        self.active_trials[trial_index] = {
            "task_id": f"seed_{seed}",
            "trial_index": trial_index,
            "seed": seed,
            "step_index": 0,
            "last_event_utc": utc_now_iso(),
            "cost_usd_so_far": 0.0,
        }
        self.emit("trial_started", trial_index=trial_index, seed=seed, status="running")
        self.write_status()

    def step_recorded(
        self,
        trial_index: int,
        seed: int,
        step_index: int,
        action_name: Optional[str],
        step_cost_usd: float,
        retries: int = 0,
        infra_error: bool = False,
        dist_sol_ly: Optional[float] = None,
        dist_earth_au: Optional[float] = None,
    ) -> None:
        self.cost_usd_so_far += step_cost_usd
        self.api_retries_total += retries
        if trial_index in self.active_trials:
            self.active_trials[trial_index]["step_index"] = step_index + 1
            self.active_trials[trial_index]["last_event_utc"] = utc_now_iso()
            self.active_trials[trial_index]["cost_usd_so_far"] = round(
                self.active_trials[trial_index]["cost_usd_so_far"] + step_cost_usd, 6
            )
        self.emit(
            "step",
            trial_index=trial_index,
            seed=seed,
            step_index=step_index,
            action=action_name,
            infra_error=infra_error,
            dist_sol_ly=dist_sol_ly,
            dist_earth_au=dist_earth_au,
            step_cost_usd=round(step_cost_usd, 6),
            cost_usd_so_far=round(self.cost_usd_so_far, 6),
        )
        self.write_status()

    def trial_finished(self, trial_index: int, seed: int, status: str, final_dist_ly: Optional[float] = None) -> None:
        self.active_trials.pop(trial_index, None)
        if status == "completed":
            self.completed += 1
        elif status == "infra_error":
            self.infra_error += 1
        elif status == "interrupted":
            self.interrupted += 1
        self.emit("trial_finished", trial_index=trial_index, seed=seed, status=status, final_dist_ly=final_dist_ly)
        self.write_status()

    def run_finished(self, state: str = "completed") -> None:
        self.state = state
        self.emit("run_finished", status=state, cost_usd_so_far=round(self.cost_usd_so_far, 6))
        self.write_status()


def summarize_history_metrics(history: list[dict[str, Any]], is_local_free: bool = False) -> dict[str, Any]:
    """Extract token, cost, latency, finish_reason, resolved_model, and error metrics from step records."""
    in_total = 0
    cached_read = 0
    cache_write = 0
    out_total = 0
    out_reasoning = 0
    has_in = False
    has_cached_read = False
    has_cache_write = False
    has_out = False
    has_reasoning = False
    peak_context = 0

    reported_cost = 0.0
    reported_cost_steps = 0
    latencies_ms: list[float] = []
    finish_reasons: Counter[str] = Counter()
    resolved_models: Counter[str] = Counter()
    infra_error_steps = 0
    model_error_steps = 0
    api_retries = 0
    valid_steps = 0

    for rec in history:
        if "action" in rec and not (rec.get("error") and not rec.get("action")):
            valid_steps += 1
        if rec.get("error_kind") == "infra_error":
            infra_error_steps += 1
        elif rec.get("error"):
            model_error_steps += 1
        api_retries += int(rec.get("api_retries") or 0)
        lat = rec.get("agent_latency_s")
        if lat is not None:
            latencies_ms.append(float(lat) * 1000.0)
        fr = rec.get("finish_reason")
        if fr:
            finish_reasons[str(fr)] += 1
        elif rec.get("error_kind") == "infra_error":
            finish_reasons["infra_error"] += 1
        rm = rec.get("resolved_model")
        if rm:
            resolved_models[str(rm)] += 1

        u = rec.get("usage") or {}
        if isinstance(u, dict) and u:
            pt = u.get("prompt_tokens")
            ct = u.get("completion_tokens")
            if pt is not None:
                has_in = True
                in_total += int(pt)
                peak_context = max(peak_context, int(pt))
            if ct is not None:
                has_out = True
                out_total += int(ct)
            cd = u.get("prompt_tokens_details") or {}
            if isinstance(cd, dict):
                if cd.get("cached_tokens") is not None:
                    has_cached_read = True
                    cached_read += int(cd["cached_tokens"])
                if cd.get("cache_creation_tokens") is not None:
                    has_cache_write = True
                    cache_write += int(cd["cache_creation_tokens"])
            rd = u.get("completion_tokens_details") or {}
            if isinstance(rd, dict) and rd.get("reasoning_tokens") is not None:
                has_reasoning = True
                out_reasoning += int(rd["reasoning_tokens"])
            ec = u.get("estimated_cost")
            if ec is not None:
                reported_cost += float(ec)
                reported_cost_steps += 1

    input_uncached = (in_total - cached_read) if (has_in and has_cached_read) else (in_total if has_in else None)
    output_visible = (out_total - out_reasoning) if (has_out and has_reasoning) else (out_total if has_out else None)
    total_tokens = (in_total + out_total) if (has_in or has_out) else None

    if is_local_free:
        cost_status = "local_free"
        cost_total: Optional[float] = 0.0
    elif reported_cost_steps == len(history) and len(history) > 0:
        cost_status = "exact"
        cost_total = round(reported_cost, 6)
    elif reported_cost_steps > 0:
        cost_status = "estimated"
        cost_total = round(reported_cost, 6)
    else:
        cost_status = "unknown"
        cost_total = None

    return {
        "valid_steps": valid_steps,
        "total_steps": len(history),
        "infra_error_steps": infra_error_steps,
        "model_error_steps": model_error_steps,
        "api_retries": api_retries,
        "finish_reasons": dict(finish_reasons),
        "resolved_models": dict(resolved_models),
        "tokens": {
            "input_uncached": input_uncached,
            "input_cached_read": cached_read if has_cached_read else None,
            "input_cache_write": cache_write if has_cache_write else None,
            "output_visible": output_visible,
            "output_reasoning": out_reasoning if has_reasoning else None,
            "total": total_tokens,
            "peak_context_tokens": peak_context if has_in else None,
        },
        "cost_usd": {
            "status": cost_status,
            "reported_steps": reported_cost_steps,
            "judge_total": 0.0,
            "total": cost_total,
        },
        "timing": {
            "llm_latency_ms_p50": round(_percentile(latencies_ms, 50), 1) if latencies_ms else None,
            "llm_latency_ms_p95": round(_percentile(latencies_ms, 95), 1) if latencies_ms else None,
            "ttft_ms_p50": None,
        },
    }


def load_vendor_pricing(repo_root: pathlib.Path) -> dict[str, Any]:
    path = repo_root / "config" / "vendor_pricing.json"
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def compute_official_vendor_cost(model: str, tokens: dict[str, Any], repo_root: pathlib.Path) -> tuple[Optional[float], Optional[str], Optional[str]]:
    """Convert recorded token counts to official vendor list price per token (USD)."""
    pricing_doc = load_vendor_pricing(repo_root)
    entry = (pricing_doc.get("models") or {}).get(model)
    if not entry:
        return None, None, None
    in_unc = int(tokens.get("input_uncached") or 0)
    in_cached = int(tokens.get("input_cached_read") or 0)
    out_vis = int(tokens.get("output_visible") or 0)
    out_rea = int(tokens.get("output_reasoning") or 0)
    out_tot = out_vis + out_rea
    cost = (
        (in_unc / 1_000_000.0) * float(entry["input_uncached"])
        + (in_cached / 1_000_000.0) * float(entry.get("input_cached_read", entry["input_uncached"]))
        + (out_tot / 1_000_000.0) * float(entry["output"])
    )
    return round(cost, 4), entry.get("source"), pricing_doc.get("as_of")


def detect_anomalies(aggregate: dict[str, Any]) -> list[str]:
    """Return human-readable automated anomaly flags per llm-benchmark-ux."""
    flags: list[str] = []
    results = aggregate.get("results") or []
    if not results:
        return flags

    total_steps = sum(int(r.get("total_steps", 0)) for r in results)
    fr_counts: Counter[str] = Counter()
    infra_episodes = 0
    infra_steps = 0
    max_turn_hits = 0
    resolved_ids: set[str] = set()
    max_steps = int(aggregate.get("max_steps") or 50)

    for r in results:
        st = r.get("status", "completed")
        if st == "infra_error":
            infra_episodes += 1
        m = r.get("metrics") or {}
        for k, v in (m.get("finish_reasons") or {}).items():
            fr_counts[k] += int(v)
        infra_steps += int(m.get("infra_error_steps", 0))
        for rm in (m.get("resolved_models") or {}).keys():
            resolved_ids.add(rm)
        sc = r.get("score") or {}
        if int(sc.get("steps", 0)) >= max_steps and not sc.get("declared_found") and not sc.get("early_stop_reason"):
            max_turn_hits += 1

    if total_steps > 0:
        length_pct = (fr_counts.get("length", 0) / total_steps) * 100.0
        if length_pct > 5.0:
            flags.append(f"High output truncation: `finish_reason=length` on {fr_counts['length']}/{total_steps} steps ({length_pct:.1f}% > 5%).")

    if len(results) > 0:
        cap_pct = (max_turn_hits / len(results)) * 100.0
        if cap_pct > 15.0:
            flags.append(f"Max-turns saturation: {max_turn_hits}/{len(results)} episodes ({cap_pct:.0f}%) hit the {max_steps}-step cap without early-stop or declare_found.")

    if infra_episodes > 0 or infra_steps > 0:
        flags.append(f"Infrastructure errors observed: {infra_episodes} failed episodes, {infra_steps} infra-error steps (separated from model capability).")

    cost_status = aggregate.get("cost_status")
    if cost_status == "unknown" and aggregate.get("agent") == "openai":
        flags.append("Missing API pricing: provider did not report `estimated_cost` on responses (`cost_status=unknown`).")

    tokens = aggregate.get("tokens") or {}
    if aggregate.get("agent") == "openai" and (tokens.get("input_cached_read") == 0) and (tokens.get("input_uncached") or 0) > 10000:
        flags.append("Zero prompt cache hits (`input_cached_read=0`) despite stable system prefix.")

    configured = aggregate.get("model")
    if resolved_ids and configured and any(rm != configured for rm in resolved_ids):
        flags.append(f"Resolved model ID differs from alias `{configured}`: {sorted(resolved_ids)}.")

    if aggregate.get("budget_cap_reached"):
        flags.append(f"Suite stopped early because `--max-cost-usd` cap (${aggregate.get('max_cost_usd')}) was reached.")

    return flags


def write_report_md(
    batch_dir: pathlib.Path,
    aggregate: dict[str, Any],
    resume_cmd: str,
    rescore_cmd: str,
) -> pathlib.Path:
    """Write human-readable report.md following llm-benchmark-ux."""
    results = aggregate.get("results") or []
    completed = [r for r in results if r.get("status", "completed") == "completed"]
    infra_cnt = sum(1 for r in results if r.get("status") == "infra_error")
    interrupted_cnt = sum(1 for r in results if r.get("status") == "interrupted")

    progs = [float(r["score"].get("progress_pct", 0.0)) for r in completed if r.get("score")]
    mean_prog = statistics.mean(progs) if progs else 0.0
    se_prog = (statistics.stdev(progs) / math.sqrt(len(progs))) if len(progs) >= 2 else 0.0

    steps_list = [int(r.get("total_steps", 0)) for r in completed]
    med_steps = statistics.median(steps_list) if steps_list else 0
    p90_steps = _percentile([float(x) for x in steps_list], 90) if steps_list else 0.0
    max_steps = int(aggregate.get("max_steps") or 50)
    capped_pct = (
        sum(1 for r in completed if int(r.get("total_steps", 0)) >= max_steps and not (r.get("score") or {}).get("early_stop_reason"))
        / max(1, len(completed))
        * 100.0
    )

    tokens = aggregate.get("tokens") or {}
    tok_str = (
        f"in={tokens.get('input_uncached')} / cached={tokens.get('input_cached_read')} / "
        f"out={tokens.get('output_visible')} / reason={tokens.get('output_reasoning')}"
    )
    cost_val = aggregate.get("total_cost_usd")
    cost_str = f"${cost_val:.4f} ({aggregate.get('cost_status', 'unknown')})" if cost_val is not None else f"unknown ({aggregate.get('cost_status', 'unknown')})"
    anomalies = aggregate.get("anomalies") or []

    lines = [
        f"# Lost in SpaceEngine Report — `{aggregate.get('model')}`",
        "",
        f"- **Run ID:** `{aggregate.get('run_id', batch_dir.name)}`",
        f"- **Mode:** `{aggregate.get('mode')}` (concurrency=`{aggregate.get('concurrency')}`, re-scored=`{aggregate.get('is_rescored', False)}`)",
        f"- **UTC Window:** `{aggregate.get('started_at_utc', 'n/a')}` -> `{aggregate.get('ended_at_utc', utc_now_iso())}` ({aggregate.get('wall_seconds', 0):.1f}s)",
        f"- **Harness Commit:** `{aggregate.get('harness_commit') or 'unknown'}`",
        f"- **Difficulty / Limits:** `{aggregate.get('difficulty')}` (`{aggregate.get('shell_ly')}` ly), `max_steps={max_steps}`, `earth_view_au={aggregate.get('earth_view_au')}`, `reasoning_effort={aggregate.get('reasoning_effort')}`",
        f"- **Resume Command:** `{resume_cmd}`",
        f"- **Offline Re-score Command:** `{rescore_cmd}`",
        "",
        "## Headline Summary",
        "",
        "| Model | Completed / Infra / Int | Mean Progress (mean ± SE) | Mean Final Dist | `< 0.5 ly` | `< 0.01 ly` | Earth View | Turns (med / p90 / % cap) | Total USD (agent + $0 judge) | Wall Clock |",
        "| --- | :---: | ---: | ---: | :---: | :---: | :---: | :---: | ---: | ---: |",
        (
            f"| `{aggregate.get('model')}` | {len(completed)} / {infra_cnt} / {interrupted_cnt} | "
            f"{mean_prog:+.2f}% ± {se_prog:.2f}% | {aggregate.get('mean_final_dist_ly', 0):.4f} ly | "
            f"{aggregate.get('tier_counts', {}).get('within_0_5_ly', 0)}/{len(completed)} | "
            f"{aggregate.get('tier_counts', {}).get('solar_system_0_01_ly', 0)}/{len(completed)} | "
            f"{aggregate.get('tier_counts', {}).get('earth_viewing_distance', 0)}/{len(completed)} | "
            f"{med_steps:.0f} / {p90_steps:.0f} / {capped_pct:.0f}% | {cost_str} | {aggregate.get('wall_seconds', 0)/60:.1f} m |"
        ),
        "",
        f"- **Tokens:** `{tok_str}` (peak context: `{tokens.get('peak_context_tokens')}`)",
        f"- **Latency:** p50=`{(aggregate.get('timing') or {}).get('llm_latency_ms_p50')}` ms, p95=`{(aggregate.get('timing') or {}).get('llm_latency_ms_p95')}` ms",
        "",
        "## Anomaly Flags",
        "",
    ]
    if anomalies:
        for flag in anomalies:
            lines.append(f"- ⚠️ {flag}")
    else:
        lines.append("- None.")

    lines += [
        "",
        "## Per-Episode Breakdown",
        "",
        "| Seed | Status | Steps | Start Dist | Final Dist | Earth Dist | Progress | Aim Error | Early Stop | Trajectory |",
        "| ---: | :---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | --- |",
    ]
    for idx, r in enumerate(results):
        sc = r.get("score") or {}
        seed = (r.get("spawn") or {}).get("seed", idx)
        ep_rel = f"ep_{idx:02d}_seed{seed}/actions.jsonl"
        lines.append(
            f"| `{seed}` | `{r.get('status', 'completed')}` | {r.get('total_steps', 0)} | "
            f"{sc.get('start_dist_ly', 0):.3f} ly | {sc.get('final_dist_ly', 0):.4f} ly | "
            f"{sc.get('final_dist_earth_au', 0):.1f} AU | {sc.get('progress_pct', 0):+.2f}% | "
            f"{sc.get('aim_error_deg', 0):.2f}° | `{sc.get('early_stop_reason') or '—'}` | `{ep_rel}` |"
        )

    lines += [
        "",
        "## Fairness Notes",
        "",
        "- Ground-truth scoring is 100% deterministic from 128-bit SpaceEngine coordinates (zero LLM judge spend).",
        "- Do not compare `v0.1` (`15`-step) runs directly against `v0.2` (`50`-step) runs without noting the step-budget difference.",
    ]

    report_path = batch_dir / "report.md"
    atomic_write_text(report_path, "\n".join(lines) + "\n")
    return report_path


def rescore_batch(batch_dir: pathlib.Path, earth_view_au: Optional[float] = None) -> dict[str, Any]:
    """Offline re-scoring of a saved batch directory from actions.jsonl + spawn specs with zero LLM API calls."""
    from .replay import write_batch_replay

    ep_dirs = sorted(p for p in batch_dir.iterdir() if p.is_dir() and p.name.startswith("ep_"))
    if not ep_dirs:
        raise FileNotFoundError(f"No ep_* directories found under {batch_dir}")

    existing_summary = json.loads((batch_dir / "summary.json").read_text()) if (batch_dir / "summary.json").exists() else {}
    ev_au = earth_view_au if earth_view_au is not None else float(existing_summary.get("earth_view_au", EARTH_VIEW_AU_DEFAULT))
    model_label = existing_summary.get("model", "unknown")
    is_local_free = existing_summary.get("agent") in ("scripted", "random") or model_label in ("scripted", "random")

    rescored_results: list[dict[str, Any]] = []
    for ep_dir in ep_dirs:
        ep_json = ep_dir / "episode.json"
        actions_path = ep_dir / "actions.jsonl"
        if not ep_json.exists() or not actions_path.exists():
            continue
        ep_data = json.loads(ep_json.read_text())
        spawn_d = ep_data["spawn"]
        if "abs_pos_hex" in spawn_d:
            abs_pos = tuple(int(str(x), 16) for x in spawn_d["abs_pos_hex"])
        else:
            abs_pos = tuple(int(x) for x in spawn_d["abs_pos"])
        orient_raw = spawn_d.get("orientation_wxyz") or spawn_d.get("orientation")
        spawn = SpawnSpec(
            seed=int(spawn_d["seed"]),
            abs_pos=abs_pos,  # type: ignore[arg-type]
            orientation=tuple(float(x) for x in orient_raw),  # type: ignore[arg-type]
            velocity_ly_s=float(spawn_d["velocity_ly_s"]),
            fov_deg=float(spawn_d["fov_deg"]),
            dist_sol_ly=float(spawn_d["dist_sol_ly"]),
            difficulty=str(spawn_d.get("difficulty", "medium")),
        )
        history = [json.loads(line) for line in actions_path.read_text().splitlines() if line.strip()]
        pose = CameraPose.from_spawn(spawn)
        declared_found = False
        early_stop_reason = None
        for rec in history:
            act = rec.get("action")
            if isinstance(act, dict):
                try:
                    pose, exec_res, _ = apply_pose_action(pose, act)
                    if exec_res.get("terminal"):
                        declared_found = True
                except Exception:
                    pass
            if rec.get("early_stop"):
                early_stop_reason = rec["early_stop"]

        new_score = score_episode(
            spawn,
            pose.to_save_state(),
            steps=len(history),
            declared_found=declared_found,
            early_stop_reason=early_stop_reason,
            earth_view_au=ev_au,
        )
        metrics = summarize_history_metrics(history, is_local_free=is_local_free)
        ep_data["score"] = new_score
        ep_data["metrics"] = metrics
        ep_data["is_rescored"] = True
        ep_data["rescored_at_utc"] = utc_now_iso()
        ep_data["valid_steps"] = metrics["valid_steps"]
        ep_data["total_steps"] = metrics["total_steps"]
        if metrics["cost_usd"]["total"] is not None:
            ep_data["estimated_cost_usd"] = metrics["cost_usd"]["total"]
        atomic_write_json(ep_json, ep_data)
        rescored_results.append(ep_data)

    completed = [r for r in rescored_results if r.get("status", "completed") == "completed"]
    n = max(1, len(completed))
    progs = [r["score"].get("progress_pct", 0.0) for r in completed]
    aims = [r["score"]["aim_error_deg"] for r in completed if r["score"].get("aim_error_deg") is not None]
    earth_aus = [r["score"]["final_dist_earth_au"] for r in completed if r["score"].get("final_dist_earth_au") is not None]

    agg = dict(existing_summary)
    in_unc = cached = cache_w = out_vis = out_rea = tot = 0
    has_in = has_cached = has_cache_w = has_out = has_rea = False
    peak_ctx = 0
    lat_p50s: list[float] = []
    lat_p95s: list[float] = []
    cost_statuses: set[str] = set()
    total_cost = 0.0
    has_cost = False
    for r in rescored_results:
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
        cost_status = agg.get("cost_status") or "unknown"
        cost_out = agg.get("total_cost_usd")

    agg.update(
        {
            "batch_dir": str(batch_dir),
            "is_rescored": True,
            "rescored_at_utc": utc_now_iso(),
            "earth_view_au": ev_au,
            "episodes": len(rescored_results),
            "completed_episodes": len(completed),
            "cost_status": cost_status,
            "total_cost_usd": cost_out,
            "tokens": {
                "input_uncached": in_unc if has_in else None,
                "input_cached_read": cached if has_cached else None,
                "input_cache_write": cache_w if has_cache_w else None,
                "output_visible": out_vis if has_out else None,
                "output_reasoning": out_rea if has_rea else None,
                "total": tot if (has_in or has_out) else None,
                "peak_context_tokens": peak_ctx if has_in else None,
            },
            "timing": {
                "llm_latency_ms_p50": round(statistics.median(lat_p50s), 1) if lat_p50s else None,
                "llm_latency_ms_p95": round(max(lat_p95s), 1) if lat_p95s else None,
                "ttft_ms_p50": None,
            },
            "mean_final_dist_ly": round(sum(r["score"].get("final_dist_ly", 0.0) for r in completed) / n, 4) if completed else None,
            "mean_final_dist_earth_au": round(statistics.mean(earth_aus), 4) if earth_aus else None,
            "mean_progress_pct": round(statistics.mean(progs), 2) if progs else 0.0,
            "median_progress_pct": round(statistics.median(progs), 2) if progs else 0.0,
            "mean_aim_error_deg": round(statistics.mean(aims), 2) if aims else None,
            "early_stops": sum(1 for r in completed if r["score"].get("early_stop_reason") == "earth_viewing_distance"),
            "tier_counts": {
                "within_0_5_ly": sum(1 for r in completed if r["score"].get("tiers", {}).get("within_0_5_ly")),
                "solar_system_0_01_ly": sum(1 for r in completed if r["score"].get("tiers", {}).get("solar_system_0_01_ly")),
                "inner_solar_system_2_au": sum(1 for r in completed if r["score"].get("tiers", {}).get("inner_solar_system_2_au")),
                "earth_viewing_distance": sum(1 for r in completed if r["score"].get("tiers", {}).get("earth_viewing_distance")),
            },
            "results": rescored_results,
        }
    )
    agg["anomalies"] = detect_anomalies(agg)
    atomic_write_json(batch_dir / "summary.json", agg)
    write_batch_replay(batch_dir, model=model_label)
    write_report_md(
        batch_dir,
        agg,
        resume_cmd=f"python3 se_bench.py run --resume {batch_dir}",
        rescore_cmd=f"python3 se_bench.py rescore {batch_dir}",
    )
    return agg
