# Running loops on Apple GPUs

**Experimental.** `./vela build FILE --with-gpu` and `./vela run FILE --with-gpu` work on Apple Silicon. The [limits](#limits) and [open checks](#acceptance-checks) below still apply, and no performance result has been published.

`--with-gpu` offers eligible loops of a program to the GPU through Metal. There is no new syntax and no GPU library. The same source runs on the CPU without the flag and gives the same results.

## Only the flag enables it

A plain build contains no GPU code and links no GPU framework. A manifest, an import, a device or an environment variable cannot turn the flag on. A `--with-gpu` after `--` belongs to the program. The compiler itself always runs on the CPU.

The flag works with `vela build` and `vela run` on Apple Silicon and needs the Xcode Command Line Tools. Running on the device needs macOS 15 or later and a Metal device of the family Apple7 or newer, which every Mac with Apple silicon has. A virtual Mac may list no device or one without that family. All loops then run on the CPU. The flag cannot be combined with `--native`, `--package`, `--target`, `--sysroot`, `import sqlite`, `VELA_DRIVER=legacy` or `VELA_DRIVER=reference`. These combinations stop with an error before anything is built.

## A loop that fits

Each iteration of the loop in `premultiply` reads one pixel and writes one result at the same index. No iteration needs the result of another. Red is in the low byte, then green, blue and alpha.

```vela
fn channel(x: u32, alpha: u32) -> u32 {
    return ((x & u32(255)) * alpha + u32(127)) / u32(255)
}

fn premultiply(pixels: u32[], mut out: u32[]) {
    if pixels.len != out.len { fail("pixel count mismatch") }
    for i in 0..pixels.len {
        p = pixels[i]
        a = p >> 24
        r = channel(p, a)
        g = channel(p >> 8, a)
        b = channel(p >> 16, a)
        out[i] = r | (g << 8) | (b << 16) | (a << 24)
    }
}

fn main() {
    pixels = u32s(1000000)
    for i in 0..pixels.len { pixels[i] = u32(i * 4099 & 4294967295) }
    out = u32s(pixels.len)
    premultiply(pixels, mut out)
    sum = 0
    for p in out { sum = sum * 31 + u64(p) }
    print(sum)
}
```

Save it as `premultiply.vel`. This command runs it on the device and shows the evidence. `VELA_GPU=require` stops the program instead of falling back to the CPU.

```sh
VELA_GPU=require VELA_GPU_TRACE=1 ./vela run premultiply.vel --with-gpu
```

The program prints the same number with and without the flag.

```text
14767922927947306
```

The trace on standard error has one line for the loop that fills `pixels`, one for `premultiply` and a summary. The times differ between runs.

```text
vela-gpu: dispatch kernel=vela_k1 place=main n=1000000 gpu_ns=43583 wall_ns=5829083 zero_copy=1 copied_bytes=0
vela-gpu: dispatch kernel=vela_k0 place=premultiply n=1000000 gpu_ns=81750 wall_ns=2037292 zero_copy=2 copied_bytes=0
vela-gpu: summary device=Apple_M4_Pro dispatches=2 fallbacks=0 setup_ns=150404291
```

The last loop stays on the CPU, because every step needs the sum of the step before.

Larger programs are in [matrix](../examples/gpu/matrix/main.vel), [image](../examples/gpu/image/main.vel) and [particles](../examples/gpu/particles/README.md). Each one prints checksums that do not depend on the flag.

## Which loops are eligible

The planner looks at counted `for i in a..b` loops, alone or as two nested ones, and at loops over the elements of an array such as `for mut x in data`. It runs after the ordinary check has accepted the program. It uses only the meaning of the loop, never its name, file or input.

- The arrays are `u8[]`, `u32[]`, `f32[]` or `u64[]`. A loop can also read the bytes and the length of a `string`, for example to count the lines of a text. In a [group of steps](#loops-over-time-steps) only its length is available, through a local variable.
- Every iteration stores to its own elements, and no iteration reads an element that another one stores. The planner must be able to prove this from the indices. Only the shared elements described below are an exception.
- An iteration may combine a value into an integer variable from outside the loop, as in `total = total + a[i]` or `if x > best { best = x }`, if the loop names that variable nowhere else. This works for sums and differences, for `&`, `|` and `^`, and for the smallest or largest `u32`. A `u64` minimum or maximum needs values that are certain to be below 2^32, such as `w[i] >> 40`. A sum of `f32` values stays on the CPU, because its rounding depends on the order.
- Iterations may change the same element of a `u32[]`, as a histogram does with `bins[v] = bins[v] + u32(1)`, if the loop uses that array for nothing else. The index has to be the same on both sides, and all such statements for one array use either `+` and `-` or the same one of `&`, `|` and `^`. In a `u64[]` only the last three work. With these operations the order of the iterations does not matter, so the elements end up the same as on the CPU. Such a loop first saves a copy of the whole array, in case an iteration fails and the CPU has to start over. That hardly counts for the 256 elements of a histogram, but it does for an array of many millions. The loop is slowest if most iterations hit the same few dozen elements. A single one shared by all does no harm.
- An iteration may contain further loops, conditions and calls to small functions. It may not use `break` or `return` to leave the offered loop.
- An iteration creates no array or text and uses no files, callbacks or enums. It can read a number from a record.
- There is no `f64` arithmetic, which Apple GPUs do not have. Converting an integer with `f32(f64(i))` is allowed.
- The loop calculates something. A loop that only moves values stays on the CPU, and so does one with a known count below 64.

Only loops in your own modules and in the packages of your project are offered. Loops of the standard modules and the bundled HTTP package always run on the CPU.

Staying on the CPU is never an error. If no loop fits, the build prints a warning with up to three reasons and produces an ordinary program without Metal. It does the same if the tool that selects the loops fails, with the cause in the warning. That is a bug in Vela, so please report it.

This command lists the decision for every counted loop without building anything. Add `--json` for tools.

```sh
./vela explain premultiply.vel --with-gpu
```

```text
premultiply.vel:7:5  [accepted] premultiply: vela_k0, one dimension
premultiply.vel:19:5  [accepted] main: vela_k1, one dimension
premultiply.vel:23:5  [refused] main: assigns sum, which is declared outside the loop, so an iteration can depend on the one before
```

An accepted loop can still run on the CPU, for example when it is too small. Only the trace of a run shows where it ran.

## Loops over time steps

A simulation often repeats the same loops for many steps. The CPU normally waits for the device after each loop. If a step contains nothing but eligible loops, calls to functions with such loops and simple length checks, all steps are sent together and the CPU waits once, after the last one.

```vela
for step in 0..50 {
    blur(a, mut b)
    blur(b, mut a)
}
```

Reading or storing a single element, printing or creating an array between the loops brings back the wait after each of them. So does a `return` out of the step loop. `vela explain` says "waits for the device once, after the last step" for a step loop that qualifies. If a check fails in any step, all steps are repeated on the CPU.

## Results stay exact

The CPU result is the definition. The device must produce the same bits or its result is discarded.

- Integers wrap as on the CPU. Bounds, division by zero and conversions are checked on the device. When a check fails the device result is thrown away and the original loop runs on the CPU, so the program stops exactly as an ordinary build does.
- `f32` addition, multiplication, division and `sqrt` round like the CPU. Multiplication and addition are never fused into one rounding.
- Apple GPUs replace subnormal numbers with zero and do not keep the bits of a NaN. A loop that meets either one is repeated on the CPU. A simulation whose values fade towards zero can pay for both. The [particles guide](../examples/gpu/particles/README.md#speeds-that-fade-away) shows how to avoid that. Without `VELA_GPU`, such a loop is also offered less often. Each discarded result in a row doubles the number of calls that go straight to the CPU, and one success ends the pause.

Programs built with `--with-gpu` from the versions of 1 January 2027 and early 2 January 2027 can break this promise and should be built again. Apple's shader compiler gets two kinds of integer divisions wrong, and those versions did not work around it:

- A known number just below 2^32 divided by an unknown one, such as `u32(4294967295) / d[i]`, could give a wrong quotient or remainder.
- A division whose divisor is itself the result of a division, such as `a[i] / (a[i] / b[i])`, could continue with a wrong number where the program has to stop because `b[i]` is zero.

Builds without the flag were never affected.

## Controls and evidence

These variables have an effect only in programs built with the flag.

| Setting | Effect |
| --- | --- |
| `VELA_GPU` unset | Use the device when the estimated work outweighs the cost of a dispatch. While a shader is still compiling, short loops run on the CPU. |
| `VELA_GPU=off` | Always use the CPU. |
| `VELA_GPU=force` | Ignore the estimate and wait for the shader. This also runs loops that can hold up the screen, see below. |
| `VELA_GPU=require` | Like `force`, but exit with status 70 if an offered loop cannot complete on the device. |
| `VELA_GPU_TRACE=1` | Print each dispatch and fallback to standard error, then a summary. |

```text
vela-gpu: fallback kernel=vela_k0 place=premultiply reason=compiling code=0
```

The device gives each iteration of a loop its own thread, and a single thread is slower than the CPU. So a loop with fewer than about 20 iterations stays on the CPU, whatever its inner loops do. Long loops are sent in pieces to keep the screen responsive, but an iteration cannot be split, and the screen can stand still while it runs. Two limits therefore apply to the length of one iteration.

**Before the loop starts**, the program estimates how long one iteration can take, with all turns of its inner loops. It uses the longest time of each kind of operation, measured on an M4 Pro at its full clock. Most iterations end much sooner. On a slower Mac, or while the clock of the GPU is still low, they can take longer than estimated. Half a second is enough for about 9 million `f32` additions, 2 to 3 million `f32` divisions, 300,000 loads that jump through a large array or 125,000 64-bit divisions, if they follow one another. A 64-bit division by a constant power of two is only a shift. The estimate decides:

- Up to a tenth of a second, the loop may use the device.
- Up to half a second, it may do so only if it promises at least ten times the speed of the CPU. That takes at least 200 iterations. Such a loop can cause a short hitch on the screen. With more than 4,096 iterations it runs in several pieces and can cause several hitches in a row.
- Above that, it stays on the CPU, even if the device would be much faster.

In the [particle example](../examples/gpu/particles/README.md), where each body attracts each other one, a tenth of a second is reached near 74,000 bodies and half a second near 368,000. With 16,384 bodies, an iteration took about a third of the estimate.

For a loop that stays on the CPU, the trace shows `reason=cost` with `detail=few_iterations` or `detail=long_iterations`. `VELA_GPU=force` and `VELA_GPU=require` lift these limits and run the loop on the device. The screen can freeze until it ends, and macOS may stop it.

**While the loop runs**, a second limit covers what the estimate cannot judge: an inner `while`, and an inner `for` whose length is not known before the loop starts, such as `0..i` or a range that ends at a loaded value. If an iteration contains one of these, all its inner loops share a limited time, also those in called functions. It is enough for about 4.4 million turns of an empty `while`, 95,000 array accesses, half a million `f32` divisions or 40,000 64-bit divisions by a variable. These are counted with their longest times, and every access counts as one that jumps through a large array. So the real time is usually shorter.

An iteration that needs more stops the loop on the device, and the CPU runs all of it, also with `force`. The trace shows `reason=fault code=5` with `detail=an_iteration_ran_too_long`. With `require` the program ends with status 70 instead. Without `VELA_GPU`, the program then skips the next offers of the same loop, more of them after each such fault. An endless loop never ends, as in an ordinary build.

This second limit holds for each iteration and not for a whole piece. A piece with very many long iterations can still hold the device [for much longer](#limits), also without `force`. Only `VELA_GPU=off` rules that out.

A group of steps prints one `batch` line with the number of steps and dispatches instead of a line for each loop. `steps` is the number of steps that were offered. If the step loop ends early with `break`, only `dispatches` shows how much ran. Both kinds of lines are printed only after the command buffer has completed. `gpu_ns` comes from the timestamps of the device. Without such a line, assume that the loop ran on the CPU. Each reason other than `fault` is printed once per loop. The summary has the full count.

`reason=device` means that this Mac has no device that Vela can use. The line then ends with one of these details:

- `detail=no_Metal_device` if Metal lists none.
- `detail=unsupported_device_NAME,_which_lacks_Apple7` with the name of the device. Spaces in it become underscores.
- `detail=macOS_15_or_later_is_required`.

A worker process prints one fallback with `reason=fork` for each loop it meets. It prints a summary only if it fails. A program that leaves through `linuxsys.osExit` prints none.

Without `VELA_GPU`, a loop that the CPU is estimated to finish within 20 ms does not wait for its shader. A longer one waits at most until the preparation has taken as long as the CPU would need. A short program such as the example above can therefore end without using the device.

## What a dispatch costs

These numbers come from separate Metal programs on one M4 Pro, not from Vela. They explain why small loops stay on the CPU.

| Step | Time |
| --- | --- |
| Find the device, once per process | 12 to 15 ms, more on a busy Mac |
| Compile a small shader the first time | 45 to 65 ms |
| Load the same shader from the macOS cache in a later process | 1 to 4 ms |
| Submit work to a prepared shader and wait for it | about 0.3 ms |

macOS also lowers the clock of an idle GPU. On this M4 Pro it runs between 338 and 1578 MHz and is back at the lowest step 0.4 seconds after the last work. The same kernel took 2.2 ms at the lowest clock and 0.48 ms at the highest. Short loops do not raise the clock, so a program that runs a loop once after an idle time usually meets the slow device.

## Comparisons

[bench/gpu](../bench/gpu/PROTOCOL.md) compares Vela with the flag, Vela without it, Rust on one and on all cores, Blood and hand-written Metal. It is separate from the [CPU benchmarks](../bench/README.md) and their strict gate.

```sh
python3 -B bench/gpu/test_run.py
python3 -B bench/gpu/run.py --check
python3 -B bench/gpu/run.py --json .build/gpu.json
```

`--check` builds everything and compares checksums without timing. The full run reports three measurements from separate processes and never combines them.

- **Cold start** is a whole process, once without a compiled shader in the cache of macOS and once with it.
- **Warm** is one repetition in a process that is already running. Elapsed time and device time are listed separately.
- **Complete** is a whole process with start, input, copies, work and output. Some workloads add large sizes that keep one CPU core busy for seconds. They are measured only this way.

Where a CPU program can do the same work in a better order, that version is measured beside the plain loops and has its own column. A matrix product by rows is the main example. Rust always runs on all cores as well as on one thread, because a device that beats one thread can still lose to all of them.

A size is rejected if any program returns a different checksum or if a device run lacks its dispatch line. For each rival the report names the smallest size from which the device version wins at every larger size, or says that there is none. The [protocol](../bench/gpu/PROTOCOL.md#measure) describes how to split the full run into short parts and how to compare two revisions of the compiler.

## Limits

- Apple Silicon and macOS only. There is no Vulkan, CUDA or Linux support.
- No sum of `f32` values over the offered loop or in elements that iterations share, and no loop where one iteration depends on another. A sum inside one iteration is fine.
- No value combined from all iterations and no elements that iterations share inside a [group of steps](#loops-over-time-steps), because the next step may need it. The CPU then waits after each step.
- Worker processes created by `net`, `jobs` or `taskgroup` always use the CPU, because Metal does not survive a fork. The process that created them keeps using the device.
- A loop with fewer than about 20 iterations stays on the CPU by default, and so does one where a single iteration could take more than half a second by the estimate. `VELA_GPU=force` and `VELA_GPU=require` run it on the device anyway, where it can [freeze the screen](#controls-and-evidence) until it ends.
- Loops with few elements that run over many steps can be slower with `--with-gpu` than without it. In the [particle example](../examples/gpu/particles/README.md), 100 steps with 86 bodies took 22 ms on the GPU of an M4 Pro after a pause, and 8 ms on its CPU. `VELA_GPU=off` keeps the whole program on the CPU.
- A loop with at least 200 iterations that could take between a tenth and half a second each can run on the device by default and make the screen [stand still for a moment](#controls-and-evidence), several times in a row if the loop is long.
- If a loop contains an inner `while` or an inner range of unknown length, each iteration may do only [a limited amount of work](#controls-and-evidence) on the device, also with `force`. If one needs more, the CPU runs the whole loop.
- The first run of a long loop starts in small pieces if the planner cannot bound its length, to keep the device free for the screen. It can take noticeably longer than in one piece. A loop with a known bound starts whole, unless it is very long.
- If the estimate does not know the length of an inner loop, one piece with very many long iterations can hold the device, and with it the screen, for seconds and in extreme cases for minutes. Such inner loops took up to 0.24 seconds for every 4,096 iterations, measured on an M4 Pro. That was the conversion of large 64-bit integers to `f32`, and every kind of division stayed at or below 0.17 seconds. In the first run of a loop, a piece has at most about 12,000 iterations at the start and 127,000 later. By calculation, that makes up to about 0.7 and 7 seconds, and for most loops less than half a second and 5 seconds. A later run that should be short stays in one piece, however many iterations it has.
- Such a long piece takes three things at once. The iterations do nearly as much as the [second limit](#controls-and-evidence) allows. They consist of slow operations. And the start looks harmless, because the first iterations are short or an earlier run of the same loop was. macOS may stop such a piece, and the CPU then repeats the loop. `VELA_GPU=off` avoids it.
- A loop of known length is cut by its estimate, so that a piece takes at most half a second at the start and one second later. It can come near that only if many iterations skip their work and the later ones do not, as in an image whose upper half is masked out.
- In two nested loops, the estimate can be too low if the inner one has only a few turns and each row starts at a scattered place in a large array, as in `a[(y * 2654435761 & mask) + x]`. A piece can then take several times as long as planned, though a single iteration still takes only a few microseconds. This is calculated and not measured.
- Low power mode has not been measured, and if the clock of the GPU stays low there, an iteration or a piece can hold the screen several times longer than the times above.
- If the planner fails, the build prints one warning and produces the ordinary program. Like any program without an eligible loop, it then contains no GPU code, so even `VELA_GPU=require` has no effect on it.
- The CPU waits for the device after each loop or [group of steps](#loops-over-time-steps). Nothing runs on both at once.
- Command-line programs that use Metal share a shader cache of macOS. If several of them start in the same moment, a fault in that cache can very rarely end one with SIGBUS, and a program that has ended cannot fall back to the CPU. Starting it again helps. A program that starts alone is not affected.
- Packed arrays hold at most 16,777,215 elements, see [32-bit numbers](packed.md).

## Acceptance checks

| Check | State |
| --- | --- |
| A plain build and a flagged build without an eligible loop contain no GPU code and link no GPU framework | Checked by [flag_test.py](../packages/vela/bootstrap/gpu/flag_test.py) |
| The example in this guide gives the same result on the CPU and the device | Checked by [guide_test.py](../bench/gpu/guide_test.py) |
| Vela on the device, Vela on the CPU, Rust, Blood and hand-written Metal agree | Checked for 21 workloads at 119 sizes by `run.py --plan`, with completed dispatches in every device run |
| Random loops give the same result on the CPU and the device, with sizes around 32, 64, 256, 1024 and 4096, views and inputs that overlap | Checked by [differential_test.py](../packages/vela/bootstrap/gpu/differential_test.py) |
| Rows that overlap and arrays that share memory with a written one fall back to the CPU | Checked by [plan_test.py](../packages/vela/bootstrap/gpu/plan_test.py) and [memory_test.py](../tools/darwin/gpu/memory_test.py) |
| Sums, minimums, maximums and bitwise results over a whole loop equal the CPU's, also after a fault in one iteration or a lost device | Checked by [combine_test.py](../packages/vela/bootstrap/gpu/combine_test.py) |
| A failed bounds check, division or conversion stops the program like an ordinary build | Checked by [failure_test.py](../packages/vela/bootstrap/gpu/failure_test.py) at three sizes |
| A loop without an end or with a too long iteration stops on the device, and the CPU takes over | Checked by [budget_test.py](../packages/vela/bootstrap/gpu/budget_test.py) |
| A failure of the device, shader, memory or command leaves the inputs intact and the CPU finishes the loop | Checked with injected failures by [failure_test.py](../packages/vela/bootstrap/gpu/failure_test.py) and [bridge_test.py](../tools/darwin/gpu/bridge_test.py) |
| Grouped time steps give the same result as single ones, also when a step fails, stops the program or reads its arrays | Checked by [batch_test.py](../packages/vela/bootstrap/gpu/batch_test.py) |
| Without a usable device the [examples](../examples/gpu/) give the ordinary result, and `VELA_GPU=require` stops them with status 70 | Checked by [fallback_test.py](../packages/vela/bootstrap/gpu/fallback_test.py) |
| Loops of standard modules and the bundled HTTP package never become GPU code | Checked by [library_test.py](../packages/vela/bootstrap/gpu/library_test.py) |
| Worker processes give the same result on the CPU while their parent uses the device | Checked by [worker_test.py](../packages/vela/bootstrap/gpu/worker_test.py) |
| A real device loss or GPU timeout during a command | Open, only simulated |
| Cold, warm and complete measurements on an idle Mac | Open |
