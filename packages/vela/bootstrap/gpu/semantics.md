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
| `trap_byte` | Storing more than 255 in `u8[]` | `byte exceeds 255` |
| `trap_u32` | `u32(n)` of 2^32 or more | `u32 out of range` |
| `trap_divide` | `u64` division by zero | `division by zero` |
| `trap_remainder` | `%` by zero | `division by zero` |
| `trap_divide_signed` | `i64` division by zero | `division by zero` |
| `trap_divide_u32` | `u32` division by zero | `division by zero` |
| `trap_divide_float` | `f32` or `f64` division by `+0` | `division by zero` |
| `trap_divide_minus_zero` | Division by `-0` | `division by zero` |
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
- An operation with a NaN operand gives a NaN. Its sign and payload are lost. A single comparison treats it as the CPU does, but two combined ones may not: `x < y || x > y` becomes `x != y`. We saw this only where the decision picks between two stores and no operand has a test for NaN. So a store, `f32Bits` and every comparison need a test.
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
| 64-bit divisions, also signed ones by a power of two | 0.12 to 0.17 |
| `u64` to `f32` for numbers that may be above 2^53, 100 in a turn | 0.21 to 0.22 |

The last line is above the budget, because [weights.vel](weights.vel) gives these conversions too little time.

## Bounds in the quick version

The quick version of a kernel leaves out the test of an index if it knows a bound for it. Numbers of 64 bits wrap in Vela, so a bound is only worth something if a wrapped value cannot lie above it. This is each place in [bounds.vel](bounds.vel) and [ranges.vel](ranges.vel) where a bound comes from arithmetic. *New* marks a rule that `top` in [indices.vel](indices.vel), which the checked version uses, does not have. The loops are in [bound_program.vel](bound_program.vel) and [wrap_program.vel](wrap_program.vel), and [sanitizer_test.py](sanitizer_test.py) runs them on the CPU with values at the ends of each type. It also runs [width_program.vel](width_program.vel), whose numbers just fit into 32 bits or a byte, or are too large by one. Those named here read at least one element without a test of its own, unless the line says otherwise.

Four things hold for all of them:

- A bound is only used in a test at the start, in 64 bits. It is compared with a length, with 2^32 - 1 if a number is to be computed in 32 bits, or with the largest number of steps of an inner loop. Every argument and length in it is at most 2^30 there. Otherwise the thread runs the checked version.
- With each bound goes a number that it cannot exceed. Where these numbers could wrap in a sum or product, there is no bound. So the text of a bound never wraps, except in `n - 1` for `n = 0`. Then the loop has no iterations and the access does not happen.
- Where a rule gives no bound, the access keeps its test.
- A name that changes has no bound, and no comparison with it is remembered. Only its range between two numbers follows its assignments. What a condition shows ends with its branch or loop.

**Upper bounds**

