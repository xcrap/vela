# Checked callbacks

A function parameter can declare the type of a handler. Pass the handler’s name or a directly imported name such as `pages.show`. Run [the example](../examples/handlers.vel) with `./vela run examples/handlers.vel`.

```vela
fn dispatch(handler: fn(string) -> Result, request: string) -> Result {
    return handler(request)
}

fn greet(name: string) -> Result {
    return success("Hello, " + name)
}

fn main() {
    print(dispatch(greet, "Pico")?)
}
```

A callback can take records, enums, typed results and borrowed collections. The signature must match every parameter, every `mut` marker and the return type. Omit the arrow for a callback that returns nothing. For example, a parameter declared as `fill: fn(mut u8[])` can be called with `fill(mut data)`. The compiler applies the same exclusivity rules, stack argument layout, return ownership and error propagation as a direct call.

The plain `fn` callback occupies one machine word pointing to a named Vela function. This static reference may safely be used after the registering call returns, including by the [reactor](async.md). A callback parameter can be called or forwarded to another checked parameter. This version excludes callbacks in record fields, locals, nested callback signatures, return types and external declarations. An entry point or external symbol cannot serve as a handler.

`./vela map examples/handlers.vel --json` records the handler reference at the point where it is supplied. The parameter name itself is excluded from built-in calls. Run `python3 packages/vela/tests/callbacks.py` for native, module and diagnostic checks.
## Scoped captures

Use a `scoped fn` parameter to run a closure synchronously. A middleware function can forward it to another scoped parameter.

```vela
fn dispatch(path: string, handler: scoped fn(string) -> Result) -> Result {
    return handler(path)
}

fn main() {
    prefix = "Hello, "
    print(dispatch("Pico", fn[prefix](name) {
        return success(prefix + name)
    })?)
}
```

The list in brackets names every captured variable. Use `fn[](name)` when the list is empty. The parameter names and `mut` markers belong inside the parentheses. Their types and the return type come from the expected signature. A captured string, integer, floating-point number, boolean or enum is read-only. Use a constant directly, without listing it as a capture. For mutable buffers and sockets, declare a callback parameter and supply an explicit `mut` loan when invoking it.

Only a scoped parameter can receive a closure literal. A scoped callback can be invoked repeatedly or forwarded to another scoped parameter. Named functions and plain callback parameters also satisfy scoped signatures with matching types. Returning or storing a closure, nesting a second literal inside it, passing it to a plain `fn` parameter, or registering it with a worker, timer or socket task is rejected. Capture-free named functions remain available for those registrations.

A scoped callback takes two machine words, the entry address and a pointer to a private stack environment. Invocations append this pointer after the declared arguments. A named handler ignores that trailing argument. Each captured value uses one word in the caller's existing stack budget. The originating call keeps text alive, and returning a captured string follows ordinary ownership rules. Creating a closure requires no heap allocation.

Run [the feed controller](../examples/closures.vel) with `./vela run examples/closures.vel`. The [native tests](../packages/vela/tests/closures.py) cover typed results, callback forwarding, wide argument lists, captures and rejected escapes. The [allocation harness](../packages/vela/tests/lifetimes.py) checks that captured text returned through two calls survives replacement of the original binding.
