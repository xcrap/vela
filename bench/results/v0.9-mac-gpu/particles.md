# All results of the particles workloads

The [summary](README.md) explains the conditions. This page is the output of `python3 -B bench/gpu/report.py bench/results/v0.9-mac-gpu/particles.json.gz`.

Apple M4 Pro, 14 cores, macOS 27.2.1, commit 6d93355edea1, load average 4.7 to 4.7.

Every device program has a shader cache of its own, in MB: particles/metal 18.2, particles/vela-gpu 0.2.

Ratios are the time of the rival divided by the time of the program in the title, so a number above 1 means that this program is faster. W is a win and L a loss: an exact sign test over the paired rounds gives p <= 0.05 and the medians differ by at least 3%. Everything else is inconclusive, =. The tables of first sizes name the smallest size that wins together with every larger one. The word only marks a win at nothing but the largest size. The clock of the GPU changes with its load by a factor of up to five. ~ marks a time whose runs met different clocks, so its median and its ratios belong to none of them. Warm times of two device programs are compared only between repetitions at the same clock. With fewer than 6 rounds that have such repetitions there is no verdict, ?.

## Not measured or not usable

- particles/bodies:20 at 1024, warm, NOT USABLE: unequal clock of the CPU, 2.86 GHz in metal and 4.04 GHz in vela. The first measurement: unequal clock of the CPU, 2.87 GHz in metal and 4.04 GHz in vela
- particles/bodies:20 at 2048, warm, NOT USABLE: unequal clock of the CPU, 3.11 GHz in metal and 4.04 GHz in vela. The first measurement: unequal clock of the CPU, 3.07 GHz in metal and 4.04 GHz in vela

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
- particles/bodies:1 at 16384, metal: bodies n=16384 (2x)
- particles/bodies:1 at 16384, vela-gpu: runBodies steps=1 (1x)
- particles/bodies:20 at 4096, metal: bodies n=4096 (40x)
- particles/bodies:20 at 4096, metal-batch: bodies n=4096 (1x)
- particles/bodies:20 at 4096, vela-gpu: runBodies steps=20 (1x)

## Cold start, whole process

| workload             |   size |     program | shader not cached, ms | shader cached, ms |
| -------------------- | -----: | ----------: | --------------------: | ----------------: |
| particles/drift:1    | 131072 |       metal |                  68.5 |              23.7 |
| particles/drift:1    | 131072 |    vela-gpu |                   112 |                23 |
| particles/drift:100  |  16384 |    vela-gpu |                   113 |              23.2 |
| particles/drift:100  |  16384 | metal-batch |                  65.3 |              21.6 |
| particles/drift:100  |  16384 |       metal |                  80.2 |                37 |
| particles/tumble:1   | 131072 |    vela-gpu |                   111 |              21.5 |
| particles/tumble:1   | 131072 |       metal |                  66.8 |              22.8 |
| particles/tumble:100 |  16384 |       metal |                  78.3 |              35.8 |
| particles/tumble:100 |  16384 |    vela-gpu |                   110 |              21.4 |
| particles/tumble:100 |  16384 | metal-batch |                  64.3 |              20.5 |
| particles/bodies:1   |   1024 |    vela-gpu |                   116 |              23.5 |
| particles/bodies:1   |   1024 |       metal |                  68.9 |              21.3 |
| particles/bodies:20  |    256 | metal-batch |                  70.4 |              22.4 |
| particles/bodies:20  |    256 |    vela-gpu |                   129 |              36.7 |
| particles/bodies:20  |    256 |       metal |                  76.3 |              29.6 |

## Complete process with one repetition, vela-gpu

