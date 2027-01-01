# Matched UI workloads

Median thread CPU nanoseconds per resize or per label, first pass / reverse pass. Results include three warm-up batches in the raw samples only. The last column compares Vela with BloodUI, GPUI and Rune in that order.

| Workload | Vela | BloodUI | GPUI | Rune | Verdict |
|---|---:|---:|---:|---:|---|
| resize_30 | 2,583.00 / 5,292.00 | 9,041.00 / 9,250.00 | 32,625.00 / 32,750.00 | 11,375.00 / 11,959.00 | win, win, win |
| resize_300 | 24,375.00 / 25,625.00 | 91,125.00 / 94,833.00 | 318,834.00 / 318,417.00 | 110,875.00 / 117,084.00 | win, win, win |
| resize_3000 | 246,625.00 / 258,708.00 | 964,292.00 / 962,292.00 | 3,675,375.00 / 4,657,167.00 | 1,099,917.00 / 1,163,542.00 | win, win, win |
| order_text_cold | 152.98 / 212.89 | 1,819.02 / 1,842.45 | 3,462.89 / 3,411.45 | 794.28 / 826.81 | win, win, win |
| order_text_warm | 13.02 / 12.36 | 64.45 / 64.45 | 30.61 / 29.94 | 33.84 / 16.92 | win, win, win |

Strict pass.
See the [workload definitions](../../ui/README.md) and [raw samples](results.json).