| Expression | Bound, and why a wrapped value cannot lie above it | New | Loops |
| --- | --- | --- | --- |
| Literal, `a.len` | Itself | `a.len` | `fixedPlaces`, `lengthAsIndex` |
| `u64` argument | Itself. It is tested to be at most 2^30 | Yes | `offset`, `awayFixed` |
| `j` in `for j in s..e` | Bound of `e`, less one. `j` counts up from `s` and stops before `e`, so it cannot wrap | No | `inner`, `triangle`, `lessAsEnd`, `sumAsEnd` |
| Name that is never assigned again | Bound of its value. No name in that value may change either | Yes | `remainder`, `changedEnd` |
| `x + y`, `x * y`, `x << literal` | Sum or product of the bounds. Wrapping only makes the result smaller | `<<` | `stride`, `strideFixed`, `sumAsIndex`. The numbers in `productWithLargeNumber` and `shiftAsIndex` could wrap, so these keep their tests |
| `x - y` | Bound of `x`, less a lower bound of `y`. A difference that wraps is large, so this needs `x >= y`. Either the ranges show it, or a test at the start compares a lower bound of `x` with the bound of `y`. Under a condition there is no such test and no bound | Yes | `away`, `fromEnd`, `beforeStart`. `window` and `lessThenSum` keep their tests |
| `x / y` | Bound of `x`, divided by `y` if that is a literal, or else by a lower bound of `y`. A test at the start refuses a lower bound of zero before anything is divided by it. The division itself uses `vela_divide` with the hidden zero, like all others. Under a condition there is no such test, and the bound is that of `x` | Variable `y` | `halves`, `flatRows`, `flatProduct`, `rowsByCall`, `rowsOfLength`, `rowsOfNumber`. `rowsOfSum` and `rowsInBranch` are not divided |
| `x % y` | Bound of `y`, less one. If `y` may be zero, `max(y, 1) - 1`, see below | Variable `y` | `rest`, `restOfLength`, `zeroDivisor` |
| `x & y` | Bound of either side | No | `mask`, `maskOnTheLeft` |
| `popcount(x)` | 64 | No | `ones` |
| `x >> literal` | Bound of `x`, shifted. A count takes its lower 6 bits, as in Vela | No | `halvesShifted` |
| `u64(x)`, `u32(x)` | Bound of `x`. What `u32` cuts off only makes it smaller | No | `shortLarge` |
| `x` after `x < y` | Bound of `y`, less one. `x` is the same expression over names that do not change, so a wrapped sum has the same value in the comparison and in the index | Yes | `limits`, `changedName`. `sumThenParts` keeps its tests |
| Call of a function | The highest bound of all values that it returns. A function with a loop has none | Yes | `edge`, `picked`, `sumInFunction` |

**Lower bounds**, which differences and quotients need

| Expression | Bound, and why a wrapped value cannot lie below it | New | Loops |
| --- | --- | --- | --- |
| Literal, `a.len`, `u64` argument, name that is never assigned again | Itself, or that of its value | Yes | `lengthAway`, `awayFixed` |
| `x + y` | None. This was a mistake: `x + p < a.len` says that the sum is small, but not that `x` and `p` are. A sum that wrapped lies below both | | `sumThenLeft` and the nine after it |
| Everything else | The lower end of its range, see below. If a difference needs a `u64` argument to be at least some number, the start tests that too, and the range of the argument begins there | Yes | `lessSum`, `awayFixed` |

**Ranges between two numbers**

[range_test.py](range_test.py) tries each arithmetic rule with every pair of ranges between numbers where a type or a rule changes, and looks for a result outside.

| Rule | Why a wrapped value cannot lie outside | New |
| --- | --- | --- |
| `+`, `*`, `<<` without sign | Only if the two upper ends do not wrap. Otherwise every number of the type is possible | Lower ends, `<<` |
| `-` without sign | Only if the lowest `x` is at least the highest `y`, or if the program has just compared the two | Yes |
| `/`, `%`, `&`, `|`, `^`, `>>` without sign | They never wrap. A divisor whose range contains zero also gives zero | `/` and `%` by a variable, lower ends |
| `+`, `-` with sign | Only if both sides lie within 2^61 of zero | Yes |
| `*` with sign | Only if both sides fit into 32 bits | Yes |
| `/` with sign | No further from zero than `x`. The smallest `i64` divided by -1 wraps to itself, which is inside | Yes |
| Other operations with sign | Every number of the type | |
| `u64` and `i64` of each other | Only if no number in the range has the top bit | Yes |
| `u32(x)` | The range of `x` if all of it fits. Otherwise every `u32`, see below | Lower end |
| After a comparison with a variable | That side of its range moves. Nothing is concluded about the parts of a sum | Yes |
| A variable with `t = t + x` in a loop | The steps of all iterations, added up in `i64`. An inner loop has at most 2^24 iterations, or 2^16 if the sum needs it, tested at the start. Each step has to lie within 2^61 of zero, and the product of steps and iterations below 2^60. Otherwise every number of the type. A loop that stops early has made fewer of these steps, which is inside | Yes |
| A variable that a `while` changes | Every number of its type, also after the loop. The condition does not count, because the loop may have stopped for another reason | |
| Element of a `u8[]` or a string | 0 to 255 | No |
| Parameter and result of a function | All arguments and all returned values together | Yes |
| `i64` argument | Within 2^20 of zero, tested at the start | Yes |
| `i64` from a `u64[]` that should be small | Within 2^16 of zero, tested at the load, see below | Yes |