| workload             |    size | vela-gpu ms |   vela |  rust-1 |  rust-14 |   blood |   metal | metal-batch |
| -------------------- | ------: | ----------: | -----: | ------: | -------: | ------: | ------: | ----------: |
| particles/drift:1    | 1048576 |        37.1 | 1.53 W | 0.442 L |  0.439 L | 0.554 L |   1.4 W |             |
| particles/drift:1    | 8388608 |         146 | 2.94 W | 0.716 L |  0.707 L | 0.985 = |  1.89 W |             |
| particles/drift:100  |   16384 |        22.9 | 1.47 W | 0.226 L |   0.24 L | 0.219 L |  1.57 W |     0.931 L |
| particles/drift:100  |  131072 |        33.6 | 7.47 W |  0.59 L |  0.242 L | 0.538 L |  1.37 W |     0.807 L |
| particles/drift:100  |  524288 |       55.3~ | 19.1 W |  2.65 W |  0.518 L |  1.37 W |  1.21 W |     0.838 L |
| particles/tumble:1   | 8388608 |         101 | 1.61 W | 0.671 L |  0.699 L | 0.575 L |  2.18 W |             |
| particles/tumble:100 |  131072 |        24.7 | 1.91 W | 0.386 L |  0.255 L | 0.375 L |  1.71 W |      1.01 = |
| particles/tumble:100 |  524288 |        31.4 | 5.84 W |  3.32 W |  0.587 L | 0.903 L |  1.85 W |      1.19 W |
| particles/bodies:1   |    4096 |        33.2 | 4.86 W | 0.294 L |  0.137 L |  0.27 L | 0.782 L |             |
| particles/bodies:1   |   16384 |        70.9 |   37 W |  1.51 W |  0.214 L |  1.36 W | 0.621 L |             |
| particles/bodies:20  |    1024 |        58.7 | 3.41 W | 0.192 L | 0.0921 L | 0.176 L | 0.953 = |     0.79~ L |
| particles/bodies:20  |    2048 |        72.6 | 10.9 W | 0.489 L |  0.121 L | 0.441 L | 0.872 L |     0.782 L |
| particles/bodies:20  |    4096 |         102 |   31 W |   1.3 W |    0.2 L |  1.17 W | 0.798 L |    0.706~ L |

## Complete process with one repetition, first size from which vela-gpu always wins

| workload             | every CPU program |           vela |        rust-1 | rust-14 |         blood |          metal |   metal-batch |
| -------------------- | ----------------: | -------------: | ------------: | ------: | ------------: | -------------: | ------------: |
| particles/drift:1    |             never |        1048576 |         never |   never |         never |        1048576 |               |
| particles/drift:100  |             never |          16384 | 524288 (only) |   never | 524288 (only) |          16384 |         never |
| particles/tumble:1   |             never | 8388608 (only) |         never |   never |         never | 8388608 (only) |               |
| particles/tumble:100 |             never |         131072 | 524288 (only) |   never |         never |         131072 | 524288 (only) |
| particles/bodies:1   |             never |           4096 |  16384 (only) |   never |  16384 (only) |          never |               |
| particles/bodies:20  |             never |           1024 |   4096 (only) |   never |   4096 (only) |          never |         never |

## One warm repetition, vela-gpu

