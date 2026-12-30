"""Read-only live-watching HTTP dashboard for monitoring active Lost in SpaceEngine runs."""

from __future__ import annotations

import http.server
import json
import pathlib
import threading
import urllib.parse
from typing import Any, Optional


def collect_watch_state(batch_dir: pathlib.Path) -> dict[str, Any]:
    """Read-only snapshot of live_status.json, recent events.jsonl, and latest episode frames/steps."""
    live_path = batch_dir / "live_status.json"
    live = json.loads(live_path.read_text(encoding="utf-8")) if live_path.exists() else {}

    events_path = batch_dir / "events.jsonl"
    events: list[dict[str, Any]] = []
    if events_path.exists():
        lines = events_path.read_text(encoding="utf-8", errors="replace").splitlines()
        for line in lines[-60:]:
            if not line.strip():
                continue
            try:
                events.append(json.loads(line))
            except Exception:
                pass

    episodes: list[dict[str, Any]] = []
    if batch_dir.exists():
        for ep_dir in sorted(p for p in batch_dir.iterdir() if p.is_dir() and p.name.startswith("ep_")):
            ep_json = ep_dir / "episode.json"
            actions_path = ep_dir / "actions.jsonl"
            frames_dir = ep_dir / "frames"

            ep_meta = {}
            if ep_json.exists():
                try:
                    ep_meta = json.loads(ep_json.read_text(encoding="utf-8"))
                except Exception:
                    pass

            last_step: dict[str, Any] = {}
            step_count = 0
            if actions_path.exists():
                alines = [l for l in actions_path.read_text(encoding="utf-8", errors="replace").splitlines() if l.strip()]
                step_count = len(alines)
                if alines:
                    try:
                        last_step = json.loads(alines[-1])
                    except Exception:
                        pass

            latest_frame: Optional[str] = None
            if frames_dir.exists():
                imgs = sorted(frames_dir.glob("*.png"))
                if imgs:
                    latest_frame = f"{ep_dir.name}/frames/{imgs[-1].name}"

            act = last_step.get("action") or {}
            score = ep_meta.get("score") or {}
            episodes.append(
                {
                    "id": ep_dir.name,
                    "status": ep_meta.get("status") or ("completed" if ep_json.exists() else "running"),
                    "step_count": step_count,
                    "latest_frame": latest_frame,
                    "dist_sol_ly": score.get("final_dist_ly") if ep_json.exists() else last_step.get("dist_sol_ly"),
                    "dist_earth_au": score.get("final_dist_earth_au") if ep_json.exists() else last_step.get("dist_earth_au"),
                    "progress_pct": score.get("progress_pct"),
                    "early_stop": score.get("early_stop_reason") or last_step.get("early_stop"),
                    "last_action": act.get("action"),
                    "last_thought": (act.get("thought") or act.get("reasoning") or last_step.get("error") or "")[:180],
                    "latency_s": last_step.get("agent_latency_s"),
                }
            )

    return {
        "batch_dir": str(batch_dir),
        "live": live,
        "episodes": episodes,
        "events": events[-30:],
    }


