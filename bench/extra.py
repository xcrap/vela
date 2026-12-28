#!/usr/bin/env python3
"""Replay the first six or all 24 native kernel rounds using C and PHP."""
from contextlib import ExitStack
from itertools import permutations
import argparse
import datetime
import hashlib
import json
from pathlib import Path
import platform
import subprocess
import sys
import tempfile

from run import BENCH, KERNELS, LANGS, PREFLIGHT, ROUNDS, stats

C_FLAGS = ["-O3", "-mcpu=native", "-std=c11"]
PHP_FLAGS = ["-d", "opcache.enable_cli=1", "-d", "opcache.jit=tracing",
             "-d", "opcache.jit_buffer_size=64M", "-d", "opcache.file_update_protection=0"]
EXTRAS = ("c", "php")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def describe(source, native):
    def output(*cmd):
        return subprocess.check_output(cmd, text=True).strip()

    php = json.loads(output(
        "php", *PHP_FLAGS, "-r",
        'echo json_encode([PHP_VERSION, PHP_INT_SIZE, GMP_VERSION, opcache_get_status(false)["jit"]["on"]]);'))
    if php[1] != 8 or php[3] is not True:
        raise ValueError("This runner needs 64-bit PHP with GMP and active OPcache tracing JIT")
    return {
        "input_sha256": sha(source),
        "native_environment": native["environment"],
        "native_time_utc": native["time_utc"],
        "native_strict_pass": native["strict_pass"],
        "cpu": output("sysctl", "-n", "machdep.cpu.brand_string"),
        "architecture": platform.machine(),
        "os": "macOS " + output("sw_vers", "-productVersion"),
        "clang": output("clang", "--version").splitlines()[0],
        "clang_flags": C_FLAGS,
        "php": php[0], "gmp": php[2], "php_jit_active": php[3], "php_flags": PHP_FLAGS,
        "source_sha256": {name: sha(BENCH / name) for name in
                          ("extra.py", "run.py", "kernels.c", "rates.h", "kernels.php", "rates.php")},
    }


