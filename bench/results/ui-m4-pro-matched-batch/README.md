# Matched UI workloads

Median thread CPU nanoseconds per resize or per label, first pass / reverse pass. Results include three warm-up batches in the raw samples only. The last column compares Vela with BloodUI, GPUI and Rune in that order.

| Workload | Vela | BloodUI | GPUI | Rune | Verdict |
|---|---:|---:|---:|---:|---|
| resize_30 | 2,542.00 / 2,625.00 | 9,458.00 / 9,417.00 | 31,042.00 / 33,458.00 | 11,334.00 / 24,666.00 | win, win, win |
| resize_300 | 24,250.00 / 36,833.00 | 95,000.00 / 96,292.00 | 303,042.00 / 317,417.00 | 129,875.00 / 124,458.00 | win, win, win |
| resize_3000 | 248,583.00 / 266,250.00 | 971,208.00 / 968,458.00 | 3,574,917.00 / 3,818,417.00 | 1,235,041.00 / 1,157,167.00 | win, win, win |
| order_text_cold | 227.88 / 186.19 | 3,466.80 / 2,009.12 | 3,386.72 / 3,475.27 | 807.30 / 802.08 | win, win, win |
| order_text_warm | 14.98 / 16.92 | 79.42 / 76.17 | 83.33 / 82.67 | 20.19 / 20.83 | win, win, win |

Strict pass.
See the [workload definitions](../../ui/README.md) and [raw samples](results.json).
