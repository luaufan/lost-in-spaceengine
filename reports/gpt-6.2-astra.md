# gpt-6.2-astra — Lost in SpaceEngine (`v0.3.2` Multi-Turn `earth_photo`)

- **Vendor:** OpenAI
- **Config:** `medium` (`3.0–8.0 ly`), seeds `100–104`, `max_steps=50`, `goal_tier=earth_photo` (Earth in frame `>= 10%` vertical FOV, Sun `>= 15°` off-axis), `cache_window=15`, `reasoning_effort=high`, `concurrency=5`
- **Wall Clock:** `22.5 min` (median `19` steps/seed; step latency p50 `23.5s`, p95 `47.5s`)
- **Official Vendor Cost (`2026-12-30`):** **`$4.07`** (OpenAI API standard pricing (<=272k context); raw gateway spend: `n/a`)
- **Tokens & Cache:** `cache_hit=86.3%` (`in_uncached=339,125`, `cached_read=2142642`, `out_visible=6,976`, `out_reasoning=5622`, `total=2,494,365`)
- **Valid Steps:** `113/118` (`95.8%`) | `infra_error_steps=5` | `model_error_steps=0`

## Aggregate Score

| Earth Photo (`>=10%` FOV) | `< 2 AU` | `< 0.5 ly` | Mean Final Dist | Best Earth Dist | Mean Progress (mean ± SE) | Median Steps |
| :---: | :---: | :---: | ---: | ---: | ---: | ---: |
| **4/5** | 4/5 | 4/5 | `2.3483 ly` | `0.00108 AU` | `+64.74% ± 35.26%` | `19` |

## Per-Seed Breakdown

| Seed | Start Dist | Final Sol Dist | Final Earth Dist | Steps | Progress | Aim Error | Early Stop |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `100` | `6.854 ly` | `0.000016 ly` | `0.00212 AU` | `20` | `+100.00%` | `0.00°` | `earth_photo_10pct_fov` |
| `101` | `7.826 ly` | `0.000016 ly` | `0.01524 AU` | `13` | `+100.00%` | `0.00°` | `earth_photo_10pct_fov` |
| `102` | `3.848 ly` | `0.000016 ly` | `0.03417 AU` | `19` | `+100.00%` | `0.00°` | `earth_photo_10pct_fov` |
| `103` | `6.594 ly` | `0.000016 ly` | `0.00108 AU` | `18` | `+100.00%` | `0.00°` | `earth_photo_10pct_fov` |
| `104` | `6.660 ly` | `11.741631 ly` | `742554.13988 AU` | `48` | `-76.31%` | `159.17°` | `—` |

## Anomaly Flags

- Upstream infra errors on 5/118 steps (4.2%)
