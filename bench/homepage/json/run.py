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
import time

import corpora
from build import FLAGS, HERE, ROOT, streams

sys.path.insert(0, str(ROOT / "bench"))
import counters
import latin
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
# Enough cycles in the extra rounds to drown the variation of a start.
CYCLES = 100_000_000
HOLD = 8
# Linux uses one count for all programs of a case, from the input size.
DEFAULT_MIB = 16


def batch_size(size, mib):
    """Use the same number of extra rounds for every worker on one input."""
    return max(4, min(400, (mib << 20) // size))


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
    """CPU time of one case, for systems without process cycle counters."""
    samples = {name: {"cpu_ns": []} for name in table}
    for order in latin.complete(list(table), turns):
        for name in order:
            # Release the lock between programs, other work may be waiting.
            with lock.exclusive():
                pair = [child_cpu([*table[name], str(n)]) for n in (1, rounds + 1)]
            if any(status or stdout != want for status, stdout, _, _ in pair):
                raise ValueError(f"{name} changed its output")
            for key, values in samples[name].items():
                values.append((pair[1][3][key] - pair[0][3][key]) / rounds)
    return samples


def measure_cases(work, turns, notes=None):
    """Measure {case: (commands, expected output)} in one schedule.

    Each case gets at least this many turns, filled up to complete cycles of a
    balanced order. Cases with more programs can need more turns than others.
    Add the start and the load average of every sample to notes, if given.
    """
    samples = {case: {name: {"cycles": [], "instructions": [], "cpu_ns": []} for name in table}
               for case, (table, _) in work.items()}
    rounds = {}
    plan = {case: latin.complete(list(table), turns) for case, (table, _) in work.items()}
    order = [(case, name) for turn in range(max(map(len, plan.values()))) for case, rows in plan.items()
             if turn < len(rows) for name in rows[turn]]
    while order:
        # Hold the lock for a few seconds at most, other work may be waiting.
        pairs = []
        with lock.exclusive():
            start = time.monotonic()
            while order and time.monotonic() - start < HOLD:
                case, name = order.pop(0)
                command = work[case][0][name]
                if (case, name) not in rounds:
                    # Programs differ by a factor of fifty, so each gets its own count.
                    one, nine = (counters.measure([*command, n])[3]["cycles"] for n in ("1", "9"))
                    rounds[case, name] = max(4, min(5000, CYCLES * 8 // max(nine - one, 1)))
                n = rounds[case, name]
                if notes is not None:
                    note = notes.setdefault(case, {}).setdefault(name, {"started": [], "load_1m": []})
                    note["started"].append(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
                    note["load_1m"].append(os.getloadavg()[0])
                pairs.append((case, name, [counters.measure([*command, str(k)]) for k in (1, n + 1)]))
        for case, name, pair in pairs:
            want = work[case][1]
            if any(status or stdout != want for status, stdout, _, _ in pair):
                raise ValueError(f"{case}: {name} changed its output")
            for key, values in samples[case][name].items():
                values.append((pair[1][3][key] - pair[0][3][key]) / rounds[case, name])
    return samples, rounds


def report(case, size, samples):
    """Return rows of cycles per input byte and a verdict against each rival.

    Linux reports descriptive CPU costs. Only macOS can judge by cycles.
    """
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
    parser.add_argument("--turns", type=int, default=0, help="least number of measured turns, 10 or more for a verdict. "
                        "Each case gets as many more as a balanced order of its programs needs")
    parser.add_argument("--mib", type=int, default=DEFAULT_MIB, help="Linux target MiB per sample before rounding to 4..400 extra rounds")
    parser.add_argument("--case", action="append", help="only cases containing this text")
    parser.add_argument("--also", action="append", default=[], metavar="NAME=BINARY", help="another Vela build")
    parser.add_argument("--also-for", default=",".join(PROGRAMS), help="modes that it takes part in, such as filter,minify")
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    if args.mib <= 0:
        parser.error("--mib must be positive")
    if args.turns:
        lock.refuse_held_back()
    directory = args.out.resolve()
    extra = [(name, Path(binary).resolve()) for name, binary in (item.split("=", 1) for item in args.also)]
    result = {"revision": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
              "flags": FLAGS, "load_1m": os.getloadavg()[0], "cases": {}}
    if not counters.available:
        result.update(clock="child user + system CPU ns", platform=sys.platform,
                      partial=sorted(PARTIAL), turns=args.turns, batch_mib=args.mib, binaries_sha256={})
    work, sizes = {}, {}
    for case, (mode, path, want) in corpora.write(directory, directory / "citm_catalog.json").items():
        if args.case and not any(text in case for text in args.case):
            continue
        sizes[case] = path.stat().st_size
        table = commands(directory, mode, path, extra if mode in args.also_for.split(",") else ())
        verify(table, want, 3)
        print(f"{case}: {len(table)} programs match the oracle", flush=True)
        work[case] = table, want
        if args.turns and counters.available:
            result["priority"] = lock.priority()
            result.setdefault("binaries_sha256", {}).update({name: streams.digest(Path(cmd[0])) for name, cmd in table.items()})
        if args.turns and not counters.available:
            size, count = sizes[case], batch_size(sizes[case], args.mib)
            for name, (program, *_) in table.items():
                result["binaries_sha256"][name] = streams.digest(Path(program))
            samples = measure(table, want, count, args.turns)
            result["cases"][case] = {"bytes": size, "rounds": count, "samples": samples, "order": latin.complete(list(table), args.turns),
                                     "summary": report(case, size, samples), "input_sha256": streams.digest(path),
                                     "output_sha256": hashlib.sha256(want).hexdigest()}
    notes = {}
    measured, rounds = measure_cases(work, args.turns, notes) if args.turns and counters.available else ({}, {})
    for case, samples in measured.items():
        result["cases"][case] = {"bytes": sizes[case], "samples": samples, "order": latin.complete(list(samples), args.turns),
                                 "rounds": {name: rounds[case, name] for name in samples}, "notes": notes[case],
                                 "input_sha256": streams.digest(Path(work[case][0]["vela"][2])),
                                 "summary": report(case, sizes[case], samples)}
    # A program that starts after a wait can find a slower clock.
    result["lock_waited_s"] = round(lock.waited, 1)
    if args.json:
        args.json.write_text(json.dumps(result, indent=1) + "\n")
