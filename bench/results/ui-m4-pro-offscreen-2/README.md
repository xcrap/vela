# Offscreen frames and complex text

Median microseconds per frame or label, forward / reverse. CPU measures the calling thread. Wall time includes GPU completion for all frame cases. The last column compares Vela with BloodUI, GPUI and Rune in order. An asterisk indicates a reference mismatch. Its timings are descriptive only.

| Case | Clock | Vela | BloodUI | GPUI | Rune | Verdicts |
|---|---|---:|---:|---:|---:|---|
| gpu | cpu | 69.333 / 78.666 | 227.542 / 301.250 | 286.541 / 277.625 | 219.667 / 243.334 | win, win, win |
| gpu | wall | 544.333 / 603.542 | 724.375 / 959.875 | 602.334 / 634.792 | 612.250 / 861.792 | win, win, win |
| seats | cpu | 106.417 / 109.875 | 228.375 / 241.792 | 538.417 / 400.041 | 319.708 / 234.125 | win, win, win |
| seats | wall | 565.292 / 919.958 | 653.209 / 636.959 | 943.708 / 793.166 | 715.500 / 687.667 | mixed, mixed, mixed |
| editor | cpu | 110.625 / 96.875 | 227.667 / 190.542 | 417.625 / 315.541 | 222.917 / 121.583 | win, win, win |
| editor | wall | 522.708 / 609.375 | 649.750 / 415.917 | 832.750 / 599.125 | 617.667 / 365.958 | mixed, mixed, mixed |
| latin | cpu | 0.402 / 0.435 | 4.087 / 3.953 | 12.294 / 11.909∗ | 11.277 / 11.536∗ | win, unranked, unranked |
| latin | wall | 0.406 / 0.443 | 4.253 / 3.958 | 12.993 / 11.922∗ | 15.365 / 12.921∗ | win, unranked, unranked |
| marks | cpu | 0.379 / 0.382 | 3.053 / 3.586∗ | 9.557 / 10.013 | 15.750 / 10.283 | unranked, win, win |
| marks | wall | 0.382 / 0.387 | 3.059 / 3.595∗ | 9.635 / 10.030 | 15.950 / 10.858 | unranked, win, win |
| hebrew | cpu | 0.374 / 0.372 | 3.747 / 3.328 | 12.013 / 13.147 | 9.586 / 18.138 | win, win, win |
| hebrew | wall | 0.378 / 0.378 | 3.766 / 3.333 | 12.020 / 13.161 | 9.602 / 18.443 | win, win, win |
| arabic | cpu | 0.296 / 0.335 | 6.400 / 3.279∗ | 16.517 / 14.241 | 9.408 / 19.628 | unranked, win, win |
| arabic | wall | 0.299 / 0.340 | 6.777 / 3.285∗ | 21.095 / 14.758 | 9.418 / 21.762 | unranked, win, win |
| routes | cpu | 13.552 / 7.096 | 4.832 / 4.267∗ | 16.191 / 15.126 | 23.643 / 11.474 | unranked, win, win |
| routes | wall | 14.087 / 7.102 | 5.118 / 4.273∗ | 16.861 / 15.156 | 27.280 / 11.486 | unranked, win, win |

## Validation

- GPUI latin had 1536 mismatches across two passes. First at step 0, line 0, position 5 expected (46.69921875, -0.0), received (47.802734, -0.0).
- Rune latin had 1536 mismatches across two passes. First at step 0, line 0, position 5 expected (46.69921875, -0.0), received (47.802734, 19.0).
- BloodUI marks had 1536 mismatches across two passes. First at step 0, line 0, expected 16 glyphs, received 19.
- BloodUI arabic had 1536 mismatches across two passes. First at step 0, line 0, expected 17 glyphs, received 18.
- BloodUI routes had 1536 mismatches across two passes. First at step 0, line 0, glyph 17 expected 1011, received 1009.

See the [protocol](../../ui/frames/) and [raw data](results.json) for inputs, platform, source hashes and all samples.