**A value whose check has failed**

A thread only reports a trap at the next store or loop. Until then it goes on with a value that should not exist, and may use it as an index. So every bound has to hold for that value as well. The checked version does not depend on this, because each of its loads tests its own index.

| Failed check | Value after it | Why it is inside the bound | Loops |
| --- | --- | --- | --- |
| Division by zero | 0 | The range of a quotient starts at zero if its divisor can be zero | `halves` |
| Remainder by zero | 0 | *Was lost:* the bound `k - 1` wraps for `k = 0`. In `a[(i % k) * w + w]` the thread read behind the array. Now it is `max(k, 1) - 1` | `zeroDivisor` |
| Byte above 255 | The whole number | *Was lost:* after `b[i] = w[i]` the store waits for the end of the thread, and `a[u64(b[i])]` used the number as it was. Now the lower 8 bits, as in memory | `byteReadBack` |
| `u32(x)` above 2^32 - 1 | The lower 32 bits | *Was lost:* they can lie below a number that `x` exceeds, and then `c - u32(x)` is larger than its bound. An access in a branch only relies on this if an earlier one has asked for the same bound. Now nothing is concluded | `narrowWithKnownBound` |
| Load outside of its array | 0 | The range of an element is that of its type, so any value of the type is inside. No rule needs the zero | `loadedThenUsed` |
| `i64` that should have been small | 0 | Zero lies within 2^16 of zero. The number itself may not | `nearThenUsed` |
| Empty budget, or a trap in a loop | The value of that moment | See the two rows about loops above | None, `afterTrappedLoop` and `afterLongLoop` keep their tests |

**A value that waits for its store**

Stores at the top level of a loop wait for the last test, and a later read of the same element gets the value directly. If the newest waiting store into the array has the same index expression, without variables that change, its value is the right one. Any other expression may name the same element, as `i` and `i + 0` do, or another one. Then all waiting stores happen first and the thread reads the array. The loops in [alias_program.vel](alias_program.vel) store to one element under two spellings.

## `f32` in the quick version

The quick version does the same `f32` operations as the checked one, in the same order. Only the tests differ. The checked version looks at every operand and result for a subnormal number or a NaN. The quick version needs this much:

- **Subnormal numbers.** A number from an array, an argument or a division has to be zero or at least 2^-51 in magnitude. `low` collects the smallest one, and the thread reads it before its first store. From there [ranges.vel](ranges.vel) follows two exponents through the arithmetic at compile time: a value that is not zero has at least the magnitude 2^least, and every value is a multiple of 2^grid. While no operand and no result lies below 2^-126, the device rounds as the CPU does. Where the exponents do not show this, the operand is tested at that place, against the same 2^-51.
- **NaN.** Its sign and payload differ on the device, so a store and `f32Bits` test for it. So does every comparison. Metal's compiler turns `x < y || x > y` into `x != y`, also in its safe mode, and a NaN makes only the second one true. Between these places a NaN stays a NaN and needs no test.

A thread whose numbers fail a test runs the checked version, which decides between the device and the CPU as before. After a store it can no longer start over, and a small number alone is no reason to leave the device. So a kernel that would have to test a number after a store has no quick version. Only the NaN in a later store sends the loop to the CPU, as it would in the checked version. Infinity fulfils every claim about exponents. It comes from the same operations as on the CPU.

