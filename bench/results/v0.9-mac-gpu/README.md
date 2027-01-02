# GPU loops on an Apple M4 Pro

**A [second comparison](../v0.9-mac-gpu-2/README.md) measured a newer Vela against the same programs.** It was also measured in a different way, so do not compare the numbers on both pages. This page keeps the results of the first run.

A Vela program built with [`--with-gpu`](../../../docs/gpu.md) is mostly faster than the same program built without it, and mostly slower than Rust on all 14 cores. As a whole process it won 51 of 53 comparisons with ordinary Vela. Against Rust on all cores it won 12, lost 40 and one was undecided.

- **Where it wins against all cores:** large pictures, if each pixel needs some calculation. The clearest case is a Mandelbrot picture with 4,095 by 4,095 pixels. The whole process took 86 ms, Rust on all cores 372 ms, Rust on one thread 1.4 seconds and ordinary Vela 7.4 seconds. The GPU ran at 495 to 681 MHz. Every one of the 12 wins is a picture.
- **Where it loses against all cores:** every matrix and every particle workload as a whole process, and most smaller pictures. A matrix product of 2,048 by 2,048 `f32` values took 244 ms with the GPU at 1378 MHz. Rust needed 92 ms with its loops in a better order.
- **Why ordinary Vela loses so clearly:** its CPU code for these loops is slow. On one thread it took 2 to 27 times as long as the faster of Rust and Blood in the largest warm loops. So a large factor over ordinary Vela says as much about that code as about the GPU.

These results are separate from the [CPU benchmarks](../../README.md) and their strict gate. Nothing here counts there.

## Results

The program built with `--with-gpu` ran in its default mode, in which Vela itself chooses between the CPU and the GPU. A factor is the time of the other program divided by the time of this one, so **a number above 1 means that `--with-gpu` was faster**. W is a win, L a loss and = undecided. A win or loss needs medians that differ by at least 3% and an exact sign test over the rounds with p <= 0.05.

The middle column has the faster of Rust and Blood on one thread. Blood was measured on one thread only. Where the same work can be done in a better order on a CPU, as in a matrix product by rows, the faster order counts. The last column is the clock of the GPU during the measured loop, and `CPU` means that the loop stayed there. This GPU runs between 338 and 1578 MHz, and macOS decides the clock. A range means that the runs of this case met different clocks.

### All sizes

| compared with                           | wins | losses | undecided |
| --------------------------------------- | ---: | -----: | --------: |
| Whole process, ordinary Vela            |   51 |      1 |         1 |
| Whole process, best on one thread       |   21 |     30 |         2 |
| Whole process, Rust on all cores        |   12 |     40 |         1 |
| One warm repetition, ordinary Vela      |   66 |      2 |        12 |
| One warm repetition, best on one thread |   43 |     36 |         1 |
| One warm repetition, Rust on all cores  |   24 |     51 |         5 |

### Whole process, largest size

| workload             |     size | `--with-gpu`, ms | ordinary Vela | best on one thread | Rust on all cores |       GPU clock |
| -------------------- | -------: | ---------------: | ------------: | -----------------: | ----------------: | --------------: |
| matrix/multiply      | 16777215 |             96.6 |       0.955 L |            0.687 L |           0.688 L |             CPU |
| matrix/scaleAdd      | 16777215 |              112 |        1.01 = |            0.627 L |           0.622 L |         338 MHz |
| matrix/timesVector   |     4095 |             51.5 |        1.61 W |            0.634 L |             0.5 L |         338 MHz |
| matrix/transpose     |     4095 |             97.4 |         1.6 W |            0.885 L |           0.515 L |         338 MHz |
| matrix/product       |     2048 |              244 |        41.4 W |             2.24 W |           0.378 L |        1378 MHz |
| matrix/productWords  |     1024 |             40.3 |        30.4 W |             1.81 W |           0.418 L |         338 MHz |
| image/premultiply    |     4095 |               50 |        7.21 W |              1.3 W |             1.2 W |         338 MHz |
| image/grayscale      |     4095 |             49.9 |        6.29 W |             1.28 W |             1.2 W |         338 MHz |
| image/adjust         |     4095 |             50.6 |        8.32 W |             1.47 W |             1.2 W |         338 MHz |
| image/over           |     4095 |             57.2 |        13.7 W |             2.21 W |            2.03 W |         338 MHz |
| image/blur           |     2048 |             30.6 |        11.1 W |             1.82 W |            0.85 L |         338 MHz |
| image/sobel          |     4095 |             53.8 |        10.7 W |             1.55 W |            1.18 W |         338 MHz |
| image/convolve       |     2048 |             32.6 |        13.6 W |              2.6 W |           0.812 L |         338 MHz |
| image/mandelbrot     |     4095 |             86.3 |        86.3 W |             16.6 W |            4.31 W |  495 to 681 MHz |
| image/histogram      |     4095 |             43.2 |        6.55 W |             1.08 W |           0.932 = |         338 MHz |
| image/histogram:14   |     4095 |             66.6 |        4.63 W |            0.541 L |           0.911 L |         338 MHz |
| image/histogram:1    |     4095 |             58.7 |        5.26 W |            0.766 L |            1.07 W |         338 MHz |
| image/stretch        |     4095 |             70.6 |        7.09 W |             1.29 W |            1.07 W |  338 to 565 MHz |
| image/pipeline:24    |     2048 |              110 |        89.3 W |             9.95 W |            2.57 W | 338 to 1074 MHz |
| particles/drift:1    |  8388608 |              146 |        2.94 W |            0.715 L |           0.706 L |         338 MHz |
| particles/drift:100  |   524288 |             56.5 |        18.6 W |             1.34 W |           0.507 L |         442 MHz |
| particles/tumble:1   |  8388608 |              101 |        1.61 W |            0.575 L |           0.698 L |         338 MHz |
| particles/tumble:100 |   524288 |             28.8 |        6.36 W |            0.984 = |            0.64 L |         338 MHz |
| particles/bodies:1   |    16384 |             67.9 |        38.7 W |             1.42 W |           0.223 L |         845 MHz |
| particles/bodies:20  |     4096 |             97.2 |        32.5 W |             1.23 W |           0.209 L |        1090 MHz |