| workload             |    size | vela-gpu ms |   vela |   rust-1 |  rust-14 |    blood |    metal | metal-batch |
| -------------------- | ------: | ----------: | -----: | -------: | -------: | -------: | -------: | ----------: |
| particles/drift:1    |  131072 |       0.305 | 7.65 W |  0.515 L |  0.108 L |  0.442 L |  0.602 = |             |
| particles/drift:1    | 1048576 |       1.37~ | 14.5 W |  0.896 L |   0.12 L |  0.765 L |  0.312 L |             |
| particles/drift:1    | 8388608 |       6.94~ | 22.9 W |    1.4 W |  0.274 L |    1.2 W | 0.303~ L |             |
| particles/drift:100  |   16384 |        2.81 | 10.7 W |  0.663 L |  0.811 L |  0.577 L |   4.82 W |     0.383 L |
| particles/drift:100  |  131072 |       4.34~ |   56 W |   3.47 W |  0.627 L |   2.98 W |        ? |     0.297 L |
| particles/drift:100  |  524288 |       10.8~ | 95.5 W |   12.7 W |   1.73 W |   4.93 W |        ? |           ? |
| particles/tumble:1   |  131072 |       0.443 |    1 = |  0.133 L | 0.0308 L |  0.133 L |  0.785 L |             |
| particles/tumble:1   | 1048576 |        0.96 | 3.76 W |  0.461 L | 0.0842 L |  0.464 L |   0.41 L |             |
| particles/tumble:1   | 8388608 |        3.8~ | 7.64 W |  0.918 L |  0.323 L |  0.927 L |  0.526 L |             |
| particles/tumble:100 |   16384 |        1.07 | 4.96 W |  0.633 L |  0.739 L |  0.633 L |   12.1 W |     0.837 = |
| particles/tumble:100 |  131072 |        2.95 | 14.4 W |   1.82 W |  0.604 L |   1.82 W |   5.61 W |     0.854 L |
| particles/tumble:100 |  524288 |       6.39~ | 26.9 W |     15 W |   1.64 W |   3.41 W |    3.5 W |    0.873~ L |
| particles/bodies:1   |    1024 |        3.46 | 2.85 W |  0.118 L | 0.0267 L |  0.106 L |  0.538 L |             |
| particles/bodies:1   |    4096 |       4.88~ | 32.3 W |   1.32 W |  0.164 L |   1.19 W | 0.512~ L |             |
| particles/bodies:20  |     256 |       5.71~ | 2.17 W | 0.0894 L | 0.0363 L | 0.0804 L |        ? |           ? |

## One warm repetition, first size from which vela-gpu always wins

| workload             | every CPU program |    vela |         rust-1 |       rust-14 |          blood | metal | metal-batch |
| -------------------- | ----------------: | ------: | -------------: | ------------: | -------------: | ----: | ----------: |
| particles/drift:1    |             never |  131072 | 8388608 (only) |         never | 8388608 (only) | never |             |
| particles/drift:100  |     524288 (only) |   16384 |         131072 | 524288 (only) |         131072 | never |       never |
| particles/tumble:1   |             never | 1048576 |          never |         never |          never | never |             |
| particles/tumble:100 |     524288 (only) |   16384 |         131072 | 524288 (only) |         131072 | 16384 |       never |
| particles/bodies:1   |             never |    1024 |    4096 (only) |         never |    4096 (only) | never |             |
| particles/bodies:20  |             never |   never |          never |         never |          never | never |       never |

## Complete process with one repetition, vela-auto

| workload             |    size | vela-auto ms |   vela |  rust-1 |  rust-14 |   blood |
| -------------------- | ------: | -----------: | -----: | ------: | -------: | ------: |
| particles/drift:1    | 1048576 |         37.1 | 1.52 W | 0.441 L |  0.439 L | 0.553 L |
| particles/drift:1    | 8388608 |          146 | 2.94 W | 0.715 L |  0.706 L | 0.983 = |
| particles/drift:100  |   16384 |           23 | 1.47 W | 0.225 L |  0.239 L | 0.218 L |
| particles/drift:100  |  131072 |         32.3 | 7.77 W | 0.614 L |  0.252 L | 0.559 L |
| particles/drift:100  |  524288 |         56.5 | 18.6 W |  2.59 W |  0.507 L |  1.34 W |
| particles/tumble:1   | 8388608 |          101 | 1.61 W |  0.67 L |  0.698 L | 0.575 L |
| particles/tumble:100 |  131072 |         23.5 | 2.01 W | 0.406 L |  0.268 L | 0.395 L |
| particles/tumble:100 |  524288 |         28.8 | 6.36 W |  3.62 W |   0.64 L | 0.984 = |
| particles/bodies:1   |    4096 |         32.5 | 4.96 W |   0.3 L |   0.14 L | 0.276 L |
| particles/bodies:1   |   16384 |         67.9 | 38.7 W |  1.57 W |  0.223 L |  1.42 W |
| particles/bodies:20  |    1024 |           59 | 3.39 W | 0.191 L | 0.0916 L | 0.175 L |
| particles/bodies:20  |    2048 |         69.7 | 11.4 W |  0.51 L |  0.127 L |  0.46 L |
| particles/bodies:20  |    4096 |         97.2 | 32.5 W |  1.36 W |  0.209 L |  1.23 W |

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

