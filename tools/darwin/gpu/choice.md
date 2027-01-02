# A plan for choosing between CPU and device

The bridge compares the work of a loop with fixed limits. That goes wrong for short loops with few elements that run over many steps. This page describes the cause, a better rule and how to test it. Nothing of it is built. All numbers come from one M4 Pro, measured on 2 January 2027 with little else running.

## What goes wrong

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

## The rule

A loop goes to the device only if its device time is below its CPU time, both estimated. The present limits for the least work stay.

- The CPU time is the work times 0.25 ns, as now.
- The time of the threads at the full clock is half of `fixed_ns + operations of an iteration * operation_ns`, for every 4,096 iterations. The planner already supplies both numbers for each kernel, from the longest times of its operations.
- At the lowest clock a time `t` at the full clock becomes the smaller of `4.7 * t` and `15 ms + t`, because the clock rises during longer work.
- Each loop adds 8 microseconds.
- In a batch, the loops of one step are added up until the first one comes again. The sum times the number of steps is compared with the CPU time of the whole batch. Today each loop is compared alone.

"Half" and "15 ms" were fitted to `bodies` after its times were known, so that loop proves nothing about them. By hand from [weights.vel](../../../packages/vela/bootstrap/gpu/weights.vel), its longest time is about 59 ns for an operation, and the real one was 0.54 of that. With the measured time at the full clock, the third line gives 21.4 ms for 86 bodies. With the estimated time, the whole rule gives 22 to 23.

Loops like `bodies` with some 300 to 550 elements would then stay on the CPU although the device is faster, since 0.25 ns is too low for them. More weight for `f32` roots and divisions in `cost.vel` could correct that. It changes the work of many loops, so every other limit has to be checked with it.

## The test

1. Cases in [bridge_driver.m](bridge_driver.m) on both sides of the new limit, for a fast and a slow kernel and for a batch with one and with three loops. They check the decision and measure no time.
2. A grid on a quiet Mac: 32 to 4,096 iterations in powers of two, 1, 10 and 100 steps, each on the CPU and on the device, the first time after a pause and the repeated ones. The eight kinds are `f32` additions, `f32` divisions, `f32` roots, `u32` operations, 64-bit products, 64-bit divisions, neighboring loads and loads that jump. With 12 rounds these are 4,608 processes, or about 45 minutes at the 0.6 seconds that each took so far.
3. Before the first run, the kinds are split into two halves. The constants are fitted to one half, and only the other half judges the rule. `bodies` may only be in the first.

The rule replaces the present one if all of this holds in the second half:

- The chosen side is faster than with the present rule, as the geometric mean over all cases, in at least 10 of 12 rounds.
- No kind gets more than 10% slower.
- No choice takes more than 1.5 times as long as the better side, by the median.

The loops of the [examples](../../../examples/gpu/) are then measured once more. They must not get slower either.

## What changes in the contract

The [planner's guide](../../../packages/vela/bootstrap/gpu/README.md#shader-calling-convention) says about `fixed_ns` and `operation_ns`:

> The times never decide between CPU and device, because a division costs the CPU hardly more than an addition. Only the work does.

It would have to say:

> The work says how long the CPU needs. Half of these times says how long the device needs, and a loop stays on the CPU if that is more.

The first comment of `weights.vel` says the same as the present sentence and changes with it.
