#!/usr/bin/env python3
"""Check, measure and replay the Linux x86-64 homepage media workloads."""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import resource
import statistics
import struct
import subprocess
import tempfile
import time
import zlib

from prepare import BUILD, HERE, INPUTS, JPEG, PINS, SILESIA, WEBP, WORKERS, sha, sources, verify

LANES = ("vela", "rust", "blood", "library")
FLOATS = {"canada": "canada.txt", "decimals": "corpus/floats_hard.txt"}
IMAGES = {"jpeg": JPEG, "webp": WEBP}
GOLD = {
    "canada": [111126, "8030ae2ee7885824", "aef80b9e01dff6f8"],
    "decimals": [500000, "fd8d9d8c2903ef3d", "42c1fc33ad19332f"],
    "jpeg": [3840, 2160, "3a3e46f5f741ec89"],
    "webp": [3840, 2160, "a37ea840e3f80825"],
    "inflate": [211938580, 211938580, "82924ac8877fc4ef"],
}
PIXELS = {"jpeg": "ccdf76933e43ec3b11313f628259702f712a56de6874788c8a002ef480b83b4b",
          "webp": "253b9060cdad73731d5b923a151592d0ad370659c8ecf4dd840e69550fae3d49"}
CASES = {"canada": 1, "decimals": 1, "jpeg": 10, "webp": 10,
         "zlib-1": 1, "zlib-6": 1, "zlib-9": 1, "inflate": 3}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def command(row, lane, dump="-"):
    if row in FLOATS:
        return {"vela": ["bin/vfloats"], "rust": ["bin/rust", "float"],
                "blood": ["bin/float_bench"], "library": ["bin/fast_float"]}[lane] + [FLOATS[row]]
    rounds = str(CASES[row])
    if row in IMAGES:
        args = [rounds, str(dump), "corpus/" + IMAGES[row]]
        if lane in ("blood", "library"):
            return ["bin/imgbench" if lane == "blood" else "bin/images", "dec", *args]
        return ["bin/vcodec" if lane == "vela" else "bin/rust", "10" if row == "jpeg" else "11", *args]
    decode = row == "inflate"
    args = ["streams" if decode else str(dump), *("silesia/" + f for f in SILESIA)]
    if lane in ("blood", "library"):
        return ["bin/zdriver" if lane == "blood" else "bin/zlib", "zd" if decode else "zc",
                rounds, "6" if decode else row[-1], *args]
    return ["bin/vcodec" if lane == "vela" else "bin/rust", "0" if decode else row[-1], rounds, *args]


def normalize(row, lane, stdout, stderr):
    if lane in ("vela", "rust"):
        fields = list(map(int, stdout.split()))
        if row in GOLD:
            for i in ([1, 2] if row in FLOATS else [2]):
                fields[i] = f"{fields[i]:016x}"
        return fields
    if row.startswith("zlib"):
        m = re.fullmatch(r"ok in=(\d+)", stdout.strip())
        sizes = re.fullmatch(r"mode=zc lvl=(\d+) in=(\d+) out=(\d+)", stderr.strip())
        require(m and sizes and sizes[1] == row[-1] and m[1] == sizes[2], (stdout, stderr))
        return [int(sizes[2]), int(sizes[3])]
    if row in FLOATS:
        m = re.fullmatch(r"count=(\d+) xor=([0-9a-f]{16}) sum=([0-9a-f]{16})", stdout.strip())
        require(m, stdout)
        return [int(m[1]), m[2], m[3]]
    pattern = (r"ok w=(\d+) h=(\d+) bytes=33177600 fnv=([0-9a-f]{16})" if row in IMAGES
               else r"ok in=(\d+) out=(\d+) fnv=([0-9a-f]{16})")
    m = re.fullmatch(pattern, stdout.strip())
    require(m, stdout)
    return [int(m[1]), int(m[2]), m[3]]


def run(work, cmd):
    p = subprocess.run(cmd, cwd=work, capture_output=True, text=True, timeout=300)
    require(p.returncode == 0, (cmd, p.returncode, p.stdout, p.stderr))
    return p


