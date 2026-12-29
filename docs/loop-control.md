# Loop control

`break` leaves the innermost `for` or `while` loop. `continue` skips the rest of the current step. Both are statements of their own and take no label or value.

```vela
fn firstWord(s: string) -> u64 {
    at = 0
    for c in s {
        if c == ' ' { break }
        at = at + 1
    }
    return at
}

fn oddTotal(n: u64) -> u64 {
    total = 0
    for i in 0..n {
        if i & 1 == 0 { continue }
        total = total + i
    }
    return total
}
```

## Where each one goes

- In `for i in a..b` and `for x in v`, `continue` advances to the next index or element. The bound is read once before the first step, as for any range loop, so reassigning its variable in the body changes nothing.
- In `while`, `continue` evaluates the condition again. Advance the state that the condition reads before `continue`, or the loop repeats the same step.
- In nested loops, each statement targets the closest loop around it. To leave several loops at once, return from a helper function.
- A closure body is a separate function. A `break` or `continue` inside it cannot reach a loop in the function that created the closure.

## Cleanup

Each jump releases every string, buffer, vector, dictionary and checked result declared since the start of the loop body, newest first, as the end of each block it leaves would. Values declared before the loop stay alive. A `for mut` loop over a buffer or vector restores the collection's ordinary binding after the loop, whichever way it ends. `packages/vela/tests/loop_control.py` checks this with an allocator that fails on a leak, a double free or a use after free.

## Diagnostics

| Code | Cause |
| --- | --- |
| `outside_loop` | `break` or `continue` appears outside any loop, including in a closure body. |
| `unreachable` | A statement follows `break` or `continue` in the same block. The message names the jump. |
| `syntax_error` | `break` and `continue` are reserved and cannot name a local, parameter or function. |

## Code generation

A loop whose body contains its own `break` or `continue` keeps its ordinary form: the counted loop runs each step in order and checks the bound after every step. The compiler skips the rewrites that summarize, unroll, vectorize or reorder steps, because those transformations assume every step runs to its end. Loops without either statement compile exactly as before, and a nested loop's jumps do not affect the loop around it. `vela explain` reports such a loop without counted-loop advice.

Both parsers write `BREAK` (45) and `CONTINUE` (46) nodes without operands. `bootstrap/statement_cases.py` compares their trees and diagnostics.
