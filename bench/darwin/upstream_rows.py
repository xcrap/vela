#!/usr/bin/env python3
"""Check or time the standalone Vela compiler on three of Blood's BVR rows on Apple Silicon.

Blood, Rust and C are the rivals of bench/upstream/run.py --native-only. That
file supplies the inputs, answers, schedule, thresholds and report. Only the
build of the Vela kernels is different here.
"""
import argparse
from array import array
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import random
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
BENCH = HERE.parent
ROOT = BENCH.parent
UPSTREAM = BENCH / "upstream"
KERNELS = UPSTREAM / "kernels.vel"
DECIMAL = HERE / "upstream_decimal.vel"
TOOLS = ROOT / "tools/darwin"
CORE = ROOT / "packages/vela/bootstrap/core"
sys.dont_write_bytecode = True

EXPORTS = ["vela_vec_sum_i64:w", "vela_u64_to_str:w", "vela_vec_index_write:u"]
DECIMAL_EXPORTS = ["vela_decimal_local:uu", "vela_decimal_arena:uu", "vela_decimal_parse:u",
                   "vela_decimal_fold:w"]
PROBE_FLAGS = ["-O2", "-std=c11", "-Wall", "-Wextra", "-Werror"]
# The Rust library carries debug records, and the linker copies the names of
# temporary files from them into a symbol table that never gets loaded. Drop
# that table so the same inputs give the same binary hash.
LINK_FLAGS = ["-Wl,-S"]
TRAP = 70
OVERRIDES = ("VELA_STAGE", "VELA_LINKER", "VELA_REFERENCE_ARM64")


