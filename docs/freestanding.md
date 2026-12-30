# Freestanding Linux ARM64

The experimental `aarch64-linux-freestanding` target builds a static ELF executable for the Linux kernel. The output has no dynamic loader, libc, C runtime, Rust library or startup archive. On Linux the standalone and Vela reference compilers build it directly from the pinned Vela tools.

## Build a program

Run these commands on Linux x86-64 or ARM64. The compiler, assembler and linker run natively on the build host. On x86-64, only execution of the resulting ARM64 application requires `qemu-aarch64`.

```sh
./vela check examples/freestanding/main.vel --json
./vela build examples/freestanding/main.vel --target aarch64-linux-freestanding -o .build/echo
```

On Linux ARM64, run `.build/echo "Hello from Vela"`. The [example](../examples/freestanding/main.vel) writes the first argument to standard output without a trailing newline. It accepts up to 256 bytes.

The [freestanding linker](../packages/vela/bootstrap/core/freestanding.vel) produces a fixed-address ARM64 ELF executable. It preserves the compiler’s own function symbols and uses the same direct system calls and managed storage as standalone Linux programs. Returning from `main` exits with status zero. Runtime traps print to standard error and exit with status 70.

## Supported operations

Import `linuxsys` to access the [typed declarations](../packages/vela/src/runtime/linuxsys.vel). A buffer passed with `mut` is borrowed exclusively until the call returns. Most calls return the raw kernel value as a wrapping `u64`. For example, invalid ranges return `0 - 22`. Check the result before using it as a length. I/O may transfer fewer bytes than requested.

| Operation | Contract |
| --- | --- |
| `osArg(index, mut data)` | Copies the complete argument without a terminator. Index zero selects the executable. Empty, missing and oversized arguments return zero and leave the destination unchanged. |
| `osRead(fd, mut data, start, count)`, `osWrite(fd, data, start, count)` | Check both range endpoints before entering the kernel. Writes use standard output or error for descriptors 1 and 2, and socket send with `MSG_NOSIGNAL` otherwise. |
| `osSocket`, `osConnect`, `osBind`, `osListen`, `osAccept`, `osClose` | IPv4 or IPv6 TCP and UDP sockets. Addresses use the Linux 16-byte IPv4 or 28-byte IPv6 layout. Nonblocking and close-on-exec flags are supported. |
| `osRecvFrom(fd, mut data, mut peer)` | Receives one datagram into `data`. Supply 16 bytes for an IPv4 peer or 28 for IPv6. Zero is a valid empty datagram. An oversized payload is truncated to the buffer and the tail is discarded. |
| `osSendTo(fd, data, count, peer)` | Sends the first `count` bytes to a 16-byte IPv4 or 28-byte IPv6 address with `MSG_NOSIGNAL`. A count beyond the buffer or a mismatched family and length returns `0 - 22`. |
| `osSocketPair(mut fds)` | Creates a nonblocking, close-on-exec Unix stream pair. On success returns zero and writes two little-endian 32-bit descriptors into the first eight bytes. The caller owns both descriptors. |
| `osShutdown(fd, how)` | Stop reads (0), writes (1) or both (2). The descriptor remains open until `osClose`. |
| `osSetOption`, `osError` | Set only `SOL_SOCKET/SO_REUSEADDR` with a four-byte value. Reading `SO_ERROR` uses eight writable bytes for the result and length. |
| `osPoll`, `osRandom` | Poll one eight-byte descriptor with a writable 16-byte timeout. Random bytes accept flags 0 or 1. |
| `osTime(mut data)`, `osRealtime(mut data)` | Read a Linux `timespec` into the first 16 bytes. Return zero on success or `0 - 22` for a shorter buffer. The two signed 64-bit little-endian fields hold seconds and nanoseconds. |
| `osFork`, `osWait`, `osPid`, `osParent`, `osParentSignal`, `osKill`, `osExit` | Process workers have separate address spaces. Wait takes a positive PID or `~0` and at least four status bytes. Only the parent-death signal option is supported. Signals require a positive PID. |
| `zeroBytes(mut data)`, `copy(mut dst, at, src, start, count)`, `moveWithin(mut data, at, start, count)` | [Vela helpers](../packages/vela/src/runtime/memory.vel) for clearing, copying and moving overlapping ranges. Copy and move return false on invalid ranges before changing any byte. |

