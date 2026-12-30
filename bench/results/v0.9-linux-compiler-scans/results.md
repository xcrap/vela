# Paired Vela-only CPU results

[base-r3-apps](raw/base-r3-apps.json)

| Workload | Median paired ratio | Before ms | After ms | Faster pairs | Ties |
| --- | ---: | ---: | ---: | ---: | ---: |
| `textstat` | 0.5977 | 95.617 | 57.402 | 9/10 | 0 |
| `ledger` | 0.7211 | 14.852 | 13.063 | 8/10 | 0 |
| `manifest` | 0.8337 | 51.829 | 40.084 | 7/10 | 0 |
| `tokens` | 1.3814 | 0.957 | 0.927 | 3/10 | 0 |

[base-r3-full](raw/base-r3-full.json)

| Workload | Median paired ratio | Before ms | After ms | Faster pairs | Ties |
| --- | ---: | ---: | ---: | ---: | ---: |
| `wire_varint_codec` | 0.6035 | 343.998 | 214.155 | 10/10 | 0 |
| `nbody` | 0.9863 | 1085.858 | 1143.669 | 6/10 | 0 |
| `particles` | 0.8743 | 169.355 | 142.172 | 7/10 | 0 |
| `alloc_churn_mixed` | 1.0307 | 214.208 | 236.729 | 4/10 | 0 |
| `arena_alloc_20k` | 1.0478 | 8.982 | 7.968 | 5/10 | 0 |
| `vec_push` | 0.9820 | 51.817 | 48.928 | 5/10 | 0 |
| `bytes_push` | 1.0428 | 9.206 | 9.780 | 3/10 | 0 |
| `nested_map_vec_mut` | 1.0909 | 66.990 | 70.130 | 4/10 | 0 |
| `vec_sum_i64` | 0.8400 | 87.424 | 75.859 | 8/10 | 0 |

[base-r4-nbody](raw/base-r4-nbody.json)

| Workload | Median paired ratio | Before ms | After ms | Faster pairs | Ties |
| --- | ---: | ---: | ---: | ---: | ---: |
| `nbody` | 0.9592 | 1120.195 | 1075.916 | 12/20 | 0 |

[base-r5-apps](raw/base-r5-apps.json)

| Workload | Median paired ratio | Before ms | After ms | Faster pairs | Ties |
| --- | ---: | ---: | ---: | ---: | ---: |
| `textstat` | 0.6854 | 86.534 | 54.535 | 11/12 | 0 |
| `ledger` | 0.7576 | 27.500 | 19.105 | 8/12 | 0 |
| `manifest` | 0.9754 | 35.391 | 30.791 | 6/12 | 0 |
| `tokens` | 0.7337 | 1.950 | 1.534 | 7/12 | 0 |

[base-r5-full](raw/base-r5-full.json)

| Workload | Median paired ratio | Before ms | After ms | Faster pairs | Ties |
| --- | ---: | ---: | ---: | ---: | ---: |
| `wire_varint_codec` | 0.6478 | 349.587 | 183.590 | 12/12 | 0 |
| `particles` | 0.8986 | 202.817 | 198.721 | 8/12 | 0 |
| `alloc_churn_mixed` | 0.9223 | 220.556 | 202.358 | 9/12 | 0 |
| `arena_alloc_20k` | 0.9699 | 10.370 | 8.693 | 6/12 | 0 |
| `vec_push` | 1.0118 | 64.122 | 64.359 | 6/12 | 0 |
| `bytes_push` | 0.8955 | 15.847 | 12.982 | 7/12 | 0 |
| `nested_map_vec_mut` | 1.0056 | 53.406 | 62.541 | 6/12 | 0 |
| `vec_sum_i64` | 0.8184 | 109.418 | 107.618 | 8/12 | 0 |
| `str_to_u64` | 0.7297 | 86.717 | 63.154 | 9/12 | 0 |
| `json_parse` | 0.9417 | 84.058 | 85.563 | 6/12 | 0 |

[base-r5-nbody](raw/base-r5-nbody.json)

| Workload | Median paired ratio | Before ms | After ms | Faster pairs | Ties |
| --- | ---: | ---: | ---: | ---: | ---: |
| `nbody` | 0.8091 | 915.785 | 774.652 | 16/20 | 0 |

[base-ship-apps](raw/base-ship-apps.json)

| Workload | Median paired ratio | Before ms | After ms | Faster pairs | Ties |
| --- | ---: | ---: | ---: | ---: | ---: |
| `tokens` | 1.2205 | 1.070 | 1.635 | 3/10 | 0 |

[base-ship-confirm](raw/base-ship-confirm.json)

| Workload | Median paired ratio | Before ms | After ms | Faster pairs | Ties |
| --- | ---: | ---: | ---: | ---: | ---: |
| `particles` | 0.9015 | 224.696 | 209.028 | 12/20 | 0 |
| `vec_sum_i64` | 0.9515 | 90.191 | 78.073 | 13/20 | 0 |
| `alloc_churn_mixed` | 0.7957 | 264.027 | 212.727 | 16/20 | 0 |
| `nbody` | 0.8303 | 888.492 | 728.566 | 19/20 | 0 |

[base-ship-full](raw/base-ship-full.json)

