# All results of the matrix workloads

The [summary](README.md) explains the conditions. This page is the output of `python3 -B bench/gpu/report.py bench/results/v0.9-mac-gpu/matrix.json.gz`.

Apple M4 Pro, 14 cores, macOS 27.2.1, commit 6d93355edea1, load average 5.5 to 5.5.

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
- matrix/product at 2048, metal: product n=4194304 (1x)
- matrix/product at 2048, vela-gpu: linear_product n=4194304 (1x)
- matrix/productWords at 1024, metal: productWords n=1048576 (1x)
- matrix/productWords at 1024, vela-gpu: linear_productWords n=1048576 (1x)

## Cold start, whole process

| workload            |  size |  program | shader not cached, ms | shader cached, ms |
| ------------------- | ----: | -------: | --------------------: | ----------------: |
| matrix/multiply     | 65536 |    metal |                  62.2 |              19.4 |
| matrix/multiply     | 65536 | vela-gpu |                  83.9 |              20.5 |
| matrix/scaleAdd     | 65536 |    metal |                  62.7 |              19.7 |
| matrix/scaleAdd     | 65536 | vela-gpu |                  83.8 |              20.3 |
| matrix/timesVector  |   256 |    metal |                  63.5 |              20.2 |
| matrix/timesVector  |   256 | vela-gpu |                    85 |              20.7 |
| matrix/transpose    |   256 |    metal |                  63.1 |              20.1 |
| matrix/transpose    |   256 | vela-gpu |                  84.7 |              20.6 |
| matrix/product      |   128 | vela-gpu |                    85 |              20.9 |
| matrix/product      |   128 |    metal |                  63.9 |                20 |
| matrix/productWords |   128 |    metal |                  64.3 |              19.6 |
| matrix/productWords |   128 | vela-gpu |                  91.2 |              19.9 |

## Complete process with one repetition, vela-gpu

| workload            |     size | vela-gpu ms |    vela | vela alt |  rust-1 | rust-1 alt | rust-14 | rust-14 alt |   blood | blood alt |   metal |
| ------------------- | -------: | ----------: | ------: | -------: | ------: | ---------: | ------: | ----------: | ------: | --------: | ------: |
| matrix/multiply     | 16777215 |        96.2 | 0.959 L |          | 0.692 L |            |  0.69 L |             | 0.689 L |           | 0.851 L |
| matrix/scaleAdd     | 16777215 |         112 |  1.01 = |          | 0.625 L |            | 0.621 L |             | 0.629 L |           | 0.781 L |
| matrix/timesVector  |     4095 |        51.4 |  1.61 W |          | 0.635 L |            | 0.501 L |             | 0.641 L |           | 0.861 L |
| matrix/transpose    |     4095 |        97.6 |   1.6 W |          | 0.883 L |            | 0.514 L |             | 0.973 = |           | 0.645 L |
| matrix/product      |      256 |          22 |  2.58 W |   1.03 = | 0.577 L |    0.194 L |  0.25 L |     0.164 L | 0.569 L |   0.183 L | 0.894 L |
| matrix/product      |      512 |        34.8 |  13.9 W |   4.58 W |  2.42 W |    0.357 L |  0.51 L |     0.174 L |  2.41 W |   0.352 L | 0.642 L |
| matrix/product      |     1024 |        68.3 |  69.8 W |   18.2 W |  13.1 W |     1.07 = |  2.36 W |     0.257 L |  13.2 W |    1.06 = | 0.572 L |
| matrix/product      |     2048 |         244 | not run |   41.5 W | not run |     2.25 W | not run |     0.379 L | not run |    2.24 W |  0.37 L |
| matrix/productWords |      512 |        23.1 |  10.5 W |   6.74 W |  3.54 W |    0.537 L | 0.785 L |     0.257 L |  3.47 W |   0.537 L | 0.968 = |
| matrix/productWords |     1024 |        40.4 |  52.4 W |   30.3 W |  22.1 W |     1.81 W |  4.15 W |     0.417 L |  22.2 W |     1.8 W | 0.958 L |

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

## Complete process with one repetition, first size from which vela-gpu always wins

