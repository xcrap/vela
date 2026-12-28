#!/usr/bin/env python3
"""Check or time three native ports of Blood's BVR rows on Apple Silicon."""
import argparse
from array import array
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

REV = "41b020de0f8213cccfbd1d538d937ca0eb4b9c1a"
ROWS = ("vec_sum_i64", "u64_to_str", "vec_index_write")
ALL = LANGS + ("c", "php")
ALPHA = 0.05 / (2 * len(ROWS))
N = 4_000_000
MASK = (1 << 64) - 1
PHP = ["php", *PHP_FLAGS, "-d", "memory_limit=512M"]


def build(tmp):
    shutil.copytree(HERE / "blood", tmp / "blood")
    run("./vela", "asm", HERE / "kernels.vel", "-o", tmp / "vela.s")
    run("rustc", *RUST_FLAGS, HERE / "kernels.rs", "-o", tmp / "librust.a")
    run("blood", "build", "bvr", *BLOOD_FLAGS, "-o", tmp / "libblood.a", "--emit-header",
        tmp / "blood.h", cwd=tmp / "blood", BLOOD_CPU="native")
    run("clang", *C_FLAGS, "-I", tmp, HERE / "driver.c", HERE / "kernels.c", tmp / "vela.s",
        tmp / "librust.a", tmp / "libblood.a", "-o", tmp / "native")
    php = json.loads(run(*PHP, "-r", 'echo json_encode([PHP_VERSION, PHP_INT_SIZE, '
                         'opcache_get_status(false)["jit"]["on"]]);', capture=True))
    if php[1:] != [8, True]:
        raise ValueError("64-bit PHP with OPcache tracing JIT required")
    files = ["run.py", "../run.py", "../extra.py", "sums.tsv", "driver.c", "kernels.vel",
             "kernels.rs", "kernels.php", "kernels.c", "blood/main.blood", "blood/package.blood"]
    return {
        "os": "macOS " + run("sw_vers", "-productVersion", capture=True),
        "architecture": platform.machine(), "cpu": run("sysctl", "-n", "machdep.cpu.brand_string", capture=True),
        "vela": run("./vela", "--version", capture=True),
        "vela_assembly_sha256": hashlib.sha256((tmp / "vela.s").read_bytes()).hexdigest(),
        "blood": run("blood", "--version", capture=True), "blood_flags": BLOOD_FLAGS, "BLOOD_CPU": "native",
        "rust": run("rustc", "--version", capture=True), "rust_flags": RUST_FLAGS,
        "clang": run("clang", "--version", capture=True).splitlines()[0], "clang_flags": C_FLAGS,
        "php": php[0], "php_flags": PHP[1:], "php_jit_active": php[2],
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
    orders = list(permutations(ALL[:-1]))
    if ROUNDS != len(orders):
        raise ValueError("Expected 24 rounds for balanced native order")
    cases = {}
    for name in ROWS:
        case = cases[name] = {"steps": N, "result_u64": str(golden[name]), "calls": {}, "samples": []}
        for lang in ALL:
            cpu, _ = request(workers[lang], name, lang, 0, N, golden[name], 1)
            case["calls"][lang] = min(65536, (10_000_000 + cpu - 1) // cpu)
    for r in range(ROUNDS):
        for slot in range(len(ROWS)):
            idx = (r + slot) % len(ROWS)
            name = ROWS[idx]
            case = cases[name]
            order = orders[(7 * r + idx) % ROUNDS]
            order = ("php",) + order if (r + idx) % 2 else order + ("php",)
            sample = {"round": r, "order": order, "cpu_ns": {}, "wall_ns": {}}
            for lang in order:
                cpu, wall = request(workers[lang], name, lang, 0, N, golden[name], case["calls"][lang])
                sample["cpu_ns"][lang], sample["wall_ns"][lang] = cpu, wall
            case["samples"].append(sample)
    return cases


def summarize(cases):
    print("Median CPU ms per call (PHP process CPU, others thread CPU). Verdicts for Vela.")
    print(f"{'Row':<17}" + "".join(f"{k:>10}" for k in ALL) + "   vs Blood       vs Rust")
    for name, case in cases.items():
        for clock in ("cpu_ns", "wall_ns"):
            times = {k: [s[clock][k] / case["calls"][k] for s in case["samples"]] for k in ALL}
            case[clock] = {k: stats(times[k]) for k in ALL}
            if clock == "cpu_ns":
                case["vs"] = {k: compare(times["vela"], times[k], ALPHA) for k in LANGS[1:]}
        print(f"{name:<17}" + "".join(f"{case['cpu_ns'][k]['median'] / 1e6:10.3f}" for k in ALL)
              + "   " + "".join(f"{v['verdict']:<15}" for v in case["vs"].values()))
    return all(v["verdict"] == "win" for case in cases.values() for v in case["vs"].values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path, help="write a new report")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="only check correctness, with no timing")
    mode.add_argument("--strict", action="store_true", help="exit 2 unless all six comparisons win")
    args = parser.parse_args()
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
        env = build(tmp)
        path = tmp / "words.bin"
        tests = fixtures(path)
        golden = tests[-1][2]
        pipes = dict(stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        with subprocess.Popen([tmp / "native", path], **pipes) as native, \
             subprocess.Popen([*PHP, HERE / "kernels.php", path], **pipes) as php:
            workers = {k: php if k == "php" else native for k in ALL}
            for offset, n, answers in tests:
                for name in ROWS:
                    for lang in ALL:
                        request(workers[lang], name, lang, offset, n, answers[name])
            print(f"All {len(tests) * len(ROWS)} cases matched in all five languages, including BVR checksums.", flush=True)
            cases = {} if args.check else measure(workers, golden)
            for worker in (native, php):
                worker.stdin.close()
                if worker.wait():
                    raise ValueError(f"Worker failed: {worker.args[0]}")
    passed = None if args.check else summarize(cases)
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
        with args.json.open("x") as fd:
            json.dump(report, fd, indent=2)
            fd.write("\n")
    return 2 if args.strict and not passed else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"BVR failed: {error}")
