"""Generate self-contained interactive HTML replay viewers (per-episode and multi-episode batch)."""

from __future__ import annotations

import json
import pathlib
from typing import Any


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Lost in SpaceEngine — Replay Viewer</title>
<style>
  :root {
    --bg: #0b0e14;
    --panel: #131822;
    --panel-2: #1a2130;
    --border: #263145;
    --text: #e6edf7;
    --muted: #8b9bb4;
    --accent: #5ccfe6;
    --good: #7fd962;
    --warn: #ffb454;
    --bad: #f07178;
    --purple: #c792ea;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    background: var(--bg);
    color: var(--text);
    font-family: ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
    height: 100vh;
    display: flex;
    flex-direction: column;
    overflow: hidden;
  }
  header {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 10px 16px;
    background: var(--panel);
    border-bottom: 1px solid var(--border);
    flex-shrink: 0;
    flex-wrap: wrap;
  }
  header h1 {
    font-size: 15px;
    margin: 0;
    letter-spacing: 0.3px;
    color: var(--accent);
  }
  select, button {
    background: var(--panel-2);
    color: var(--text);
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 5px 10px;
    font-size: 13px;
    cursor: pointer;
  }
  button:hover, select:hover { border-color: var(--accent); }
  button.primary { background: #1e334a; border-color: var(--accent); color: var(--accent); font-weight: 600; }
  .pill {
    font-size: 12px;
    padding: 3px 8px;
    border-radius: 999px;
    background: var(--panel-2);
    border: 1px solid var(--border);
    color: var(--muted);
  }
  .pill strong { color: var(--text); }
  .pill.good strong { color: var(--good); }
  .pill.bad strong { color: var(--bad); }
  main {
    flex: 1;
    display: grid;
    grid-template-columns: 1fr 430px;
    min-height: 0;
  }
  .stage-col {
    display: flex;
    flex-direction: column;
    min-width: 0;
    min-height: 0;
    background: #05070b;
  }
  .viewport {
    position: relative;
    flex: 1;
    min-height: 0;
    display: flex;
    align-items: center;
    justify-content: center;
    overflow: hidden;
  }
  .viewport img {
    max-width: 100%;
    max-height: 100%;
    object-fit: contain;
    display: block;
    user-select: none;
  }
  .hud-overlay {
    position: absolute;
    top: 12px;
    left: 12px;
    right: 12px;
    display: flex;
    justify-content: space-between;
    pointer-events: none;
    gap: 10px;
  }
  .hud-box {
    background: rgba(11, 14, 20, 0.78);
    backdrop-filter: blur(6px);
    border: 1px solid rgba(92, 207, 230, 0.35);
    border-radius: 8px;
    padding: 8px 12px;
    font-size: 12px;
    line-height: 1.45;
    max-width: 65%;
  }
  .hud-action {
    font-weight: 700;
    font-size: 13px;
    color: var(--accent);
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  }
  .hud-thought { color: #d7e2f2; margin-top: 3px; }
  .hud-hidden { display: none; }
  .controls {
    background: var(--panel);
    border-top: 1px solid var(--border);
    padding: 10px 14px;
    display: flex;
    flex-direction: column;
    gap: 8px;
    flex-shrink: 0;
  }
  .scrubber-row {
    display: flex;
    align-items: center;
    gap: 10px;
  }
  .scrubber-row input[type="range"] {
    flex: 1;
    accent-color: var(--accent);
  }
  .dots {
    display: flex;
    gap: 4px;
    flex-wrap: wrap;
  }
  .dot {
    width: 22px;
    height: 20px;
    border-radius: 4px;
    border: 1px solid var(--border);
    background: var(--panel-2);
    color: var(--muted);
    font-size: 11px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    cursor: pointer;
    padding: 0;
  }
  .dot.act-fly { border-color: #4ea1ff; color: #9ecbff; }
  .dot.act-look { border-color: var(--purple); color: #dfb8f5; }
  .dot.act-fov, .dot.act-speed { border-color: var(--warn); color: #ffd093; }
  .dot.act-found { border-color: var(--good); color: var(--good); }
  .dot.act-err { border-color: var(--bad); color: var(--bad); background: #2a1419; }
  .dot.active { outline: 2px solid var(--accent); background: #1c3549; color: #fff; font-weight: 700; }
  .btn-row {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
  }
  .spacer { flex: 1; }
  .side {
    background: var(--panel);
    border-left: 1px solid var(--border);
    display: flex;
    flex-direction: column;
    min-height: 0;
    overflow-y: auto;
    padding: 12px 14px;
    gap: 12px;
  }
  .card {
    background: var(--panel-2);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 10px 12px;
  }
  .card h2 {
    margin: 0 0 8px 0;
    font-size: 12px;
    text-transform: uppercase;
    letter-spacing: 0.7px;
    color: var(--muted);
  }
  .kv {
    display: grid;
    grid-template-columns: 1fr auto;
    gap: 4px 10px;
    font-size: 12.5px;
  }
  .kv .k { color: var(--muted); }
  .kv .v { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; color: var(--text); text-align: right; }
  .thought-box {
    font-size: 13px;
    line-height: 1.5;
    color: #eef4ff;
    white-space: pre-wrap;
  }
  pre {
    margin: 0;
    background: #0c1018;
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 8px 10px;
    font-size: 11.5px;
    line-height: 1.45;
    overflow-x: auto;
    white-space: pre-wrap;
    word-break: break-word;
    max-height: 300px;
    overflow-y: auto;
    color: #cfe0f5;
  }
  .reasoning-pre {
    max-height: 380px;
    color: #b7c8e0;
    font-family: ui-sans-serif, system-ui, -apple-system, sans-serif;
    font-size: 12px;
  }
  .badge {
    display: inline-block;
    padding: 2px 7px;
    border-radius: 4px;
    font-size: 11px;
    font-weight: 600;
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  }
  .b-ok { background: #17331d; color: var(--good); }
  .b-err { background: #3b171d; color: var(--bad); }
  .hint { font-size: 11px; color: var(--muted); }
  @media (max-width: 1000px) {
    main { grid-template-columns: 1fr; grid-template-rows: 55vh 1fr; }
    .side { border-left: none; border-top: 1px solid var(--border); }
  }
</style>
</head>
<body>
<header>
  <h1>Lost in SpaceEngine Replay</h1>
  <select id="epSelect"></select>
  <span class="pill" id="pillModel">Model: <strong>-</strong></span>
  <span class="pill" id="pillDist">Dist: <strong>-</strong></span>
  <span class="pill" id="pillProg">Progress: <strong>-</strong></span>
  <span class="pill" id="pillCost">Cost: <strong>-</strong></span>
  <span class="spacer"></span>
  <span class="hint">Keys: Space Play/Pause · ←/→ Step · H HUD</span>
</header>
<main>
  <div class="stage-col">
    <div class="viewport">
      <img id="frameImg" alt="SpaceEngine 1080p frame" />
      <div class="hud-overlay" id="hudOverlay">
        <div class="hud-box">
          <div class="hud-action" id="hudAction">-</div>
          <div class="hud-thought" id="hudThought"></div>
        </div>
        <div class="hud-box" id="hudTelemetry" style="text-align:right; font-family: ui-monospace, monospace;"></div>
      </div>
    </div>
    <div class="controls">
      <div class="scrubber-row">
        <span id="stepLabel" style="font-family: ui-monospace, monospace; font-size:12px; min-width:95px;">Step 0 / 0</span>
        <input type="range" id="scrubber" min="0" max="0" value="0" />
      </div>
      <div class="dots" id="stepDots"></div>
      <div class="btn-row">
        <button id="btnPrev">← Prev</button>
        <button id="btnPlay" class="primary">▶ Play</button>
        <button id="btnNext">Next →</button>
        <select id="speedSelect">
          <option value="2500">0.5× (2.5s/step)</option>
          <option value="1400" selected>1× (1.4s/step)</option>
          <option value="700">2× (0.7s/step)</option>
          <option value="350">4× (0.35s/step)</option>
        </select>
        <button id="btnHud">Toggle HUD</button>
      </div>
    </div>
  </div>
  <aside class="side">
    <div class="card">
      <h2>Episode Summary</h2>
      <div class="kv" id="epSummaryKv"></div>
    </div>
    <div class="card">
      <h2>Agent Choice &amp; Thought</h2>
      <div style="margin-bottom:6px; display:flex; align-items:center; gap:8px;">
        <span id="statusBadge" class="badge b-ok">OK</span>
        <span id="stepMeta" class="hint"></span>
      </div>
      <div class="thought-box" id="thoughtBox"></div>
    </div>
    <div class="card">
      <h2>Action Payload &amp; Execution</h2>
      <pre id="actionPre"></pre>
    </div>
    <div class="card">
      <h2>Full Reasoning Trace</h2>
      <pre id="reasoningPre" class="reasoning-pre"></pre>
    </div>
  </aside>
</main>
<script id="replay-data" type="application/json">__REPLAY_JSON__</script>
<script>
const DATA = JSON.parse(document.getElementById("replay-data").textContent);
const epSelect = document.getElementById("epSelect");
const frameImg = document.getElementById("frameImg");
const scrubber = document.getElementById("scrubber");
const stepDots = document.getElementById("stepDots");
const stepLabel = document.getElementById("stepLabel");
const hudOverlay = document.getElementById("hudOverlay");
const hudAction = document.getElementById("hudAction");
const hudThought = document.getElementById("hudThought");
const hudTelemetry = document.getElementById("hudTelemetry");
const epSummaryKv = document.getElementById("epSummaryKv");
const statusBadge = document.getElementById("statusBadge");
const stepMeta = document.getElementById("stepMeta");
const thoughtBox = document.getElementById("thoughtBox");
const actionPre = document.getElementById("actionPre");
const reasoningPre = document.getElementById("reasoningPre");
const btnPlay = document.getElementById("btnPlay");
const speedSelect = document.getElementById("speedSelect");

let curEpIdx = 0;
let curStepIdx = 0;
let playTimer = null;

function fmtAction(rec) {
  if (!rec) return "FINAL STATE";
  if (rec.error && !rec.action) return "ERROR: " + rec.error.slice(0, 80);
  const a = rec.action || {};
  const k = (a.action || "unknown").toUpperCase();
  if (k === "LOOK") return `LOOK yaw=${a.yaw_deg ?? 0}° pitch=${a.pitch_deg ?? 0}° roll=${a.roll_deg ?? 0}°`;
  if (k === "FLY") return `FLY ${a.direction ?? "forward"} ${a.duration_s ?? 1}s (~${rec.exec_result?.approx_distance_ly ?? "?"} ly)`;
  if (k === "SET_FOV") return `SET_FOV ${a.fov_deg ?? "?"}°`;
  if (k === "SET_SPEED") return `SET_SPEED ${a.ly_per_sec ?? "?"} ly/s`;
  if (k === "DECLARE_FOUND") return "DECLARE_FOUND";
  return k;
}

function dotClass(rec) {
  if (!rec || rec.is_final) return "";
  if (rec.error && !rec.action) return "act-err";
  const k = (rec.action?.action || "").toLowerCase();
  if (k === "fly") return "act-fly";
  if (k === "look") return "act-look";
  if (k === "set_fov") return "act-fov";
  if (k === "set_speed") return "act-speed";
  if (k === "declare_found") return "act-found";
  return "";
}

function populateEpisodes() {
  epSelect.innerHTML = "";
  DATA.episodes.forEach((ep, idx) => {
    const opt = document.createElement("option");
    const sc = ep.episode?.score || {};
    const prog = sc.progress_pct != null ? `${sc.progress_pct > 0 ? "+" : ""}${sc.progress_pct}%` : "n/a";
    opt.value = idx;
    opt.textContent = `${ep.label} (${sc.start_dist_ly ?? "?"} → ${sc.final_dist_ly ?? "?"} ly | ${prog})`;
    epSelect.appendChild(opt);
  });
  document.getElementById("pillModel").innerHTML = `Model: <strong>${DATA.model || "unknown"}</strong>`;
}

function renderEpisodeMeta() {
  const ep = DATA.episodes[curEpIdx];
  const sc = ep.episode?.score || {};
  const sp = ep.episode?.spawn || {};
  const prog = sc.progress_pct;
  const pillDist = document.getElementById("pillDist");
  const pillProg = document.getElementById("pillProg");
  const pillCost = document.getElementById("pillCost");
  pillDist.innerHTML = `Dist: <strong>${sc.start_dist_ly ?? "?"} → ${sc.final_dist_ly ?? "?"} ly</strong>`;
  pillProg.className = "pill " + (prog > 0 ? "good" : prog < 0 ? "bad" : "");
  pillProg.innerHTML = `Progress: <strong>${prog != null ? (prog > 0 ? "+" : "") + prog + "%" : "n/a"}</strong>`;
  pillCost.innerHTML = `Cost: <strong>$${(ep.episode?.estimated_cost_usd ?? 0).toFixed(4)}</strong>`;

  const rows = [
    ["Seed", sp.seed ?? "-"],
    ["Spawn (ly)", sp.pos_ly ? sp.pos_ly.map(x => x.toFixed(2)).join(", ") : "-"],
    ["Final (ly)", sc.final_pos_ly ? sc.final_pos_ly.map(x => x.toFixed(2)).join(", ") : "-"],
    ["Start → Final Dist", `${sc.start_dist_ly ?? "?"} ly → ${sc.final_dist_ly ?? "?"} ly`],
    ["Displacement", `${sc.displacement_ly ?? 0} ly`],
    ["Progress", `${prog != null ? (prog > 0 ? "+" : "") + prog + "%" : "n/a"}`],
    ["Declared Found", sc.declared_found ? "Yes" : "No"],
    ["Valid / Total Steps", `${ep.valid_steps} / ${ep.total_steps}`],
    ["Est. API Cost", `$${(ep.episode?.estimated_cost_usd ?? 0).toFixed(5)}`],
    ["Boot Time", `${ep.episode?.boot_seconds ?? "?"}s`],
  ];
  epSummaryKv.innerHTML = rows.map(([k, v]) => `<div class="k">${k}</div><div class="v">${v}</div>`).join("");

  scrubber.max = Math.max(0, ep.frames.length - 1);
  stepDots.innerHTML = "";
  ep.frames.forEach((f, idx) => {
    const b = document.createElement("button");
    b.className = "dot " + dotClass(f);
    b.textContent = f.is_final ? "F" : String(f.step);
    b.title = fmtAction(f);
    b.onclick = () => { pause(); showStep(idx); };
    stepDots.appendChild(b);
  });
}

function showStep(idx) {
  const ep = DATA.episodes[curEpIdx];
  if (!ep || !ep.frames.length) return;
  curStepIdx = Math.max(0, Math.min(ep.frames.length - 1, idx));
  const f = ep.frames[curStepIdx];
  frameImg.src = f.frame_rel;
  scrubber.value = curStepIdx;
  stepLabel.textContent = f.is_final
    ? `Final (${ep.frames.length - 1})`
    : `Step ${f.step + 1} / ${ep.total_steps}`;

  Array.from(stepDots.children).forEach((el, i) => {
    el.classList.toggle("active", i === curStepIdx);
  });

  hudAction.textContent = fmtAction(f);
  const thought = f.action?.thought || f.action?.reasoning || (f.error ? f.error : (f.is_final ? "Final captured state before episode scoring." : ""));
  hudThought.textContent = thought;

  const usage = f.usage || {};
  const rTok = usage.completion_tokens_details?.reasoning_tokens ?? "-";
  const diffPct = f.frame_diff_from_prev?.pct_changed;
  hudTelemetry.innerHTML = [
    `FOV: ${f.fov_deg ?? "-"}° · Speed: ${f.speed_ly_s ?? "-"} ly/s`,
    `Latency: ${f.agent_latency_s ?? "-"}s · Diff: ${diffPct != null ? diffPct + "%" : "-"}`,
    `Tokens: in=${usage.prompt_tokens ?? "-"} out=${usage.completion_tokens ?? "-"} reason=${rTok}`
  ].join("<br/>");

  const isErr = Boolean(f.error && !f.action);
  statusBadge.className = "badge " + (isErr ? "b-err" : "b-ok");
  statusBadge.textContent = f.is_final ? "FINAL" : (isErr ? "ERROR" : (f.exec_result?.status || "OK").toUpperCase());
  stepMeta.textContent = f.usage?.estimated_cost != null
    ? `$${Number(f.usage.estimated_cost).toFixed(5)} · ${f.agent_latency_s ?? "-"}s`
    : (f.agent_latency_s != null ? `${f.agent_latency_s}s` : "");

  thoughtBox.textContent = thought || "(no thought text)";
  actionPre.textContent = JSON.stringify(
    f.is_final ? { final_frame: f.frame_rel, score: ep.episode?.score } : { action: f.action, exec_result: f.exec_result, error: f.error },
    null,
    2
  );
  reasoningPre.textContent = f.reasoning_text || "(no reasoning trace recorded for this step)";
}

function play() {
  if (playTimer) return;
  btnPlay.textContent = "⏸ Pause";
  playTimer = setInterval(() => {
    const ep = DATA.episodes[curEpIdx];
    if (curStepIdx < ep.frames.length - 1) {
      showStep(curStepIdx + 1);
    } else {
      pause();
    }
  }, Number(speedSelect.value));
}

function pause() {
  if (playTimer) {
    clearInterval(playTimer);
    playTimer = null;
  }
  btnPlay.textContent = "▶ Play";
}

epSelect.onchange = () => { pause(); curEpIdx = Number(epSelect.value); renderEpisodeMeta(); showStep(0); };
scrubber.oninput = () => { pause(); showStep(Number(scrubber.value)); };
document.getElementById("btnPrev").onclick = () => { pause(); showStep(curStepIdx - 1); };
document.getElementById("btnNext").onclick = () => { pause(); showStep(curStepIdx + 1); };
btnPlay.onclick = () => playTimer ? pause() : play();
speedSelect.onchange = () => { if (playTimer) { pause(); play(); } };
document.getElementById("btnHud").onclick = () => hudOverlay.classList.toggle("hud-hidden");

document.addEventListener("keydown", (e) => {
  if (e.target.tagName === "SELECT" || e.target.tagName === "INPUT") return;
  if (e.code === "Space") { e.preventDefault(); playTimer ? pause() : play(); }
  else if (e.code === "ArrowRight") { pause(); showStep(curStepIdx + 1); }
  else if (e.code === "ArrowLeft") { pause(); showStep(curStepIdx - 1); }
  else if (e.key === "h" || e.key === "H") { hudOverlay.classList.toggle("hud-hidden"); }
});

populateEpisodes();
renderEpisodeMeta();
showStep(0);
</script>
</body>
</html>
"""


def _load_episode_payload(ep_dir: pathlib.Path, rel_base: pathlib.Path, label: str) -> dict[str, Any]:
    ep_json = ep_dir / "episode.json"
    episode = json.loads(ep_json.read_text()) if ep_json.exists() else {}
    actions_path = ep_dir / "actions.jsonl"
    records: list[dict[str, Any]] = []
    if actions_path.exists():
        for line in actions_path.read_text().splitlines():
            line = line.strip()
            if line:
                records.append(json.loads(line))

    frames_dir = ep_dir / "frames"
    rel_frames_prefix = frames_dir.resolve().relative_to(rel_base.resolve()).as_posix()

    frames: list[dict[str, Any]] = []
    valid_steps = 0
    for rec in records:
        if "action" in rec and not (rec.get("error") and not rec.get("action")):
            valid_steps += 1
        fname = rec.get("frame") or f"step_{int(rec.get('step', 0)):03d}.png"
        entry = dict(rec)
        entry["frame_rel"] = f"{rel_frames_prefix}/{fname}"
        entry["is_final"] = False
        frames.append(entry)

    # Append final captured frame if present
    final_candidates = sorted(frames_dir.glob("*_final.png")) if frames_dir.exists() else []
    if final_candidates:
        ff = final_candidates[-1]
        frames.append(
            {
                "step": len(records),
                "frame": ff.name,
                "frame_rel": f"{rel_frames_prefix}/{ff.name}",
                "is_final": True,
                "fov_deg": records[-1].get("fov_deg") if records else episode.get("spawn", {}).get("fov_deg"),
                "speed_ly_s": records[-1].get("speed_ly_s") if records else episode.get("spawn", {}).get("velocity_ly_s"),
                "reasoning_text": "",
            }
        )

    return {
        "label": label,
        "episode": episode,
        "total_steps": len(records),
        "valid_steps": valid_steps,
        "frames": frames,
    }


def write_episode_replay(ep_dir: pathlib.Path, model: str = "") -> pathlib.Path:
    payload = {
        "model": model or "unknown",
        "episodes": [_load_episode_payload(ep_dir, ep_dir, ep_dir.name)],
    }
    safe_json = json.dumps(payload).replace("</script>", "<\\/script>")
    out = ep_dir / "replay.html"
    out.write_text(HTML_TEMPLATE.replace("__REPLAY_JSON__", safe_json))
    return out


def write_batch_replay(batch_dir: pathlib.Path, model: str = "") -> pathlib.Path:
    ep_dirs = sorted(p for p in batch_dir.iterdir() if p.is_dir() and (p / "episode.json").exists())
    if not ep_dirs and (batch_dir / "episode.json").exists():
        return write_episode_replay(batch_dir, model=model)
    episodes = [_load_episode_payload(ep_dir, batch_dir, ep_dir.name) for ep_dir in ep_dirs]
    payload = {
        "model": model or "unknown",
        "episodes": episodes,
    }
    safe_json = json.dumps(payload).replace("</script>", "<\\/script>")
    out = batch_dir / "replay.html"
    out.write_text(HTML_TEMPLATE.replace("__REPLAY_JSON__", safe_json))
    return out
