# Missed optimizations

`vela explain` lists places where the optimizer gave up, the reason, and a source change that lets it continue. It is meant for a loop you already know is slow. It never runs or changes the program.

```vela
fn isLetter(c: u64) -> bool { return c >= 'a' && c <= 'z' }

fn checksum(data: u8[]) -> u64 {
    h = 7
    for i in 0..data.len { h = (h * 31) ^ data[i] }
    return h
}

fn main() {
    data = heap(1000)
    for i in 0..data.len { data[i] = 97 + (i * 7) % 40 }
    letters = 0
    for x in data { if isLetter(x) { letters = letters + 1 } }
    print(checksum(data))
    print(letters)
}
```

Save this as `report.vel` and run `./vela explain report.vel`.

```text
report.vel:13:24  [call_not_inlined] isLetter is small but stays a call: the inliner does not take a helper with && (loop depth 1)
                  try: in isLetter, write `if !(c >= 'a') { return false }` and `return c <= 'z'` in place of `return c >= 'a' && c <= 'z'`
report.vel:5:48  [bounds_check] data[i] is checked on every pass, although i always stays below data.len (loop depth 1)
                 try: write `for x in data` in place of `for i in 0..data.len` and x in place of data[i]
Static information from the optimizer, not a profile. Measure before and after a change.
```

The compiler does not know how often a loop runs. Remarks are ordered by loop depth, including the loops around calls to the function, and then by code in the order of the table below. At most 12 are shown, followed by the number left out. A program is searched from `main`. In a library every function counts. Bundled packages are skipped because you cannot edit them.

## Remarks

| Code | What the compiler left in the loop | Change |
| --- | --- | --- |
| `text_growth` | Adding to a string copies all of it | Collect the pieces in a `stringVector` and call `joinText` once |
| `allocation` | A buffer or vector is allocated and freed on every pass | Create it once before the loop. Clear a vector, or zero a buffer, where it was created |
| `vector_loop` | An indexed read or write hides a vector or bulk form | Walk the buffer with `for x in data` |
| `while_loop` | The loop passes only read `for` loops | Count with `for k in 0..n` |
| `constant_variable` | A constant held in a variable reaches a divisor or a loop pass as an unknown number | Write the number in the loop, or declare the name as a top-level `const` |
| `power_of_two` | `% 8` hides a repeating pattern that `& 7` shows | Write `(i & 7)`. Keep the parentheses, because `&` binds looser than `%`, `*` and `+` |
| `call_not_inlined` | A small helper stays a call. The reason names the rule it breaks | Restate the helper, or write its body in the loop by hand |
| `repeated_read` | The same checked element is read on every pass | Read it into a local before the loop |
| `bounds_check` | A check stays although the loop could walk the buffer | Walk the buffer with `for x in data` |

A suggestion is an exact edit. It quotes the source to replace, and any new name in it is unused in that function. Make every part of the edit, including a line to drop or to add after the loop. When the text around a loop does not have the shape that the change needs, such as a growing string that is also reset or read inside the loop, there is no remark.

Each reason comes from the pass that refused. Before a remark names a faster form, the compiler applies the change to its own copy of the loop and asks that pass again. No remark means that no pass refused something a source change is known to lift. It does not mean that the loop is optimal.

A change can still cost more than it saves. A short loop may not repay a new vector, and a value kept in a register can push out another one.

## Changes that affect results

An edit marked `same_results` keeps every result if you make it exactly as written. The others need a decision, and their text says why:

- `bounds_check` and `vector_loop` with an end other than `data.len`. The suggestion starts with `if n is always data.len`. Walking the buffer is only the same loop when both lengths are equal.
- `repeated_read`. A read before the loop runs even if no pass would have read it, so a bad index can stop the program.
- `allocation` with a size that is not a literal. The size is checked even if the loop never runs.
- `call_not_inlined` when the change is a rewrite by hand. The compiler cannot check it, so compare the results yourself.

## JSON

`./vela explain report.vel --json` prints one object. A program that does not compile gives the same diagnostic as `vela check --json`.

- `ok`, `file`, `static` (always `true`) and `notice`.
- `remarks`, in the order above. Each has `code`, `file`, `line`, `column`, `function`, `loop_depth`, `reason`, `suggestion` and `same_results`. Lines and columns start at one. `same_results` is `true` only for an exact edit that keeps every result, and `false` for the changes listed in the previous section.
- `omitted`, the number of remarks beyond the first 12.

JSON keeps file names exactly as they are. The text report replaces control characters and hidden marks in a name with `�`, so that a file cannot steer your terminal. Neither quotes source that holds such characters.

Match on `code`. The names are stable, while the wording of `reason` and `suggestion` can improve. A useful loop for a coding agent is to run `explain`, make one change, confirm that the remark is gone, run the tests and then measure.