WATCH_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Lost in SpaceEngine — Live Watch</title>
<style>
  :root { --bg:#0d1016; --panel:#141923; --border:#252d3d; --text:#e5eaf2; --muted:#8e99ad; --accent:#e0a458; --ok:#52c48a; --warn:#e06c75; }
  * { box-sizing:border-box; }
  body { margin:0; font-family:system-ui,-apple-system,sans-serif; background:var(--bg); color:var(--text); }
  header { display:flex; flex-wrap:wrap; gap:14px; align-items:center; justify-content:space-between; padding:12px 18px; background:var(--panel); border-bottom:1px solid var(--border); position:sticky; top:0; z-index:10; }
  .title { font-weight:700; font-size:15px; letter-spacing:.02em; }
  .badge { display:inline-block; padding:2px 8px; border-radius:999px; font-size:11px; font-weight:600; text-transform:uppercase; background:#232b3b; color:var(--accent); }
  .badge.completed { color:var(--ok); }
  .badge.interrupted, .badge.infra_error { color:var(--warn); }
  .stats { display:flex; gap:16px; flex-wrap:wrap; font-size:12px; color:var(--muted); }
  .stats b { color:var(--text); }
  main { padding:16px; max-width:1680px; margin:0 auto; }
  .grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(360px,1fr)); gap:14px; }
  .card { background:var(--panel); border:1px solid var(--border); border-radius:10px; overflow:hidden; display:flex; flex-direction:column; }
  .card-head { display:flex; justify-content:space-between; align-items:center; padding:8px 12px; border-bottom:1px solid var(--border); font-size:12px; }
  .frame-wrap { aspect-ratio:16/9; background:#05070b; display:flex; align-items:center; justify-content:center; overflow:hidden; }
  .frame-wrap img { width:100%; height:100%; object-fit:cover; display:block; }
  .card-body { padding:10px 12px; font-size:12px; display:flex; flex-direction:column; gap:6px; }
  .meta-row { display:flex; justify-content:space-between; color:var(--muted); gap:8px; }
  .meta-row b { color:var(--text); }
  .thought { color:#c7d0df; font-size:11.5px; line-height:1.4; min-height:2.8em; background:#0f131c; padding:6px 8px; border-radius:6px; border:1px solid #1d2433; }
  .events { margin-top:18px; background:var(--panel); border:1px solid var(--border); border-radius:10px; padding:12px; }
  .events h3 { margin:0 0 8px 0; font-size:12px; text-transform:uppercase; letter-spacing:.05em; color:var(--muted); }
  .ev-list { font-family:ui-monospace,SFMono-Regular,monospace; font-size:11.5px; max-height:220px; overflow:auto; display:flex; flex-direction:column-reverse; gap:4px; color:#b8c3d6; }
</style>
</head>
<body>
<header>
  <div><span class="title">Lost in SpaceEngine · Live Watch</span> <span id="stateBadge" class="badge">connecting</span></div>
  <div class="stats" id="topStats">Loading live_status.json...</div>
</header>
<main>
  <div class="grid" id="epGrid"></div>
  <section class="events">
    <h3>Live Event Stream (events.jsonl)</h3>
    <div class="ev-list" id="evList"></div>
  </section>
</main>
<script>
const fmtNum = (v, d=3) => (v === null || v === undefined) ? '—' : Number(v).toFixed(d);
const esc = s => String(s || '').replace(/[&<>]/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;'}[ch]));
const cardMap = new Map();

function ensureCard(epId) {
  if (cardMap.has(epId)) return cardMap.get(epId);
  const el = document.createElement('div');
  el.className = 'card';
  el.innerHTML =
    `<div class="card-head"><b class="ep-id"></b><span class="badge ep-status"></span></div>` +
    `<div class="frame-wrap"><span class="placeholder" style="color:#667">Waiting for first frame…</span><img class="ep-img" style="display:none" alt=""></div>` +
    `<div class="card-body">` +
      `<div class="meta-row ep-meta1"></div>` +
      `<div class="meta-row ep-meta2"></div>` +
      `<div class="thought ep-thought"></div>` +
    `</div>`;
  document.getElementById('epGrid').appendChild(el);
  cardMap.set(epId, el);
  return el;
}

async function refresh() {
  try {
    const r = await fetch('/api/state', { cache: 'no-store' });
    const data = await r.json();
    const live = data.live || {};
    const c = live.counts || {};
    const st = live.state || 'waiting';
    const sb = document.getElementById('stateBadge');
    sb.textContent = st;
    sb.className = 'badge ' + st;
    document.getElementById('topStats').innerHTML =
      `<span>Run: <b>${esc(live.run_id || '—')}</b></span>` +
      `<span>Done: <b>${c.completed ?? 0}/${c.total ?? data.episodes.length}</b></span>` +
      `<span>In-flight: <b>${c.in_flight ?? 0}</b></span>` +
      `<span>Infra err: <b>${c.infra_error ?? 0}</b></span>` +
      `<span>Spend: <b>$${fmtNum(live.cost_usd_so_far ?? 0, 4)}</b></span>` +
      `<span>Elapsed: <b>${fmtNum((live.elapsed_seconds ?? 0)/60, 1)}m</b></span>` +
      `<span>ETA: <b>${live.eta_seconds ? fmtNum(live.eta_seconds/60, 1)+'m' : '—'}</b></span>`;

    for (const ep of (data.episodes || [])) {
      const card = ensureCard(ep.id);
      card.querySelector('.ep-id').textContent = ep.id;
      const badge = card.querySelector('.ep-status');
      badge.textContent = ep.early_stop || ep.status;
      badge.className = 'badge ep-status ' + (ep.status || '');
      card.querySelector('.ep-meta1').innerHTML =
        `<span>Step: <b>${ep.step_count}</b></span><span>Action: <b>${esc(ep.last_action || '—')}</b></span><span>Lat: <b>${ep.latency_s != null ? fmtNum(ep.latency_s,1)+'s' : '—'}</b></span>`;
      card.querySelector('.ep-meta2').innerHTML =
        `<span>Sol: <b>${ep.dist_sol_ly != null ? fmtNum(ep.dist_sol_ly,4)+' ly' : '—'}</b></span><span>Earth: <b>${ep.dist_earth_au != null ? fmtNum(ep.dist_earth_au,1)+' AU' : '—'}</b></span><span>Prog: <b>${ep.progress_pct != null ? fmtNum(ep.progress_pct,1)+'%' : '—'}</b></span>`;
      card.querySelector('.ep-thought').textContent = ep.last_thought || 'Awaiting model response…';

      if (ep.latest_frame) {
        const img = card.querySelector('.ep-img');
        if (img.dataset.frame !== ep.latest_frame) {
          img.dataset.frame = ep.latest_frame;
          const nextUrl = `/frames/${ep.latest_frame}`;
          const pre = new Image();
          pre.onload = () => {
            img.src = nextUrl;
            img.alt = ep.id;
            img.style.display = 'block';
            const ph = card.querySelector('.placeholder');
            if (ph) ph.style.display = 'none';
          };
          pre.src = nextUrl;
        }
      }
    }

    const evList = document.getElementById('evList');
    evList.innerHTML = (data.events || []).map(ev => {
      const t = (ev.timestamp_utc || '').slice(11, 19);
      return `<div>[${t}] <b>${esc(ev.event)}</b> seed=${ev.seed ?? '—'} step=${ev.step_index ?? '—'} action=${esc(ev.action ?? '—')} sol=${ev.dist_sol_ly ?? '—'} cost=$${fmtNum(ev.cost_usd_so_far ?? 0, 4)}</div>`;
    }).join('');
  } catch (e) {}
}
refresh();
setInterval(refresh, 1500);
</script>
</body>
</html>
"""


def _make_handler(batch_dir: pathlib.Path):
    root = batch_dir.resolve()

    class WatchHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path in ("/", "/index.html"):
                body = WATCH_HTML.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if parsed.path == "/api/state":
                body = json.dumps(collect_watch_state(root)).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if parsed.path.startswith("/frames/"):
                rel = parsed.path[len("/frames/") :]
                target = (root / rel).resolve()
                if root in target.parents and target.is_file() and target.suffix.lower() in (".png", ".jpg", ".jpeg"):
                    data = target.read_bytes()
                    ctype = "image/png" if target.suffix.lower() == ".png" else "image/jpeg"
                    self.send_response(200)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
            self.send_error(404)

    return WatchHandler


def start_watch_server_background(batch_dir: pathlib.Path, port: int, host: str = "127.0.0.1") -> http.server.ThreadingHTTPServer:
    srv = http.server.ThreadingHTTPServer((host, port), _make_handler(batch_dir))
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    return srv


def serve_watch_foreground(batch_dir: pathlib.Path, port: int = 8766, host: str = "127.0.0.1") -> None:
    srv = http.server.ThreadingHTTPServer((host, port), _make_handler(batch_dir))
    print(f"Live-watching {batch_dir} at http://{host}:{port}/ (Ctrl+C to stop)", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
