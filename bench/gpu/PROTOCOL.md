# Worker protocol

Every implementation of a workload is a program that the [runner](run.py) starts and reads in the same way. The runner never trusts a time without a matching checksum, and never counts a GPU time without evidence of the dispatch. The [results](../results/v0.9-mac-gpu-2/README.md) show what it measured on an M4 Pro.

## Files

Each domain folder (`matrix`, `image`, `particles`) holds one program per language. A program handles all workloads of its domain by name.

| File | Build |
| --- | --- |
| `DOMAIN/vela/main.vel` | `./vela build`, once plain and once with `--with-gpu` |
| `DOMAIN/rust/main.rs` | `rustc -C opt-level=3 -C target-cpu=native`, standard library only |
| `DOMAIN/blood/main.blood`, `DOMAIN/blood/package.blood` | `blood build DOMAIN.main --release --opt 3`, so the namespace and the package name are the domain |
| `DOMAIN/metal/main.m` | `clang -O3 -fobjc-arc` with Metal and Foundation, shader source embedded |

`DOMAIN/workloads.json` lists what to measure. `reps` is the number of repetitions in one warm process.

```json
{"blur": {"about": "3 by 3 box blur of packed pixels", "sizes": [1024, 65536, 1048576], "reps": 20}}
```

Optional keys:

- `"small": [256]` lists sizes at which the whole program ends on the CPU before Metal has started. They are measured only warm. The lists use this for sizes at which the ordinary Vela build needs less than about 30 ms.
- `"large": [4096]` lists sizes at which the work takes seconds on a CPU. They are measured only as complete processes, to answer whether the device can outweigh its start-up.
- `"cpu_reference": {"rust": "NAME", "vela": "NAME"}` also runs the workload `NAME` of those programs, which must give the same checksum. Use it when a CPU program can do the same work faster in another way than with the plain loops. Otherwise the comparison would credit the GPU with a gain that the CPU can have too. The tables show both and call the second one `rust-1 alt`, since it can also be the slower one, as for the counters of an image in one color. Any text about the results compares with the faster of the two.
- `"metal_modes": ["batch"]` adds a second Metal run that passes the mode as a fourth argument, for a different way to submit the same work, such as all steps in one command buffer.
- `"omit": {"2048": {"rust": "reason"}}` leaves a program out at one size. The tables say `not run` and print the reason. Use it only for a plain loop whose better order is measured at that size.

## Arguments

`WORKLOAD SIZE REPS`. Rust takes a fourth argument, the number of threads. Bad arguments exit with a nonzero status.

Inputs depend only on the workload and `SIZE` and are identical in every language. Generate them outside the timed part. Each repetition performs the complete operation from the same inputs. Restore anything updated in place before `begin`.

## Output

Standard output holds these lines and nothing else.

```text
begin
sample 1834625
begin
sample 1790041
checksum 8026467504136239071
```

`begin` comes immediately before the clock starts and `sample` gives the elapsed monotonic wall time in nanoseconds. The runner sends both output streams to one pipe, so the trace lines between `begin` and `sample` belong to that repetition. Programs that print traces must write or flush each line at once. Use `setvbuf(stdout, NULL, _IOLBF, 0)` in C.

## Checksum

Start with `h = 14695981039346656037`. For every output element in index order compute `h = (h ^ w) * 1099511628211`, wrapping modulo 2^64. `w` is the value of a `u8` or `u32`, or the 32 raw bits of an `f32`, zero extended. With several output arrays continue the same `h` in a fixed order that is the same in every language. Compute it once, after the last repetition and outside the timed part.

Rust and Blood must keep the output of every repetition alive, for example with `std::hint::black_box`, so that no repetition can be removed.

Hand-written Metal must round like the CPU. Compile with `MTLMathModeSafe` and put `#pragma METAL fp contract(off)` at the top of the shader source. Safe math alone still fuses `x * y + z` into one rounding. The runner passes `-ffp-contract=off` to Clang, because the C code around the kernel has the same problem.

## Evidence of device execution

The Metal program prints one line per command buffer, after it has completed, on standard error. Vela prints the equivalent line with the prefix `vela-gpu:` when `VELA_GPU_TRACE=1` is set.

```text
metal: dispatch kernel=blur place=blur n=1048576 gpu_ns=210000 wall_ns=480000 zero_copy=2 copied_bytes=0
```

