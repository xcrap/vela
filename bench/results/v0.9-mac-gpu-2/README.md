# GPU loops on an Apple M4 Pro, second comparison

Vela programs built with [`--with-gpu`](../../../docs/gpu.md) were mostly faster than the same programs built without it, and mostly slower than Rust on all 14 cores. Against ordinary Vela they had 51 wins, 1 loss and 1 undecided as whole processes, and against Rust on all cores 13 wins, 37 losses and 3 undecided.

- **Where it wins against all cores.** In the clearest case, a Mandelbrot picture with 4,095 by 4,095 pixels took 64 ms as a whole process with the GPU at 338 to 826 MHz. Rust took 374 ms on all cores and ordinary Vela 7.4 seconds. Every one of these 13 wins is a picture.
- **Where it loses.** Matrix programs and particle programs never beat Rust on all cores as a whole process. `bodies:1` with 16,384 bodies took 38 ms with the GPU at 638 MHz. Rust needed 15 ms.
- **Why ordinary Vela is so far behind:** its CPU code for these loops is slow. On one thread it took 2 to 27 times as long as the faster of Rust and Blood in the largest warm loops. So a large factor over ordinary Vela says as much about that code as about the GPU.

This page replaces the [first comparison](../v0.9-mac-gpu/README.md), because nearly every GPU loop has changed since then. All programs, also those in Rust, Blood and hand-written Metal, were measured again in one session. These results are separate from the [CPU benchmarks](../../README.md) and their strict gate. Nothing here counts there.

## Results

The program built with `--with-gpu` ran in its default mode, in which Vela itself chooses between the CPU and the GPU. A factor is the time of the other program divided by the time of this one, so above 1 means that `--with-gpu` was faster. W is a win, L a loss and = undecided. `CPU` in the last column means that Vela kept the loop on the CPU. A win or loss needs medians that differ by at least 3% and an exact sign test over the rounds with p <= 0.05.

The middle column has the faster of Rust and Blood on one thread. Blood was measured on one thread only. Where the same work can be done in a better order on a CPU, as in a matrix product by rows, the faster order counts. This GPU runs between 338 and 1578 MHz, and macOS decides the clock. A range means that the runs of this case met different clocks.

### All sizes

| compared with                           | wins | losses | undecided |
| --------------------------------------- | ---: | -----: | --------: |
| Whole process, ordinary Vela            |   51 |      1 |         1 |
| Whole process, best on one thread       |   22 |     31 |         0 |
| Whole process, Rust on all cores        |   13 |     37 |         3 |
| One warm repetition, ordinary Vela      |   67 |      3 |        13 |
| One warm repetition, best on one thread |   49 |     31 |         3 |
| One warm repetition, Rust on all cores  |   25 |     54 |         4 |

### Whole process, largest size

| workload             |     size | `--with-gpu`, ms | ordinary Vela | best on one thread | Rust on all cores |      GPU clock |
| -------------------- | -------: | ---------------: | ------------: | -----------------: | ----------------: | -------------: |
| matrix/multiply      | 16777215 |              101 |       0.927 L |            0.669 L |           0.668 L |            CPU |
| matrix/scaleAdd      | 16777215 |              111 |        1.01 = |            0.612 L |           0.617 L |        338 MHz |
| matrix/timesVector   |     4095 |             50.2 |        1.65 W |            0.651 L |           0.516 L |        338 MHz |
| matrix/transpose     |     4095 |             95.7 |        1.62 W |             0.89 L |            0.51 L |        338 MHz |
| matrix/product       |     2048 |             96.4 |         106 W |             5.71 W |           0.967 = |       1168 MHz |
| matrix/productWords  |     1024 |             38.8 |        31.6 W |             1.89 W |           0.432 L |        410 MHz |
| image/premultiply    |     4095 |             52.6 |        6.91 W |             1.27 W |            1.16 W |        338 MHz |
| image/grayscale      |     4095 |             52.1 |        6.07 W |             1.24 W |            1.16 W |        338 MHz |
| image/adjust         |     4095 |             52.5 |        8.09 W |             1.42 W |            1.17 W |        338 MHz |
| image/over           |     4095 |             60.9 |          13 W |             2.12 W |            1.95 W | 338 to 470 MHz |
| image/blur           |     2048 |             32.2 |        10.6 W |             1.73 W |           0.817 L |        338 MHz |
| image/sobel          |     4095 |             54.1 |        10.7 W |             1.55 W |            1.18 W |        338 MHz |
| image/convolve       |     2048 |             32.5 |        13.5 W |             2.59 W |           0.817 L |        338 MHz |
| image/mandelbrot     |     4095 |             63.6 |         117 W |             22.4 W |            5.87 W | 338 to 826 MHz |
| image/histogram      |     4095 |             30.5 |        9.21 W |             1.52 W |             1.3 W |        338 MHz |
| image/histogram:14   |     4095 |             58.4 |        5.27 W |            0.622 L |            1.04 W |        338 MHz |
| image/histogram:1    |     4095 |             57.9 |        5.29 W |             0.77 L |            1.08 W |        338 MHz |
| image/stretch        |     4095 |             58.5 |        8.48 W |             1.53 W |            1.28 W |        338 MHz |
| image/pipeline:24    |     2048 |               85 |         115 W |             12.9 W |            3.33 W |       1312 MHz |
| particles/drift:1    |  8388608 |              146 |        2.96 W |            0.728 L |           0.716 L |        338 MHz |
| particles/drift:100  |   524288 |             37.3 |        28.3 W |             2.04 W |           0.739 L |        338 MHz |
| particles/tumble:1   |  8388608 |              106 |        1.56 W |            0.564 L |            0.67 L |        338 MHz |
| particles/tumble:100 |   524288 |             29.8 |        6.16 W |            0.959 L |           0.623 L |        338 MHz |
| particles/bodies:1   |    16384 |             37.6 |          70 W |             2.58 W |           0.388 L |        638 MHz |
| particles/bodies:20  |     4096 |             43.5 |        72.6 W |             2.75 W |           0.468 L |        782 MHz |

