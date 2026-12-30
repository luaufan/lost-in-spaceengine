# claude-opus-5.5 — Lost in SpaceEngine (`v0.2`)

- **Vendor:** Anthropic
- **Config:** `medium` (`3.0–8.0 ly`), seeds `100–104`, `max_steps=50`, `earth_view_au=0.05`, `reasoning_effort=high`, `concurrency=5`
- **Wall Clock:** `100.2 min` (step latency p50 `22.1s`, p95 `387.5s`)
- **Official Vendor Cost (`2026-12-30`):** **`$9.0527`** (Anthropic API standard pricing; raw gateway spend: `$0.1494`)
- **Tokens:** `in_uncached=1,030,890`, `cached_read=51373`, `out_visible=245,429`, `out_reasoning=0`, `total=1,327,692`
- **Valid Steps:** `237/248` (`95.6%`) | `infra_error_steps=6` | `model_error_steps=5`

## Aggregate Score

| Mean Final Dist | Best Earth Dist | Mean Progress (mean ± SE) | Mean Aim Error | `< 0.5 ly` | `< 0.01 ly` | `< 2 AU` | Earth View (`<= 0.05 AU`) |
| ---: | ---: | ---: | ---: | :---: | :---: | :---: | :---: |
| `11.2548 ly` | `275458.9519 AU` | `-71.07% ± 19.34%` | `122.24°` | 0/5 | 0/5 | 0/5 | 0/5 |

## Per-Seed Breakdown

| Seed | Start Dist | Final Sol Dist | Final Earth Dist | Steps | Progress | Aim Error | Early Stop |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `100` | `6.854 ly` | `15.252075 ly` | `964557.1950 AU` | `50` | `-122.53%` | `124.37°` | `—` |
| `101` | `7.826 ly` | `14.439739 ly` | `913184.5266 AU` | `50` | `-84.50%` | `143.91°` | `—` |
| `102` | `3.848 ly` | `4.355700 ly` | `275458.9519 AU` | `50` | `-13.18%` | `85.81°` | `—` |
| `103` | `6.594 ly` | `9.384799 ly` | `593505.7798 AU` | `49` | `-42.32%` | `148.73°` | `—` |
| `104` | `6.660 ly` | `12.841871 ly` | `812134.1006 AU` | `49` | `-92.83%` | `108.37°` | `—` |

## Anomaly Flags

- Transient upstream infra errors on 6/248 steps
