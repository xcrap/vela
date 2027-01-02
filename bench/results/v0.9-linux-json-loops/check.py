"""Repeat selected head-to-head workloads on one logical CPU and verify the samples."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "v0.9-linux-churn/runtime"))
import repeat


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, help="directory with the three full-suite workers")
    parser.add_argument("--report", type=Path, default=HERE / "repeat.json")
    args = parser.parse_args()
    repeat.ROWS = ("interner_100k", "map_str_insert", "map_count_words",
                   "map_insert_u64", "nested_map_vec_mut", "hashmap", "vec_sort_str",
                   "vec_sort_u64", "wire_varint_codec", "diff_10k", "ast_enum_fold",
                   "fails_propagate", "alloc_churn_mixed", "arena_alloc_20k", "nbody",
                   "hex_encode", "hex_decode", "str_push", "str_join", "bytes_push",
                   "vec_push", "vec_push_pop", "json_parse", "zstd_decompress",
                   "f64_parse_and_fmt")
    raw = (HERE / "first-full.json").read_bytes()
    full = json.loads(raw)
    digest = hashlib.sha256(raw).hexdigest()
    if args.run:
        repeat.require(not args.report.exists(), "choose a fresh output file")
        data = repeat.collect(args.run.resolve(), full)
        data["full_sha256"] = digest
    else:
        data = json.loads(args.report.read_bytes())
    repeat.replay(data, full, digest)
    if args.run:
        with args.report.open("x") as f:
            json.dump(data, f, indent=2)
            f.write("\n")


if __name__ == "__main__":
    main()
