# Lost in SpaceEngine

A closed-loop **1920x1080 3D celestial navigation benchmark** for vision-language models running inside [SpaceEngine](https://spaceengine.org/).

Agents spawn at a seeded 3D coordinate several light-years from Earth, facing a random orientation, with **all HUD text, star labels, orbits, constellation overlays, search dialogs, and GoTo hotkeys disabled**. Using only raw screenshots and 6-DOF camera/flight actions, they must navigate back to Earth.

- **Interactive Replay Viewer (GitHub Pages):** [luaufan.github.io/lost-in-spaceengine](https://luaufan.github.io/lost-in-spaceengine/)
- **Full Machine-Readable Results:** [`results/leaderboard.json`](results/leaderboard.json) · **Vendor Pricing Table:** [`config/vendor_pricing.json`](config/vendor_pricing.json)

---

## Leaderboard (`v0.2` — `medium`: 3.0–8.0 ly, seeds `100–104`, 50 steps)

All models ran on the same 5 deterministic spawns (`mean start = 6.357 ly`, `reasoning_effort=high`, `earth_view_au=0.05`, `concurrency=5`). Click any model for its full per-seed breakdown, token/latency stats, and anomaly flags.

| Model | Earth View (`<= 0.05 AU`) | `< 2 AU` | `< 0.5 ly` | Mean Final Dist | Best Earth Dist | Mean Progress (mean ± SE) | Valid Steps | Official Vendor Cost\* | Wall Clock |
| --- | :---: | :---: | :---: | ---: | ---: | ---: | ---: | ---: | ---: |
| [**`gpt-6.2-sol`**](reports/gpt-6.2-sol.md) | **3 / 5** | **5 / 5** | **5 / 5** | **`0.0000 ly`** | **`0.0023 AU`** | **`+100.00% ± 0.00%`** | 99.5% | `$2.58` | `29.3 m` |
| [**`gpt-6.1-terra`**](reports/gpt-6.1-terra.md) | 0 / 5 | 0 / 5 | 0 / 5 | `6.6010 ly` | `275,890 AU` | `-6.36% ± 15.09%` | 99.6% | `$1.46` | `22.2 m` |
| [**`grok-4.7`**](reports/grok-4.7.md) | 0 / 5 | 0 / 5 | 0 / 5 | `9.2926 ly` | `446,607 AU` | `-59.44% ± 34.95%` | 100.0% | `$4.95` | `34.8 m` |
| [**`qwen-4-35b-a3b`**](reports/qwen-4-35b-a3b.md) | 0 / 5 | 0 / 5 | 0 / 5 | `10.4629 ly` | `300,699 AU` | `-107.18% ± 106.36%` | 97.2% | `$0.14` | `20.8 m` |
| [**`google-gemma-4-31b-instruct`**](reports/google-gemma-4-31b-instruct.md) | 0 / 5 | 0 / 5 | 0 / 5 | `10.9883 ly` | `352,899 AU` | `-74.38% ± 41.72%` | 98.4% | `$0.25` | `38.0 m` |
| [**`claude-haiku-5.5`**](reports/claude-haiku-5.5.md) | 0 / 5 | 0 / 5 | 0 / 5 | `11.2179 ly` | `274,480 AU` | `-96.22% ± 55.34%` | 91.6% | `$0.14` | `24.5 m` |
| [**`claude-opus-5.5`**](reports/claude-opus-5.5.md) | 0 / 5 | 0 / 5 | 0 / 5 | `11.2548 ly` | `275,459 AU` | `-71.07% ± 19.34%` | 95.6% | `$9.05` | `100.2 m` |
| [**`claude-sonnet-5-5`**](reports/claude-sonnet-5-5.md) | 0 / 5 | 0 / 5 | 0 / 5 | `14.1156 ly` | `504,027 AU` | `-152.57% ± 81.15%` | 100.0% | `$3.08` | `21.2 m` |

*\*Costs normalized to official vendor standard-tier API list prices as of `2026-12-30` from exact recorded token counts (`config/vendor_pricing.json`).*

**Key finding:** `gpt-6.2-sol` reached the inner Solar System on **5 / 5** seeds (`0.0023 AU` / `344,000 km` from Earth on `seed 103`, closer than the Moon) by flying lateral parallax baselines to isolate Sol from distant bright giants, while the other 7 models hunted bright stars visually without parallax triangulation and drifted away.

---

## Architecture & Guarantees

Because SpaceEngine `0.991` is a real-time 3D GPU simulator rather than a container/CLI task suite, this repo uses a thin custom async runner with standard eval boundaries:

- **Single-GPU async multiplexing (`--concurrency 5`):** Boots one SpaceEngine process (~2.8 GB VRAM) and interleaves `N` concurrent `asyncio` episodes behind exact 128-bit `GotoLocation` render slots (~1 s each).
- **Multi-scale `v0.3` flight & compound turns:** Supports direct distance flight (`au`, `ly`, `kly`, `mly`) without speed-throttling loops, compound turns (up to 4 sub-actions per LLM call), selectable goal zones (`--goal-tier inner_solar_system|earth|solar_system`), 75 s per-attempt HTTP timeouts, visually-lossless JPEG API uploads (`--image-format jpeg --jpeg-quality 92`), and multi-scale presets: `easy` (`0.5–2 ly`), `medium` (`3–8 ly`), `hard` (`15–30 ly`), `local_bubble` (`70–110 ly`), `galactic` (`15–35 kly`), and `intergalactic` (`500–700 Mly`).
- **Anti-cheat lockdown & deterministic scoring:** Isolated `-paths=` profile, allowlist-only `keys.cfg` (zero search/GoTo/labels/orbits), frozen epoch (`2026-03-04 13:55:12.75 UTC`), and exact 128-bit ground-truth distance to Sol (`0, 0, 0`) and Earth (`0.99257 AU`).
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

# 3. Run a 5x50 async benchmark with live-watch dashboard
export OPENAI_API_KEY="your-key"
python3 se_bench.py run \
  --agent openai --model gpt-6.2-sol \
  --episodes 5 --concurrency 5 --max-steps 50 \
  --earth-view-au 0.05 --watch-port 8766

# 4. Watch, resume, replay, or re-score offline
python3 se_bench.py watch runs/<run_id> --port 8766
python3 se_bench.py run --agent openai --model gpt-6.2-sol --resume runs/<run_id> --retry-failed
python3 se_bench.py replay runs/<run_id> --serve 8765
python3 se_bench.py rescore runs/<run_id>
```

---

## License

MIT — see [`LICENSE`](LICENSE). SpaceEngine is proprietary software by Cosmographic Software LLC and is not bundled with this repository.
