# Vela for coding agents

The agent tools use the compiler's checked declarations. They can inspect a project without running its `main()`. The CLI works by itself. A local Model Context Protocol (MCP) server exposes the same information to clients that support tools over stdio.

## Teach an agent the language

Models have seen very little Vela. [The primer](../docs/primer.md) is one page about what differs from Rust, Go and Python. Add it to the instructions of a project that uses Vela.

```sh
./vela primer >> AGENTS.md
```

The [test](../packages/vela/tests/primer.py) compiles every example on the page and checks that each wrong example fails with the stated error code.

## Brief an agent on one file

```sh
./vela brief examples/islands/places.vel
```

```text
# examples/islands/places.vel
struct Island { name: string, height: u64 }  // line 1
  used by main (examples/islands/main.vel:3), describe
fn describe(island: Island) -> string  // line 6
  used by main (examples/islands/main.vel:3)
fn distinctBytes(label: string) -> u64  // line 11. Count distinct UTF-8 bytes in a label. Each byte value has one slot.
  used by main (examples/islands/main.vel:3)
```

A brief is the smallest context for a correct edit. It lists the file's own declarations with their callers, then the public declarations of each direct import, starting with the ones the file already uses. Indirect imports appear only for the types that a listed signature leads to, including an enum inside a record. For the [HTTP protocol example](https://github.com/xcrap/vela-http/blob/main/examples/protocol.vel) the brief is under 3 KB. The complete map of the same program is over 900 KB.

- Callers come from the file itself, from the files beside it that import it and from packages in the same project. For a package entry at `packages/name/name.vel`, run the command from the project root to find callers beside `packages/` and in other packages. An importer that cannot be read or does not check is named, because its calls are unknown. So is the number of importers left unread after 32 programs. Links are skipped. Use `--entry main.vel` to take callers from one program. A package that imports other packages needs it.
- `--symbol grid.right` shows one declaration, what it uses and who calls it, from the same files as above. For a bundled module such as `http`, only the calls in this program are listed.
- `--module http` shows all public signatures of one module. A module with many unused public declarations otherwise lists only their names. The brief ends with the command to ask for more.
- `--json` returns the same content as an object. Each entry in `sections` has a `kind`: `declarations`, `used`, `available`, `types`, `symbol` or `uses`.

Vela has no visibility keyword. Every declaration in a module counts as public unless the module names its public ones in a comment, with an optional label for each group. Continue a list with three spaces after `//`. Leave a blank line before the first declaration.

```vela
// Public client: get, post, Request,
//   send
// Public text: encode, decode
```

A brief counts the remaining declarations as internal. They stay callable, and `--symbol` and `map` still show them. Records and enums that a public signature leads to are included without being listed.

## Inspect a project from a terminal

```sh
./vela check examples/pixels.vel --json
./vela map examples/pixels.vel
./vela map examples/pixels.vel --json
./vela map examples/pixels.vel --json --symbol invert
```

