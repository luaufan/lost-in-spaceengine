# grok-4.7 — Lost in SpaceEngine (`v0.2`)

- **Vendor:** xAI
- **Config:** `medium` (`3.0–8.0 ly`), seeds `100–104`, `max_steps=50`, `earth_view_au=0.05`, `reasoning_effort=high`, `concurrency=5`
- **Wall Clock:** `34.8 min` (step latency p50 `27.4s`, p95 `65.4s`)
- **Official Vendor Cost (`2026-12-30`):** **`$4.9547`** (xAI API standard pricing; raw gateway spend: `$0.1716`)
- **Tokens:** `in_uncached=1,909,820`, `cached_read=0`, `out_visible=843`, `out_reasoning=188339`, `total=2,099,002`
- **Valid Steps:** `250/250` (`100.0%`) | `infra_error_steps=0` | `model_error_steps=0`

## Aggregate Score

| Mean Final Dist | Best Earth Dist | Mean Progress (mean ± SE) | Mean Aim Error | `< 0.5 ly` | `< 0.01 ly` | `< 2 AU` | Earth View (`<= 0.05 AU`) |
| ---: | ---: | ---: | ---: | :---: | :---: | :---: | :---: |
| `9.2926 ly` | `446607.1017 AU` | `-59.44% ± 34.95%` | `101.97°` | 0/5 | 0/5 | 0/5 | 0/5 |

## Per-Seed Breakdown

| Seed | Start Dist | Final Sol Dist | Final Earth Dist | Steps | Progress | Aim Error | Early Stop |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `100` | `6.854 ly` | `10.836231 ly` | `685294.1808 AU` | `50` | `-58.10%` | `119.19°` | `—` |
| `101` | `7.826 ly` | `9.555508 ly` | `604301.2638 AU` | `50` | `-22.10%` | `79.86°` | `—` |
| `102` | `3.848 ly` | `11.346489 ly` | `717563.3806 AU` | `50` | `-194.83%` | `112.00°` | `—` |
| `103` | `6.594 ly` | `7.061967 ly` | `446607.1017 AU` | `50` | `-7.09%` | `78.46°` | `—` |
| `104` | `6.660 ly` | `7.662654 ly` | `484595.3975 AU` | `50` | `-15.06%` | `120.34°` | `—` |

## Anomaly Flags

- None.