`gpu_ns` is `GPUEndTime - GPUStartTime` of the command buffer. When Vela runs the loops of several steps in one command buffer, it prints one `batch` line with `steps=` and `dispatches=` in place of `kernel=` and `n=`. The runner rejects a device sample if a loop or a batch in it fell back.

## Equal starts

Two mistakes once spoiled a whole night of measurements here. **Only the device programs started after a pause, so the clock of the CPU had fallen for them alone and their CPU code looked about 2.5 times slower than the same code in the ordinary build. All programs also shared the one shader cache of macOS, which thousands of test shaders had filled to 3.5 GB, so that starting Metal took 115 ms instead of 10 to 15.** The runner now prevents both and checks the result.

- **The same start for every program.** The runner leaves the GPU alone for 0.6 seconds, so that it returns to its lowest clock. In the last 100 ms of them it works on one core, which lifts the clock of the CPU again, and then it starts the program. `--rest-device-only` leaves out the wait, but not the work, for programs that never use the GPU. `--rest 500` shortens the time, if the next step shows that this is enough.
- **A shader cache for each program.** The two device programs of a domain lie in a folder like that of an app, `vela-gpu.app/Contents/MacOS/vela-gpu`, with an `Info.plist` that names an identifier made from their path. macOS then keeps their compiled shaders in a cache folder with that name. The report gives its size. For a cold start the runner deletes the folder `com.apple.metal` in it. It leaves `com.apple.metalfe`, the prepared standard library of Metal, because a shader that includes it would need another 600 ms that no user pays twice. The runner deletes nothing outside folders with such an identifier. The caches of a temporary build go with it, and those of a `--binaries` folder stay.
- **The clock of every process.** After a program has ended, the runner reads its cycles and its CPU time from the kernel with [counters.py](../counters.py). The tables show the median clock of each program in GHz.

### Is the work long enough?

```sh
python3 -B bench/gpu/run.py --clock --binaries .build/gpu --json .build/gpu-clock.json
```

Run this first on a quiet Mac, always before a comparison with `--rest-device-only`. It starts the same short CPU program in turn with and without the wait, nine times each. The work is enough if the median clocks of both differ by at most 5%, before the start and in the program. It tries 50, 100 and 200 ms in this order and ends at the first length that is enough. On a quiet M4 Pro, 50 ms left the clock at 3.0 GHz after the wait and 100 ms brought it to the same 4.0 GHz as without one. So 100 ms is the default. Pass another length to the comparison with `--work-before`. If none is enough, it exits with 1. Then measure without `--rest-device-only`. The same step lifts the clock of the GPU with a long run, leaves it alone for 500, 600 or 1,500 ms and reads the clock of the next short loop, six times each. It names the first time after which that clock is never higher than after 1,500 ms. A busy Mac keeps the clock up, so there this step proves nothing.

### Limits

A case is one workload at one size in one kind of measurement. The limits apply to the medians of its programs.

| What | Limit |
| --- | --- |
| Clock before the start, between any two programs | 5% |
| Clock of a process, between two CPU programs with one thread, over all of its CPU time | 5% |
| The same between a device program and any other one, on fast cores only, since the clock falls while it waits for the GPU | 15% |
| Loops of the default mode against the ordinary build, in processes that never offered a loop to the GPU, if a loop takes at least 0.1 ms | 10% |

A case beyond a limit is measured once more with all of its rounds. If it is beyond a limit again, it is not usable. There is one exception. Some programs wait for the GPU so often that their own clock always falls, for example hand-written Metal that waits after each of 20 steps. If only such a program is beyond the 15%, only that program is left out, and the others are compared as usual. A CPU program is never left out alone, because without it the GPU could look better than it is. The first comparison did not have this exception and dropped the whole case. The report lists it with both reasons and leaves it out of the other tables. It also lists the cases whose repeat was fine. The samples of both measurements are kept. A case within the limits cannot be repeated this way, so nobody can replace a result only because they do not like it.

