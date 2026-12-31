"""Replay the stream reports without building or running any measured code."""
import argparse
import hashlib
import json
from pathlib import Path
import statistics
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "homepage/streams"))
from run import BENCH, DATA, SIMD, DRIVERS, ROWS, PINS, dependencies, digest, expected, orders


def require(test, label):
    if not test:
        raise ValueError(f"{label} mismatch")


def read(name, drivers, data, directory=HERE):
    raw = (directory / name).read_bytes()
    doc = json.loads(raw)
    require(doc["benchmark"] == BENCH and doc["simdjson_data"] == DATA and doc["simdjson"] == SIMD, "pins")
    require(doc["inputs_sha256"] == {k: v[1] for k, v in PINS.items()}, "input hashes")
    require(set(doc["rows"]) == set(ROWS), "task list")
    require(doc["rounds"] == 12 and doc["commands"] == drivers, "commands")
    require(doc["order"] == orders(list(drivers), 12), "trial order")
    require(set(doc["binaries_sha256"]) == set(drivers), "executables")
    for filename, passes in ROWS.items():
        row = doc["rows"][filename]
        require(row["passes"] == passes, filename)
        require(set(row["ns"]) == set(row["median_ns"]) == set(drivers), "implementation names")
        if data:
            blob = (data / filename).read_bytes()
            require(len(blob) == row["bytes"], "input size")
            require(row["stdout"].encode("ascii") == expected(blob, passes), "oracle")
        for lang in drivers:
            elapsed = row["ns"][lang]
            require(len(elapsed) == 12 and all(type(n) is int and n > 0 for n in elapsed), "samples")
            require(statistics.median(elapsed) == row["median_ns"][lang], "median")
            if data:
                require(digest(data / drivers[lang][0]) == doc["binaries_sha256"][lang], "binary")
    print(name, hashlib.sha256(raw).hexdigest())
    return doc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, help="also check original inputs, binaries and oracle")
    parser.add_argument("--reports", type=Path, default=HERE, help="directory with wall.json and paired.json")
    args = parser.parse_args()
    if args.data:
        dependencies(args.data)
    wall = read("wall.json", DRIVERS, args.data, args.reports)
    paired = read("paired.json", {"before": ["baseline"], "after": ["vela-json"]}, args.data, args.reports)
    require(wall["binaries_sha256"]["vela"] == paired["binaries_sha256"]["after"], "final build")
    require(wall["source_sha256"] == paired["source_sha256"], "comparison sources")
    require(wall["tools"] == paired["tools"], "toolchain versions")
    require(wall["revision"] == paired["revision"], "measurement revision")
    print("Median ms per complete traversal")
    print("input | Vela | Blood | Rust | simdjson | before | after | change in medians | median pair change | after faster")
    for filename in ROWS:
        main_row = wall["rows"][filename]
        pair = paired["rows"][filename]
        for field in ("passes", "bytes", "stdout"):
            require(main_row[field] == pair[field], field)
        values = [main_row["median_ns"][k] for k in DRIVERS]
        values.extend(pair["median_ns"][k] for k in ("before", "after"))
        ratios = [a / b for a, b in zip(pair["ns"]["after"], pair["ns"]["before"])]
        change = pair["median_ns"]["after"] / pair["median_ns"]["before"] - 1
        print(filename, *(f"{v / 1e6 / pair['passes']:.3f}" for v in values), f"{change:+.1%}",
              f"{statistics.median(ratios)-1:+.2%}", f"{sum(x < 1 for x in ratios)}/12", sep=" | ")


if __name__ == "__main__":
    main()
