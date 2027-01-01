# File, search and compression benchmarks

These programs compare Vela with Rust, Blood and common tools on macOS. Every row runs the same work in each implementation, and every answer is checked.

Run commands from the repository root with Python 3.12. They need Rust with the crates in `rivals/Cargo.lock` already downloaded, since builds are offline. A rival whose tool is missing may be left out of the row.

```sh
python3.12 -B bench/io/harness.py --check --scale small     # answers only, no clocks
python3.12 -B bench/io/harness.py baseline --repeat 2 --json .build/io.json
python3.12 -B bench/io/harness.py --audit .build/io.json    # recompute every verdict
python3.12 -B bench/io/harness.py search --paired ../old    # two Vela builds
python3.12 -B bench/io/fuzz.py                              # about a minute, plus builds
python3.12 -B bench/io/hotspots.py bench/homepage/cli.vel sum FILE
```

Everything they write goes under `.build`.

## What a row measures

- CPU time is what the kernel charges to the process and to every child it waited for, startup included. A program that leaves a child running fails, because that child's time would be missing.
- Wall time runs from the spawn to the exit.
- Each round runs every implementation once. Over a full set of rounds, each one takes each position, and follows each other one, equally often.
- The harness holds `/tmp/vela-benchmark.lock` for about 8 seconds at a time. A round never spans two holds, and every case uses at least two. Never wrap the harness in another program that holds this lock.
- Exact outputs and checks marked `stdout_only` are verified after the lock is released. Other checks run inside the hold.

## Verdicts

The rule is the one in `bench/run.py`. A win needs a median CPU time at least 3% lower and a paired sign test that passes after dividing 0.05 by the number of comparisons in the run. A loss is the reverse. A gap under 3% is a tie and the rest is inconclusive. With `--repeat`, every pass must agree, otherwise the row is unrepeated. Publish wins only from runs with `--repeat 2` or more, and publish the other rows with them.

A row is marked noisy when its samples spread widely, when a program spent much of its time on efficiency cores or when the load average exceeded the number of cores. The mark never changes or hides a verdict. Measure a noisy row again before quoting it.

## Native programs and everything else

A rival is native if the work runs in code written in its own language. This includes ordinary packages, so Rust with `memchr`, `regex`, `memmap2`, `rayon` or `zlib-rs` is native Rust. Leaving the strongest crate out of the native rivals would make a win mean less.

A program that calls a library in another language is a library adapter. Examples are libdeflate, Apple's zlib and libc's `memmem`. ripgrep, BSD grep, gzip and libdeflate-gzip are tools. They do more than the row asks, such as choosing an encoding or reading ignore files. Reports label both as "tool or library", and `--strict` leaves them out.

Vela's own side is Vela code plus hand-written ARM64 kernels for some functions of its runtime modules. Each kernel has a Vela body that gives the same answer, and that body is what runs on Linux. These Mac results say nothing about Linux.

## What the numbers cannot show

- Files come from the page cache unless a case says otherwise. Results do not describe cold disks or network volumes.
- Small cases mostly measure process startup, which costs about the same in every language here.
- Compression levels have no common meaning. Compare time and output size together, never by level alone.
- Instruction counts from `--check` stay steady on a busy machine, which makes them good for choosing work. They omit child processes and are not times.
- Shares from `hotspots.py` are samples of a loop in one process. They show where to look and support no claim.
- One machine and its compiler versions are behind every number. The JSON records both, with hashes of each program and input.

## Adding an area

Create `cases/AREA.py` with `build(ctx)`, which compiles the programs, and `cases(ctx)`, which returns `Case` objects. The comments in `harness.py` describe both. Take inputs from `corpus.get(ctx, name)`, which generates them and compares them with pinned hashes. List output files in `fresh`, so that one from an earlier run cannot pass a check. Give the strongest rival you can find, and name it in `native` if it meets the definition above.

## Fuzzing

`fuzz.py` has two parts. The first calls every function that a file in `tools/darwin/native` hooks, with lengths, offsets, tables and read-only views that do not fit. It compares a build with kernels to one without. Output, trap message and exit status must match. Functions whose answer only the kernel can know are tested for crashes alone. The report says how many calls each kernel answered itself. A kernel that answers none counts as uncovered, unless `TESTED_BY` in `hostile.py` names a guard-page test that reaches it. Random arguments rarely form the tables that compression and regex kernels need, so those tests stay necessary.

The second part compares the modules with Python's own answers. To add a module, write a `Driver` in `fuzz_drivers.py` and list the functions it needs. It starts once they exist. Each run prints its seed, and each failure prints the command that repeats it.