| Operation | Why it needs no test of its own | Least and grid of the result | Kernels |
| --- | --- | --- | --- |
| Element or argument that is calculated with | It is the tested number | -51 and -74 | `load`, `widened` |
| Element that is only copied, `f32FromBits` | It stays a `uint`. No `f32` operation sees it | None | `copy`, `copyNegated` |
| `-x` | Changes only the sign, also of zero | Those of `x` | `negate` |
| `x * y` | The exact product is zero only if a factor is, and at least the product of both magnitudes. This has to be 2^-126 or more, so two tested numbers are enough and a third factor is tested again | Least: sum of both. Grid: sum of both, or least - 23 if that is higher, because 24 digits are left | `multiply`, `threeFactors` |
| `x + y`, `x - y` | Both are multiples of 2^grid, so the exact sum is too. It is zero or at least 2^grid, which has to be 2^-126 or more. Rounding drops lower digits only | The lower grid, twice | `add`, `subtract`, `squareOfDifference`, `productOfSums` |
| `x / y` | `y` is not subnormal, so `y == 0` finds exactly the zeros. The quotient is tested itself. A zero from an `x` that is not zero fails, because a flushed result looks the same | -51 and -74 | `divide` |
| `sqrt(x)` | Half the exponent, rounded down | Least: half. Grid: least - 23 | `root` |
| Number from an integer | Zero or at least 1, and a whole number | 0 and 0 | `integers` |
| Literal | Known. A kernel with a subnormal one has no quick version | Those of its digits | `literals` |
| One `f64` operation between `f32` numbers | The `f32` operation, see `float_through_f64`. Only the tests reach it so far, because [legal.vel](legal.vel) still refuses such a loop | As above | `throughDoubles` |
| Comparison | No operand is subnormal. An operand that is not a literal is tested for NaN | | `less`, `lessEqual`, `greater`, `greaterEqual`, `equal`, `notEqual`, `notLess`, `apart`, `notApart` |
| `u64(f64(x))`, `i64(f64(x))` | As in the table of values. A NaN gives 0 | | `toWord`, `toSigned` |
| `f32Bits(x)`, store | Tests for NaN, unless it is a copy | | `bits`, `square` |
| Variable that changes, result of a function | Each assignment has to keep 2^-126 for both, and is tested if the exponents do not show it. So every turn of a loop begins with that | -126 and -126 | `steps`, `fading` |
| Both ways of an `if` | The lower of both | The lower of both | `either` |

[range_test.py](range_test.py) runs the functions of `ranges.vel` on numbers that fulfil each pair of claims as tightly as possible, looks for a result outside on the CPU, and has to notice ten planted mistakes. `Reals` in [quick_test.py](quick_test.py) runs the kernels named here on the device with all pairs of numbers at an edge and compares the bits with the CPU. It does the same with formulas that a compiler likes to rewrite, such as `x < y || x > y` or `x - x`, and puts a mistake into at least one kernel of each row, for example `0 - x` for `-x`, and fails unless the result then differs.

## What the quick version of `f32` gains

That depends on how much of its time a loop waits for memory. These are the kernels of [bench/gpu/matrix](../../../../bench/gpu/matrix) on an M4 Pro with macOS 27.2, as device time in milliseconds without and with the quick version. Each number is the median of 4 to 12 processes, which ran in turns, and of the second half of their 50 to 800 repetitions:

| Kernel | Size | Checked | Quick | Gain |
| --- | --- | --- | --- | --- |
| `product` | 256 | 0.382 | 0.089 | 4.29 |
| `product` | 512 | 2.906 | 0.636 | 4.57 |
| `product` | 1,024 | 23.126 | 5.029 | 4.60 |
| `timesVector` | 1,024 | 0.204 | 0.093 | 2.21 |
| `timesVector` | 2,048 | 0.412 | 0.196 | 2.11 |
| `scaleAdd` | 1,048,576 | 0.058 | 0.052 | 1.11 |
| `scaleAdd` | 8,388,608 | 0.477 | 0.479 | 0.99 |
| `multiply` | 1,048,576 | 0.025 | 0.023 | 1.08 |
| `multiply` | 8,388,608 | 0.416 | 0.420 | 0.99 |
| `transpose` | 1,024 | 0.022 | 0.021 | 1.08 |
| `transpose` | 2,048 | 0.132 | 0.133 | 0.99 |

