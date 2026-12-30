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
    color-scheme: dark;
    --canvas: #090a0d;
    --surface: #101216;
    --line: #1f232c;
    --edge: #343944;
    --ink: #edeef0;
    --muted: #a2a8b3;
    --dim: #888f9c;
    --accent: #d5b993;
    --fly: #81a5c1;
    --look: #a696c4;
    --fov: #c5ae7d;
    --speed: #bf947e;
    --found: #92b79a;
    --error: #e29a92;
    --mono: ui-monospace, SFMono-Regular, Consolas, monospace;
    --header-height: 64px;
    --gutter: clamp(16px, 2.4vw, 40px);
  }
  *, *::before, *::after { box-sizing: border-box; }
  [hidden] { display: none !important; }
  body {
    margin: 0;
    background: var(--canvas);
    color: var(--ink);
    font: 14px/1.5 system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    font-variant-numeric: tabular-nums;
  }
  button, select { font: inherit; color: inherit; }
  button, select {
    min-height: 34px;
    padding: 0 10px;
    border: 1px solid var(--edge);
    border-radius: 4px;
    background: var(--surface);
  }
  button:not(:disabled), select:not(:disabled) { cursor: pointer; }
  button:hover:not(:disabled), select:hover:not(:disabled) { background: #1b1e24; }
  button:disabled, select:disabled { opacity: .45; }
  button[aria-disabled="true"] { opacity: .45; cursor: default; }
  button[aria-disabled="true"]:hover { background: var(--surface); }
  :focus-visible { outline: 2px solid var(--accent); outline-offset: 3px; }
  h1, h2, p, dl, dd, figure, pre { margin: 0; }
  .eyebrow {
    color: var(--muted);
    font: 600 10px/1.4 var(--mono);
    letter-spacing: .12em;
    text-transform: uppercase;
  }
  .topbar {
    position: sticky;
    z-index: 3;
    top: 0;
    display: grid;
    grid-template-columns: auto minmax(0, 1fr) auto;
    align-items: center;
    gap: clamp(12px, 2.4vw, 36px);
    min-height: var(--header-height);
    padding: 9px var(--gutter);
    background: var(--canvas);
    border-bottom: 1px solid var(--line);
  }
  .brand { display: flex; align-items: center; gap: 10px; }
  .brand svg { flex: none; color: var(--accent); }
  .brand h1 { font-size: 15px; line-height: 1.3; letter-spacing: -.025em; }
  .brand .eyebrow { font-size: 9px; }
  .episode-picker {
    display: flex;
    align-items: center;
    gap: 10px;
    min-width: 0;
  }
  .episode-picker select { width: min(100%, 374px); min-width: 0; text-overflow: ellipsis; }
  .top-actions { display: flex; align-items: center; gap: 8px; }
  .outcome {
    display: inline-flex;
    align-items: center;
    gap: 7px;
    color: var(--muted);
    font-size: 12px;
    white-space: nowrap;
  }
  .outcome::before { content: ""; width: 6px; height: 6px; background: currentColor; border-radius: 50%; }
  .outcome.reached { color: var(--found); }
  .outcome.failed { color: var(--error); }
  .view-toggle { background: transparent; font-size: 12px; }
  .view-toggle[aria-pressed="true"] { color: var(--accent); }

  .workspace {
    display: grid;
    grid-template-columns: minmax(0, 1fr) clamp(320px, 30vw, 480px);
    gap: var(--gutter);
    align-items: start;
    padding: 0 var(--gutter);
  }
  .workspace.single { grid-template-columns: minmax(0, 1fr); }
  .stage { min-width: 0; padding: 20px 0 24px; }
  .stage-inner {
    width: min(100%, max(510px, calc((100dvh - var(--header-height) - 230px) * 16 / 9)));
    margin-inline: auto;
  }
  .workspace.theater { padding-inline: clamp(8px, 1vw, 20px); }
  .theater .stage { padding-block: 8px 12px; }
  .theater .stage-inner { width: min(100%, max(510px, calc((100dvh - var(--header-height) - 150px) * 16 / 9))); }
  .theater .legend, .theater .key-guide { display: none; }
  .stage-heading {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 8px;
    margin-bottom: 8px;
  }
  .stage-heading .eyebrow:first-child { color: var(--accent); }
  .viewport {
    position: relative;
    display: grid;
    place-items: center;
    aspect-ratio: 16 / 9;
    border: 1px solid var(--line);
    background: #040507;
    border-radius: 5px;
    overflow: hidden;
  }
  .viewport img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: contain; }
  .frame-message { padding: 12px; color: var(--muted); text-align: center; }
  .hud {
    position: absolute;
    bottom: clamp(8px, 1.2vw, 18px);
    left: clamp(8px, 1.2vw, 18px);
    max-width: min(85%, 33rem);
    padding: 7px 10px;
    background: rgb(9 10 13 / 90%);
    border-left: 2px solid var(--accent);
    border-radius: 0 3px 3px 0;
    pointer-events: none;
  }
  .hud-action {
    overflow: hidden;
    color: var(--ink);
    font: 12px/1.5 var(--mono);
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .transport {
    margin-top: 10px;
    padding: 9px 12px 10px;
    border: 1px solid var(--line);
    border-radius: 5px;
    background: var(--surface);
  }
  .timeline-head, .transport-row, .playback, .transport-options {
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .timeline-head, .transport-row { justify-content: space-between; }
  .timecode { color: var(--ink); font: 12px/1.4 var(--mono); }
  .scrubber {
    display: block;
    width: 100%;
    height: 20px;
    margin: 2px 0 0;
    appearance: none;
    background: transparent;
    cursor: pointer;
  }
  .scrubber:disabled { cursor: default; opacity: .45; }
  .scrubber::-webkit-slider-runnable-track {
    height: 3px;
    background: linear-gradient(to right, var(--accent) var(--played, 0%), var(--edge) var(--played, 0%));
    border-radius: 2px;
  }
  .scrubber::-webkit-slider-thumb {
    appearance: none;
    width: 12px;
    height: 12px;
    margin-top: -4.5px;
    border-radius: 50%;
    background: var(--accent);
  }
  .scrubber::-moz-range-track { height: 3px; border-radius: 2px; background: var(--edge); }
  .scrubber::-moz-range-progress { height: 3px; border-radius: 2px; background: var(--accent); }
  .scrubber::-moz-range-thumb { width: 12px; height: 12px; border: 0; border-radius: 50%; background: var(--accent); }
  .ticks { display: flex; }
  .tick {
    display: grid;
    place-items: center;
    flex: 1 1 0;
    min-width: 0;
    min-height: 18px;
    padding: 0;
    border: 0;
    background: transparent;
  }
  .tick::before {
    content: "";
    width: min(3px, 70%);
    height: 8px;
    border-radius: 1px;
    background: var(--tick-color, var(--dim));
  }
  .tick[aria-current="step"]::before { height: 15px; background: var(--ink); }
  .tick:hover::before { height: 15px; }
  .fly { --tick-color: var(--fly); }
  .look { --tick-color: var(--look); }
  .set_fov { --tick-color: var(--fov); }
  .set_speed { --tick-color: var(--speed); }
  .declare_found { --tick-color: var(--found); }
  .error { --tick-color: var(--error); }
  .final { --tick-color: #c6cad1; }
  .legend {
    display: flex;
    flex-wrap: wrap;
    gap: 3px 13px;
    margin: 1px 0 8px;
    color: var(--muted);
    font-size: 11px;
  }
  .legend span::before {
    content: "";
    display: inline-block;
    width: 3px;
    height: 7px;
    margin-right: 5px;
    background: var(--tick-color, var(--dim));
  }
  .transport-row { flex-wrap: wrap; padding-top: 8px; border-top: 1px solid var(--line); }
  .transport-row button, .transport-row select { font-size: 12px; }
  .playback button { min-width: 34px; }
  .playback .play { min-width: 78px; background: #23242a; }
  .play:hover:not(:disabled) { background: #30323a; }
  .hud-toggle[aria-pressed="true"] { color: var(--accent); }
  .key-guide { margin-top: 8px; color: var(--muted); font-size: 11px; }
  kbd { color: var(--ink); font: 11px var(--mono); }

  .inspector { min-width: 0; border-left: 1px solid var(--line); }
  .inspector-head { padding: 18px 0 0 18px; background: var(--canvas); }
  .inspector-head h2 { font-size: 15px; letter-spacing: -.02em; }
  .tabs { display: grid; grid-template-columns: 1.25fr 1fr auto; margin-top: 7px; border-bottom: 1px solid var(--line); }
  .tabs button {
    min-width: 0;
    min-height: 40px;
    padding: 5px clamp(4px, .7vw, 10px);
    background: transparent;
    border: 0;
    border-bottom: 2px solid transparent;
    border-radius: 0;
    color: var(--muted);
    font-size: 12px;
    text-align: left;
  }
  .tabs button[aria-selected="true"] { color: var(--ink); border-bottom-color: var(--accent); }
  .tabs button:focus-visible { outline-offset: -3px; }
  .panel { padding: 16px 0 24px 18px; overflow-wrap: anywhere; }
  .step-title { margin: 5px 0 7px; font-size: 19px; line-height: 1.25; letter-spacing: -.025em; }
  .status { color: var(--found); font: 600 10px/1.5 var(--mono); text-transform: uppercase; }
  .status.error { color: var(--error); }
  .status.final { color: var(--muted); }
  .early-stop {
    margin-left: 8px;
    padding: 2px 5px;
    border: 1px solid var(--edge);
    border-radius: 3px;
    color: var(--accent);
    font: 10px/1.5 var(--mono);
  }
  .thought, .trace { margin-top: 9px; white-space: pre-wrap; }
  .thought { color: #c7cbd3; }
  .trace { max-width: 68ch; color: #d6d9df; line-height: 1.7; }
  .panel-section { margin-top: 16px; padding-top: 13px; border-top: 1px solid var(--line); }
  .metrics { margin-top: 6px; }
  .metric {
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(0, 1.25fr);
    gap: 10px;
    padding: 4px 0;
    border-bottom: 1px solid var(--line);
    font-size: 12px;
  }
  .metric dt { color: var(--muted); }
  .metric dd { font-family: var(--mono); text-align: right; }
  details > summary { width: fit-content; color: var(--ink); cursor: pointer; font-size: 12px; }
  .raw { margin-top: 8px; color: #c7cbd3; font: 12px/1.6 var(--mono); white-space: pre-wrap; }
  .empty { color: var(--muted); }

  @media (min-width: 901px) and (min-height: 620px) {
    .stage, .inspector-head { position: sticky; top: var(--header-height); }
    .inspector-head { z-index: 1; }
  }
  @media (max-width: 900px) {
    .workspace { grid-template-columns: minmax(0, 1fr); gap: 0; }
    .stage-inner, .theater .stage-inner { width: 100%; }
    .inspector { border-left: 0; border-top: 1px solid var(--line); }
    .inspector-head, .panel { padding-left: 0; }
  }
  @media (max-width: 1050px) {
    .episode-picker label { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
  }
  @media (max-width: 730px) {
    .topbar { position: static; grid-template-columns: minmax(0, 1fr) auto; gap: 8px 12px; }
    .episode-picker { grid-row: 2; grid-column: 1 / -1; }
    .episode-picker select { width: 100%; }
    .stage { padding-top: 14px; }
  }
  @media (max-width: 450px) {
    .top-actions { display: contents; }
    .outcome { grid-row: 2; grid-column: 2; justify-self: end; font-size: 11px; }
    .episode-picker { grid-column: 1; }
    .view-toggle { justify-self: end; }
    .transport { padding-inline: 8px; }
    .transport-row button, .transport-row select { padding-inline: 7px; }
    .transport-row, .playback, .transport-options { gap: 5px; }
  }
</style>
</head>
<body>
<header class="topbar">
  <div class="brand">
    <svg width="23" height="23" viewBox="0 0 24 24" fill="none" stroke="currentColor" aria-hidden="true">
      <circle cx="12" cy="12" r="7"/><path d="M12 1v7m0 8v7M1 12h7m8 0h7"/><circle cx="12" cy="12" r="1" fill="currentColor" stroke="none"/>
    </svg>
    <div><h1>Lost in SpaceEngine</h1><p class="eyebrow">Replay viewer</p></div>
  </div>
  <div class="episode-picker">
    <label class="eyebrow" for="episode">Episode</label>
    <select id="episode"></select>
  </div>
  <div class="top-actions">
    <span class="outcome" id="outcome" role="status"></span>
    <button class="view-toggle" id="theater" type="button" aria-pressed="false" title="Theater mode (F)">Theater</button>
  </div>
</header>
<main class="workspace" id="workspace">
  <section class="stage" aria-label="Replay and playback controls">
    <div class="stage-inner">
      <div class="stage-heading">
        <span class="eyebrow" id="record-label">Flight record</span>
        <button class="view-toggle" id="inspector-toggle" type="button" aria-controls="inspector" aria-expanded="true">Hide inspector</button>
      </div>
      <figure class="viewport" aria-label="SpaceEngine frame capture">
        <img id="frame" alt="SpaceEngine replay frame" hidden />
        <p class="frame-message" id="frame-message">No captured frames for this episode.</p>
        <figcaption class="hud" id="hud" hidden>
          <div class="eyebrow" id="hud-step"></div>
          <div class="hud-action" id="hud-action"></div>
        </figcaption>
      </figure>
      <div class="transport">
        <div class="timeline-head">
          <label class="eyebrow" for="scrubber">Timeline</label>
          <span class="timecode" id="timecode">—</span>
        </div>
        <input class="scrubber" type="range" id="scrubber" min="0" max="0" value="0" disabled />
        <div class="ticks" id="ticks" role="group" aria-label="Recorded steps"></div>
        <div class="legend" id="legend" aria-label="Step types"></div>
        <div class="transport-row">
          <div class="playback">
            <button id="prev" type="button" aria-label="Previous step" title="Previous step (Left arrow)">←</button>
            <button class="play" id="play" type="button" title="Play or pause (Space)">▶ Play</button>
            <button id="next" type="button" aria-label="Next step" title="Next step (Right arrow)">→</button>
          </div>
          <div class="transport-options">
            <select id="speed" aria-label="Playback speed" title="Playback speed (1 / 2 / 3)">
              <option value="2800">0.5×</option>
              <option value="1400" selected>1×</option>
              <option value="700">2×</option>
              <option value="350">4×</option>
            </select>
            <button class="hud-toggle" id="hud-toggle" type="button" aria-controls="hud" aria-pressed="true" title="Toggle frame overlay (H)">HUD</button>
          </div>
        </div>
      </div>
      <p class="key-guide"><kbd>Space</kbd> Play/pause · <kbd>← →</kbd> Step · <kbd>H</kbd> HUD · <kbd>F</kbd> Theater · <kbd>1 2 3</kbd> Speed</p>
    </div>
  </section>
  <aside class="inspector" id="inspector" aria-labelledby="inspector-title">
    <div class="inspector-head">
      <h2 id="inspector-title">Flight inspector</h2>
      <div class="tabs" role="tablist" aria-label="Inspector views">
        <button type="button" id="step-tab" role="tab" aria-selected="true" aria-controls="step-panel">Step &amp; Telemetry</button>
        <button type="button" id="trace-tab" role="tab" aria-selected="false" aria-controls="trace-panel" tabindex="-1">Reasoning Trace</button>
        <button type="button" id="raw-tab" role="tab" aria-selected="false" aria-controls="raw-panel" tabindex="-1">Raw JSON</button>
      </div>
    </div>
    <section class="panel" id="step-panel" role="tabpanel" aria-labelledby="step-tab" tabindex="0">
      <div class="eyebrow" id="step-kicker"></div>
      <h3 class="step-title" id="step-title"></h3>
      <span class="status" id="step-status"></span><span class="early-stop" id="early-stop" hidden>Early stop</span>
      <p class="thought" id="thought"></p>
      <section class="panel-section" id="telemetry-section">
        <h2 class="eyebrow">Frame telemetry</h2>
        <dl class="metrics" id="telemetry"></dl>
      </section>
      <details class="panel-section" id="summary-section">
        <summary>Episode summary</summary>
        <dl class="metrics" id="summary"></dl>
      </details>
    </section>
    <section class="panel" id="trace-panel" role="tabpanel" aria-labelledby="trace-tab" tabindex="0" hidden>
      <h2 class="eyebrow" id="trace-title"></h2>
      <div class="trace" id="trace"></div>
    </section>
    <section class="panel" id="raw-panel" role="tabpanel" aria-labelledby="raw-tab" tabindex="0" hidden>
      <h2 class="eyebrow" id="raw-title"></h2>
      <pre class="raw" id="raw"></pre>
      <section class="panel-section" id="response-section" hidden>
        <h2 class="eyebrow">Raw agent response</h2>
        <pre class="raw" id="response"></pre>
      </section>
    </section>
  </aside>
</main>
<script id="replay-data" type="application/json">__REPLAY_JSON__</script>
<script>
const $ = id => document.getElementById(id);
const DATA = JSON.parse($("replay-data").textContent);
const episodeSelect = $("episode");
const scrubber = $("scrubber");
const ticks = $("ticks");
const image = $("frame");
const speed = $("speed");
const playButton = $("play");
const tabs = Array.from(document.querySelectorAll('[role="tab"]'));
const stepTypes = new Map([
  ["fly", "Fly"], ["look", "Look"], ["set_fov", "FOV"], ["set_speed", "Speed"],
  ["declare_found", "Found"], ["error", "Error"], ["final", "Final"]
]);

let episode;
let frames = [];
let stepIndex = 0;
let timer = null;
let hudVisible = true;
let inspectorOpen = true;
let theater = false;

function quantity(value, unit = "") {
  return value == null ? "—" : `${value}${unit}`;
}

function cost(value) {
  return value == null ? "—" : `$${Number(value).toFixed(5)}`;
}

function stepType(frame) {
  if (frame.is_final) return "final";
  if (frame.error || frame.exec_result?.status === "error") return "error";
  const type = frame.action?.action?.toLowerCase();
  return stepTypes.has(type) ? type : "other";
}

function describeAction(frame) {
  const action = frame.action;
  if (frame.is_final) return "Final state";
  if (!action) return frame.error ? "Agent error" : "No action recorded";
  switch (action.action?.toLowerCase()) {
    case "look": return `Look · yaw ${action.yaw_deg ?? 0}° / pitch ${action.pitch_deg ?? 0}° / roll ${action.roll_deg ?? 0}°`;
    case "fly": return `Fly ${action.direction ?? "forward"} · ${action.duration_s ?? 1} s`;
    case "set_fov": return `Set FOV · ${quantity(action.fov_deg, "°")}`;
    case "set_speed": return `Set speed · ${quantity(action.ly_per_sec, " ly/s")}`;
    case "declare_found": return "Declare found";
    default: return action.action || "Unknown action";
  }
}

function stepLabel(frame, index) {
  if (frame.is_final) return "Final frame";
  const current = String((frame.step ?? index) + 1).padStart(2, "0");
  const total = String(episode.total_steps ?? frames.filter(item => !item.is_final).length).padStart(2, "0");
  return `Step ${current} / ${total}`;
}

function renderMetrics(target, rows) {
  target.replaceChildren(...rows.map(([label, value]) => {
    const row = document.createElement("div");
    row.className = "metric";
    const term = document.createElement("dt");
    const detail = document.createElement("dd");
    term.textContent = label;
    detail.textContent = value;
    row.append(term, detail);
    return row;
  }));
}

function renderSummary() {
  const report = episode?.episode || {};
  const score = report.score || {};
  const tiers = score.tiers || {};
  const spawn = report.spawn || {};
  const progress = score.progress_pct == null ? "—" : `${score.progress_pct > 0 ? "+" : ""}${score.progress_pct}%`;
  const outcome = $("outcome");
  outcome.className = "outcome";
  if (score.ok === false) {
    outcome.textContent = "Run failed";
    outcome.classList.add("failed");
  } else if (tiers.earth_viewing_distance) {
    outcome.textContent = "Earth viewing distance";
    outcome.classList.add("reached");
  } else if (tiers.inner_solar_system_2_au) {
    outcome.textContent = "Inner system";
    outcome.classList.add("reached");
  } else if (tiers.solar_system_0_01_ly) {
    outcome.textContent = "Solar system";
    outcome.classList.add("reached");
  } else if (tiers.within_0_5_ly) {
    outcome.textContent = "Within 0.5 ly";
    outcome.classList.add("reached");
  } else {
    outcome.textContent = score.progress_pct == null ? "Unscored" : `${progress} progress`;
  }
  const position = values => values?.map(value => Number(value).toFixed(6)).join(", ") ?? "—";
  $("summary-section").hidden = !episode;
  renderMetrics($("summary"), [
    ["Model", report.model || DATA.model || "—"],
    ["Seed", spawn.seed ?? "—"],
    ["Start distance to Sol", quantity(score.start_dist_ly, " ly")],
    ["Final distance to Sol", quantity(score.final_dist_ly, " ly")],
    ["Final distance in AU", quantity(score.final_dist_au, " AU")],
    ...(score.final_dist_earth_au != null ? [["Final distance to Earth", quantity(score.final_dist_earth_au, " AU")]] : []),
    ["Progress", progress],
    ["Declared found", score.declared_found == null ? "—" : score.declared_found ? "Yes" : "No"],
    ["Valid / total steps", `${episode?.valid_steps ?? "—"} / ${episode?.total_steps ?? "—"}`],
    ["Estimated API cost", cost(report.estimated_cost_usd)],
    ["Boot time", quantity(report.boot_seconds, " s")],
    ["Spawn position (ly)", position(spawn.pos_ly)],
    ["Final position (ly)", position(score.final_pos_ly)],
    ["Displacement", quantity(score.displacement_ly, " ly")]
  ]);
}

function renderTimeline() {
  scrubber.max = Math.max(0, frames.length - 1);
  scrubber.disabled = frames.length < 2;
  const presentTypes = new Set();
  ticks.replaceChildren(...frames.map((frame, index) => {
    const button = document.createElement("button");
    const type = stepType(frame);
    presentTypes.add(type);
    button.type = "button";
    button.className = `tick ${type}`;
    button.title = `${stepLabel(frame, index)} · ${describeAction(frame)}`;
    button.setAttribute("aria-label", button.title);
    button.addEventListener("click", () => seek(index));
    return button;
  }));
  const legend = $("legend");
  legend.hidden = !frames.length;
  legend.replaceChildren(...[...stepTypes, ["other", "Other"]]
    .filter(([type]) => presentTypes.has(type))
    .map(([type, label]) => {
      const item = document.createElement("span");
      item.className = type;
      item.textContent = label;
      return item;
    }));
}

function renderInspector(frame, label, action) {
  const usage = frame?.usage;
  const status = frame ? stepType(frame) : "";
  const thought = frame?.error || frame?.exec_result?.error || frame?.action?.thought || frame?.action?.reasoning;
  $("step-kicker").textContent = label;
  $("step-title").textContent = action;
  $("step-status").className = `status ${status}`;
  $("step-status").textContent = frame?.is_final ? "Final" : status === "error" ? "Error" : frame?.exec_result?.status ?? "";
  $("early-stop").hidden = !frame?.early_stop;
  $("thought").textContent = thought || (frame?.is_final ? "Last captured view before episode scoring." : "");
  $("thought").hidden = !$("thought").textContent;
  const telemetry = [
    ["Flight speed", quantity(frame?.speed_ly_s, " ly/s")],
    ["Field of view", quantity(frame?.fov_deg, "°")],
    ["Pixels changed", quantity(frame?.frame_diff_from_prev?.pct_changed, "%")],
    ["Agent latency", quantity(frame?.agent_latency_s, " s")],
    ["Estimated step cost", cost(usage?.estimated_cost)]
  ];
  if (frame?.dist_sol_ly != null) telemetry.push(["Distance to Sol", quantity(frame.dist_sol_ly, " ly")]);
  if (frame?.dist_earth_au != null) telemetry.push(["Distance to Earth", quantity(frame.dist_earth_au, " AU")]);
  if (frame?.exec_result?.approx_distance_ly != null) telemetry.push(["Approx. flight distance", quantity(frame.exec_result.approx_distance_ly, " ly")]);
  if (usage) telemetry.push(["Input / output tokens", `${usage.prompt_tokens ?? "—"} / ${usage.completion_tokens ?? "—"}`]);
  if (usage?.completion_tokens_details?.reasoning_tokens != null) telemetry.push(["Reasoning tokens", usage.completion_tokens_details.reasoning_tokens]);
  $("telemetry-section").hidden = !frame;
  renderMetrics($("telemetry"), telemetry);

  $("trace-title").textContent = label || "Reasoning trace";
  $("trace").textContent = frame?.reasoning_text || "No reasoning trace was recorded for this frame.";
  $("trace").classList.toggle("empty", !frame?.reasoning_text);
  $("raw-title").textContent = label ? `${label} · Recorded data` : "Recorded data";
  // Keep the prose trace and the raw response readable in their own sections.
  const { reasoning_text, raw_response, ...record } = frame || {};
  const response = raw_response ?? frame?.action?._raw_response;
  if (frame?.is_final) record.score = episode.episode?.score;
  $("raw").textContent = frame ? JSON.stringify(record, null, 2) : "No frame data available.";
  $("response-section").hidden = response == null || response === "";
  $("response").textContent = typeof response === "string" ? response : JSON.stringify(response, null, 2) ?? "";
}

function updateHud() {
  $("hud").hidden = !hudVisible || image.hidden;
  $("hud-toggle").setAttribute("aria-pressed", String(hudVisible));
}

function showFrame(index) {
  const lastIndex = Math.max(0, frames.length - 1);
  stepIndex = Math.max(0, Math.min(lastIndex, index));
  const frame = frames[stepIndex];
  const label = frame ? stepLabel(frame, stepIndex) : "";
  const action = frame ? describeAction(frame) : "No captured frames";
  if (frame?.frame_rel) image.src = frame.frame_rel;
  else image.removeAttribute("src");
  image.hidden = !frame?.frame_rel;
  $("frame-message").hidden = !image.hidden;
  $("frame-message").textContent = frame ? "This frame has no image path." : "No captured frames for this episode.";
  $("hud-step").textContent = label;
  $("hud-action").textContent = action;
  updateHud();

  scrubber.value = stepIndex;
  scrubber.style.setProperty("--played", `${lastIndex ? stepIndex / lastIndex * 100 : 0}%`);
  scrubber.setAttribute("aria-valuetext", label || "No frames");
  $("timecode").textContent = label || "—";
  const focusOnTick = ticks.contains(document.activeElement);
  Array.from(ticks.children).forEach((tick, i) => {
    tick.tabIndex = i === stepIndex ? 0 : -1;
    if (i === stepIndex) tick.setAttribute("aria-current", "step");
    else tick.removeAttribute("aria-current");
  });
  if (focusOnTick) ticks.children[stepIndex]?.focus({ preventScroll: true });
  $("prev").setAttribute("aria-disabled", String(stepIndex === 0));
  $("next").setAttribute("aria-disabled", String(stepIndex === lastIndex));
  playButton.disabled = frames.length < 2;
  renderInspector(frame, label, action);
}

function loadEpisode(index) {
  pause();
  episode = DATA.episodes[index];
  frames = episode?.frames ?? episode?.steps ?? [];
  const ordinal = String(index + 1).padStart(2, "0");
  $("record-label").textContent = episode ? `Flight record / ${ordinal}` : "Flight record";
  renderSummary();
  renderTimeline();
  showFrame(0);
}

function pause() {
  clearInterval(timer);
  timer = null;
  playButton.textContent = "▶ Play";
}

function seek(index) {
  pause();
  const target = Math.max(0, Math.min(frames.length - 1, index));
  if (target !== stepIndex) showFrame(target);
}

function startTimer() {
  playButton.textContent = "Ⅱ Pause";
  timer = setInterval(() => {
    showFrame(stepIndex + 1);
    if (stepIndex === frames.length - 1) pause();
  }, Number(speed.value));
}

function togglePlayback() {
  if (timer !== null) pause();
  else if (frames.length > 1) {
    if (stepIndex === frames.length - 1) showFrame(0);
    startTimer();
  }
}

function changeSpeed() {
  if (timer !== null) {
    pause();
    startTimer();
  }
}

function toggleHud() {
  hudVisible = !hudVisible;
  updateHud();
}

function updateLayout() {
  const showInspector = inspectorOpen && !theater;
  const inspector = $("inspector");
  if (!showInspector && inspector.contains(document.activeElement)) $("inspector-toggle").focus();
  inspector.hidden = !showInspector;
  $("workspace").classList.toggle("single", !showInspector);
  $("workspace").classList.toggle("theater", theater);
  $("inspector-toggle").setAttribute("aria-expanded", String(showInspector));
  $("inspector-toggle").textContent = showInspector ? "Hide inspector" : "Show inspector";
  $("theater").setAttribute("aria-pressed", String(theater));
}

function toggleTheater() {
  theater = !theater;
  updateLayout();
}

function selectTab(selected) {
  tabs.forEach(tab => {
    const active = tab === selected;
    tab.setAttribute("aria-selected", String(active));
    tab.tabIndex = active ? 0 : -1;
    $(tab.getAttribute("aria-controls")).hidden = !active;
  });
}

tabs.forEach((tab, index) => {
  tab.addEventListener("click", () => selectTab(tab));
  tab.addEventListener("keydown", event => {
    let next;
    if (event.key === "ArrowLeft") next = (index + tabs.length - 1) % tabs.length;
    else if (event.key === "ArrowRight") next = (index + 1) % tabs.length;
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = tabs.length - 1;
    else return;
    event.preventDefault();
    selectTab(tabs[next]);
    tabs[next].focus();
  });
});

DATA.episodes.forEach((item, index) => {
  episodeSelect.add(new Option(item.label || `Episode ${index + 1}`, index));
});
if (!DATA.episodes.length) {
  episodeSelect.add(new Option("No episodes", ""));
  episodeSelect.disabled = true;
}
episodeSelect.addEventListener("change", () => loadEpisode(Number(episodeSelect.value)));
scrubber.addEventListener("input", () => seek(Number(scrubber.value)));
$("prev").addEventListener("click", () => { if (stepIndex > 0) seek(stepIndex - 1); });
$("next").addEventListener("click", () => { if (stepIndex < frames.length - 1) seek(stepIndex + 1); });
playButton.addEventListener("click", togglePlayback);
speed.addEventListener("change", changeSpeed);
$("hud-toggle").addEventListener("click", toggleHud);
$("theater").addEventListener("click", toggleTheater);
$("inspector-toggle").addEventListener("click", () => {
  inspectorOpen = $("inspector").hidden;
  theater = false;
  updateLayout();
});
image.addEventListener("error", () => {
  image.hidden = true;
  $("frame-message").textContent = "This frame image could not be loaded.";
  $("frame-message").hidden = false;
  updateHud();
});

document.addEventListener("keydown", event => {
  if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey ||
      event.target.closest('input, select, textarea, [contenteditable="true"]')) return;
  const key = event.key.toLowerCase();
  if (key === " " && !event.target.closest("button, summary, a")) {
    event.preventDefault();
    if (!event.repeat) togglePlayback();
  } else if (key === "arrowleft" || key === "arrowright") {
    event.preventDefault();
    seek(stepIndex + (key === "arrowleft" ? -1 : 1));
  } else if (key === "h" && !event.repeat) toggleHud();
  else if (key === "f" && !event.repeat) toggleTheater();
  else if (["1", "2", "3"].includes(key)) {
    speed.selectedIndex = Number(key);
    changeSpeed();
  }
});

loadEpisode(0);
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