### One warm repetition, largest size

| workload             |     size | `--with-gpu`, ms | ordinary Vela | best on one thread | Rust on all cores |       GPU clock |
| -------------------- | -------: | ---------------: | ------------: | -----------------: | ----------------: | --------------: |
| matrix/multiply      | 16777215 |             1.34 |        13.3 W |             1.28 W |           0.787 L | 338 to 1578 MHz |
| matrix/scaleAdd      | 16777215 |             2.77 |        9.26 W |            0.516 L |           0.331 L | 338 to 1324 MHz |
| matrix/timesVector   |     4095 |              1.5 |        36.9 W |             5.81 W |           0.887 L | 338 to 1578 MHz |
| matrix/transpose     |     4095 |             1.47 |        52.7 W |             26.4 W |            4.25 W |         338 MHz |
| matrix/product       |      512 |             2.47 |        62.7 W |             3.31 W |           0.527 L |  338 to 924 MHz |
| matrix/productWords  |      512 |             2.33 |        65.4 W |             3.52 W |           0.532 L |         338 MHz |
| image/premultiply    |     4095 |             0.99 |        94.4 W |             6.85 W |            1.06 = |         338 MHz |
| image/grayscale      |     4095 |             1.01 |        46.2 W |             4.91 W |           0.784 L |         338 MHz |
| image/adjust         |     4095 |             1.23 |         127 W |             8.06 W |             2.7 W | 338 to 1578 MHz |
| image/over           |     4095 |             1.17 |         235 W |             9.59 W |            1.45 W | 338 to 1578 MHz |
| image/blur           |     2048 |             2.23 |         120 W |             16.3 W |            4.02 W | 338 to 1578 MHz |
| image/sobel          |     4095 |             1.02 |         259 W |             22.4 W |            3.32 W | 338 to 1578 MHz |
| image/convolve       |     2048 |             1.48 |         250 W |             44.6 W |            6.44 W | 338 to 1578 MHz |
| image/mandelbrot     |     1000 |             1.57 |         273 W |             52.1 W |            12.3 W |         338 MHz |
| image/histogram      |     4095 |             0.85 |        42.5 W |             9.99 W |            1.56 W | 338 to 1578 MHz |
| image/histogram:14   |     4095 |            0.887 |        40.7 W |             9.66 W |            1.51 W | 338 to 1578 MHz |
| image/histogram:1    |     4095 |            0.826 |        43.3 W |             11.3 W |             1.8 W | 338 to 1578 MHz |
| image/stretch        |     4095 |             1.39 |        56.2 W |               13 W |            2.01 W | 338 to 1578 MHz |
| image/pipeline:24    |      256 |             63.7 |        2.36 W |            0.258 L |           0.229 L |  338 to 827 MHz |
| particles/drift:1    |  8388608 |             5.57 |        28.5 W |              1.5 W |           0.337 L |  338 to 862 MHz |
| particles/drift:100  |   524288 |             6.42 |         161 W |             8.36 W |            2.73 W | 338 to 1578 MHz |
| particles/tumble:1   |  8388608 |             4.14 |        7.07 W |            0.848 L |           0.297 L | 338 to 1145 MHz |
| particles/tumble:100 |   524288 |             4.91 |        35.1 W |             4.44 W |            2.07 W | 338 to 1578 MHz |
| particles/bodies:1   |     4096 |             3.12 |        50.6 W |             1.87 W |           0.242 L |         338 MHz |
| particles/bodies:20  |     2048 |             6.25 |         126 W |             4.64 W |           0.779 L | 731 to 1578 MHz |