| workload            | every CPU program |        vela | vela alt | rust-1 |  rust-1 alt |     rust-14 | rust-14 alt | blood |   blood alt | metal |
| ------------------- | ----------------: | ----------: | -------: | -----: | ----------: | ----------: | ----------: | ----: | ----------: | ----: |
| matrix/multiply     |             never |       never |          |  never |             |       never |             | never |             | never |
| matrix/scaleAdd     |             never |       never |          |  never |             |       never |             | never |             | never |
| matrix/timesVector  |             never | 4095 (only) |          |  never |             |       never |             | never |             | never |
| matrix/transpose    |             never | 4095 (only) |          |  never |             |       never |             | never |             | never |
| matrix/product      |             never |         256 |      512 |    512 | 2048 (only) | 1024 (only) |       never |   512 | 2048 (only) | never |
| matrix/productWords |             never |         512 |      512 |    512 | 1024 (only) | 1024 (only) |       never |   512 | 1024 (only) | never |

## One warm repetition, vela-gpu

| workload            |     size | vela-gpu ms |    vela | vela alt |   rust-1 | rust-1 alt | rust-14 | rust-14 alt |    blood | blood alt |    metal |
| ------------------- | -------: | ----------: | ------: | -------: | -------: | ---------: | ------: | ----------: | -------: | --------: | -------: |
| matrix/multiply     |    65536 |       0.137 | 0.524 L |          | 0.0596 L |            | 0.812 L |             | 0.0587 L |           |   1.03 = |
| matrix/multiply     |  1048576 |       0.249 |  4.41 W |          |  0.442 L |            | 0.511 L |             |  0.441 L |           |  0.855 L |
| matrix/multiply     | 16777215 |        1.69 |  10.4 W |          |   1.01 = |            | 0.623 L |             |   1.01 = |           |  0.768 L |
| matrix/scaleAdd     |    65536 |       0.139 | 0.753 L |          | 0.0481 L |            | 0.766 L |             | 0.0481 L |           |  0.993 = |
| matrix/scaleAdd     |  1048576 |       0.344 |  4.66 W |          |  0.266 L |            | 0.362 L |             |  0.267 L |           |  0.761 = |
| matrix/scaleAdd     | 16777215 |       2.73~ |  9.38 W |          |  0.521 L |            | 0.338 L |             |  0.528 L |           |  0.518 L |
| matrix/timesVector  |      256 |        0.35 | 0.606 L |          | 0.0728 L |            | 0.309 L |             | 0.0724 L |           |  0.567 = |
| matrix/timesVector  |     1024 |       0.988 |  3.47 W |          |  0.485 L |            | 0.166 L |             |  0.485 L |           |    1.3 W |
| matrix/timesVector  |     4095 |        2.4~ |    23 W |          |   3.63 W |            | 0.554 L |             |   3.63 W |           | 0.729~ L |
| matrix/transpose    |      256 |       0.136 | 0.425 L |          |  0.304 L |            | 0.824 L |             |    0.3 L |           |  0.986 = |
| matrix/transpose    |     1024 |       0.241 |  3.99 W |          |   3.57 W |            |  1.07 W |             |   3.69 W |           |  0.885 = |
| matrix/transpose    |     4095 |        1.51 |  51.2 W |          |   25.7 W |            |  4.12 W |             |   31.8 W |           |  0.827 L |
| matrix/product      |      128 |       0.552 |  11.3 W |    4.6 W |    1.6 W |    0.212 L | 0.476 L |     0.233 L |   1.62 W |   0.212 L |  0.508 = |
| matrix/product      |      256 |        1.94 |  27.6 W |   10.1 W |   4.91 W |    0.544 L |  0.74 L |     0.165 L |   4.77 W |   0.543 L |  0.246 L |
| matrix/product      |      512 |       4.94~ |  96.1 W |   31.3 W |   16.2 W |     1.66 W |  2.76 W |     0.266 L |   16.1 W |    1.65 W |        ? |
| matrix/productWords |      128 |        0.25 |  10.6 W |   9.85 W |   2.91 W |    0.476 L | 0.936 L |     0.541 L |   3.44 W |   0.456 L |   1.42 = |
| matrix/productWords |      256 |       0.479 |  47.7 W |   40.8 W |   19.8 W |      2.2 W |  2.99 W |     0.646 L |   19.2 W |    2.19 W |   1.01 = |
| matrix/productWords |      512 |        2.16 |   107 W |   70.3 W |     36 W |      3.8 W |  6.44 W |     0.553 L |   35.2 W |    3.78 W |   1.03 = |