Check returns every independent error, as described under [errors and fixes](#errors-and-fixes). A successful map includes every reachable module and every declaration, including uncalled functions. Errors in imported files point to their own source locations.

- `modules` lists each module's name, file and direct imports.
- `symbols` gives the declaration name, kind, file, one-based line and column, signature and typed parameters or fields. Function results appear in `returns`. An enum lists its `cases`. A constant has a `type` and its computed `value` as text. A string value stops after 240 characters and then gives its full length.
- `calls` lists user functions, struct constructors and enum conversions such as `Loan(n)` invoked directly. `callers` is the reverse relation. Built-in operations are in `builtins`.
- `types` lists the structs named in parameter, return and field types and every enum a declaration uses, including one that only appears in a `match`. `constants` lists the constants a declaration uses. `used_by` is the reverse of both relations.

Select part of a large map with `--module NAME` or `--symbol NAME`. A symbol comes with an `impact` list of every direct and indirect caller or type user. With `--json` you can add `--limit BYTES`. A whole program then returns modules while they fit, starting with the entry, and lists the others in `omitted` with their symbol counts. A module returns the declarations that fit, a `total` and a `next` number to pass as `--offset`. With a limit, relations and impact stop at 400 names each and report their totals.

Names are unqualified within the entry file. Imports use names such as `geometry.Point`. Calls come from the syntax tree before optimization. A conditional call counts even if its branch never executes.

## Errors and fixes

`check` continues after an error and lists up to 20 of them, by file and position. It stays quiet about what follows from an earlier error, such as uses of a name whose value has no known type. `run`, `build`, `asm` and `map` report the same list when a program does not check.

```text
$ ./vela check four.vel
four.vel:6:5 [syntax_error] Vela declares and assigns a local the same way: size = 16
      let size = 16
      ^
  fix: remove "let "
four.vel:8:10 [borrow_mode] add mut for parameter 'data'
      fill(buffer)
           ^
  fix: insert "mut "
four.vel:11:11 [unknown_name] undefined name 'totl'
      print(totl)
            ^
  hint: Check the declaration, spelling and enclosing block.
3 errors, 2 with an exact fix. Preview: vela fix four.vel
```

With `--json`, the fields at the top level describe the error that the compiler met first. `diagnostics` holds all of them, including that one.

```json
{"file":"four.vel","line":8,"column":10,"code":"borrow_mode","message":"add mut for parameter 'data'","fix":{"remove":0,"insert":"mut "}}
```

- `code` is stable. `message` can change.
- `fix` appears only when one edit is clearly right. At the error's line and column, remove `remove` characters and insert `insert`. If the edit belongs somewhere else, `fix` has its own `line` and `column`. All positions refer to the file as it is now, so apply the last one first.
- `hint` gives advice when the edit depends on what you meant.
- `omitted` counts errors beyond the first 20. Repeats of the same correction are left out first.

`vela fix FILE` prints the exact fixes in the entry and its imports as a diff and changes nothing. Add `--write` to apply them. The command then lists what still needs a decision. It exits with status 0 if the program checks after the fixes and 1 otherwise. It writes only to `.vel` files beside the entry and in its `packages/` folder. It writes either every file or none. A linked entry, a file that changed during the check, a read-only file and a file with a second hard link are refused, and the message says that nothing was changed.

A fix is exact only if the corrected program cannot check and mean something else. Everything else is a hint and is never written. Fixes cover missing or extra `mut` at a call, a missing `move`, `?` or `return` and a missing import. They also cover habits from other languages, such as `let x = 1`, `x += 1`, `/* note */`, `;`, `println!` and `items.push(x)`.

A misspelled name is corrected only if it has at least six letters, occurs once in the program and differs from one declared name by two swapped lowercase letters, a doubled letter or upper and lower case after the first letter. So `conuter` becomes `counter`, while `startY` beside `startX` gets a hint. A built-in is never the correction. A write to a parameter without `mut` is corrected only if every call already lends it with `mut`. A discarded `Result`, `*x`, `x ** 2` and a condition such as `if n = next()` get hints as well.

## Failed runtime checks

A failed runtime check stops the program with status 70. The standalone `./vela run` command reports the source file, line and column for direct index checks, for example `other.vel:5:11 index 4, length 3`. Use `VELA_RUNTIME_LOCATIONS=1 ./vela build app.vel -o app` to keep these locations in a saved executable. Plain `build` and `VELA_RUNTIME_LOCATIONS=0 ./vela run app.vel` keep compact messages. Helper calls such as borrowed byte views can fail without a location. Freestanding and GPU builds omit this table.

These are the messages of the standalone compiler. Only a bad index can also show its place.

| Message | Cause |
| --- | --- |
| `index 7, length 4` | An index at or above the length of an array or vector |
| `array length 8388608, limit 8388607` | `array(n)` or `floats(n)` with too many elements. For `u32s(n)` and `f32s(n)` the limit is 16777215. |
| `vector length 4194305, limit 4194304` | A `push` to a vector of words that cannot double its room again |
| `enum number 3, length 3` | A number without a case, such as `Loan(3)` for an enum with three cases |
| `byte exceeds 255` | Storing a larger number in a byte buffer or byte vector |
| `u32 out of range` | `u32(n)` of 4294967296 or more |
| `division by zero` | `/` or `%` by zero, for floats also by negative zero |
| `cannot pop an empty vector` | `pop` when `v.len` is 0 |
| `array view out of bounds`, `byte view out of bounds` | A `view` that does not fit its source |
| `allocation failed` | A starting capacity or a growing map that is too large |
| `byte length 1073741825, limit 1073741824` | `heap(n)` above 1 GiB, or a string that grows beyond it |
| `out of memory: arrays, vectors and small values share 224 MiB` | Too many values in use at the same time. Arrays and strings that nothing refers to any more are reused first. |
| `out of memory: buffers of 1 MiB or more share 4 GiB` | Too many large byte buffers, strings, `u32s` or `f32s` in use at the same time |
| `out of memory: the system refused a buffer` | The system has no more memory for a large buffer |
| `cannot write output` | Standard output is closed or its disk is full |

Byte buffers, strings and arrays from `u32s` or `f32s` have their own memory from 1 MiB on. Everything else in a program, including `array(n)`, `floats(n)` and vectors of words, shares 224 MiB. The legacy compiler has no fixed limit for arrays and vectors.

The legacy runtime also reports the value of a byte that does not fit. Its index errors look like this.

```text
runtime error: byte index out of bounds at crash.vel:2:16 (index 40, length 12)
```

The file is named as you gave it to the compiler, and imported files are relative to it. A sum over a byte range is checked once before the loop, so it shows only the place. Checks inside the runtime, such as a bad `keyAt` index, vector growth or a failed allocation, print their message without a place. So does `pop` in a loop that only adds up the popped values, because the runtime takes them all in one call.

## Connect a local agent

Run `./vela --version` once from a trusted checkout to build the compiler. To connect an MCP client, use `vela` as the executable, `agent` as its first argument and `--root` to select the directory the agent can inspect. The root defaults to the current working directory.

In clients that accept an `mcpServers` JSON configuration, replace both absolute paths with your own.

```json
{
  "mcpServers": {
    "vela": {
      "command": "/absolute/path/to/vela/vela",
      "args": ["agent", "--root", "/absolute/path/to/your/project"]
    }
  }
}
```

For a local trial, set the root to the Vela checkout. Ask the agent to inspect `examples/pixels.vel`, find all callers of `invert`, and explain which call sites would need to change if its parameter type changed.

| Tool | Example arguments | Result |
| --- | --- | --- |
| `vela_brief` | `{"file":"examples/pixels.vel"}` | Declarations, callers and usable imports as text. Accepts `symbol`, `module` and `entry` |
| `vela_primer` | `{}` | The language primer as text |
| `vela_check` | `{"file":"examples/pixels.vel"}` | Type and ownership checks, with hints for common errors |
| `vela_map` | `{"file":"examples/pixels.vel"}` | The checked index with paths relative to the root. Accepts `module` and `offset` |
| `vela_symbol` | `{"file":"examples/pixels.vel","symbol":"invert"}` | The declaration and an `impact` list containing `main` |
| `vela_explain` | `{"file":"examples/pixels.vel"}` | [Missed optimizations](../docs/explain.md) with reasons and suggested changes. Static information, not a profile |

The server tells clients to start with `vela_brief`. The primer is a tool because many clients let a model call tools but leave MCP resources to the user. `vela_map` and `vela_symbol` ask the compiler for at most about 60,000 bytes of declarations, so they also work on programs whose complete map exceeds the response limit.

Impact follows callers and users of types and constants transitively, deduplicates results and terminates on recursive cycles. It estimates the scope of a change within one import graph. Run the tests after making a change.

## Scope and compatibility

The launcher builds its own compiler in `.build/` when necessary. Tool requests invoke only `check`, `brief`, `map`, `explain`, `primer` and `--version` on that local compiler. The server has no network listener, source editing commands, shell tool or program execution tool. It accepts regular `.vel` entries inside the configured root, rejects absolute and parent-relative inputs, and checks canonical paths. A brief also reads the `.vel` files beside the requested one to find its callers. It skips symbolic links and stays inside the root. The compiler resolves sibling imports and embedded standard modules. The latter appear as virtual paths such as `@std/json.vel`. Query their symbols through the original entry file. Use a trusted compiler checkout and an isolated project directory. Tool responses may include identifiers, comments, string constants, paths and diagnostic text from that project. Treat them as data when reasoning about a change.

Text from source files is bounded. `brief` and `map` cut a comment at 240 characters and a signature at 4,000. The server cuts every other JSON string at 4,000 too. A cut text ends with its full length. Control characters, direction marks and other invisible characters are replaced with `\ufffd`. If that would alter an exact fix, the server leaves the fix out. `map --json` on the command line keeps names and paths complete for use in a request.

The server requires Python 3.9 or newer. It caps incoming messages at 64 KiB, the entry source and each compiler response at 1 MiB apiece, and compiler queries at eight seconds. Requests are processed sequentially. The server handles initialization, ping, tool discovery and tool calls through [MCP stdio](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports). It negotiates the 2025-11-25, 2025-06-18 and 2025-03-26 protocol versions. Briefs and the primer are plain text. Other results, including all errors, are JSON text and, on the two newer versions, `structuredContent`. Fields that a newer compiler adds are passed through.

Run `python3 packages/vela/tests/agents.py` from the compiler checkout after the first build to exercise the CLI and the server through an actual stdio client. `python3 packages/vela/tests/brief.py` covers briefs and partial maps.
