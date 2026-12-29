"""Compare the seed and stage-1 small-call pass on identical input IR."""
from pathlib import Path
import subprocess

PROBE = Path(__file__).with_name("inline_probe.rs")


def check(folder, objects):
    check_leaf(folder)
    def evaluate(name, args):
        path = folder / name
        subprocess.run(["rustc", "--edition=2021", PROBE, "-o", path, *args], check=True)
        return subprocess.check_output([path]).splitlines()

    expected = evaluate("seed-inline", [])
    args = ["--cfg", "vela_bootstrap"]
    for obj in objects:
        if obj.stem in ("inline", "integers"):
            args.extend(["-C", f"link-arg={obj}"])
    actual = evaluate("stage-inline", args)
    if not expected or len(expected) != len(actual):
        raise ValueError("incomplete inlining comparison")
    for case, (a, b) in enumerate(zip(expected, actual), 1):
        if a != b:
            raise ValueError(f"inlining changed the IR in case {case}")
    print(f"Small-call policy matched {len(expected)} inlining cases")


def check_leaf(folder):
    """Use raw syntax nodes to check speculation and refusal reasons directly."""
    import ctypes as c
    import sys

    linux = sys.platform == "linux"
    lib = folder / "leaf.dylib"
    flags = ["-shared", "-Wl,-z,noexecstack"] if linux else ["-dynamiclib"]
    subprocess.run(["cc", *flags, folder / "front/inline.s", "-o", lib], check=True)
    leaf = getattr(c.CDLL(str(lib)), "vx_user.vela_leaf" if linux else "vela_leaf")
    word = c.c_uint64
    leaf.argtypes = [c.POINTER(word), word, word, word, c.POINTER(word), word]
    leaf.restype = word

    def probe(nodes, expected, reused=False, capacity=3):
        data = (word * (5 * len(nodes)))(*(v for node in nodes for v in node))
        out = (word * 3)(91, 92, 93)
        code = leaf(data, len(data), 1, reused, out, capacity)
        want = (ord(expected), [91, 92, 93]) if isinstance(expected, str) else (0, expected)
        if (code, list(out)) != want:
            raise ValueError(f"leaf plan: {code}, {list(out)}, expected {want}")

    empty = (0, 0, 0, 0, 0)
    var = (5, 0, 0, 0, 0)
    call = (11, 0, 0, 0, 0)
    ret = (37, 0, 0, 2, 0)
    def binary(op):
        return (13 | int.from_bytes(op, "little") << 8, 0, 3, 4, 0)

    probe([empty, ret, var], [2, 0, 0])
    probe([empty, ret, var], "S", capacity=2)
    for op in [b"&&", b"||"]:
        expr = [empty, ret, binary(op), var, var]
        probe(expr, chr(op[0]))
        probe(expr, "E", reused=True)
        probe(expr[:-1] + [call], "E")
    for op in [b"/", b"%"]:
        for n in (0, 1, 2**64 - 1):
            probe([empty, ret, binary(op), var, (1, 0, n, 0, 0)], [2, 0, 0] if n else "E")
        probe([empty, ret, binary(op), var, var], "E")
    # if test { return yes } followed by return no
    body = [empty, (39, 0, 0, 2, 6), (3, 0, 1, 0, 3),
            (48 | (1 << 32), 0, 0, 4, 0), (37, 0, 0, 5, 0), var,
            (37, 0, 0, 7, 0), var]
    probe(body, [5, 2, 7])
    probe(body[:-1] + [call], "S")
    body[5] = call
    probe(body, "E")
    print("Source inlining matched 19 leaf plans including short-circuit and trap refusals")
