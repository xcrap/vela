# All results of the image workloads

The [summary](README.md) explains the conditions. This page is the output of `python3 -B bench/gpu/report.py bench/results/v0.9-mac-gpu/image.json.gz`.

Apple M4 Pro, 14 cores, macOS 27.2.1, commit 6d93355edea1, load average 4.2 to 4.2.

Every device program has a shader cache of its own, in MB: image/metal 18.2, image/vela-gpu 0.2.

Ratios are the time of the rival divided by the time of the program in the title, so a number above 1 means that this program is faster. W is a win and L a loss: an exact sign test over the paired rounds gives p <= 0.05 and the medians differ by at least 3%. Everything else is inconclusive, =. The tables of first sizes name the smallest size that wins together with every larger one. The word only marks a win at nothing but the largest size. The clock of the GPU changes with its load by a factor of up to five. ~ marks a time whose runs met different clocks, so its median and its ratios belong to none of them. Warm times of two device programs are compared only between repetitions at the same clock. With fewer than 6 rounds that have such repetitions there is no verdict, ?.

## Not measured or not usable

- image/stretch at 2048, warm, NOT USABLE: unequal clock of the CPU, 3.38 GHz in vela-gpu and 4.04 GHz in vela. The first measurement: unequal clock of the CPU, 3.38 GHz in vela-gpu and 4.04 GHz in vela

## What ran on the device

- image/premultiply at 4095, metal: premultiply n=16769025 (1x)
- image/premultiply at 4095, vela-gpu: pixels_premultiply n=16769025 (1x)
- image/grayscale at 4095, metal: grayscale n=16769025 (1x)
- image/grayscale at 4095, vela-gpu: pixels_grayscale n=16769025 (1x)
- image/adjust at 4095, metal: adjust n=16769025 (1x)
- image/adjust at 4095, vela-gpu: pixels_adjust n=16769025 (1x)
- image/over at 4095, metal: over n=16769025 (1x)
- image/over at 4095, vela-gpu: pixels_over n=16769025 (1x)
- image/blur at 2048, metal: blur n=4194304 (1x)
- image/blur at 2048, vela-gpu: pixels_checkWeights n=9 (2x), pixels_blurRows n=4194304 (1x), pixels_blurColumns n=4194304 (1x)
- image/sobel at 4095, metal: sobel n=16769025 (1x)
- image/sobel at 4095, vela-gpu: pixels_sobel n=16769025 (1x)
- image/convolve at 2048, metal: convolve n=4194304 (1x)
- image/convolve at 2048, vela-gpu: pixels_convolve n=4194304 (1x)
- image/mandelbrot at 4095, metal: mandelbrot n=16769025 (1x)
- image/mandelbrot at 4095, vela-gpu: pixels_mandelbrot n=16769025 (1x)
- image/histogram at 4095, metal: histogram n=16769025 (1x)
- image/histogram at 4095, vela-gpu: pixels_histogram n=16769025 (1x)
- image/histogram:14 at 4095, metal: histogram:14 n=16769025 (1x)
- image/histogram:14 at 4095, vela-gpu: pixels_histogram n=16769025 (1x)
- image/histogram:1 at 4095, metal: histogram:1 n=16769025 (1x)
- image/histogram:1 at 4095, vela-gpu: pixels_histogram n=16769025 (1x)
- image/stretch at 4095, metal: stretch n=16769025 (2x)
- image/stretch at 4095, vela-gpu: pixels_histogram n=16769025 (1x), pixels_levels n=256 (3x), pixels_stretchCurve n=256 (3x), pixels_recolor n=16769025 (1x)
- image/pipeline:24 at 2048, metal: pipeline n=4194304 (24x)
- image/pipeline:24 at 2048, vela-gpu: pixels_adjust n=4194304 (24x), pixels_checkWeights n=9 (48x), pixels_blurRows n=4194304 (24x), pixels_blurColumns n=4194304 (24x), pixels_premultiply n=4194304 (24x), pixels_over n=4194304 (24x)

## Cold start, whole process

| workload           | size |  program | shader not cached, ms | shader cached, ms |
| ------------------ | ---: | -------: | --------------------: | ----------------: |
| image/premultiply  |  256 |    metal |                    76 |              19.8 |
| image/premultiply  |  256 | vela-gpu |                   126 |              20.5 |
| image/grayscale    |  256 | vela-gpu |                   125 |                21 |
| image/grayscale    |  256 |    metal |                    76 |              19.7 |
| image/adjust       |  256 |    metal |                  76.6 |              19.7 |
| image/adjust       |  256 | vela-gpu |                   126 |              20.6 |
| image/over         |  256 | vela-gpu |                   129 |                21 |
| image/over         |  256 |    metal |                  76.6 |              19.7 |
| image/blur         |  256 | vela-gpu |                   129 |              21.7 |
| image/blur         |  256 |    metal |                  85.4 |              19.7 |
| image/sobel        |  256 |    metal |                  77.9 |              20.2 |
| image/sobel        |  256 | vela-gpu |                   129 |              21.4 |
| image/convolve     |  128 | vela-gpu |                   133 |              20.5 |
| image/convolve     |  128 |    metal |                  84.4 |              19.6 |
| image/mandelbrot   |   64 |    metal |                  78.9 |              19.4 |
| image/mandelbrot   |   64 | vela-gpu |                   126 |              20.8 |
| image/histogram    |  256 | vela-gpu |                   128 |              20.2 |
| image/histogram    |  256 |    metal |                  77.9 |              19.2 |
| image/histogram:14 |  256 |    metal |                  79.6 |              19.6 |
| image/histogram:14 |  256 | vela-gpu |                   129 |              21.6 |
| image/histogram:1  |  256 | vela-gpu |                   133 |              21.3 |
| image/histogram:1  |  256 |    metal |                  82.9 |              21.1 |
| image/stretch      |  256 |    metal |                  85.9 |                21 |
| image/stretch      |  256 | vela-gpu |                   132 |              23.2 |
| image/pipeline:24  |  256 | vela-gpu |                   147 |              43.4 |
| image/pipeline:24  |  256 |    metal |                  96.8 |              21.5 |

## Complete process with one repetition, vela-gpu

