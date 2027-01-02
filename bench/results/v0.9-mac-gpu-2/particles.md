# All results of the particles workloads

The [summary](README.md) explains the conditions. This page is the output of `python3 -B bench/gpu/report.py bench/results/v0.9-mac-gpu-2/particles.json.gz`.

Apple M4 Pro, 14 cores, macOS 27.2.1, commit 1f33d6feb324, load average 4.0 to 4.0.

Every device program has a shader cache of its own, in MB: particles/metal 18.2, particles/vela-gpu 0.2.

Ratios are the time of the rival divided by the time of the program in the title, so a number above 1 means that this program is faster. W is a win and L a loss: an exact sign test over the paired rounds gives p <= 0.05 and the medians differ by at least 3%. Everything else is inconclusive, =. The tables of first sizes name the smallest size that wins together with every larger one. The word only marks a win at nothing but the largest size. The clock of the GPU changes with its load by a factor of up to five. ~ marks a time whose runs met different clocks, so its median and its ratios belong to none of them. Warm times of two device programs are compared only between repetitions at the same clock. With fewer than 6 rounds that have such repetitions there is no verdict, ?.

## Not measured or not usable

- particles/bodies:20 at 1024, warm, only metal LEFT OUT: unequal clock of the CPU, 3.27 GHz in metal and 4.03 GHz in rust-1. The first measurement: unequal clock of the CPU, 3.30 GHz in metal and 4.03 GHz in blood
- particles/bodies:20 at 2048, warm, only metal LEFT OUT: unequal clock of the CPU, 3.25 GHz in metal and 4.04 GHz in rust-1. The first measurement: unequal clock of the CPU, 3.23 GHz in metal and 4.03 GHz in rust-1

## What ran on the device

- particles/drift:1 at 8388608, metal: drift n=8388608 (1x)
- particles/drift:1 at 8388608, vela-gpu: runDrift steps=1 (1x)
- particles/drift:100 at 524288, metal: drift n=524288 (100x)
- particles/drift:100 at 524288, metal-batch: drift n=524288 (1x)
- particles/drift:100 at 524288, vela-gpu: runDrift steps=100 (1x)
- particles/tumble:1 at 8388608, metal: tumble n=8388608 (1x)
- particles/tumble:1 at 8388608, vela-gpu: particles_tumble steps=1 (1x)
- particles/tumble:100 at 524288, metal: tumble n=524288 (100x)
- particles/tumble:100 at 524288, metal-batch: tumble n=524288 (1x)
- particles/tumble:100 at 524288, vela-gpu: particles_tumble steps=100 (1x)

## Cold start, whole process

| workload             |   size |     program | shader not cached, ms | shader cached, ms |
| -------------------- | -----: | ----------: | --------------------: | ----------------: |
| particles/drift:1    | 131072 |       metal |                  70.7 |              24.2 |
| particles/drift:1    | 131072 |    vela-gpu |                   115 |              23.6 |
| particles/tumble:100 |  16384 |       metal |                  83.9 |                38 |
| particles/tumble:100 |  16384 |    vela-gpu |                   115 |              21.8 |
| particles/tumble:100 |  16384 | metal-batch |                  65.6 |              20.7 |
| particles/bodies:20  |    256 | metal-batch |                  72.1 |              22.9 |
| particles/bodies:20  |    256 |    vela-gpu |                   117 |              24.5 |
| particles/bodies:20  |    256 |       metal |                  80.2 |              30.5 |

## One warm repetition, vela-gpu

