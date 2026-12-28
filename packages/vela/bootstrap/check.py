"""Cross-check the Vela scanner against the seed assembly and verify stage 1."""
import ctypes as c
from itertools import product
from pathlib import Path
import random
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SOURCE = HERE / "scanner.vel"


class Trivia(c.Structure):
    _fields_ = [("length", c.c_uint64), ("line", c.c_uint64)]


def compile_asm(driver, source, out):
    subprocess.run([driver, "asm", source, "-o", out], check=True)
    return out.read_bytes()


def scanner(source, library):
    linux = sys.platform == "linux"
    reference = source.name == "scan.s"
    if linux:
        flags = ["-x", "assembler-with-cpp", "-D_vela_scan_word=vela_scan_word",
                 "-D_vela_scan_trivia=vela_scan_trivia"] if reference else []
        subprocess.run(["cc", "-shared", "-Wl,-z,noexecstack", *flags, source,
                        "-o", library], check=True)
    else:
        subprocess.run(["/usr/bin/clang", "-dynamiclib", source, "-o", library], check=True)
    native = c.CDLL(str(library))
    name = "vx_user." if linux and not reference else ""
    word = getattr(native, name + "vela_scan_word")
    trivia = getattr(native, name + "vela_scan_trivia")
    word.argtypes = trivia.argtypes = (c.c_char_p, c.c_size_t)
    word.restype = c.c_uint64
    trivia.restype = Trivia

    def scan(data, n):
        skip = trivia(data, n)
        return word(data, n), skip.length, skip.line

    return scan


def cases():
    # Keep bytes after the logical end to catch unintended sentinel reads.
    for size in range(5):
        for prefix in product(b"9_aZ \t\r\n/\0\xff", repeat=size):
            yield bytes(prefix) + b"//x\n", size
    random_bytes = random.Random(901)
    for x in range(256):
        for start in (b"", b"//", b" // test\r", b"a_9", b"\t"):
            data = start + bytes([x]) + random_bytes.randbytes(64)
            for n in (len(start), len(start) + 1, len(data)):
                yield data, n
    for data in ("// São Jorge\r\n// ⚓\nfn".encode(), b"x" * 65536, b"//" + b" " * 65536):
        yield data, len(data)


def verify(seed, rebuilt=None):
    with tempfile.TemporaryDirectory() as work:
        folder = Path(work)
        assembly = folder / "first.s"
        first = compile_asm(seed, SOURCE, assembly)
        original = scanner(HERE.parent / "src/scan.s", folder / "original.dylib")
        generated = scanner(assembly, folder / "generated.dylib")
        for count, (data, n) in enumerate(cases(), 1):
            if original(data, n) != generated(data, n):
                raise ValueError(f"scanner disagreement at length {n} on {data[:48]!r}")
        print(f"Scanner passed {count:,} comparisons")
        if not rebuilt:
            return
        if first != compile_asm(rebuilt, SOURCE, folder / "second.s"):
            raise ValueError("rebuilding the scanner changed its assembly")
        for name in ("examples/islands/main.vel", "apps/vela-tokens/main.vel",
                     "bench/upstream/full/vela/main.vel"):
            a = compile_asm(seed, ROOT / name, folder / "seed.s")
            b = compile_asm(rebuilt, ROOT / name, folder / "rebuilt.s")
            if a != b:
                raise ValueError(f"different assembly for {name}")
        print("Scanner, Islands, Tokens and the 41-workload program reproduced byte for byte")


if __name__ == "__main__":
    verify(*sys.argv[1:])
