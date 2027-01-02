# All results of the matrix workloads

The [summary](README.md) explains the conditions. This page is the output of `python3 -B bench/gpu/report.py bench/results/v0.9-mac-gpu-2/matrix.json.gz`.

Apple M4 Pro, 14 cores, macOS 27.2.1, commit 1f33d6feb324, load average 5.5 to 5.5.

Every device program has a shader cache of its own, in MB: matrix/metal 18.2, matrix/vela-gpu 0.2.

Ratios are the time of the rival divided by the time of the program in the title, so a number above 1 means that this program is faster. W is a win and L a loss: an exact sign test over the paired rounds gives p <= 0.05 and the medians differ by at least 3%. Everything else is inconclusive, =. The tables of first sizes name the smallest size that wins together with every larger one. The word only marks a win at nothing but the largest size. The clock of the GPU changes with its load by a factor of up to five. ~ marks a time whose runs met different clocks, so its median and its ratios belong to none of them. Warm times of two device programs are compared only between repetitions at the same clock. With fewer than 6 rounds that have such repetitions there is no verdict, ?.

## What ran on the device

- matrix/multiply at 16777215, metal: multiply n=16777215 (1x)
- matrix/multiply at 16777215, vela-gpu: linear_multiply n=16777215 (1x)
- matrix/scaleAdd at 16777215, metal: scaleAdd n=16777215 (1x)
- matrix/scaleAdd at 16777215, vela-gpu: linear_scaleAdd n=16777215 (1x)
- matrix/timesVector at 4095, metal: timesVector n=4095 (1x)
- matrix/timesVector at 4095, vela-gpu: linear_timesVector n=4095 (1x)
- matrix/transpose at 4095, metal: transpose n=16769025 (1x)
- matrix/transpose at 4095, vela-gpu: linear_transpose n=16769025 (1x)

## Cold start, whole process

| workload            |  size |  program | shader not cached, ms | shader cached, ms |
| ------------------- | ----: | -------: | --------------------: | ----------------: |
| matrix/multiply     | 65536 |    metal |                  64.3 |                20 |
| matrix/multiply     | 65536 | vela-gpu |                  80.8 |              20.8 |
| matrix/product      |   128 | vela-gpu |                  82.9 |              20.8 |
| matrix/product      |   128 |    metal |                  64.9 |                20 |
| matrix/productWords |   128 |    metal |                  65.7 |                20 |
| matrix/productWords |   128 | vela-gpu |                  88.6 |              21.1 |

## One warm repetition, vela-gpu