def validate(native, rounds):
    # Earlier full reports predate the packet kernel. They remain replayable
    # without changing the required workloads of any new native measurement.
    kernels, checked = KERNELS, PREFLIGHT
    legacy = tuple(name for name in KERNELS if name != "packets")
    if set(native["cases"]) == set(legacy):
        kernels, checked = legacy, 756
    if (native["primary_clock"] != "cpu_ns" or native["preflight_cases"] != checked
            or native["rounds"] != ROUNDS or set(native["cases"]) != set(kernels)):
        raise ValueError("Use a complete native kernel report")
    for name in kernels:
        samples = native["cases"][name]["samples"]
        if len(samples) != ROUNDS:
            raise ValueError(f"{name} missing rounds")
        for i, sample in enumerate(samples):
            # Reject nonnumeric data before sending anything to a child process.
            answer = sample["result_u64"]
            if (sample["round"] != i or type(sample["steps"]) is not int or
                    not 0 < sample["steps"] < 2 ** 31 or type(sample["seed"]) is not int or
                    not 0 <= sample["seed"] < 2 ** 64 or not 0 <= int(answer) < 2 ** 64 or
                    str(int(answer)) != answer):
                raise ValueError(f"Bad replay input for {name} round {i}")
            for field in ("calls", "cpu_ns", "wall_ns"):
                if any(type(sample[field][k]) is not int or sample[field][k] <= 0 for k in LANGS):
                    raise ValueError(f"Bad {field} for {name} round {i}")
        orders = sorted(tuple(s["order"]) for s in samples[:rounds])
        if orders != sorted(list(permutations(LANGS)) * (rounds // 6)):
            raise ValueError(f"Unbalanced native orders for {name}")
    return kernels


def measure(worker, name, index, sample):
    request = f"{name} {index} {sample['steps']} {sample['seed']} {sample['result_u64']}"
    worker.stdin.write(request + "\n")
    worker.stdin.flush()
    reply = worker.stdout.readline().split()
    if len(reply) != 5 or reply[:2] != [name, str(index)]:
        raise ValueError(f"Invalid replay result for {name} round {index}")
    counters = list(map(int, reply[2:]))
    if min(counters) <= 0:
        raise ValueError(f"Invalid replay clock reading for {name} round {index}")
    return dict(zip(("calls", "cpu_ns", "wall_ns"), counters))


def replay(native, rounds, executable, kernels):
    cases = {name: {"samples": []} for name in kernels}
    with ExitStack() as stack:
        def spawn(*args):
            return stack.enter_context(subprocess.Popen(
                args, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE))

        workers = {"c": spawn(executable), "php": spawn("php", *PHP_FLAGS, BENCH / "kernels.php")}
        # Warm each language on the first input. Workers block on stdin between
        # requests, so only one timed implementation runs at any point.
        for index in range(-1, rounds):
            for slot in range(len(kernels)):
                name = kernels[(slot + index + 1) % len(kernels)]
                sample = native["cases"][name]["samples"][max(0, index)]
                order = EXTRAS if (index + kernels.index(name)) % 2 == 0 else EXTRAS[::-1]
                extra = {lang: measure(workers[lang], name, index, sample) for lang in order}
                if index == -1:
                    cases[name]["warmup"] = extra
                    continue
                result = {k: sample[k] for k in ("round", "steps", "seed", "result_u64")}
                result.update(native_order=sample["order"], replay_order=order)
                for field in ("calls", "cpu_ns", "wall_ns"):
                    result[field] = {**sample[field], **{k: extra[k][field] for k in EXTRAS}}
                cases[name]["samples"].append(result)
        for worker in workers.values():
            worker.stdin.close()
            if worker.wait():
                raise RuntimeError(f"Replay worker failed: {worker.args[0]}")

    for case in cases.values():
        for clock in ("cpu_ns", "wall_ns"):
            case[clock] = {k: stats([s[clock][k] / s["calls"][k] for s in case["samples"]])
                           for k in LANGS + EXTRAS}
        cpu = case["cpu_ns"]
        case["vela_time_over_rival"] = {
            k: cpu["vela"]["median"] / cpu[k]["median"] for k in (LANGS + EXTRAS)[1:]}
    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="saved native benchmark JSON")
    parser.add_argument("--json", type=Path, required=True, help="new supplemental replay report")
    parser.add_argument("--rounds", type=int, choices=[6, ROUNDS], default=6)
    args = parser.parse_args()
    if args.json.exists() and args.json.samefile(args.input):
        parser.error("Use a new report path to preserve the input")
    native = json.loads(args.input.read_text(encoding="utf-8"))
    kernels = validate(native, args.rounds)
    environment = describe(args.input, native)
    if any(environment[k] != native["environment"][k] for k in ("architecture", "cpu", "os")):
        parser.error("Use a native report from this host configuration")
    with tempfile.TemporaryDirectory(prefix="vela-replay-") as directory:
        exe = Path(directory) / "c-runner"
        subprocess.run(["clang", *C_FLAGS, BENCH / "kernels.c", "-o", exe], check=True)
        cases = replay(native, args.rounds, exe, kernels)
    report = {
        "time_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "environment": environment, "rounds": args.rounds, "round_indices": list(range(args.rounds)),
        "clocks": {"native": "thread CPU", "c": "thread CPU", "php": "process CPU via getrusage"},
        "comparison": "Descriptive replay, separate from the native strict gate",
        "cases": cases,
    }
    args.json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"All {args.rounds * len(kernels)} replay inputs matched the saved C oracle in C and PHP.")
    print("Median CPU ms per call. Native results come from the selected input rounds.")
    print("Kernel      " + "".join(f"{k:>11}" for k in ("Vela", "Blood", "Rust", "C", "PHP")))
    for name, case in cases.items():
        print(f"{name:<12}" + "".join(f"{case['cpu_ns'][k]['median'] / 1e6:11.3f}" for k in LANGS + EXTRAS))


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, TypeError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        sys.exit(f"Supplemental benchmark failed: {error}")