- blood alt in matrix/product is productByRows
- blood alt in matrix/productWords is productWordsByRows
- rust-1 alt in matrix/product is productByRows
- rust-1 alt in matrix/productWords is productWordsByRows
- rust-14 alt in matrix/product is productByRows
- rust-14 alt in matrix/productWords is productWordsByRows
- vela alt in matrix/product is productByRows
- vela alt in matrix/productWords is productWordsByRows

## One warm repetition, first size from which vela-gpu always wins

| workload            | every CPU program |    vela | vela alt |      rust-1 | rust-1 alt |    rust-14 | rust-14 alt |       blood |  blood alt | metal |
| ------------------- | ----------------: | ------: | -------: | ----------: | ---------: | ---------: | ----------: | ----------: | ---------: | ----: |
| matrix/multiply     |             never | 1048576 |          |       never |            |      never |             |       never |            | never |
| matrix/scaleAdd     |             never | 1048576 |          |       never |            |      never |             |       never |            | never |
| matrix/timesVector  |             never |    1024 |          | 4095 (only) |            |      never |             | 4095 (only) |            | never |
| matrix/transpose    |              1024 |    1024 |          |        1024 |            |       1024 |             |        1024 |            | never |
| matrix/product      |             never |     128 |      128 |         128 | 512 (only) | 512 (only) |       never |         128 | 512 (only) | never |
| matrix/productWords |             never |     128 |      128 |         128 |        256 |        256 |       never |         128 |        256 | never |

## Complete process with one repetition, vela-auto

| workload            |     size | vela-auto ms |    vela | vela alt |  rust-1 | rust-1 alt | rust-14 | rust-14 alt |   blood | blood alt |
| ------------------- | -------: | -----------: | ------: | -------: | ------: | ---------: | ------: | ----------: | ------: | --------: |
| matrix/multiply     | 16777215 |         96.6 | 0.955 L |          |  0.69 L |            | 0.688 L |             | 0.687 L |           |
| matrix/scaleAdd     | 16777215 |          112 |  1.01 = |          | 0.627 L |            | 0.622 L |             |  0.63 L |           |
| matrix/timesVector  |     4095 |         51.5 |  1.61 W |          | 0.634 L |            |   0.5 L |             |  0.64 L |           |
| matrix/transpose    |     4095 |         97.4 |   1.6 W |          | 0.885 L |            | 0.515 L |             | 0.975 = |           |
| matrix/product      |      256 |         21.8 |  2.61 W |   1.04 W | 0.584 L |    0.197 L | 0.253 L |     0.166 L | 0.576 L |   0.185 L |
| matrix/product      |      512 |         34.8 |  13.9 W |   4.57 W |  2.42 W |    0.356 L | 0.509 L |     0.174 L |   2.4 W |   0.352 L |
| matrix/product      |     1024 |        67.8~ |  70.4 W |   18.4 W |  13.2 W |     1.08 = |  2.38 W |     0.259 L |  13.3 W |    1.07 = |
| matrix/product      |     2048 |          244 | not run |   41.4 W | not run |     2.25 W | not run |     0.378 L | not run |    2.24 W |
| matrix/productWords |      512 |         22.7 |  10.7 W |   6.87 W |  3.61 W |    0.548 L |   0.8 L |     0.262 L |  3.54 W |   0.547 L |
| matrix/productWords |     1024 |         40.3 |  52.5 W |   30.4 W |  22.2 W |     1.81 W |  4.16 W |     0.418 L |  22.3 W |    1.81 W |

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
| matrix/product      |             never |         256 |      256 |    512 | 2048 (only) | 1024 (only) |       never |   512 | 2048 (only) |
| matrix/productWords |             never |         512 |      512 |    512 | 1024 (only) | 1024 (only) |       never |   512 | 1024 (only) |

## One warm repetition, vela-auto