| workload            |     size | vela-gpu ms |    vela | vela alt |   rust-1 | rust-1 alt | rust-14 | rust-14 alt |    blood | blood alt |    metal |
| ------------------- | -------: | ----------: | ------: | -------: | -------: | ---------: | ------: | ----------: | -------: | --------: | -------: |
| matrix/multiply     |    65536 |        0.19 | 0.377 L |          | 0.0431 L |            | 0.569 L |             | 0.0423 L |           |   1.03 = |
| matrix/multiply     |  1048576 |       0.428 |  2.58 W |          |  0.257 L |            | 0.297 L |             |  0.257 L |           |  0.972 = |
| matrix/multiply     | 16777215 |       1.26~ |  14.1 W |          |   1.36 W |            | 0.835 L |             |   1.36 W |           | 0.895~ = |
| matrix/scaleAdd     |    65536 |       0.369 | 0.285 L |          | 0.0181 L |            | 0.291 L |             | 0.0182 L |           |  0.949 L |
| matrix/scaleAdd     |  1048576 |       0.315 |   5.1 W |          |  0.291 L |            | 0.396 L |             |  0.292 L |           |   0.74 = |
| matrix/scaleAdd     | 16777215 |       2.77~ |  9.26 W |          |  0.516 L |            | 0.332 L |             |  0.523 L |           | 0.513~ L |
| matrix/timesVector  |      256 |        0.26 | 0.816 L |          | 0.0978 L |            | 0.414 L |             | 0.0975 L |           |  0.904 L |
| matrix/timesVector  |     1024 |       0.673 |   5.1 W |          |  0.713 L |            | 0.246 L |             |  0.713 L |           |    1.9 W |
| matrix/timesVector  |     4095 |       1.51~ |  36.5 W |          |   5.75 W |            | 0.877 L |             |   5.75 W |           | 0.948~ L |
| matrix/transpose    |      256 |       0.163 | 0.355 L |          |  0.254 L |            | 0.697 L |             |  0.251 L |           |  0.956 = |
| matrix/transpose    |     1024 |       0.435 |  2.23 W |          |   2.01 W |            | 0.586 = |             |   1.99 W |           |      1 = |
| matrix/transpose    |     4095 |        1.56 |  49.8 W |          |   24.9 W |            |  4.01 W |             |   30.9 W |           |   1.04 = |
| matrix/product      |      128 |       0.383 |  16.3 W |   6.64 W |    2.3 W |    0.305 L | 0.686 L |     0.342 L |   2.34 W |   0.305 L |   1.03 = |
| matrix/product      |      256 |       0.642 |  83.5 W |   30.6 W |   14.9 W |     1.64 W |   2.3 W |     0.484 L |   14.4 W |    1.64 W |   1.12 = |
| matrix/product      |      512 |       3.09~ |   154 W |   50.2 W |   25.9 W |     2.66 W |  4.15 W |     0.422 L |   25.8 W |    2.65 W |  0.761 L |
| matrix/productWords |      128 |       0.374 |  7.07 W |   6.64 W |   1.93 W |    0.318 L | 0.623 L |     0.347 L |    2.3 W |   0.305 L |    1.1 = |
| matrix/productWords |      256 |       0.708 |  32.3 W |   27.2 W |   13.4 W |     1.49 W |   2.1 W |     0.439 L |     13 W |    1.49 W |  0.994 = |
| matrix/productWords |      512 |        2.41 |    96 W |   63.1 W |   32.4 W |     3.41 W |  5.27 W |     0.513 L |   31.6 W |    3.39 W |  0.914 L |

- blood alt in matrix/product is productByRows
- blood alt in matrix/productWords is productWordsByRows
- rust-1 alt in matrix/product is productByRows
- rust-1 alt in matrix/productWords is productWordsByRows
- rust-14 alt in matrix/product is productByRows
- rust-14 alt in matrix/productWords is productWordsByRows
- vela alt in matrix/product is productByRows
- vela alt in matrix/productWords is productWordsByRows

## One warm repetition, first size from which vela-gpu always wins

| workload            | every CPU program |    vela | vela alt |          rust-1 | rust-1 alt |     rust-14 | rust-14 alt |           blood | blood alt | metal |
| ------------------- | ----------------: | ------: | -------: | --------------: | ---------: | ----------: | ----------: | --------------: | --------: | ----: |
| matrix/multiply     |             never | 1048576 |          | 16777215 (only) |            |       never |             | 16777215 (only) |           | never |
| matrix/scaleAdd     |             never | 1048576 |          |           never |            |       never |             |           never |           | never |
| matrix/timesVector  |             never |    1024 |          |     4095 (only) |            |       never |             |     4095 (only) |           | never |
| matrix/transpose    |       4095 (only) |    1024 |          |            1024 |            | 4095 (only) |             |            1024 |           | never |
| matrix/product      |             never |     128 |      128 |             128 |        256 |         256 |       never |             128 |       256 | never |
| matrix/productWords |             never |     128 |      128 |             128 |        256 |         256 |       never |             128 |       256 | never |

## Complete process with one repetition, vela-auto

