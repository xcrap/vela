"""Compare callback signature diagnostics from the seed and rebuilt drivers."""
import subprocess

PREFIX = "fn work(n: u64) -> u64 { return n }\n"
CASES = {
    "ok": "fn run(f: fn(u64) -> u64) -> u64 { return f(1) }\n"
    + "fn main() { print(run(work)) }\n",
    "reserved_main": "fn run(main: fn(u64) -> u64) -> u64 { return 1 }\nfn main() { print(run(work)) }\n",
    "reserved_builtin": "fn run(print: fn(u64) -> u64) -> u64 { return 1 }\nfn main() { print(run(work)) }\n",
    "mut_scalar": "fn run(f: fn(mut u64) -> u64) -> u64 { return 1 }\nfn main() { print(run(work)) }\n",
    "mut_before_limit": "fn run(f: fn(mut u64, u64, u64, u64, u64, u64, u64, u64, u64, u64) -> u64) -> u64 { return 1 }\nfn main() { print(run(work)) }\n",
    "word_limit": "fn run(f: fn(u64, u64, u64, u64, u64, u64, u64, u64, u64, u64, u64, u64) -> u64) -> u64 { return 1 }\nfn main() { print(run(work)) }\n",
    "borrowed_return": "fn run(f: fn(u64) -> u8[]) -> u64 { return 1 }\nfn main() { print(run(work)) }\n",
    "bytes_return": "fn run(f: fn(u64) -> Bytes) -> u64 { return 1 }\nfn main() { print(run(work)) }\n",
    "unknown_type": "fn run(f: fn(Missing) -> u64) -> u64 { return 1 }\nfn main() { print(run(work)) }\n",
}


def outcome(driver, source):
    done = subprocess.run([driver, "check", source, "--json"], capture_output=True, text=True)
    return done.returncode, done.stdout, done.stderr


def check(folder, seed, rebuilt):
    rejected = 0
    for name, body in CASES.items():
        source = folder / f"callback_{name}.vel"
        source.write_text(PREFIX + body)
        expected = outcome(seed, source)
        if expected != outcome(rebuilt, source):
            raise ValueError(f"callback diagnostics changed: {name}")
        rejected += expected[0] != 0
    if rejected == 0 or rejected == len(CASES):
        raise ValueError("callback cases no longer mix accepted and rejected programs")
    print(f"Callback signatures matched {len(CASES)} programs ({rejected} rejected)")
