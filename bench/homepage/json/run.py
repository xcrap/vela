"""Check every JSON transform against the Python oracle, then measure it.

Each sample is the difference between a process with many rounds and one with
a single round, divided by the extra rounds. Startup, reading the input,
splitting it into strings, the first growth of the output buffer and printing
the result are in both, so they cancel out.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import resource
import statistics
import subprocess
import sys
import tempfile

import corpora
from build import FLAGS, HERE, ROOT, streams

sys.path.insert(0, str(ROOT / "bench"))
import counters
import lock

spec = importlib.util.spec_from_file_location("native_run", ROOT / "bench/run.py")
native = importlib.util.module_from_spec(spec)
spec.loader.exec_module(native)

# Every way a library can do the work. `partial` ones check less of the input
# than the others, so they are reported but never decide a verdict.
PROGRAMS = {
    "quote": {"vela": ("vela", "quote"), "rust": ("rust", "quote"), "blood": ("blood", "quote"),
              "simdjson": ("simdjson", "quote"), "simdjson loop": ("simdjson", "quote-loop")},
    "filter": {"vela": ("vela", "filter"), "rust raw": ("rust", "filter"), "rust typed": ("rust", "filter-typed"),
               "blood raw": ("blood", "filter"), "blood typed": ("blood", "filter-typed"), "simdjson dom": ("simdjson", "filter"),
               "simdjson on-demand": ("simdjson", "filter-ondemand")},
    "minify": {"vela": ("vela", "minify"), "rust": ("rust", "minify"), "blood doc": ("blood", "minify"),
               "blood pull": ("blood", "minify-pull"), "simdjson parse + minify": ("simdjson", "minify"),
               "simdjson minify": ("simdjson", "minify-unchecked")},
}
PARTIAL = {"simdjson on-demand", "simdjson minify"}
BYTES = 16 << 20


def commands(out, mode, path, extra=()):
    table = {name: [str(out / f"{binary}-transform"), how, str(path)] for name, (binary, how) in PROGRAMS[mode].items()}
    for name, binary in extra:
        table[name] = [str(binary), mode, str(path)]
    return table


def verify(table, want, rounds):
    """Compare the complete output, after one round and after several."""
    for name, command in table.items():
        for n in (1, rounds):
            run = subprocess.run([*command, str(n)], capture_output=True, timeout=300)
            if run.returncode or run.stdout != want:
                at = next((i for i, (a, b) in enumerate(zip(run.stdout, want)) if a != b), min(len(run.stdout), len(want)))
                raise ValueError(f"{name} differs at byte {at}: {run.stdout[at-30:at+30]!r}, "
                                 f"expected {want[at-30:at+30]!r}, {run.stderr[-200:]!r}")


def child_cpu(command):
    """CPU of one serial child, including system time. Only this runner reaps it."""
    def total():
        u = resource.getrusage(resource.RUSAGE_CHILDREN)
        return round((u.ru_utime + u.ru_stime) * 1e9)

    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        start = total()
        child = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=out, stderr=err, timeout=120)
        elapsed = total() - start
        out.seek(0)
        err.seek(0)
        return child.returncode, out.read(), err.read(), {"cpu_ns": elapsed}


def measure(table, want, rounds, turns):
    clock = counters.measure if counters.available else child_cpu
    keys = ("cycles", "instructions", "cpu_ns") if counters.available else ("cpu_ns",)
    samples = {name: {key: [] for key in keys} for name in table}
    names = list(table)
    for turn in range(turns):
        order = names[turn % len(names):] + names[:turn % len(names)]
        for name in order if turn % 2 else order[::-1]:
            # Release the lock between programs, other work may be waiting.
            with lock.exclusive():
                pair = [clock([*table[name], str(n)]) for n in (1, rounds + 1)]
            if any(status or stdout != want for status, stdout, _, _ in pair):
                raise ValueError(f"{name} changed its output")
            for key, values in samples[name].items():
                values.append((pair[1][3][key] - pair[0][3][key]) / rounds)
    return samples


def report(case, size, samples):
    """Linux reports descriptive CPU costs. Only macOS can judge by cycles."""
    if "cycles" not in samples["vela"]:
        print(f"{case}, {size} bytes")
        rows = {}
        for name, sample in samples.items():
            value = statistics.median(sample["cpu_ns"]) / size
            rows[name] = {"cpu_ns_per_byte": value}
            print(f"  {name:24} {value:7.3f} CPU ns/byte" + ("  (checks less)" if name in PARTIAL else ""))
        return rows
    ours = samples["vela"]["cycles"]
    row = {}
    for name, sample in samples.items():
        row[name] = {"cycles_per_byte": statistics.median(sample["cycles"]) / size,
                     "instructions_per_byte": statistics.median(sample["instructions"]) / size,
                     "cpu_ns_per_byte": statistics.median(sample["cpu_ns"]) / size}
        if name != "vela":
            row[name].update(native.compare(ours, sample["cycles"]))
    print(f"{case}, {size} bytes")
    for name, r in row.items():
        print(f"  {name:24} {r['cycles_per_byte']:7.3f} cycles/byte {r['instructions_per_byte']:7.2f} instructions"
              + (f"   vela/rival {r['vela_time_over_rival']:.3f} {r['verdict']}" if name != "vela" else "")
              + ("  (checks less)" if name in PARTIAL else ""), flush=True)
    return row


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("out", type=Path, help="a finished build.py directory")
    parser.add_argument("--turns", type=int, default=0, help="measured turns, at least 10 for a verdict")
    parser.add_argument("--case", action="append", help="only cases containing this text")
    parser.add_argument("--also", action="append", default=[], metavar="NAME=BINARY", help="another Vela build")
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    directory = args.out.resolve()
    extra = [(name, Path(binary).resolve()) for name, binary in (item.split("=", 1) for item in args.also)]
    result = {"revision": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
              "flags": FLAGS, "load_1m": os.getloadavg()[0], "cases": {}}
    if not counters.available:
        result.update(clock="child user + system CPU ns", platform=sys.platform,
                      partial=sorted(PARTIAL), turns=args.turns, binaries_sha256={})
    for case, (mode, path, want) in corpora.write(directory, directory / "citm_catalog.json").items():
        if args.case and not any(text in case for text in args.case):
            continue
        size = path.stat().st_size
        rounds = max(4, min(400, BYTES // size))
        table = commands(directory, mode, path, extra)
        verify(table, want, 3)
        if not args.turns:
            print(f"{case}: {len(table)} programs match the oracle")
            continue
        if not counters.available:
            for name, (program, *_) in table.items():
                result["binaries_sha256"][name] = streams.digest(Path(program))
        samples = measure(table, want, rounds, args.turns)
        result["cases"][case] = {"bytes": size, "rounds": rounds, "samples": samples, "summary": report(case, size, samples)}
        if not counters.available:
            result["cases"][case].update(input_sha256=streams.digest(path),
                                         output_sha256=hashlib.sha256(want).hexdigest())
    if args.json:
        args.json.write_text(json.dumps(result, indent=1) + "\n")