| workload            |     size | vela-auto ms |    vela | vela alt |  rust-1 | rust-1 alt | rust-14 | rust-14 alt |   blood | blood alt |
| ------------------- | -------: | -----------: | ------: | -------: | ------: | ---------: | ------: | ----------: | ------: | --------: |
| matrix/multiply     | 16777215 |          101 | 0.927 L |          | 0.669 L |            | 0.668 L |             | 0.669 L |           |
| matrix/scaleAdd     | 16777215 |          111 |  1.01 = |          | 0.619 L |            | 0.617 L |             | 0.612 L |           |
| matrix/timesVector  |     4095 |         50.2 |  1.65 W |          | 0.654 L |            | 0.516 L |             | 0.651 L |           |
| matrix/transpose    |     4095 |         95.7 |  1.62 W |          |  0.89 L |            |  0.51 L |             | 0.981 = |           |
| matrix/product      |      256 |         21.1 |  2.73 W |   1.11 W | 0.624 L |    0.219 L | 0.273 L |     0.189 L |  0.61 L |   0.217 L |
| matrix/product      |      512 |         24.9 |  19.5 W |   6.42 W |   3.4 W |    0.513 L | 0.707 L |      0.25 L |  3.37 W |   0.508 L |
| matrix/product      |     1024 |         43.4 |   110 W |   28.8 W |  20.8 W |      1.7 W |   3.8 W |     0.403 L |  20.7 W |    1.69 W |
| matrix/product      |     2048 |         96.4 | not run |    106 W | not run |     5.76 W | not run |     0.967 = | not run |    5.71 W |
| matrix/productWords |      512 |         23.6 |  10.2 W |   6.64 W |   3.5 W |    0.541 L | 0.739 L |     0.261 L |  3.42 W |   0.535 L |
| matrix/productWords |     1024 |         38.8 |  54.6 W |   31.6 W |  23.1 W |      1.9 W |  4.34 W |     0.432 L |  23.3 W |    1.89 W |

- blood alt in matrix/product is productByRows
- blood alt in matrix/productWords is productWordsByRows
- blood in matrix/product at 2048 was not run: the plain loop needs 8 times the work of size 1024 and runs out of cache. The better order is measured
- rust-1 alt in matrix/product is productByRows
- rust-1 alt in matrix/productWords is productWordsByRows
- rust-1 in matrix/product at 2048 was not run: the plain loop needs 8 times the work of size 1024 and runs out of cache. The better order is measured
- rust-14 alt in matrix/product is productByRows
- rust-14 alt in matrix/productWords is productWordsByRows
- rust-14 in matrix/product at 2048 was not run: the plain loop needs 8 times the work of size 1024 and runs out of cache. The better order is measured
- vela alt in matrix/product is productByRows
- vela alt in matrix/productWords is productWordsByRows
- vela in matrix/product at 2048 was not run: the plain loop needs 8 times the work of size 1024 and runs out of cache. The better order is measured

## Complete process with one repetition, first size from which vela-auto always wins

| workload            | every CPU program |        vela | vela alt | rust-1 |  rust-1 alt |     rust-14 | rust-14 alt | blood |   blood alt |
| ------------------- | ----------------: | ----------: | -------: | -----: | ----------: | ----------: | ----------: | ----: | ----------: |
| matrix/multiply     |             never |       never |          |  never |             |       never |             | never |             |
| matrix/scaleAdd     |             never |       never |          |  never |             |       never |             | never |             |
| matrix/timesVector  |             never | 4095 (only) |          |  never |             |       never |             | never |             |
| matrix/transpose    |             never | 4095 (only) |          |  never |             |       never |             | never |             |
| matrix/product      |             never |         256 |      256 |    512 |        1024 | 1024 (only) |       never |   512 |        1024 |
| matrix/productWords |             never |         512 |      512 |    512 | 1024 (only) | 1024 (only) |       never |   512 | 1024 (only) |

## One warm repetition, vela-auto

