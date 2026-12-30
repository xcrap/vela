# Paired process CPU results

## r03

| Report | Workload | Paired ratio | Before ms | After ms | Faster pairs | Ties |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| [ship-r3](raw/r03/ship-r3.json) | `alloc_churn_mixed` | 0.8073 | 266.656 | 193.267 | 14/16 | 0 |
| [ship-r3](raw/r03/ship-r3.json) | `arena_alloc_20k` | 1.0109 | 7.757 | 7.984 | 6/16 | 0 |
| [ship-r3](raw/r03/ship-r3.json) | `nested_map_vec_mut` | 0.9771 | 51.176 | 48.680 | 8/16 | 0 |
| [token-bothold-ship](raw/r03/token-bothold-ship.json) | `tokens-1009` | 0.9315 | 0.922 | 1.039 | 12/20 | 0 |
| [token-bothold-ship](raw/r03/token-bothold-ship.json) | `tokens-30000` | 0.9529 | 33.533 | 30.823 | 12/20 | 0 |
| [token-cf8-ship](raw/r03/token-cf8-ship.json) | `tokens-1009` | 0.9412 | 1.200 | 1.163 | 10/20 | 0 |
| [token-cf8-ship](raw/r03/token-cf8-ship.json) | `tokens-30000` | 0.9791 | 24.976 | 24.158 | 13/20 | 0 |
| [token-json-both](raw/r03/token-json-both.json) | `tokens-1009` | 1.0518 | 0.938 | 1.173 | 9/20 | 0 |
| [token-json-both](raw/r03/token-json-both.json) | `tokens-30000` | 0.7835 | 42.630 | 34.815 | 15/20 | 0 |
| [token-oldjson-ship](raw/r03/token-oldjson-ship.json) | `tokens-1009` | 0.8900 | 1.262 | 1.240 | 12/20 | 0 |
| [token-oldjson-ship](raw/r03/token-oldjson-ship.json) | `tokens-30000` | 1.0514 | 22.544 | 25.799 | 8/20 | 0 |
| [token-oldsigned-ship](raw/r03/token-oldsigned-ship.json) | `tokens-1009` | 0.8883 | 0.768 | 0.725 | 13/20 | 0 |
| [token-oldsigned-ship](raw/r03/token-oldsigned-ship.json) | `tokens-30000` | 0.9206 | 30.396 | 27.927 | 12/20 | 0 |
| [token-ship-both](raw/r03/token-ship-both.json) | `tokens-1009` | 1.2100 | 0.726 | 0.877 | 6/20 | 0 |
| [token-ship-both](raw/r03/token-ship-both.json) | `tokens-30000` | 1.2395 | 34.861 | 37.705 | 5/20 | 0 |
| [token-ship-json](raw/r03/token-ship-json.json) | `tokens-1009` | 1.0549 | 0.701 | 0.746 | 8/20 | 0 |
| [token-ship-json](raw/r03/token-ship-json.json) | `tokens-30000` | 1.1197 | 34.833 | 36.897 | 7/20 | 0 |
| [token-ship-scan](raw/r03/token-ship-scan.json) | `tokens-1009` | 0.8626 | 1.033 | 1.262 | 11/20 | 0 |
| [token-ship-scan](raw/r03/token-ship-scan.json) | `tokens-30000` | 1.2680 | 28.982 | 35.285 | 6/20 | 0 |

## r07

