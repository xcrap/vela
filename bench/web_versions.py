"""Interleave two Vela notebook builds using the existing HTTP benchmark."""
import argparse
import datetime
import hashlib
import json
from pathlib import Path
import random
from statistics import median
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SUITE = Path("packages/vela-web/bench")
sys.path.insert(0, str(ROOT / SUITE))
from run import BATCH, ROWS, WARMUP, cpu_sampler, expected, measure, preflight, sha

SEED = 607
PAIRS = 40


def build(repo, directory):
    # Import the worker and application from the same checkout as the driver.
    directory.mkdir()
    exe = directory / "server"
    script = ("from pathlib import Path\nimport sys\nfrom build import APP, worker\n"
              "worker.build(APP, Path(sys.argv[1]))")
    subprocess.run([sys.executable, "-B", "-c", script, exe], cwd=repo / SUITE, check=True)
    return exe


def paired(work, binaries, workers, cpu, rng):
    db = work / f"notes-{workers}.sqlite3"
    count = preflight(db, binaries, workers)
    output = expected(ROWS)
    digest = sha(db)
    keys = list(binaries)
    orders = [keys, keys[::-1]] * (PAIRS // 2)
    rng.shuffle(orders)
    samples = []
    for order in orders:
        results = {k: measure(binaries[k], db, output, cpu, workers) for k in order}
        if sha(db) != digest:
            raise ValueError("GET modified the synthetic database")
        samples.append({"order": order, "results": results})
    values = {k: [row["results"][k]["cpu_ns"] / BATCH for row in samples] for k in keys}
    medians = {k: median(v) for k, v in values.items()}
    faster = sum(new < old for new, old in zip(values["current"], values["previous"]))
    print(f"{workers} workers · {medians['previous']/1000:.3f} to "
          f"{medians['current']/1000:.3f} µs CPU per request · {faster}/{PAIRS} faster")
    return {"preflight_cases": count, "workers": workers, "requests_per_batch": BATCH,
            "warmup_per_client": WARMUP, "fixture_rows": len(ROWS), "database_sha256": digest,
            "output_sha256": hashlib.sha256(output).hexdigest(), "median_cpu_ns": medians,
            "current_faster": faster, "samples": samples}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("--json", type=Path, required=True)
    args = parser.parse_args()
    if args.json.exists() or not args.json.parent.is_dir():
        parser.error("choose a new report file in an existing directory")
    rng = random.Random(SEED)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        binaries = {name: build(repo, work / name) for name, repo in
                    (("previous", args.previous.resolve()), ("current", ROOT))}
        cpu = cpu_sampler(work)
        report = {"time_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                  "seed": SEED, "pairs": PAIRS,
                  "assembly_sha256": {k: sha(v.parent / "worker.s") for k, v in binaries.items()},
                  "cases": {str(n): paired(work, binaries, n, cpu, rng) for n in (1, 4)}}
    with args.json.open("x") as out:
        json.dump(report, out, indent=2)
        out.write("\n")


if __name__ == "__main__":
    main()