| Workload | Median paired ratio | Before ms | After ms | Faster pairs | Ties |
| --- | ---: | ---: | ---: | ---: | ---: |
| `nbody` | 0.9262 | 983.697 | 846.016 | 7/10 | 0 |
| `wire_varint_codec` | 0.4943 | 380.900 | 185.583 | 10/10 | 0 |
| `alloc_churn_mixed` | 0.9010 | 249.037 | 218.330 | 6/10 | 0 |
| `str_to_u64` | 0.7051 | 79.269 | 55.590 | 8/10 | 0 |
| `particles` | 1.0916 | 150.722 | 165.617 | 2/10 | 0 |
| `arena_alloc_20k` | 0.9235 | 11.459 | 10.537 | 7/10 | 0 |
| `vec_push` | 0.9510 | 64.047 | 59.170 | 7/10 | 0 |
| `bytes_push` | 0.8234 | 11.261 | 9.968 | 8/10 | 0 |
| `nested_map_vec_mut` | 0.9746 | 51.535 | 48.909 | 6/10 | 0 |
| `vec_sum_i64` | 1.1422 | 86.978 | 99.438 | 3/10 | 0 |
| `json_parse` | 0.7899 | 112.902 | 103.409 | 6/10 | 0 |

[base-ship-tokenconfirm](raw/base-ship-tokenconfirm.json)

| Workload | Median paired ratio | Before ms | After ms | Faster pairs | Ties |
| --- | ---: | ---: | ---: | ---: | ---: |
| `tokens` | 1.2096 | 1.200 | 1.365 | 8/20 | 0 |

[r2-r3-apps](raw/r2-r3-apps.json)

| Workload | Median paired ratio | Before ms | After ms | Faster pairs | Ties |
| --- | ---: | ---: | ---: | ---: | ---: |
| `textstat` | 0.9233 | 96.249 | 86.217 | 9/10 | 0 |
| `ledger` (identical) | 1.1376 | 9.380 | 9.898 | 4/10 | 0 |
| `manifest` (identical) | 0.8543 | 31.076 | 23.645 | 8/10 | 0 |
| `tokens` (identical) | 0.7498 | 1.093 | 0.827 | 7/10 | 0 |

[r2-r3-full](raw/r2-r3-full.json)

| Workload | Median paired ratio | Before ms | After ms | Faster pairs | Ties |
| --- | ---: | ---: | ---: | ---: | ---: |
| `nbody` | 0.9610 | 1063.040 | 1064.124 | 5/10 | 0 |
| `particles` | 1.0473 | 184.603 | 201.885 | 5/10 | 0 |
| `alloc_churn_mixed` | 0.9323 | 254.145 | 205.226 | 6/10 | 0 |
| `arena_alloc_20k` | 1.1189 | 7.564 | 6.993 | 3/10 | 0 |
| `vec_push` | 0.8841 | 62.983 | 53.767 | 7/10 | 0 |
| `bytes_push` | 1.0429 | 12.887 | 11.083 | 5/10 | 0 |
| `nested_map_vec_mut` | 0.8787 | 57.179 | 47.016 | 7/10 | 0 |
| `vec_sum_i64` | 0.9189 | 76.062 | 76.267 | 6/10 | 0 |
| `wire_varint_codec` | 0.9401 | 180.189 | 158.920 | 6/10 | 0 |

[r3-r4-apps](raw/r3-r4-apps.json)

| Workload | Median paired ratio | Before ms | After ms | Faster pairs | Ties |
| --- | ---: | ---: | ---: | ---: | ---: |
| `ledger` | 0.8684 | 18.551 | 15.232 | 8/12 | 0 |
| `tokens` | 0.8784 | 2.054 | 1.960 | 7/12 | 0 |

[r3-r4-confirm](raw/r3-r4-confirm.json)

| Workload | Median paired ratio | Before ms | After ms | Faster pairs | Ties |
| --- | ---: | ---: | ---: | ---: | ---: |
| `str_to_u64` | 1.0033 | 83.769 | 91.233 | 9/20 | 0 |

[r3-r4-decimal](raw/r3-r4-decimal.json)

| Workload | Median paired ratio | Before ms | After ms | Faster pairs | Ties |
| --- | ---: | ---: | ---: | ---: | ---: |
| `str_to_u64` | 0.9858 | 87.243 | 90.957 | 7/12 | 0 |

[r4-r5-apps](raw/r4-r5-apps.json)

| Workload | Median paired ratio | Before ms | After ms | Faster pairs | Ties |
| --- | ---: | ---: | ---: | ---: | ---: |
| `manifest` | 0.8980 | 40.551 | 33.913 | 9/12 | 0 |
| `tokens` | 1.3588 | 1.250 | 1.599 | 5/12 | 0 |

[r4-r5-json](raw/r4-r5-json.json)

| Workload | Median paired ratio | Before ms | After ms | Faster pairs | Ties |
| --- | ---: | ---: | ---: | ---: | ---: |
| `json_parse` | 0.7640 | 129.409 | 91.489 | 10/12 | 0 |

## Selected build across both sessions

| Workload | Median paired ratio | Before ms | After ms | Faster pairs | Ties |
| --- | ---: | ---: | ---: | ---: | ---: |
| `particles` | 1.0373 | 203.530 | 192.515 | 14/30 | 0 |
| `vec_sum_i64` | 0.9884 | 86.978 | 81.440 | 16/30 | 0 |
| `alloc_churn_mixed` | 0.8068 | 254.472 | 216.227 | 22/30 | 0 |
| `nbody` | 0.8462 | 902.654 | 780.934 | 26/30 | 0 |
| `tokens` | 1.2096 | 1.165 | 1.406 | 11/30 | 0 |
