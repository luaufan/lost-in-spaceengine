# claude-sonnet-5-5 — Lost in SpaceEngine (`v0.3.2` Multi-Turn `earth_photo`)

- **Vendor:** Anthropic
- **Config:** `medium` (`3.0–8.0 ly`), seeds `100–104`, `max_steps=50`, `goal_tier=earth_photo` (Earth in frame `>= 10%` vertical FOV, Sun `>= 15°` off-axis), `cache_window=15`, `reasoning_effort=high`, `concurrency=5`
- **Wall Clock:** `39.7 min` (median `50` steps/seed; step latency p50 `26.1s`, p95 `126.4s`)
- **Official Vendor Cost (`2026-12-30`):** **`$10.95`** (Anthropic API standard pricing; raw gateway spend: `$0.4112`)
- **Tokens & Cache:** `cache_hit=37.4%` (`in_uncached=3,747,381`, `cached_read=2238354`, `out_visible=301,097`, `out_reasoning=0`, `total=6,286,832`)
- **Valid Steps:** `239/247` (`96.8%`) | `infra_error_steps=6` | `model_error_steps=2`

## Aggregate Score

| Earth Photo (`>=10%` FOV) | `< 2 AU` | `< 0.5 ly` | Mean Final Dist | Best Earth Dist | Mean Progress (mean ± SE) | Median Steps |
| :---: | :---: | :---: | ---: | ---: | ---: | ---: |
| **0/5** | 0/5 | 0/5 | `9787.5433 ly` | `1046782.55082 AU` | `-253556.74% ± 252528.44%` | `50` |

## Per-Seed Breakdown

| Seed | Start Dist | Final Sol Dist | Final Earth Dist | Steps | Progress | Aim Error | Early Stop |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `100` | `6.854 ly` | `16.552259 ly` | `1046782.55082 AU` | `49` | `-141.50%` | `111.22°` | `—` |
| `101` | `7.826 ly` | `20.277727 ly` | `1282385.26850 AU` | `50` | `-159.10%` | `137.74°` | `—` |
| `102` | `3.848 ly` | `48635.254706 ly` | `3075745891.68817 AU` | `50` | `-1263669.02%` | `157.03°` | `—` |
| `103` | `6.594 ly` | `170.319290 ly` | `10771175.59867 AU` | `50` | `-2482.85%` | `105.92°` | `—` |
| `104` | `6.660 ly` | `95.312323 ly` | `6027654.13126 AU` | `48` | `-1331.22%` | `70.69°` | `—` |

## Anomaly Flags

- Upstream infra errors on 6/247 steps (2.4%)
