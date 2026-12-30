# gpt-6.2-sol — Lost in SpaceEngine (`v0.2`)

- **Vendor:** OpenAI
- **Config:** `medium` (`3.0–8.0 ly`), seeds `100–104`, `max_steps=50`, `earth_view_au=0.05`, `reasoning_effort=high`, `concurrency=5`
- **Wall Clock:** `29.3 min` (step latency p50 `26.2s`, p95 `66.9s`)
- **Official Vendor Cost (`2026-12-30`):** **`$2.5817`** (OpenAI API standard pricing (<=272k context); raw gateway spend: `$0.0037`)
- **Tokens:** `in_uncached=913,500`, `cached_read=0`, `out_visible=10,927`, `out_reasoning=64540`, `total=988,967`
- **Valid Steps:** `218/218` (`100.0%`) | `infra_error_steps=0` | `model_error_steps=0`

## Aggregate Score

| Mean Final Dist | Best Earth Dist | Mean Progress (mean ± SE) | Mean Aim Error | `< 0.5 ly` | `< 0.01 ly` | `< 2 AU` | Earth View (`<= 0.05 AU`) |
| ---: | ---: | ---: | ---: | :---: | :---: | :---: | :---: |
| `0.0000 ly` | `0.0023 AU` | `+100.00% ± 0.00%` | `0.00°` | 5/5 | 5/5 | 5/5 | 3/5 |

## Per-Seed Breakdown

| Seed | Start Dist | Final Sol Dist | Final Earth Dist | Steps | Progress | Aim Error | Early Stop |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `100` | `6.854 ly` | `0.000016 ly` | `0.0232 AU` | `39` | `+100.00%` | `0.00°` | `earth_viewing_distance` |
| `101` | `7.826 ly` | `0.000016 ly` | `0.0114 AU` | `49` | `+100.00%` | `0.00°` | `earth_viewing_distance` |
| `102` | `3.848 ly` | `0.000015 ly` | `0.0735 AU` | `42` | `+100.00%` | `0.00°` | `—` |
| `103` | `6.594 ly` | `0.000016 ly` | `0.0023 AU` | `48` | `+100.00%` | `0.00°` | `earth_viewing_distance` |
| `104` | `6.660 ly` | `0.000015 ly` | `0.0553 AU` | `40` | `+100.00%` | `0.00°` | `—` |

## Anomaly Flags

- None.
