# Opt-in GPU acceleration

**Design proposal.** Vela does not currently accept `--with-gpu`. This proposal covers accelerating part of a Vela program. The compiler itself continues to run on the CPU.

## What the flag would do

Only an explicit `vela build FILE --with-gpu` or `vela run FILE --with-gpu` would enable device execution. A plain build would keep today's CPU code, dependencies and installation requirements. A manifest, an import, the presence of a device or an environment variable could never opt a build in. A flag after `--` belongs to the program.

Start with hosted Apple Silicon executables. Reject unsupported targets and duplicate options before publishing an output. Report an unavailable device explicitly. A successful CPU run alone is insufficient evidence of GPU support.

## First experiment

Use Metal to transform a large array of packed unsigned 32-bit pixels. Premultiply the three color channels by alpha, writing a separate output at the same index. Keep the CPU implementation as an independent reference. This lets us verify every element exactly, including channel order and rounding. It also avoids cross-thread reductions, order-dependent floating point and calls that allocate or fail.

- Check element counts and byte lengths before dispatch. [Packed arrays](packed.md) use four bytes per element. A record field still takes an eight-byte slot. Pass separate array payloads, never reinterpret a record as a device struct.
- Copy inputs to Metal shared buffers for the first prototype. A Vela view can start at an arbitrary element, and a borrowed pointer may live only for the call. Wait for the command to finish and copy back only after success. Discard incomplete output on error.
- Keep a pipeline for subsequent calls on the same device. Measure the first invocation separately. Include input preparation, copies, dispatch, synchronization and output in end-to-end comparisons.

## CPU reference

This Vela function runs today. The input packs red into the low byte, then green, blue and alpha. Multiplication and rounding fit in 32 bits because the largest intermediate is 65,152. Keep the length check on the CPU.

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
```

For the first device trial, restrict selection to a pure operation with one bounded read and one independent write at index `i`. Check disjoint buffers, skip dispatch for empty inputs and guard the last workgroup against excess threads. Leave potentially trapping arithmetic, allocation, callbacks, reductions and dependent writes on the CPU. No recognition rule should rely on the function name or a benchmark input.

## Implementation order

1. Prove a real dispatch on a development Mac using Apple Clang and a small Metal bridge. Compile shader source at runtime. Check that the ordinary toolchain still works without loading Metal.
2. Implement option handling in [the launcher](../tools/linux/selfhost.sh) and [hosted builds](../packages/vela/bootstrap/core/hosted.sh). Preserve argument forwarding and atomic output replacement. Wire only flagged builds into the [Darwin linker](../tools/darwin/bootstrap.sh). The installed [launcher](../tools/standalone/vela) and [archive](../tools/standalone.py) must agree with the checkout.
3. Keep CPU and GPU products separate. If compiled products are cached, include target, backend, SDK, options and adapter and shader identities. A change to a shader must invalidate a GPU product without touching CPU-only builds.
4. Consider a Linux Vulkan adapter after validating the API on real hardware. Keep device comparisons separate from the CPU performance gate.

## Acceptance checks

The Linux x86-64 CPU reference matched a separate calculation that rounds each channel times alpha divided by 255 to the nearest integer. We tested all 65,536 channel and alpha pairs, then 5,081 pixels across 24 lengths using randomized packed colors and a view starting at element one. No Metal execution or GPU timings have been measured.

- Compare all output words on device, including transparent and opaque pixels, nonzero view offsets, and lengths immediately below and above each workgroup boundary. Check that length errors leave the output untouched.
- Verify that ordinary binaries never load Metal. Check duplicate flags, unsupported targets, arguments after `--` and failure to compile the shader. Preserve an existing output file after a failed build.
- Require evidence of real device dispatch before reporting a GPU sample. Inject allocation and command failures. A retry on the CPU is safe only while inputs are intact and no partial result has escaped. Identify any fallback in the report.
- Compare cold and warm runs with identical inputs. Generate inputs and verify full outputs outside the timed interval. Report the first size at which the full operation consistently wins, if any. Record kernel time separately from the end-to-end result.
