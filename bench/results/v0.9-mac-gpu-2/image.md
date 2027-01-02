# All results of the image workloads

The [summary](README.md) explains the conditions. This page is the output of `python3 -B bench/gpu/report.py bench/results/v0.9-mac-gpu-2/image.json.gz`.

Apple M4 Pro, 14 cores, macOS 27.2.1, commit 1f33d6feb324, load average 4.2 to 4.2.

Every device program has a shader cache of its own, in MB: image/metal 18.3, image/vela-gpu 0.3.

Ratios are the time of the rival divided by the time of the program in the title, so a number above 1 means that this program is faster. W is a win and L a loss: an exact sign test over the paired rounds gives p <= 0.05 and the medians differ by at least 3%. Everything else is inconclusive, =. The tables of first sizes name the smallest size that wins together with every larger one. The word only marks a win at nothing but the largest size. The clock of the GPU changes with its load by a factor of up to five. ~ marks a time whose runs met different clocks, so its median and its ratios belong to none of them. Warm times of two device programs are compared only between repetitions at the same clock. With fewer than 6 rounds that have such repetitions there is no verdict, ?.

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
- image/histogram at 4095, metal: histogram n=16769025 (1x)
- image/histogram at 4095, vela-gpu: pixels_histogram n=16769025 (1x)
- image/histogram:14 at 4095, metal: histogram:14 n=16769025 (1x)
- image/histogram:14 at 4095, vela-gpu: pixels_histogram n=16769025 (1x)
- image/histogram:1 at 4095, metal: histogram:1 n=16769025 (1x)
- image/histogram:1 at 4095, vela-gpu: pixels_histogram n=16769025 (1x)
- image/stretch at 4095, metal: stretch n=16769025 (2x)
- image/stretch at 4095, vela-gpu: pixels_histogram n=16769025 (1x), pixels_levels n=256 (3x), pixels_stretchCurve n=256 (3x), pixels_recolor n=16769025 (1x)

## Cold start, whole process

| workload          | size |  program | shader not cached, ms | shader cached, ms |
| ----------------- | ---: | -------: | --------------------: | ----------------: |
| image/premultiply |  256 |    metal |                  77.1 |              20.5 |
| image/premultiply |  256 | vela-gpu |                  99.6 |              21.6 |
| image/stretch     |  256 |    metal |                  82.4 |                21 |
| image/stretch     |  256 | vela-gpu |                   101 |                24 |
| image/pipeline:24 |  256 | vela-gpu |                   127 |              51.9 |
| image/pipeline:24 |  256 |    metal |                  97.8 |              22.4 |

## One warm repetition, vela-gpu

| workload           | size | vela-gpu ms |    vela |  rust-1 | rust-1 alt | rust-14 | rust-14 alt |    blood |    metal |
| ------------------ | ---: | ----------: | ------: | ------: | ---------: | ------: | ----------: | -------: | -------: |
| image/premultiply  |  256 |        0.17 |  2.11 W | 0.186 L |            | 0.639 L |             |  0.192 L |   1.02 = |
| image/premultiply  | 1024 |       0.248 |  23.6 W |  1.73 W |            | 0.644 L |             |   1.79 W |   1.04 W |
| image/premultiply  | 2048 |       0.385 |  61.5 W |  4.41 W |            | 0.755 L |             |   4.58 W |   1.13 = |
| image/premultiply  | 4095 |        1.06 |  87.8 W |  6.38 W |            | 0.983 = |             |   6.62 W |   1.03 = |
| image/grayscale    |  256 |       0.146 |  1.28 W | 0.167 L |            | 0.741 L |             |  0.167 L |   1.02 = |
| image/grayscale    | 1024 |       0.414 |  7.06 W | 0.759 = |            | 0.364 L |             |   0.76 = |   0.98 = |
| image/grayscale    | 2048 |       0.574 |  20.4 W |  2.16 W |            | 0.408 L |             |   2.17 W |   1.01 = |
| image/grayscale    | 4095 |       0.974 |    48 W |   5.1 W |            | 0.815 L |             |    5.1 W |  0.992 = |
| image/adjust       |  256 |       0.149 |  4.06 W | 0.639 L |            | 0.804 L |             |  0.294 L |      1 = |
| image/adjust       | 1024 |       0.436 |  22.3 W |  3.32 W |            | 0.584 = |             |   1.43 W |  0.957 L |
| image/adjust       | 2048 |       0.464 |  84.1 W |  12.5 W |            |  1.83 W |             |   5.34 W |   0.79 = |
| image/adjust       | 4095 |       1.27~ |   123 W |  18.2 W |            |  2.61 W |             |    7.8 W |  0.955 = |
| image/over         |  256 |       0.181 |  5.93 W | 0.271 L |            | 0.619 L |             |  0.271 L |  0.997 = |
| image/over         | 1024 |       0.248 |    69 W |  2.84 W |            | 0.721 L |             |   2.84 W |   1.73 = |
| image/over         | 2048 |       0.542 |   127 W |  5.18 W |            | 0.832 L |             |   5.18 W |  0.957 = |
| image/over         | 4095 |       1.07~ |   256 W |  10.4 W |            |  1.58 W |             |   10.4 W |  1.02~ = |
| image/blur         |  256 |        1.01 |  4.17 W | 0.958 = |            | 0.324 L |             |  0.549 = |  0.399 L |
| image/blur         |  512 |        1.12 |  14.9 W |  4.72 W |            | 0.748 = |             |   1.95 W |  0.436 L |
| image/blur         | 1024 |        1.37 |  48.8 W |  11.2 W |            |  1.64 W |             |   6.36 W |  0.636 L |
| image/blur         | 2048 |       1.94~ |   138 W |    32 W |            |  4.64 W |             |   18.7 W |  0.657 L |
| image/sobel        |  256 |       0.146 |   7.2 W | 0.689 L |            | 0.828 L |             |  0.809 L |        ? |
| image/sobel        | 1024 |       0.435 |  38.8 W |  3.49 W |            | 0.632 = |             |   4.15 W |  0.928 L |
| image/sobel        | 2048 |        0.71 |  94.3 W |  8.54 W |            |  1.29 W |             |   10.2 W |  0.814 = |
| image/sobel        | 4095 |       1.56~ |   170 W |  14.7 W |            |  2.18 W |             |   18.5 W |  0.818 L |
| image/convolve     |  128 |       0.168 |  8.55 W |  1.56 = |            | 0.901 L |             |   1.74 = |        ? |
| image/convolve     |  512 |       0.569 |  40.9 W |  7.28 W |            |  1.08 W |             |   8.13 W |  0.806 L |
| image/convolve     | 1024 |        1.32 |    70 W |  12.5 W |            |  1.77 W |             |     14 W |   0.67 L |
| image/convolve     | 2048 |        1.49 |   249 W |  44.3 W |            |   6.4 W |             |   49.6 W | 0.631~ L |
| image/mandelbrot   |   64 |       0.384 |  4.64 W |  0.89 = |            | 0.426 L |             |   0.89 = |        ? |
| image/mandelbrot   |  128 |       0.235 |  30.1 W |  5.72 W |            |   1.8 W |             |   5.72 W |  0.965 = |
| image/mandelbrot   |  256 |       0.497 |  56.7 W |  10.8 W |            |   2.8 W |             |   10.8 W |  0.883 L |
| image/mandelbrot   |  512 |       0.823 |   137 W |  26.2 W |            |  6.27 W |             |     26 W |  0.832 L |
| image/mandelbrot   | 1000 |        1.55 |   276 W |  52.8 W |            |  12.4 W |             |   52.8 W |  0.733 L |
| image/histogram    |  256 |       0.161 | 0.905 L | 0.346 L |    0.242 L | 0.738 L |      0.75 L |  0.291 L |  0.975 = |
| image/histogram    | 1024 |       0.288 |  7.88 W |  2.87 W |     1.87 W | 0.748 L |     0.651 L |   2.42 W |  0.874 L |
| image/histogram    | 2048 |       0.878 |  10.3 W |  3.74 W |     2.43 W | 0.619 L |     0.424 L |   3.16 W |  0.686 L |
| image/histogram    | 4095 |      0.875~ |  41.3 W |  14.9 W |      9.7 W |  2.27 W |      1.51 W |   12.6 W |  0.545 L |
| image/histogram:14 |  256 |       0.165 | 0.883 L | 0.322 L |    0.238 L | 0.734 L |      0.71 L |  0.288 L |   2.19 W |
| image/histogram:14 | 1024 |       0.287 |  7.85 W |  2.68 W |     1.88 W | 0.732 L |     0.658 L |   2.39 W |        ? |
| image/histogram:14 | 4095 |      0.922~ |  39.1 W |  13.3 W |     9.29 W |  2.04 W |      1.45 W |   11.9 W | 0.714~ L |
| image/histogram:1  |  256 |       0.156 |  0.93 L |  0.27 L |    0.346 L | 0.788 L |     0.781 L |  0.515 L |   1.39 W |
| image/histogram:1  | 1024 |       0.286 |  7.83 W |  2.05 W |     2.71 W | 0.677 L |     0.738 L |   4.22 W |    2.1 W |
| image/histogram:1  | 4095 |      0.832~ |    43 W |  11.2 W |     14.8 W |  1.79 W |      2.27 W |   23.1 W |  4.01~ W |
| image/stretch      |  256 |        1.04 |   0.3 L | 0.104 L |   0.0756 L | 0.224 L |     0.226 L | 0.0955 L |  0.501 L |
| image/stretch      | 1024 |        1.26 |  3.86 W |  1.29 W |    0.909 L | 0.309 L |     0.278 L |    1.2 W |  0.539 L |
| image/stretch      | 2048 |        2.04 |  9.58 W |  3.17 W |     2.22 W | 0.525 L |     0.384 L |   2.96 W |   0.52 L |
| image/stretch      | 4095 |       2.07~ |  37.6 W |  12.4 W |     8.71 W |  1.88 W |      1.35 W |   11.6 W | 0.617~ L |
| image/pipeline:24  |  256 |       21.2~ |  7.09 W |  1.23 W |            | 0.688 L |             |  0.775 L | 0.0935 L |

