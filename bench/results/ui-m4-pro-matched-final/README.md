# Matched UI workloads

Median thread CPU nanoseconds per resize or per label, first pass / reverse pass. Results include three warm-up batches in the raw samples only. The last column compares Vela with BloodUI, GPUI and Rune in that order.

| Workload | Vela | BloodUI | GPUI | Rune | Verdict |
|---|---:|---:|---:|---:|---|
| resize_30 | 8,708.00 / 4,750.00 | 9,042.00 / 8,959.00 | 72,250.00 / 31,000.00 | 11,292.00 / 11,375.00 | win, win, win |
| resize_300 | 44,167.00 / 44,292.00 | 91,500.00 / 91,500.00 | 303,375.00 / 313,417.00 | 215,250.00 / 113,625.00 | win, win, win |
| resize_3000 | 590,584.00 / 462,958.00 | 938,250.00 / 912,375.00 | 3,609,375.00 / 3,545,250.00 | 1,125,958.00 / 1,159,000.00 | win, win, win |
| order_text_cold | 2,124.36 / 1,914.06 | 1,785.80 / 1,945.95 | 3,434.25 / 3,819.66 | 757.81 / 1,399.08 | mixed, win, loss |
| order_text_warm | 25.39 / 24.09 | 73.56 / 70.97 | 50.12 / 31.25 | 38.41 / 41.66 | win, win, win |

Strict threshold missed.
See the [workload definitions](../../ui/README.md) and [raw samples](results.json).