def check_stream(path, original):
    decoder = zlib.decompressobj()
    raw = original.read_bytes()
    decoded = decoder.decompress(path.read_bytes(), len(raw) + 1)
    require(decoded == raw and decoder.eof and not decoder.unused_data, f"invalid stream {path.name}")
    return {"size": path.stat().st_size, "sha256": sha(path)}


def decimal_reference(path):
    count = xor = total = 0
    with path.open("rb") as source:
        for line in source:
            if line.strip():
                bits, = struct.unpack("<Q", struct.pack("<d", float(line)))
                count += 1
                xor ^= bits
                total = (bits + total) % (1 << 64)
    return [count, f"{xor:016x}", f"{total:016x}"]


def check(work):
    build = verify(work)
    cases = {}
    keep = work / "streams"
    keep.mkdir(exist_ok=True)
    for row in CASES:
        if row in FLOATS:
            require(decimal_reference(work / FLOATS[row]) == GOLD[row], f"decimal fixture drift in {row}")
        answers = {}
        cases[row] = {"iterations": CASES[row], "answers": answers}
        streams = {}
        for lane in LANES:
            print("checking", row, lane, flush=True)
            with tempfile.TemporaryDirectory(dir=work) as directory:
                dest = Path(directory) / "pixels" if row in IMAGES else Path(directory)
                p = run(work, command(row, lane, dest))
                answer = normalize(row, lane, p.stdout, p.stderr)
                if row in GOLD:
                    require(answer == GOLD[row], (row, lane, answer))
                    if row in IMAGES:
                        require(sha(dest) == PIXELS[row], f"pixel mismatch for {row} {lane}")
                        cases[row]["rgba_sha256"] = PIXELS[row]
                else:
                    streams[lane] = []
                    for i, member in enumerate(SILESIA):
                        f = dest / (("b" if lane == "blood" else "in") + f"{i}.zz")
                        streams[lane].append(check_stream(f, work / "silesia" / member))
                        if row == "zlib-6" and lane == "library":
                            f.replace(keep / f.name)
                    require(answer == [211938580, sum(s["size"] for s in streams[lane])], (row, lane, answer))
                answers[lane] = answer
        if streams:
            require(streams["vela"] == streams["rust"] == streams["library"], "shared encoder drift")
            cases[row]["streams"] = streams
    report = {"build": build, "cases": cases}
    validate(report, False)
    (work / "checks.json").write_text(json.dumps(report, indent=2) + "\n")


def order(i):
    # A balanced four-way Latin square spreads position and predecessor effects.
    return [LANES[(j + i) % 4] for j in (0, 1, 3, 2)]


def rounds(row):
    return 8 if row in ("canada", "jpeg", "webp") else 4


def medians(samples):
    return {lane: statistics.median(sample["results"][lane]["elapsed_ns"] for sample in samples)
            for lane in LANES}


def validate_case(row, case, timed):
    require(case["iterations"] == CASES[row], "invalid loop count")
    answers = case["answers"]
    require(set(answers) == set(LANES), "missing validation")
    if row in GOLD:
        require(all(a == GOLD[row] for a in answers.values()), f"wrong digest in {row}")
        if row in IMAGES:
            require(case["rgba_sha256"] == PIXELS[row], "wrong pixels")
    else:
        streams = case["streams"]
        require(streams["vela"] == streams["rust"] == streams["library"], "encoder drift")
        for lane in LANES:
            parts = streams[lane]
            require(len(parts) == len(SILESIA), "wrong stream count")
            for part in parts:
                require(re.fullmatch("[0-9a-f]{64}", part["sha256"]) and part["size"] > 0, "invalid stream")
            require(answers[lane] == [211938580, sum(p["size"] for p in parts)], "wrong encoded size")
    if timed:
        require(len(case["samples"]) == rounds(row), "wrong sample count")
        for i, sample in enumerate(case["samples"]):
            require(sample["order"] == order(i) and list(sample["results"]) == order(i), "wrong order")
            for lane, result in sample["results"].items():
                require(result["answer"] == answers[lane], "wrong timed result")
                for key in ("elapsed_ns", "cpu_ns"):
                    require(type(result[key]) is int and result[key] > 0, "invalid time")
        require(case["median_ns"] == medians(case["samples"]), "incorrect medians")


