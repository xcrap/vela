#!/usr/bin/env python3
"""Check or time three native ports of Blood's BVR rows on Apple Silicon or Linux x86-64."""
import argparse
from array import array
from contextlib import ExitStack
import datetime
import hashlib
from itertools import permutations
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent))
from run import BLOOD_FLAGS, LANGS, MARGIN, ROOT, ROUNDS, RUST_FLAGS, compare, run, stats
from extra import C_FLAGS, PHP_FLAGS
from native_host import (CPU, LINK, RUNTIME_FLAGS, LINUX_X86, cpu_name,
                         runtime_object, standalone, standalone_object, compiler_info)

REV = "41b020de0f8213cccfbd1d538d937ca0eb4b9c1a"
ROWS = ("vec_sum_i64", "u64_to_str", "vec_index_write")
NATIVE = LANGS + ("c",)
ALL = NATIVE + ("php",)
ALPHA = 0.05 / (2 * len(ROWS))
N = 4_000_000
MASK = (1 << 64) - 1
PHP = ["php", *PHP_FLAGS, "-d", "memory_limit=512M"]


def build(tmp, native_only=False):
    shutil.copytree(HERE / "blood", tmp / "blood")
    if standalone():
        exports = ["vela_vec_sum_i64:w", "vela_u64_to_str:w", "vela_vec_index_write:u"]
        inputs = standalone_object(HERE / "kernels.vel", tmp / "vela.o", exports)
    else:
        run("./vela", "asm", HERE / "kernels.vel", "-o", tmp / "vela.s")
        inputs = [tmp / "vela.s"]
    run("rustc", *RUST_FLAGS, HERE / "kernels.rs", "-o", tmp / "librust.a")
    run("blood", "build", "bvr", *BLOOD_FLAGS, "-o", tmp / "libblood.a", "--emit-header",
        tmp / "blood.h", cwd=tmp / "blood", BLOOD_CPU="native")
    host = [*LINK, "-ldl", "-pthread"] if LINUX_X86 else []
    if LINUX_X86 and not standalone():
        host.insert(0, runtime_object(tmp, library=True))
    flags = [*CPU, "-std=c11"] if LINUX_X86 else C_FLAGS
    run("cc" if LINUX_X86 else "clang", *flags, "-I", tmp, HERE / "driver.c", HERE / "kernels.c",
        *inputs, tmp / "librust.a", tmp / "libblood.a", *host, "-o", tmp / "native")
    env = compiler_info()
    if not native_only:
        php = json.loads(run(*PHP, "-r", 'echo json_encode([PHP_VERSION, PHP_INT_SIZE, '
                             'opcache_get_status(false)["jit"]["on"]]);', capture=True))
        if php[1:] != [8, True]:
            raise ValueError("64-bit PHP with OPcache tracing JIT required")
        env.update(php=php[0], php_flags=PHP[1:], php_jit_active=php[2])
    files = ["run.py", "../run.py", "../extra.py", "sums.tsv", "driver.c", "kernels.vel",
             "kernels.rs", "kernels.php", "kernels.c", "blood/main.blood", "blood/package.blood"]
    if LINUX_X86:
        files.append("../native_host.py")
        env.update(cc=run("cc", "--version", capture=True).splitlines()[0], cc_flags=flags,
                   runtime_flags=[] if standalone() else [*RUNTIME_FLAGS, "-DVX_NO_MAIN"],
                   binary_sha256=hashlib.sha256((tmp / "native").read_bytes()).hexdigest())
    else:
        env.update(clang_flags=flags)
    return {
        **env,
        "os": platform.platform() if LINUX_X86 else "macOS " + run("sw_vers", "-productVersion", capture=True),
        "architecture": platform.machine(), "cpu": cpu_name(),
        "vela": run("./vela", "--version", capture=True),
        "vela_assembly_sha256": hashlib.sha256((tmp / "vela.s").read_bytes()).hexdigest(),
        "blood": run("blood", "--version", capture=True), "blood_flags": BLOOD_FLAGS, "BLOOD_CPU": "native",
        "rust": run("rustc", "--version", capture=True), "rust_flags": RUST_FLAGS,
        "clang": run("clang", "--version", capture=True).splitlines()[0],
        "source_sha256": {p: hashlib.sha256((HERE / p).read_bytes()).hexdigest() for p in files},
    }