| workload             |    size | vela-auto ms |    vela |   rust-1 |  rust-14 |    blood |
| -------------------- | ------: | -----------: | ------: | -------: | -------: | -------: |
| particles/drift:1    |  131072 |        0.553 |  4.22 W |  0.284 L | 0.0595 L |  0.244 L |
| particles/drift:1    | 1048576 |         1.57 |  12.6 W |  0.782 L |  0.105 L |  0.667 L |
| particles/drift:1    | 8388608 |        6.66~ |  23.9 W |   1.46 W |  0.286 L |   1.25 W |
| particles/drift:100  |   16384 |         2.81 |  10.7 W |  0.664 L |  0.812 L |  0.578 L |
| particles/drift:100  |  131072 |        4.44~ |  54.8 W |    3.4 W |  0.614 L |   2.92 W |
| particles/drift:100  |  524288 |         13.5 |  76.7 W |   10.2 W |   1.39 W |   3.96 W |
| particles/tumble:1   |  131072 |         0.45 | 0.984 = |  0.131 L | 0.0303 L |  0.131 L |
| particles/tumble:1   | 1048576 |        0.968 |  3.73 W |  0.457 L | 0.0836 L |   0.46 L |
| particles/tumble:1   | 8388608 |        3.79~ |  7.66 W |  0.921 L |  0.324 L |  0.929 L |
| particles/tumble:100 |   16384 |         4.21 |  1.25 W |   0.16 L |  0.187 L |   0.16 L |
| particles/tumble:100 |  131072 |         2.92 |  14.5 W |   1.84 W |   0.61 L |   1.84 W |
| particles/tumble:100 |  524288 |         6.61 |    26 W |   14.5 W |   1.59 W |    3.3 W |
| particles/bodies:1   |    1024 |         3.56 |  2.77 W |  0.115 L |  0.026 L |  0.103 L |
| particles/bodies:1   |    4096 |        4.76~ |  33.1 W |   1.36 W |  0.168 L |   1.22 W |
| particles/bodies:20  |     256 |        7.72~ |  1.61 W | 0.0661 L | 0.0269 L | 0.0595 L |

## One warm repetition, first size from which vela-auto always wins

| workload             | every CPU program |    vela |         rust-1 |       rust-14 |          blood |
| -------------------- | ----------------: | ------: | -------------: | ------------: | -------------: |
| particles/drift:1    |             never |  131072 | 8388608 (only) |         never | 8388608 (only) |
| particles/drift:100  |     524288 (only) |   16384 |         131072 | 524288 (only) |         131072 |
| particles/tumble:1   |             never | 1048576 |          never |         never |          never |
| particles/tumble:100 |     524288 (only) |   16384 |         131072 | 524288 (only) |         131072 |
| particles/bodies:1   |             never |    1024 |    4096 (only) |         never |    4096 (only) |
| particles/bodies:20  |             never |   never |          never |         never |          never |

## Device time per repetition

