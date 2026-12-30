# qwen-4-35b-a3b — Lost in SpaceEngine (`v0.2`)

- **Vendor:** Alibaba Cloud
- **Config:** `medium` (`3.0–8.0 ly`), seeds `100–104`, `max_steps=50`, `earth_view_au=0.05`, `reasoning_effort=high`, `concurrency=5`
- **Wall Clock:** `20.8 min` (step latency p50 `16.4s`, p95 `40.3s`)
- **Official Vendor Cost (`2026-12-30`):** **`$0.1417`** (Alibaba Cloud Model Studio official API pricing; raw gateway spend: `$0.0506`)
- **Tokens:** `in_uncached=1,086,690`, `cached_read=0`, `out_visible=21,928`, `out_reasoning=190483`, `total=1,299,101`
- **Valid Steps:** `243/250` (`97.2%`) | `infra_error_steps=5` | `model_error_steps=2`

## Aggregate Score

| Mean Final Dist | Best Earth Dist | Mean Progress (mean ± SE) | Mean Aim Error | `< 0.5 ly` | `< 0.01 ly` | `< 2 AU` | Earth View (`<= 0.05 AU`) |
| ---: | ---: | ---: | ---: | :---: | :---: | :---: | :---: |
| `10.4629 ly` | `300699.0850 AU` | `-107.18% ± 106.36%` | `63.19°` | 0/5 | 0/5 | 0/5 | 0/5 |

## Per-Seed Breakdown

| Seed | Start Dist | Final Sol Dist | Final Earth Dist | Steps | Progress | Aim Error | Early Stop |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `100` | `6.854 ly` | `6.686546 ly` | `422863.8739 AU` | `50` | `+2.44%` | `52.91°` | `—` |
| `101` | `7.826 ly` | `5.140095 ly` | `325065.4360 AU` | `50` | `+34.32%` | `39.18°` | `—` |
| `102` | `3.848 ly` | `24.068879 ly` | `1522141.2246 AU` | `50` | `-525.42%` | `121.91°` | `—` |
| `103` | `6.594 ly` | `4.754796 ly` | `300699.0850 AU` | `50` | `+27.89%` | `45.13°` | `—` |
| `104` | `6.660 ly` | `11.664369 ly` | `737666.6396 AU` | `50` | `-75.15%` | `56.80°` | `—` |

## Anomaly Flags

- Transient upstream infra errors on 5/250 steps