Short processes swing much more, because the GPU changes its clock. In one series of 30 pairs with 30 repetitions each, `multiply` with 8,388,608 elements took a third longer with the quick version, although the fastest runs of both were equal. So 100 new pairs of `multiply` and 36 of `scaleAdd` recorded the clock. For `multiply`, the slowest process of each version ran at 681 and 536 MHz on average and the fastest one at 908 and 789 MHz:

| Kernel | Size | Checked | Quick | Quick / checked, time | Time and clock multiplied |
| --- | --- | --- | --- | --- | --- |
| `multiply` | 8,388,608 | 0.422 | 0.426 | 1.009 | 1.004 |
| `scaleAdd` | 8,388,608 | 0.450 | 0.449 | 0.999 | 0.990 |

An earlier series does not count, because random kernels ran on the same GPU meanwhile. It gave 1.170 for `multiply`, and 0.983 with the clock.

The longer source costs nothing that could be measured. The first start of the matrix example took 95 instead of 97 ms with an empty shader cache, and 39 instead of 40 ms with a filled one, as the median of 20 starts.

## Divisions that Metal's compiler gets wrong

Metal's compiler makes two mistakes with `/` and `%` of integers. All numbers here are from an M4 Pro with macOS 27.2.

It gets `C / x` and `C % x` wrong if it knows `C`, divides in 32 bits, and `C` lies just below 2^32. This holds for each `C` from 2^32 - 1 down to 2^32 - 24 and for some down to about 2^32 - 129: `4294967295u / 3` with the 3 from a buffer gives 3579139454. A division of `ulong` or `long` is affected too if the compiler sees that both numbers fit in 32 bits. It also learns `C` from a variable, a sum or a function, so the spelling in the program says nothing. Right in every case tried are `x / C` and `x % C`, other constants, a `C` from a buffer, and divisions in 64 bits. Safe math and precise functions do not help, and a shape of code that is right on this Mac was wrong on a virtual one of GitHub.

It also forgets a test for zero. In `a / (a / b)` the shader tests `b`, and only then divides by it. The compiler divides early, concludes that `b` cannot be zero, and drops the test. So the trap word stayed 0 and the device returned a number where the CPU stops. The same happens with `%` in either place and with a constant as the inner dividend, in `uint`, `ulong` and `long`. No case was found where the program itself asks whether `b` is zero.

So a division must not see a number that the rest of the kernel knows. The helpers test `b` and then calculate `(a ^ zero) / (b ^ zero)`. Here `zero` is a word of its own behind the last argument. The bridge always writes 0 there, and nothing else in a kernel reads it, so the compiler cannot learn its value. Every number that a kernel also uses for something else can become known. `zero` was first the highest bit of an array's length. Inside of `if x.len == 8192` the compiler knew it and made the first mistake again. The difference of the loop's two limits would be known if the tests at the start of the quick version compared both with the same number. No wrong result was seen with it. `zero` is a `uint`, so the upper half of a `ulong` stays as it was, and a division of small numbers stays one of 32 bits. Functions get `zero` as their last argument. The shader writes a plain `/` or `%` only before a literal: an unknown dividend is no problem then, and a known one leaves nothing to divide on the device. Hiding `b` already before the test would not help, because the test would look at the hidden number too.

[divide_test.py](divide_test.py) divides the constants from 2^32 - 1 down to 2^32 - 300 in all three types, nests divisions in each other with zeros in every place, divides in branches that ask for lengths, limits and positions, and looks for a division that is not hidden. [constant_test.py](constant_test.py) compares complete programs with their ordinary build. It puts a division in 38 different places of a program, and constants near powers of two on both sides of each operator.

