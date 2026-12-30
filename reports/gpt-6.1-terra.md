# gpt-6.1-terra — Lost in SpaceEngine (`v0.2`)

- **Vendor:** OpenAI
- **Config:** `medium` (`3.0–8.0 ly`), seeds `100–104`, `max_steps=50`, `earth_view_au=0.05`, `reasoning_effort=high`, `concurrency=5`
- **Wall Clock:** `22.2 min` (step latency p50 `15.9s`, p95 `66.8s`)
- **Official Vendor Cost (`2026-12-30`):** **`$1.4565`** (OpenAI API standard pricing (<=272k context); raw gateway spend: `$0.0131`)
- **Tokens:** `in_uncached=1,033,314`, `cached_read=11904`, `out_visible=11,271`, `out_reasoning=73253`, `total=1,129,742`
- **Valid Steps:** `249/249` (`100.0%`) | `infra_error_steps=0` | `model_error_steps=0`

## Aggregate Score

| Mean Final Dist | Best Earth Dist | Mean Progress (mean ± SE) | Mean Aim Error | `< 0.5 ly` | `< 0.01 ly` | `< 2 AU` | Earth View (`<= 0.05 AU`) |
| ---: | ---: | ---: | ---: | :---: | :---: | :---: | :---: |
| `6.6010 ly` | `275889.6056 AU` | `-6.36% ± 15.09%` | `83.84°` | 0/5 | 0/5 | 0/5 | 0/5 |

## Per-Seed Breakdown

| Seed | Start Dist | Final Sol Dist | Final Earth Dist | Steps | Progress | Aim Error | Early Stop |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `100` | `6.854 ly` | `6.358941 ly` | `402145.5780 AU` | `50` | `+7.22%` | `68.08°` | `—` |
| `101` | `7.826 ly` | `4.523786 ly` | `286089.5360 AU` | `50` | `+42.20%` | `34.90°` | `—` |
| `102` | `3.848 ly` | `4.362509 ly` | `275889.6056 AU` | `50` | `-13.36%` | `84.11°` | `—` |
| `103` | `6.594 ly` | `7.851796 ly` | `496556.8773 AU` | `50` | `-19.07%` | `93.93°` | `—` |
| `104` | `6.660 ly` | `9.908016 ly` | `626594.3030 AU` | `49` | `-48.78%` | `138.17°` | `—` |

## Anomaly Flags

- None.