| workload           | size | vela-gpu ms |   vela |  rust-1 | rust-1 alt | rust-14 | rust-14 alt |   blood |   metal |
| ------------------ | ---: | ----------: | -----: | ------: | ---------: | ------: | ----------: | ------: | ------: |
| image/premultiply  | 2048 |          28 | 3.32 W | 0.659 L |            | 0.615 L |             | 0.719 L |  1.37 W |
| image/premultiply  | 4095 |        50.2 | 7.19 W |   1.3 W |            |  1.19 W |             |  1.41 W |  1.93 W |
| image/grayscale    | 2048 |          28 | 2.89 W | 0.649 L |            | 0.614 L |             | 0.698 L |  1.38 W |
| image/grayscale    | 4095 |        49.7 | 6.33 W |  1.28 W |            |   1.2 W |             |  1.39 W |  1.96 W |
| image/adjust       | 2048 |        27.8 | 3.88 W | 0.813 L |            | 0.636 L |             | 0.733 L |  1.35 W |
| image/adjust       | 4095 |          50 | 8.41 W |  1.64 W |            |  1.22 W |             |  1.48 W |  1.94 W |
| image/over         | 1024 |          23 | 2.25 W | 0.455 L |            | 0.446 L |             | 0.499 L |  1.07 W |
| image/over         | 2048 |        30.1 |  6.6 W |  1.12 W |            |  1.04 W |             |  1.21 W |  1.38 W |
| image/over         | 4095 |        57.3 | 13.7 W |   2.2 W |            |  2.03 W |             |  2.39 W |  1.93 W |
| image/blur         | 1024 |        23.5 | 3.67 W | 0.946 L |            | 0.392 L |             | 0.677 L |  1.02 = |
| image/blur         | 2048 |        31.2 | 10.9 W |  2.57 W |            | 0.836 L |             |  1.79 W |  1.29 W |
| image/sobel        | 1024 |        22.9 | 1.69 W |  0.36 L |            | 0.305 L |             | 0.387 L |  1.01 = |
| image/sobel        | 2048 |        29.3 | 4.99 W | 0.801 L |            |  0.64 L |             | 0.892 L |  1.22 W |
| image/sobel        | 4095 |        52.7 |   11 W |  1.59 W |            |   1.2 W |             |  1.79 W |  1.58 W |
| image/convolve     | 1024 |        23.1 | 4.98 W |  1.01 = |            | 0.405 L |             |  1.11 W |  1.05 = |
| image/convolve     | 2048 |        32.1 | 13.8 W |  2.65 W |            | 0.825 L |             |  2.94 W |  1.32 W |
| image/mandelbrot   |  512 |        22.7 | 5.28 W |  1.14 W |            |  0.43 L |             |  1.15 W |  0.94 L |
| image/mandelbrot   | 1000 |        26.5 | 16.9 W |  3.34 W |            |     1 = |             |  3.35 W | 0.938 L |
| image/mandelbrot   | 2048 |        42.9 | 43.6 W |   8.4 W |            |  2.26 W |             |  8.45 W | 0.937 L |
| image/mandelbrot   | 4095 |       79.1~ | 94.1 W |  18.1 W |            |   4.7 W |             |  18.2 W |  1.35 W |
| image/histogram    | 2048 |          27 | 2.73 W | 0.569 L |    0.526 L | 0.481 L |     0.472 L | 0.602 L |  0.93 L |
| image/histogram    | 4095 |       42.3~ | 6.67 W |  1.21 W |      1.1 W | 0.962 = |     0.949 = |  1.29 W |     1 = |
| image/histogram:14 | 4095 |        66.7 | 4.62 W |  1.07 W |     1.01 = |  0.91 L |      0.91 L | 0.541 L | 0.692 L |
| image/histogram:1  | 4095 |          59 | 5.23 W |  1.19 W |     1.23 W |  1.07 W |      1.06 W | 0.762 L | 0.932 L |
| image/stretch      | 1024 |        25.7 | 1.33 W | 0.357 L |    0.319 L |  0.31 L |     0.318 L |  0.36 L | 0.884 L |
| image/stretch      | 2048 |        34.9 | 3.64 W |  0.77 L |    0.714 L | 0.614 L |     0.612 L | 0.795 L | 0.922 L |
| image/stretch      | 4095 |       70.6~ | 7.09 W |   1.4 W |     1.28 W |  1.08 W |      1.07 W |  1.44 W |  1.01 = |
| image/pipeline:24  |  256 |        43.3 |  3.6 W | 0.691 L |            | 0.456 L |             | 0.469 L | 0.495 L |
| image/pipeline:24  | 1024 |       57.9~ | 42.4 W |  7.39 W |            |  1.34 W |             |  4.71 W | 0.699 L |
| image/pipeline:24  | 2048 |        114~ | 86.4 W |    15 W |            |  2.48 W |             |  9.62 W | 0.611 L |

- rust-1 alt in image/histogram is histogramSplit
- rust-1 alt in image/histogram:1 is histogramSplit:1
- rust-1 alt in image/histogram:14 is histogramSplit:14
- rust-1 alt in image/stretch is stretchSplit
- rust-14 alt in image/histogram is histogramSplit
- rust-14 alt in image/histogram:1 is histogramSplit:1
- rust-14 alt in image/histogram:14 is histogramSplit:14
- rust-14 alt in image/stretch is stretchSplit

## Complete process with one repetition, first size from which vela-gpu always wins

| workload           | every CPU program |        vela |      rust-1 |  rust-1 alt |     rust-14 | rust-14 alt |       blood |       metal |
| ------------------ | ----------------: | ----------: | ----------: | ----------: | ----------: | ----------: | ----------: | ----------: |
| image/premultiply  |       4095 (only) |        2048 | 4095 (only) |             | 4095 (only) |             | 4095 (only) |        2048 |
| image/grayscale    |       4095 (only) |        2048 | 4095 (only) |             | 4095 (only) |             | 4095 (only) |        2048 |
| image/adjust       |       4095 (only) |        2048 | 4095 (only) |             | 4095 (only) |             | 4095 (only) |        2048 |
| image/over         |              2048 |        1024 |        2048 |             |        2048 |             |        2048 |        1024 |
| image/blur         |             never |        1024 | 2048 (only) |             |       never |             | 2048 (only) | 2048 (only) |
| image/sobel        |       4095 (only) |        1024 | 4095 (only) |             | 4095 (only) |             | 4095 (only) |        2048 |
| image/convolve     |             never |        1024 | 2048 (only) |             |       never |             |        1024 | 2048 (only) |
| image/mandelbrot   |              2048 |         512 |         512 |             |        2048 |             |         512 | 4095 (only) |
| image/histogram    |             never |        2048 | 4095 (only) | 4095 (only) |       never |       never | 4095 (only) |       never |
| image/histogram:14 |             never | 4095 (only) | 4095 (only) |       never |       never |       never |       never |       never |
| image/histogram:1  |             never | 4095 (only) | 4095 (only) | 4095 (only) | 4095 (only) | 4095 (only) |       never |       never |
| image/stretch      |       4095 (only) |        1024 | 4095 (only) | 4095 (only) | 4095 (only) | 4095 (only) | 4095 (only) |       never |
| image/pipeline:24  |              1024 |         256 |        1024 |             |        1024 |             |        1024 |       never |

## One warm repetition, vela-gpu

