# Rust notes

Rust 2021 edition with the standard library only.

## Building

- `cargo check` finds errors quickly. `cargo build --release --offline` builds `target/release/app`.
- Integer overflow panics in a debug build and wraps silently in a release build. Use `checked_add`, `checked_mul`, `checked_neg` and similar methods when overflow must be detected, and `wrapping_*` when wrapping is intended.
- A panic exits with status 101. Return an error to `main` instead when the program should end with another status.

## Arguments, files and exit status

```rust
use std::process::ExitCode;

fn run() -> Result<String, String> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let [path] = args.as_slice() else {
        return Err("usage: app FILE".into());
    };
    let text = std::fs::read_to_string(path).map_err(|e| format!("{path}: {e}"))?;
    Ok(format!("{} bytes\n", text.len()))
}

fn main() -> ExitCode {
    match run() {
        Ok(output) => {
            print!("{output}");
            ExitCode::SUCCESS
        }
        Err(message) => {
            eprintln!("{message}");
            ExitCode::FAILURE
        }
    }
}
```

- `read_to_string` fails for text that is not UTF-8. `std::fs::read` returns bytes.
- `std::fs::read_dir` lists one folder in no particular order.

## Text and collections

- `str::len` counts bytes and `chars().count()` counts code points. Indexing with a byte range panics inside a character.
- `lines()` drops a final `\r`. `split('\n')` keeps it and yields an empty last piece after a final line feed.
- `str::parse` accepts a leading `+` for integers.
- A `HashMap` has no useful order. A `BTreeMap` is ordered by key. Use a `Vec` with an index map to keep the order of insertion.
- `sort` needs an ordered type. `sort_by_key(|p| p.x)` compares one field and `sort_by(|a, b| a.cmp(b))` takes any comparison. Both keep equal elements in their order.

## Ownership and modules

- A value moves when it is assigned or passed by value. Borrow with `&value` or `&mut value`, and copy explicitly with `clone()`.
- `std::mem::take` and `std::mem::replace` move a value out of a mutable place.
- `mod stock;` in `src/main.rs` loads `src/stock.rs`. Mark items `pub` to use them from another module and refer to them as `stock::Item`.
