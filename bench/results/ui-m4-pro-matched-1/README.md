# Matched UI workloads

Median thread CPU nanoseconds per resize or per label, first pass / reverse pass. Results include three warm-up batches in the raw samples only. The last column compares Vela with BloodUI, GPUI and Rune in that order.

| Workload | Vela | BloodUI | GPUI | Rune | Verdict |
|---|---:|---:|---:|---:|---|
| resize_30 | 8,875.00 / 4,834.00 | 9,541.00 / 9,416.00 | 31,292.00 / 70,042.00 | 11,334.00 / 11,375.00 | win, win, win |
| resize_300 | 44,958.00 / 84,042.00 | 204,334.00 / 95,542.00 | 335,625.00 / 321,125.00 | 173,791.00 / 124,167.00 | win, win, win |
| resize_3000 | 520,334.00 / 522,166.00 | 955,417.00 / 1,025,042.00 | 3,699,000.00 / 3,889,750.00 | 1,144,209.00 / 1,195,459.00 | win, win, win |
| order_text_cold | 7,416.02 / 7,259.11 | 4,478.52 / 1,930.98 | 3,425.78 / 3,556.64 | 758.45 / 802.73 | loss, loss, loss |
| order_text_warm | 43.62 / 50.78 | 72.92 / 76.83 | 31.25 / 82.03 | 19.53 / 19.53 | win, mixed, loss |

Strict threshold missed.
See the [workload definitions](../../ui/README.md) and [raw samples](results.json).
