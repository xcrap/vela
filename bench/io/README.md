# File, search and compression benchmarks

These programs compare Vela with Rust, Blood and common tools on macOS. Every row runs the same work in each implementation, and every answer is checked.

## Automatic checks and measurements

The [Standalone Vela workflow](../../.github/workflows/self-hosted.yml) checks the full inputs on Apple Silicon when I/O code, tests or the workflow change on `main`, and on manual runs. Its **Full I/O answers on Apple Silicon** job runs `./tools/measure-io.sh --check`. The job checks each implementation and shows the number of cases that passed. It publishes no timings. For short messages it decodes each stream with Python zlib, checks each message boundary and rejects a larger output for any of the nine combinations of level and size. The input hash must match both archived passes.

The same runner measures the current Vela build alongside the last main revision before these changes (`82e4deab`). A pinned baseline keeps the comparison useful when a later push changes only the test setup. The runner gives up its priority boost and requests normal scheduling. If a child still inherits the service’s utility priority, the runner starts a temporary interactive job and removes it on exit. Both the harness and a sampled child must pass the same priority checks before timing can start. It runs two passes of the batch, streaming and compression areas, with at least 24 rounds per case, and audits the raw samples. If the previous stream program predates `countChunks`, its `fs.lines` mode is the baseline for that comparison. These diagnostics stay on the VM. They cannot establish a performance result on a physical Mac.

On a quiet physical Apple Silicon Mac with Homebrew and the Apple command line tools, run `./tools/measure-io.sh` in the foreground from a clean checkout. It keeps the machine awake, checks the hardware counters, measures all sections twice and audits the report in `.build/io-reports/<commit>/`. Run the same command after an interruption to continue. It leaves the published results alone.

Both modes prepare the pinned HTTP package, Blood 0.0.24 compiler, source tree and tools, and fetch missing Rust crates from all nine lockfiles. They use Homebrew to install any missing Python 3.12, Rust, LLD, ripgrep and libdeflate. They keep inputs under `.build/io-compare/pinned/`, separate from earlier experiments.

## Individual commands

Run these from the repository root with Python 3.12 and the rivals already installed. Cargo builds are offline. Individual areas in `harness.py` may omit an unavailable tool. The complete comparison requires all its rivals.

```sh
python3.12 -B bench/io/harness.py --check --scale small     # answers only, no clocks
python3.12 -B bench/io/harness.py baseline --repeat 2 --json .build/io.json
python3.12 -B bench/io/harness.py --audit .build/io.json    # recompute every verdict
python3.12 -B bench/io/harness.py search --paired ../old    # two Vela builds
python3.12 -B bench/io/compare.py run --out .build/io-manual  # every area, twice, with a report
python3.12 -B bench/io/fuzz.py                              # about a minute, plus builds
python3.12 -B bench/io/hotspots.py bench/homepage/cli.vel sum FILE
```

These commands keep their output under `.build`.

The harness rewrites its report after every case, so a run that stops early leaves a readable file. Only the last step marks it `complete`, and `--audit` rejects a report without that mark. A finished report that was already there moves to `NAME.previous`. `fuzz.py` does the same with `.build/io-fuzz/report.json`.

## The complete comparison

Without `--out`, `compare.py run` writes to the published directory `bench/results/v0.9-mac-io`. Always give `run`, `report` and `audit` the same output directory. It needs a checkout without changes and a quiet machine, and about two hours. Start it with `caffeinate -i` so that the Mac stays awake, and not with `&` from zsh, which lowers its priority. Everything is built first, so that no compiler runs while a clock does. Two complete passes follow, the second one backwards. You can stop it at any time. The same command continues with the next case and refuses to continue if the commit, a tool version or the list of cases has changed.

A row whose two passes disagree is called undecided and stays that way. Do not repeat a pass until it agrees.

The files in `raw` hold every sample, the load average of each round, hashes of programs and inputs, and toolchain versions. They hold no verdicts. Write what a reader has to know into `notes.json` beside `raw`, with the lists `findings` and `conditions`, and run `compare.py report`. `compare.py report` works those out and writes the summary, and `compare.py audit` checks that the summary follows from the raw files. A section that lacks one of its rivals stops the run, because the report would hide that rival.

`compare.py dry` does the same with small inputs and two rounds under `.build`. Use it to test a change. Its numbers mean nothing. `compare.py check` only verifies the answers and shows how long a round of each case would hold the lock.

## What a row measures

