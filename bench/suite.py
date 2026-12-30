#!/usr/bin/env python3
"""Run the five-language comparisons serially and save each raw report."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def measure(folder, name, *command):
    output = folder / (name + ".json")
    print(f"\n--- {name} ---", flush=True)
    job = subprocess.run([*command, "--json", output], cwd=ROOT)
    # A strict run writes its JSON before returning 2 for a performance miss.
    # An argument error can also exit 2, but will not produce that report.
    if job.returncode not in (0, 2) or not output.is_file():
        raise ValueError(f"{name} failed (exit {job.returncode})")
    result = json.loads(output.read_text())
    passed = result.get("strict_pass", True)
    if job.returncode != (0 if passed else 2):
        raise ValueError(f"{name} status and report disagree")
    return passed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="new directory for this snapshot")
    parser.add_argument("--tokscale", type=Path, help="also compare against this native Tokscale binary")
    parser.add_argument("--full", action="store_true", help="also measure all 41 BVR rows in three languages")
    parser.add_argument("--repeat-full", action="store_true", help="repeat all 41 rows with a fresh build")
    parser.add_argument("--web", action="store_true", help="compare the native notebook with one and four workers")
    parser.add_argument("--repeat-web", action="store_true", help="run both notebook concurrency levels twice")
    parser.add_argument("--repeat-apps", action="store_true", help="repeat the CLI, HTTP and TCP client comparisons")
    args = parser.parse_args()
    # Every comparison in a snapshot uses the same compiler and runtime.
    os.environ.setdefault("VELA_DRIVER", "reference")
    folder = args.directory.resolve()
    folder.mkdir(parents=True, exist_ok=False)
    py = sys.executable
    results = [
        measure(folder, "kernels", "./vela", "verify"),
        measure(folder, "apps", py, "apps/bench.py", "--strict"),
        measure(folder, "http", py, "apps/vela-httpbench/bench.py", "--strict"),
        measure(folder, "structured", py, "apps/vela-httpbench/bench.py", "--structured", "--strict"),
        measure(folder, "tcp", py, "apps/vela-netbench/bench.py", "--strict"),
        measure(folder, "fanout", py, "apps/vela-netbench/bench.py", "--fanout", "--strict"),
        measure(folder, "upstream", py, "bench/upstream/run.py", "--strict"),
        measure(folder, "extra", py, "bench/extra.py", "--input", folder / "kernels.json", "--rounds", "24"),
    ]
    def notebook(suffix):
        for name, count in (("web", "1"), ("pool", "4")):
            results.append(measure(folder, name + suffix, py, "packages/vela-web/bench/run.py",
                                   "--strict", "--workers", count))

    if args.web or args.repeat_web:
        notebook("")
    if args.tokscale:
        measure(folder, "tokens", py, "apps/vela-tokens/local/compare.py", "--tokscale", args.tokscale.resolve())
    results.append(measure(folder, "repeat", "./vela", "bench", "--strict"))
    results.append(measure(folder, "upstream-repeat", py, "bench/upstream/run.py", "--strict"))
    if args.repeat_apps:
        results.append(measure(folder, "apps-repeat", py, "apps/bench.py", "--strict"))
        results.append(measure(folder, "http-repeat", py, "apps/vela-httpbench/bench.py", "--strict"))
        results.append(measure(folder, "structured-repeat", py, "apps/vela-httpbench/bench.py", "--structured", "--strict"))
        results.append(measure(folder, "tcp-repeat", py, "apps/vela-netbench/bench.py", "--strict"))
        results.append(measure(folder, "fanout-repeat", py, "apps/vela-netbench/bench.py", "--fanout", "--strict"))
    if args.repeat_web:
        notebook("-repeat")
    if args.full or args.repeat_full:
        # The full official driver reports wall times and has no CPU gate.
        # Its exit status still enforces every checksum in all three workers.
        names = ["full", "full-repeat"] if args.repeat_full else ["full"]
        for name in names:
            print(f"\n--- {name} ---", flush=True)
            output = folder / (name + ".json")
            subprocess.run([py, "bench/upstream/full/run.py", "--json", output], check=True, cwd=ROOT)
            if len(json.loads(output.read_text())["cases"]) != 41:
                raise ValueError("Incomplete full BVR report")
    print(f"\nReports in {folder}")
    return 0 if all(results) else 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"Suite stopped: {error}")