| workload            |     size | vela-auto ms |    vela | vela alt |   rust-1 | rust-1 alt |  rust-14 | rust-14 alt |    blood | blood alt |
| ------------------- | -------: | -----------: | ------: | -------: | -------: | ---------: | -------: | ----------: | -------: | --------: |
| matrix/multiply     |    65536 |       0.0821 | 0.873 L |          |    0.1 L |            |   1.32 W |             | 0.0979 L |           |
| matrix/multiply     |  1048576 |        0.595 |  1.86 = |          |  0.185 L |            |  0.214 L |             |  0.185 L |           |
| matrix/multiply     | 16777215 |        1.34~ |  13.3 W |          |   1.28 W |            |  0.787 L |             |   1.28 W |           |
| matrix/scaleAdd     |    65536 |          0.1 |  1.05 W |          | 0.0664 L |            |   1.07 W |             | 0.0668 L |           |
| matrix/scaleAdd     |  1048576 |        0.612 |  2.62 W |          |  0.149 L |            |  0.203 L |             |   0.15 L |           |
| matrix/scaleAdd     | 16777215 |        2.77~ |  9.26 W |          |  0.516 L |            |  0.331 L |             |  0.522 L |           |
| matrix/timesVector  |      256 |        0.211 |     1 = |          |   0.12 L |            |  0.508 L |             |   0.12 L |           |
| matrix/timesVector  |     1024 |        0.848 |  4.05 W |          |  0.565 L |            |  0.195 L |             |  0.565 L |           |
| matrix/timesVector  |     4095 |         1.5~ |  36.9 W |          |   5.81 W |            |  0.887 L |             |   5.81 W |           |
| matrix/transpose    |      256 |       0.0534 |  1.08 W |          |  0.774 L |            |   2.13 W |             |  0.765 L |           |
| matrix/transpose    |     1024 |         0.99 | 0.979 = |          |   0.88 L |            |  0.257 L |             |  0.873 L |           |
| matrix/transpose    |     4095 |         1.47 |  52.7 W |          |   26.4 W |            |   4.25 W |             |   32.7 W |           |
| matrix/product      |      128 |          1.7 |  3.69 W |    1.5 W |  0.521 L |    0.069 L |  0.155 L |    0.0773 L |   0.53 L |  0.0691 L |
| matrix/product      |      256 |        0.728 |  73.7 W |     27 W |   13.1 W |     1.45 W |   2.03 W |     0.427 L |   12.7 W |    1.45 W |
| matrix/product      |      512 |        2.47~ |   192 W |   62.7 W |   32.4 W |     3.33 W |   5.18 W |     0.527 L |   32.2 W |    3.31 W |
| matrix/productWords |      128 |         2.72 | 0.973 = |  0.914 L |  0.265 L |   0.0438 L | 0.0857 L |    0.0477 L |  0.317 L |  0.0419 L |
| matrix/productWords |      256 |        0.719 |  31.8 W |   26.8 W |   13.2 W |     1.47 W |   2.06 W |     0.432 L |   12.8 W |    1.46 W |
| matrix/productWords |      512 |         2.33 |  99.5 W |   65.4 W |   33.6 W |     3.54 W |   5.47 W |     0.532 L |   32.8 W |    3.52 W |

- blood alt in matrix/product is productByRows
- blood alt in matrix/productWords is productWordsByRows
- rust-1 alt in matrix/product is productByRows
- rust-1 alt in matrix/productWords is productWordsByRows
- rust-14 alt in matrix/product is productByRows
- rust-14 alt in matrix/productWords is productWordsByRows
- vela alt in matrix/product is productByRows
- vela alt in matrix/productWords is productWordsByRows

## One warm repetition, first size from which vela-auto always wins

| workload            | every CPU program |            vela | vela alt |          rust-1 | rust-1 alt |     rust-14 | rust-14 alt |           blood | blood alt |
| ------------------- | ----------------: | --------------: | -------: | --------------: | ---------: | ----------: | ----------: | --------------: | --------: |
| matrix/multiply     |             never | 16777215 (only) |          | 16777215 (only) |            |       never |             | 16777215 (only) |           |
| matrix/scaleAdd     |             never |           65536 |          |           never |            |       never |             |           never |           |
| matrix/timesVector  |             never |            1024 |          |     4095 (only) |            |       never |             |     4095 (only) |           |
| matrix/transpose    |       4095 (only) |     4095 (only) |          |     4095 (only) |            | 4095 (only) |             |     4095 (only) |           |
| matrix/product      |             never |             128 |      128 |             256 |        256 |         256 |       never |             256 |       256 |
| matrix/productWords |             never |             256 |      256 |             256 |        256 |         256 |       never |             256 |       256 |

## Device time per repetition

