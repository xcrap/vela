# What a shader must reproduce

This is what compiled Vela code does on an Apple Silicon CPU at each edge, and what the generated Metal must do there. The names refer to cases in [numeric_test.py](numeric_test.py), which runs every one and fails if this table and its own list differ.

## Values

| Case | CPU result | In a shader |
| --- | --- | --- |
| `add_wraps` | `u64` addition is modulo 2^64. | `ulong` |
| `sub_wraps` | `3 - 5` is 2^64 - 2. | `ulong` |
| `mul_wraps` | The low 64 bits of the product. | `ulong` |
| `u32_wraps` | Every `u32` operation is modulo 2^32. | `uint` |
| `u32_not` | `~` flips 32 bits. | `uint` |
| `shift_left` | The count uses its low six bits. Shifting by 64 changes nothing. | Mask the count with 63. Metal does not define larger counts. |
| `shift_right` | The same for `>>`. | Mask with 63. |
| `shift_signed` | `i64 >> n` copies the sign and masks the count with 63. | `long`, masked |
| `u32_shift_left` | The count uses its low five bits. Shifting by 32 changes nothing. | Mask with 31 before narrowing the count. |
| `u32_shift_right` | The same for `>>`. | Mask with 31. |
| `divide_signed` | Truncates toward zero. The lowest `i64` divided by -1 is itself. It does not trap. | Special-case -1, since Metal does not define the overflow. |
| `remainder_signed` | The sign follows the dividend. Any value `% -1` is 0. | Special-case -1. |
| `order_signed` | `i64` comparisons are signed. | `long` |
| `order_unsigned` | `u64` and `u32` comparisons are unsigned. | `ulong`, `uint` |
| `float_underflow` | Subnormal results are kept and rounded to even. | The device flushes them. Fault. |
| `float_overflow` | Overflow gives infinity. | The same |
| `float_zero_sign` | `-0 + -0` is `-0`. Other exact cancellations give `+0`. | The same |
| `float_invalid` | `inf - inf` is the NaN `0x7fc00000`. | Fault on any NaN that leaves arithmetic. |
| `float_nan_payload` | An operand NaN survives with its sign and payload and becomes quiet. With two quiet NaNs, the left one wins. | The device returns `0x7fc00000`. Fault. |
| `float_negate` | Unary minus flips the sign bit and nothing else. | Flip the bit as an integer. |
| `float_no_fusing` | `a * a + b` rounds twice. | `#pragma METAL fp contract(off)` is required. |
| `float_root` | Correctly rounded. The root of a negative number is `0x7fc00000`. The root of `-0` is `-0`. | `precise::sqrt`, fault on a subnormal operand or a NaN result |
| `float_less` | False if either operand is a NaN. Subnormals differ from zero. | The device compares subnormals as zero. Fault on them. |
| `float_less_equal` | False with a NaN. | The same rule |
| `float_greater` | False with a NaN. | The same rule |
| `float_greater_equal` | False with a NaN. | The same rule |
| `float_equal` | False with a NaN. `-0 == 0` is true. | The same rule |
| `float_not_equal` | True with a NaN. | The same rule |
| `float_not_less` | `!(a < b)` is true with a NaN, unlike `a >= b`. | Never rewrite one as the other. |
| `float_to_u64` | Truncates. Negative numbers and NaN give 0. Large numbers give 2^64 - 1. | Exact on the device for every `f32`, including subnormals |
| `float_to_i64` | Truncates and saturates at both ends. NaN gives 0. | The device differs out of range. Test the range first. |
| `u64_to_float` | `f32(f64(n))` rounds twice, so 2^60 + 2^36 + 1 gives 2^60. | `float(n)` up to 2^53. Above that, round to 53 bits with integers first. |
| `i64_to_float` | The same with a sign. | Convert the magnitude. |
| `float_widened` | `f32(f64(x))` keeps the value but makes a signaling NaN quiet. | Set bit 22 of a NaN. |
| `float_through_f64` | `f32(f64(a) / f64(b))` equals `a / b` in `f32`. It also holds for `+`, `-`, `*` and `sqrt`, one operation at a time. | The `f32` operation |

## Traps

A trap exits with status 70. The message goes to stderr. A case without a message prints nothing. Output and array stores from earlier iterations have already happened.