def mix(x):
    x = ((x ^ (x >> 30)) * 0xbf58476d1ce4e5b9) & MASK
    x = ((x ^ (x >> 27)) * 0x94d049bb133111eb) & MASK
    return x ^ (x >> 31)


def reference(values):
    acc = 0
    for value in values:
        s = str(value)
        acc = ((acc ^ len(s)) * 0x100000001b3) & MASK
        acc = ((acc ^ (ord(s[0]) + ord(s[-1]))) * 0x100000001b3) & MASK

    # Last visit to slot j by solving 7*i = j (mod 4096), independent of the write loop.
    def last(j):
        i = len(values) - 1
        return max(0, i - (i - j * pow(7, -1, 4096)) % 4096)

    return dict(zip(ROWS, (sum(values) & MASK, acc, last(0) ^ last(4095))))


def fixtures(path):
    words = array("Q", map(mix, range(N)))
    golden = {}
    for row in (HERE / "sums.tsv").read_text().splitlines():
        name, checksum = row.split()
        if name in golden:
            raise ValueError(f"duplicate upstream checksum for {name}")
        golden[name] = int(checksum)
    actual = reference(words)
    if actual != golden:
        raise ValueError(f"Python {actual} differs from upstream {golden}")
    edges = array("Q", [0, MASK, 1, (1 << 63) - 1, 1 << 63])
    edges.extend(x for d in range(1, 20) for x in (10**d - 1, 10**d, 10**d + 1))
    with path.open("wb") as fd:
        words.tofile(fd)
        edges.tofile(fd)
    # Writes 585 and 4681 touch the final slot, 4096 revisits the first.
    lengths = (0, 1, 2, 7, 63, 64, 585, 586, 4095, 4096, 4097, 4681, 4682, 65537)
    tests = [(0, n, reference(words[:n])) for n in lengths]
    return tests + [(N, len(edges), reference(edges)), (0, N, golden)]


def request(worker, name, lang, offset, n, answer, calls=0):
    worker.stdin.write(f"{name} {ALL.index(lang)} {offset} {n} {answer} {calls}\n")
    worker.stdin.flush()
    reply = list(map(int, worker.stdout.readline().split()))
    if len(reply) != 2 or (min(reply) <= 0 if calls else reply != [0, 0]):
        raise ValueError(f"{lang} failed {name} at offset {offset}, size {n}")
    return reply