| workload            |     size |                                   vela-gpu ms |                      vela-auto ms (on device) |                                       metal ms |
| ------------------- | -------: | --------------------------------------------: | --------------------------------------------: | ---------------------------------------------: |
| matrix/multiply     |    65536 |                             0.0159 at 338 MHz |                                               |                              0.0121 at 338 MHz |
| matrix/multiply     |  1048576 |                             0.0882 at 338 MHz |                 0.0890 at 338 MHz (95 of 171) |                              0.0736 at 338 MHz |
| matrix/multiply     | 16777215 | 1.23 at 338, 0.89 at 1056, 0.874 at 1578 MHz~ | 1.26 at 338, 0.883 at 796, 0.876 at 1578 MHz~ |  1.01 at 338, 0.879 at 924, 0.863 at 1380 MHz~ |
| matrix/scaleAdd     |    65536 |                             0.0179 at 338 MHz |                                               |                              0.0120 at 338 MHz |
| matrix/scaleAdd     |  1048576 |                             0.0951 at 338 MHz |                0.0962 at 338 MHz (126 of 171) |                              0.0745 at 338 MHz |
| matrix/scaleAdd     | 16777215 |  1.26 at 338, 0.869 at 618, 0.973 at 796 MHz~ |   1.37 at 338, 0.873 at 618, 1.13 at 796 MHz~ | 1.38 at 338, 0.827 at 1182, 0.827 at 1578 MHz~ |
| matrix/timesVector  |      256 |                              0.126 at 338 MHz |                                               |                              0.0843 at 338 MHz |
| matrix/timesVector  |     1024 |                              0.466 at 338 MHz |                 0.487 at 338 MHz (144 of 171) |                                1.03 at 338 MHz |
| matrix/timesVector  |     4095 |  4.11 at 338, 1.67 at 1056, 1.31 at 1578 MHz~ |  4.09 at 338, 1.69 at 1056, 1.32 at 1578 MHz~ |   3.91 at 338, 1.56 at 1056, 1.27 at 1578 MHz~ |
| matrix/transpose    |      256 |                                        0.0150 |                                               |                              0.0136 at 338 MHz |
| matrix/transpose    |     1024 |                             0.0801 at 338 MHz |                                               |                              0.0663 at 338 MHz |
| matrix/transpose    |     4095 |                               1.08 at 338 MHz |                               1.03 at 338 MHz |                                 1.1 at 338 MHz |
| matrix/product      |      128 |                              0.108 at 338 MHz |                   0.109 at 338 MHz (27 of 36) |                              0.0997 at 338 MHz |
| matrix/product      |      256 |                              0.413 at 338 MHz |                              0.412 at 338 MHz |                               0.338 at 338 MHz |
| matrix/product      |      512 |                 2.96 at 338, 1.08 at 924 MHz~ |                 2.95 at 338, 1.08 at 924 MHz~ |                                2.01 at 338 MHz |
| matrix/product      |     1024 |                                               |                               18.1 at 476 MHz |                                                |
| matrix/product      |     2048 |                                               |                              56.1 at 1168 MHz |                                                |
| matrix/productWords |      128 |                                         0.105 |                    0.116 at 338 MHz (2 of 36) |                              0.0997 at 338 MHz |
| matrix/productWords |      256 |                              0.341 at 338 MHz |                              0.341 at 338 MHz |                               0.334 at 338 MHz |
| matrix/productWords |      512 |                               2.09 at 338 MHz |                               2.09 at 338 MHz |                                1.96 at 338 MHz |
| matrix/productWords |     1024 |                                               |                               14.3 at 410 MHz |                                                |

## First loop of a process in the default mode

Without VELA_GPU a loop can come before its shader is ready. Then it runs on the CPU, at once or after it waited. The table has every size at which this happened in the first loop of a process. A number above 1 in the last column is a cost of the default mode and not a fault of the measurement.

| workload            |     size | processes | vela-auto ms | vela ms | vela-auto / vela |
| ------------------- | -------: | --------: | -----------: | ------: | ---------------: |
| matrix/multiply     |  1048576 |    9 of 9 |         1.54 |    1.27 |             1.21 |
| matrix/multiply     | 16777215 |  18 of 18 |         24.5 |    20.6 |             1.19 |
| matrix/scaleAdd     |  1048576 |    9 of 9 |         1.65 |     1.6 |             1.03 |
| matrix/timesVector  |     1024 |    9 of 9 |         3.54 |    3.43 |             1.03 |
| matrix/transpose    |     1024 |    9 of 9 |         1.26 |     1.2 |             1.05 |
| matrix/product      |      128 |    9 of 9 |         6.41 |    6.26 |             1.02 |
| matrix/productWords |      128 |    9 of 9 |         2.72 |    2.65 |             1.03 |