- CPU time is what the kernel charges to the process and to every child it waited for, startup included. A program that leaves a child running fails, because that child's time would be missing.
- Wall time runs from the spawn to the exit.
- On macOS the raw files also hold instructions, cycles and time on efficiency cores. These cover the program itself without its child processes. Vela's parallel programs work in child processes, so these three numbers miss most of their work. Use CPU time to compare them.
- A core that was idle for a moment starts at a low clock speed, which can double the time of a short program. The harness does not sleep between the programs of a round, and where it checks an answer there, it does so after every program. Cycles divided by CPU time gives the clock speed of a run, if you want to check this.
- Each round runs every implementation once. Over a full set of rounds, each one takes each position, and follows each other one, equally often.
- The harness holds `/tmp/vela-benchmark.lock` for less than 8 seconds at a time. It plans for 7 seconds. A hold always includes at least one round, and on a busy machine that round alone can take longer, so the report counts the holds over 8 seconds. A round never spans two holds, and every case uses at least two. Never wrap the harness in another program that holds this lock.
- Programs inherit the priority of the harness. zsh starts a command with `&` at nice 5, and `taskpolicy` can lower the QoS class or the disk policy. The harness reads all of these and refuses to time anything unless they are normal. It records them in every report. Start a run in the foreground or from bash, or run `setopt nobgnice` first.
- Exact outputs and checks marked `stdout_only` are verified after the lock is released. Other checks run inside the hold.

## Verdicts

The rule is the one in `bench/run.py`. A win needs a median CPU time at least 3% lower and a paired sign test that passes after dividing 0.05 by the number of comparisons in the run. A loss is the reverse. A gap under 3% is a tie and the rest is inconclusive. With `--repeat`, every pass must agree, otherwise the row is unrepeated. Publish wins only from runs with `--repeat 2` or more, and publish the other rows with them.

A row is marked noisy when its samples spread widely, when a program spent much of its time on efficiency cores or when the load average exceeded the number of cores. The mark never changes or hides a verdict. Measure a noisy row again before quoting it.

## Native programs and everything else

A rival is native if the work runs in code written in its own language. This includes ordinary packages, so Rust with `memchr`, `regex`, `memmap2`, `rayon` or `zlib-rs` is native Rust. Leaving the strongest crate out of the native rivals would make a win mean less.

A program that calls a library in another language is a library adapter. Examples are libdeflate, Apple's zlib and libc's `memmem`. ripgrep, BSD grep, gzip and libdeflate-gzip are tools. They do more than the row asks, such as choosing an encoding or reading ignore files. Reports label both as "tool or library", and `--strict` leaves them out.

Vela's own side is Vela code plus hand-written ARM64 kernels for some functions of its runtime modules. Each kernel has a Vela body that gives the same answer, and that body is what runs on Linux. These Mac results say nothing about Linux.

## How the programs are matched

Rust and Blood are built at their highest optimization level for this CPU, and Rust with fat LTO. No program brings its own allocator. Every build runs in one fixed environment without `SDKROOT`, `RUSTFLAGS` or `VELA_` variables. Sizes and flags are the best ones for each program, where we measured a difference. The batch comparisons pass 0 for Vela’s adaptive default. The fixed worker counts below let you compare it to earlier runs. The numbers below come from short paired runs on an M4 Pro in January 2027, mostly with a load average above 40. They were good enough to choose settings and should not be quoted as results.

| Regex program | Reads | Why |
| --- | --- | --- |
| Rust | 256 KiB, searched in pieces of 32 KiB | On the anchored pattern it took 46 ms with one search per read, 72 ms with 1 MiB reads and 24 ms with pieces. The other six patterns did not change measurably. |
| Blood's `bgrep` | 256 KiB | This is its own size. 1 MiB was within 3% on all three patterns we tried. |
| Vela | 1 MiB | It took 7 to 8% less than with 256 KiB on two of three patterns. |

Earlier versions of these programs favored Vela. This is what changed, with the CPU time that the rival saved:

- **Regex lines:** Rust searches small pieces, as above. That saves 47% on the anchored pattern.
- **NUL bytes:** `bgrep` and ripgrep looked for binary files in every block, which the Vela and Rust programs do not. They now run with `-a`, which saves up to 8%.
- **Homepage regex:** Rust mapped the file and now reads blocks, which saves 10%.
- **Homepage tree search:** These rows now have the faster of our two Rust programs, which saves 8 to 15%.
- **Workers:** rayon and Blood used all 14 cores by default, and Vela the 10 performance cores. On many small files and a fairly quiet Mac, 14 workers took each of them about a quarter to a third more CPU time and 13 to 17% more wall time than 10, so we keep one worker per performance core in all three languages (`vela per core`). Lists with many small files also run with six in all three languages and with four in Rust and Blood, the fastest setting for tiny files in the [M4 Pro results](../results/v0.9-mac-io/README.md). The rows named "scale" show 1, 4, 6 and 10 workers. In the tree search, Rust's program with several workers gets six, which beat 10 and 14 on both clocks.
- **Counting:** A case is won only if Vela beats every form of every native rival. If a case has several numbers of workers, Vela counts only with its default. Its forms with one worker, six workers or one per performance core stand beside it in the tables and win no case. In each "scale" row all three programs have the same number of workers, so these rows count as they are.
- **Copies with workers:** Rust and Blood held every file in memory until the end. Now they also run with 64 files at a time. On many small files and a fairly quiet Mac, Rust then needed about 16% less CPU time and 10% more wall time. With a load average above 100 it was more than 40% less CPU time, but three times the wall time. Neither form is best at both, so both are rivals.
- **Ignore files:** `bgrep` looked for `.gitignore` files, which the other programs do not. With `-uu` it lists a folder with 6 to 10% less, which is close to the noise. Searching did not change measurably.
- **Numbers as text:** Rust uses the `itoa` crate, which saves 7% when it writes short lines.
- **Streams from memory:** Rust's gzip decoder gets its pieces without a copy, which saves 2%.
- **Byte sums over a map:** Blood no longer checks each addition for overflow, as Vela and Rust do not either. We did not measure the difference.
- **Short messages:** Apple's zlib prepared a window of 32 KiB for messages of 200 bytes. With 512 bytes it takes about 10% less. For longer messages and for zlib-rs a smaller window did not help.
- **Interpreters:** `bawk2` and `bjq` run a program written in their own language, so they count as tools. The stream section has a Blood program that only sums a column.
- **Builds:** The two Rust programs built by `rustc` had no LTO. Adding it changed nothing measurable. The compression rival had no lock file, and the gzip rival used an older zlib-rs.

These differences favor a rival or work both ways, and we left them alone:

- Vela checks that the lines it prints are valid UTF-8. The regex programs of the rivals do not.
- In "print short lines" Blood collects its output, while Vela and Rust make one system call per line.
- Rust's hand-written copy loops use a 1 MiB buffer and Vela's `fs.copy` 128 KiB. Other sizes for Rust are not measured yet.
- The homepage regex row times an older Vela program that only accepts two expressions joined by `.*`. The rivals in that row accept any pattern. The regex section times Vela's general module on the same pattern, so quote that one.

## What the numbers cannot show

- Files come from the page cache unless a case says otherwise. Results do not describe cold disks or network volumes.
- Small cases mostly measure process startup, which costs about the same in every language here.
- Compression levels have no common meaning. Compare time and output size together, never by level alone.
- Instruction counts from `--check` stay steady on a busy machine, which makes them good for choosing work. They omit child processes and are not times.
- Shares from `hotspots.py` are samples of a loop in one process. They show where to look and support no claim.
- One machine and its compiler versions are behind every number. The JSON records both, with hashes of each program and input.

## Adding an area

Create `cases/AREA.py` with `build(ctx)`, which compiles the programs, and `cases(ctx)`, which returns `Case` objects. The comments in `harness.py` describe both. Take inputs from `corpus.get(ctx, name)`, which generates them and compares them with pinned hashes. Write any input that later runs reuse with `harness.store`, so that a stopped run cannot leave half of one behind. List output files in `fresh`, so that one from an earlier run cannot pass a check. Give the strongest rival you can find, and name it in `native` if it meets the definition above.

## Fuzzing

`fuzz.py` has two parts. The first calls every function that a file in `tools/darwin/native` hooks, with lengths, offsets, tables and read-only views that do not fit. It compares a build with kernels to one without. Output, trap message and exit status must match. Some functions are tested only for crashes and for calls that never end. Either only the kernel can know the answer, or the guide leaves it unspecified, as for a decoder state that a program has changed. The `BY_DESIGN` table gives each reason. The report says how many calls each kernel answered itself, and a kernel that answers none counts as uncovered.

Compression and regex kernels read tables that random values never form. `recorded.py` runs these modules on long, regular input in a copy that prints what each hooked function receives. It replays those calls as they were and with a few entries changed, mostly to values just past the end of a table. A new kernel that needs tables needs a workload there. Every program starts with a folder open as file 8 and a regular file as 9, for functions that take an open file.

Four tables in `hostile.py` name what a comparison leaves out, and every entry weakens the test for that kernel:

- `SCRATCH`: parts of a workspace where the owner documents that a kernel may leave anything.
- `ENDS`: output behind the position that the call reports.
- `FINISH`: kernels that may stop anywhere. Vela code finishes the work before the result is judged.
- `COPIES`: tables that a kernel has its own copy of. If a program forges the table in its workspace, the kernel and the body can answer differently. Most calls get the table back and are compared in full. Differences in the others appear as `OWN TABLE` in the report. They are not failures, but they are real differences from the body.

A call that uses up its processor time in the kernel but not in the Vela body is a failure. Calls that do so in both are listed with their arguments. Owners should keep their guard-page tests, since this fuzzer cannot see a read just past a buffer.

The second part compares the modules with Python's own answers. To add a module, write a `Driver` in `fuzz_drivers.py` and list the functions it needs. It starts once they exist. Each run prints its seed, and each failure prints the command that repeats it.
