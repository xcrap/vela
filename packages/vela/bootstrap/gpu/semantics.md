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

## What Metal's compiler takes for granted

Metal is C++ here, so its compiler may assume that a program never does certain things, and it removes code on that ground. Vela promises none of them. A test on one Mac can miss a lost guard, because this compiler and device often give the result that Vela wants anyway. [undefined.py](undefined.py) therefore reads the generated Metal and demands the guard itself. [undefined_test.py](undefined_test.py) applies it to each operation alone, takes every guard out once and runs the helper functions on the CPU under Clang's checks for undefined behavior. [order_test.py](order_test.py) applies it to every program that it writes. [sanitizer_test.py](sanitizer_test.py) runs the same kernels as C++ on the CPU, where Clang also notices an access outside an array. A device would not report one. What the compiler did was seen with `xcrun metal -O2 -S -emit-llvm`, version 32023.928.

- **Signed numbers do not overflow.** It turns `x + 1 > x` into true. The shader calculates sums, products and negations of `i64` as `ulong` and converts the result.
- **The lowest number is not divided by -1, and nothing is divided by zero.** With both operands known it drops the store of the result. A division has a positive literal as its divisor or goes through a helper.
- **A shift count is below the width.** The shader masks it. This version of the compiler adds the same mask by itself, so no program shows the difference. Keep the mask all the same.
- **A float fits the integer it becomes.** With a literal that is too large it drops the store. The helpers take the digits apart with integers.
- **Buffers do not overlap if one of them is written.** It reads an element once although a store to another buffer lies between two reads. Vela's borrow rules exclude most cases, and `independent` in `tools/darwin/gpu/memory.m` refuses the rest from the addresses, for a batch as a whole. The text of a kernel cannot show this. `test_overlapping` and `test_batch_refused` in `tools/darwin/gpu/memory_test.py` check it.
- **A variable has a value before its first use, and a function returns one on every way.** Vela demands both, and the reader checks that the shader keeps to it.
- **Every loop ends.** So it removes one that does not and goes on with an invented number. The next section shows this and what the shader does about it.

Some things look similar and cannot go wrong:

- It does not move a read before the check of its index, not even one that stays the same in a loop. Nothing tells it how long a buffer is, so the read might fail.
- It cannot conclude from an access without a check that a later check is superfluous, for the same reason.
- The order in which it evaluates two operands is open. Expressions in a kernel store nothing, and two checks only add bits to the same word. The CPU decides which trap comes first.
- It may assume that no other thread changes a value that it reads in the ordinary way. The only such read is that of the fault word at the start of a kernel in a batch or with a budget. Either value is fine there, see `kernel` in [shader.vel](shader.vel).
- Recursion is not allowed in Metal. The planner refuses it.
- `clz` and `ctz` of zero are defined, unlike those of Clang on the CPU.

## Loops that never end

Metal is based on C++, where a loop without side effects may be assumed to end. Its compiler uses that. This loop never ends on the CPU if `i` is even:

```text
t = i
while t > 5 || t < 5 { t = t + 2 }
out[i] = t
```

The only way out is `t == 5`, so the compiler removes the loop and stores 5. `xcrun metal -O2 -S -emit-llvm` shows `store i64 5` and no loop. In 13 of the 16 forms in [budget_test.py](budget_test.py) no endless loop was left. Some stored an invented number, and others stored nothing. A test of the trap word in the condition does not help, because nothing in such a loop sets it.

With a budget each loop has an end: it runs out. The compiler cannot remove that, because the thread then reports a fault and stores nothing. The original loop on the CPU decides what happens, which here means that it never ends. Where the compiler can prove that the budget will run out, it reports the fault at once.

The budget also limits how long one thread can hold up the screen, because the device cannot interrupt it. It is 160 milliseconds of one thread, for all its inner loops together. [budget.vel](budget.vel) adds up what each turn takes from the longest times in [weights.vel](weights.vel), which were measured on an M4 Pro at its full clock of 1578 MHz with 4,096 threads at once.

Every load and store pays as one that jumps through a large array and misses all caches, and every division of 64 bits as the slowest that was found. So a loop over neighboring elements runs out of its budget long before that time. After a rest of the GPU, its clock starts at 338 MHz and rises while the loop runs, so the first loop can take longer.

Whole budgets took these times on an M4 Pro with 4,096 threads, the longest of three runs each. The clock rises during such a run and was mostly between 1,000 and 1,500 MHz on average.