| workload            |     size | vela-auto ms |    vela | vela alt |   rust-1 | rust-1 alt |  rust-14 | rust-14 alt |    blood | blood alt |
| ------------------- | -------: | -----------: | ------: | -------: | -------: | ---------: | -------: | ----------: | -------: | --------: |
| matrix/multiply     |    65536 |       0.0674 |  1.06 W |          |  0.121 L |            |   1.65 W |             |  0.119 L |           |
| matrix/multiply     |  1048576 |         1.11 | 0.987 = |          | 0.0988 L |            |  0.114 L |             | 0.0987 L |           |
| matrix/multiply     | 16777215 |         1.71 |  10.3 W |          |  0.999 = |            |  0.618 L |             |      1 = |           |
| matrix/scaleAdd     |    65536 |          0.1 |  1.04 W |          | 0.0668 L |            |   1.06 W |             | 0.0668 L |           |
| matrix/scaleAdd     |  1048576 |        0.555 |  2.89 W |          |  0.165 L |            |  0.224 L |             |  0.165 L |           |
| matrix/scaleAdd     | 16777215 |        2.61~ |  9.81 W |          |  0.545 L |            |  0.354 L |             |  0.553 L |           |
| matrix/timesVector  |      256 |        0.211 |  1.01 = |          |  0.121 L |            |  0.513 L |             |   0.12 L |           |
| matrix/timesVector  |     1024 |        0.991 |  3.46 W |          |  0.484 L |            |  0.166 L |             |  0.484 L |           |
| matrix/timesVector  |     4095 |        2.41~ |  22.9 W |          |   3.62 W |            |  0.551 L |             |   3.61 W |           |
| matrix/transpose    |      256 |       0.0533 |  1.08 W |          |  0.775 L |            |    2.1 W |             |  0.766 L |           |
| matrix/transpose    |     1024 |         1.01 | 0.951 L |          |  0.851 L |            |  0.254 L |             |  0.879 L |           |
| matrix/transpose    |     4095 |         1.68 |    46 W |          |   23.1 W |            |   3.71 W |             |   28.6 W |           |
| matrix/product      |      128 |         1.71 |  3.65 W |   1.49 W |  0.517 L |   0.0685 L |  0.154 L |    0.0752 L |  0.524 L |  0.0685 L |
| matrix/product      |      256 |         1.93 |  27.8 W |   10.2 W |   4.94 W |    0.547 L |  0.745 L |     0.166 L |    4.8 W |   0.546 L |
| matrix/product      |      512 |        4.89~ |  97.2 W |   31.7 W |   16.4 W |     1.68 W |   2.79 W |     0.269 L |   16.3 W |    1.67 W |
| matrix/productWords |      128 |         2.69 | 0.982 = |  0.915 L |   0.27 L |   0.0442 L | 0.0869 L |    0.0503 L |  0.319 L |  0.0423 L |
| matrix/productWords |      256 |        0.476 |    48 W |   41.1 W |   19.9 W |     2.22 W |   3.01 W |      0.65 L |   19.4 W |    2.21 W |
| matrix/productWords |      512 |         2.23 |   104 W |   68.2 W |   34.9 W |     3.68 W |   6.24 W |     0.536 L |   34.1 W |    3.67 W |

- blood alt in matrix/product is productByRows
- blood alt in matrix/productWords is productWordsByRows
- rust-1 alt in matrix/product is productByRows
- rust-1 alt in matrix/productWords is productWordsByRows
- rust-14 alt in matrix/product is productByRows
- rust-14 alt in matrix/productWords is productWordsByRows
- vela alt in matrix/product is productByRows
- vela alt in matrix/productWords is productWordsByRows

## One warm repetition, first size from which vela-auto always wins

| workload            | every CPU program |            vela | vela alt |      rust-1 | rust-1 alt |     rust-14 | rust-14 alt |       blood |  blood alt |
| ------------------- | ----------------: | --------------: | -------: | ----------: | ---------: | ----------: | ----------: | ----------: | ---------: |
| matrix/multiply     |             never | 16777215 (only) |          |       never |            |       never |             |       never |            |
| matrix/scaleAdd     |             never |           65536 |          |       never |            |       never |             |       never |            |
| matrix/timesVector  |             never |            1024 |          | 4095 (only) |            |       never |             | 4095 (only) |            |
| matrix/transpose    |       4095 (only) |     4095 (only) |          | 4095 (only) |            | 4095 (only) |             | 4095 (only) |            |
| matrix/product      |             never |             128 |      128 |         256 | 512 (only) |  512 (only) |       never |         256 | 512 (only) |
| matrix/productWords |             never |             256 |      256 |         256 |        256 |         256 |       never |         256 |        256 |

## Device time per repetition