| workload           | size | vela-gpu ms |    vela |   rust-1 | rust-1 alt | rust-14 | rust-14 alt |    blood |    metal |
| ------------------ | ---: | ----------: | ------: | -------: | ---------: | ------: | ----------: | -------: | -------: |
| image/premultiply  |  256 |       0.129 |  2.79 W |  0.247 L |            | 0.845 L |             |  0.255 L |  0.966 = |
| image/premultiply  | 1024 |       0.206 |  27.9 W |   2.07 W |            | 0.775 L |             |   2.15 W |  0.987 = |
| image/premultiply  | 2048 |       0.344 |  67.9 W |   4.92 W |            | 0.845 L |             |   5.11 W |   1.15 W |
| image/premultiply  | 4095 |       0.852 |   108 W |   7.94 W |            |  1.23 W |             |   8.25 W |   1.32 W |
| image/grayscale    |  256 |       0.129 |  1.45 W |  0.188 L |            | 0.842 L |             |  0.188 L |  0.973 = |
| image/grayscale    | 1024 |         0.2 |  14.6 W |   1.57 W |            | 0.761 L |             |   1.57 W |  0.942 = |
| image/grayscale    | 2048 |       0.312 |  37.4 W |   3.98 W |            | 0.741 L |             |   3.98 W |  0.989 = |
| image/grayscale    | 4095 |       0.773 |  60.3 W |   6.42 W |            |  1.03 = |             |   6.41 W |   1.25 W |
| image/adjust       |  256 |       0.131 |   4.6 W |  0.729 L |            | 0.899 L |             |  0.335 L |  0.986 = |
| image/adjust       | 1024 |       0.224 |  43.2 W |   6.47 W |            |  1.12 W |             |   2.78 W |  0.932 = |
| image/adjust       | 2048 |       0.416 |  93.1 W |   13.9 W |            |  2.05 W |             |   5.95 W |  0.954 L |
| image/adjust       | 4095 |        1.27 |   122 W |   18.2 W |            |  2.61 W |             |    7.8 W |  0.827 L |
| image/over         |  256 |       0.131 |  8.14 W |  0.373 L |            | 0.845 L |             |  0.373 L |   1.07 = |
| image/over         | 1024 |       0.239 |  71.6 W |   2.94 W |            | 0.747 L |             |   2.94 W |  0.942 = |
| image/over         | 2048 |       0.488 |   141 W |   5.75 W |            | 0.936 L |             |   5.75 W |   1.01 = |
| image/over         | 4095 |       1.57~ |   174 W |   7.13 W |            |  1.08 W |             |   7.12 W |  0.909 = |
| image/blur         |  256 |       0.878 |  4.77 W |    1.1 W |            | 0.363 L |             |  0.629 = |  0.391 L |
| image/blur         |  512 |       0.855 |  19.6 W |   6.18 W |            | 0.962 = |             |   2.55 W |  0.309 L |
| image/blur         | 1024 |         1.3 |  51.6 W |   11.7 W |            |  1.72 W |             |    6.7 W |   0.49 L |
| image/blur         | 2048 |        3.01 |  89.5 W |   20.9 W |            |  3.01 W |             |   11.8 W |  0.703 L |
| image/sobel        |  256 |       0.131 |  8.12 W |  0.767 L |            | 0.911 L |             |  0.902 L |  0.921 L |
| image/sobel        | 1024 |       0.229 |  73.9 W |   6.64 W |            |  1.19 W |             |   7.93 W |  0.944 L |
| image/sobel        | 2048 |        0.46 |   146 W |   13.1 W |            |  1.99 W |             |   15.7 W |  0.893 = |
| image/sobel        | 4095 |        1.46 |   183 W |   15.6 W |            |  2.32 W |             |   19.4 W |  0.835 L |
| image/convolve     |  128 |       0.149 |  9.93 W |   1.76 W |            |  1.01 = |             |   1.97 W |  0.866 L |
| image/convolve     |  512 |       0.364 |  64.9 W |   11.4 W |            |  1.71 W |             |   12.7 W |  0.716 = |
| image/convolve     | 1024 |        1.12 |  83.6 W |   14.7 W |            |  2.08 W |             |   16.5 W |  0.662 L |
| image/convolve     | 2048 |       1.99~ |   186 W |   33.4 W |            |  4.82 W |             |   37.4 W |  0.593 L |
| image/mandelbrot   |   64 |       0.275 |  6.48 W |   1.24 W |            | 0.594 L |             |   1.24 W |  0.552 L |
| image/mandelbrot   |  128 |       0.383 |  18.4 W |    3.5 W |            |   1.1 W |             |   3.51 W |  0.427 L |
| image/mandelbrot   |  256 |       0.663 |    43 W |   8.11 W |            |   2.1 W |             |   8.08 W |  0.334 L |
| image/mandelbrot   |  512 |        1.65 |  68.2 W |     13 W |            |  3.14 W |             |     13 W |   0.24 L |
| image/mandelbrot   | 1000 |        1.7~ |   254 W |   48.5 W |            |  11.4 W |             |   48.6 W |  0.223 L |
| image/histogram    |  256 |        0.19 | 0.787 L |  0.293 L |    0.205 L | 0.634 L |     0.624 L |  0.247 L |  0.977 = |
| image/histogram    | 1024 |        1.11 |  2.09 W |  0.744 L |    0.485 L | 0.193 L |     0.168 L |  0.628 L |  0.385 L |
| image/histogram    | 2048 |       1.35~ |  6.88 W |   2.46 W |     1.59 W | 0.404 L |     0.278 L |   2.05 W | 0.0746 L |
| image/histogram    | 4095 |        4.28 |  8.53 W |   3.06 W |     1.99 W | 0.465 L |      0.31 L |    2.6 W |        ? |
| image/histogram:14 |  256 |       0.173 | 0.849 L |  0.306 L |    0.226 L | 0.719 L |       0.7 L |  0.274 L |  0.877 = |
| image/histogram:14 | 1024 |       0.822 |  2.81 W |  0.944 L |    0.658 L | 0.257 L |     0.226 L |   0.84 L |  0.288 L |
| image/histogram:14 | 4095 |        2.66 |  13.8 W |   4.64 W |     3.22 W | 0.708 L |     0.503 L |   4.11 W | 0.153~ L |
| image/histogram:1  |  256 |       0.132 |  1.11 W |  0.316 L |    0.409 L | 0.933 = |      0.95 = |  0.608 L |   2.15 W |
| image/histogram:1  | 1024 |       0.267 |  8.51 W |   2.19 W |     2.91 W | 0.735 L |       0.8 L |   4.54 W |      3 W |
| image/histogram:1  | 4095 |        1.3~ |    28 W |   7.23 W |      9.6 W |  1.15 = |      1.46 = |     15 W |  3.32~ W |
| image/stretch      |  256 |         1.3 | 0.244 L | 0.0833 L |   0.0604 L | 0.181 L |     0.178 L | 0.0763 L |  0.324 L |
| image/stretch      | 1024 |        2.09 |  2.35 W |  0.786 L |    0.549 L | 0.186 L |      0.17 L |  0.726 L |  0.202 L |
| image/stretch      | 4095 |        5.5~ |  14.3 W |   4.69 W |     3.31 W | 0.715 L |     0.509 L |   4.37 W | 0.217~ L |
| image/pipeline:24  |  256 |       19.8~ |  7.61 W |   1.32 W |            | 0.734 L |             |  0.831 L | 0.0964 L |

- rust-1 alt in image/histogram is histogramSplit
- rust-1 alt in image/histogram:1 is histogramSplit:1
- rust-1 alt in image/histogram:14 is histogramSplit:14
- rust-1 alt in image/stretch is stretchSplit
- rust-14 alt in image/histogram is histogramSplit
- rust-14 alt in image/histogram:1 is histogramSplit:1
- rust-14 alt in image/histogram:14 is histogramSplit:14
- rust-14 alt in image/stretch is stretchSplit

## One warm repetition, first size from which vela-gpu always wins

| workload           | every CPU program |        vela |      rust-1 |  rust-1 alt |     rust-14 | rust-14 alt |       blood |       metal |
| ------------------ | ----------------: | ----------: | ----------: | ----------: | ----------: | ----------: | ----------: | ----------: |
| image/premultiply  |       4095 (only) |         256 |        1024 |             | 4095 (only) |             |        1024 |        2048 |
| image/grayscale    |             never |         256 |        1024 |             |       never |             |        1024 | 4095 (only) |
| image/adjust       |              1024 |         256 |        1024 |             |        1024 |             |        1024 |       never |
| image/over         |       4095 (only) |         256 |        1024 |             | 4095 (only) |             |        1024 |       never |
| image/blur         |              1024 |         256 |         256 |             |        1024 |             |         512 |       never |
| image/sobel        |              1024 |         256 |        1024 |             |        1024 |             |        1024 |       never |
| image/convolve     |               512 |         128 |         128 |             |         512 |             |         128 |       never |
| image/mandelbrot   |               128 |          64 |          64 |             |         128 |             |          64 |       never |
| image/histogram    |             never |        1024 |        2048 |        2048 |       never |       never |        2048 |       never |
| image/histogram:14 |             never |        1024 | 4095 (only) | 4095 (only) |       never |       never | 4095 (only) |       never |
| image/histogram:1  |             never |         256 |        1024 |        1024 |       never |       never |        1024 |         256 |
| image/stretch      |             never | 4095 (only) | 4095 (only) | 4095 (only) |       never |       never | 4095 (only) |       never |
| image/pipeline:24  |             never |  256 (only) |  256 (only) |             |       never |             |       never |       never |

## Complete process with one repetition, vela-auto