| workload             |    size | vela-gpu ms |    vela |  rust-1 |  rust-14 |   blood |    metal | metal-batch |
| -------------------- | ------: | ----------: | ------: | ------: | -------: | ------: | -------: | ----------: |
| particles/drift:1    |  131072 |       0.488 |  4.79 W | 0.322 L | 0.0726 L | 0.276 L |  0.812 = |             |
| particles/drift:1    | 1048576 |       1.33~ |  14.9 W | 0.921 L |  0.122 L | 0.787 L |  0.507 L |             |
| particles/drift:1    | 8388608 |       5.68~ |  27.9 W |  1.71 W |   0.33 L |  1.47 W | 0.508~ L |             |
| particles/drift:100  |   16384 |        1.57 |  19.2 W |  1.19 W |   1.33 W |  1.03 W |   8.3~ W |     0.781 L |
| particles/drift:100  |  131072 |        4.45 |  54.8 W |  3.39 W |  0.618 L |  2.91 W |        ? |     0.75~ L |
| particles/drift:100  |  524288 |       6.42~ |   162 W |  21.5 W |   2.73 W |  8.37 W |        ? |           ? |
| particles/tumble:1   |  131072 |       0.457 | 0.975 = | 0.129 L | 0.0283 L | 0.129 L |  0.841 = |             |
| particles/tumble:1   | 1048576 |       0.979 |  3.71 W | 0.452 L | 0.0837 L | 0.454 L |  0.581 L |             |
| particles/tumble:1   | 8388608 |       4.33~ |  6.76 W | 0.811 L |  0.284 L | 0.819 L | 0.467~ L |             |
| particles/tumble:100 |   16384 |        1.14 |  4.64 W | 0.591 L |  0.692 L | 0.591 L |        ? |     0.945 L |
| particles/tumble:100 |  131072 |        2.93 |  14.5 W |  1.84 W |   0.55 L |  1.84 W |        ? |     0.883 L |
| particles/tumble:100 |  524288 |       5.51~ |  31.3 W |  17.5 W |   1.85 W |  3.96 W |        ? |    0.843~ = |
| particles/bodies:1   |    1024 |        1.17 |  8.49 W | 0.351 L | 0.0784 L | 0.315 L |   1.78 W |             |
| particles/bodies:1   |    4096 |       2.45~ |  64.5 W |  2.65 W |  0.308 L |  2.38 W |  2.08~ W |             |
| particles/bodies:20  |     256 |       2.97~ |  4.24 W | 0.172 L | 0.0671 L | 0.155 L |   2.1~ W |    0.807~ L |
| particles/bodies:20  |    1024 |       3.71~ |  53.3 W |  2.18 W |  0.277 L |  1.96 W | left out |      2.01 W |
| particles/bodies:20  |    2048 |        6.21 |   127 W |  5.21 W |  0.783 L |  4.67 W | left out |      2.06 W |

## One warm repetition, first size from which vela-gpu always wins

| workload             | every CPU program |    vela |         rust-1 |       rust-14 |          blood | metal | metal-batch |
| -------------------- | ----------------: | ------: | -------------: | ------------: | -------------: | ----: | ----------: |
| particles/drift:1    |             never |  131072 | 8388608 (only) |         never | 8388608 (only) | never |             |
| particles/drift:100  |     524288 (only) |   16384 |          16384 | 524288 (only) |          16384 | never |       never |
| particles/tumble:1   |             never | 1048576 |          never |         never |          never | never |             |
| particles/tumble:100 |     524288 (only) |   16384 |         131072 | 524288 (only) |         131072 | never |       never |
| particles/bodies:1   |             never |    1024 |    4096 (only) |         never |    4096 (only) |  1024 |             |
| particles/bodies:20  |             never |     256 |           1024 |         never |           1024 | never |        1024 |

## Complete process with one repetition, vela-auto

| workload             |    size | vela-auto ms |   vela |  rust-1 | rust-14 |   blood |
| -------------------- | ------: | -----------: | -----: | ------: | ------: | ------: |
| particles/drift:1    | 1048576 |         38.7 | 1.47 W | 0.423 L |  0.41 L | 0.533 L |
| particles/drift:1    | 8388608 |          146 | 2.96 W | 0.728 L | 0.716 L |  1.05 = |
| particles/drift:100  |   16384 |         22.2 | 1.54 W | 0.249 L | 0.257 L | 0.238 L |
| particles/drift:100  |  131072 |         25.9 | 9.72 W | 0.769 L | 0.331 L | 0.713 L |
| particles/drift:100  |  524288 |         37.3 | 28.3 W |  3.95 W | 0.739 L |  2.04 W |
| particles/tumble:1   | 8388608 |          106 | 1.56 W | 0.655 L |  0.67 L | 0.564 L |
| particles/tumble:100 |  131072 |         23.2 | 2.06 W | 0.417 L | 0.279 L | 0.407 L |
| particles/tumble:100 |  524288 |         29.8 | 6.16 W |  3.53 W | 0.623 L | 0.959 L |
| particles/bodies:1   |    4096 |         23.2 | 6.98 W | 0.431 L | 0.207 L | 0.394 L |
| particles/bodies:1   |   16384 |         37.6 |   70 W |  2.85 W | 0.388 L |  2.58 W |
| particles/bodies:20  |    1024 |        32.8~ | 6.13 W | 0.344 L | 0.168 L | 0.322 L |
| particles/bodies:20  |    2048 |         36.5 | 21.7 W | 0.981 = | 0.251 L | 0.889 L |
| particles/bodies:20  |    4096 |         43.5 | 72.6 W |  3.05 W | 0.468 L |  2.75 W |