- rust-1 alt in image/histogram is histogramSplit
- rust-1 alt in image/histogram:1 is histogramSplit:1
- rust-1 alt in image/histogram:14 is histogramSplit:14
- rust-1 alt in image/stretch is stretchSplit
- rust-14 alt in image/histogram is histogramSplit
- rust-14 alt in image/histogram:1 is histogramSplit:1
- rust-14 alt in image/histogram:14 is histogramSplit:14
- rust-14 alt in image/stretch is stretchSplit

## One warm repetition, first size from which vela-gpu always wins

| workload           | every CPU program |       vela |     rust-1 | rust-1 alt |     rust-14 | rust-14 alt | blood | metal |
| ------------------ | ----------------: | ---------: | ---------: | ---------: | ----------: | ----------: | ----: | ----: |
| image/premultiply  |             never |        256 |       1024 |            |       never |             |  1024 | never |
| image/grayscale    |             never |        256 |       2048 |            |       never |             |  2048 | never |
| image/adjust       |              2048 |        256 |       1024 |            |        2048 |             |  1024 | never |
| image/over         |       4095 (only) |        256 |       1024 |            | 4095 (only) |             |  1024 | never |
| image/blur         |              1024 |        256 |        512 |            |        1024 |             |   512 | never |
| image/sobel        |              2048 |        256 |       1024 |            |        2048 |             |  1024 | never |
| image/convolve     |               512 |        128 |        512 |            |         512 |             |   512 | never |
| image/mandelbrot   |               128 |         64 |        128 |            |         128 |             |   128 | never |
| image/histogram    |       4095 (only) |       1024 |       1024 |       1024 | 4095 (only) | 4095 (only) |  1024 | never |
| image/histogram:14 |       4095 (only) |       1024 |       1024 |       1024 | 4095 (only) | 4095 (only) |  1024 | never |
| image/histogram:1  |       4095 (only) |       1024 |       1024 |       1024 | 4095 (only) | 4095 (only) |  1024 |   256 |
| image/stretch      |       4095 (only) |       1024 |       1024 |       2048 | 4095 (only) | 4095 (only) |  1024 | never |
| image/pipeline:24  |             never | 256 (only) | 256 (only) |            |       never |             | never | never |

## Complete process with one repetition, vela-auto

