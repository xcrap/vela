# Matched UI workloads

Median thread CPU nanoseconds per resize or per label, first pass / reverse pass. Results include three warm-up batches in the raw samples only. The last column compares Vela with BloodUI, GPUI and Rune in that order.

| Workload | Vela | BloodUI | GPUI | Rune | Verdict |
|---|---:|---:|---:|---:|---|
| resize_30 | 8,667.00 / 4,666.00 | 8,916.00 / 9,417.00 | 32,416.00 / 30,625.00 | 11,917.00 / 11,417.00 | mixed, win, win |
| resize_300 | 84,792.00 / 43,250.00 | 91,042.00 / 95,667.00 | 314,333.00 / 300,250.00 | 116,500.00 / 212,500.00 | win, win, win |
| resize_3000 | 459,333.00 / 453,959.00 | 939,916.00 / 987,042.00 | 3,955,583.00 / 4,000,292.00 | 1,233,625.00 / 1,262,334.00 | win, win, win |
| order_text_cold | 167.97 / 204.44 | 1,790.38 / 1,975.27 | 6,270.83 / 3,366.53 | 763.03 / 819.00 | win, win, win |
| order_text_warm | 27.34 / 28.64 | 70.95 / 74.86 | 33.84 / 31.25 | 39.72 / 22.12 | win, win, mixed |

Strict threshold missed.
See the [workload definitions](../../ui/README.md) and [raw samples](results.json).