| Report | Workload | Paired ratio | Before ms | After ms | Faster pairs | Ties |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| [r3-r7](raw/r07/r3-r7.json) | `alloc_churn_mixed` | 0.9668 | 228.793 | 233.938 | 9/16 | 0 |
| [r3-r7](raw/r07/r3-r7.json) | `arena_alloc_20k` | 0.9822 | 9.979 | 11.511 | 9/16 | 0 |
| [r3-r7](raw/r07/r3-r7.json) | `nested_map_vec_mut` | 1.0212 | 69.950 | 70.654 | 7/16 | 0 |
| [scan-r3-r4](raw/r07/scan-r3-r4.json) | `scan` | 1.0090 | 27.848 | 25.638 | 15/30 | 0 |
| [scan-ship-r1](raw/r07/scan-ship-r1.json) | `scan` | 0.9495 | 35.649 | 32.639 | 16/30 | 0 |
| [scan-ship-r7](raw/r07/scan-ship-r7.json) | `scan` | 0.9672 | 29.599 | 30.755 | 16/30 | 0 |
| [ship-r7](raw/r07/ship-r7.json) | `alloc_churn_mixed` | 1.0988 | 240.625 | 256.656 | 6/16 | 0 |
| [ship-r7](raw/r07/ship-r7.json) | `arena_alloc_20k` | 1.1411 | 9.501 | 10.582 | 5/16 | 0 |
| [ship-r7](raw/r07/ship-r7.json) | `nested_map_vec_mut` | 0.9856 | 56.748 | 55.468 | 8/16 | 0 |
| [tokens-r3-r4](raw/r07/tokens-r3-r4.json) | `tokens-1009` | 1.1592 | 1.067 | 1.447 | 8/20 | 0 |
| [tokens-r3-r4](raw/r07/tokens-r3-r4.json) | `tokens-30000` | 0.8655 | 27.959 | 24.833 | 13/20 | 0 |
| [tokens-ship-r7](raw/r07/tokens-ship-r7.json) | `tokens-1009` | 0.9095 | 0.811 | 0.900 | 12/20 | 0 |
| [tokens-ship-r7](raw/r07/tokens-ship-r7.json) | `tokens-30000` | 0.9765 | 30.475 | 30.546 | 11/20 | 0 |

## r10

| Report | Workload | Paired ratio | Before ms | After ms | Faster pairs | Ties |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| [r7-r10](raw/r10/r7-r10.json) | `alloc_churn_mixed` | 1.0387 | 228.889 | 198.739 | 8/20 | 0 |
| [r7-r10](raw/r10/r7-r10.json) | `arena_alloc_20k` | 1.0607 | 8.639 | 9.104 | 8/20 | 0 |
| [r7-r10](raw/r10/r7-r10.json) | `nested_map_vec_mut` | 0.7926 | 80.180 | 58.624 | 16/20 | 0 |
| [scan-r7-r10](raw/r10/scan-r7-r10.json) | `scan` | 0.9847 | 31.244 | 30.124 | 10/20 | 0 |
| [scan-ship-r10](raw/r10/scan-ship-r10.json) | `scan` | 0.9564 | 33.599 | 32.526 | 13/20 | 0 |
| [ship-r10](raw/r10/ship-r10.json) | `alloc_churn_mixed` | 1.0053 | 200.786 | 181.372 | 9/20 | 0 |
| [ship-r10](raw/r10/ship-r10.json) | `arena_alloc_20k` | 1.0051 | 7.520 | 8.437 | 10/20 | 0 |
| [ship-r10](raw/r10/ship-r10.json) | `nested_map_vec_mut` | 0.9208 | 74.132 | 68.216 | 12/20 | 0 |
| [tokens-r7-r10](raw/r10/tokens-r7-r10.json) | `tokens-1009` | 0.8777 | 0.680 | 0.635 | 16/20 | 0 |
| [tokens-r7-r10](raw/r10/tokens-r7-r10.json) | `tokens-30000` | 0.8257 | 35.624 | 31.558 | 14/20 | 0 |
| [tokens-ship-r10](raw/r10/tokens-ship-r10.json) | `tokens-1009` | 0.9234 | 0.968 | 0.925 | 12/20 | 0 |
| [tokens-ship-r10](raw/r10/tokens-ship-r10.json) | `tokens-30000` | 0.9726 | 27.855 | 28.251 | 12/20 | 0 |
