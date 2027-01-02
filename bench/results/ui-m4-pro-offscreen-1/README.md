# Offscreen frames and complex text

Median microseconds per frame or label, forward / reverse. CPU measures the calling thread. Wall time includes GPU completion for all frame cases. The last column compares Vela with BloodUI, GPUI and Rune in order. An asterisk indicates a reference mismatch. Its timings are descriptive only.

| Case | Clock | Vela | BloodUI | GPUI | Rune | Verdicts |
|---|---|---:|---:|---:|---:|---|
| gpu | cpu | 75.334 / 67.375 | 370.667 / 349.375 | 237.542 / 454.750 | 89.292 / 73.083 | win, win, win |
| gpu | wall | 627.792 / 636.375 | 1129.417 / 2114.041 | 688.500 / 869.792 | 622.416 / 431.792 | win, win, mixed |
| seats | cpu | 94.333 / 94.750 | 204.875 / 320.417 | 321.500 / 481.167 | 131.750 / 305.542 | win, win, win |
| seats | wall | 656.209 / 608.958 | 620.542 / 1374.667 | 604.166 / 906.417 | 485.667 / 594.959 | mixed, mixed, mixed |
| editor | cpu | 82.167 / 88.125 | 181.958 / 269.416 | 336.709 / 264.458 | 124.333 / 205.166 | win, win, win |
| editor | wall | 582.000 / 639.000 | 603.875 / 831.750 | 631.333 / 480.042 | 479.292 / 643.708 | win, mixed, mixed |
| latin | cpu | 0.585 / 0.639 | 8.559 / 8.391 | 20.969 / 9.467∗ | 10.115 / 20.323∗ | win, unranked, unranked |
| latin | wall | 0.598 / 0.647 | 8.572 / 8.398 | 21.078 / 9.650∗ | 10.124 / 20.337∗ | win, unranked, unranked |
| marks | cpu | 0.290 / 0.323 | 3.392 / 2.855∗ | 18.017 / 18.631 | 6.742 / 16.142 | unranked, win, win |
| marks | wall | 0.293 / 0.328 | 3.398 / 2.880∗ | 18.184 / 18.781 | 6.763 / 16.521 | unranked, win, win |
| hebrew | cpu | 0.391 / 0.251 | 3.203 / 2.932 | 11.025 / 11.457 | 7.710 / 17.074 | win, win, win |
| hebrew | wall | 0.395 / 0.255 | 3.210 / 2.996 | 11.034 / 11.474 | 7.992 / 17.363 | win, win, win |
| arabic | cpu | 0.314 / 0.371 | 3.164 / 3.154∗ | 13.456 / 13.004 | 7.260 / 20.500 | unranked, win, win |
| arabic | wall | 0.316 / 0.376 | 3.177 / 3.406∗ | 14.288 / 13.022 | 7.267 / 20.551 | unranked, win, win |

## Validation

- GPUI latin had 1536 mismatches across two passes. First at step 0, line 0, position 5 expected (46.69921875, -0.0), received (47.802734, -0.0).
- Rune latin had 1536 mismatches across two passes. First at step 0, line 0, position 5 expected (46.69921875, -0.0), received (47.802734, 19.0).
- BloodUI marks had 1536 mismatches across two passes. First at step 0, line 0, expected 16 glyphs, received 19.
- BloodUI arabic had 1536 mismatches across two passes. First at step 0, line 0, expected 17 glyphs, received 18.

See the [protocol](../../ui/frames/) and [raw data](results.json) for inputs, platform, source hashes and all samples.