def measure(workers, golden):
    orders = list(permutations(NATIVE))
    if ROUNDS != len(orders):
        raise ValueError("Expected 24 rounds for balanced native order")
    cases = {}
    for name in ROWS:
        case = cases[name] = {"steps": N, "result_u64": str(golden[name]), "calls": {}, "samples": []}
        for lang in workers:
            cpu, _ = request(workers[lang], name, lang, 0, N, golden[name], 1)
            case["calls"][lang] = min(65536, (10_000_000 + cpu - 1) // cpu)
    for r in range(ROUNDS):
        for slot in range(len(ROWS)):
            idx = (r + slot) % len(ROWS)
            name = ROWS[idx]
            case = cases[name]
            order = orders[(7 * r + idx) % ROUNDS]
            if "php" in workers:
                order = ("php",) + order if (r + idx) % 2 else order + ("php",)
            sample = {"round": r, "order": order, "cpu_ns": {}, "wall_ns": {}}
            for lang in order:
                cpu, wall = request(workers[lang], name, lang, 0, N, golden[name], case["calls"][lang])
                sample["cpu_ns"][lang], sample["wall_ns"][lang] = cpu, wall
            case["samples"].append(sample)
    return cases


def summarize(cases, langs=ALL):
    clocks = "PHP process CPU, others thread CPU" if "php" in langs else "thread CPU"
    print(f"Median CPU ms per call ({clocks}). Verdicts for Vela.")
    print(f"{'Row':<17}" + "".join(f"{k:>10}" for k in langs) + "   vs Blood       vs Rust")
    for name, case in cases.items():
        for clock in ("cpu_ns", "wall_ns"):
            times = {k: [s[clock][k] / case["calls"][k] for s in case["samples"]] for k in langs}
            case[clock] = {k: stats(times[k]) for k in langs}
            if clock == "cpu_ns":
                case["vs"] = {k: compare(times["vela"], times[k], ALPHA) for k in LANGS[1:]}
        print(f"{name:<17}" + "".join(f"{case['cpu_ns'][k]['median'] / 1e6:10.3f}" for k in langs)
              + "   " + "".join(f"{v['verdict']:<15}" for v in case["vs"].values()))
    return all(v["verdict"] == "win" for case in cases.values() for v in case["vs"].values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path, help="write a new report")
    parser.add_argument("--native-only", action="store_true", help="run Vela, Blood, Rust and C without PHP")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="only check correctness, with no timing")
    mode.add_argument("--strict", action="store_true", help="exit 2 unless all six comparisons win")
    args = parser.parse_args()
    langs = NATIVE if args.native_only else ALL
    if args.json and args.json.exists():
        parser.error("Use a new report path to preserve prior results")
    os.environ["PATH"] += os.pathsep + os.pathsep.join([
        str(Path.home() / ".cargo/bin"), str(Path.home() / "Library/Developer/Blood/bin"),
        "/opt/homebrew/opt/lld@22/bin",
    ])
    scratch = ROOT / ".build"
    scratch.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=scratch, prefix="bvr-") as directory:
        tmp = Path(directory)
        env = build(tmp, args.native_only)
        path = tmp / "words.bin"
        tests = fixtures(path)
        golden = tests[-1][2]
        pipes = dict(stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        with ExitStack() as stack:
            native = stack.enter_context(subprocess.Popen([tmp / "native", path], **pipes))
            workers = dict.fromkeys(NATIVE, native)
            if "php" in langs:
                workers["php"] = stack.enter_context(subprocess.Popen([*PHP, HERE / "kernels.php", path], **pipes))
            for offset, n, answers in tests:
                for name in ROWS:
                    for lang in langs:
                        request(workers[lang], name, lang, offset, n, answers[name])
            print(f"All {len(tests) * len(ROWS)} cases matched in all {len(langs)} languages, including BVR checksums.", flush=True)
            cases = {} if args.check else measure(workers, golden)
            for worker in dict.fromkeys(workers.values()):
                worker.stdin.close()
                if worker.wait():
                    raise ValueError(f"Worker failed: {worker.args[0]}")
    passed = None if args.check else summarize(cases, langs)
    if not args.check:
        print("Strict performance gate", "PASS" if passed else "FAIL")
    if args.json:
        report = {
            "time_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "upstream_commit": REV, "environment": env, "preflight_cases": len(tests) * len(ROWS),
            "checksums": {k: str(v) for k, v in golden.items()}, "rounds": 0 if args.check else ROUNDS,
            "clocks": {"native": "thread CPU", "php": "process CPU via getrusage"},
            "minimum_fraction": MARGIN, "per_comparison_alpha": ALPHA, "strict_pass": passed, "cases": cases,
        }
        if args.native_only:
            del report["clocks"]["php"]
        with args.json.open("x") as fd:
            json.dump(report, fd, indent=2)
            fd.write("\n")
    return 2 if args.strict and not passed else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"BVR failed: {error}")
