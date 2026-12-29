"""Cross-check the Vela scanner and parser against the seed and verify stage 1."""
from concurrent.futures import ThreadPoolExecutor
import ctypes as c
from itertools import product
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile

import affine_cases
import alu_cases
import atom_cases
import branches_cases
import buffercheck_cases
import callbackcheck_cases
import callcheck_cases
import flow_cases
import control_cases
import typecheck_cases
import result_cases
import data_cases
import driver_cases
import expressions
import exprtypes_cases
import frame_cases
import inline_cases
import integer_cases
import modules
import position_cases
import period_cases
import layout_cases
import immediate_cases
import namecheck_cases
import literal_cases
import memory_cases
import managed_cases
import names_cases
import number_cases
import ownership_cases
import project_cases
import text_cases
import register_cases
import scale_cases
import schedule_cases
import recovery_cases
import span_cases
import syntax_cases
import quote_cases
import reachability_cases
import walk_cases

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
REFERENCES = ("examples/islands/main.vel", "apps/vela-expenses/main.vel",
              "apps/vela-tokens/main.vel", "bench/upstream/full/vela/main.vel")


class Trivia(c.Structure):
    _fields_ = [("length", c.c_uint64), ("line", c.c_uint64)]


def compile_asm(driver, source, out):
    modules.compile(driver, source, out)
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


def verify(seed, rebuilt=None, linked=None):
    with tempfile.TemporaryDirectory() as work:
        folder = Path(work)
        front = folder / "front"
        if linked is None:
            objects = modules.assemble(seed, front)
        else:
            # Verify the exact artifacts used to link this stage. Copy into
            # scratch so the probes cannot mutate the build directory.
            shutil.copytree(linked, front)
            objects = [front / (module.stem + ".o") for module in modules.SOURCES]
        assembly = folder / "front/scanner.s"
        original = scanner(HERE.parent / "src/scan.s", folder / "original.dylib")
        generated = scanner(assembly, folder / "generated.dylib")
        for count, (data, n) in enumerate(cases(), 1):
            if original(data, n) != generated(data, n):
                raise ValueError(f"scanner disagreement at length {n} on {data[:48]!r}")
        print(f"Scanner passed {count:,} comparisons")
        span_cases.check(folder / "generated.dylib")
        literal_cases.check(folder, seed)
        syntax_cases.check(folder, front / "syntax.s")
        # These are the slowest. One waits for thousands of compiler runs
        # while the others compare trees in this process.
        with ThreadPoolExecutor(1) as pool:
            typed = pool.submit(exprtypes_cases.check, folder, objects, seed)
            expressions.check(folder, objects)
            names_cases.check(folder, objects)
            typed.result()
        affine_cases.check(folder, objects)
        period_cases.check(folder, front / "periodic.s")
        branches_cases.check(folder, objects)
        data_cases.check(folder, front / "data.s")
        frame_cases.check(folder, front / "frames.o", seed, rebuilt)
        alu_cases.check(folder, front / "alu.s")
        immediate_cases.check(folder, folder / "front/immediates.s")
        memory_cases.check(folder, front / "memory.s")
        position_cases.check(folder, folder / "front/position.o", seed, rebuilt)
        inline_cases.check(folder, objects)
        integer_cases.check(folder, folder / "front/integers.s", seed, rebuilt)
        quote_cases.check(folder, folder / "front/quote.s", seed, rebuilt)
        reachability_cases.check(folder, front / "reachability.s")
        driver_cases.plans(folder, front / "driver.s")
        managed_cases.check(folder, front / "managed.s")
        register_cases.check(folder, folder / "front/registers.o")
        schedule_cases.check(folder, folder / "front/schedule.o")
        project_cases.check(folder, seed, rebuilt)
        scale_cases.check(folder, *filter(None, (seed, rebuilt)))
        if not rebuilt:
            count = ownership_cases.plans(folder)
            print(f"Ownership matched {count:,} plans and four rejected inputs")
            return
        driver_cases.check(folder, seed, rebuilt)
        layout_cases.check(folder, seed, rebuilt)
        ownership_cases.check(folder, seed, rebuilt)
        number_cases.check(folder, seed, rebuilt)
        namecheck_cases.check(folder, seed, rebuilt)
        atom_cases.check(folder, seed, rebuilt)
        buffercheck_cases.check(folder, seed, rebuilt)
        callbackcheck_cases.check(folder, seed, rebuilt)
        callcheck_cases.check(folder, seed, rebuilt)
        flow_cases.check(folder, seed, rebuilt)
        control_cases.check(folder, seed, rebuilt)
        typecheck_cases.check(folder, seed, rebuilt)
        result_cases.check(folder, seed, rebuilt)
        recovery_cases.check(folder, seed, rebuilt)
        text_cases.check(folder, seed, rebuilt)
        walk_cases.check(folder, seed, rebuilt)
        for source in modules.SOURCES:
            expected = (folder / "front" / (source.stem + ".s")).read_bytes()
            if expected != compile_asm(rebuilt, source, folder / "second.s"):
                raise ValueError(f"rebuilding {source.name} changed its assembly")
        for name in REFERENCES:
            a = compile_asm(seed, ROOT / name, folder / "seed.s")
            b = compile_asm(rebuilt, ROOT / name, folder / "rebuilt.s")
            if a != b:
                raise ValueError(f"different assembly for {name}")
        print(f"{len(modules.SOURCES)} Vela modules, Islands, Expenses, Tokens and the 41-workload program reproduced byte for byte")


if __name__ == "__main__":
    verify(*sys.argv[1:])