| workload            |     size |                                   vela-gpu ms |                     vela-auto ms (on device) |                                    metal ms |
| ------------------- | -------: | --------------------------------------------: | -------------------------------------------: | ------------------------------------------: |
| matrix/multiply     |    65536 |                             0.0141 at 338 MHz |                                              |                           0.0119 at 338 MHz |
| matrix/multiply     |  1048576 |                              0.105 at 338 MHz |                 0.105 at 338 MHz (84 of 171) |                           0.0730 at 338 MHz |
| matrix/multiply     | 16777215 |                               1.48 at 338 MHz |                              1.49 at 338 MHz |                             1.06 at 338 MHz |
| matrix/scaleAdd     |    65536 |                             0.0154 at 338 MHz |                                              |                           0.0119 at 338 MHz |
| matrix/scaleAdd     |  1048576 |                              0.104 at 338 MHz |                0.105 at 338 MHz (126 of 171) |                           0.0739 at 338 MHz |
| matrix/scaleAdd     | 16777215 | 1.41 at 338, 0.947 at 618, 0.879 at 1056 MHz~ | 1.43 at 338, 0.884 at 618, 0.933 at 796 MHz~ |                             1.25 at 338 MHz |
| matrix/timesVector  |      256 |                              0.231 at 338 MHz |                                              |                           0.0831 at 338 MHz |
| matrix/timesVector  |     1024 |                              0.871 at 338 MHz |                0.871 at 338 MHz (144 of 171) |                             1.03 at 338 MHz |
| matrix/timesVector  |     4095 |  2.49 at 924, 2.17 at 1056, 1.75 at 1578 MHz~ | 2.48 at 924, 2.18 at 1056, 1.74 at 1578 MHz~ | 3.9 at 338, 1.55 at 1056, 1.27 at 1578 MHz~ |
| matrix/transpose    |      256 |                             0.0143 at 338 MHz |                                              |                                      0.0135 |
| matrix/transpose    |     1024 |                             0.0946 at 338 MHz |                                              |                           0.0640 at 338 MHz |
| matrix/transpose    |     4095 |                                1.3 at 338 MHz |                              1.29 at 338 MHz |                             1.07 at 338 MHz |
| matrix/product      |      128 |                              0.318 at 338 MHz |                  0.318 at 338 MHz (27 of 36) |                           0.0980 at 338 MHz |
| matrix/product      |      256 |                               1.72 at 338 MHz |                              1.72 at 338 MHz |                            0.338 at 338 MHz |
| matrix/product      |      512 |  4.94 at 924, 4.21 at 1056, 2.82 at 1578 MHz~ | 13.6 at 338, 4.21 at 1056, 2.85 at 1578 MHz~ |                                2 at 338 MHz |
| matrix/product      |     1024 |                               43.9 at 771 MHz |                                35.8 to 52.9~ |                             15.9 at 338 MHz |
| matrix/product      |     2048 |                               205 at 1373 MHz |                              204 at 1378 MHz |                             53.9 at 787 MHz |
| matrix/productWords |      128 |                              0.102 at 338 MHz |                   0.113 at 338 MHz (3 of 36) |                           0.0980 at 338 MHz |
| matrix/productWords |      256 |                              0.334 at 338 MHz |                             0.335 at 338 MHz |                            0.331 at 338 MHz |
| matrix/productWords |      512 |                               1.95 at 338 MHz |                              1.95 at 338 MHz |                             1.95 at 338 MHz |
| matrix/productWords |     1024 |                               16.5 at 338 MHz |                              16.4 at 338 MHz |                             15.5 at 338 MHz |

## First loop of a process in the default mode

Without VELA_GPU a loop can come before its shader is ready. Then it runs on the CPU, at once or after it waited. The table has every size at which this happened in the first loop of a process. A number above 1 in the last column is a cost of the default mode and not a fault of the measurement.

| workload            |     size | processes | vela-auto ms | vela ms | vela-auto / vela |
| ------------------- | -------: | --------: | -----------: | ------: | ---------------: |
| matrix/multiply     |  1048576 |    9 of 9 |         1.32 |    1.28 |             1.04 |
| matrix/multiply     | 16777215 |  18 of 18 |         20.9 |    20.3 |             1.03 |
| matrix/scaleAdd     |  1048576 |    9 of 9 |         1.65 |     1.6 |             1.03 |
| matrix/timesVector  |     1024 |    9 of 9 |         3.53 |    3.43 |             1.03 |
| matrix/transpose    |     1024 |    9 of 9 |         1.28 |    1.18 |             1.09 |
| matrix/product      |      128 |    9 of 9 |          6.4 |    6.25 |             1.03 |
| matrix/productWords |      128 |    9 of 9 |         2.72 |    2.64 |             1.03 |

