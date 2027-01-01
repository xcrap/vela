# Matched UI workloads

Median thread CPU nanoseconds per resize or per label, first pass / reverse pass. Results include three warm-up batches in the raw samples only. The last column compares Vela with BloodUI, GPUI and Rune in that order.

| Workload | Vela | BloodUI | GPUI | Rune | Verdict |
|---|---:|---:|---:|---:|---|
| resize_30 | 2,500.00 / 5,375.00 | 9,417.00 / 9,583.00 | 71,833.00 / 32,459.00 | 24,458.00 / 12,000.00 | win, win, win |
| resize_300 | 24,375.00 / 27,041.00 | 95,834.00 / 95,416.00 | 309,625.00 / 319,458.00 | 117,084.00 / 116,833.00 | win, win, win |
| resize_3000 | 257,875.00 / 421,000.00 | 1,003,334.00 / 996,708.00 | 3,739,459.00 / 4,095,458.00 | 1,158,250.00 / 1,166,417.00 | win, win, win |
| order_text_cold | 278.00 / 271.48 | 1,978.52 / 1,981.12 | 3,431.64 / 3,434.25 | 833.98 / 858.06 | win, win, win |
| order_text_warm | 9.77 / 13.67 | 65.75 / 65.75 | 29.94 / 76.17 | 33.86 / 16.92 | win, win, win |

Strict pass.
See the [workload definitions](../../ui/README.md) and [raw samples](results.json).
