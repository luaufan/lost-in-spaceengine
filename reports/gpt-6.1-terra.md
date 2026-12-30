# gpt-6.1-terra — Lost in SpaceEngine (`v0.3.2` Multi-Turn `earth_photo`)

- **Vendor:** OpenAI
- **Config:** `medium` (`3.0–8.0 ly`), seeds `100–104`, `max_steps=50`, `goal_tier=earth_photo` (Earth in frame `>= 10%` vertical FOV, Sun `>= 15°` off-axis), `cache_window=15`, `reasoning_effort=high`, `concurrency=5`
- **Wall Clock:** `25.8 min` (median `49` steps/seed; step latency p50 `18.1s`, p95 `61.4s`)
- **Official Vendor Cost (`2026-12-30`):** **`$3.54`** (OpenAI API standard pricing (<=272k context); raw gateway spend: `$0.1315`)
- **Tokens & Cache:** `cache_hit=58.7%` (`in_uncached=2,603,407`, `cached_read=3695344`, `out_visible=16,618`, `out_reasoning=132790`, `total=6,448,159`)
- **Valid Steps:** `247/247` (`100.0%`) | `infra_error_steps=0` | `model_error_steps=0`

## Aggregate Score

| Earth Photo (`>=10%` FOV) | `< 2 AU` | `< 0.5 ly` | Mean Final Dist | Best Earth Dist | Mean Progress (mean ± SE) | Median Steps |
| :---: | :---: | :---: | ---: | ---: | ---: | ---: |
| **0/5** | 1/5 | 1/5 | `11.6358 ly` | `1.34539 AU` | `-86.35% ± 95.04%` | `49` |

## Per-Seed Breakdown

| Seed | Start Dist | Final Sol Dist | Final Earth Dist | Steps | Progress | Aim Error | Early Stop |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `100` | `6.854 ly` | `36.708479 ly` | `2321483.07802 AU` | `50` | `-435.58%` | `164.97°` | `—` |
| `101` | `7.826 ly` | `2.495568 ly` | `157823.30945 AU` | `49` | `+68.11%` | `15.38°` | `—` |
| `102` | `3.848 ly` | `7.233306 ly` | `457441.71131 AU` | `50` | `-87.95%` | `156.85°` | `—` |
| `103` | `6.594 ly` | `0.000009 ly` | `1.34539 AU` | `49` | `+100.00%` | `0.00°` | `—` |
| `104` | `6.660 ly` | `11.741646 ly` | `742555.08829 AU` | `49` | `-76.31%` | `159.17°` | `—` |

## Anomaly Flags

- None.