## Sums over loop counters in 64 bits

Metal's optimizer replaces a loop that adds up its counter by the formula `n * (n - 1) / 2`. The product needs one bit more than the type, so for 64-bit values the intermediate code contains a multiplication of 65 bits. `xcrun metal -O2 -S -emit-llvm` shows it as `mul i65`. The library still compiles. Creating the pipeline then ends the compiler service with a fatal error in LLVM's code generator, macOS saves a crash report, and the kernel cannot run. For 32-bit values the product has 33 bits, which works.

The same happens in these shapes, where `j` counts a loop and `k` does not change in it:

- `t = t + j` and `t = t - j` for a local `u64` or `i64`, also if `t` is part of a longer sum
- `t = t + j * k`, where `k` may be an argument or an element such as `a[i]`
- `out[i] = out[i] + j`, because the element stays in a register during the loop
- a name that follows the counter, as in `x = j * 2` and `t = t + x`, or a counter of its own, as in `c = c + 1` and `t = t + c`

`sums` in [facts.vel](facts.vel) finds them by their form. It treats loop variables as counters, and every name whose assignment reads a counter or the name itself. Inside a loop, each assignment to a 64-bit name and each store to a `u64[]` whose value reads a counter is marked. A counter inside an index does not count, because the loaded value follows no formula. The shader wraps a marked value in `vela_apart`, which takes the number apart into two halves of 32 bits and puts it together again. The optimizer does not see through that, so the sum stays a loop. The rule marks more than necessary, for example a plain copy of a counter. It does not cover sums that Metal's compiler could build without such an assignment, and none are known.

A sum cannot be in a field of a record, because the planner refuses kernels that assign one. A field can be a factor. The class `Sums` in [shader_test.py](shader_test.py) runs every shape on the device and compares it with the CPU.

## Subtractions in an address

Metal's compiler gets some addresses wrong if the index subtracts something. In a loop, `w[(n - 1ul) - ulong(j)]` with `uint j` loads another element or zero. The value alone, without the access, is always right. On an M4 Pro with macOS 27.2, two thirds of 100,000 threads were wrong in one small kernel, and stores of bytes missed their place. No bounds check notices that, because the test sees the right index. In our own kernels, only elements of one byte went wrong. In some written by hand, atomic additions to `uint` and `ulong` did too. Misplaced bytes land exactly 4 GiB too far, possibly outside of the array. So the compiler probably adds `0u - j` as 32 bits without a sign. Nobody has looked at the machine code.

The counter need not have 32 bits, and no loop is necessary. Of 292 small kernels with bytes, 63 were wrong. Among them were some with `ulong j`, and `w[(len - 1ul) - ulong(at)]` with the position of the thread, if an early `return` tested the length before. Negations, `~j + 1` and products with 2^64 - 1 failed as well. All 24 forward indices were right.

It does not help to put `vela_apart` around the index, to give it a name or to calculate it as an `int`. Writing `^ zero` behind it does help, with the word that the compiler does not know. So the shader never shows an address how its index was calculated, whatever the form and the size of the element:

- Both versions write `^ zero` behind every index except a literal, also in loops over arrays and for updates of shared elements.
- This includes the indices that the quick version calculates in 32 bits. In an inner loop, `x[(a[i] & 7) + ((a[i] & 4095) + 500 - (i % 9 ^ 1))]` loaded the wrong byte where `a[i] & 4095` was less than `i % 9 ^ 1`. Nothing wraps there. The compiler probably adds the 500 last, and what it has before that is below zero.
- Cutting an index to 32 bits after its check is not enough. In `w[i] % 5000 - (90 - i % 9) + 900` the compiler knows that the cut changes nothing, drops it, and loads from the wrong address again.

The guard has a price, and only indices in 32 bits pay it. At a size of 1,024 on an M4 Pro, `sobel` became 9% slower, `productWords` 7% and `convolve` 6%. `blurColumns` lost 2 to 3%, and the other loops of the benchmarks at most 1%. Two ways to save it are not safe:

- **No guard for a counter, or a counter plus a literal.** Such an index subtracts nothing. But the compiler knows how the counter runs and may count from the end of the loop, and then a part of the address is below zero after all. Nobody has seen that happen to such an index, but nothing rules it out, and a test that finds no mistake is no proof.
- **`a[int(i)]` instead of `a[i ^ zero]`.** Every index of the quick version is below 2^30, so a part below zero would do no harm in an `int`. But the complete program of [address_test.py](address_test.py) gave wrong results with it.

[undefined.py](undefined.py) reads each generated text and refuses any other address. [address_test.py](address_test.py) runs fifteen forms with three counters as loads and stores in both versions, and shows the fault without the guard. A random program of [quick_test.py](quick_test.py) found it.

## Signed divisions by a power of two

Metal's compiler leaves `t / 256l` as a real division, while it makes a shift of `t / 256ul`. So the shader writes shifts itself for `/` and `%` of `i64` by the literals from 2 to 2^62. `vela_shift_divide` adds the divisor less one to a negative number and shifts, which rounds towards zero like the CPU. `vela_shift_remainder` takes the low bits of the same sum and subtracts what was added. The sum cannot overflow, because only negative numbers get one.

Each row is one operation and an addition on an M4 Pro, in nanoseconds, in chains of 4,096 threads with numbers of 64 bits:

| Operation | Real division | Shifts |
| --- | --- | --- |
| `t / 2` | 3,300 | 43 |
| `t / 256` | 2,970 | 54 |
| `t % 256` | 2,930 | 32 |

A division by 1 or -1 costs nothing. Negative powers stay real divisions, and so does a divisor with a name, as in `m = 4096`, because the helpers hide it. File constants are literals here. In the quick version, a dividend and a divisor that fit in 32 bits are divided as `int`. [divide_test.py](divide_test.py) compares every power of both signs with the CPU in both versions. It does the same for dividends of which the compiler knows a range, a sign or some bits, for constants on the left, and for results that go into an index, a branch or another division.

## Several Metal libraries

Metal reads the text of a library on a single core, and it compiles several libraries side by side. So [libraries.vel](libraries.vel) divides the source of a program into up to four, one for each 6,000 bytes, and the bridge compiles them at the same time and then all kernels side by side as before. Each library has the helpers and one or more kernels, with the functions that they call. This shortens the first start of a program on a Mac, before Metal's shader cache knows it.

Whole processes through the bridge on an M4 Pro, in milliseconds, as the median of 12 starts with the lowest and the highest:

| Program | Cache | One library | Up to four |
| --- | --- | --- | --- |
| Image, `sobel` | empty | 139.8 (132.4 to 153.4) | 99.1 (95.8 to 112.5) |
| Particles, `tumble` | empty | 119.5 (114.3 to 123.6) | 93.7 (91.4 to 96.2) |
| Matrix, `product` | empty | 106.3 (102.0 to 111.7) | 91.3 (88.4 to 93.3) |
| Image, `sobel` | filled | 23.7 (21.1 to 28.5) | 23.0 (21.4 to 26.7) |
| Particles, `tumble` | filled | 23.8 (20.6 to 706.6) | 23.1 (21.5 to 25.5) |
| Matrix, `product` | filled | 32.4 (30.9 to 38.5) | 33.2 (30.9 to 37.8) |

With a filled cache, the differences are smaller than the spread. A small program without the bridge also tried one library for each kernel. That was 7 ms faster than four for the image program, 4 ms faster for the particles and 5 ms slower for the matrices, and it needs up to four times as much work on all cores. Four in a row took 43 to 71 ms longer than one. `shouldMaximizeConcurrentCompilation` changed nothing.

An error in one library refuses every kernel, as with a single one, and names the line of the whole source. [libraries_test.py](libraries_test.py) checks that, and that each library has all that its kernels need.
