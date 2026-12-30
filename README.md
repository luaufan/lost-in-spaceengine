# Lost in SpaceEngine

A closed-loop **1920x1080 3D celestial navigation benchmark** for vision-language models running inside [SpaceEngine](https://spaceengine.org/).

Agents spawn at a seeded 3D coordinate several light-years from Earth, facing a random orientation, with **all HUD text, star labels, orbits, constellation overlays, search dialogs, and GoTo hotkeys disabled**. Using only raw screenshots and multi-scale 6-DOF flight/camera controls in a real multi-turn conversation, they must navigate back to Earth and frame a clear view of it (`>= 10%` of vertical FOV, Sun `>= 15°` off-axis so glare does not block it).

- **Interactive Replay Viewer (GitHub Pages):** [luaufan.github.io/lost-in-spaceengine](https://luaufan.github.io/lost-in-spaceengine/)
- **Full Machine-Readable Results:** [`results/leaderboard.json`](results/leaderboard.json) · **Vendor Pricing Table:** [`config/vendor_pricing.json`](config/vendor_pricing.json)

---

## Leaderboard (`v0.3.2` — Multi-Turn `earth_photo`, `medium`: 3.0–8.0 ly, seeds `100–104`, 50 steps)

All models ran on the same 5 deterministic spawns (`mean start = 6.357 ly`, `reasoning_effort=high`, `goal_tier=earth_photo`, `cache_window=15`, `concurrency=5`). Click any model for its full per-seed breakdown, token/cache/latency stats, and anomaly flags.

| Model | Earth Photo (`>=10%` FOV) | `< 2 AU` | Median Steps | Best Earth Dist | Cache Hit | Valid Steps | Official Vendor Cost\* | Wall Clock |
| --- | :---: | :---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [**`gpt-6.2-sol`**](reports/gpt-6.2-sol.md) | **5 / 5** | **5 / 5** | **19** | `0.02631 AU` | `81.6%` | `100.0%` | **`$1.23`** | **`12.2 m`** |
| [**`gpt-6.2-astra`**](reports/gpt-6.2-astra.md) | **4 / 5** | **4 / 5** | **19** | **`0.00108 AU`** (`161k km`) | **`86.3%`** | `95.8%` | `$4.07` | `22.5 m` |
| [**`gpt-6.1-terra`**](reports/gpt-6.1-terra.md) | 0 / 5 | **1 / 5** | 49 | `1.34539 AU` | `58.7%` | `100.0%` | `$3.54` | `25.8 m` |
| [**`claude-opus-5.5`**](reports/claude-opus-5.5.md)\*\* | 0 / 5 | 0 / 5 | 50 | `297,315 AU` | `38.9%` | `70.0%` | `$11.84` | `40.3 m` |
| [**`claude-sonnet-5-5`**](reports/claude-sonnet-5-5.md) | 0 / 5 | 0 / 5 | 50 | `1,046,783 AU` | `37.4%` | `96.8%` | `$10.95` | `39.7 m` |

*\*Costs normalized to official vendor standard-tier API list prices as of `2026-12-30` from exact recorded token counts including cached reads (`config/vendor_pricing.json`).*
*\*\*`claude-opus-5.5` experienced `70/250` (`28.0%`) upstream gateway infra-error steps (see [its report](reports/claude-opus-5.5.md)).*

**Key findings:**
- **Real multi-turn visual memory + compound turns transformed speed and accuracy:** `gpt-6.2-sol` went **5/5** on the strict `earth_photo` goal in **`12.2 min`** (median `19` steps, `$1.23` official vendor cost, `81.6%` cache hit), `gpt-6.2-astra` hit **4/5** down to **`0.00108 AU` (`161,500 km`, filling `10%` of the unzoomed 45° FOV)** with `86.3%` cache hit, and `gpt-6.1-terra` reached the inner Solar System (`1.35 AU` on `seed 103`).

---

## Architecture & Guarantees

Because SpaceEngine `0.991` is a real-time 3D GPU simulator rather than a container/CLI task suite, this repo uses a thin custom async runner with standard eval boundaries:

- **Single-GPU async multiplexing (`--concurrency 5`):** Boots one SpaceEngine process (~2.8 GB VRAM) and interleaves `N` concurrent `asyncio` episodes behind exact 128-bit `GotoLocation` render slots (~1 s each).
- **Real multi-turn history & checkpoint caching (`--cache-window 15`):** Preserves the actual conversation thread and prior frames so models can visually compare parallax across turns with `80%+` prefix cache hits, compacting cleanly at window boundaries to stay under long-context price cliffs.
- **Multi-scale `v0.3` flight, compound turns & `earth_photo` goal:** Direct distance flight (`au`, `ly`, `kly`, `mly`), compound turns (up to 4 sub-actions per LLM call), exact 3D `earth_photo` win check (in frame, `>= 10%` vertical FOV, Sun `>= 15°` off-axis), 75 s per-attempt HTTP timeouts, visually-lossless JPEG API uploads (`q=92`), and presets from `easy` (`0.5–2 ly`) to `local_bubble` (`70–110 ly`), `galactic` (`15–35 kly`), and `intergalactic` (`500–700 Mly`).
- **Observability, resume & offline re-scoring:** Emits `manifest.json`, flushed `events.jsonl`, atomic `live_status.json`, per-episode `actions.jsonl` + `replay.html`, and `report.md` with anomaly flags. Supports `SIGINT`/`SIGTERM` graceful interrupts, `--resume`, `--max-cost-usd`, `--stuck-threshold`, live-watch web UI (`--watch-port` / `se_bench.py watch`), and zero-API-cost `se_bench.py rescore`.

---

## Setup & Quick Start (Linux + NVIDIA + Steam Proton)

Requires a licensed Steam copy of **SpaceEngine `0.991`** (Steam running with Proton enabled), NVIDIA GPU, `ffmpeg`, `xwininfo`, `libX11`, `libXtst`, and Python `>= 3.10`.

```bash
pip install -r requirements.txt
./scripts/setup_linux_deps.sh
```

```bash
# 1. Preflight check (zero API spend, does not boot SpaceEngine)
python3 se_bench.py run --agent random --dry-run

# 2. Deterministic 5-step smoke test ($0)
python3 se_bench.py smoke --seed 42

# 3. Run a 5x50 multi-turn async benchmark with live-watch dashboard
export OPENAI_API_KEY="your-key"
python3 se_bench.py run \
  --agent openai --model gpt-6.2-sol \
  --episodes 5 --concurrency 5 --max-steps 50 \
  --goal-tier earth_photo --cache-window 15 --watch-port 8766

# 4. Watch, resume, replay, render smooth 1080p MP4, or re-score offline
python3 se_bench.py watch runs/<run_id> --port 8766
python3 se_bench.py run --agent openai --model gpt-6.2-sol --resume runs/<run_id> --retry-failed
python3 se_bench.py replay runs/<run_id> --serve 8765
python3 se_bench.py video runs/<run_id>/ep_00_seed100 --fps 30 --duration 18
python3 se_bench.py rescore runs/<run_id>
```

---

## License

MIT — see [`LICENSE`](LICENSE). SpaceEngine is proprietary software by Cosmographic Software LLC and is not bundled with this repository.
