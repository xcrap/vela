"""Count minor faults for one versus five passes of the same bitset worker."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import resource
from statistics import median
import subprocess

HERE = Path(__file__).resolve().parent
WORKERS = {"vela": "vx", "rust": "rs"}
ORDER = (("vela", "rust"), ("rust", "vela")) * 4


def require(ok, label):
    if not ok:
        raise ValueError(label)


def sample(worker, passes, checksum):
    env = os.environ.copy()
    env.pop("BVR_CHECK", None)
    if passes == 1:
        env["BVR_CHECK"] = "1"
    before = resource.getrusage(resource.RUSAGE_CHILDREN).ru_minflt
    result = subprocess.run([worker, "bitset_and"], check=True, capture_output=True,
                            timeout=90, env=env, text=True)
    faults = resource.getrusage(resource.RUSAGE_CHILDREN).ru_minflt - before
    row, name, answer, elapsed = result.stdout.split()
    require((row, name, answer) == ("ROW", "bitset_and", str(checksum)), "checksum")
    require(int(elapsed) == 0 if passes == 1 else int(elapsed) > 0, "pass mode")
    return {"passes": passes, "minor_faults": faults}


def collect(folder, report):
    workers = {key: folder / binary for key, binary in WORKERS.items()}
    for key, path in workers.items():
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        require(digest == report["environment"]["binary_sha256"][WORKERS[key]], key)
    cpu = min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {cpu})
    checksum = report["cases"]["bitset_and"]["checksum"]
    pairs = []
    for i, order in enumerate(ORDER):
        passes = (1, 5) if i % 4 < 2 else (5, 1)
        pairs.append({key: [sample(workers[key], n, checksum) for n in passes] for key in order})
    return {"cpu": cpu, "page_bytes": os.sysconf("SC_PAGE_SIZE"), "pairs": pairs}


def replay(data, digest):
    require(data["full_sha256"] == digest, "full report")
    require(type(data["page_bytes"]) is int and data["page_bytes"] > 0, "page size")
    require(type(data["cpu"]) is int and data["cpu"] >= 0, "CPU")
    require([tuple(pair) for pair in data["pairs"]] == list(ORDER), "worker order")
    print("worker,one_pass,five_passes,extra_per_pass")
    for key in WORKERS:
        samples = {1: [], 5: []}
        for i, pair in enumerate(data["pairs"]):
            order = [1, 5] if i % 4 < 2 else [5, 1]
            require([r["passes"] for r in pair[key]] == order, "pass order")
            for r in pair[key]:
                count = r["minor_faults"]
                require(type(count) is int and count >= 0, "fault count")
                samples[r["passes"]].append(count)
        a, b = median(samples[1]), median(samples[5])
        print(f"{key},{a:.1f},{b:.1f},{(b-a)/4:.3f}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", type=Path, default=HERE.parent / "full.json")
    parser.add_argument("--run", type=Path, help="directory with the matching vx and rs workers")
    parser.add_argument("--report", type=Path, default=HERE / "pages.json")
    args = parser.parse_args()
    source = args.full.read_bytes()
    digest = hashlib.sha256(source).hexdigest()
    if args.run:
        require(not args.report.exists(), "use a fresh report path")
        report = json.loads(source)
        require(report["samples_per_process"] == 5, "samples per process")
        data = collect(args.run.resolve(), report)
        data["full_sha256"] = digest
        replay(data, digest)
        with args.report.open("x") as f:
            json.dump(data, f, indent=2)
            f.write("\n")
    else:
        replay(json.loads(args.report.read_bytes()), digest)


if __name__ == "__main__":
    main()
