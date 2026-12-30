# google-gemma-4-31b-instruct — Lost in SpaceEngine (`v0.2`)

- **Vendor:** Google
- **Config:** `medium` (`3.0–8.0 ly`), seeds `100–104`, `max_steps=50`, `earth_view_au=0.05`, `reasoning_effort=high`, `concurrency=5`
- **Wall Clock:** `38.0 min` (step latency p50 `25.1s`, p95 `80.8s`)
- **Official Vendor Cost (`2026-12-30`):** **`$0.2523`** (Google AI Studio / Gemini API paid-tier standard pricing (free tier also available); raw gateway spend: `$0.1024`)
- **Tokens:** `in_uncached=602,303`, `cached_read=77952`, `out_visible=25,899`, `out_reasoning=264697`, `total=970,851`
- **Valid Steps:** `246/250` (`98.4%`) | `infra_error_steps=4` | `model_error_steps=0`

## Aggregate Score

| Mean Final Dist | Best Earth Dist | Mean Progress (mean ± SE) | Mean Aim Error | `< 0.5 ly` | `< 0.01 ly` | `< 2 AU` | Earth View (`<= 0.05 AU`) |
| ---: | ---: | ---: | ---: | :---: | :---: | :---: | :---: |
| `10.9883 ly` | `352898.6408 AU` | `-74.38% ± 41.72%` | `92.31°` | 0/5 | 0/5 | 0/5 | 0/5 |

## Per-Seed Breakdown

| Seed | Start Dist | Final Sol Dist | Final Earth Dist | Steps | Progress | Aim Error | Early Stop |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `100` | `6.854 ly` | `22.495244 ly` | `1422622.8093 AU` | `50` | `-228.21%` | `163.76°` | `—` |
| `101` | `7.826 ly` | `10.391484 ly` | `657168.0891 AU` | `50` | `-32.78%` | `66.76°` | `—` |
| `102` | `3.848 ly` | `7.145101 ly` | `451863.7156 AU` | `50` | `-85.66%` | `89.80°` | `—` |
| `103` | `6.594 ly` | `9.329646 ly` | `590017.5336 AU` | `50` | `-41.48%` | `90.84°` | `—` |
| `104` | `6.660 ly` | `5.580197 ly` | `352898.6408 AU` | `50` | `+16.21%` | `50.39°` | `—` |

## Anomaly Flags

- Transient upstream infra errors on 4/250 steps