| workload           | size | vela-auto ms |   vela |  rust-1 | rust-1 alt | rust-14 | rust-14 alt |   blood |
| ------------------ | ---: | -----------: | -----: | ------: | ---------: | ------: | ----------: | ------: |
| image/premultiply  | 2048 |         27.5 | 3.38 W | 0.671 L |            | 0.627 L |             | 0.732 L |
| image/premultiply  | 4095 |           50 | 7.21 W |   1.3 W |            |   1.2 W |             |  1.42 W |
| image/grayscale    | 2048 |         28.5 | 2.84 W | 0.638 L |            | 0.604 L |             | 0.686 L |
| image/grayscale    | 4095 |         49.9 | 6.29 W |  1.28 W |            |   1.2 W |             |  1.38 W |
| image/adjust       | 2048 |         27.7 |  3.9 W | 0.818 L |            |  0.64 L |             | 0.737 L |
| image/adjust       | 4095 |         50.6 | 8.32 W |  1.62 W |            |   1.2 W |             |  1.47 W |
| image/over         | 1024 |         26.6 | 1.94 W | 0.393 L |            | 0.385 L |             | 0.431 L |
| image/over         | 2048 |         30.3 | 6.58 W |  1.11 W |            |  1.03 W |             |  1.21 W |
| image/over         | 4095 |         57.2 | 13.7 W |  2.21 W |            |  2.03 W |             |  2.39 W |
| image/blur         | 1024 |         26.1 | 3.31 W | 0.852 L |            | 0.353 L |             | 0.609 L |
| image/blur         | 2048 |         30.6 | 11.1 W |  2.62 W |            |  0.85 L |             |  1.82 W |
| image/sobel        | 1024 |         26.3 | 1.47 W | 0.313 L |            | 0.265 L |             | 0.336 L |
| image/sobel        | 2048 |         29.4 | 4.98 W |   0.8 L |            | 0.639 L |             | 0.891 L |
| image/sobel        | 4095 |         53.8 | 10.7 W |  1.55 W |            |  1.18 W |             |  1.75 W |
| image/convolve     | 1024 |         25.9 | 4.43 W | 0.894 L |            | 0.361 L |             | 0.985 = |
| image/convolve     | 2048 |         32.6 | 13.6 W |   2.6 W |            | 0.812 L |             |  2.89 W |
| image/mandelbrot   |  512 |         22.2 | 5.42 W |  1.17 W |            |  0.44 L |             |  1.18 W |
| image/mandelbrot   | 1000 |         29.6 | 15.1 W |  2.98 W |            | 0.896 L |             |     3 W |
| image/mandelbrot   | 2048 |         43.7 | 42.7 W |  8.23 W |            |  2.21 W |             |  8.28 W |
| image/mandelbrot   | 4095 |        86.3~ | 86.3 W |  16.6 W |            |  4.31 W |             |  16.7 W |
| image/histogram    | 2048 |         26.9 | 2.74 W | 0.572 L |    0.529 L | 0.484 L |     0.475 L | 0.606 L |
| image/histogram    | 4095 |         43.2 | 6.55 W |  1.19 W |     1.08 W | 0.944 = |     0.932 = |  1.26 W |
| image/histogram:14 | 4095 |         66.6 | 4.63 W |  1.07 W |     1.02 = | 0.911 L |     0.911 L | 0.541 L |
| image/histogram:1  | 4095 |         58.7 | 5.26 W |   1.2 W |     1.24 W |  1.08 W |      1.07 W | 0.766 L |
| image/stretch      | 1024 |         27.5 | 1.24 W | 0.334 L |    0.298 L |  0.29 L |     0.297 L | 0.336 L |
| image/stretch      | 2048 |           34 | 3.74 W | 0.791 L |    0.734 L | 0.632 L |     0.629 L | 0.817 L |
| image/stretch      | 4095 |        70.6~ | 7.09 W |   1.4 W |     1.29 W |  1.08 = |      1.07 W |  1.44 W |
| image/pipeline:24  |  256 |         81.8 |  1.9 W | 0.365 L |            | 0.241 L |             | 0.248 L |
| image/pipeline:24  | 1024 |        65.5~ | 37.4 W |  6.53 W |            |  1.19 W |             |  4.16 W |
| image/pipeline:24  | 2048 |         110~ | 89.3 W |  15.5 W |            |  2.57 W |             |  9.95 W |

- rust-1 alt in image/histogram is histogramSplit
- rust-1 alt in image/histogram:1 is histogramSplit:1
- rust-1 alt in image/histogram:14 is histogramSplit:14
- rust-1 alt in image/stretch is stretchSplit
- rust-14 alt in image/histogram is histogramSplit
- rust-14 alt in image/histogram:1 is histogramSplit:1
- rust-14 alt in image/histogram:14 is histogramSplit:14
- rust-14 alt in image/stretch is stretchSplit

## Complete process with one repetition, first size from which vela-auto always wins

| workload           | every CPU program |        vela |      rust-1 |  rust-1 alt |     rust-14 | rust-14 alt |       blood |
| ------------------ | ----------------: | ----------: | ----------: | ----------: | ----------: | ----------: | ----------: |
| image/premultiply  |       4095 (only) |        2048 | 4095 (only) |             | 4095 (only) |             | 4095 (only) |
| image/grayscale    |       4095 (only) |        2048 | 4095 (only) |             | 4095 (only) |             | 4095 (only) |
| image/adjust       |       4095 (only) |        2048 | 4095 (only) |             | 4095 (only) |             | 4095 (only) |
| image/over         |              2048 |        1024 |        2048 |             |        2048 |             |        2048 |
| image/blur         |             never |        1024 | 2048 (only) |             |       never |             | 2048 (only) |
| image/sobel        |       4095 (only) |        1024 | 4095 (only) |             | 4095 (only) |             | 4095 (only) |
| image/convolve     |             never |        1024 | 2048 (only) |             |       never |             | 2048 (only) |
| image/mandelbrot   |              2048 |         512 |         512 |             |        2048 |             |         512 |
| image/histogram    |             never |        2048 | 4095 (only) | 4095 (only) |       never |       never | 4095 (only) |
| image/histogram:14 |             never | 4095 (only) | 4095 (only) |       never |       never |       never |       never |
| image/histogram:1  |             never | 4095 (only) | 4095 (only) | 4095 (only) | 4095 (only) | 4095 (only) |       never |
| image/stretch      |             never |        1024 | 4095 (only) | 4095 (only) |       never | 4095 (only) | 4095 (only) |
| image/pipeline:24  |              1024 |         256 |        1024 |             |        1024 |             |        1024 |

## One warm repetition, vela-auto

| workload           | size | vela-auto ms |    vela |   rust-1 | rust-1 alt |  rust-14 | rust-14 alt |    blood |
| ------------------ | ---: | -----------: | ------: | -------: | ---------: | -------: | ----------: | -------: |
| image/premultiply  |  256 |         0.34 |  1.06 W | 0.0934 L |            |   0.32 L |             | 0.0964 L |
| image/premultiply  | 1024 |        0.208 |  27.7 W |   2.06 W |            |  0.768 L |             |   2.13 W |
| image/premultiply  | 2048 |        0.345 |  67.7 W |   4.91 W |            |  0.844 L |             |    5.1 W |
| image/premultiply  | 4095 |        0.848 |   109 W |   7.98 W |            |   1.24 W |             |   8.29 W |
| image/grayscale    |  256 |        0.186 |  1.01 = |  0.131 L |            |  0.585 L |             |  0.131 L |
| image/grayscale    | 1024 |        0.199 |  14.7 W |   1.58 W |            |  0.765 L |             |   1.58 W |
| image/grayscale    | 2048 |        0.322 |  36.3 W |   3.86 W |            |  0.719 L |             |   3.86 W |
| image/grayscale    | 4095 |         0.77 |  60.5 W |   6.44 W |            |   1.03 W |             |   6.44 W |
| image/adjust       |  256 |        0.593 |  1.02 = |  0.161 L |            |  0.198 L |             |  0.074 L |
| image/adjust       | 1024 |         0.22 |  43.9 W |   6.58 W |            |   1.14 W |             |   2.83 W |
| image/adjust       | 2048 |         0.42 |  92.1 W |   13.8 W |            |   2.03 W |             |   5.89 W |
| image/adjust       | 4095 |         1.25 |   123 W |   18.4 W |            |   2.64 W |             |   7.88 W |
| image/over         |  256 |         1.07 | 0.999 = | 0.0458 L |            |  0.104 L |             | 0.0458 L |
| image/over         | 1024 |        0.236 |  72.6 W |   2.98 W |            |  0.758 L |             |   2.98 W |
| image/over         | 2048 |        0.489 |   140 W |   5.73 W |            |  0.933 L |             |   5.73 W |
| image/over         | 4095 |         1.59 |   172 W |   7.05 W |            |   1.07 W |             |   7.05 W |
| image/blur         |  256 |        0.511 |  8.19 W |   1.89 W |            |  0.623 = |             |   1.08 W |
| image/blur         |  512 |        0.629 |  26.7 W |    8.4 W |            |   1.31 W |             |   3.47 W |
| image/blur         | 1024 |        0.892 |  75.3 W |   17.1 W |            |   2.51 W |             |   9.77 W |
| image/blur         | 2048 |         2.57 |   105 W |   24.5 W |            |   3.52 W |             |   13.9 W |
| image/sobel        |  256 |         1.06 |  1.01 = |  0.095 L |            |  0.113 L |             |  0.112 L |
| image/sobel        | 1024 |        0.237 |  71.3 W |   6.41 W |            |   1.15 = |             |   7.66 W |
| image/sobel        | 2048 |        0.463 |   145 W |   13.1 W |            |   1.98 W |             |   15.6 W |
| image/sobel        | 4095 |         1.47 |   181 W |   15.5 W |            |    2.3 W |             |   19.3 W |
| image/convolve     |  128 |         1.54 | 0.967 = |  0.172 L |            | 0.0987 L |             |  0.191 L |
| image/convolve     |  512 |        0.363 |    65 W |   11.4 W |            |   1.71 W |             |   12.7 W |
| image/convolve     | 1024 |         1.13 |  83.3 W |   14.7 W |            |   2.07 W |             |   16.4 W |
| image/convolve     | 2048 |        2.29~ |   161 W |     29 W |            |   4.19 W |             |   32.5 W |
| image/mandelbrot   |   64 |         1.81 | 0.984 = |  0.189 L |            | 0.0902 L |             |  0.189 L |
| image/mandelbrot   |  128 |        0.397 |  17.8 W |   3.38 W |            |   1.06 W |             |   3.38 W |
| image/mandelbrot   |  256 |        0.673 |  42.3 W |   7.99 W |            |   2.07 W |             |   7.96 W |
| image/mandelbrot   |  512 |         1.63 |  68.9 W |   13.1 W |            |   3.17 W |             |   13.1 W |
| image/mandelbrot   | 1000 |        1.72~ |   251 W |     48 W |            |   11.2 W |             |   48.1 W |
| image/histogram    |  256 |        0.145 |  1.04 W |  0.385 L |    0.269 L |  0.834 L |      0.82 L |  0.326 L |
| image/histogram    | 1024 |          1.1 |   2.1 W |  0.747 L |    0.487 L |  0.194 L |     0.169 L |  0.631 L |
| image/histogram    | 2048 |        1.63~ |  5.69 W |   2.04 W |     1.31 W |  0.334 L |      0.23 L |    1.7 W |
| image/histogram    | 4095 |         4.28 |  8.53 W |   3.06 W |        2 W |  0.465 L |      0.31 L |    2.6 W |
| image/histogram:14 |  256 |        0.144 |  1.02 = |  0.368 L |    0.272 L |  0.863 = |      0.84 L |  0.329 L |
| image/histogram:14 | 1024 |        0.813 |  2.84 W |  0.954 L |    0.665 L |  0.259 L |     0.229 L |  0.848 L |
| image/histogram:14 | 4095 |         2.67 |  13.8 W |   4.63 W |     3.21 W |  0.706 L |     0.501 L |    4.1 W |
| image/histogram:1  |  256 |        0.143 |  1.02 = |  0.291 L |    0.376 L |  0.858 = |     0.873 L |  0.559 L |
| image/histogram:1  | 1024 |        0.261 |  8.72 W |   2.24 W |     2.98 W |  0.753 = |     0.819 L |   4.65 W |
| image/histogram:1  | 4095 |        1.29~ |  28.1 W |   7.27 W |     9.66 W |   1.15 = |      1.47 = |   15.1 W |
| image/stretch      |  256 |        0.311 |  1.02 = |  0.349 L |    0.253 L |  0.759 L |     0.748 L |  0.319 L |
| image/stretch      | 1024 |         1.43 |  3.43 W |   1.15 W |    0.802 L |  0.272 L |     0.249 L |   1.06 W |
| image/stretch      | 4095 |         4.81 |  16.3 W |   5.37 W |     3.78 W |  0.818 L |     0.582 L |      5 W |
| image/pipeline:24  |  256 |        64.6~ |  2.33 W |  0.403 L |            |  0.225 L |             |  0.255 L |

