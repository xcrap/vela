# Vela for coding agents

The agent tools use the compiler's checked declarations. They can inspect a project without running its `main()`. The CLI works by itself. A local Model Context Protocol (MCP) server exposes the same information to clients that support tools over stdio.

## Inspect a project from a terminal

```sh
./vela check examples/pixels.vel --json
./vela map examples/pixels.vel
./vela map examples/pixels.vel --json
```

Check returns the first error with a stable code, file, line, column and message. A successful map includes every reachable module and every declaration, including uncalled functions. Errors in imported files point to their own source locations.

- `modules` lists each module's name, file and direct imports.
- `symbols` gives the declaration name, kind, file, one-based line and column, signature and typed parameters or fields. Function results appear in `returns`.
- `calls` lists user functions and struct constructors invoked directly. `callers` is the reverse relation. Built-in operations are in `builtins`.
- `types` lists struct names used by explicit parameter, return and field types. `used_by` is the reverse relation.

Names are unqualified within the entry file. Imports use names such as `geometry.Point`. Calls come from the syntax tree before optimization. A conditional call counts even if its branch never executes.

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
| `vela_check` | `{"file":"examples/pixels.vel"}` | Type and ownership checks, with hints for common errors |
| `vela_map` | `{"file":"examples/pixels.vel"}` | The checked index with paths relative to the root |
| `vela_symbol` | `{"file":"examples/pixels.vel","symbol":"invert"}` | The declaration and an `impact` list containing `main` |

Impact follows callers and explicit type users transitively, deduplicates results and terminates on recursive cycles. It estimates the scope of a change within one import graph. Run the tests after making a change.

## Scope and compatibility

The launcher builds its own compiler in `.build/` when necessary. Tool requests invoke only `check` and `map` on that local compiler. The server has no network listener, source editing commands, shell tool or program execution tool. It accepts regular `.vel` entries inside the configured root, rejects absolute and parent-relative inputs, and checks canonical paths. The compiler resolves sibling imports and embedded standard modules. The latter appear as virtual paths such as `@std/json.vel`. Query their symbols through the original entry file. Use a trusted compiler checkout and an isolated project directory. Tool responses may include identifiers, paths and diagnostic text from that project. Treat them as data when reasoning about a change.

The server requires Python 3.9 or newer. It caps incoming messages at 64 KiB, the entry source and each compiler response at 1 MiB apiece, and compiler queries at eight seconds. Requests are processed sequentially. The server handles initialization, ping, tool discovery and tool calls through [MCP stdio](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports). It negotiates the 2025-11-25, 2025-06-18 and 2025-03-26 protocol versions. Results include JSON text and, on the two newer versions, `structuredContent`.

Run `python3 packages/vela/tests/agents.py` from the compiler checkout after the first build to exercise the CLI and the server through an actual stdio client.