## Complete process with one repetition, first size from which vela-auto always wins

| workload             | every CPU program |           vela |        rust-1 | rust-14 |         blood |
| -------------------- | ----------------: | -------------: | ------------: | ------: | ------------: |
| particles/drift:1    |             never |        1048576 |         never |   never |         never |
| particles/drift:100  |             never |          16384 | 524288 (only) |   never | 524288 (only) |
| particles/tumble:1   |             never | 8388608 (only) |         never |   never |         never |
| particles/tumble:100 |             never |         131072 | 524288 (only) |   never |         never |
| particles/bodies:1   |             never |           4096 |  16384 (only) |   never |  16384 (only) |
| particles/bodies:20  |             never |           1024 |   4096 (only) |   never |   4096 (only) |

## One warm repetition, vela-auto

| workload             |    size | vela-auto ms |    vela |  rust-1 |  rust-14 |   blood |
| -------------------- | ------: | -----------: | ------: | ------: | -------: | ------: |
| particles/drift:1    |  131072 |        0.518 |  4.51 W | 0.303 L | 0.0683 L |  0.26 L |
| particles/drift:1    | 1048576 |        1.35~ |  14.8 W | 0.909 L |   0.12 L | 0.778 L |
| particles/drift:1    | 8388608 |        5.57~ |  28.5 W |  1.75 W |  0.337 L |   1.5 W |
| particles/drift:100  |   16384 |         1.56 |  19.4 W |   1.2 W |   1.34 W |  1.04 W |
| particles/drift:100  |  131072 |        4.29~ |  56.9 W |  3.52 W |  0.641 = |  3.02 W |
| particles/drift:100  |  524288 |        6.42~ |   161 W |  21.5 W |   2.73 W |  8.36 W |
| particles/tumble:1   |  131072 |        0.454 | 0.982 = |  0.13 L | 0.0285 L |  0.13 L |
| particles/tumble:1   | 1048576 |        0.974 |  3.73 W | 0.455 L | 0.0842 L | 0.457 L |
| particles/tumble:1   | 8388608 |        4.14~ |  7.07 W | 0.848 L |  0.297 L | 0.856 L |
| particles/tumble:100 |   16384 |         4.45 |  1.19 W | 0.152 L |  0.178 L | 0.152 L |
| particles/tumble:100 |  131072 |         2.94 |  14.4 W |  1.83 W |  0.547 L |  1.82 W |
| particles/tumble:100 |  524288 |        4.91~ |  35.1 W |  19.6 W |   2.07 W |  4.44 W |
| particles/bodies:1   |    1024 |         1.22 |  8.13 W | 0.336 L | 0.0751 L | 0.302 L |
| particles/bodies:1   |    4096 |         3.12 |  50.6 W |  2.08 W |  0.242 L |  1.87 W |
| particles/bodies:20  |     256 |        3.56~ |  3.54 W | 0.143 L |  0.056 L | 0.129 L |
| particles/bodies:20  |    1024 |        3.54~ |  55.8 W |  2.29 W |  0.291 L |  2.06 W |
| particles/bodies:20  |    2048 |        6.25~ |   126 W |  5.18 W |  0.779 L |  4.64 W |

## One warm repetition, first size from which vela-auto always wins

| workload             | every CPU program |    vela |         rust-1 |       rust-14 |          blood |
| -------------------- | ----------------: | ------: | -------------: | ------------: | -------------: |
| particles/drift:1    |             never |  131072 | 8388608 (only) |         never | 8388608 (only) |
| particles/drift:100  |     524288 (only) |   16384 |          16384 | 524288 (only) |          16384 |
| particles/tumble:1   |             never | 1048576 |          never |         never |          never |
| particles/tumble:100 |     524288 (only) |   16384 |         131072 | 524288 (only) |         131072 |
| particles/bodies:1   |             never |    1024 |    4096 (only) |         never |    4096 (only) |
| particles/bodies:20  |             never |     256 |           1024 |         never |           1024 |