- rust-1 alt in image/histogram is histogramSplit
- rust-1 alt in image/histogram:1 is histogramSplit:1
- rust-1 alt in image/histogram:14 is histogramSplit:14
- rust-1 alt in image/stretch is stretchSplit
- rust-14 alt in image/histogram is histogramSplit
- rust-14 alt in image/histogram:1 is histogramSplit:1
- rust-14 alt in image/histogram:14 is histogramSplit:14
- rust-14 alt in image/stretch is stretchSplit

## One warm repetition, first size from which vela-auto always wins

| workload           | every CPU program |        vela |      rust-1 |  rust-1 alt |     rust-14 | rust-14 alt |       blood |
| ------------------ | ----------------: | ----------: | ----------: | ----------: | ----------: | ----------: | ----------: |
| image/premultiply  |       4095 (only) |         256 |        1024 |             | 4095 (only) |             |        1024 |
| image/grayscale    |       4095 (only) |        1024 |        1024 |             | 4095 (only) |             |        1024 |
| image/adjust       |              1024 |        1024 |        1024 |             |        1024 |             |        1024 |
| image/over         |       4095 (only) |        1024 |        1024 |             | 4095 (only) |             |        1024 |
| image/blur         |               512 |         256 |         256 |             |         512 |             |         256 |
| image/sobel        |              2048 |        1024 |        1024 |             |        2048 |             |        1024 |
| image/convolve     |               512 |         512 |         512 |             |         512 |             |         512 |
| image/mandelbrot   |               128 |         128 |         128 |             |         128 |             |         128 |
| image/histogram    |             never |         256 |        2048 |        2048 |       never |       never |        2048 |
| image/histogram:14 |             never |        1024 | 4095 (only) | 4095 (only) |       never |       never | 4095 (only) |
| image/histogram:1  |             never |        1024 |        1024 |        1024 |       never |       never |        1024 |
| image/stretch      |             never | 4095 (only) | 4095 (only) | 4095 (only) |       never |       never | 4095 (only) |
| image/pipeline:24  |             never |  256 (only) |       never |             |       never |             |       never |

## Device time per repetition

