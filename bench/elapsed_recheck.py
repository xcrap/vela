"""Recheck every missed four-pass lead without replacing the original results."""
import argparse
import datetime
import json
from pathlib import Path
import sys
import tempfile

from audit import check, missed_leads, replay_recheck
from upstream.full.build import HERE, ROOT, REV, build, setup

# Use the full suite's worker protocol and checksum checks unchanged.
sys.path.insert(0, str(HERE))
from upstream.full.run import measure  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="directory with all four full-suite reports")
    args = parser.parse_args()
    output = args.folder / "elapsed-recheck.json"
    if output.exists():
        parser.error("Choose a directory without a previous recheck")
    reports = [json.loads((args.folder / (key + ".json")).read_bytes())
               for key in ("full", "full-repeat", "full-3", "full-4")]
    names = missed_leads(reports)
    if not names:
        print("No misses in four passes")
        return
    golden = {k: v for k, v in setup().items() if k in names}
    scratch = ROOT / ".build"
    scratch.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="recheck-", dir=scratch) as name:
        work = Path(name)
        env = build(work)
        check(env == reports[0]["environment"], "different build or environment")
        print("Workload                      Vela      Blood       Rust  (ms)")
        cases = measure(work, golden, 30)
    report = {"time_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
              "upstream_commit": REV, "environment": env, "orders_per_row": 30,
              "samples_per_process": 5, "metric": "median of per-process median elapsed ns",
              "strict_pass": None, "cases": cases}
    replay_recheck(report, reports)
    with output.open("x") as f:
        json.dump(report, f, indent=2)
        f.write("\n")


if __name__ == "__main__":
    main()
