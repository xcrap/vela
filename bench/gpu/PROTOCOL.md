# Worker protocol

Every implementation of a workload is a program that the [runner](run.py) starts and reads in the same way. The runner never trusts a time without a matching checksum, and never counts a GPU time without evidence of the dispatch.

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

- `"large": [4096]` lists sizes at which the work takes seconds on a CPU. They are measured only as complete processes, to answer whether the device can outweigh its start-up.
- `"cpu_reference": {"rust": "NAME", "vela": "NAME"}` also runs the workload `NAME` of those programs, which must give the same checksum. Use it when a CPU program can do the same work in a better order than the plain loops. Otherwise the comparison would credit the GPU with a gain that the CPU can have too. The tables call it `rust-1 best`.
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

Every kernel function in the Metal program has a name that starts with `bench_`, and the shader source is plain ASCII. For a cold start the runner copies the executable, replaces that prefix (`vela_k` in Vela programs) with random letters of the same length and signs the copy again. macOS keys its shader cache by the generated code, so the copy compiles from nothing while the caches of all other programs stay as they are.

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

`--check` compares checksums and times nothing. The second command measures one workload. The runner takes the lock on `/tmp/vela-benchmark.lock` itself and passes it on after about 20 seconds, so do not wrap it in another lock.

The full comparison is split into parts of about 90 seconds under the lock that can run at different times. Planning runs every program once without the lock and estimates from CPU and device time, so it also compares every checksum. A size that takes longer is spread over several parts by rounds. All parts use the same binaries.

```sh
python3 -B bench/gpu/run.py --binaries .build/gpu --plan .build/gpu-plan.json
python3 -B bench/gpu/run.py --binaries .build/gpu --parts .build/gpu-plan.json --json .build/gpu-parts
python3 -B bench/gpu/report.py .build/gpu-parts/*.json
```

A part that already has a report is skipped, so the second command continues after an interruption. `--part 7` measures only that part.

The load average is recorded before every process. The tables list each size that was measured while it was above the number of cores. `--repeat-above LOAD` measures the parts again in which it was higher than `LOAD` and keeps the old samples in a `.disturbed-1` file, which the tables do not read.

Every round runs each program once. Every second round reverses the order of the one before. A win or loss needs an exact sign test over the rounds with p <= 0.05 and medians that differ by at least 3%. Everything else is inconclusive.

## Compare two revisions

[compare.py](compare.py) shows whether a change made the generated kernels faster. It builds the same Vela worker with two revisions of the compiler, planner and bridge and alternates them. `.` is the current checkout with its local changes.

```sh
python3 -B bench/gpu/compare.py hub/main . matrix/product 512
```

It prints device time and elapsed time of the warm repetitions with a verdict by the same rule. Compare a revision with itself to see the noise. Runs may overlap, because each one builds its programs into a folder of its own. The first run of a revision also builds its compiler in `.build/gpu-revisions`. These checkouts are kept and can be deleted with `git worktree remove` while no comparison runs.