| workload           | size | vela-auto ms |   vela |  rust-1 | rust-1 alt | rust-14 | rust-14 alt |   blood |
| ------------------ | ---: | -----------: | -----: | ------: | ---------: | ------: | ----------: | ------: |
| image/premultiply  | 2048 |         29.1 | 3.21 W | 0.651 L |            | 0.604 L |             | 0.698 L |
| image/premultiply  | 4095 |         52.6 | 6.91 W |  1.27 W |            |  1.16 W |             |  1.38 W |
| image/grayscale    | 2048 |           29 | 2.83 W | 0.644 L |            | 0.604 L |             | 0.692 L |
| image/grayscale    | 4095 |         52.1 | 6.07 W |  1.24 W |            |  1.16 W |             |  1.33 W |
| image/adjust       | 2048 |         28.9 | 3.76 W | 0.799 L |            | 0.623 L |             |  0.73 L |
| image/adjust       | 4095 |         52.5 | 8.09 W |  1.58 W |            |  1.17 W |             |  1.42 W |
| image/over         | 1024 |           27 | 1.93 W | 0.405 L |            |  0.39 L |             | 0.436 L |
| image/over         | 2048 |         32.4 | 6.16 W |  1.06 W |            | 0.976 = |             |  1.14 W |
| image/over         | 4095 |        60.9~ |   13 W |  2.12 W |            |  1.95 W |             |   2.3 W |
| image/blur         | 1024 |         26.6 | 3.27 W | 0.842 L |            | 0.357 L |             | 0.609 L |
| image/blur         | 2048 |         32.2 | 10.6 W |  2.51 W |            | 0.817 L |             |  1.73 W |
| image/sobel        | 1024 |         25.9 |  1.5 W | 0.328 L |            | 0.287 L |             | 0.353 L |
| image/sobel        | 2048 |         29.6 | 4.99 W | 0.801 L |            | 0.638 L |             | 0.884 L |
| image/sobel        | 4095 |         54.1 | 10.7 W |  1.55 W |            |  1.18 W |             |  1.75 W |
| image/convolve     | 1024 |         26.3 | 4.23 W | 0.884 L |            | 0.365 L |             | 0.974 = |
| image/convolve     | 2048 |         32.5 | 13.5 W |  2.59 W |            | 0.817 L |             |  2.87 W |
| image/mandelbrot   |  512 |         20.7 | 5.77 W |  1.24 W |            | 0.464 L |             |  1.25 W |
| image/mandelbrot   | 1000 |         25.9 | 17.2 W |  3.41 W |            |  1.03 = |             |  3.42 W |
| image/mandelbrot   | 2048 |         33.9 |   55 W |  10.6 W |            |  2.85 W |             |  10.7 W |
| image/mandelbrot   | 4095 |        63.6~ |  117 W |  22.4 W |            |  5.87 W |             |  22.5 W |
| image/histogram    | 2048 |         23.4 | 3.12 W | 0.653 L |    0.601 L | 0.542 L |     0.542 L | 0.689 L |
| image/histogram    | 4095 |         30.5 | 9.21 W |  1.67 W |     1.52 W |  1.33 W |       1.3 W |  1.78 W |
| image/histogram:14 | 4095 |         58.4 | 5.27 W |  1.23 W |     1.16 W |  1.05 W |      1.04 W | 0.622 L |
| image/histogram:1  | 4095 |         57.9 | 5.29 W |  1.21 W |     1.26 W |  1.08 W |      1.08 W |  0.77 L |
| image/stretch      | 1024 |         26.9 | 1.25 W | 0.339 L |    0.317 L | 0.295 L |       0.3 L | 0.342 L |
| image/stretch      | 2048 |         30.7 | 4.13 W | 0.866 L |    0.801 L | 0.694 L |      0.68 L | 0.888 L |
| image/stretch      | 4095 |         58.5 | 8.48 W |  1.67 W |     1.53 W |  1.29 W |      1.28 W |  1.73 W |
| image/pipeline:24  |  256 |         82.6 | 1.88 W | 0.361 L |            | 0.235 L |             | 0.246 L |
| image/pipeline:24  | 1024 |         63.3 | 38.7 W |  6.75 W |            |  1.24 W |             |  4.31 W |
| image/pipeline:24  | 2048 |           85 |  115 W |  20.2 W |            |  3.33 W |             |  12.9 W |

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
| image/over         |       4095 (only) |        1024 |        2048 |             | 4095 (only) |             |        2048 |
| image/blur         |             never |        1024 | 2048 (only) |             |       never |             | 2048 (only) |
| image/sobel        |       4095 (only) |        1024 | 4095 (only) |             | 4095 (only) |             | 4095 (only) |
| image/convolve     |             never |        1024 | 2048 (only) |             |       never |             | 2048 (only) |
| image/mandelbrot   |              2048 |         512 |         512 |             |        2048 |             |         512 |
| image/histogram    |       4095 (only) |        2048 | 4095 (only) | 4095 (only) | 4095 (only) | 4095 (only) | 4095 (only) |
| image/histogram:14 |             never | 4095 (only) | 4095 (only) | 4095 (only) | 4095 (only) | 4095 (only) |       never |
| image/histogram:1  |             never | 4095 (only) | 4095 (only) | 4095 (only) | 4095 (only) | 4095 (only) |       never |
| image/stretch      |       4095 (only) |        1024 | 4095 (only) | 4095 (only) | 4095 (only) | 4095 (only) | 4095 (only) |
| image/pipeline:24  |              1024 |         256 |        1024 |             |        1024 |             |        1024 |

## One warm repetition, vela-auto

