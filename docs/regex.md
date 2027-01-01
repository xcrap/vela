# Regular expressions

`import regex` searches byte buffers. The time for a search grows linearly with the input for every pattern. There is no backtracking, so a pattern such as `(a*)*b` cannot hang a program. `matches`, `find` and the line calls read the input a fixed number of times at most. Going through all matches can take longer. See [Limits](#limits).

```vela
import regex

fn main() {
    p = regex.compile("user=([a-z]+)")?
    data = readBlob("users.txt")?

    hit = regex.find(p, data, 0)
    while hit.found {
        print(text(hit.start) + " to " + text(hit.end))
        hit = regex.find(p, data, hit.end)
    }

    spans = vector()
    print(regex.lines(p, data, mut spans))
}
```

If `users.txt` holds the lines `id=1 user=ana`, `id=2` and `id=3 user=rui`, this prints `5 to 13`, `24 to 32` and `2`.

## Functions

| Call | Result |
| --- | --- |
| `compile(pattern)` | `Result<Pattern>`. Compile once and pass the pattern to the other calls. |
| `matches(p, data)` | Whether the pattern matches anywhere. Stops at the first proof. |
| `find(p, data, start)` | The first `Match` that begins at `start` or later, with `start`, `end` and `found`. |
| `count(p, data)` | The number of matches that do not overlap. |
| `line(p, data, start)` | The bounds of the first matching line, without its LF. `start` must be where a line starts. |
| `countLines(p, data)` | The number of matching lines. |
| `lines(p, data, mut spans)` | Appends the start and end of each matching line to a vector and returns their number. |

Without a match, `found` is false and both offsets equal `data.len`. `find` looks at the byte before `start` for `^` and `\b`, so it gives the same answer as a search of the whole buffer. If a pattern can match empty text, move `start` forward by one after an empty match, or the loop above will not end.

Of all matches, the search picks the one that begins first. Among those it follows the order of the pattern like Perl and Rust, so `a|ab` finds `a` in `ab`. It does not look for the longest alternative. Groups only group and there are no captures.

The line calls treat each line as its own text. `^` and `$` hold at its ends and no match crosses an LF. A final LF does not begin another line.

## Large files and pipes

`fs.nextBlock` fills a buffer with whole lines, and `lines` searches one such block. This program prints the matching lines of a file of any size in constant space. Pass `/dev/stdin` to read a pipe.

```vela
import fs
import regex

fn main() {
    p = regex.compile(arg(1))?
    buffer = heap(1_048_576)
    place = array(3)
    out = byteVector()
    while true {
        n = fs.nextBlock(arg(2), mut buffer, mut place)?
        if n == 0 { break }
        spans = vector()
        for i in 0..regex.lines(p, view(buffer, 0, n), mut spans) {
            fs.put(mut out, view(buffer, spans[2 * i], spans[2 * i + 1] - spans[2 * i]))
            push(mut out, '\n')
        }
        fs.drain(mut out, 65536)?
    }
    fs.drain(mut out, 0)?
}
```

A line that does not fit the buffer is an error. A pattern cannot be captured by a closure, so `fs.blocks` and `fs.lines` cannot pass one to their handler. See [streams](streams.md).

## Syntax

- `.` is any byte except LF. `[a-z_]`, `[^0-9]` and `[[:alpha:]]` are classes.
- `\d`, `\w` and `\s` are ASCII digits, word bytes and white space. `\D`, `\W` and `\S` are all other bytes.
- `x|y`, `(x)` and `(?:x)` choose and group.
- `*`, `+`, `?`, `{3}`, `{3,}`, `{,5}` and `{3,5}` repeat. Add `?` to prefer fewer repeats.
- `^` and `$` are the two ends of the text. Unlike in Perl, `$` does not hold before a final LF. `\A` and `\z` are always the ends of the text.
- `\b` is a word boundary and `\B` is any other place.
- `\n`, `\t`, `\x41` and `\x{41}` name a byte. Put `\` before an operator to match it as text, including `{`.
- `(?i)` ignores ASCII case, `(?m)` lets `^` and `$` hold at each line and `(?s)` lets `.` match LF. `(?i:x)` limits a flag to a group and `(?-i)` turns it off.

## Text outside ASCII

A search works on bytes and accepts any data, including invalid UTF-8. A character such as `é` in a pattern stands for all of its UTF-8 bytes, and `é+` repeats the whole character. `.` and negated classes match one byte, so they can stop inside a character. Brackets hold single bytes, and `[é]` is an error. Write `(?:é|è)` instead. Word bytes, digits and case rules are ASCII only.

## Limits

`compile` returns a failure with the reason and the byte offset for an invalid pattern. It also refuses a pattern over 16,384 bytes, a program over 8,192 instructions, a repeat count over 1,000 and groups more than 128 deep. Backreferences, named groups and look-around are not supported.

Most patterns get a complete table when they are compiled. If that table would pass 65,536 entries, each search builds the rows it needs in a table of that size. When the rows do not fit, the search continues without a table. It is slower then, but still linear.

`count` and a loop over `find` begin a new search after each match. A pattern that reads far ahead and then settles for a short match can therefore take quadratic time over all matches. For `a[^z]*z|a` on 80,000 times the letter `a`, a loop over `find` used 1.1 seconds of CPU time on an Apple M4 Pro, four times as much as for 40,000. `count` used 9 milliseconds, because it remembers where earlier searches read on in vain. It only does so for patterns that have a complete table and cannot match the empty text. Patterns such as `a(a{40})*z|a`, which can be in many states at the same offset, gain less.

The search looks for byte sequences that every match must contain and only examines the places or lines that have one. On Apple silicon the scanning loops use NEON. Every other target runs the same search in Vela and gives the same answers.