## Clock of the CPU

Every program starts after the same work on one core. The table shows the clock in GHz that this work reached, then the median clock during each program, from the cycles and the CPU time that the kernel counted. In brackets is the part of the CPU time on fast cores if it is below 95%. The last column compares the loops of both Vela builds where the GPU was never offered one, in loops of at least 0.1 ms. One line is one case. It is measured once more if the clocks differ by more than 5%, or 15% for a program that waits for the GPU, or if the last column is more than 10% from 1. If that happens again, the case is not usable and is missing from all other tables. Programs with a thread on every core are shown but not judged, because their clock is lower by design.

| workload            |     size | measured | at the start | vela | vela alt | vela-gpu | vela-auto | rust-1 | rust-1 alt |    rust-14 | rust-14 alt | blood | blood alt | metal | vela-auto / vela |
| ------------------- | -------: | -------: | -----------: | ---: | -------: | -------: | --------: | -----: | ---------: | ---------: | ----------: | ----: | --------: | ----: | ---------------: |
| matrix/multiply     |    65536 |     cold | 4.04 to 4.04 |      |          |     3.98 |           |        |            |            |             |       |           |  4.10 |                  |
| matrix/multiply     |    65536 |     warm | 4.04 to 4.04 | 3.87 |          |     3.96 |      4.01 |   3.92 |            |       3.54 |             |  3.92 |           |  4.05 |                  |
| matrix/multiply     |  1048576 |     warm | 4.04 to 4.04 | 4.02 |          |     3.96 |      3.95 |   4.03 |            | 3.65 (95%) |             |  4.00 |           |  4.04 |                  |
| matrix/multiply     | 16777215 | complete | 4.04 to 4.04 | 4.04 |          |     4.01 |      4.00 |   4.04 |            | 3.97 (93%) |             |  4.05 |           |  4.05 |                  |
| matrix/multiply     | 16777215 |     warm | 4.04 to 4.04 | 4.04 |          |     3.94 |      3.95 |   4.04 |            | 3.88 (89%) |             |  4.04 |           |  3.96 |                  |
| matrix/scaleAdd     |    65536 |     cold | 4.04 to 4.04 |      |          |     3.92 |           |        |            |            |             |       |           |  3.99 |                  |
| matrix/scaleAdd     |    65536 |     warm | 4.04 to 4.04 | 3.83 |          |     3.90 |      3.98 |   3.91 |            |       3.61 |             |  3.90 |           |  3.98 |             0.96 |
| matrix/scaleAdd     |  1048576 |     warm | 4.04 to 4.04 | 4.02 |          |     3.94 |      3.95 |   3.93 |            |       3.69 |             |  3.93 |           |  4.00 |                  |
| matrix/scaleAdd     | 16777215 | complete | 4.04 to 4.04 | 4.04 |          |     4.01 |      4.01 |   4.04 |            |       4.03 |             |  4.04 |           |  4.03 |                  |
| matrix/scaleAdd     | 16777215 |     warm | 4.04 to 4.04 | 4.04 |          |     4.00 |      4.00 |   4.03 |            | 3.85 (91%) |             |  4.04 |           |  3.96 |                  |
| matrix/timesVector  |      256 |     cold | 4.04 to 4.04 |      |          |     3.91 |           |        |            |            |             |       |           |  3.96 |                  |
| matrix/timesVector  |      256 |     warm | 4.04 to 4.04 | 3.95 |          |     3.90 |      3.98 |   3.80 |            |       3.67 |             |  3.81 |           |  3.94 |             0.99 |
| matrix/timesVector  |     1024 |     warm | 4.04 to 4.04 | 4.04 |          |     3.92 |      3.94 |   4.00 |            | 3.65 (92%) |             |  4.00 |           |  3.67 |                  |
| matrix/timesVector  |     4095 | complete | 4.04 to 4.04 | 4.04 |          |     3.99 |      3.99 |   4.04 |            | 3.98 (91%) |             |  4.04 |           |  4.00 |                  |
| matrix/timesVector  |     4095 |     warm | 4.04 to 4.04 | 4.04 |          |     3.88 |      3.88 |   4.04 |            | 3.80 (86%) |             |  4.04 |           |  3.87 |                  |
| matrix/transpose    |      256 |     cold | 4.02 to 4.03 |      |          |     3.89 |           |        |            |            |             |       |           |  3.95 |                  |
| matrix/transpose    |      256 |     warm | 4.04 to 4.04 | 3.91 |          |     3.91 |      4.00 |   3.88 |            |       3.64 |             |  3.88 |           |  3.96 |                  |
| matrix/transpose    |     1024 |     warm | 4.02 to 4.04 | 4.02 |          |     3.92 |      3.95 |   4.01 |            | 3.78 (89%) |             |  3.99 |           |  3.95 |                  |
| matrix/transpose    |     4095 | complete | 4.02 to 4.04 | 4.03 |          |     3.99 |      4.00 |   4.04 |            | 3.92 (89%) |             |  4.04 |           |  4.02 |                  |
| matrix/transpose    |     4095 |     warm | 4.04 to 4.04 | 4.03 |          |     3.99 |      3.99 |   4.04 |            | 3.87 (86%) |             |  4.04 |           |  3.98 |                  |
| matrix/product      |      128 |     cold | 4.04 to 4.04 |      |          |     3.91 |           |        |            |            |             |       |           |  3.96 |                  |
| matrix/product      |      128 |     warm | 4.04 to 4.04 | 4.04 |     4.03 |     3.91 |      3.94 |   4.00 |       3.93 | 3.83 (82%) |        3.73 |  4.00 |      3.93 |  3.96 |                  |
| matrix/product      |      256 | complete | 4.04 to 4.04 | 4.04 |     4.04 |     3.92 |      3.92 |   4.03 |       3.99 | 3.85 (79%) |  3.89 (83%) |  4.03 |      3.99 |  3.97 |                  |
| matrix/product      |      256 |     warm | 4.04 to 4.04 | 4.04 |     4.04 |     3.91 |      3.91 |   4.04 |       4.01 | 3.82 (82%) |  3.81 (80%) |  4.04 |      4.01 |  3.94 |                  |
| matrix/product      |      512 | complete | 4.04 to 4.04 | 4.04 |     4.04 |     3.92 |      3.91 |   4.04 |       4.03 | 3.86 (85%) |  3.88 (79%) |  4.04 |      4.03 |  3.95 |                  |
| matrix/product      |      512 |     warm | 4.04 to 4.04 | 4.04 |     4.04 |     3.81 |      3.83 |   4.04 |       4.04 | 3.86 (84%) |  3.82 (83%) |  4.04 |      4.04 |  3.90 |                  |
| matrix/product      |     1024 | complete | 4.04 to 4.04 | 4.03 |     4.04 |     3.85 |      3.87 |   4.04 |       4.04 | 3.86 (83%) |  3.87 (84%) |  4.04 |      4.04 |  3.96 |                  |
| matrix/product      |     2048 | complete | 3.98 to 4.04 |      |     4.04 |     3.92 |      3.80 |        |       4.04 |            |  3.79 (85%) |       |      4.04 |  3.83 |                  |
| matrix/productWords |      128 |     cold | 4.03 to 4.04 |      |          |     3.91 |           |        |            |            |             |       |           |  3.96 |                  |
| matrix/productWords |      128 |     warm | 4.04 to 4.04 | 4.03 |     4.03 |     3.92 |      3.95 |   4.00 |       3.94 | 3.83 (78%) |        3.70 |  4.00 |      3.94 |  3.96 |                  |
| matrix/productWords |      256 |     warm | 4.04 to 4.04 | 4.04 |     4.04 |     3.90 |      3.90 |   4.04 |       4.01 | 3.83 (83%) |  3.83 (82%) |  4.04 |      4.01 |  3.95 |                  |
| matrix/productWords |      512 | complete | 4.04 to 4.04 | 4.04 |     4.04 |     3.90 |      3.91 |   4.04 |       4.03 | 3.86 (84%) |  3.88 (77%) |  4.04 |      4.03 |  3.96 |                  |
| matrix/productWords |      512 |     warm | 4.04 to 4.04 | 4.04 |     4.04 |     3.83 |      3.85 |   4.04 |       4.04 | 3.86 (84%) |  3.82 (84%) |  4.04 |      4.04 |  3.90 |                  |
| matrix/productWords |     1024 | complete | 4.04 to 4.04 | 4.04 |     4.04 |     3.87 |      3.89 |   4.04 |       4.04 | 3.86 (83%) |  3.87 (86%) |  4.04 |      4.04 |  3.97 |                  |