### One warm repetition, largest size

| workload             |     size | `--with-gpu`, ms | ordinary Vela | best on one thread | Rust on all cores |       GPU clock |
| -------------------- | -------: | ---------------: | ------------: | -----------------: | ----------------: | --------------: |
| matrix/multiply      | 16777215 |             1.71 |        10.3 W |            0.999 = |           0.618 L |         338 MHz |
| matrix/scaleAdd      | 16777215 |             2.61 |        9.81 W |            0.545 L |           0.354 L | 338 to 1462 MHz |
| matrix/timesVector   |     4095 |             2.41 |        22.9 W |             3.61 W |           0.551 L | 338 to 1578 MHz |
| matrix/transpose     |     4095 |             1.68 |          46 W |             23.1 W |            3.71 W |         338 MHz |
| matrix/product       |      512 |             4.89 |        31.7 W |             1.67 W |           0.269 L | 338 to 1578 MHz |
| matrix/productWords  |      512 |             2.23 |        68.2 W |             3.67 W |           0.536 L |         338 MHz |
| image/premultiply    |     4095 |            0.848 |         109 W |             7.98 W |            1.24 W |         338 MHz |
| image/grayscale      |     4095 |             0.77 |        60.5 W |             6.44 W |            1.03 W |         338 MHz |
| image/adjust         |     4095 |             1.25 |         123 W |             7.88 W |            2.64 W |         338 MHz |
| image/over           |     4095 |             1.59 |         172 W |             7.05 W |            1.07 W |         338 MHz |
| image/blur           |     2048 |             2.57 |         105 W |             13.9 W |            3.52 W |         338 MHz |
| image/sobel          |     4095 |             1.47 |         181 W |             15.5 W |             2.3 W |         338 MHz |
| image/convolve       |     2048 |             2.29 |         161 W |               29 W |            4.19 W | 338 to 1578 MHz |
| image/mandelbrot     |     1000 |             1.72 |         251 W |               48 W |            11.2 W | 338 to 1578 MHz |
| image/histogram      |     4095 |             4.28 |        8.53 W |                2 W |            0.31 L |        1578 MHz |
| image/histogram:14   |     4095 |             2.67 |        13.8 W |             3.21 W |           0.501 L |        1578 MHz |
| image/histogram:1    |     4095 |             1.29 |        28.1 W |             7.27 W |            1.15 = | 338 to 1578 MHz |
| image/stretch        |     4095 |             4.81 |        16.3 W |             3.78 W |           0.582 L |        1578 MHz |
| image/pipeline:24    |      256 |             64.6 |        2.33 W |            0.255 L |           0.225 L |  338 to 950 MHz |
| particles/drift:1    |  8388608 |             6.66 |        23.9 W |             1.25 W |           0.286 L | 338 to 1485 MHz |
| particles/drift:100  |   524288 |             13.5 |        76.7 W |             3.96 W |            1.39 W |         994 MHz |
| particles/tumble:1   |  8388608 |             3.79 |        7.66 W |            0.921 L |           0.324 L |  338 to 919 MHz |
| particles/tumble:100 |   524288 |             6.61 |          26 W |              3.3 W |            1.59 W |         338 MHz |
| particles/bodies:1   |     4096 |             4.76 |        33.1 W |             1.22 W |           0.168 L | 338 to 1056 MHz |
| particles/bodies:20  |      256 |             7.72 |        1.61 W |           0.0595 L |          0.0269 L | 338 to 1056 MHz |

