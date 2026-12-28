The program in this folder reads a settings file. `./app FILE KEY...` prints the value of each `KEY` on a line of its own, in the order of the arguments. Users report these problems:

- `url = http://host/?a=b` is printed as `http://host/?a`.
- If a key is set twice, changing the second line has no effect.
- After a section header with spaces, such as `[ server ]`, the keys of that section cannot be found.

Find the causes and fix them. This is how the program should behave:

- Spaces and tabs at the start and end of each line are ignored. Empty lines and lines that start with `#` are ignored. A `#` anywhere else has no special meaning.
- `[name]` starts a section. Spaces and tabs around the name are ignored. A section applies until the next header. `[]` returns to the top level.
- Any other line has the form `key = value`. The key ends at the first `=`. Spaces and tabs around the key and the value are ignored. The value may be empty.
- A key in the section `server` is looked up as `server.key`. A key at the top level is looked up by its name alone.
- If a key is set more than once, the last value applies.
- Names are case-sensitive. The last line may end without a line break.

It is an error if the program receives fewer than two arguments, if `FILE` cannot be read, if a header has no `]` at the end of the line, or if another line has no `=` or an empty key. For a bad line, the message must contain `line N`, where `N` is the number of the first bad line, counting every line from 1. It is also an error if a requested key is not set. The message must then contain the key. A program that finds an error prints nothing to standard output, even if other keys were found.
