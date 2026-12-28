"""Compare type legality diagnostics and output between the seed and Vela hosts."""
import subprocess

HEAD = "struct Item { name: string, n: u64 }\n"
CASES = {
    "known_record": HEAD + "fn make(n: u64) -> Result<Item> { return success(Item(text(n), n)) }\n"
    "fn show(item: Item) -> u64 { return item.n }\nfn main() { item = make(3)?\nprint(show(item)) }\n",
    "result_scalars": "fn a() -> Result<u64> { return success(1) }\nfn b() -> Result<bool> { return success(true) }\n"
    "fn c() -> Result<f64> { return success(1.5) }\nfn main() { print(a()?) }\n",
    "unknown_param": HEAD + "fn show(item: Missing) -> u64 { return 1 }\nfn main() { print(1) }\n",
    "unknown_return": HEAD + "fn make() -> Missing { return 1 }\nfn main() { print(1) }\n",
    "unknown_result": HEAD + "fn make() -> Result<Missing> { return failure(\"x\") }\nfn main() { print(1) }\n",
    "unknown_late": HEAD + "fn ok(a: Item) -> u64 { return 1 }\nfn bad(a: Item, b: Ghost) -> u64 { return 1 }\nfn main() { print(1) }\n",
    "nested_result": HEAD + "fn make() -> Result<Result<u64>> { return failure(\"x\") }\nfn main() { print(1) }\n",
    "result_vector": "fn make() -> Result<vector> { return failure(\"x\") }\nfn main() { print(1) }\n",
    "result_text": "fn make() -> Result<string> { return success(\"a\") }\nfn main() { print(make()?) }\n",
}


def run(driver, source):
    done = subprocess.run([driver, "check", source, "--json"], capture_output=True, text=True)
    return done.returncode, done.stdout, done.stderr.replace(str(driver), "driver")


def check(folder, seed, rebuilt):
    rejected = 0
    for name, text in CASES.items():
        source = folder / f"typecheck_{name}.vel"
        source.write_text(text)
        expected, actual = run(seed, source), run(rebuilt, source)
        if expected != actual:
            raise ValueError(f"type check differs for {name}: {expected!r} != {actual!r}")
        rejected += expected[0] != 0
        if name.startswith("unknown_") and ("unknown_type" not in expected[1] + expected[2]):
            raise ValueError(f"missing unknown_type diagnostic for {name}")
    print(f"Type legality matched on {len(CASES)} programs, {rejected} rejected")