| workload             |    size |                                   vela-gpu ms |                    vela-auto ms (on device) |                                     metal ms |
| -------------------- | ------: | --------------------------------------------: | ------------------------------------------: | -------------------------------------------: |
| particles/drift:1    |  131072 |                              0.113 at 338 MHz |               0.113 at 338 MHz (152 of 171) |                            0.0409 at 338 MHz |
| particles/drift:1    | 1048576 | 0.719 at 338, 0.403 at 618, 0.396 at 796 MHz~ |                            0.719 at 338 MHz |                             0.307 at 338 MHz |
| particles/drift:1    | 8388608 |                              5.52 at 338 MHz~ |                            5.52 at 338 MHz~ | 2.22 at 338, 1.86 at 1182, 1.77 at 1578 MHz~ |
| particles/drift:100  |   16384 |                               2.52 at 338 MHz |                             2.49 at 338 MHz |                              1.21 at 338 MHz |
| particles/drift:100  |  131072 |     11 at 338, 4.16 at 924, 3.69 at 1056 MHz~ | 11.2 at 338, 4.16 at 924, 3.69 at 1056 MHz~ |  4.11 at 338, 1.32 at 1056, 1.2 at 1578 MHz~ |
| particles/drift:100  |  524288 |               9.01 at 1470, 8.51 at 1578 MHz~ |                             12.8 at 994 MHz |               8.91 at 338, 4.43 at 1578 MHz~ |
| particles/tumble:1   |  131072 |                             0.0351 at 338 MHz |               0.0373 at 338 MHz (64 of 171) |                            0.0291 at 338 MHz |
| particles/tumble:1   | 1048576 |                              0.208 at 338 MHz |                            0.207 at 338 MHz |                             0.192 at 338 MHz |
| particles/tumble:1   | 8388608 |                 1.65 at 338, 1.65 at 618 MHz~ |                             1.3 at 338 MHz~ |                              1.68 at 338 MHz |
| particles/tumble:100 |   16384 |                              0.816 at 338 MHz |                  0.82 at 338 MHz (18 of 36) |                              1.05 at 338 MHz |
| particles/tumble:100 |  131072 |                               2.52 at 338 MHz |                             2.51 at 338 MHz |                              2.95 at 338 MHz |
| particles/tumble:100 |  524288 |    6.07 at 338, 4.3 at 924, 3.51 at 1578 MHz~ |                             6.01 at 338 MHz |                              8.88 at 338 MHz |
| particles/bodies:1   |    1024 |                               3.26 at 338 MHz |                             3.26 at 338 MHz |                              1.47 at 338 MHz |
| particles/bodies:1   |    4096 |   12.7 at 338, 4.69 at 924, 4.11 at 1056 MHz~ | 12.7 at 338, 4.69 at 924, 4.08 at 1056 MHz~ |                5.82 at 338, 2.13 at 924 MHz~ |
| particles/bodies:1   |   16384 |                               51.4 at 803 MHz |                             47.8 at 845 MHz |                              23.3 at 338 MHz |
| particles/bodies:20  |     256 |  6.02 at 924, 5.28 at 1056, 3.56 at 1578 MHz~ | 16.3 at 338, 5.99 at 924, 5.26 at 1056 MHz~ |                              3.13 at 338 MHz |
| particles/bodies:20  |    1024 |                               38.8 at 547 MHz |                             39.1 at 530 MHz |                              29.4 at 338 MHz |
| particles/bodies:20  |    2048 |                                 53 at 820 MHz |                               49 at 862 MHz |                              35.4 at 583 MHz |
| particles/bodies:20  |    4096 |                              81.9 at 1040 MHz |                            76.9 at 1090 MHz |                                53 at 756 MHz |

## First loop of a process in the default mode

Without VELA_GPU a loop can come before its shader is ready. Then it runs on the CPU, at once or after it waited. The table has every size at which this happened in the first loop of a process. A number above 1 in the last column is a cost of the default mode and not a fault of the measurement.

| workload             |   size | processes | vela-auto ms | vela ms | vela-auto / vela |
| -------------------- | -----: | --------: | -----------: | ------: | ---------------: |
| particles/drift:1    | 131072 |    9 of 9 |         2.38 |    2.34 |             1.02 |
| particles/tumble:1   | 131072 |    9 of 9 |        0.459 |   0.447 |             1.03 |
| particles/tumble:100 |  16384 |    9 of 9 |         5.42 |    5.29 |             1.03 |
| particles/bodies:1   |   1024 |    9 of 9 |         11.6 |     9.9 |             1.17 |
| particles/bodies:20  |    256 |    9 of 9 |         14.4 |    12.4 |             1.16 |

## Clock of the CPU

