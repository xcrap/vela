# Choosing between CPU and device

The bridge compares the work of a loop with fixed limits. That goes wrong in both directions: short loops with few elements that run over many steps go to the device and lose, and small loops with many elements stay on the CPU although the device is faster. On 2 January 2027, eight rules that estimate the time of both sides were tried against a grid of 143 loops. None met the conditions that were fixed before, so the bridge keeps its limits. This page says what was tried, what came out and what another attempt needs.

All numbers come from one M4 Pro with little else running. The rejected rules are not in the repository, and neither is the bridge that contained them.

## Loops that should stay on the CPU

In `bodies` from the [particle example](../../../examples/gpu/particles/README.md), every body attracts every other one. With 86 bodies and 100 steps the default mode chooses the device, and the loop takes 2.69 times as long as on the CPU:

| | After a pause of the GPU | Repeated |
| --- | --- | --- |
| CPU | 8.12 ms | 8.13 ms |
| Device | 21.84 ms | 6.76 ms |

Each element has a thread of its own, and a device with few elements waits for these few threads. What counts is how long one thread needs for one operation:

| | Time of an operation |
| --- | --- |
| `THREAD_NS` in [stream.m](stream.m), measured with additions in long loops | 5 ns |
| `bodies` at the full clock of 1,578 MHz | 32 ns |
| `bodies` at the lowest clock of 338 MHz | 139 ns |

The last two hold for 55 as for 249 bodies. A square root and a division in each turn make this loop slow, and a short loop does not raise the clock. Its CPU time was 0.47 ns for each operation, so both sides are level at about 70 elements at the full clock and 300 at the lowest. The rule `few iterations` in [bridge.m](bridge.m) only refuses fewer than 20.

Two other estimates are wrong, but neither is the cause:

- The bridge assumes 0.25 ns of CPU time for an operation. The CPU took 0.47 in `bodies`, 0.24 to 0.37 in image steps and falling particles, and 0.08 in `tumble`. For `bodies` the error favors the CPU.
- A loop in a batch costs up to 8 microseconds at the lowest clock, whatever it does. `worth_batch` counts that once for each step. Three short image loops in one step took 25.

## Loops that should use the device

A single loop needs 4 million operations. Times are medians from the [image comparison](../../../bench/gpu/PROTOCOL.md):

| | Estimated work | CPU | Device | Default mode |
| --- | --- | --- | --- | --- |
| `over`, 256 by 256, repeated | 3.2 million | 1.07 ms | 0.13 ms | 1.07 ms, `reason=cost` |
| `pipeline:24`, 256 by 256, whole process | see below | 156 ms | 43 ms | 82 ms, `reason=cost` for three loops |

Each of the 24 frames has five large loops. The two blurs have 21 million operations each and run on the device. The other three have 3.4, 3.2 and 1.5 million and stay on the CPU.

`transpose` of 1,024 by 1,024 looks like a third case, with 1.02 ms in default mode and 0.24 on the device. It is none. Its estimate of 13.6 million is above the limit, and the reason is `compiling`: all ten loops of that program end after 10.7 ms, before the device is ready. Waiting for it would be worse, since the whole process took 21 ms in default mode and 28 with `VELA_GPU=require`. A rule for the estimate cannot change that and must not try.

## The rules that were tried

Each rule sends a loop to the device only if its estimated device time is below its estimated CPU time.

- The CPU time is the work times 0.25 ns, as today. The rules with "table" instead use an average for each kernel. It came from the types of its operations and counted an operation four times if it waits for the one of the turn before. For the 14 loops that it was fitted to, none of them in this grid, the typical error fell from a factor of 1.91 to 1.26.
- The time of the threads at the full clock is a share of `fixed_ns + operations of an iteration * operation_ns`, for every 4,096 iterations. At the lowest clock, a time `t` becomes the smaller of `4.7 * t` and `t` plus a rise.
- Each loop in a batch adds 8 microseconds, and a single loop adds a start.

The share, the rise and the start were first 1/2, 15 ms and 0.3 ms, as `bodies` and the calibration suggested. Then they were fitted to one half of the grid.

| Rule | What it changes |
| --- | --- |
| whole | The comparison replaces the limit of 4 million operations and `few iterations` |
| small | Only below 4 million operations |
| threads | Only the time of the threads, above 4 million operations |
| start | Only the start, instead of 4 million operations |
| loops | Only the 8 microseconds for each loop in a batch |
| whole table, small table, threads table | The same as above, with the CPU time of the kernel |