def validate(report, timed):
    build = report["build"]
    require(build["sources"] == sources() and build["inputs"] == PINS, "source or dependency drift")
    require(set(build["sha256"]) == set(INPUTS + ["bin/" + w for w in WORKERS]), "incomplete manifest")
    inputs = {k: build["sha256"][k] for k in INPUTS}
    require(hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest() ==
            "6ebe5c5bf0f993848281beef40d1cfd7cd315be58fde2cb1939396d0bfaa973e", "fixture drift")
    require(set(report["cases"]) == set(CASES), "missing cases")
    for row, case in report["cases"].items():
        validate_case(row, case, timed)
    if timed:
        require(report["schema"] == 1 and report["runner"] == sha(HERE / "run.py"), "runner drift")
        cpus = report["host"]["cpus"]
        for case in report["cases"].values():
            for i, sample in enumerate(case["samples"]):
                require(sample["cpu"] == cpus[i % len(cpus)], "affinity changed")


def check_workers(work, report):
    require(verify(work) == report["build"], "build changed since validation")
    for i, part in enumerate(report["cases"]["zlib-6"]["streams"]["library"]):
        require(sha(work / f"streams/in{i}.zz") == part["sha256"], "changed inflate input")


def cpu_ns():
    r = resource.getrusage(resource.RUSAGE_CHILDREN)
    return round(1e9 * (r.ru_utime + r.ru_stime))


def measure(work, row, lane):
    cmd = command(row, lane)
    cpu = cpu_ns()
    wall = time.perf_counter_ns()
    p = run(work, cmd)
    elapsed = time.perf_counter_ns() - wall
    used = cpu_ns() - cpu
    return dict(elapsed_ns=elapsed, cpu_ns=used, answer=normalize(row, lane, p.stdout, p.stderr))


def trial(work, path):
    require(not path.exists(), "please choose a new output file")
    report = json.loads((work / "checks.json").read_text())
    validate(report, False)
    check_workers(work, report)
    cpus = sorted(os.sched_getaffinity(0))
    model = next(line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                 if line.startswith("model name"))
    report.update(schema=1, runner=sha(HERE / "run.py"),
                  host=dict(cpus=cpus, model=model, kernel=platform.release(), arch=platform.machine(),
                            python=platform.python_version()),
                  utc=datetime.datetime.now(datetime.timezone.utc).isoformat())
    try:
        for row, case in report["cases"].items():
            case["samples"] = []
            for i in range(rounds(row)):
                cpu = cpus[i % len(cpus)]
                os.sched_setaffinity(0, {cpu})
                sample = dict(order=order(i), cpu=cpu, results={})
                for lane in sample["order"]:
                    obs = measure(work, row, lane)
                    require(obs["answer"] == case["answers"][lane], (row, lane, obs))
                    sample["results"][lane] = obs
                case["samples"].append(sample)
                print(row, i + 1, "/", rounds(row), flush=True)
            case["median_ns"] = medians(case["samples"])
            print(case["median_ns"], flush=True)
    finally:
        os.sched_setaffinity(0, cpus)
    check_workers(work, report)
    validate(report, True)
    with path.open("x") as dest:
        json.dump(report, dest, indent=2)
        dest.write("\n")


def replay(path):
    report = json.loads(path.read_text())
    validate(report, True)
    print("case,rounds," + ",".join(lane + "_ms" for lane in LANES))
    for row, case in report["cases"].items():
        print(row, rounds(row), *(f"{case['median_ns'][k] / 1e6:.3f}" for k in LANES), sep=",")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["check", "trial", "replay"])
    parser.add_argument("--work", type=Path, default=BUILD)
    parser.add_argument("--json", type=Path, help="new report to write for trial or existing report to replay")
    args = parser.parse_args()
    if args.action == "check":
        check(args.work.resolve())
    elif not args.json:
        parser.error("--json PATH required")
    elif args.action == "trial":
        trial(args.work.resolve(), args.json)
    else:
        replay(args.json)