## Clock of the CPU

Every program starts after the same work on one core. The table shows the clock in GHz that this work reached, then the median clock during each program, from the cycles and the CPU time that the kernel counted. In brackets is the part of the CPU time on fast cores if it is below 95%. The last column compares the loops of both Vela builds where the GPU was never offered one, in loops of at least 0.1 ms. One line is one case. It is measured once more if the clocks differ by more than 5%, or 15% for a program that waits for the GPU, or if the last column is more than 10% from 1. If that happens again, the case is not usable and is missing from all other tables. Programs with a thread on every core are shown but not judged, because their clock is lower by design. If only a program that waits for the GPU has too low a clock, only that program is left out of the case, since its own waiting lowers it.

| workload            |     size | measured | at the start | vela | vela alt | vela-gpu | vela-auto | rust-1 | rust-1 alt |    rust-14 | rust-14 alt | blood | blood alt | metal | vela-auto / vela |
| ------------------- | -------: | -------: | -----------: | ---: | -------: | -------: | --------: | -----: | ---------: | ---------: | ----------: | ----: | --------: | ----: | ---------------: |
| matrix/multiply     |    65536 |     cold | 4.01 to 4.03 |      |          |     3.92 |           |        |            |            |             |       |           |  4.00 |                  |
| matrix/multiply     |    65536 |     warm | 4.01 to 4.03 | 3.87 |          |     3.91 |      4.00 |   3.92 |            |       3.66 |             |  3.91 |           |  4.03 |                  |
| matrix/multiply     |  1048576 |     warm | 4.03 to 4.04 | 4.01 |          |     3.92 |      3.93 |   3.96 |            |       3.63 |             |  3.96 |           |  3.99 |                  |
| matrix/multiply     | 16777215 | complete | 4.03 to 4.04 | 4.03 |          |          |      3.98 |   4.03 |            | 3.96 (91%) |             |  4.03 |           |       |                  |
| matrix/multiply     | 16777215 |     warm | 4.01 to 4.03 | 4.01 |          |     3.97 |      3.96 |   4.03 |            | 3.88 (87%) |             |  4.03 |           |  3.97 |                  |
| matrix/scaleAdd     |    65536 |     warm | 4.01 to 4.04 | 3.83 |          |     3.90 |      3.97 |   3.90 |            |       3.62 |             |  3.89 |           |  3.94 |             0.96 |
| matrix/scaleAdd     |  1048576 |     warm | 4.02 to 4.04 | 4.01 |          |     3.92 |      3.93 |   3.92 |            |       3.68 |             |  3.92 |           |  3.95 |                  |
| matrix/scaleAdd     | 16777215 | complete | 4.03 to 4.04 | 4.03 |          |          |      4.00 |   4.03 |            |       4.02 |             |  4.03 |           |       |                  |
| matrix/scaleAdd     | 16777215 |     warm | 4.02 to 4.03 | 4.03 |          |     3.99 |      4.00 |   4.03 |            | 3.84 (90%) |             |  4.02 |           |  3.97 |                  |
| matrix/timesVector  |      256 |     warm | 4.02 to 4.04 | 3.94 |          |     3.88 |      3.97 |   3.80 |            |       3.66 |             |  3.79 |           |  3.92 |             1.00 |
| matrix/timesVector  |     1024 |     warm | 4.03 to 4.04 | 4.03 |          |     3.81 |      3.86 |   3.99 |            | 3.67 (91%) |             |  3.99 |           |  3.76 |                  |
| matrix/timesVector  |     4095 | complete | 4.03 to 4.04 | 4.03 |          |          |      3.97 |   4.03 |            | 3.98 (90%) |             |  4.03 |           |       |                  |
| matrix/timesVector  |     4095 |     warm | 4.03 to 4.04 | 4.03 |          |     3.90 |      3.89 |   4.03 |            | 3.81 (86%) |             |  4.03 |           |  3.90 |                  |
| matrix/transpose    |      256 |     warm | 4.01 to 4.04 | 3.90 |          |     3.90 |      3.96 |   3.89 |            |       3.68 |             |  3.88 |           |  3.95 |                  |
| matrix/transpose    |     1024 |     warm | 4.03 to 4.04 | 4.01 |          |     3.93 |      3.95 |   4.01 |            | 3.80 (87%) |             |  4.01 |           |  3.95 |                  |
| matrix/transpose    |     4095 | complete | 4.03 to 4.04 | 4.03 |          |          |      4.00 |   4.03 |            | 3.92 (91%) |             |  4.03 |           |       |                  |
| matrix/transpose    |     4095 |     warm | 4.03 to 4.04 | 4.03 |          |     3.99 |      3.99 |   4.03 |            | 3.87 (85%) |             |  4.03 |           |  3.97 |                  |
| matrix/product      |      128 |     cold | 4.03 to 4.03 |      |          |     3.87 |           |        |            |            |             |       |           |  3.95 |                  |
| matrix/product      |      128 |     warm | 4.02 to 4.04 | 4.03 |     4.02 |     3.89 |      3.93 |   4.00 |       3.94 | 3.83 (80%) |  3.69 (94%) |  4.00 |      3.94 |  3.94 |                  |
| matrix/product      |      256 | complete | 4.03 to 4.04 | 4.03 |     4.03 |          |      3.90 |   4.02 |       3.98 | 3.82 (74%) |  3.90 (82%) |  4.02 |      3.99 |       |                  |
| matrix/product      |      256 |     warm | 4.03 to 4.04 | 4.03 |     4.03 |     3.90 |      3.89 |   4.03 |       4.00 | 3.83 (83%) |  3.83 (80%) |  4.03 |      4.00 |  3.93 |                  |
| matrix/product      |      512 | complete | 4.03 to 4.04 | 4.03 |     4.03 |          |      3.89 |   4.03 |       4.02 | 3.86 (86%) |  3.88 (76%) |  4.03 |      4.02 |       |                  |
| matrix/product      |      512 |     warm | 4.03 to 4.04 | 4.03 |     4.03 |     3.89 |      3.90 |   4.03 |       4.03 | 3.86 (85%) |  3.82 (84%) |  4.03 |      4.03 |  3.91 |                  |
| matrix/product      |     1024 | complete | 4.03 to 4.04 | 4.03 |     4.03 |          |      3.91 |   4.03 |       4.03 | 3.86 (83%) |  3.86 (83%) |  4.03 |      4.03 |       |                  |
| matrix/product      |     2048 | complete | 4.03 to 4.04 |      |     4.02 |          |      3.91 |        |       4.03 |            |  3.79 (84%) |       |      4.03 |       |                  |
| matrix/productWords |      128 |     cold | 4.01 to 4.03 |      |          |     3.86 |           |        |            |            |             |       |           |  3.94 |                  |
| matrix/productWords |      128 |     warm | 4.03 to 4.04 | 4.02 |     4.01 |     3.90 |      3.94 |   3.99 |       3.93 | 3.82 (79%) |  3.71 (92%) |  4.00 |      3.94 |  3.95 |                  |
| matrix/productWords |      256 |     warm | 4.03 to 4.04 | 4.03 |     4.03 |     3.87 |      3.89 |   4.03 |       4.00 | 3.82 (84%) |  3.83 (82%) |  4.03 |      4.00 |  3.90 |                  |
| matrix/productWords |      512 | complete | 4.03 to 4.04 | 4.03 |     4.03 |          |      3.88 |   4.03 |       4.02 | 3.86 (86%) |  3.89 (74%) |  4.03 |      4.02 |       |                  |
| matrix/productWords |      512 |     warm | 4.03 to 4.04 | 4.03 |     4.03 |     3.84 |      3.85 |   4.03 |       4.03 | 3.86 (84%) |  3.81 (84%) |  4.03 |      4.03 |  3.90 |                  |
| matrix/productWords |     1024 | complete | 4.03 to 4.04 | 4.03 |     4.03 |          |      3.89 |   4.03 |       4.03 | 3.87 (83%) |  3.87 (85%) |  4.03 |      4.03 |       |                  |