Every program starts after the same work on one core. The table shows the clock in GHz that this work reached, then the median clock during each program, from the cycles and the CPU time that the kernel counted. In brackets is the part of the CPU time on fast cores if it is below 95%. The last column compares the loops of both Vela builds where the GPU was never offered one, in loops of at least 0.1 ms. One line is one case. It is measured once more if the clocks differ by more than 5%, or 15% for a program that waits for the GPU, or if the last column is more than 10% from 1. If that happens again, the case is not usable and is missing from all other tables. Programs with a thread on every core are shown but not judged, because their clock is lower by design.

| workload             |    size | measured | at the start | vela | vela-gpu | vela-auto | rust-1 |    rust-14 | blood | metal | metal-batch | vela-auto / vela |
| -------------------- | ------: | -------: | -----------: | ---: | -------: | --------: | -----: | ---------: | ----: | ----: | ----------: | ---------------: |
| particles/drift:1    |  131072 |     cold | 4.04 to 4.04 |      |     3.91 |           |        |            |       |  3.97 |             |                  |
| particles/drift:1    |  131072 |     warm | 4.04 to 4.04 | 4.03 |     3.92 |      3.94 |   3.90 | 3.83 (77%) |  4.01 |  3.96 |             |                  |
| particles/drift:1    | 1048576 | complete | 4.04 to 4.04 | 4.04 |     3.97 |      3.97 |   4.03 | 3.85 (80%) |  4.03 |  4.02 |             |                  |
| particles/drift:1    | 1048576 |     warm | 4.04 to 4.04 | 4.04 |     3.97 |      3.97 |   4.02 | 3.85 (81%) |  4.04 |  3.97 |             |                  |
| particles/drift:1    | 8388608 | complete | 4.04 to 4.04 | 4.04 |     4.02 |      4.02 |   4.04 | 3.85 (81%) |  4.04 |  4.04 |             |                  |
| particles/drift:1    | 8388608 |     warm | 4.04 to 4.04 | 4.04 |     4.02 |      4.02 |   4.04 | 3.85 (82%) |  4.04 |  4.00 |             |                  |
| particles/drift:100  |   16384 |     cold | 4.04 to 4.04 |      |     3.89 |           |        |            |       |  3.88 |        3.94 |                  |
| particles/drift:100  |   16384 | complete | 4.04 to 4.04 | 4.04 |     3.92 |      3.92 |   4.01 | 3.81 (75%) |  4.01 |  3.97 |        3.95 |                  |
| particles/drift:100  |   16384 |     warm | 4.04 to 4.04 | 4.04 |     3.84 |      3.83 |   4.02 | 3.85 (79%) |  4.01 |  3.90 |        3.89 |                  |
| particles/drift:100  |  131072 | complete | 4.04 to 4.04 | 4.04 |     3.94 |      3.94 |   4.03 | 3.83 (78%) |  4.04 |  4.00 |        3.99 |                  |
| particles/drift:100  |  131072 |     warm | 4.04 to 4.04 | 4.04 |     3.81 |      3.83 |   4.04 | 3.85 (79%) |  4.04 |  3.86 |        3.92 |                  |
| particles/drift:100  |  524288 | complete | 4.04 to 4.04 | 4.04 |     3.91 |      3.92 |   4.04 | 3.85 (80%) |  4.04 |  3.97 |        4.02 |                  |
| particles/drift:100  |  524288 |     warm | 4.04 to 4.04 | 4.04 |     3.81 |      3.65 |   4.04 | 3.85 (80%) |  4.04 |  3.84 |        3.93 |                  |
| particles/tumble:1   |  131072 |     cold | 4.04 to 4.04 |      |     3.91 |           |        |            |       |  3.97 |             |                  |
| particles/tumble:1   |  131072 |     warm | 4.04 to 4.04 | 3.99 |     3.91 |      3.95 |   3.81 | 3.79 (71%) |  3.98 |  3.96 |             |                  |
| particles/tumble:1   | 1048576 |     warm | 4.04 to 4.04 | 4.04 |     3.96 |      3.96 |   4.00 | 3.85 (80%) |  4.03 |  3.95 |             |                  |
| particles/tumble:1   | 8388608 | complete | 4.04 to 4.04 | 4.04 |     4.01 |      4.01 |   4.04 | 3.85 (80%) |  4.04 |  4.04 |             |                  |
| particles/tumble:1   | 8388608 |     warm | 4.04 to 4.04 | 4.04 |     4.02 |      4.02 |   4.04 | 3.85 (82%) |  4.04 |  4.00 |             |                  |
| particles/tumble:100 |   16384 |     cold | 4.04 to 4.04 |      |     3.90 |           |        |            |       |  3.89 |        3.94 |                  |
| particles/tumble:100 |   16384 |     warm | 4.04 to 4.04 | 4.03 |     3.91 |      3.96 |   4.00 | 3.83 (77%) |  3.99 |  3.88 |        3.88 |                  |
| particles/tumble:100 |  131072 | complete | 4.04 to 4.04 | 4.04 |     3.94 |      3.93 |   4.02 | 3.83 (79%) |  4.03 |  3.95 |        3.98 |                  |
| particles/tumble:100 |  131072 |     warm | 4.04 to 4.04 | 4.04 |     3.87 |      3.87 |   4.03 | 3.85 (79%) |  4.03 |  3.89 |        3.91 |                  |
| particles/tumble:100 |  524288 | complete | 4.04 to 4.04 | 4.04 |     3.99 |      3.96 |   4.04 | 3.85 (80%) |  4.04 |  4.00 |        4.00 |                  |
| particles/tumble:100 |  524288 |     warm | 4.04 to 4.04 | 4.04 |     3.83 |      3.86 |   4.04 | 3.85 (80%) |  4.04 |  3.83 |        3.93 |                  |
| particles/bodies:1   |    1024 |     cold | 4.04 to 4.04 |      |     3.91 |           |        |            |       |  3.94 |             |                  |
| particles/bodies:1   |    1024 |     warm | 4.04 to 4.04 | 4.04 |     3.87 |      3.92 |   3.98 | 3.88 (76%) |  3.98 |  3.88 |             |                  |
| particles/bodies:1   |    4096 | complete | 4.04 to 4.04 | 4.04 |     3.93 |      3.92 |   4.02 | 3.86 (70%) |  4.02 |  3.95 |             |                  |
| particles/bodies:1   |    4096 |     warm | 4.04 to 4.04 | 4.04 |     3.85 |      3.85 |   4.04 | 3.83 (78%) |  4.04 |  3.86 |             |                  |
| particles/bodies:1   |   16384 | complete | 4.04 to 4.04 | 4.04 |     3.89 |      3.91 |   4.04 | 3.85 (79%) |  4.04 |  3.94 |             |                  |
| particles/bodies:20  |     256 |     cold | 4.04 to 4.04 |      |     3.89 |           |        |            |       |  3.94 |        3.94 |                  |
| particles/bodies:20  |     256 |     warm | 4.04 to 4.04 | 4.04 |     3.78 |      3.88 |   3.99 | 3.86 (74%) |  3.99 |  3.87 |        3.88 |                  |
| particles/bodies:20  |    1024 | complete | 4.04 to 4.04 | 4.04 |     3.91 |      3.88 |   4.03 | 3.80 (75%) |  4.03 |  3.63 |        3.94 |                  |
| particles/bodies:20  |    1024 |     warm | 4.04 to 4.04 | 4.04 |     3.75 |      3.73 |   4.04 | 3.84 (80%) |  4.04 |  2.86 |        3.85 |                  |
| particles/bodies:20  |    2048 | complete | 4.04 to 4.04 | 4.04 |     3.90 |      3.88 |   4.04 | 3.84 (78%) |  4.04 |  3.63 |        3.94 |                  |
| particles/bodies:20  |    2048 |     warm | 4.04 to 4.04 | 4.04 |     3.73 |      3.72 |   4.04 | 3.85 (79%) |  4.04 |  3.11 |        3.82 |                  |
| particles/bodies:20  |    4096 | complete | 4.04 to 4.04 | 4.04 |     3.89 |      3.90 |   4.04 | 3.85 (81%) |  4.04 |  3.60 |        3.93 |                  |
