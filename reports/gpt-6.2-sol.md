# gpt-6.2-sol — Lost in SpaceEngine (`v0.3.2` Multi-Turn `earth_photo`)

- **Vendor:** OpenAI
- **Config:** `medium` (`3.0–8.0 ly`), seeds `100–104`, `max_steps=50`, `goal_tier=earth_photo` (Earth in frame `>= 10%` vertical FOV, Sun `>= 15°` off-axis), `cache_window=15`, `reasoning_effort=high`, `concurrency=5`
- **Wall Clock:** `12.2 min` (median `19` steps/seed; step latency p50 `22.4s`, p95 `54.6s`)
- **Official Vendor Cost (`2026-12-30`):** **`$1.23`** (OpenAI API standard pricing (<=272k context); raw gateway spend: `$0.0072`)
- **Tokens & Cache:** `cache_hit=81.6%` (`in_uncached=365,605`, `cached_read=1616274`, `out_visible=6,224`, `out_reasoning=27336`, `total=2,015,439`)
- **Valid Steps:** `96/96` (`100.0%`) | `infra_error_steps=0` | `model_error_steps=0`

## Aggregate Score

| Earth Photo (`>=10%` FOV) | `< 2 AU` | `< 0.5 ly` | Mean Final Dist | Best Earth Dist | Mean Progress (mean ± SE) | Median Steps |
| :---: | :---: | :---: | ---: | ---: | ---: | ---: |
| **5/5** | 5/5 | 5/5 | `0.0000 ly` | `0.02631 AU` | `+100.00% ± 0.00%` | `19` |

## Per-Seed Breakdown

| Seed | Start Dist | Final Sol Dist | Final Earth Dist | Steps | Progress | Aim Error | Early Stop |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `100` | `6.854 ly` | `0.000015 ly` | `0.07871 AU` | `21` | `+100.00%` | `0.00°` | `earth_photo_10pct_fov` |
| `101` | `7.826 ly` | `0.000016 ly` | `0.03042 AU` | `14` | `+100.00%` | `0.00°` | `earth_photo_10pct_fov` |
| `102` | `3.848 ly` | `0.000015 ly` | `0.05644 AU` | `19` | `+100.00%` | `0.00°` | `earth_photo_10pct_fov` |
| `103` | `6.594 ly` | `0.000016 ly` | `0.02631 AU` | `26` | `+100.00%` | `0.00°` | `earth_photo_10pct_fov` |
| `104` | `6.660 ly` | `0.000015 ly` | `0.06804 AU` | `16` | `+100.00%` | `0.00°` | `earth_photo_10pct_fov` |

## Anomaly Flags

- None.