## Device time per repetition

| workload             |    size |                                    vela-gpu ms |                     vela-auto ms (on device) |                                      metal ms |
| -------------------- | ------: | ---------------------------------------------: | -------------------------------------------: | --------------------------------------------: |
| particles/drift:1    |  131072 |                              0.0496 at 338 MHz |               0.0511 at 338 MHz (153 of 171) |                             0.0420 at 338 MHz |
| particles/drift:1    | 1048576 | 0.294 at 338, 0.182 at 796, 0.176 at 1056 MHz~ | 0.29 at 338, 0.179 at 618, 0.187 at 796 MHz~ |                              0.311 at 338 MHz |
| particles/drift:1    | 8388608 |                               1.87 at 338 MHz~ |                             2.17 at 338 MHz~ |   2.29 at 338, 2.07 at 796, 1.77 at 1578 MHz~ |
| particles/drift:100  |   16384 |                                 1.2 at 338 MHz |                              1.19 at 338 MHz | 1.19 at 338, 0.676 at 618, 0.372 at 1578 MHz~ |
| particles/drift:100  |  131072 |                                   4 at 338 MHz |  4.04 at 338, 1.61 at 924, 1.43 at 1056 MHz~ |  1.56 at 796, 1.35 at 1056, 1.16 at 1578 MHz~ |
| particles/drift:100  |  524288 |                 9.81 at 338, 5.41 at 1578 MHz~ |  9.13 at 338, 6.37 at 618, 5.41 at 1578 MHz~ |                             4.59 at 1578 MHz~ |
| particles/tumble:1   |  131072 |                              0.0484 at 338 MHz |                0.0490 at 338 MHz (56 of 171) |                             0.0305 at 338 MHz |
| particles/tumble:1   | 1048576 |                               0.209 at 338 MHz |                             0.209 at 338 MHz |                              0.192 at 338 MHz |
| particles/tumble:1   | 8388608 |                  1.44 at 338, 1.08 at 796 MHz~ |                             1.31 at 338 MHz~ |   1.36 at 338, 1.38 at 618, 1.12 at 1578 MHz~ |
| particles/tumble:100 |   16384 |                               0.788 at 338 MHz |                  0.796 at 338 MHz (18 of 36) |                              1.03 at 338 MHz~ |
| particles/tumble:100 |  131072 |                                2.47 at 338 MHz |                              2.49 at 338 MHz |                            0.827 at 1578 MHz~ |
| particles/tumble:100 |  524288 |    7.02 at 338, 4.35 at 618, 3.49 at 1578 MHz~ |  6.06 at 338, 4.12 at 618, 3.63 at 1578 MHz~ |                                 2.99 to 3.42~ |
| particles/bodies:1   |    1024 |                               0.739 at 338 MHz |                  0.731 at 338 MHz (35 of 36) |                               1.47 at 338 MHz |
| particles/bodies:1   |    4096 |                  2.75 at 338, 1.01 at 924 MHz~ |                              2.75 at 338 MHz |   5.81 at 338, 2.13 at 924, 1.86 at 1056 MHz~ |
| particles/bodies:1   |   16384 |                                                |                              16.6 at 638 MHz |                                               |
| particles/bodies:20  |     256 |                  3.74 at 338, 1.41 at 924 MHz~ |                3.74 at 338, 1.41 at 924 MHz~ |                 3.13 at 338, 1.69 at 618 MHz~ |
| particles/bodies:20  |    1024 |    5.67 at 796, 5.09 at 924, 3.08 at 1578 MHz~ |  6.08 at 796, 5.16 at 924, 3.08 at 1578 MHz~ |                             6.32 at 1578 MHz~ |
| particles/bodies:20  |    2048 |                               6.04 at 1578 MHz |              7.73 at 1182, 6.01 at 1578 MHz~ |                              12.6 at 1578 MHz |
| particles/bodies:20  |    4096 |                                                |                              22.7 at 782 MHz |                                               |

## First loop of a process in the default mode