The three pages with all sizes also have each program on its own, hand-written Metal, device times and the clock of every program: [matrix](matrix.md), [image](image.md) and [particles](particles.md).

### How to read them

- **Whole process** is a process from its start to its end, with its input, the work once and a checksum. The compiled shader is already in the cache of macOS. Sizes at which ordinary Vela ends within about 30 ms are missing here, because the program is over before the GPU is ready. They are among the warm results.
- **One warm repetition** is the work alone in a process that is already running. Only the loop is timed.
- **First start:** without a compiled shader in the cache, a process took 84 to 147 ms instead of 20 to 43. macOS compiles the shaders then. This happens once after each build, and the tables above do not include it.
- **Hand-written Metal** was faster in most warm cases. Against Vela forced onto the GPU it won 38, lost 11, 26 were undecided and 5 had too few repetitions at the same clock. For Mandelbrot it needed only 22 to 55% of Vela's time. Don't compare the whole processes: Vela prepares part of its input on the GPU there, and the Metal programs do that on the CPU.
- **The default mode does not always choose the faster side.** A single loop needs an estimated 4 million operations to use the GPU. At 256 by 256 pixels this keeps five warm loops on the CPU that the GPU would finish sooner at 338 MHz: `over` (1.07 ms instead of 0.13), `adjust` (0.59 instead of 0.13), `premultiply` (0.34 instead of 0.13), `grayscale` (0.19 instead of 0.13) and `histogram:1` (0.143 instead of 0.132). `pipeline:24` at that size takes 82 ms as a whole process instead of 43 for the same reason. `transpose` at 1,024 also stays on the CPU, but only because its ten loops end before the device is ready. The opposite happens with few elements and many steps, such as 86 bodies over 100 steps. The [guide](../../../docs/gpu.md#limits) has that case, which was measured separately.
- **Small warm loops against all cores:** the Rust programs for matrices and images start their threads anew in each repetition, without a pool. That costs them most in the shortest loops. Three of the 24 warm wins against all cores are such short matrix loops, `multiply` and `scaleAdd` at 65,536 and `transpose` at 256. Vela kept them on the CPU.

## The first loop of a process

In the default mode a loop can come before its shader is ready. The version `50e20b7` then waited even if the CPU would have been done long before. Since `6d93355` a loop that the CPU is estimated to finish within 20 ms does not wait. Programs that end within about 20 ms gain from this. In `mandelbrot` at 512 and `premultiply` at 1,024 the measured loop takes longer than before, because it waits for the shader itself. In the old version an earlier loop, which prepares the input, had already done that, so look at the whole process there. One of the six cases lost, `premultiply` at 1,024, whose whole process takes 25.9 ms instead of 22.6. Medians of 12 processes each, with compiled shaders in the cache:

| first loop  | size | `50e20b7` ms | `6d93355` ms | ordinary Vela ms | old / new | loop on the GPU, old and new |
| ----------- | ---: | -----------: | -----------: | ---------------: | --------: | ---------------------------: |
| mandelbrot  |   64 |         6.21 |         1.85 |             1.79 |    3.36 W |                0 and 0 of 12 |
| mandelbrot  |  128 |         13.4 |         7.26 |             7.08 |    1.85 W |               12 and 0 of 12 |
| mandelbrot  |  256 |         13.7 |         13.9 |             27.9 |   0.985 = |              12 and 12 of 12 |
| mandelbrot  |  512 |         3.93 |         10.9 |              111 |    0.36 L |              12 and 12 of 12 |
| premultiply |  256 |        0.354 |        0.356 |            0.379 |   0.995 = |                0 and 0 of 12 |
| premultiply | 1024 |        0.488 |         2.87 |             6.03 |    0.17 L |              12 and 12 of 12 |

| whole process | size | `50e20b7` ms | `6d93355` ms | ordinary Vela ms | old / new | loop on the GPU, old and new |
| ------------- | ---: | -----------: | -----------: | ---------------: | --------: | ---------------------------: |
| mandelbrot    |   64 |         12.2 |         7.75 |             5.86 |    1.57 W |                0 and 0 of 12 |
| mandelbrot    |  128 |         20.4 |         13.4 |             11.1 |    1.52 W |               12 and 0 of 12 |
| mandelbrot    |  256 |         21.2 |         21.5 |             32.8 |   0.985 = |              12 and 12 of 12 |
| mandelbrot    |  512 |         22.2 |         21.5 |              118 |    1.04 W |              12 and 12 of 12 |
| premultiply   |  256 |         6.84 |         6.86 |             5.48 |   0.998 = |                0 and 0 of 12 |
| premultiply   | 1024 |         22.6 |         25.9 |             26.2 |   0.874 L |              12 and 12 of 12 |

## Conditions

- One Mac: Apple M4 Pro with 10 performance and 4 efficiency cores and 64 GB, on AC power without low power mode.
- macOS 27.2.1 (26B131), Xcode 27.3 (27C47), Apple clang 21.0.0, rustc 1.98.1 (48a229cea) and blood 0.0.24 (store vintage #e480e909).
- Vela at revision `6d93355edea19353507b2191624ae08b8e229e92`, without local changes, on 2 January 2027.
- **The Mac was not idle.** The system service `fseventsd` kept one full core busy the whole time. That hurts Rust on all cores most, because it has one core less, so it may do better on an idle Mac. WindowServer used up to half a core. The load average was 2.4 to 5.5. [conditions.txt](conditions.txt) has each part of the run.
- 9 rounds for each size, 6 for the largest ones and 5 cold starts. Every round ran each program once, in alternating order, 9,809 processes in all.
- All programs of a size had to print the same checksum, and every run that counts as a GPU run has the trace line of a completed command buffer.

**Vela has changed in three points since this run.** Above 16 MiB instead of 32, the device and not the CPU saves an array before a loop updates it. Every index hides from Metal's compiler how it was calculated, because that compiler got some addresses wrong. And `/` and `%` of `i64` by a fixed power of two are shifts now, unless a kernel can divide in 32 bits. Of these programs, only the slower checked version of `adjust` has such a division. These tables show none of this.

### The clock of the CPU

An idle processor lowers its clock, so a program that starts after a pause can look slower than it is. Every program therefore started after 100 ms of work on one core. Before the 9,809 starts the median clock was 4.04 GHz, and 99% of them were above 3.91 GHz. [clock.json](clock.json) has the test that 100 ms is enough and 50 ms is not.

These limits were fixed before the run. They apply to the medians of a case, which is one workload at one size in one kind of measurement.

| What | Limit |
| --- | --- |
| Clock before the start, between any two programs | 5% |
| Clock of a process, between two CPU programs with one thread | 5% |
| The same between a program that waits for the GPU and any other one | 15% |
| Loops of the default mode against ordinary Vela, if none was offered to the GPU | 10% |

A case beyond a limit was measured once more. **Three of 161 cases were beyond it twice and count nowhere:**

| Case | First measurement | Repeat |
| --- | --- | --- |
| image, `stretch` at 2048, warm | Vela on the GPU 3.38 GHz, ordinary Vela 4.04 | 3.38 and 4.04 |
| particles, `bodies:20` at 1024, warm | Metal 2.87 GHz, ordinary Vela 4.04 | 2.86 and 4.04 |
| particles, `bodies:20` at 2048, warm | Metal 3.07 GHz, ordinary Vela 4.04 | 3.11 and 4.04 |

## Build commands

Rust and Blood were built with their usual settings for speed, and they are the same as in the [strict CPU benchmarks](../../run.py) except for `panic=abort`, which the Rust programs here do not set. `DOMAIN` is `matrix`, `image` or `particles`. [build.py](../../gpu/build.py) runs these commands.

```sh
# Vela, ordinary and with the flag
VELA_DRIVER=self-hosted VELA_GPU_PLANNER=require ./vela build bench/gpu/DOMAIN/vela/main.vel -o vela
VELA_DRIVER=self-hosted VELA_GPU_PLANNER=require ./vela build bench/gpu/DOMAIN/vela/main.vel -o vela-gpu --with-gpu

# Rust, one program for one and for all threads
rustc -C opt-level=3 -C target-cpu=native bench/gpu/DOMAIN/rust/main.rs -o rust

# Blood, in a copy of bench/gpu/DOMAIN/blood
BLOOD_CPU=native blood build DOMAIN.main --release --opt 3 -o blood

# Hand-written Metal
clang bench/gpu/DOMAIN/metal/main.m -ffp-contract=off -O3 -fobjc-arc -framework Metal -framework Foundation -o metal
```

`-ffp-contract=off` keeps the C code around the kernel from rounding differently. The shaders are compiled with `MTLMathModeSafe` for the same reason.

## Files

`matrix.json.gz`, `image.json.gz` and `particles.json.gz` hold every sample, including the first measurement of each repeated case. `first-loop.json.gz` has the samples of the first loops. These commands print the tables again:

```sh
python3 -B bench/gpu/report.py --short bench/results/v0.9-mac-gpu/matrix.json.gz bench/results/v0.9-mac-gpu/image.json.gz bench/results/v0.9-mac-gpu/particles.json.gz
python3 -B bench/gpu/report.py bench/results/v0.9-mac-gpu/image.json.gz
```

The [protocol](../../gpu/PROTOCOL.md) explains how the programs are measured and how to repeat the run.
