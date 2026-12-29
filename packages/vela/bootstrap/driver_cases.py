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


def plans(folder, assembly):
    """Simulate each supported host. The target is independent of the test machine."""
    import ctypes as c
    import sys

    linux = sys.platform == "linux"
    lib = folder / "driver-plans.dylib"
    flags = ["-shared", "-Wl,-z,noexecstack"] if linux else ["-dynamiclib"]
    subprocess.run(["cc", *flags, assembly, "-o", lib], check=True)
    name = "vx_user.vela_driver" if linux else "vela_driver"
    parse = getattr(c.CDLL(str(lib)), name)
    word = c.c_uint64
    parse.argtypes = [c.c_void_p, word] * 3 + [word]
    parse.restype = word
    invalid = 2**64 - 1

    def invoke(host, command, capacity=13):
        data = bytearray()
        offsets = [0]
        for arg in command.split():
            data.extend(arg.encode())
            offsets.append(len(data))
        plan = (word * 15)(*([invalid] * 15))
        status = parse(bytes(data), len(data), (word * len(offsets))(*offsets), len(offsets),
                       c.byref(plan, 8), capacity, ord(host))
        if plan[0] != invalid or any(n != invalid for n in plan[capacity+1:]):
            raise ValueError("driver changed bytes outside its output")
        return status, plan[1:-1]

    # Output policy = main, trusted, optimized, standalone, default path.
    commands = [
        ("run in.vel -- -o file", None, (1, 0, 1, 1, 0)),
        ("run in.vel --native app.link", None, (1, 1, 1, 0, 0)),
        ("build in.vel", None, (1, 0, 1, 1, 1)),
        ("build in.vel --native app.link", None, (1, 1, 1, 0, 1)),
        ("build in.vel -o out", None, (1, 0, 1, 1, 0)),
        ("build in.vel --target aarch64-linux-gnu -o out", "L", (1, 0, 1, 1, 0)),
        ("build in.vel --target aarch64-linux-gnu --sysroot root --native app.link -o out",
         "L", (1, 1, 1, 0, 0)),
        ("build in.vel --target aarch64-linux-freestanding -o out", "F", (1, 1, 1, 1, 0)),
        ("build in.vel --target wasm32-unknown-unknown -o out", "W", (0, 0, 0, 0, 0)),
        ("asm in.vel", None, (0, 0, 1, 0, 0)),
        ("asm --no-runtime in.vel", "F", (0, 0, 1, 0, 0)),
        ("asm in.vel --no-runtime -o out", "F", (0, 0, 1, 0, 0)),
        ("check in.vel --json", None, (0, 0, 0, 0, 0)),
        ("map in.vel", None, (0, 0, 1, 0, 0)),
        ("explain in.vel --json", None, (0, 0, 1, 0, 0)),
    ]
    for host, (command, target, flags) in product("DLX", commands):
        status, plan = invoke(host, command)
        if status != 0 or plan[6] != ord(target or host) or tuple(plan[8:]) != flags:
            raise ValueError(f"{host} {command} has wrong build policy: {plan}")
    for host, capacity in [("X", 0), ("D", 12), ("?", 13)]:
        if invoke(host, "build f.vel", capacity)[0] != invalid:
            raise ValueError("accepted unknown host or short driver plan")
    print(f"Driver matched {3*len(commands)} target plans and rejected three malformed requests")