Without VELA_GPU a loop can come before its shader is ready. Then it runs on the CPU, at once or after it waited. The table has every size at which this happened in the first loop of a process. A number above 1 in the last column is a cost of the default mode and not a fault of the measurement.

| workload             |    size | processes | vela-auto ms | vela ms | vela-auto / vela |
| -------------------- | ------: | --------: | -----------: | ------: | ---------------: |
| particles/drift:1    |  131072 |    9 of 9 |          2.4 |    2.35 |             1.02 |
| particles/tumble:1   |  131072 |    9 of 9 |        0.461 |   0.447 |             1.03 |
| particles/tumble:1   | 1048576 |    3 of 9 |         3.79 |    3.65 |             1.04 |
| particles/tumble:100 |   16384 |    9 of 9 |         5.44 |     5.3 |             1.03 |
| particles/bodies:1   |    1024 |    9 of 9 |         11.7 |    9.93 |             1.17 |
| particles/bodies:20  |     256 |    9 of 9 |         14.6 |    12.4 |             1.17 |

## Clock of the CPU

Every program starts after the same work on one core. The table shows the clock in GHz that this work reached, then the median clock during each program, from the cycles and the CPU time that the kernel counted. In brackets is the part of the CPU time on fast cores if it is below 95%. The last column compares the loops of both Vela builds where the GPU was never offered one, in loops of at least 0.1 ms. One line is one case. It is measured once more if the clocks differ by more than 5%, or 15% for a program that waits for the GPU, or if the last column is more than 10% from 1. If that happens again, the case is not usable and is missing from all other tables. Programs with a thread on every core are shown but not judged, because their clock is lower by design. If only a program that waits for the GPU has too low a clock, only that program is left out of the case, since its own waiting lowers it.