| A budget spent on | Seconds |
| --- | --- |
| `f32` divisions, between 1 and 200 in a turn | 0.06 to 0.11 |
| 32-bit divisions by a variable, 200 in a turn | 0.14 |
| Square roots, 90 in a turn | 0.10 |
| Remainders, 40 in a turn | 0.12 |
| Loads that jump, 8 in a turn | 0.13 |
| Divisions and loads that jump | 0.11 |
| 64-bit divisions | 0.13 to 0.17 |
| `u64` to `f32` for numbers that may be above 2^53, 100 in a turn | 0.21 to 0.22 |

The last line is above the budget, because [weights.vel](weights.vel) gives these conversions too little time.

## Divisions that Metal's compiler gets wrong

Metal's compiler makes two mistakes with `/` and `%` of integers. All numbers here are from an M4 Pro with macOS 27.2.

It gets `C / x` and `C % x` wrong if it knows `C`, divides in 32 bits, and `C` lies just below 2^32. This holds for each `C` from 2^32 - 1 down to 2^32 - 24 and for some down to about 2^32 - 129: `4294967295u / 3` with the 3 from a buffer gives 3579139454. A division of `ulong` or `long` is affected too if the compiler sees that both numbers fit in 32 bits. It also learns `C` from a variable, a sum or a function, so the spelling in the program says nothing. Right in every case tried are `x / C` and `x % C`, other constants, a `C` from a buffer, and divisions in 64 bits. Safe math and precise functions do not help, and a shape of code that is right on this Mac was wrong on a virtual one of GitHub.

It also forgets a test for zero. In `a / (a / b)` the shader tests `b`, and only then divides by it. The compiler divides early, concludes that `b` cannot be zero, and drops the test. So the trap word stayed 0 and the device returned a number where the CPU stops. The same happens with `%` in either place and with a constant as the inner dividend, in `uint`, `ulong` and `long`. No case was found where the program itself asks whether `b` is zero.

So a division must not see a number that the rest of the kernel knows. The helpers test `b` and then calculate `(a ^ zero) / (b ^ zero)`. Here `zero` is `subsat(args[1], args[2])`, the start of the loop minus its end, or zero if that would be negative. It always would be: the bridge dispatches no empty range, and each piece of a loop starts before the end. The compiler does not know this, and it knows no bit of the difference. A number that the program can ask for hides nothing. With the highest bit of an array's length as `zero`, the compiler knew it inside of `if x.len == 8192` and made the first mistake again. A program has no name for these two words. What it gets as `n` or `x.len` is another word, even if the loop ends there. `zero` is a `uint`, so the upper half of a `ulong` stays as it was, and a division of small numbers stays one of 32 bits. Functions get `zero` as their last argument. The shader writes a plain `/` or `%` only before a literal: an unknown dividend is no problem then, and a known one leaves nothing to divide on the device. Hiding `b` already before the test would not help, because the test would look at the hidden number too.

[divide_test.py](divide_test.py) divides the constants from 2^32 - 1 down to 2^32 - 300 in all three types, nests divisions in each other with zeros in every place, divides in branches that ask for lengths, limits and positions, and looks for a division that is not hidden.

## Sums over loop counters in 64 bits

Metal's optimizer replaces a loop that adds up its counter by the formula `n * (n - 1) / 2`. The product needs one bit more than the type, so for 64-bit values the intermediate code contains a multiplication of 65 bits. `xcrun metal -O2 -S -emit-llvm` shows it as `mul i65`. The library still compiles. Creating the pipeline then ends the compiler service with a fatal error in LLVM's code generator, macOS saves a crash report, and the kernel cannot run. For 32-bit values the product has 33 bits, which works.

The same happens in these shapes, where `j` counts a loop and `k` does not change in it:

- `t = t + j` and `t = t - j` for a local `u64` or `i64`, also if `t` is part of a longer sum
- `t = t + j * k`, where `k` may be an argument or an element such as `a[i]`
- `out[i] = out[i] + j`, because the element stays in a register during the loop
- a name that follows the counter, as in `x = j * 2` and `t = t + x`, or a counter of its own, as in `c = c + 1` and `t = t + c`

`sums` in [facts.vel](facts.vel) finds them by their form. It treats loop variables as counters, and every name whose assignment reads a counter or the name itself. Inside a loop, each assignment to a 64-bit name and each store to a `u64[]` whose value reads a counter is marked. A counter inside an index does not count, because the loaded value follows no formula. The shader wraps a marked value in `vela_apart`, which takes the number apart into two halves of 32 bits and puts it together again. The optimizer does not see through that, so the sum stays a loop. The rule marks more than necessary, for example a plain copy of a counter. It does not cover sums that Metal's compiler could build without such an assignment, and none are known.

A sum cannot be in a field of a record, because the planner refuses kernels that assign one. A field can be a factor. The class `Sums` in [shader_test.py](shader_test.py) runs every shape on the device and compares it with the CPU.
