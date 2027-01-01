# Matched UI workloads

Median thread CPU nanoseconds per resize or per label, first pass / reverse pass. Results include three warm-up batches in the raw samples only. The last column compares Vela with BloodUI, GPUI and Rune in that order.

| Workload | Vela | BloodUI | GPUI | Rune | Verdict |
|---|---:|---:|---:|---:|---|
| resize_30 | 2,625.00 / 5,292.00 | 9,375.00 / 8,959.00 | 71,542.00 / 35,584.00 | 24,459.00 / 11,417.00 | win, win, win |
| resize_300 | 50,625.00 / 24,250.00 | 95,667.00 / 206,042.00 | 403,625.00 / 333,500.00 | 239,458.00 / 110,750.00 | win, win, win |
| resize_3000 | 251,000.00 / 334,042.00 | 922,167.00 / 1,053,875.00 | 4,535,584.00 / 3,575,750.00 | 1,179,667.00 / 1,155,375.00 | win, win, win |
| order_text_cold | 183.59 / 136.72 | 1,830.73 / 1,826.17 | 3,358.06 / 3,214.19 | 776.69 / 842.45 | win, win, win |
| order_text_warm | 15.62 / 13.02 | 63.16 / 63.80 | 27.98 / 28.00 | 15.62 / 33.84 | win, win, mixed |

Strict threshold missed.
See the [workload definitions](../../ui/README.md) and [raw samples](results.json).