def load():
    """Import bench/upstream/run.py under a private name.

    It imports bench/run.py as run, and it is called run itself. Loading by
    path keeps them apart. This file must not be called upstream.py. Scripts in
    this folder could then no longer import the bench/upstream folder.
    """
    spec = importlib.util.spec_from_file_location("bvr_native", UPSTREAM / "run.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if Path(sys.modules["run"].__file__).resolve() != BENCH / "run.py":
        raise ImportError("another module named run hides bench/run.py")
    return module


bvr = load()
if str(TOOLS) not in sys.path:
    sys.path.append(str(TOOLS))
import bench_object  # noqa: E402


def refuse():
    """Stop unless this process can only measure the native standalone compiler."""
    if (platform.system(), platform.machine()) != ("Darwin", "arm64"):
        # A Python translated by Rosetta reports x86_64 here.
        raise ValueError("this comparison requires native Darwin arm64")
    if os.environ.get("VELA_DRIVER", "self-hosted") != "self-hosted":
        raise ValueError("VELA_DRIVER must be self-hosted or unset")
    for name in OVERRIDES:
        if name in os.environ:
            raise ValueError(f"{name} selects the reference compiler, so it must be unset")


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def vela_object(source, obj, exports):
    """Build with the standalone compiler. A failure ends the run."""
    inputs = bench_object.standalone_object(source, obj, exports)
    record = bench_object.provenance(obj)
    expected = {
        "vela_driver": "self-hosted", "source": source.relative_to(ROOT).as_posix(),
        "source_sha256": sha256(source), "listing_sha256": sha256(obj.with_suffix(".s")),
        "object_sha256": sha256(obj), "exports": list(exports),
        "vela_tools_sha256": bench_object.compiler_info()["vela_tools_sha256"],
    }
    for key, value in expected.items():
        if record.get(key) != value:
            raise ValueError(f"the Vela object does not match its provenance: {key}")
    return inputs, record


def sources():
    """Hash everything that can change the binary or the protocol."""
    names = ["run.py", "../run.py", "../extra.py", "../native_host.py", "sums.tsv", "driver.c",
             "kernels.vel", "kernels.rs", "kernels.c", "blood/main.blood", "blood/package.blood"]
    paths = [UPSTREAM / name for name in names]
    paths += [HERE / name for name in ("upstream_rows.py", "upstream_probe.c", "upstream_decimal.c",
                                       "upstream_decimal.vel")]
    # The adapter, its wrappers and the Darwin runtime glue.
    paths += [p for p in TOOLS.iterdir() if p.suffix in (".py", ".s", ".c", ".h")
              and not p.name.startswith("test_") and not p.stem.endswith("_test")]
    paths += [CORE / "hosted.sh", ROOT / "packages/vela/src/hostsys_darwin.s", *CORE.glob("*.s")]
    # Names stay relative to bench/upstream, as in the original report.
    return {Path(os.path.relpath(p, UPSTREAM)).as_posix(): sha256(p) for p in sorted(paths)}


def probe_arrays(tmp, inputs):
    """Check the borrowed array contract on guarded and read-only pages."""
    program = tmp / "probe"
    bvr.run("clang", *PROBE_FLAGS, HERE / "upstream_probe.c", *inputs, "-o", program)
    calls = int(bvr.run(program, capture=True))
    # The wrapper must refuse a length that disagrees with the length word.
    if subprocess.run([program, "mismatch"], stdout=subprocess.DEVNULL).returncode != TRAP:
        raise ValueError("a mismatched array length did not trap")
    return calls


def decimal_values():
    values = [0, (1 << 64) - 1]
    values += [x for d in range(20) for x in (10**d - 1, 10**d, 10**d + 1)]
    values += [x for k in range(64) for x in (2**k - 1, 2**k, 2**k + 1)]
    # Shift by a random amount so every length is common.
    rng = random.Random(20)
    return values + [rng.getrandbits(64) >> rng.randrange(64) for _ in range(300_000)]


def probe_decimal(tmp):
    """Compare every digit of text(u64) with two C formatters and Python."""
    inputs, _ = vela_object(DECIMAL, tmp / "decimal.o", DECIMAL_EXPORTS)
    program, path = tmp / "decimal", tmp / "decimal.bin"
    bvr.run("clang", *PROBE_FLAGS, HERE / "upstream_decimal.c", *inputs, "-o", program)
    values = decimal_values()
    with path.open("wb") as fd:
        array("Q", values).tofile(fd)
    if bvr.run(program, path, capture=True).split("\n") != list(map(str, values)):
        raise ValueError("Vela and Python disagree on a decimal")
    return len(values)


def build(tmp, native_only=True):
    """Replace build() in bench/upstream/run.py. Every rival keeps its flags."""
    if not native_only:
        raise ValueError("this comparison has no PHP worker")
    inputs, record = vela_object(KERNELS, tmp / "vela.o", EXPORTS)
    calls, values = probe_arrays(tmp, inputs), probe_decimal(tmp)
    print(f"Array contract held in {calls} calls. All digits matched for {values} numbers.", flush=True)
    shutil.copytree(UPSTREAM / "blood", tmp / "blood")
    bvr.run("rustc", *bvr.RUST_FLAGS, UPSTREAM / "kernels.rs", "-o", tmp / "librust.a")
    # Blood prints the absolute output path on success. Errors use another stream.
    bvr.run("blood", "build", "bvr", *bvr.BLOOD_FLAGS, "-o", tmp / "libblood.a", "--emit-header",
            tmp / "blood.h", cwd=tmp / "blood", capture=True, BLOOD_CPU="native")
    bvr.run("clang", *bvr.C_FLAGS, "-I", tmp, UPSTREAM / "driver.c", UPSTREAM / "kernels.c", *inputs,
            tmp / "librust.a", tmp / "libblood.a", *LINK_FLAGS, "-o", tmp / "native")
    env = environment(tmp, record, inputs)
    env["vela_probes"] = {"array_calls": calls, "decimal_values": values}
    private(env, tmp)
    return env


def environment(tmp, record, inputs):
    def output(*command, **options):
        return subprocess.run(command, cwd=ROOT, check=True, text=True, stdout=subprocess.PIPE,
                              **options).stdout.strip()

    return {
        **bench_object.compiler_info(),
        "vela_object": record,
        "vela": output("./vela", "--version", env={**os.environ, "VELA_DRIVER": "self-hosted"}),
        "vela_assembly_sha256": record["listing_sha256"],
        "binary_sha256": sha256(tmp / "native"),
        "rust_library_sha256": sha256(tmp / "librust.a"),
        "blood_library_sha256": sha256(tmp / "libblood.a"),
        "os": "macOS " + output("sw_vers", "-productVersion"),
        "os_build": output("sw_vers", "-buildVersion"),
        "architecture": platform.machine(), "cpu": bvr.cpu_name(),
        "blood": output("blood", "--version"), "blood_flags": bvr.BLOOD_FLAGS, "BLOOD_CPU": "native",
        "rust": output("rustc", "--version"), "rust_flags": bvr.RUST_FLAGS,
        "clang": output("clang", "--version").splitlines()[0], "clang_flags": bvr.C_FLAGS,
        "link_flags": [*map(str, inputs[1:]), *LINK_FLAGS],
        # ld prints its version on the error stream.
        "ld": output("ld", "-v", stderr=subprocess.STDOUT).splitlines()[0],
        "python": platform.python_version(),
        "source_sha256": sources(),
    }


def private(env, tmp):
    """Reports are published, so refuse one that names a folder on this machine."""
    text = json.dumps(env, default=str)
    for folder in (ROOT, tmp, Path.home()):
        if str(folder) in text:
            raise ValueError("the report would contain a local path")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", type=Path, help="write a new report")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="only check correctness, with no timing")
    mode.add_argument("--strict", action="store_true", help="exit 2 unless all six comparisons win")
    args = parser.parse_args()
    refuse()
    if args.json and not args.json.parent.is_dir():
        # Find out now, not after the measurements.
        parser.error("The folder for the report does not exist")
    # The original main() owns the workers, schedule and report. It looks up
    # build() when it runs and takes its options from the command line.
    bvr.build = build
    sys.argv.append("--native-only")
    return bvr.main()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"BVR failed: {error}")