| workload           | size | vela-auto ms |    vela |   rust-1 | rust-1 alt |  rust-14 | rust-14 alt |    blood |
| ------------------ | ---: | -----------: | ------: | -------: | ---------: | -------: | ----------: | -------: |
| image/premultiply  |  256 |        0.341 |  1.05 W | 0.0931 L |            |  0.319 L |             |  0.096 L |
| image/premultiply  | 1024 |        0.419 |    14 W |   1.02 = |            |  0.381 L |             |   1.06 W |
| image/premultiply  | 2048 |         0.38 |  62.3 W |   4.47 W |            |  0.765 L |             |   4.64 W |
| image/premultiply  | 4095 |         0.99 |  94.4 W |   6.85 W |            |   1.06 = |             |   7.11 W |
| image/grayscale    |  256 |        0.186 |     1 = |   0.13 L |            |  0.579 L |             |   0.13 L |
| image/grayscale    | 1024 |        0.423 |  6.92 W |  0.743 = |            |  0.356 L |             |  0.744 = |
| image/grayscale    | 2048 |        0.399 |  29.4 W |   3.12 W |            |  0.587 L |             |   3.12 W |
| image/grayscale    | 4095 |         1.01 |  46.2 W |   4.91 W |            |  0.784 L |             |   4.91 W |
| image/adjust       |  256 |        0.597 |  1.02 = |   0.16 L |            |  0.201 L |             | 0.0735 L |
| image/adjust       | 1024 |        0.436 |  22.3 W |   3.32 W |            |  0.584 = |             |   1.43 W |
| image/adjust       | 2048 |        0.502 |  77.8 W |   11.5 W |            |   1.69 W |             |   4.94 W |
| image/adjust       | 4095 |        1.23~ |   127 W |   18.8 W |            |    2.7 W |             |   8.06 W |
| image/over         |  256 |         1.08 | 0.996 = | 0.0456 L |            |  0.104 L |             | 0.0456 L |
| image/over         | 1024 |        0.268 |    64 W |   2.63 W |            |  0.668 L |             |   2.63 W |
| image/over         | 2048 |        0.544 |   126 W |   5.16 W |            |  0.828 L |             |   5.15 W |
| image/over         | 4095 |        1.17~ |   235 W |    9.6 W |            |   1.45 W |             |   9.59 W |
| image/blur         |  256 |        0.541 |  7.76 W |   1.78 W |            |  0.603 L |             |   1.02 = |
| image/blur         |  512 |        0.656 |  25.5 W |   8.09 W |            |   1.28 W |             |   3.34 W |
| image/blur         | 1024 |         1.15 |  58.1 W |   13.3 W |            |   1.95 W |             |   7.57 W |
| image/blur         | 2048 |        2.23~ |   120 W |   27.7 W |            |   4.02 W |             |   16.3 W |
| image/sobel        |  256 |         1.06 | 0.992 = |  0.095 L |            |  0.114 L |             |  0.111 L |
| image/sobel        | 1024 |        0.447 |  37.8 W |    3.4 W |            |  0.615 L |             |   4.04 W |
| image/sobel        | 2048 |        0.716 |  93.5 W |   8.47 W |            |   1.28 W |             |   10.2 W |
| image/sobel        | 4095 |        1.02~ |   259 W |   22.4 W |            |   3.32 W |             |   28.1 W |
| image/convolve     |  128 |         1.51 | 0.952 L |  0.174 L |            |    0.1 L |             |  0.194 L |
| image/convolve     |  512 |         0.59 |  39.5 W |   7.03 W |            |   1.04 W |             |   7.85 W |
| image/convolve     | 1024 |         1.31 |  70.6 W |   12.6 W |            |   1.78 W |             |   14.1 W |
| image/convolve     | 2048 |        1.48~ |   250 W |   44.6 W |            |   6.44 W |             |   49.9 W |
| image/mandelbrot   |   64 |         1.81 | 0.982 = |  0.189 L |            | 0.0903 L |             |  0.189 L |
| image/mandelbrot   |  128 |        0.418 |    17 W |   3.22 W |            |   1.02 = |             |   3.22 W |
| image/mandelbrot   |  256 |        0.497 |  56.7 W |   10.8 W |            |    2.8 W |             |   10.8 W |
| image/mandelbrot   |  512 |        0.797 |   141 W |     27 W |            |   6.47 W |             |   26.9 W |
| image/mandelbrot   | 1000 |         1.57 |   273 W |   52.1 W |            |   12.3 W |             |   52.1 W |
| image/histogram    |  256 |        0.144 |  1.01 = |  0.387 L |     0.27 L |  0.825 L |     0.839 L |  0.326 L |
| image/histogram    | 1024 |        0.489 |  4.63 W |   1.69 W |      1.1 W |   0.44 L |     0.383 L |   1.42 W |
| image/histogram    | 2048 |        0.905 |    10 W |   3.63 W |     2.35 W |    0.6 L |     0.411 L |   3.07 W |
| image/histogram    | 4095 |        0.85~ |  42.5 W |   15.4 W |     9.99 W |   2.34 W |      1.56 W |     13 W |
| image/histogram:14 |  256 |        0.144 |  1.01 = |  0.369 L |    0.273 L |  0.841 L |     0.813 L |   0.33 L |
| image/histogram:14 | 1024 |        0.493 |  4.57 W |   1.56 W |      1.1 W |  0.426 L |     0.383 L |   1.39 W |
| image/histogram:14 | 4095 |       0.887~ |  40.7 W |   13.9 W |     9.66 W |   2.12 W |      1.51 W |   12.3 W |
| image/histogram:1  |  256 |        0.143 |  1.01 = |  0.293 L |    0.376 L |  0.856 L |     0.848 L |  0.559 L |
| image/histogram:1  | 1024 |        0.463 |  4.84 W |   1.26 W |     1.67 W |  0.418 L |     0.456 L |   2.61 W |
| image/histogram:1  | 4095 |       0.826~ |  43.3 W |   11.3 W |     14.9 W |    1.8 W |      2.28 W |   23.3 W |
| image/stretch      |  256 |        0.311 |     1 = |  0.348 L |    0.253 L |  0.749 L |     0.756 L |  0.319 L |
| image/stretch      | 1024 |        0.726 |  6.72 W |   2.25 W |     1.58 W |  0.538 L |     0.485 L |   2.08 W |
| image/stretch      | 2048 |         1.27 |  15.3 W |   5.07 W |     3.54 W |  0.839 L |     0.614 L |   4.73 W |
| image/stretch      | 4095 |        1.39~ |  56.2 W |   18.5 W |       13 W |   2.81 W |      2.01 W |   17.3 W |
| image/pipeline:24  |  256 |        63.7~ |  2.36 W |  0.409 L |            |  0.229 L |             |  0.258 L |

- rust-1 alt in image/histogram is histogramSplit
- rust-1 alt in image/histogram:1 is histogramSplit:1
- rust-1 alt in image/histogram:14 is histogramSplit:14
- rust-1 alt in image/stretch is stretchSplit
- rust-14 alt in image/histogram is histogramSplit
- rust-14 alt in image/histogram:1 is histogramSplit:1
- rust-14 alt in image/histogram:14 is histogramSplit:14
- rust-14 alt in image/stretch is stretchSplit

## One warm repetition, first size from which vela-auto always wins

| workload           | every CPU program |       vela | rust-1 | rust-1 alt |     rust-14 | rust-14 alt | blood |
| ------------------ | ----------------: | ---------: | -----: | ---------: | ----------: | ----------: | ----: |
| image/premultiply  |             never |        256 |   2048 |            |       never |             |  1024 |
| image/grayscale    |             never |       1024 |   2048 |            |       never |             |  2048 |
| image/adjust       |              2048 |       1024 |   1024 |            |        2048 |             |  1024 |
| image/over         |       4095 (only) |       1024 |   1024 |            | 4095 (only) |             |  1024 |
| image/blur         |               512 |        256 |    256 |            |         512 |             |   512 |
| image/sobel        |              2048 |       1024 |   1024 |            |        2048 |             |  1024 |
| image/convolve     |               512 |        512 |    512 |            |         512 |             |   512 |
| image/mandelbrot   |               256 |        128 |    128 |            |         256 |             |   128 |
| image/histogram    |       4095 (only) |       1024 |   1024 |       1024 | 4095 (only) | 4095 (only) |  1024 |
| image/histogram:14 |       4095 (only) |       1024 |   1024 |       1024 | 4095 (only) | 4095 (only) |  1024 |
| image/histogram:1  |       4095 (only) |       1024 |   1024 |       1024 | 4095 (only) | 4095 (only) |  1024 |
| image/stretch      |       4095 (only) |       1024 |   1024 |       1024 | 4095 (only) | 4095 (only) |  1024 |
| image/pipeline:24  |             never | 256 (only) |  never |            |       never |             | never |

