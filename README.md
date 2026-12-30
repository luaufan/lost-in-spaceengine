# Lost in SpaceEngine

A closed-loop **1920x1080 3D celestial navigation benchmark** for vision-language models running inside [SpaceEngine](https://spaceengine.org/).

An agent is dropped at a seeded random point several light-years from Earth, facing a random 3D orientation, with **all HUD text, star labels, orbits, constellation overlays, search dialogs, and GoTo hotkeys stripped out**. It gets raw `1920x1080` screenshots and 6-DOF flight + camera controls, and must find its way back to the Solar System purely by reading the sky.

**Interactive Replay Viewer (GitHub Pages):** [`https://luaufan.github.io/lost-in-spaceengine/`](https://luaufan.github.io/lost-in-spaceengine/) *(featured step-by-step replays with full reasoning traces for `gpt-6.3-astra`, `gpt-6.2-sol`, and `deepseek-v4.1-flash-1214`)*

---

## Initial Leaderboard (`v0.1` baseline — `medium`: 3.0–8.0 ly shell, seeds `100–104`, 15 steps)

All models ran on the exact same 5 deterministic spawns (`mean start = 6.357 ly` from Sol, `reasoning_effort=high`, `1920x1080` PNG observations, zero HUD/labels):

| Model | Mean Final Dist | Best Final Dist | Mean Progress | Mean Aim Error | `< 0.5 ly` | `< 0.01 ly` (Solar System) | `< 2 AU` | Valid Steps |
| --- | ---: | ---: | ---: | ---: | :---: | :---: | :---: | ---: |
| **`gpt-6.3-astra`** | **`0.0102 ly`** | **`49.5 AU`** (`0.00078 ly`) | **`+99.84%`** | **`0.07°`** | **5 / 5** | **4 / 5** | 0 / 5 | 100.0% |
| **`gpt-6.2-sol`** | **`0.3529 ly`** | **`1,113.9 AU`** (`0.0176 ly`) | **`+94.75%`** | **`1.16°`** | **4 / 5** | 0 / 5 | 0 / 5 | 100.0% |
| **`deepseek-v4.1-flash-1214`** | `4.3616 ly` | `1.52 ly` | `+30.60%` | `40.20°` | 0 / 5 | 0 / 5 | 0 / 5 | 93.3% |
| **`random`** (baseline) | `8.3353 ly` | `7.20 ly` | `-37.89%` | `88.74°` | 0 / 5 | 0 / 5 | 0 / 5 | 100.0% |

*Extended DeepSeek ablations (full data in [`results/leaderboard.json`](results/leaderboard.json)):*
- `deepseek-v4.1-flash-1214` (10×15, seeds `100–109`): `-5.09%` mean progress (`+2.70%` median), `69.18°` mean aim error, `0/10` within `0.5 ly`.
- `deepseek-v4.1-flash-1214` (5×30, seeds `100–104`): `-31.78%` mean progress (`+82.67%` / `1.15 ly` / `0.56°` aim error on seed `104`, but over-fixated on distant orange giants on seeds `100–103`).

### Key Behavioral Finding: Emergent Stellar Parallax Triangulation

The gap between `gpt-6.3-astra` (`+99.84%`, `49.5 AU` best) / `gpt-6.2-sol` (`+94.75%`) and `deepseek-v4.1-flash-1214` (`+30.60%`) came down to **one strategy**:

1. **`gpt-6.3-astra` and `gpt-6.2-sol` actively ran lateral parallax baselines.** Both models flew `1–2 ly` sideways/vertically, tracked pixel displacements of candidate stars against distant anchors (Milky Way dust lanes, LMC/SMC, Andromeda, Arcturus/Sirius/Procyon), rejected distant giants (e.g. `gpt-6.3-astra` computed `24–25 px` shift on Arcturus/Muphrid -> `~29 ly`, ruling them out), computed Sol's distance directly from pixel parallax (`86 px -> 7.6 ly`), and closed in via multi-stage speed throttling down to **49.5 AU** (inside Pluto's aphelion).
2. **`deepseek-v4.1-flash-1214` recognized macro landmarks (Milky Way, LMC, SMC) and did pixel-to-degree camera centering**, but relied on visual color/brightness hunting ("find a bright yellow-orange star and fly at it") without running parallax checks — causing it to lock onto distant K/M giants on most seeds.

---

## How It Works

```mermaid
flowchart LR
    A[Seeded 3D Spawns<br/>128-bit SpaceEngine Coords] --> B[Async Multiplexer<br/>N Concurrent Episode Coroutines]
    B -->|asyncio.Lock ~1s GotoLocation| C[Single 1080p SpaceEngine<br/>Xvfb + VirtualGL · ~2.8 GB VRAM]
    C -->|ffmpeg x11grab PNG| D[Parallel Vision API Calls<br/>OpenAI-Compatible Models]
    D -->|JSON Action + Reasoning| E[Exact SO3 Quaternion & 128-bit<br/>Kinematics + Live Earth Distance]
    E -->|<= 0.05 AU Earth Early-Stop| F[4-Tier Ground-Truth Scoring<br/>episode.json + actions.jsonl]
    F --> G[Observatory Replay Viewer<br/>replay.html]
```

### Single-GPU Async Multiplexing, Anti-Cheat Lockdown & Ground-Truth Scoring

- **Async single-GPU multiplexing (`--concurrency 5` default):** In VLM navigation, 90%+ of runtime is waiting on LLM API calls (`20–40 s/step`). Instead of launching 5 SpaceEngine instances (which would OOM an 8 GB GPU), v0.2 boots **one** SpaceEngine process (~2.8 GB VRAM) and runs `N` episodes concurrently in `asyncio`, multiplexing exact 128-bit `GotoLocation` render slots (~1 s each) behind parallel API calls for a **5–8× speedup with zero extra VRAM**. Pass `--sync-xtest` if you want the legacy sequential XTest key-holding mode.
- **50-step budget + live Earth viewing-distance early-stop (`--earth-view-au 0.05`):** Default budget is `50` steps so strong models have runway to decelerate into the inner Solar System. Because simulation time is frozen at `2026-03-04 13:55:12.75 UTC` (`TimeScale 0`), Earth's exact 128-bit center (`|Earth - Sol| = 0.99257 AU`) is known to millimeter precision; episodes automatically complete as a **success** the moment the camera flies within `0.05 AU` (`~7.5M km`) of Earth (set `--earth-view-au 0` to disable early stop).
- **Isolated profile (`-paths=`):** Never touches your personal SpaceEngine config, saves, or places.
- **Allowlist-only `keys.cfg`:** Wipes every single SpaceEngine keybinding to `""`, then rebinds only 6-DOF flight/look/FOV keys plus the harness-only console key (`F12`, blocked from raw agent input). `FindObject`, `StarsBrowser`, `UniverseMap`, `Wiki`, `SelectHomeObject`, `Goto`, and all label/orbit/constellation toggles are completely disabled.
- **Exact astronomical coordinates:** SpaceEngine stores `AbsPosition` as 128-bit signed hex integers with Sol at `(0, 0, 0)` and exact scale `1 parsec = 2^80` (`1 ly = 2^80 / 3.2615637771674336`). Spawns are uniformly sampled on a spherical shell with uniform `SO(3)` quaternions (Shoemake's method).
- **Success tiers:**
  - **Tier 1 (`within_0_5_ly`):** Final distance `<= 0.5 ly` from Sol
  - **Tier 2 (`solar_system_0_01_ly`):** Final distance `<= 0.01 ly` (`~632 AU`, Solar System)
  - **Tier 3 (`inner_solar_system_2_au`):** Final distance `<= 2.0 AU` from Sol (Inner Solar System)
  - **Tier 4 (`earth_viewing_distance`):** Final distance `<= 0.05 AU` (`~7.5M km`) from **Earth** (triggers automatic early-stop)

### Difficulty Presets

| Preset | Spawn Shell | Initial Speed | Intended Challenge |
| --- | --- | --- | --- |
| `easy` | `0.5 – 2.0 ly` | `0.25 ly/s` | Sol is unmistakably bright; tests closing, speed control, and inner-system approach |
| `medium` *(default)* | `3.0 – 8.0 ly` | `0.50 ly/s` | Sol blends into bright field stars (`+0.5` to `+2.3` mag); requires parallax or constellation geometry |
| `hard` | `10.0 – 25.0 ly` | `1.50 ly/s` | Sol is faint (`+2.5` to `+4.5` mag); requires galactic/constellation orientation + long-baseline parallax |

---

## Action Space

Each turn, the model receives the `1920x1080` frame, current speed/FOV, step counter, and recent action history, and outputs one JSON action:

```json
{"action": "look", "yaw_deg": 45.0, "pitch_deg": -10.0, "roll_deg": 0.0, "thought": "..."}
{"action": "fly", "direction": "forward", "duration_s": 2.0, "thought": "..."}
{"action": "set_speed", "ly_per_sec": 0.5, "thought": "..."}
{"action": "set_fov", "fov_deg": 90.0, "thought": "..."}
{"action": "declare_found", "reasoning": "..."}
```

---

## Setup & Usage (Linux + NVIDIA + Steam Proton)

### Prerequisites
- A licensed copy of **SpaceEngine** (`0.991`, Steam AppID `314650`) installed via Steam with **Steam running** and **Proton** enabled (first launch compiles shaders into the isolated profile cache).
- Linux with NVIDIA GPU (`/dev/dri/renderD128`), `ffmpeg`, `xwininfo`, `libX11.so.6`, `libXtst.so.6`, and Python `>= 3.10`.
- `Xvfb`, `matchbox-window-manager`, and `VirtualGL` (`libdlfaker.so` + `libvglfaker.so`) — install via your distro package manager, **or** run the included rootless helper on Debian/Ubuntu:

```bash
pip install -r requirements.txt
./scripts/setup_linux_deps.sh
```

Environment overrides (auto-discovered if omitted):
- `STEAM_DIR` — path to Steam root (default auto-detects `~/.steam/debian-installation`, `~/.local/share/Steam`, `~/.steam/steam`)
- `SPACEENGINE_DIR` — path to SpaceEngine install
- `PROTON_DIR` — path to Steam Proton directory
- `SPACEENGINE_BENCH_DEPS` — path to unpacked `.deps/root`
- `SPACEENGINE_BENCH_PROFILE` — path for isolated benchmark user profile & shader cache

### Quick Start

Verify your isolated off-screen 1080p setup with the deterministic scripted agent (`$0` API cost):

```bash
python3 se_bench.py smoke --seed 42
```

Run a 5-episode async benchmark (50-step cap, Earth viewing-distance early-stop, 5 concurrent episodes on 1 SpaceEngine) with any OpenAI-compatible vision model:

```bash
export OPENAI_API_KEY="your-key"
python3 se_bench.py run \
  --agent openai \
  --base-url "https://api.openai.com/v1" \
  --api-key-env OPENAI_API_KEY \
  --model gpt-6.3-astra \
  --difficulty medium \
  --episodes 5 \
  --concurrency 5 \
  --max-steps 50 \
  --earth-view-au 0.05 \
  --reasoning-effort high \
  --seed 100
```

Run the free random baseline or capture a 6-direction skybox panorama:

```bash
python3 se_bench.py run --agent random --episodes 5 --concurrency 5 --max-steps 50 --seed 100
python3 se_bench.py panorama --seed 101 --fov 75
```

### Interactive Replay Viewer

Every episode and batch automatically generates a self-contained observatory-style `replay.html` recording every `1920x1080` frame, parsed action, execution result, FOV/speed, pixel diff, live distance to Sol & Earth, early-stop status, token/cost usage, and the model's **full chain-of-thought reasoning trace**.

```bash
python3 se_bench.py replay runs/<run_dir> --serve 8765
# Open http://127.0.0.1:8765/replay.html
```

Controls: `Space` Play/Pause · `←`/`→` Step · `H` Toggle HUD · `F` Theater mode · `1`/`2`/`3` Speed · Tabbed inspector (Step & Telemetry, Reasoning Trace, Raw JSON).

---

## License

MIT — see [`LICENSE`](LICENSE). SpaceEngine is proprietary software by Cosmographic Software LLC and is not bundled with this repository.
