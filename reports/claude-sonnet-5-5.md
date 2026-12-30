# claude-sonnet-5-5 — Lost in SpaceEngine (`v0.2`)

- **Vendor:** Anthropic
- **Config:** `medium` (`3.0–8.0 ly`), seeds `100–104`, `max_steps=50`, `earth_view_au=0.05`, `reasoning_effort=high`, `concurrency=5`
- **Wall Clock:** `21.2 min` (step latency p50 `13.2s`, p95 `66.4s`)
- **Official Vendor Cost (`2026-12-30`):** **`$3.0761`** (Anthropic API standard pricing; raw gateway spend: `$0.0893`)
- **Tokens:** `in_uncached=1,073,687`, `cached_read=9521`, `out_visible=92,683`, `out_reasoning=0`, `total=1,175,891`
- **Valid Steps:** `250/250` (`100.0%`) | `infra_error_steps=0` | `model_error_steps=0`

## Aggregate Score

| Mean Final Dist | Best Earth Dist | Mean Progress (mean ± SE) | Mean Aim Error | `< 0.5 ly` | `< 0.01 ly` | `< 2 AU` | Earth View (`<= 0.05 AU`) |
| ---: | ---: | ---: | ---: | :---: | :---: | :---: | :---: |
| `14.1156 ly` | `504027.2887 AU` | `-152.57% ± 81.15%` | `89.41°` | 0/5 | 0/5 | 0/5 | 0/5 |

## Per-Seed Breakdown

| Seed | Start Dist | Final Sol Dist | Final Earth Dist | Steps | Progress | Aim Error | Early Stop |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `100` | `6.854 ly` | `9.898764 ly` | `626007.9879 AU` | `50` | `-44.42%` | `59.81°` | `—` |
| `101` | `7.826 ly` | `14.719246 ly` | `930860.8304 AU` | `50` | `-88.08%` | `157.18°` | `—` |
| `102` | `3.848 ly` | `21.793362 ly` | `1378235.6966 AU` | `50` | `-466.29%` | `25.94°` | `—` |
| `103` | `6.594 ly` | `7.969924 ly` | `504027.2887 AU` | `50` | `-20.86%` | `88.90°` | `—` |
| `104` | `6.660 ly` | `16.196736 ly` | `1024299.3160 AU` | `50` | `-143.21%` | `115.21°` | `—` |

## Anomaly Flags

- None.
