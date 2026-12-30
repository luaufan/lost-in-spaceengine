# claude-haiku-5.5 — Lost in SpaceEngine (`v0.2`)

- **Vendor:** Anthropic
- **Config:** `medium` (`3.0–8.0 ly`), seeds `100–104`, `max_steps=50`, `earth_view_au=0.05`, `reasoning_effort=high`, `concurrency=5`
- **Wall Clock:** `24.5 min` (step latency p50 `16.8s`, p95 `56.1s`)
- **Official Vendor Cost (`2026-12-30`):** **`$0.1415`** (Anthropic API standard pricing (<=100k context); raw gateway spend: `$0.0684`)
- **Tokens:** `in_uncached=764,076`, `cached_read=34064`, `out_visible=129,563`, `out_reasoning=0`, `total=927,703`
- **Valid Steps:** `229/250` (`91.6%`) | `infra_error_steps=13` | `model_error_steps=8`

## Aggregate Score

| Mean Final Dist | Best Earth Dist | Mean Progress (mean ± SE) | Mean Aim Error | `< 0.5 ly` | `< 0.01 ly` | `< 2 AU` | Earth View (`<= 0.05 AU`) |
| ---: | ---: | ---: | ---: | :---: | :---: | :---: | :---: |
| `11.2179 ly` | `274480.0928 AU` | `-96.22% ± 55.34%` | `71.66°` | 0/5 | 0/5 | 0/5 | 0/5 |

## Per-Seed Breakdown

| Seed | Start Dist | Final Sol Dist | Final Earth Dist | Steps | Progress | Aim Error | Early Stop |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `100` | `6.854 ly` | `4.340221 ly` | `274480.0928 AU` | `50` | `+36.68%` | `36.95°` | `—` |
| `101` | `7.826 ly` | `12.172147 ly` | `769779.5254 AU` | `50` | `-55.53%` | `56.77°` | `—` |
| `102` | `3.848 ly` | `15.109520 ly` | `955541.3399 AU` | `50` | `-292.62%` | `101.60°` | `—` |
| `103` | `6.594 ly` | `14.784159 ly` | `934966.9991 AU` | `50` | `-124.20%` | `114.98°` | `—` |
| `104` | `6.660 ly` | `9.683571 ly` | `612399.3623 AU` | `50` | `-45.41%` | `48.02°` | `—` |

## Anomaly Flags

- Transient upstream infra errors on 13/250 steps
