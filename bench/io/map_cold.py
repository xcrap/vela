"""Mapped files against copies when the file is not in the page cache.

Each sample reads a new APFS clone. A clone shares the blocks of its
original on disk but has a page cache of its own, so the first read goes to
the SSD and nothing else on the machine loses its cache. The SSD can still
have a cache. Programs and answers come from cases/map.py. The benchmark
lock is held for one round, a few seconds, at a time."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import harness  # noqa: E402

MIB = 1 << 20
SIZES = [("1 MiB", MIB), ("16 MiB", 16 * MIB + 777), ("256 MiB", 256 * MIB + 5), ("1 GiB", 1024 * MIB)]


def sample(argv, env, out):
    with open(out, "wb") as sink:
        start = time.perf_counter_ns()
        pid = os.posix_spawn(argv[0], argv, env, file_actions=[(os.POSIX_SPAWN_DUP2, sink.fileno(), 1)])
        _, status, usage = os.wait4(pid, 0)
        wall = time.perf_counter_ns() - start
    return status, {"wall_ns": wall, "cpu_ns": round((usage.ru_utime + usage.ru_stime) * 1e9), "max_rss": usage.ru_maxrss}


def show(row):
    print(row["case"])
    middle = {n: [statistics.median(s[k] for s in v) / 1e6 for k in ("wall_ns", "cpu_ns")] for n, v in row["samples"].items()}
    for name, (wall, cpu) in sorted(middle.items(), key=lambda item: item[1]):
        note = "" if name in row["native"] else "  (library)"
        print(f"  {name:22} wall {wall:9.2f} ms  cpu {cpu:9.2f} ms{note}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", default=harness.ROOT / ".build/io-bench")
    parser.add_argument("--kind", choices=("line", "page", "one"), default="line")
    parser.add_argument("--rounds", type=int, default=5)
    parser.add_argument("--only", help="run sizes whose name contains this text")
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    ctx = harness.Context(args.work, "full")
    area = harness.load("map")
    if not (ctx.bin / "map_blood").exists():
        area.build(ctx)
    clone, out, rows = ctx.data / "map-cold", ctx.work / "stdout-cold", []
    for name, size in SIZES:
        if args.only and args.only not in name:
            continue
        path, block = area.fixture(ctx, size)
        commands = area.commands(ctx, args.kind, 1, clone)
        rows.append({"case": f"cold {args.kind} {name}", "bytes": size, "native": list(area.NATIVE), "path": path,
                     "want": f"{area.answer(args.kind, size, block)}\n".encode(), "commands": commands,
                     "samples": {n: [] for n in commands}})
    for turn in range(args.rounds):
        with open(harness.LOCK, "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            for row in rows:
                names = list(row["commands"])
                names = names[turn % len(names):] + names[:turn % len(names)]
                for method in names:
                    clone.unlink(missing_ok=True)
                    subprocess.run(["cp", "-c", row["path"], clone], check=True)
                    status, taken = sample([str(a) for a in row["commands"][method]], ctx.env, out)
                    if status or out.read_bytes() != row["want"]:
                        raise ValueError(f"{row['case']} {method} is wrong")
                    row["samples"][method].append(taken)
        clone.unlink(missing_ok=True)
    for row in rows:
        for key in ("path", "want", "commands"):
            del row[key]
        show(row)
    if args.json:
        args.json.write_text(json.dumps({"load": os.getloadavg(), "rows": rows}, indent=1) + "\n")


if __name__ == "__main__":
    main()