## Device time per repetition

| workload           | size |                                    vela-gpu ms |                       vela-auto ms (on device) |                                       metal ms |
| ------------------ | ---: | ---------------------------------------------: | ---------------------------------------------: | ---------------------------------------------: |
| image/premultiply  |  256 |                              0.0134 at 338 MHz |                                                |                              0.0125 at 338 MHz |
| image/premultiply  | 1024 |                              0.0664 at 338 MHz |                              0.0667 at 338 MHz |                              0.0695 at 338 MHz |
| image/premultiply  | 2048 |                                0.22 at 338 MHz |                               0.214 at 338 MHz |                               0.251 at 338 MHz |
| image/premultiply  | 4095 |                               0.852 at 338 MHz |                               0.775 at 338 MHz |                               0.906 at 338 MHz |
| image/grayscale    |  256 |                              0.0125 at 338 MHz |                                                |                              0.0120 at 338 MHz |
| image/grayscale    | 1024 |                              0.0614 at 338 MHz |                              0.0616 at 338 MHz |                              0.0512 at 338 MHz |
| image/grayscale    | 2048 |                               0.216 at 338 MHz |                               0.215 at 338 MHz |                               0.209 at 338 MHz |
| image/grayscale    | 4095 |                               0.782 at 338 MHz |                               0.793 at 338 MHz |                               0.774 at 338 MHz |
| image/adjust       |  256 |                              0.0144 at 338 MHz |                                                |                              0.0143 at 338 MHz |
| image/adjust       | 1024 |                              0.0844 at 338 MHz |                              0.0845 at 338 MHz |                              0.0672 at 338 MHz |
| image/adjust       | 2048 |                               0.276 at 338 MHz |                               0.277 at 338 MHz |                               0.231 at 338 MHz |
| image/adjust       | 4095 |  1.08 at 338, 0.615 at 618, 0.591 at 1578 MHz~ |  1.09 at 338, 0.634 at 618, 0.591 at 1578 MHz~ |                               0.867 at 338 MHz |
| image/over         |  256 |                              0.0174 at 338 MHz |                                                |                              0.0151 at 338 MHz |
| image/over         | 1024 |                               0.103 at 338 MHz |                               0.103 at 338 MHz |                                         0.0892 |
| image/over         | 2048 |                                0.38 at 338 MHz |                               0.379 at 338 MHz |                               0.344 at 338 MHz |
| image/over         | 4095 |  1.41 at 338, 0.889 at 618, 0.875 at 1578 MHz~ |   1.4 at 338, 0.891 at 618, 0.872 at 1578 MHz~ |  1.36 at 338, 0.879 at 796, 0.858 at 1312 MHz~ |
| image/blur         |  256 |                              0.0850 at 338 MHz |                   0.0648 at 338 MHz (81 of 99) |                              0.0430 at 338 MHz |
| image/blur         |  512 |                                 0.2 at 338 MHz |                                0.18 at 338 MHz |                               0.131 at 338 MHz |
| image/blur         | 1024 |                               0.632 at 338 MHz |                               0.614 at 338 MHz |                                0.47 at 338 MHz |
| image/blur         | 2048 |   2.33 at 338, 1.28 at 618, 0.754 at 1056 MHz~ |   2.31 at 338, 1.28 at 618, 0.497 at 1578 MHz~ |                                1.74 at 338 MHz |
| image/sobel        |  256 |                                         0.0172 |                  0.0181 at 338 MHz (73 of 171) |                              0.0130 at 338 MHz |
| image/sobel        | 1024 |                               0.104 at 338 MHz |                               0.105 at 338 MHz |                              0.0691 at 338 MHz |
| image/sobel        | 2048 |                               0.353 at 338 MHz |                               0.353 at 338 MHz |                               0.233 at 338 MHz |
| image/sobel        | 4095 | 1.35 at 338, 0.478 at 1056, 0.354 at 1578 MHz~ |  1.35 at 338, 0.766 at 618, 0.356 at 1578 MHz~ |                               0.983 at 338 MHz |
| image/convolve     |  128 |                              0.0323 at 338 MHz |                   0.0337 at 338 MHz (36 of 99) |                                         0.0200 |
| image/convolve     |  512 |                               0.245 at 338 MHz |                               0.246 at 338 MHz |                               0.131 at 338 MHz |
| image/convolve     | 1024 |                               0.913 at 338 MHz |                               0.914 at 338 MHz |                               0.482 at 338 MHz |
| image/convolve     | 2048 |                                1.24 at 924 MHz |    3.57 at 338, 1.31 at 924, 1.15 at 1056 MHz~ |   1.86 at 338, 1.02 at 618, 0.406 at 1578 MHz~ |
| image/mandelbrot   |   64 |                                         0.0497 |                   0.0500 at 338 MHz (45 of 99) |                                         0.0374 |
| image/mandelbrot   |  128 |                              0.0744 at 338 MHz |                   0.0751 at 338 MHz (90 of 99) |                              0.0491 at 338 MHz |
| image/mandelbrot   |  256 |                               0.157 at 338 MHz |                               0.156 at 338 MHz |                               0.103 at 338 MHz |
| image/mandelbrot   |  512 |                                0.43 at 338 MHz |                               0.433 at 338 MHz |                               0.272 at 338 MHz |
| image/mandelbrot   | 1000 |                                1.17 at 338 MHz |                                1.17 at 338 MHz |                               0.731 at 338 MHz |
| image/mandelbrot   | 2048 |                                                |                                4.44 at 338 MHz |                                                |
| image/mandelbrot   | 4095 |                                                |                               12.2 at 338 MHz~ |                                                |
| image/histogram    |  256 |                              0.0333 at 338 MHz |                                                |                              0.0292 at 338 MHz |
| image/histogram    | 1024 |                               0.154 at 338 MHz |                               0.155 at 338 MHz |                              0.0824 at 338 MHz |
| image/histogram    | 2048 |                               0.542 at 338 MHz |                               0.542 at 338 MHz |                               0.237 at 338 MHz |
| image/histogram    | 4095 | 2.07 at 338, 0.675 at 1056, 0.451 at 1578 MHz~ | 2.07 at 338, 0.675 at 1056, 0.451 at 1578 MHz~ |                               0.923 at 338 MHz |
| image/histogram:14 |  256 |                              0.0337 at 338 MHz |                                                |                                         0.0381 |
| image/histogram:14 | 1024 |                               0.154 at 338 MHz |                               0.154 at 338 MHz |                                          0.114 |
| image/histogram:14 | 4095 |  2.06 at 338, 0.764 at 924, 0.673 at 1056 MHz~ |  2.06 at 338, 0.764 at 924, 0.672 at 1056 MHz~ |  1.35 at 338, 0.749 at 618, 0.292 at 1578 MHz~ |
| image/histogram:1  |  256 |                              0.0294 at 338 MHz |                                                |                               0.165 at 338 MHz |
| image/histogram:1  | 1024 |                               0.124 at 338 MHz |                               0.124 at 338 MHz |                               0.622 at 338 MHz |
| image/histogram:1  | 4095 |  1.58 at 338, 0.591 at 924, 0.521 at 1056 MHz~ |  1.59 at 338, 0.521 at 1056, 0.35 at 1578 MHz~ |     2.9 at 924, 2.54 at 1056, 1.7 at 1578 MHz~ |
| image/stretch      |  256 |                               0.136 at 338 MHz |                                                |                              0.0522 at 338 MHz |
| image/stretch      | 1024 |                               0.342 at 338 MHz |                               0.255 at 338 MHz |                               0.182 at 338 MHz |
| image/stretch      | 2048 |                               0.964 at 338 MHz |                               0.882 at 338 MHz |                                0.59 at 338 MHz |
| image/stretch      | 4095 |   3.42 at 338, 1.15 at 1312, 1.06 at 1578 MHz~ |   3.34 at 338, 1.27 at 1056, 1.04 at 1578 MHz~ | 2.46 at 338, 0.942 at 1312, 0.882 at 1578 MHz~ |
| image/pipeline:24  |  256 |                3.75 at 338, 0.842 at 1578 MHz~ |                               1.99 at 338 MHz~ |                                1.77 at 338 MHz |
| image/pipeline:24  | 1024 |                                                |                                14.8 at 657 MHz |                                                |
| image/pipeline:24  | 2048 |                                                |                                 28 at 1312 MHz |                                                |