The three pages with all sizes also have each program on its own, device times and the clock of every program: [matrix](matrix.md), [image](image.md) and [particles](particles.md).

### How to read them

- **Whole process** is a process from its start to its end, with its input, the work once and a checksum. The compiled shader is already in the cache of macOS. Sizes at which ordinary Vela ends within about 30 ms are missing here, because the program is over before the GPU is ready. They are among the warm results.
- **One warm repetition** is the work alone in a process that is already running. Only the loop is timed.
- **Histograms** count the levels of red, green and blue, so each pixel makes three updates and there are 768 counters. `histogram` counts our test card, a generated picture with gradients, discs and some noise. `histogram:14` has random pixels of 14 different values, and `histogram:1` has a single color.
- **First start:** without a compiled shader in the cache, a process took 81 to 127 ms instead of 21 to 52. macOS compiles the shaders then. This happens once after each build, and the tables above do not include it. Hand-written Metal took 64 to 98 ms. Three workloads of each domain were measured.
- **Hand-written Metal** was compared with Vela forced onto the GPU, in warm loops at the same clock. Metal won 32, Vela 10, 30 were undecided and 9 had too few repetitions at the same clock. For Mandelbrot, Metal needed 73 to 97% of Vela's time. In six of Vela's ten wins, our Metal code waits after each step or lets many threads change the same counters, so better Metal code could win there too. Whole processes are not compared, because Metal prepares its input on the CPU there and Vela partly on the GPU.
- **Short loops wait in two ways.** Where the GPU had less than 0.4 ms of work, a repetition took about 130 or about 370 microseconds longer than that work. Often the two alternate from one repetition to the next, with hand-written Metal as with Vela, and we do not know why. The long wait came in 50% of these repetitions in Metal, 49% with Vela forced onto the GPU and 55% in its default mode. In the first comparison it was 24, 24 and 31%. So the median of a process can fall on either, and warm times below a millisecond can differ by 0.2 ms for no reason in the program.
- **The default mode does not always choose the faster side.** These warm loops stayed on the CPU although the GPU would have been faster: `transpose` at 1,024 (0.99 ms instead of 0.43 at 338 MHz), `grayscale` at 256 (0.19 ms instead of 0.15 at 338 MHz), `adjust` at 256 (0.6 ms instead of 0.15 at 338 MHz) and `over` at 256 (1.1 ms instead of 0.18 at 338 MHz). The reason in the trace is `compiling` and `cost`.
- **Small warm loops against all cores:** the Rust programs for matrices and images start their threads anew in each repetition, without a pool. That costs them most in the shortest loops. Vela won `multiply` at 65,536, `scaleAdd` at 65,536 and `transpose` at 256 against all cores and never used the GPU there.

## What changed since the first comparison

**Do not compare the numbers on the two pages with each other.** Vela has changed, and so has the way of measuring, so a difference between two numbers can come from either. What counts is the comparison with Rust, Blood and Metal inside one run. The sources of all programs, their sizes and the Mac are the same.

| | First comparison, `6d93355` | This one, `1f33d6f` |
| --- | --- | --- |
| Time without work for the GPU before a program that may use it | 600 ms | 500 ms |
| CPU programs that take more than half a second | all rounds | the first 6 rounds |
| CPU loops in a warm process | all repetitions | until they have taken 0.3 seconds, at least five |
| Vela forced onto the GPU and hand-written Metal | whole processes and warm loops | warm loops |
| First starts without a compiled shader | 25 workloads | 9 workloads |
| If only a program that waits for the GPU has a low CPU clock | the whole case is left out | only that program is left out |
| The first loop of a process, old against new Vela | measured | not repeated |
| Processes | 9,809 | 8,405 |

The changes save time, except for the one about a low clock. In the first comparison three cases were lost only because such a program waited. All of these rules were [published](../../gpu/PROTOCOL.md) before this run.

In Vela, nearly every GPU loop is compiled in another way than in `6d93355`:

- **Counters that iterations share:** each group of threads counts in a table of its own first and then adds it to the array. This concerns the histograms and `stretch`.
- **`f32` numbers:** these loops have a quick version, which tests most things once at the start, as integer loops had before. A matrix product gains most from it.
- **Signed divisions by a power of two:** they became shifts, as in `adjust`.
- **First start:** up to four parts of the shaders compile at the same time.
- **Array positions:** every loop now hides from Apple's Metal compiler how it calculated a position, because that compiler got some of them wrong. In our measurements this cost the loops 0 to 9% of their device time.

Two more changes do not matter here, because none of these programs has such a loop. Loops over a picture stored as one flat array got their quick version back. An inner loop that only repeats a step like `t = t * 5 + p` now stays on the CPU if that can do 64 steps at once and is faster.

## Conditions

- One Mac: Apple M4 Pro with 10 performance and 4 efficiency cores and 64 GB, on AC power without low power mode.
- macOS 27.2.1 (26B131), Xcode 27.3 (27C47), Apple clang 21.0.0, rustc 1.98.1 (48a229cea) and blood 0.0.24 (store vintage #e480e909).
- Vela at revision `1f33d6feb32479106c0b5b5d0e22c45722970874`, without local changes, on 2 January 2027.
- **System load:** the service `fseventsd` used 1.0 to 1.0 cores. That hurts Rust on all cores most, because it has one core less, so it may do better on an idle Mac. WindowServer used up to 0.2 cores. The load average was 2.4 to 5.5. [conditions.txt](conditions.txt) has each part of the run.
- 9 rounds for each size, 6 for the largest ones and 5 cold starts. Every round ran each program once, in alternating order, 8,405 processes in all.
- CPU programs that need more than half a second ran in the first 6 rounds only, and slow CPU loops were repeated less often in a warm process. The [protocol](../../gpu/PROTOCOL.md#save-time) has the rules. They were fixed before the run. In the samples of the first comparison they would not have changed a verdict of the default mode.
- All programs of a size had to print the same checksum, and every run that counts as a GPU run has the trace line of a completed command buffer.

### The clock of the CPU

An idle processor lowers its clock, so a program that starts after a pause can look slower than it is. Every program therefore started after 100 ms of work on one core. Before the 8,405 starts the median clock was 4.04 GHz, and 99% of them were above 3.98 GHz. Before a program that may use the GPU, the GPU had nothing to do for 500 ms. [clock.json](clock.json) has the test that both are enough.

These limits were fixed before the run. They apply to the medians of a case, which is one workload at one size in one kind of measurement.

| What | Limit |
| --- | --- |
| Clock before the start, between any two programs | 5% |
| Clock of a process, between two CPU programs with one thread | 5% |
| The same between a program that waits for the GPU and any other one | 15% |
| Loops of the default mode against ordinary Vela, if none was offered to the GPU | 10% |

A case beyond a limit was measured once more. If only a program that waits for the GPU is beyond the 15%, its own waiting is the reason, and only that program is missing from the case. Two of 145 cases were beyond a limit twice:

| Case | What is missing | First measurement | Repeat |
| --- | --- | --- | --- |
| particles, `bodies:20` at 1,024, warm | only metal | 3.30 GHz in metal and 4.03 GHz in blood | 3.27 GHz in metal and 4.03 GHz in rust-1 |
| particles, `bodies:20` at 2,048, warm | only metal | 3.23 GHz in metal and 4.03 GHz in rust-1 | 3.25 GHz in metal and 4.04 GHz in rust-1 |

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

`few.json` has the times of 86 bodies in 100 steps that the [limits of the guide](../../../docs/gpu.md#limits) quote. They come from [batches.vel](../../../tools/darwin/gpu/batches.vel) with the arguments `bodies 86 100 4 500`, in 12 rounds on the CPU, in the default mode and forced onto the GPU. They are in none of the tables.

`matrix.json.gz`, `image.json.gz` and `particles.json.gz` hold every sample, including the first measurement of each repeated case. These commands print the tables again:

```sh
python3 -B bench/gpu/report.py --short bench/results/v0.9-mac-gpu-2/matrix.json.gz bench/results/v0.9-mac-gpu-2/image.json.gz bench/results/v0.9-mac-gpu-2/particles.json.gz
python3 -B bench/gpu/report.py bench/results/v0.9-mac-gpu-2/image.json.gz
```

The [protocol](../../gpu/PROTOCOL.md) explains how the programs are measured and how to repeat the run.
