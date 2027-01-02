# Environment and child processes

The default compiler provides `import system` on Linux and Apple Silicon macOS. A project's own `system.vel` or `packages/system/system.vel` takes precedence. Choose a different filename for the following example, such as `greeting.vel`.

```vela
import system

fn main() {
    args = stringVector()
    push(mut args, "%s\n")
    push(mut args, "Hello, $USER")
    status = system.run("/usr/bin/printf", args)?
    if status != 0 { system.stderr("printf exited with " + text(status))? }
    system.exit(status)
}
```

Run `./vela run greeting.vel`. The output is the literal line `Hello, $USER`. Vela starts the program directly, so the shell never expands the dollar sign.

| Call | Return | Behavior |
| --- | --- | --- |
| `system.env(name)` | `Result` | Read a variable from the process environment at startup. An empty value succeeds. Missing variables, invalid UTF-8, an empty name or a name containing `=` fail. |
| `system.stderr(line)` | `Result<u64>` | Write one line to standard error. Return the number of bytes written, including the added line feed. |
| `system.run(path, args)` | `Result<u64>` | Wait for the child and return its exit status. Failure to launch, failure to wait or termination by a signal returns an error. |
| `system.exit(status)` | No return | Exit immediately with a status from 0 through 255. A larger value stops the program with an error. |

Use an absolute executable path or a path relative to the current directory. Vela does no `PATH` lookup. The child receives the path as `argv[0]`, followed by each element of the `stringVector`, including empty strings. It inherits the working directory, environment, standard streams and any other file descriptors left open across execution. Pass a trusted executable and follow its rules for arguments beginning with `-`.

A normal nonzero exit, including 127, is a successful `Result` whose value holds the status. The call accepts up to 65,535 arguments and 16 MiB including the path and terminating zero bytes. The operating system may enforce a smaller limit.