| workload           | size |                                   vela-gpu ms |                     vela-auto ms (on device) |                                      metal ms |
| ------------------ | ---: | --------------------------------------------: | -------------------------------------------: | --------------------------------------------: |
| image/premultiply  |  256 |                             0.0124 at 338 MHz |                                              |                             0.0121 at 338 MHz |
| image/premultiply  | 1024 |                             0.0642 at 338 MHz |                            0.0644 at 338 MHz |                             0.0686 at 338 MHz |
| image/premultiply  | 2048 |                              0.203 at 338 MHz |                             0.204 at 338 MHz |                              0.242 at 338 MHz |
| image/premultiply  | 4095 |                              0.715 at 338 MHz |                             0.715 at 338 MHz |                              0.904 at 338 MHz |
| image/grayscale    |  256 |                             0.0118 at 338 MHz |                                              |                             0.0108 at 338 MHz |
| image/grayscale    | 1024 |                             0.0586 at 338 MHz |                            0.0587 at 338 MHz |                             0.0502 at 338 MHz |
| image/grayscale    | 2048 |                              0.172 at 338 MHz |                             0.172 at 338 MHz |                              0.172 at 338 MHz |
| image/grayscale    | 4095 |                               0.64 at 338 MHz |                             0.641 at 338 MHz |                              0.742 at 338 MHz |
| image/adjust       |  256 |                             0.0140 at 338 MHz |                                              |                             0.0127 at 338 MHz |
| image/adjust       | 1024 |                             0.0825 at 338 MHz |                            0.0824 at 338 MHz |                             0.0659 at 338 MHz |
| image/adjust       | 2048 |                              0.265 at 338 MHz |                             0.265 at 338 MHz |                              0.243 at 338 MHz |
| image/adjust       | 4095 |                               1.06 at 338 MHz |                              1.05 at 338 MHz |                              0.872 at 338 MHz |
| image/over         |  256 |                             0.0157 at 338 MHz |                                              |                             0.0138 at 338 MHz |
| image/over         | 1024 |                              0.101 at 338 MHz |                             0.101 at 338 MHz |                             0.0877 at 338 MHz |
| image/over         | 2048 |                              0.348 at 338 MHz |                             0.348 at 338 MHz |                              0.343 at 338 MHz |
| image/over         | 4095 | 1.39 at 338, 0.881 at 924, 0.879 at 1578 MHz~ |                              1.37 at 338 MHz |                               1.25 at 338 MHz |
| image/blur         |  256 |                             0.0780 at 338 MHz |                 0.0621 at 338 MHz (81 of 99) |                             0.0417 at 338 MHz |
| image/blur         |  512 |                              0.193 at 338 MHz |                             0.177 at 338 MHz |                              0.131 at 338 MHz |
| image/blur         | 1024 |                              0.623 at 338 MHz |                             0.606 at 338 MHz |                              0.469 at 338 MHz |
| image/blur         | 2048 |                               2.29 at 338 MHz |                              2.27 at 338 MHz |                               1.74 at 338 MHz |
| image/sobel        |  256 |                             0.0161 at 338 MHz |                0.0161 at 338 MHz (80 of 171) |                             0.0119 at 338 MHz |
| image/sobel        | 1024 |                             0.0955 at 338 MHz |                            0.0957 at 338 MHz |                             0.0675 at 338 MHz |
| image/sobel        | 2048 |                               0.32 at 338 MHz |                             0.319 at 338 MHz |                              0.232 at 338 MHz |
| image/sobel        | 4095 |                               1.23 at 338 MHz |                              1.24 at 338 MHz |                              0.991 at 338 MHz |
| image/convolve     |  128 |                             0.0299 at 338 MHz |                            0.0305 (35 of 99) |                             0.0191 at 338 MHz |
| image/convolve     |  512 |                              0.231 at 338 MHz |                             0.231 at 338 MHz |                               0.13 at 338 MHz |
| image/convolve     | 1024 |                              0.862 at 338 MHz |                             0.861 at 338 MHz |                              0.481 at 338 MHz |
| image/convolve     | 2048 |   3.37 at 338, 1.24 at 924, 1.09 at 1056 MHz~ |  3.37 at 338, 1.24 at 924, 1.09 at 1056 MHz~ |                               1.86 at 338 MHz |
| image/mandelbrot   |   64 |                              0.154 at 338 MHz |                  0.154 at 338 MHz (46 of 99) |                             0.0364 at 338 MHz |
| image/mandelbrot   |  128 |                              0.263 at 338 MHz |                  0.264 at 338 MHz (90 of 99) |                             0.0481 at 338 MHz |
| image/mandelbrot   |  256 |                              0.543 at 338 MHz |                             0.543 at 338 MHz |                              0.102 at 338 MHz |
| image/mandelbrot   |  512 |                               1.51 at 338 MHz |                               1.5 at 338 MHz |                               0.27 at 338 MHz |
| image/mandelbrot   | 1000 |   4.14 at 338, 1.52 at 924, 1.33 at 1056 MHz~ |  4.13 at 338, 1.51 at 924, 1.32 at 1056 MHz~ |                              0.729 at 338 MHz |
| image/mandelbrot   | 2048 |                               15.4 at 338 MHz |                              15.3 at 338 MHz |                               2.65 at 338 MHz |
| image/mandelbrot   | 4095 |                                   22 to 35.5~ |                                  27.1 to 41~ |                               10.1 at 338 MHz |
| image/histogram    |  256 |                             0.0540 at 338 MHz |                                              |                             0.0285 at 338 MHz |
| image/histogram    | 1024 |                              0.984 at 338 MHz |                             0.979 at 338 MHz |                             0.0815 at 338 MHz |
| image/histogram    | 2048 |  4.41 at 338, 1.26 at 1056, 1.01 at 1578 MHz~ |  4.4 at 338, 1.26 at 1056, 1.01 at 1578 MHz~ |                              0.236 at 338 MHz |
| image/histogram    | 4095 |                               4.1 at 1578 MHz |                              4.1 at 1578 MHz |                              0.923 at 338 MHz |
| image/histogram:14 |  256 |                             0.0584 at 338 MHz |                                              |                             0.0371 at 338 MHz |
| image/histogram:14 | 1024 |                              0.696 at 338 MHz |                             0.696 at 338 MHz |                              0.114 at 338 MHz |
| image/histogram:14 | 4095 |                              2.49 at 1578 MHz |                             2.49 at 1578 MHz | 1.35 at 338, 0.494 at 924, 0.293 at 1578 MHz~ |
| image/histogram:1  |  256 |                             0.0164 at 338 MHz |                                              |                              0.165 at 338 MHz |
| image/histogram:1  | 1024 |                              0.145 at 338 MHz |                             0.145 at 338 MHz |                              0.622 at 338 MHz |
| image/histogram:1  | 4095 |  2.2 at 338, 0.811 at 924, 0.472 at 1578 MHz~ | 2.2 at 338, 0.812 at 924, 0.709 at 1056 MHz~ |   7.92 at 338, 2.54 at 1056, 1.7 at 1578 MHz~ |
| image/stretch      |  256 |                              0.172 at 338 MHz |                                              |                             0.0511 at 338 MHz |
| image/stretch      | 1024 |                               1.19 at 338 MHz |                               1.1 at 338 MHz |                              0.179 at 338 MHz |
| image/stretch      | 2048 |                               4.49 at 338 MHz |                              4.39 at 338 MHz |                              0.578 at 338 MHz |
| image/stretch      | 4095 |  6.35 at 924, 5.48 at 1056, 4.44 at 1578 MHz~ |                             4.42 at 1578 MHz |   2.44 at 338, 1.1 at 924, 0.878 at 1578 MHz~ |
| image/pipeline:24  |  256 |               2.92 at 338, 0.759 at 1578 MHz~ |                             1.59 at 338 MHz~ |                               1.77 at 338 MHz |
| image/pipeline:24  | 1024 |                                21 at 338 MHz~ |                             20.5 at 338 MHz~ |                                 17 at 338 MHz |
| image/pipeline:24  | 2048 |                              79.5 at 338 MHz~ |                             76.8 at 338 MHz~ |                               35.1 at 763 MHz |

## First loop of a process in the default mode

Without VELA_GPU a loop can come before its shader is ready. Then it runs on the CPU, at once or after it waited. The table has every size at which this happened in the first loop of a process. A number above 1 in the last column is a cost of the default mode and not a fault of the measurement.

| workload         | size | processes | vela-auto ms | vela ms | vela-auto / vela |
| ---------------- | ---: | --------: | -----------: | ------: | ---------------: |
| image/blur       |  256 |    9 of 9 |         4.29 |    4.19 |             1.02 |
| image/sobel      |  256 |    9 of 9 |          1.1 |    1.08 |             1.02 |
| image/convolve   |  128 |    9 of 9 |         1.55 |    1.47 |             1.05 |
| image/mandelbrot |   64 |    9 of 9 |         1.85 |    1.79 |             1.03 |
| image/mandelbrot |  128 |    9 of 9 |         7.27 |     7.1 |             1.02 |

## Clock of the CPU

Every program starts after the same work on one core. The table shows the clock in GHz that this work reached, then the median clock during each program, from the cycles and the CPU time that the kernel counted. In brackets is the part of the CPU time on fast cores if it is below 95%. The last column compares the loops of both Vela builds where the GPU was never offered one, in loops of at least 0.1 ms. One line is one case. It is measured once more if the clocks differ by more than 5%, or 15% for a program that waits for the GPU, or if the last column is more than 10% from 1. If that happens again, the case is not usable and is missing from all other tables. Programs with a thread on every core are shown but not judged, because their clock is lower by design.

