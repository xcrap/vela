#!/bin/sh
# cc-rs passes the Rust target triple, which Zig spells differently.
for arg do
    shift
    if [ "$arg" != "--target=aarch64-unknown-linux-gnu" ]; then set -- "$@" "$arg"; fi
done
# The archive must link with ordinary GNU cc, including debug objects.
exec zig cc -target aarch64-linux-gnu.2.38 -fsanitize-trap=all "$@"
