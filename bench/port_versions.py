"""Interleave two Vela builds on selected rows from the pinned 41-workload suite."""
import argparse
import datetime
import json
from pathlib import Path
import random
from statistics import median
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SUITE = Path("bench/upstream/full")
sys.path.insert(0, str(ROOT / SUITE))
from build import REV, setup, sha  # noqa: E402
from run import run_one  # noqa: E402

PAIRS = 30
SEED = 606
LABELS = ("earlier", "current")


def compile_version(root, reference, work):
    """Use each checkout's own driver, Vela code and native adapters."""
    work.mkdir()
    report = json.loads(reference.read_bytes())
    if report["upstream_commit"] != REV:
        raise ValueError(f"{reference} uses another upstream revision")
    env = report["environment"]
    for file, digest in env["source_sha256"].items():
        if sha(root / SUITE / file) != digest:
            raise ValueError(f"{file} differs from {reference}")
    # A subprocess keeps the two checkouts' imports and build paths isolated.
    script = ("from build import setup, build_vela, ROOT, read\n"
              "import json, sys\nfrom pathlib import Path\n"
              "setup()\nmeta = build_vela(Path(sys.argv[1]))\n"
              "meta['vela'] = read(ROOT / 'vela', '--version')\n"
              "Path(sys.argv[1], 'build.json').write_text(json.dumps(meta))")
    subprocess.run([sys.executable, "-B", "-c", script, work], cwd=root / SUITE, check=True)
    metadata = json.loads((work / "build.json").read_bytes())
    for field, value in metadata.items():
        if env[field] != value:
            raise ValueError(f"{field} differs from {reference}")
    metadata["executable_sha256"] = sha(work / "vx")
    metadata["objects"] = {p.name: sha(p) for p in sorted(work.glob("*.o"))}
    return metadata


def paired(paths, name, checksum, rng):
    orders = [LABELS, LABELS[::-1]] * (PAIRS // 2)
    rng.shuffle(orders)
    samples = []
    for order in orders:
        times = {key: run_one(paths[key], "vela", name, checksum) for key in order}
        samples.append({"order": order, "wall_ns": times})
    medians = {k: median(s["wall_ns"][k] for s in samples) for k in LABELS}
    faster = sum(s["wall_ns"]["current"] < s["wall_ns"]["earlier"] for s in samples)
    print(f"{name} · {medians['earlier']/1e6:.4f} to {medians['current']/1e6:.4f} ms · "
          f"{faster}/{PAIRS} faster", flush=True)
    return {"median_ns": medians, "checksum": checksum, "current_faster": faster,
            "samples": samples}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path, help="previous Vela checkout")
    parser.add_argument("earlier_report", type=Path, help="previous full.json")
    parser.add_argument("current_report", type=Path, help="current full.json")
    parser.add_argument("rows", nargs="+", help="distinct workload names in measurement order")
    parser.add_argument("--json", type=Path, required=True)
    args = parser.parse_args()
    if args.json.exists() or not args.json.parent.is_dir():
        parser.error("choose a new report file in an existing directory")
    golden = setup()
    if len(set(args.rows)) != len(args.rows) or not set(args.rows) <= golden.keys():
        parser.error("supply each selected workload once, using its pinned name")
    rng = random.Random(SEED)
    with tempfile.TemporaryDirectory() as tmp:
        paths = {label: Path(tmp).resolve() / label for label in LABELS}
        versions = {"earlier": compile_version(args.previous.resolve(), args.earlier_report,
                                               paths["earlier"]),
                    "current": compile_version(ROOT, args.current_report, paths["current"])}
        cases = {k: paired(paths, k, golden[k], rng) for k in args.rows}
    report = {"time_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
              "versions": versions, "seed": SEED, "samples_per_process": 5, "pairs": PAIRS,
              "metric": "paired process medians, elapsed ns", "cases": cases}
    with args.json.open("x") as out:
        json.dump(report, out, indent=2)


if __name__ == "__main__":
    main()