| workload           | size | measured | at the start | vela | vela-gpu | vela-auto | rust-1 | rust-1 alt |    rust-14 | rust-14 alt | blood | metal | vela-auto / vela |
| ------------------ | ---: | -------: | -----------: | ---: | -------: | --------: | -----: | ---------: | ---------: | ----------: | ----: | ----: | ---------------: |
| image/premultiply  |  256 |     cold | 4.04 to 4.04 |      |     3.90 |           |        |            |            |             |       |  3.96 |                  |
| image/premultiply  |  256 |     warm | 4.04 to 4.04 | 3.99 |     3.89 |      4.00 |   3.82 |            |       3.62 |             |  3.82 |  3.94 |             0.95 |
| image/premultiply  | 1024 |     warm | 4.04 to 4.04 | 4.04 |     3.90 |      3.94 |   4.00 |            | 3.71 (92%) |             |  4.00 |  3.97 |                  |
| image/premultiply  | 2048 | complete | 4.04 to 4.04 | 4.04 |     3.93 |      3.92 |   4.03 |            | 3.98 (89%) |             |  4.03 |  4.02 |                  |
| image/premultiply  | 2048 |     warm | 4.04 to 4.04 | 4.04 |     3.92 |      3.92 |   4.03 |            | 3.82 (90%) |             |  4.03 |  3.98 |                  |
| image/premultiply  | 4095 | complete | 4.04 to 4.04 | 4.04 |     3.95 |      3.95 |   4.04 |            | 3.96 (92%) |             |  4.04 |  4.04 |                  |
| image/premultiply  | 4095 |     warm | 4.04 to 4.04 | 4.04 |     3.95 |      3.94 |   4.04 |            | 3.88 (88%) |             |  4.04 |  3.98 |                  |
| image/grayscale    |  256 |     cold | 4.04 to 4.04 |      |     3.90 |           |        |            |            |             |       |  3.96 |                  |
| image/grayscale    |  256 |     warm | 4.04 to 4.04 | 3.95 |     3.90 |      3.98 |   3.81 |            |       3.65 |             |  3.81 |  3.95 |             0.99 |
| image/grayscale    | 1024 |     warm | 4.04 to 4.04 | 4.04 |     3.90 |      3.94 |   3.99 |            | 3.70 (93%) |             |  3.99 |  3.97 |                  |
| image/grayscale    | 2048 | complete | 4.04 to 4.04 | 4.04 |     3.92 |      3.93 |   4.03 |            | 3.98 (89%) |             |  4.04 |  4.01 |                  |
| image/grayscale    | 2048 |     warm | 4.04 to 4.04 | 4.04 |     3.92 |      3.92 |   4.03 |            | 3.83 (90%) |             |  4.03 |  3.97 |                  |
| image/grayscale    | 4095 | complete | 4.04 to 4.04 | 4.04 |     3.95 |      3.95 |   4.04 |            | 3.96 (92%) |             |  4.04 |  4.03 |                  |
| image/grayscale    | 4095 |     warm | 4.04 to 4.04 | 4.04 |     3.95 |      3.95 |   4.04 |            | 3.89 (90%) |             |  4.04 |  3.98 |                  |
| image/adjust       |  256 |     cold | 4.04 to 4.04 |      |     3.91 |           |        |            |            |             |       |  3.96 |                  |
| image/adjust       |  256 |     warm | 4.04 to 4.04 | 4.00 |     3.89 |      4.01 |   3.90 |            |       3.48 |             |  3.84 |  3.96 |             0.98 |
| image/adjust       | 1024 |     warm | 4.04 to 4.04 | 4.04 |     3.90 |      3.94 |   4.03 |            | 3.78 (89%) |             |  4.01 |  3.97 |                  |
| image/adjust       | 2048 | complete | 4.04 to 4.04 | 4.04 |     3.92 |      3.92 |   4.04 |            | 3.97 (86%) |             |  4.04 |  4.01 |                  |
| image/adjust       | 2048 |     warm | 4.04 to 4.04 | 4.04 |     3.91 |      3.92 |   4.04 |            | 3.85 (87%) |             |  4.03 |  3.98 |                  |
| image/adjust       | 4095 | complete | 4.04 to 4.04 | 4.04 |     3.95 |      3.95 |   4.04 |            | 3.96 (93%) |             |  4.04 |  4.03 |                  |
| image/adjust       | 4095 |     warm | 4.04 to 4.04 | 4.04 |     3.81 |      3.84 |   4.04 |            | 3.86 (86%) |             |  4.04 |  3.98 |                  |
| image/over         |  256 |     cold | 4.04 to 4.04 |      |     3.91 |           |        |            |            |             |       |  3.96 |                  |
| image/over         |  256 |     warm | 4.04 to 4.04 | 4.02 |     3.90 |      4.02 |   3.86 |            |       3.60 |             |  3.85 |  3.95 |             1.00 |
| image/over         | 1024 | complete | 4.04 to 4.04 | 4.04 |     3.90 |      3.95 |   4.02 |            | 3.99 (92%) |             |  4.03 |  3.99 |                  |
| image/over         | 1024 |     warm | 4.04 to 4.04 | 4.04 |     3.90 |      3.94 |   4.02 |            | 3.76 (91%) |             |  4.02 |  3.97 |                  |
| image/over         | 2048 | complete | 4.04 to 4.04 | 4.04 |     3.93 |      3.93 |   4.04 |            | 4.00 (93%) |             |  4.04 |  4.01 |                  |
| image/over         | 2048 |     warm | 4.04 to 4.04 | 4.04 |     3.91 |      3.91 |   4.04 |            | 3.87 (90%) |             |  4.04 |  3.97 |                  |
| image/over         | 4095 | complete | 4.04 to 4.04 | 4.04 |     3.95 |      3.96 |   4.04 |            | 3.99 (95%) |             |  4.04 |  4.03 |                  |
| image/over         | 4095 |     warm | 4.04 to 4.04 | 4.04 |     3.77 |      3.75 |   4.04 |            | 3.88 (89%) |             |  4.04 |  3.97 |                  |
| image/blur         |  256 |     cold | 4.04 to 4.04 |      |     3.89 |           |        |            |            |             |       |  3.95 |                  |
| image/blur         |  256 |     warm | 4.04 to 4.04 | 4.04 |     3.88 |      3.93 |   4.01 |            | 3.65 (90%) |             |  4.00 |  3.95 |                  |
| image/blur         |  512 |     warm | 4.04 to 4.04 | 4.04 |     3.87 |      3.92 |   4.04 |            | 3.79 (86%) |             |  4.03 |  3.95 |                  |
| image/blur         | 1024 | complete | 4.04 to 4.04 | 4.04 |     3.92 |      3.94 |   4.04 |            | 3.85 (84%) |             |  4.03 |  3.96 |                  |
| image/blur         | 1024 |     warm | 4.04 to 4.04 | 4.04 |     3.88 |      3.94 |   4.04 |            | 3.82 (85%) |             |  4.04 |  3.91 |                  |
| image/blur         | 2048 | complete | 4.04 to 4.04 | 4.04 |     3.93 |      3.92 |   4.04 |            | 3.89 (86%) |             |  4.04 |  4.00 |                  |
| image/blur         | 2048 |     warm | 3.98 to 4.04 | 4.02 |     3.88 |      3.90 |   4.00 |            | 3.85 (85%) |             |  4.01 |  3.90 |                  |
| image/sobel        |  256 |     cold | 4.04 to 4.04 |      |     3.91 |           |        |            |            |             |       |  3.96 |                  |
| image/sobel        |  256 |     warm | 4.04 to 4.04 | 4.02 |     3.90 |      3.92 |   3.89 |            |       3.49 |             |  3.90 |  3.94 |                  |
| image/sobel        | 1024 | complete | 4.04 to 4.04 | 4.04 |     3.92 |      3.95 |   4.02 |            | 3.95 (87%) |             |  4.02 |  3.96 |                  |
| image/sobel        | 1024 |     warm | 4.04 to 4.04 | 4.04 |     3.91 |      3.94 |   4.02 |            | 3.79 (90%) |             |  4.03 |  3.95 |                  |
| image/sobel        | 2048 | complete | 4.04 to 4.04 | 4.04 |     3.94 |      3.94 |   4.04 |            | 3.98 (88%) |             |  4.04 |  4.00 |                  |
| image/sobel        | 2048 |     warm | 4.04 to 4.04 | 4.04 |     3.92 |      3.92 |   4.04 |            | 3.85 (86%) |             |  4.04 |  3.98 |                  |
| image/sobel        | 4095 | complete | 4.04 to 4.04 | 4.04 |     3.96 |      3.95 |   4.04 |            | 3.98 (94%) |             |  4.04 |  4.03 |                  |
| image/sobel        | 4095 |     warm | 4.04 to 4.04 | 4.04 |     3.76 |      3.79 |   4.04 |            | 3.86 (87%) |             |  4.04 |  3.96 |                  |
| image/convolve     |  128 |     cold | 4.04 to 4.04 |      |     3.91 |           |        |            |            |             |       |  3.95 |                  |
| image/convolve     |  128 |     warm | 4.04 to 4.04 | 4.02 |     3.91 |      3.95 |   3.96 |            | 3.65 (88%) |             |  3.97 |  3.95 |                  |
| image/convolve     |  512 |     warm | 4.04 to 4.04 | 4.04 |     3.91 |      3.92 |   4.04 |            | 3.83 (85%) |             |  4.04 |  3.95 |                  |
| image/convolve     | 1024 | complete | 4.04 to 4.04 | 4.04 |     3.93 |      3.95 |   4.04 |            | 3.87 (85%) |             |  4.04 |  3.97 |                  |
| image/convolve     | 1024 |     warm | 4.04 to 4.04 | 4.04 |     3.77 |      3.87 |   4.04 |            | 3.83 (85%) |             |  4.04 |  3.86 |                  |
| image/convolve     | 2048 | complete | 4.00 to 4.03 | 4.02 |     3.87 |      3.89 |   4.01 |            | 3.89 (85%) |             |  4.01 |  3.98 |                  |
| image/convolve     | 2048 |     warm | 4.01 to 4.03 | 4.01 |     3.73 |      3.74 |   4.02 |            | 3.87 (83%) |             |  4.02 |  3.90 |                  |
| image/mandelbrot   |   64 |     cold | 4.02 to 4.04 |      |     3.89 |           |        |            |            |             |       |  3.94 |                  |
| image/mandelbrot   |   64 |     warm | 4.03 to 4.04 | 4.03 |     3.90 |      3.92 |   3.96 |            | 3.67 (89%) |             |  3.97 |  3.93 |                  |
| image/mandelbrot   |  128 |     warm | 4.03 to 4.04 | 4.04 |     3.90 |      3.94 |   4.02 |            |       3.81 |             |  4.02 |  3.95 |                  |
| image/mandelbrot   |  256 |     warm | 3.98 to 4.04 | 4.00 |     3.89 |      3.90 |   4.03 |            |       3.90 |             |  4.03 |  3.93 |                  |
| image/mandelbrot   |  512 | complete | 4.01 to 4.04 | 4.03 |     3.88 |      3.92 |   4.03 |            | 3.90 (91%) |             |  4.03 |  3.94 |                  |
| image/mandelbrot   |  512 |     warm | 4.03 to 4.04 | 4.03 |     3.90 |      3.91 |   4.04 |            |       3.90 |             |  4.03 |  3.94 |                  |
| image/mandelbrot   | 1000 | complete | 4.04 to 4.04 | 4.03 |     3.92 |      3.94 |   4.04 |            |       3.92 |             |  4.04 |  3.96 |                  |
| image/mandelbrot   | 1000 |     warm | 3.98 to 4.04 | 4.00 |     3.88 |      3.92 |   4.01 |            |       3.90 |             |  4.01 |  3.85 |                  |
| image/mandelbrot   | 2048 | complete | 3.98 to 4.04 | 4.02 |     3.92 |      3.90 |   4.03 |            |       3.92 |             |  4.03 |  3.99 |                  |
| image/mandelbrot   | 4095 | complete | 4.00 to 4.03 | 4.03 |     3.90 |      3.84 |   4.02 |            |       3.92 |             |  4.01 |  4.01 |                  |
| image/histogram    |  256 |     cold | 4.02 to 4.03 |      |     3.90 |           |        |            |            |             |       |  3.95 |                  |
| image/histogram    |  256 |     warm | 4.03 to 4.04 | 3.94 |     3.89 |      3.96 |   3.85 |       3.84 |       3.63 |        3.63 |  3.84 |  3.93 |             0.97 |
| image/histogram    | 1024 |     warm | 4.02 to 4.04 | 4.02 |     3.90 |      3.92 |   4.01 |       4.00 | 3.73 (88%) |  3.69 (92%) |  4.00 |  3.94 |                  |
| image/histogram    | 2048 | complete | 4.02 to 4.04 | 4.02 |     3.90 |      3.90 |   4.02 |       4.02 | 3.97 (90%) |  3.97 (92%) |  4.02 |  3.97 |                  |
| image/histogram    | 2048 |     warm | 4.00 to 4.04 | 4.00 |     3.70 |      3.66 |   3.98 |       4.00 | 3.83 (87%) |  3.81 (89%) |  4.02 |  3.94 |                  |
| image/histogram    | 4095 | complete | 4.01 to 4.04 | 4.03 |     3.88 |      3.88 |   4.03 |       4.03 | 3.97 (93%) |  4.00 (93%) |  4.04 |  4.00 |                  |
| image/histogram    | 4095 |     warm | 4.01 to 4.03 | 4.02 |     3.69 |      3.70 |   4.03 |       4.02 | 3.84 (85%) |  3.84 (86%) |  4.02 |  3.87 |                  |
| image/histogram:14 |  256 |     cold | 4.00 to 4.03 |      |     3.87 |           |        |            |            |             |       |  3.94 |                  |
| image/histogram:14 |  256 |     warm | 3.99 to 4.04 | 3.93 |     3.87 |      3.96 |   3.86 |       3.84 |       3.65 |        3.66 |  3.85 |  3.93 |             0.98 |
| image/histogram:14 | 1024 |     warm | 3.99 to 4.02 | 3.98 |     3.85 |      3.92 |   3.97 |       3.98 | 3.75 (90%) |  3.72 (92%) |  3.98 |  3.91 |                  |
| image/histogram:14 | 4095 | complete | 4.04 to 4.04 | 4.04 |     3.96 |      3.96 |   4.03 |       4.04 |       4.00 |  4.01 (94%) |  4.04 |  4.00 |                  |
| image/histogram:14 | 4095 |     warm | 4.00 to 4.04 | 4.02 |     3.87 |      3.88 |   4.01 |       4.03 | 3.86 (87%) |  3.85 (88%) |  4.03 |  3.92 |                  |
| image/histogram:1  |  256 |     cold | 3.98 to 3.99 |      |     3.87 |           |        |            |            |             |       |  3.91 |                  |
| image/histogram:1  |  256 |     warm | 4.00 to 4.03 | 3.94 |     3.88 |      3.97 |   3.84 |       3.85 |       3.64 |        3.60 |  3.87 |  3.92 |             0.98 |
| image/histogram:1  | 1024 |     warm | 4.00 to 4.03 | 3.99 |     3.89 |      3.91 |   3.98 |       3.97 | 3.76 (91%) |  3.75 (90%) |  3.98 |  3.73 |                  |
| image/histogram:1  | 4095 | complete | 3.99 to 4.04 | 4.03 |     3.92 |      3.93 |   3.98 |       4.03 |       3.96 |  3.98 (95%) |  4.03 |  3.97 |                  |
| image/histogram:1  | 4095 |     warm | 3.98 to 4.03 | 4.01 |     3.88 |      3.88 |   4.01 |       4.00 | 3.85 (87%) |  3.86 (86%) |  4.00 |  3.90 |                  |
| image/stretch      |  256 |     cold | 4.00 to 4.01 |      |     3.88 |           |        |            |            |             |       |  3.95 |                  |
| image/stretch      |  256 |     warm | 4.01 to 4.03 | 3.97 |     3.81 |      3.98 |   3.90 |       3.88 |       3.54 |        3.57 |  3.89 |  3.89 |             0.98 |
| image/stretch      | 1024 | complete | 4.01 to 4.04 | 4.03 |     3.90 |      3.94 |   4.02 |       4.02 | 3.93 (87%) |  3.93 (87%) |  4.02 |  3.95 |                  |
| image/stretch      | 1024 |     warm | 4.02 to 4.04 | 4.02 |     3.74 |      3.82 |   4.02 |       4.01 | 3.73 (92%) |  3.70 (94%) |  4.00 |  3.92 |                  |
| image/stretch      | 2048 | complete | 4.03 to 4.04 | 4.03 |     3.91 |      3.93 |   4.03 |       4.03 | 3.93 (89%) |  3.95 (90%) |  4.04 |  3.98 |                  |
| image/stretch      | 2048 |     warm | 4.04 to 4.04 | 4.04 |     3.38 |      3.71 |   4.04 |       4.03 | 3.83 (86%) |  3.82 (88%) |  4.03 |  3.95 |                  |
| image/stretch      | 4095 | complete | 4.02 to 4.04 | 4.02 |     3.93 |      3.92 |   4.03 |       4.03 | 3.94 (89%) |  3.94 (88%) |  4.02 |  4.01 |                  |
| image/stretch      | 4095 |     warm | 4.02 to 4.04 | 4.02 |     3.75 |      3.79 |   4.03 |       3.99 | 3.84 (85%) |  3.84 (85%) |  4.03 |  3.90 |                  |
| image/pipeline:24  |  256 |     cold | 4.04 to 4.04 |      |     3.82 |           |        |            |            |             |       |  3.93 |                  |
| image/pipeline:24  |  256 | complete | 4.04 to 4.04 | 4.04 |     3.77 |      3.98 |   4.03 |            |       3.59 |             |  4.03 |  3.92 |                  |
| image/pipeline:24  |  256 |     warm | 4.03 to 4.04 | 4.04 |     3.68 |      3.99 |   4.04 |            |       3.56 |             |  4.03 |  3.86 |                  |
| image/pipeline:24  | 1024 | complete | 4.03 to 4.04 | 4.03 |     3.77 |      3.85 |   4.04 |            | 3.79 (85%) |             |  4.04 |  3.78 |                  |
| image/pipeline:24  | 2048 | complete | 4.03 to 4.04 | 4.02 |     3.56 |      3.62 |   4.04 |            | 3.85 (84%) |             |  4.04 |  3.92 |                  |