## First loop of a process in the default mode

Without VELA_GPU a loop can come before its shader is ready. Then it runs on the CPU, at once or after it waited. The table has every size at which this happened in the first loop of a process. A number above 1 in the last column is a cost of the default mode and not a fault of the measurement.

| workload         | size | processes | vela-auto ms | vela ms | vela-auto / vela |
| ---------------- | ---: | --------: | -----------: | ------: | ---------------: |
| image/blur       |  256 |    9 of 9 |         4.32 |     4.2 |             1.03 |
| image/sobel      |  256 |    9 of 9 |          1.1 |    1.05 |             1.04 |
| image/convolve   |  128 |    9 of 9 |         1.52 |    1.44 |             1.05 |
| image/mandelbrot |   64 |    9 of 9 |         1.85 |     1.8 |             1.03 |
| image/mandelbrot |  128 |    9 of 9 |         7.28 |    7.11 |             1.02 |

## Clock of the CPU

Every program starts after the same work on one core. The table shows the clock in GHz that this work reached, then the median clock during each program, from the cycles and the CPU time that the kernel counted. In brackets is the part of the CPU time on fast cores if it is below 95%. The last column compares the loops of both Vela builds where the GPU was never offered one, in loops of at least 0.1 ms. One line is one case. It is measured once more if the clocks differ by more than 5%, or 15% for a program that waits for the GPU, or if the last column is more than 10% from 1. If that happens again, the case is not usable and is missing from all other tables. Programs with a thread on every core are shown but not judged, because their clock is lower by design. If only a program that waits for the GPU has too low a clock, only that program is left out of the case, since its own waiting lowers it.