## The test

The kernels are in [choice.vel](choice.vel): `f32` additions, divisions and roots, `u32` operations, 64-bit products, 64-bit divisions, neighboring loads and loads that jump. Each ran with 64 to 4,096 elements in 1, 10 and 100 steps, and with 65,536 elements and 1 to 3 million operations. Every loop ran on the CPU and on the device in 12 rounds, in mixed order, the first time after a pause of the GPU and then repeated. [choice.tsv](choice.tsv) has the medians.

Four kernels, chosen before the first run, fitted the constants: `bits`, `near`, `quotients` and `roots`. The others judged the rules: `adds`, `products`, `divisions` and `jumps`. A rule had to meet all of these conditions there:

- The chosen side is faster than with the present rule, as the geometric mean over all loops, in at least 10 of 12 rounds.
- No kernel gets more than 10% slower.
- No choice takes more than 1.5 times as long as the better side, by the median. For a rule that leaves most loops alone, this was also judged for the choices that it changes.

## The result

"Time" is the time with the rule divided by the time with the present one, so less than 1 is faster. "Worst" is the longest time of a changed choice, divided by the time of the better side. A value of 1.5 was allowed. The first four columns of numbers are from the judging half and the last two from the fitting half. `start` and `small` were fitted to the values that they already had.

| Rule | Share, rise, start | Time, all loops | Slowest kernel | Time, changed loops | Worst | Fitting half: time, changed loops | Worst |
| --- | --- | --- | --- | --- | --- | --- | --- |
| whole | 1/2, 15, 0.3 ms | 0.88 | `adds` 1.85 | 0.80 | 11.47 | 1.51 | 10.57 |
| | 1/16, 15, 0.3 ms | 0.89 | `products` 1.01 | 0.72 | 9.38 | 0.88 | 5.58 |
| whole table | 1/2, 15, 0.3 ms | 0.82 | `jumps` 1.18 | 0.70 | 9.38 | 0.97 | 10.53 |
| | 1/2, 5, 0.5 ms | 0.86 | `jumps` 1.11 | 0.70 | 4.30 | 0.57 | 4.59 |
| small | 1/2, 15, 0.3 ms | 0.96 | `products` 1.01 | 0.66 | 2.97 | 0.59 | 3.19 |
| small table | 1/2, 15, 0.3 ms | 1.00 | `jumps` 1.10 | 1.02 | 4.30 | 0.72 | 4.86 |
| | 1/2, 15, 0.5 ms | 0.99 | `products` 1.05 | 0.91 | 4.30 | 0.62 | 3.20 |
| start | 1/2, 15, 0.3 ms | 1.00 | `divisions` 1.11 | 0.98 | 4.07 | 0.64 | 3.46 |
| threads | 1/2, 15, 0.3 ms | 0.91 | `adds` 2.15 | 0.83 | 11.47 | 2.48 | 10.57 |
| | 1/16, 15, 0.3 ms | 0.88 | `adds` 1.00 | 0.53 | 1.76 | 3.13 | 5.58 |
| threads table | 1/2, 15, 0.3 ms | 0.82 | `adds` 1.32 | 0.60 | 9.38 | 1.44 | 10.53 |
| | 1/2, 5, 0.3 ms | 0.87 | `jumps` 1.07 | 0.62 | 4.29 | 0.49 | 4.59 |
| loops | | 1.00 | | | | | |

`loops` changed no choice at all. Every other rule misses the third condition, also if only its own changes count. Most met the first one in all 12 rounds. `start` was faster in 8, and `small table` in 4 with the first constants.

The fitted `threads` comes closest in the judging half, with 1.76. It looked good enough for a second test there, but not in the other half: it changed three loops, all of `quotients`, and these took 3.13 times as long as today. It would have changed none of 15 loops from the [examples](../../../examples/gpu/), so it can neither hurt nor help them. That includes `bodies` with 86 elements, for which it was made.

The third condition is strict in two ways:

- In four judged loops no choice can meet it. The device wins when it is awake and loses after a pause, and each side is more than 1.5 times as slow as the other in one of the two states: `products` with 65,536 elements and 2 million operations (1.91), `jumps` with 65,536 and 3 million (1.88), and `divisions` with 1,024 elements in 1 step (1.55) and in 10 (1.51).
- The present rule missed it by far more, with up to 118 times. That is `products` with 64 elements in 100 steps: 0.076 ms on the CPU and 8.95 on the device. Every loss of more than 11 times is a loop of `products`. [Linear inner loops](#linear-inner-loops) tells what became of them.

Without `products`, the worst choice of today takes 10.96 times as long as the better side: `quotients` with 65,536 elements and 3 million operations stays on the CPU because of the limit of 4 million. In the judging half it is 9.99, the same case of `adds`.

## Why it did not work

A rule on the thread time alone overrates the CPU for loops whose operations wait for each other, and a better CPU time does not meet the conditions either.

In `t = p / (t + 1.5)` every operation needs the result of the one before. In long loops of this kind, one operation took the CPU 2.5 to 2.7 ns in `adds`, `quotients` and `roots`, ten times the 0.25 ns of the estimate. So such a loop belongs on the device even with 64 elements, where the thread time speaks against it. The factor of four in the rules with a table was too low for that, and no fixed factor fits: with 65,536 elements the same operations took 0.3 ns at 3 turns and 0.7 at 11, because the CPU then works on several elements at once.

The opposite happens in `products`, where the CPU takes 64 turns of the inner loop at once.

## Linear inner loops

That loop, `t = t * 6364136223846793005 + p`, is linear, and [affine.vel](../../../packages/vela/bootstrap/affine.vel) replaces 64 of its turns by one step. The estimate counted all of them, so the largest losses came from there. This is corrected since then, and not with a fitted constant: the planner asks `affine.vel` itself and marks the kernel, and the bridge divides the turns by 64. See `linear.vel` in the [planner's guide](../../../packages/vela/bootstrap/gpu/README.md#shader-calling-convention).

Default mode before and after, as medians of 7 rounds on the same Mac with a load average of 10 to 11. Each pair has the time after a pause and the repeated one. `almost` is the same loop with the number of the turn instead of `p`, which `affine.vel` does not accept.

| Loop | Elements, steps, turns | CPU | Before | After |
| --- | --- | --- | --- | --- |
| `products` | 65,536, 1, 63 | 3.580, 3.551 ms | 0.711, 0.254 ms, device | 0.719, 0.252 ms, device |
| | 65,536, 1, 64 | 0.102, 0.105 ms | 0.679, 0.279 ms, device | 0.106, 0.109 ms, CPU |
| | 65,536, 1, 97 | 1.436, 1.408 ms | 0.742, 0.276 ms, device | 0.667, 0.252 ms, device |
| | 1,024, 1, 2,604 | 0.075, 0.075 ms | 1.028, 0.478 ms, device | 0.080, 0.078 ms, CPU |
| | 64, 100, 833 | 0.075, 0.073 ms | 8.519, 2.820 ms, device | 0.078, 0.071 ms, CPU |
| | 4,096, 10, 97 | 0.967, 1.007 ms | 0.799, 0.356 ms, device | 0.976, 0.980 ms, CPU |
| | 1,024, 100, 51 | 4.500, 4.661 ms | 1.756, 1.429 ms, device | 1.776, 1.346 ms, device |
| | 65,536, 10, 97 | 15.462, 15.153 ms | 1.901, 1.460 ms, device | 1.900, 1.484 ms, device |
| `almost` | 65,536, 1, 64 | 3.194, 3.186 ms | 0.706, 0.226 ms, device | 0.732, 0.232 ms, device |
| | 65,536, 1, 97 | 5.575, 5.463 ms | 0.760, 0.265 ms, device | 0.769, 0.265 ms, device |
| | 64, 100, 833 | 5.983, 5.934 ms | 8.534, 2.877 ms, device | 8.127, 2.836 ms, device |

One loop got slower: 4,096 elements in 10 steps of 97 turns now take 1.2 times as long after a pause and 2.8 times repeated. The CPU really does 4.3 million operations there, and the limit for a batch of 10 steps is 8.3 million. Any other loop with as little work stays on the CPU as well. The present limits are too high for it, as the grid shows for 65,536 elements.

## For another attempt

- **A CPU time that knows chains.** It has to find the longest chain of operations that wait for each other in one turn, use the delay of each kind of operation instead of its throughput, and take the number of turns into account. Loads and 64-bit operations that wait were never measured alone.
- **New kernels for the judgment.** The eight in `choice.vel` are used up, since their results are known. They can serve for the fit.
- **A condition for both states.** The bridge does not know whether the GPU is awake. So the condition should either leave out loops that no choice can win or judge both states together, and this has to be decided before the first run.
