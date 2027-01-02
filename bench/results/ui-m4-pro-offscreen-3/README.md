# Offscreen frames and complex text

Median microseconds per frame or label, forward / reverse. CPU measures the calling thread. Wall time includes GPU completion for all frame cases. The last column compares Vela with BloodUI, GPUI and Rune in order. An asterisk indicates a reference mismatch. Its timings are descriptive only.

| Case | Clock | Vela | BloodUI | GPUI | Rune | Verdicts |
|---|---|---:|---:|---:|---:|---|
| gpu | cpu | 66.500 / 64.834 | 295.042 / 205.083 | 377.333 / 297.041 | 211.459 / 210.750 | win, win, win |
| gpu | wall | 277.791 / 245.042 | 792.459 / 603.375 | 757.750 / 533.958 | 611.667 / 957.125 | win, win, win |
| seats | cpu | 92.000 / 102.459 | 227.292 / 225.875 | 316.667 / 405.542 | 124.042 / 234.917 | win, win, win |
| seats | wall | 365.958 / 636.042 | 639.000 / 600.583 | 559.125 / 952.208 | 510.000 / 952.708 | mixed, win, win |
| editor | cpu | 100.167 / 98.416 | 304.083 / 201.333 | 405.458 / 349.750 | 312.833 / 214.333 | win, win, win |
| editor | wall | 365.584 / 339.542 | 807.833 / 469.042 | 757.208 / 803.125 | 740.292 / 596.875 | win, win, win |
| latin | cpu | 0.352 / 0.428 | 3.557 / 3.820 | 11.845 / 12.176∗ | 11.892 / 21.253∗ | win, unranked, unranked |
| latin | wall | 0.355 / 0.434 | 3.562 / 3.828 | 11.891 / 12.191∗ | 12.646 / 21.273∗ | win, unranked, unranked |
| marks | cpu | 0.353 / 0.384 | 6.669 / 3.466∗ | 9.863 / 9.962 | 6.677 / 10.268 | unranked, win, win |
| marks | wall | 0.357 / 0.391 | 6.678 / 3.553∗ | 10.184 / 10.018 | 6.737 / 10.754 | unranked, win, win |
| hebrew | cpu | 0.281 / 0.363 | 3.339 / 3.279 | 10.784 / 11.736 | 7.866 / 9.960 | win, win, win |
| hebrew | wall | 0.285 / 0.368 | 3.345 / 3.283 | 10.793 / 11.932 | 7.878 / 9.973 | win, win, win |
| arabic | cpu | 0.307 / 0.361 | 8.159 / 3.363∗ | 23.174 / 15.562 | 9.173 / 9.979 | unranked, win, win |
| arabic | wall | 0.312 / 0.366 | 8.370 / 3.369∗ | 23.514 / 16.107 | 9.241 / 9.992 | unranked, win, win |
| routes | cpu | 17.078 / 7.911 | 9.427 / 4.333∗ | 16.626 / 26.246 | 11.199 / 11.457 | unranked, mixed, mixed |
| routes | wall | 17.296 / 8.135 | 9.888 / 4.341∗ | 16.639 / 28.440 | 11.590 / 11.556 | unranked, mixed, mixed |

## Validation

- GPUI latin had 1536 mismatches across two passes. First at step 0, line 0, position 5 expected (46.69921875, -0.0), received (47.802734, -0.0).
- Rune latin had 1536 mismatches across two passes. First at step 0, line 0, position 5 expected (46.69921875, -0.0), received (47.802734, 19.0).
- BloodUI marks had 1536 mismatches across two passes. First at step 0, line 0, expected 16 glyphs, received 19.
- BloodUI arabic had 1536 mismatches across two passes. First at step 0, line 0, expected 17 glyphs, received 18.
- BloodUI routes had 1536 mismatches across two passes. First at step 0, line 0, glyph 17 expected 1011, received 1009.

See the [protocol](../../ui/frames/) and [raw data](results.json) for inputs, platform, source hashes and all samples.
