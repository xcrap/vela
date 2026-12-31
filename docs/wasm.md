# WebAssembly libraries

The experimental `wasm32-unknown-unknown` target builds a standalone library from checked Vela functions. For example, [math.vel](../examples/wasm/math.vel) computes a greatest common divisor, checks whether two numbers are coprime and divides two unsigned integers as floating-point values.

```sh
./vela check examples/wasm/math.vel --json
./vela build examples/wasm/math.vel --target wasm32-unknown-unknown -o .build/math.wasm
```

The [Vela backend](../packages/vela/bootstrap/wasm/main.vel) writes the binary directly with either compiler profile. It uses the native Vela tools from a fresh checkout. Consumers need only a WebAssembly engine with BigInt integration and saturating float-to-integer conversions.

## Call from JavaScript

Run this from the workspace root with a current Node.js installation.

```sh
node --input-type=module <<'JS'
import { readFile } from "node:fs/promises"
const bytes = await readFile(".build/math.wasm")
const { instance } = await WebAssembly.instantiate(bytes)
const { gcd, coprime, ratio } = instance.exports
console.log(gcd(84n, 30n), coprime(35n, 12n), ratio(3n, 2n))
JS
```

The result is `6n 1 1.5`. For a browser, serve the compiled file beside this HTML page.

```html
<output id="result"></output>
<script type="module">
  const response = await fetch("./math.wasm")
  const { instance } = await WebAssembly.instantiate(await response.arrayBuffer())
  document.querySelector("#result").textContent = instance.exports.gcd(84n, 30n)
</script>
```

Every function defined in the entry file is exported under its Vela name. A library needs at least one such function. An optional `fn main()` is an ordinary export and never runs automatically. Put private helpers in a sibling module and import it in Vela. The compiler checks the whole project and includes the helpers your exports call. The module has no host imports, linear memory or startup code.

| Vela | Wasm | JavaScript |
| --- | --- | --- |
| `u64` | `i64` | Pass a BigInt such as `84n`. Read the full unsigned range with `BigInt.asUintN(64, result)`. |
| `i64` | `i64` | Pass and receive a signed BigInt. |
| `f64` | `f64` | Pass and receive a Number. |
| `bool` | `i32` | Pass `0` or `1`. Nonzero i32 inputs become true. Results are `0` or `1`. |
| No return value | No result | `undefined` |

## Supported code

Use scalar locals, arithmetic, shifts, comparisons, short-circuit conditions, `if`, `while`, range loops, direct calls and recursion. A checked enum conversion and `match` can stay inside a function. Signatures use the types in the table. A library can span up to 48 files with 1 MiB of source in total. The backend limits each function to 1,000 parameters and 50,000 total Wasm locals including parameters and temporary values.

Integers wrap at 64 bits, including signed minimum divided by −1. Shift counts use their low six bits. Float-to-integer conversions truncate and saturate, with NaN mapping to zero. A constant zero divisor is a compiler error. At runtime a zero divisor, including either sign of floating-point zero, or a failed enum check traps. JavaScript can catch the resulting `WebAssembly.RuntimeError` and call the instance again. Traps currently have no Vela source location.

This target omits strings, blobs, buffers, collections, checked results, callbacks, external calls and host services such as printing or files. It accepts neither `--native` nor `--sysroot`. The usual `check` command validates Vela source. Use `build` with the target and an explicit `-o` to check target support. A failed build leaves an existing destination intact.

Run `python3 -B packages/vela/tests/wasm.py` to check diagnostics, output protection, module exports and execution. Install Node.js to run the engine assertions.

## Interactive applications

Use `packages/vela-ui/ui wasm packages/vela-ui/desktop/admin.vel -o admin-web` for a self-contained browser application. The launcher stages the shared window protocol and invokes `./vela build FILE --target wasm32-vela -o model.wasm`. The full workspace requires Rust and Zig for this backend. The checked IR supplies strings, collections, results, callbacks, checked indexing and wrapping arithmetic. Unsupported services fail at compile time.

The reactor exports `resume_app` and `provide_input`. Resume returns one when a read from `@input` suspends, and zero when the app returns. Write one NUL-free UTF-8 reply into the buffer returned by `provide_input(length)` before resuming. The browser host supplies the output stream and uses Vela's length-prefixed UI frames. See [platforms and packaging](https://xcrap.github.io/vela/docs/ui/platforms.html).

When refreshing the [published Admin example](https://xcrap.github.io/vela/ui/admin/), keep the original export for debugging. Use LLVM's `llvm-objcopy` to remove debug sections and local build paths from the public copy.

```sh
cp admin-web/index.html admin-web/controls.js admin-web/model.js admin-web/view.js site/ui/admin/
llvm-objcopy --strip-debug admin-web/model.wasm site/ui/admin/model.wasm
```