| Case | Trap | Message |
| --- | --- | --- |
| `trap_index` | An index at or above the length | `index 3, length 3` |
| `trap_index_before_value` | In `a[i] = value` the index is checked before the value is evaluated. | `index 3, length 3` |
| `trap_index_wrapped` | `a[0 - 1]` | `index 18446744073709551615, length 3` |
| `trap_byte` | Storing more than 255 in `u8[]` | none |
| `trap_u32` | `u32(n)` of 2^32 or more | `u32 out of range` |
| `trap_divide` | `u64` division by zero | none |
| `trap_remainder` | `%` by zero | none |
| `trap_divide_signed` | `i64` division by zero | none |
| `trap_divide_u32` | `u32` division by zero | none |
| `trap_divide_float` | `f32` or `f64` division by `+0` | none |
| `trap_divide_minus_zero` | Division by `-0` | none |
| `trap_view` | A view that does not fit its array, before the call | `array view out of bounds` |

## Loops

| Case | Behavior |
| --- | --- |
| `range_end_once` | The end of `a..b` is evaluated once, before the first iteration. |
| `range_reversed` | An end below the start gives no iterations. |
| `and_skips_right` | The right side of `&&` is not evaluated after false, so it cannot trap. |
| `or_skips_right` | The right side of `\|\|` is not evaluated after true. |
| `store_before_trap` | Stores take effect in order. |

## What the device does by itself

The comparison used an Apple M4 Pro with macOS 27.2, `MTLMathModeSafe` and contraction off. Every `f32` pattern was checked for the operations with one operand. The others had at least 300 million random cases each, plus all pairs of 910 edge values for `f32` and 653 for integers.

- Loads, stores and bit casts keep every pattern, including subnormals and NaN payloads.
- `+ - * /` and `precise::sqrt` are correctly rounded whenever no operand or result is subnormal or NaN. `sqrt` without `precise` is not.
- An operation with a NaN operand gives a NaN, and comparisons treat it as the CPU does. Only its sign and payload are lost, so a test is needed just where those bits become visible, in a store or `f32Bits`.
- Subnormal operands count as zero in arithmetic and comparisons. Subnormal results become zero. Nothing in the result reveals this, so the helper functions in [numeric_prelude.metal](numeric_prelude.metal) compare each tiny result with its operands.
- The Metal compiler folds constants without flushing them. A test of `r == 0` misses that case. `fabs(r) < 0x1p-126f` catches both.
- Without the contraction pragma, `x * y + z` becomes one fused operation even in safe mode. In three separate samples, 18% to 24% of the results then differed, and no check in the shader can see it.
- 64-bit multiplication, division, remainder and shifts agree with ARM64 on all tested values.

## Sums over loop counters in 64 bits

Metal's optimizer replaces a loop that adds up its counter by the formula `n * (n - 1) / 2`. The product needs one bit more than the type, so for 64-bit values the intermediate code contains a multiplication of 65 bits. `xcrun metal -O2 -S -emit-llvm` shows it as `mul i65`. The library still compiles. Creating the pipeline then ends the compiler service with a fatal error in LLVM's code generator, macOS saves a crash report, and the kernel cannot run. For 32-bit values the product has 33 bits, which works.

The same happens in these shapes, where `j` counts a loop and `k` does not change in it:

- `t = t + j` and `t = t - j` for a local `u64` or `i64`, also if `t` is part of a longer sum
- `t = t + j * k`, where `k` may be an argument or an element such as `a[i]`
- `out[i] = out[i] + j`, because the element stays in a register during the loop
- a name that follows the counter, as in `x = j * 2` and `t = t + x`, or a counter of its own, as in `c = c + 1` and `t = t + c`

`sums` in [facts.vel](facts.vel) finds them by their form. It treats loop variables as counters, and every name whose assignment reads a counter or the name itself. Inside a loop, each assignment to a 64-bit name and each store to a `u64[]` whose value reads a counter is marked. A counter inside an index does not count, because the loaded value follows no formula. The shader wraps a marked value in `vela_apart`, which takes the number apart into two halves of 32 bits and puts it together again. The optimizer does not see through that, so the sum stays a loop. The rule marks more than necessary, for example a plain copy of a counter. It does not cover sums that Metal's compiler could build without such an assignment, and none are known.

A sum cannot be in a field of a record, because the planner refuses kernels that assign one. A field can be a factor. The class `Sums` in [shader_test.py](shader_test.py) runs every shape on the device and compares it with the CPU.