Programs with a thread on every core are shown but not judged, because their clock is lower by design. Where the shader of the default mode was not ready and the CPU ran the loop, a longer first loop has a real reason. The report has a table of its own for these sizes, and [first_loop.py](#the-first-loop-without-vela_gpu) compares two revisions.

## Clock in Vela

`linuxsys.osTime` also works in a standalone Mac build. It fills 16 bytes with seconds and nanoseconds, both little endian.

```vela
import linuxsys

fn nanos() -> u64 {
    clock = heap(16)
    if linuxsys.osTime(mut clock) != 0 { fail("clock unavailable") }
    seconds = 0
    rest = 0
    for i in 0..8 {
        seconds = seconds | (u64(clock[i]) << (i * 8))
        rest = rest | (u64(clock[i + 8]) << (i * 8))
    }
    return seconds * 1000000000 + rest
}
```

Use `CLOCK_UPTIME_RAW` or `mach_absolute_time` in Objective-C and `std::time::Instant` in Rust.

## Measure

```sh
python3 -B bench/gpu/run.py --check
python3 -B bench/gpu/run.py --domain matrix --workload product --json .build/product.json
```

`--check` compares checksums and times nothing. Only its device programs take the lock, one at a time, because they would disturb the measurements of others. The second command measures one workload. The runner takes the lock on `/tmp/vela-benchmark.lock` itself and passes it on after about 20 seconds, so do not wrap it in another lock. A program that runs longer than 60 seconds under the lock is killed and its size rejected. `--until 07:00` starts nothing after that time, here and in the two tools for first runs below.

The full comparison is split into parts of about 90 seconds under the lock that can run at different times. Planning runs every program once in the same way as `--check` and estimates from CPU and device time, so it also compares every checksum. A size that takes longer is spread over several parts by rounds. All parts use the same binaries.

```sh
python3 -B bench/gpu/run.py --binaries .build/gpu --plan .build/gpu-plan.json
python3 -B bench/gpu/run.py --binaries .build/gpu --parts .build/gpu-plan.json --json .build/gpu-parts
python3 -B bench/gpu/run.py --binaries .build/gpu --parts .build/gpu-plan.json --json .build/gpu-parts --again
python3 -B bench/gpu/report.py .build/gpu-parts/*.json
```

`report.py --short` prints only the outcome at the largest sizes and the wins and losses over all of them. Pass it one file per domain. Published samples are lists of such parts in one compressed file, and `report.py` reads them like the parts.

A part that already has a report is skipped, so the second command continues after an interruption. `--part 7` measures only that part. The third command, with `--again`, repeats the cases beyond a [limit](#limits) after the last part. Run a second time, it only reports. Without parts, the runner does this at the end by itself.

### Save time

Most of a comparison is waiting and the work before each start. These options shorten it. The plan records them and decides every detail before anything is measured.

- **`--spare`** lets slow CPU programs do less. A warm process repeats a loop until the repetitions after the first one have taken 0.3 seconds, with at least five repetitions. A CPU program that needs more than half a second runs in the first six rounds only, which is enough for a win or a loss if all six agree. In the samples of the first comparison, neither rule would have changed a verdict of the default mode. Programs that may use the GPU always do all repetitions and rounds.
- **`--no-forced-process`** leaves Vela forced onto the GPU and hand-written Metal out of the whole processes. They are compared warm. As whole processes they say little about each other, since Metal prepares its input on the CPU and Vela partly on the GPU.
- **`--cold-workload NAME`** measures cold starts only for the named workloads. What a start without compiled shaders costs depends mostly on the program, which is the same for a whole domain.

The load average is recorded before every process. It says nothing about the clock. A busy machine keeps that up, and a quiet one lets it fall. The tables list each size that was measured while it was above the number of cores. `--repeat-above LOAD` measures the parts again in which it was higher than `LOAD` and keeps the old samples in a `.disturbed-1` file, which the tables do not read.

Every round runs each program once. Every second round reverses the order of the one before. A win or loss needs an exact sign test over the rounds with p <= 0.05 and medians that differ by at least 3%. Everything else is inconclusive.

## The clock of the GPU

macOS changes the clock of the GPU with its load. On an M4 Pro it runs between 338 and 1578 MHz, and a kernel that only computes took 2.22 ms at the lowest clock and 0.48 ms at the highest. What decides the clock is how long the device stays busy without a gap:

- After 0.4 seconds without work it is back at the lowest state.
- Dispatches of 2 ms stayed there even when 60 of them followed each other. Dispatches that need 20 ms at the lowest clock ran at a medium one from the second on, and one of 100 ms reached the highest before it ended.
- The state belongs to the device. Work of any other program raises it too.

A program that runs one loop after an idle time therefore usually meets the lowest clock. That is the normal case for a user and not a disturbance. Cold and complete processes are measured this way, without any warm-up of the GPU. Before every program, warm ones included, the runner leaves the GPU alone for at least half a second, so that the clock follows from the program's own work and not from the program before it.

A short warm-up of the GPU does not help, because it does not raise the clock. Equal programs do not end at the same clock either. In 24 processes of one blur program 7 reached 1578 MHz, 11 stayed near 1056 MHz and 6 below that. A faster kernel can also stay at a lower clock because it is shorter. So the runner records the clock of every repetition next to its device time, as `mhz`, with `steady` if it did not change meanwhile. It reads the clock when the line that ends a repetition arrives.

- The tables print the clock beside each device time. `~` marks a time if more than a quarter of the repetitions ran at a clock over 15% from the middle one. A median across clocks is not a result, so the table of device times lists each clock on its own.
- Warm times of two device programs, and the two sides of `compare.py`, are compared only between steady repetitions at the same clock. With fewer than six rounds that have such repetitions there is no verdict, `?`.
- Comparisons with a CPU program use all warm repetitions, since a user meets them all.

The readings come from IOReport, which needs no special rights but is not a documented interface. If it is missing, [clock.py](clock.py) looks for two separate groups of device times instead, and two programs get a verdict only if both were in the slow group equally often.

## First runs in pieces

The first run of a loop in a process starts in small pieces if the planner could not bound its length. [first_run.py](first_run.py) measures what that costs and belongs to the full comparison.

```sh
python3 -B bench/gpu/first_run.py --json .build/first.json
```

It builds one Vela program with an uneven `while` loop and makes a copy in which only the flag `VELA_GPU_BOUNDED` of that loop is set, so that the copy sends it whole. Both alternate in fresh processes that [start in the same way](#equal-starts). Two shapes of the loop each take about 20, 80, 150 and 300 ms. A case is refused if the trace does not show pieces on one side and a single piece on the other. The longest inner loop of `deep` uses about 80% of what one iteration may do on the device. If a loop ever needs more, the CPU repeats it, and every tool here stops with the trace line instead of counting that time.

The output gives elapsed time, device time, the mean clock and device time times clock. Elapsed time is what a user pays, including a clock that differs because of the pieces. It comes from the trace line and leaves out opening the device. Device time times clock shows the part that is more work. The cost depends on the shape of the loop, so name the shape with every figure. Loops with many more elements are not covered, because their estimated work is above the limit at which even a bounded loop is cut.

## First runs before and after a change

[first_change.py](first_change.py) compares the first runs of two revisions. [compare.py](#compare-two-revisions) does not show them, because it looks at warm repetitions.

```sh
python3 -B bench/gpu/first_change.py hub/main . --all --json .build/change.json
```

Every process [starts in the same way](#equal-starts), runs one loop once and ends. The shader is in the cache by then. The loops are a test card, a Mandelbrot and a convolution in three sizes each and the two shapes of `first_run.py`. `--all` adds every other workload at its largest usual size. Those workers may have used the device for their inputs before.

The question is whether a first run got longer by more than 10%, so the sign test compares each round with that limit. The answer is `MORE`, `LESS` or `UNDECIDED`, always with the spread of the rounds, the number of pieces and the clock. On a busy machine 20 rounds may decide little.

## The first loop without VELA_GPU

```sh
python3 -B bench/gpu/first_loop.py 50e20b7c . --json .build/loop.json
```

In the default mode a loop can come before its shader is ready. This tool times the first loop of a process with two revisions in that mode and with the ordinary build of the new one. The three take turns in fresh processes that [start in the same way](#equal-starts). The compiled shaders are in the cache, as in every start of a program but the first. The [limits](#limits) and the one repeat are the same as in the comparison. It prints one table for that loop and one for the whole process, because a loop that prepares the input may already have waited for the shaders. The last column counts the processes whose measured loop ran on the GPU.

## Compare two revisions

[compare.py](compare.py) shows whether a change made the generated kernels faster. It builds the same Vela worker with two revisions of the compiler, planner and bridge and alternates them. `.` is the current checkout with its local changes.

```sh
python3 -B bench/gpu/compare.py hub/main . matrix/product 512
```

It prints how often each side ran at which GPU clock, the device time and elapsed time of both at every clock they shared, and a verdict by the same rule. It also names two groups of device times if there are any. `NO VERDICT` means that the sides hardly ever had the same clock. More `--rounds` or `--reps` help then. This tool and the two for first runs print the clock of the CPU for both sides and say `NOT EQUAL` if it differs by more than 5%. Compare a revision with itself to see the noise. Runs may overlap, because each one builds its programs into a folder of its own. The first run of a revision also builds its compiler in `.build/gpu-revisions`. These checkouts are kept and can be deleted with `git worktree remove` while no comparison runs.