| workload           | size | measured | at the start | vela | vela-gpu | vela-auto | rust-1 | rust-1 alt |    rust-14 | rust-14 alt | blood | metal | vela-auto / vela |
| ------------------ | ---: | -------: | -----------: | ---: | -------: | --------: | -----: | ---------: | ---------: | ----------: | ----: | ----: | ---------------: |
| image/premultiply  |  256 |     cold | 4.02 to 4.02 |      |     3.87 |           |        |            |            |             |       |  3.96 |                  |
| image/premultiply  |  256 |     warm | 4.03 to 4.04 | 3.98 |     3.87 |      3.98 |   3.82 |            |       3.64 |             |  3.82 |  3.94 |             0.95 |
| image/premultiply  | 1024 |     warm | 4.02 to 4.03 | 4.02 |     3.90 |      3.92 |   3.99 |            | 3.71 (92%) |             |  3.99 |  3.96 |                  |
| image/premultiply  | 2048 | complete | 4.02 to 4.04 | 4.03 |          |      3.92 |   4.03 |            | 3.98 (88%) |             |  4.03 |       |                  |
| image/premultiply  | 2048 |     warm | 4.02 to 4.04 | 4.03 |     3.90 |      3.91 |   4.02 |            | 3.83 (90%) |             |  4.02 |  3.94 |                  |
| image/premultiply  | 4095 | complete | 4.03 to 4.04 | 4.04 |          |      3.94 |   4.03 |            | 3.96 (93%) |             |  4.03 |       |                  |
| image/premultiply  | 4095 |     warm | 4.02 to 4.04 | 4.03 |     3.87 |      3.87 |   4.03 |            | 3.88 (88%) |             |  4.03 |  3.97 |                  |
| image/grayscale    |  256 |     warm | 4.01 to 4.03 | 3.95 |     3.89 |      3.98 |   3.82 |            |       3.63 |             |  3.82 |  3.94 |             1.00 |
| image/grayscale    | 1024 |     warm | 4.01 to 4.04 | 4.03 |     3.89 |      3.94 |   3.99 |            | 3.71 (91%) |             |  3.98 |  3.95 |                  |
| image/grayscale    | 2048 | complete | 4.04 to 4.04 | 4.04 |          |      3.91 |   4.03 |            | 3.98 (88%) |             |  4.03 |       |                  |
| image/grayscale    | 2048 |     warm | 4.01 to 4.04 | 4.03 |     3.84 |      3.86 |   4.02 |            | 3.82 (90%) |             |  4.02 |  3.94 |                  |
| image/grayscale    | 4095 | complete | 4.04 to 4.04 | 4.04 |          |      3.97 |   4.03 |            | 3.95 (91%) |             |  4.04 |       |                  |
| image/grayscale    | 4095 |     warm | 4.03 to 4.04 | 4.04 |     3.88 |      3.86 |   4.03 |            | 3.88 (88%) |             |  4.03 |  3.98 |                  |
| image/adjust       |  256 |     warm | 4.01 to 4.04 | 4.00 |     3.88 |      3.99 |   3.89 |            |       3.50 |             |  3.84 |  3.94 |             0.99 |
| image/adjust       | 1024 |     warm | 4.01 to 4.04 | 4.03 |     3.88 |      3.93 |   4.02 |            | 3.79 (88%) |             |  4.00 |  3.94 |                  |
| image/adjust       | 2048 | complete | 4.03 to 4.04 | 4.03 |          |      3.92 |   4.03 |            | 3.97 (86%) |             |  4.03 |       |                  |
| image/adjust       | 2048 |     warm | 4.03 to 4.04 | 4.04 |     3.83 |      3.85 |   4.03 |            | 3.85 (86%) |             |  4.03 |  3.95 |                  |
| image/adjust       | 4095 | complete | 4.03 to 4.04 | 4.04 |          |      3.96 |   4.04 |            | 3.95 (92%) |             |  4.03 |       |                  |
| image/adjust       | 4095 |     warm | 4.03 to 4.04 | 4.04 |     3.87 |      3.86 |   4.03 |            | 3.86 (86%) |             |  4.03 |  3.97 |                  |
| image/over         |  256 |     warm | 4.01 to 4.04 | 4.01 |     3.88 |      4.00 |   3.86 |            |       3.59 |             |  3.86 |  3.94 |             1.00 |
| image/over         | 1024 | complete | 4.04 to 4.04 | 4.03 |          |      3.95 |   4.02 |            | 3.98 (92%) |             |  4.02 |       |                  |
| image/over         | 1024 |     warm | 4.02 to 4.04 | 4.03 |     3.88 |      3.93 |   4.01 |            | 3.76 (91%) |             |  4.01 |  3.95 |                  |
| image/over         | 2048 | complete | 4.03 to 4.04 | 4.03 |          |      3.91 |   4.03 |            | 4.00 (93%) |             |  4.03 |       |                  |
| image/over         | 2048 |     warm | 4.03 to 4.04 | 4.04 |     3.85 |      3.84 |   4.03 |            | 3.87 (89%) |             |  4.03 |  3.94 |                  |
| image/over         | 4095 | complete | 4.04 to 4.04 | 4.04 |          |      3.95 |   4.03 |            | 3.98 (94%) |             |  4.04 |       |                  |
| image/over         | 4095 |     warm | 4.03 to 4.04 | 4.04 |     3.88 |      3.88 |   4.03 |            | 3.88 (89%) |             |  4.04 |  3.98 |                  |
| image/blur         |  256 |     warm | 4.02 to 4.04 | 4.03 |     3.85 |      3.92 |   4.01 |            | 3.67 (91%) |             |  3.98 |  3.93 |                  |
| image/blur         |  512 |     warm | 4.01 to 4.04 | 4.03 |     3.85 |      3.89 |   4.03 |            | 3.80 (85%) |             |  4.02 |  3.93 |                  |
| image/blur         | 1024 | complete | 4.03 to 4.04 | 4.03 |          |      3.94 |   4.03 |            | 3.84 (85%) |             |  4.02 |       |                  |
| image/blur         | 1024 |     warm | 4.02 to 4.04 | 4.04 |     3.83 |      3.87 |   4.03 |            | 3.82 (85%) |             |  4.03 |  3.88 |                  |
| image/blur         | 2048 | complete | 4.04 to 4.04 | 4.03 |          |      3.91 |   4.04 |            | 3.89 (86%) |             |  4.04 |       |                  |
| image/blur         | 2048 |     warm | 4.04 to 4.04 | 4.04 |     3.71 |      3.78 |   4.04 |            | 3.85 (84%) |             |  4.04 |  3.93 |                  |
| image/sobel        |  256 |     warm | 4.03 to 4.04 | 4.02 |     3.88 |      3.92 |   3.90 |            |       3.51 |             |  3.91 |  3.94 |                  |
| image/sobel        | 1024 | complete | 4.03 to 4.04 | 4.04 |          |      3.95 |   4.01 |            | 3.95 (88%) |             |  4.02 |       |                  |
| image/sobel        | 1024 |     warm | 4.03 to 4.04 | 4.04 |     3.88 |      3.94 |   4.01 |            | 3.79 (88%) |             |  4.03 |  3.95 |                  |
| image/sobel        | 2048 | complete | 4.04 to 4.04 | 4.04 |          |      3.92 |   4.03 |            | 3.98 (88%) |             |  4.04 |       |                  |
| image/sobel        | 2048 |     warm | 4.02 to 4.04 | 4.04 |     3.82 |      3.79 |   4.02 |            | 3.85 (85%) |             |  4.04 |  3.95 |                  |
| image/sobel        | 4095 | complete | 4.03 to 4.04 | 4.04 |          |      3.95 |   4.04 |            | 3.98 (95%) |             |  4.04 |       |                  |
| image/sobel        | 4095 |     warm | 4.03 to 4.04 | 4.04 |     3.75 |      3.86 |   4.03 |            | 3.86 (86%) |             |  4.04 |  3.97 |                  |
| image/convolve     |  128 |     warm | 4.02 to 4.04 | 4.02 |     3.89 |      3.93 |   3.96 |            | 3.67 (88%) |             |  3.96 |  3.95 |                  |
| image/convolve     |  512 |     warm | 4.02 to 4.04 | 4.04 |     3.88 |      3.89 |   4.02 |            | 3.83 (83%) |             |  4.03 |  3.93 |                  |
| image/convolve     | 1024 | complete | 4.04 to 4.04 | 4.04 |          |      3.95 |   4.04 |            | 3.87 (83%) |             |  4.04 |       |                  |
| image/convolve     | 1024 |     warm | 4.03 to 4.04 | 4.03 |     3.76 |      3.87 |   4.04 |            | 3.83 (84%) |             |  4.04 |  3.86 |                  |
| image/convolve     | 2048 | complete | 4.04 to 4.04 | 4.04 |          |      3.90 |   4.04 |            | 3.89 (85%) |             |  4.04 |       |                  |
| image/convolve     | 2048 |     warm | 4.03 to 4.04 | 4.03 |     3.76 |      3.75 |   4.04 |            | 3.86 (84%) |             |  4.04 |  3.91 |                  |
| image/mandelbrot   |   64 |     warm | 4.03 to 4.04 | 4.02 |     3.89 |      3.93 |   3.97 |            | 3.67 (89%) |             |  3.97 |  3.94 |                  |
| image/mandelbrot   |  128 |     warm | 4.03 to 4.04 | 4.03 |     3.90 |      3.91 |   4.02 |            |       3.81 |             |  4.02 |  3.94 |                  |
| image/mandelbrot   |  256 |     warm | 4.03 to 4.04 | 4.04 |     3.88 |      3.89 |   4.04 |            |       3.91 |             |  4.03 |  3.94 |                  |
| image/mandelbrot   |  512 | complete | 4.04 to 4.04 | 4.04 |          |      3.92 |   4.03 |            | 3.92 (90%) |             |  4.03 |       |                  |
| image/mandelbrot   |  512 |     warm | 4.03 to 4.04 | 4.03 |     3.82 |      3.86 |   4.03 |            |       3.91 |             |  4.03 |  3.88 |                  |
| image/mandelbrot   | 1000 | complete | 4.03 to 4.04 | 4.04 |          |      3.94 |   4.04 |            |       3.92 |             |  4.04 |       |                  |
| image/mandelbrot   | 1000 |     warm | 4.02 to 4.04 | 4.03 |     3.78 |      3.87 |   4.03 |            |       3.90 |             |  4.03 |  3.84 |                  |
| image/mandelbrot   | 2048 | complete | 4.03 to 4.04 | 4.03 |          |      3.90 |   4.03 |            |       3.92 |             |  4.04 |       |                  |
| image/mandelbrot   | 4095 | complete | 4.02 to 4.04 | 4.03 |          |      3.96 |   4.03 |            |       3.92 |             |  4.03 |       |                  |
| image/histogram    |  256 |     warm | 4.03 to 4.04 | 3.94 |     3.89 |      3.98 |   3.85 |       3.83 |       3.61 |        3.63 |  3.84 |  3.95 |             0.99 |
| image/histogram    | 1024 |     warm | 4.03 to 4.04 | 4.02 |     3.88 |      3.93 |   4.00 |       4.00 | 3.73 (89%) |  3.70 (92%) |  4.01 |  3.94 |                  |
| image/histogram    | 2048 | complete | 4.04 to 4.04 | 4.04 |          |      3.89 |   4.03 |       4.03 | 3.97 (91%) |  3.97 (92%) |  4.03 |       |                  |
| image/histogram    | 2048 |     warm | 4.03 to 4.04 | 4.04 |     3.69 |      3.69 |   4.03 |       4.03 | 3.83 (86%) |  3.82 (87%) |  4.02 |  3.93 |                  |
| image/histogram    | 4095 | complete | 4.04 to 4.04 | 4.04 |          |      3.87 |   4.04 |       4.04 | 3.98 (93%) |  4.00 (93%) |  4.04 |       |                  |
| image/histogram    | 4095 |     warm | 4.04 to 4.04 | 4.04 |     3.73 |      3.74 |   4.04 |       4.04 | 3.84 (86%) |  3.83 (87%) |  4.04 |  3.89 |                  |
| image/histogram:14 |  256 |     warm | 4.03 to 4.04 | 3.95 |     3.88 |      3.98 |   3.85 |       3.84 |       3.63 |        3.64 |  3.84 |  3.94 |             0.99 |
| image/histogram:14 | 1024 |     warm | 4.02 to 4.04 | 4.03 |     3.89 |      3.93 |   4.01 |       4.00 | 3.75 (89%) |  3.71 (92%) |  4.01 |  3.94 |                  |
| image/histogram:14 | 4095 | complete | 4.04 to 4.04 | 4.04 |          |      3.97 |   4.04 |       4.04 | 4.00 (94%) |  4.00 (94%) |  4.04 |       |                  |
| image/histogram:14 | 4095 |     warm | 4.03 to 4.04 | 4.04 |     3.89 |      3.90 |   4.03 |       4.03 | 3.85 (87%) |  3.86 (88%) |  4.03 |  3.93 |                  |
| image/histogram:1  |  256 |     warm | 4.03 to 4.04 | 3.94 |     3.88 |      3.97 |   3.85 |       3.86 |       3.64 |        3.63 |  3.88 |  3.91 |             0.99 |
| image/histogram:1  | 1024 |     warm | 4.03 to 4.04 | 4.03 |     3.88 |      3.92 |   4.00 |       4.01 | 3.74 (91%) |  3.74 (90%) |  4.01 |  3.73 |                  |
| image/histogram:1  | 4095 | complete | 4.03 to 4.04 | 4.04 |          |      3.96 |   4.03 |       4.03 | 3.99 (94%) |  3.99 (94%) |  4.03 |       |                  |
| image/histogram:1  | 4095 |     warm | 4.03 to 4.04 | 4.04 |     3.89 |      3.89 |   4.04 |       4.04 | 3.85 (88%) |  3.85 (87%) |  4.04 |  3.90 |                  |
| image/stretch      |  256 |     cold | 4.03 to 4.03 |      |     3.87 |           |        |            |            |             |       |  3.95 |                  |
| image/stretch      |  256 |     warm | 4.03 to 4.04 | 3.97 |     3.81 |      3.99 |   3.90 |       3.88 |       3.55 |        3.57 |  3.89 |  3.91 |             1.00 |
| image/stretch      | 1024 | complete | 4.04 to 4.04 | 4.04 |          |      3.94 |   4.02 |       4.02 | 3.93 (86%) |  3.95 (87%) |  4.02 |       |                  |
| image/stretch      | 1024 |     warm | 4.03 to 4.04 | 4.04 |     3.82 |      3.90 |   4.03 |       4.02 | 3.72 (92%) |  3.70 (94%) |  4.02 |  3.92 |                  |
| image/stretch      | 2048 | complete | 4.04 to 4.04 | 4.04 |          |      3.92 |   4.04 |       4.04 | 3.94 (90%) |  3.95 (89%) |  4.04 |       |                  |
| image/stretch      | 2048 |     warm | 4.03 to 4.04 | 4.04 |     3.71 |      3.71 |   4.03 |       4.04 | 3.83 (87%) |  3.83 (89%) |  4.04 |  3.87 |                  |
| image/stretch      | 4095 | complete | 4.04 to 4.04 | 4.04 |          |      3.94 |   4.04 |       4.04 | 3.94 (90%) |  3.95 (90%) |  4.04 |       |                  |
| image/stretch      | 4095 |     warm | 4.04 to 4.04 | 4.04 |     3.79 |      3.81 |   4.04 |       4.02 | 3.83 (85%) |  3.84 (86%) |  4.04 |  3.93 |                  |
| image/pipeline:24  |  256 |     cold | 4.03 to 4.03 |      |     3.79 |           |        |            |            |             |       |  3.93 |                  |
| image/pipeline:24  |  256 | complete | 4.03 to 4.04 | 4.04 |          |      3.98 |   4.03 |            |       3.59 |             |  4.03 |       |                  |
| image/pipeline:24  |  256 |     warm | 4.03 to 4.04 | 4.04 |     3.67 |      3.98 |   4.04 |            |       3.57 |             |  4.04 |  3.86 |                  |
| image/pipeline:24  | 1024 | complete | 4.04 to 4.04 | 4.04 |          |      3.83 |   4.04 |            | 3.79 (86%) |             |  4.04 |       |                  |
| image/pipeline:24  | 2048 | complete | 4.04 to 4.04 | 4.04 |          |      3.76 |   4.04 |            | 3.84 (84%) |             |  4.04 |       |                  |
