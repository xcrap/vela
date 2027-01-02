# Call Vela from C and Swift

Build a static library on Apple Silicon macOS or Linux x86-64. The host supplies `main`. On macOS, install the Xcode Command Line Tools. Linux needs Python 3 and GNU binutils for the library build. Use `vela` after installing the compiler or `./vela` in a full checkout.

On Apple Silicon, the archive targets macOS 11.0 by default. Set `MACOSX_DEPLOYMENT_TARGET` before building to select a newer minimum. Check that the host program and every linked dependency support the same minimum.

## Build the library

Save this as `weights.vel`. Both arrays are read-only. A length mismatch returns a normal Vela failure.

```vela
fn score(data: u8[], weights: u64[]) -> Result<u64> {
    if data.len != weights.len { return failure("length mismatch") }
    total = 0
    for i in 0..data.len { total = total + data[i] * weights[i] }
    return success(total)
}
```

```sh
vela library weights.vel --export score -o libweights.a
```

The command creates `libweights.a` and `libweights.h`. Linux also gets a matching `libweights.ld`. Repeat `--export NAME` to expose more entry-file functions. Choose fresh output paths for each build.

## Call from C

Save this as `main.c`. Each array becomes a pointer and a `size_t` element count. A successful call stores the score in the last argument.

```c
#include "libweights.h"
#include <assert.h>

int main(void) {
    const uint8_t bytes[] = {1, 2, 3};
    const uint64_t weights[] = {4, 5, 6};
    uint64_t score = 0;
    assert(vela_score(bytes, 3, weights, 3, &score) == VELA_EXPORT_OK);
    assert(score == 32);
    assert(vela_score(bytes, 3, weights, 2, &score) == VELA_EXPORT_FAILURE);
    assert(score == 32);
}
```

On macOS, link the archive directly.

```sh
cc main.c libweights.a -o demo
./demo
```

On Linux x86-64, include the linker script.

```sh
cc main.c libweights.a -Wl,-T,libweights.ld -o demo
./demo
```

## Call from Swift on Apple Silicon

Save this as `main.swift`. The two closures keep each array’s storage valid until Vela returns.

```swift
let data: [UInt8] = [1, 2, 3]
let weights: [UInt64] = [4, 5, 6]
var score: UInt64 = 0
let status = data.withUnsafeBufferPointer { bytes in
    weights.withUnsafeBufferPointer { words in
        vela_score(bytes.baseAddress, bytes.count, words.baseAddress, words.count, &score)
    }
}
if status == VELA_EXPORT_OK { print(score) }
```

```sh
swiftc -import-objc-header libweights.h main.swift libweights.a -o demo-swift
./demo-swift
```

The program prints `32`.

## Signatures and errors

A function with only `u64` or `i64` arguments and an integer return keeps its direct C signature. It may have zero to six arguments. The generated header maps those types to `uint64_t` and `int64_t`.

A function that takes an immutable `u8[]` or `u64[]`, or returns `Result<u64>`, returns an `int32_t` status to C. Its last argument points to writable storage for the integer result. Count each array as two C arguments and the output pointer as one. The total must fit six arguments.

- `VELA_EXPORT_OK` (0) means the output was written.
- `VELA_EXPORT_INVALID_ARGUMENT` (1) means an output pointer was null, a nonempty input had a null pointer, an address range wrapped, or a length exceeded the runtime limit.
- `VELA_EXPORT_FAILURE` (2) means the function returned a Vela failure. The error string stays inside Vela.

Both error statuses leave the output unchanged. A runtime trap, an explicit `fail()` or exhausted memory can still terminate the process.

## Memory and threading

Pass a readable, properly aligned range for each nonempty input. The caller owns that storage and must keep it stable for the whole call. A null pointer with count zero is valid. Vela checks every count before copying the arrays into its managed storage. C callers supply ordinary arrays without a length prefix. The limits are 1,073,741,824 bytes for `u8[]` and 8,388,607 elements for `u64[]`. Actual capacity depends on available memory.

Use one Vela library per process. Calls from different host threads run one at a time. Avoid recursive entry and calls from signal handlers. Re-entering the library on the same thread can terminate the process. Mutable arguments, strings, records, callbacks and other result types cannot cross this interface.