Use `osTime` for monotonic deadlines and elapsed intervals. Use `osRealtime` for wall-clock timestamps relative to the Unix epoch. Changes to the system clock can move realtime backwards.

Sums over bytes, words and word popcounts use [Vela helpers](../packages/vela/src/runtime/reductions.vel) when the compiler recognizes a reduction. The accumulator wraps at 64 bits. An empty range leaves the accumulator unchanged. A nonempty byte range extending past the buffer triggers the usual bounds trap.

Stack buffers use inline stores or the [Vela zeroing loop](../packages/vela/src/runtime/zero.vel). The heap uses checked, zero-filled anonymous mappings for `heap` and `array`. Managed strings, blobs, vectors, file I/O, unsigned decimal output and the ordinary [`import http` API](https://github.com/xcrap/vela-http/blob/main/README.md) are available. The [static example suite](https://github.com/xcrap/vela-http/blob/main/tests/static_api.py) checks HTTP clients and servers, including TLS and QUIC. Services such as `net`, SQLite and floating-point formatting still require the [GNU/Linux target](linux.md). A reachable reference to a missing helper fails the link. No hosted library is added automatically.

For mutable data from an immutable blob, `thaw(blob)` returns a fresh heap buffer. The [Vela implementation](../packages/vela/src/runtime/managed.vel) copies each byte and transfers ownership to the caller. Writing to the copy leaves the input unchanged.

For a UDP reply, keep the peer buffer unchanged between calls. If the application has a datagram size limit, receive into a buffer one byte larger than the limit and reject counts above it. This also distinguishes a truncated message from an exact fit.

```vela
import linuxsys

fn reply(fd: u64) -> u64 {
    data = bytes(1351)
    peer = bytes(16)
    n = linuxsys.osRecvFrom(fd, mut data, mut peer)
    if n > data.len { return n }
    if n == data.len { return 0 - 90 }  // EMSGSIZE
    return linuxsys.osSendTo(fd, data, n, peer)
}
```

## Link boundary

The build requires an explicit `-o` destination and rejects `--native` and `--sysroot`. Import the provided `linuxsys` module. The standalone compiler rejects handwritten external declarations, including declarations that match kernel adapters. The target exposes no arbitrary syscall number or untyped pointer interface. Programs run with the calling user's operating system permissions.

## Legacy assembly interface

For a custom entry point or an independent linker, select `VELA_DRIVER=legacy`. This also selects the old toolchain for cross-compilation from Apple Silicon and for programs with handwritten declarations matching the exact `linuxsys` signatures. It needs Rust and the system linking tools. On Apple Silicon install Clang and LLVM’s `ld.lld`. On Linux ARM64 use GNU binutils, or use `binutils-aarch64-linux-gnu` on x86-64.

```sh
VELA_DRIVER=legacy ./vela asm examples/freestanding/main.vel --no-runtime -o .build/echo.s
```

This emits AArch64 ELF functions, traps and byte literals in separate sections. It preserves leading underscores on `_main` and `_vx_ext_*`. It omits process entry, syscall implementations and runtime helpers. The caller must supply every referenced symbol, including any needed `_bzero`, `_vx_sum_bytes`, `_vx_sum_words`, `_vx_sum_bits`, `_write` and `_exit`. As with ordinary `asm`, custom external declarations are allowed for manual linking. The static target's signature checks apply during `build`.

Run `python3 -B packages/vela/bootstrap/core/freestanding_test.py` for the standalone Linux checks. For the historical ABI use `VELA_DRIVER=legacy python3 -B packages/vela/tests/freestanding.py`. Native Linux also executes the buffer, reduction, clock, argument, syscall and bounds-trap probes.