| workload             |    size | measured | at the start | vela | vela-gpu | vela-auto | rust-1 |    rust-14 | blood | metal | metal-batch | vela-auto / vela |
| -------------------- | ------: | -------: | -----------: | ---: | -------: | --------: | -----: | ---------: | ----: | ----: | ----------: | ---------------: |
| particles/drift:1    |  131072 |     cold | 4.01 to 4.03 |      |     3.89 |           |        |            |       |  3.95 |             |                  |
| particles/drift:1    |  131072 |     warm | 4.01 to 4.04 | 4.02 |     3.92 |      3.91 |   3.90 | 3.83 (75%) |  4.00 |  3.95 |             |                  |
| particles/drift:1    | 1048576 | complete | 4.03 to 4.04 | 4.03 |          |      3.94 |   4.02 | 3.84 (80%) |  4.02 |       |             |                  |
| particles/drift:1    | 1048576 |     warm | 4.03 to 4.04 | 4.03 |     3.96 |      3.96 |   4.01 | 3.85 (80%) |  4.03 |  3.96 |             |                  |
| particles/drift:1    | 8388608 | complete | 4.03 to 4.04 | 4.03 |          |      4.01 |   4.03 | 3.85 (80%) |  4.03 |       |             |                  |
| particles/drift:1    | 8388608 |     warm | 4.03 to 4.03 | 4.03 |     4.01 |      4.00 |   4.03 | 3.85 (81%) |  4.03 |  4.01 |             |                  |
| particles/drift:100  |   16384 | complete | 4.03 to 4.04 | 4.03 |          |      3.91 |   3.99 | 3.81 (74%) |  4.00 |       |             |                  |
| particles/drift:100  |   16384 |     warm | 4.02 to 4.04 | 4.03 |     3.89 |      3.87 |   4.02 | 3.85 (78%) |  4.00 |  3.70 |        3.88 |                  |
| particles/drift:100  |  131072 | complete | 4.03 to 4.04 | 4.03 |          |      3.89 |   4.03 | 3.84 (79%) |  4.03 |       |             |                  |
| particles/drift:100  |  131072 |     warm | 4.02 to 4.04 | 4.03 |     3.84 |      3.86 |   4.03 | 3.85 (79%) |  4.03 |  3.74 |        3.92 |                  |
| particles/drift:100  |  524288 | complete | 4.03 to 4.04 | 4.03 |          |      3.93 |   4.03 | 3.85 (79%) |  4.03 |       |             |                  |
| particles/drift:100  |  524288 |     warm | 4.02 to 4.04 | 4.03 |     3.82 |      3.84 |   4.03 | 3.85 (80%) |  4.03 |  3.79 |        3.96 |                  |
| particles/tumble:1   |  131072 |     warm | 4.03 to 4.04 | 3.98 |     3.89 |      3.92 |   3.82 | 3.79 (72%) |  3.98 |  3.94 |             |                  |
| particles/tumble:1   | 1048576 |     warm | 4.02 to 4.03 | 4.03 |     3.95 |      3.93 |   3.98 | 3.85 (80%) |  4.02 |  3.95 |             |                  |
| particles/tumble:1   | 8388608 | complete | 4.01 to 4.03 | 4.01 |          |      3.98 |   4.00 | 3.85 (80%) |  4.01 |       |             |                  |
| particles/tumble:1   | 8388608 |     warm | 4.00 to 4.03 | 4.02 |     4.00 |      4.00 |   4.01 | 3.85 (80%) |  4.01 |  4.00 |             |                  |
| particles/tumble:100 |   16384 |     cold | 4.03 to 4.03 |      |     3.88 |           |        |            |       |  3.86 |        3.93 |                  |
| particles/tumble:100 |   16384 |     warm | 4.01 to 4.03 | 4.03 |     3.90 |      3.95 |   3.99 | 3.83 (80%) |  3.97 |  3.69 |        3.89 |                  |
| particles/tumble:100 |  131072 | complete | 4.04 to 4.04 | 4.03 |          |      3.90 |   4.02 | 3.82 (74%) |  4.02 |       |             |                  |
| particles/tumble:100 |  131072 |     warm | 4.03 to 4.04 | 4.03 |     3.85 |      3.84 |   4.02 | 3.84 (78%) |  4.03 |  3.76 |        3.91 |                  |
| particles/tumble:100 |  524288 | complete | 4.03 to 4.04 | 4.04 |          |      3.92 |   4.03 | 3.85 (80%) |  4.03 |       |             |                  |
| particles/tumble:100 |  524288 |     warm | 4.02 to 4.04 | 4.04 |     3.83 |      3.86 |   4.04 | 3.85 (80%) |  4.03 |  3.80 |        3.94 |                  |
| particles/bodies:1   |    1024 |     warm | 4.02 to 4.04 | 4.03 |     3.86 |      3.90 |   3.97 | 3.88 (74%) |  3.97 |  3.88 |             |                  |
| particles/bodies:1   |    4096 | complete | 4.03 to 4.04 | 4.04 |          |      3.91 |   4.01 | 3.86 (72%) |  4.02 |       |             |                  |
| particles/bodies:1   |    4096 |     warm | 4.02 to 4.04 | 4.03 |     3.85 |      3.85 |   4.03 | 3.83 (79%) |  4.03 |  3.88 |             |                  |
| particles/bodies:1   |   16384 | complete | 4.03 to 4.04 | 4.03 |          |      3.92 |   4.03 | 3.84 (78%) |  4.03 |       |             |                  |
| particles/bodies:20  |     256 |     cold | 4.03 to 4.03 |      |     3.85 |           |        |            |       |  3.94 |        3.94 |                  |
| particles/bodies:20  |     256 |     warm | 4.03 to 4.04 | 4.03 |     3.83 |      3.88 |   3.99 | 3.87 (70%) |  3.98 |  3.86 |        3.89 |                  |
| particles/bodies:20  |    1024 | complete | 4.04 to 4.04 | 4.04 |          |      3.87 |   4.02 | 3.79 (74%) |  4.02 |       |             |                  |
| particles/bodies:20  |    1024 |     warm | 4.02 to 4.04 | 4.03 |     3.82 |      3.79 |   4.03 | 3.84 (80%) |  4.03 |  3.27 |        3.86 |                  |
| particles/bodies:20  |    2048 | complete | 4.03 to 4.04 | 4.03 |          |      3.88 |   4.03 | 3.84 (80%) |  4.03 |       |             |                  |
| particles/bodies:20  |    2048 |     warm | 4.03 to 4.04 | 4.03 |     3.77 |      3.76 |   4.04 | 3.85 (79%) |  4.03 |  3.25 |        3.88 |                  |
| particles/bodies:20  |    4096 | complete | 4.04 to 4.04 | 4.03 |          |      3.87 |   4.03 | 3.85 (80%) |  4.04 |       |             |                  |
