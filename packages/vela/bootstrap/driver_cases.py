"""Compare the CLI's actual exit status, output, error order and argv."""
from itertools import product
from pathlib import Path
import subprocess


def cases():
    targets = ("aarch64-linux-gnu", "aarch64-linux-freestanding",
               "wasm32-unknown-unknown", "bad-target")
    missing = "não existe.vel"
    for cmd in ("run", "build", "check", "asm", "map", "explain"):
        yield [cmd]
        for tail in ([], ["--json"], ["--no-runtime"], ["--sysroot", "dir"],
                     ["--", "--native", "x"], ["--native", "missing.link"],
                     ["--native", "missing.link", "bad"], ["-o", "out"], ["--target"]):
            yield [cmd, missing, *tail]
    for target, root, native, out in product(
            targets, [[], ["--sysroot", "root path"]], [[], ["--native", "missing.link"]],
            [[], ["-o"], ["-o", "out"], ["unknown"]]):
        yield ["build", missing, "--target", target, *root, *native, *out]
    yield ["asm", "--no-runtime"]
    yield ["asm", "--no-runtime", missing]
    yield ["asm", "--no-runtime", missing, "--no-runtime"]
    yield ["asm", "--no-runtime", missing, "-o", "out"]
    yield ["run", "args.vel", "--", "--json", "", "a b", "São", "--native"]


def check(folder, seed, stage):
    root = folder / "driver"
    root.mkdir()
    (root / "args.vel").write_text("fn main() { for i in 1..6 { print(arg(i)) } }\n")

    def invoke(compiler, args):
        result = subprocess.run([Path(compiler).absolute(), *args], cwd=root,
                                capture_output=True, timeout=30)
        return result.returncode, result.stdout, result.stderr

    for n, args in enumerate(cases(), 1):
        expected = invoke(seed, args)
        if args[1:2] == ["args.vel"]:
            if expected != (0, "--json\n\na b\nSão\n--native\n".encode(), b""):
                raise ValueError(f"unexpected user arguments {expected!r}")
        elif expected[0] == 0:
            raise ValueError(f"negative driver case unexpectedly passed {args!r}")
        actual = invoke(stage, args)
        if actual != expected:
            raise ValueError(f"compiler driver mismatch {args!r}: {expected!r} vs {actual!r}")
    print(f"Driver matched {n} command lines, including native manifest error order")
