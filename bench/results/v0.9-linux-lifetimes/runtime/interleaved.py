"""Separate packet batch size from work performed between packet calls."""
import argparse
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
import runpy
from statistics import median
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parents[1]
RESIDENT = RESULTS / "v0.9-linux-packets/paired/resident.py"
BATCHES = (1, 2, 7)
ROUNDS = 24
BUILDS = ("before", "after")

MAIN = r"""
extern u64 strings(u64, u64) __asm__("vx_user.vela_strings");
extern u64 bins(u64, u64) __asm__("vx_user.vela_heap");
extern u64 window(u64, u64) __asm__("vx_user.vela_window");
extern u64 counts(u64, u64) __asm__("vx_user.vela_counts");

static u64 ticks(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_THREAD_CPUTIME_ID, &t)) exit(2);
    return 1000000000ull*t.tv_sec + t.tv_nsec;
}

int main(void) {
    int r, mixed, batch;
    while (scanf("%d%d%d", &r, &mixed, &batch) == 3) {
        const u64 delta = r < 0 ? 0 : (r * 11 + 1) % 64;
        const u64 n = 1048576 + delta;
        const u64 seed = 0x82ad92c7ull + (r + 1) * 0x100008007ull;
        const u64 want = ref_packets(n, seed);
        const u64 labels = mixed ? ref_strings(50000 + delta, seed) : 0;
        const u64 table = mixed ? ref_counts(50000 + delta, seed) : 0;
        const u64 histogram = mixed == 2 ? ref_heap(2000000 + delta, seed) : 0;
        const u64 rolling = mixed == 2 ? ref_window(2000000 + delta, seed) : 0;
        const u64 start = ticks();
        // Keep the pressure level independent of the current pilot.
        // These are the previous strict run's Vela batch counts.
        if (mixed) {
            for (int k = 0; k < (mixed == 2 ? 13 : 1); k++)
                if (strings(50000 + delta, seed) != labels) return 3;
            if (mixed == 2) {
                for (int k = 0; k < 7; k++)
                    if (bins(2000000 + delta, seed) != histogram) return 7;
                for (int k = 0; k < 4; k++)
                    if (window(2000000 + delta, seed) != rolling) return 8;
            }
            for (int k = 0; k < (mixed == 2 ? 4 : 1); k++)
                if (counts(50000 + delta, seed) != table) return 9;
        }
        struct rusage before, after;
        if (getrusage(RUSAGE_SELF, &before)) return 4;
        const u64 packet_start = ticks();
        for (int i = 0; i < batch; ++i)
            if (packets(n, seed) != want) return 5;
        const u64 end = ticks();
        if (getrusage(RUSAGE_SELF, &after)) return 6;
        printf("%" PRIu64 " %" PRIu64 " %ld %" PRIu64 "\n",
               end-packet_start, end-start, after.ru_minflt-before.ru_minflt, want);
        fflush(stdout);
    }
    return 0;
}
"""


def driver(header):
    original = Path("bench/driver.c").read_text()
    functions = []
    for name in ("strings", "counts", "packets", "heap", "window"):
        pos = original.index("static u64 ref_" + name + "(")
        functions.append(original[pos:original.index("\n}", pos) + 2])
    return header + "#include <string.h>\n" + "\n".join(functions) + MAIN


def require(ok, label):
    if not ok:
        raise ValueError(label)


def conditions():
    for batch in BATCHES:
        for mixed in range(3):
            yield batch, mixed


def measure(exes, batch, mixed):
    rows = []
    with ExitStack() as stack:
        workers = [stack.enter_context(subprocess.Popen(
            [exe], text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        )) for exe in exes]
        for r in range(-1, ROUNDS):
            order = BUILDS if r % 2 == 0 else BUILDS[::-1]
            row = {}
            for name in order:
                child = workers[BUILDS.index(name)]
                print(r, int(mixed), batch, file=child.stdin, flush=True)
                ns, total, faults, result = map(int, child.stdout.readline().split())
                row[name] = dict(packet_ns=ns, total_ns=total, faults=faults, result=str(result))
            rows.append(row)
    require(all(worker.returncode == 0 for worker in workers), "worker status")
    return rows


def collect(directories, resident):
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "probe.c"
        source.write_text(driver(resident["HEADER"]))
        exes = [Path(tmp) / name for name in BUILDS]
        builds = [resident["prepare"](path.resolve(), source, exe)
                  for path, exe in zip(directories, exes, strict=True)]
        return dict(builds=builds, driver=sha256(source.read_bytes()).hexdigest(),
                    cases=[dict(batch=n, mixed=m, samples=measure(exes, n, m))
                           for n, m in conditions()])


def replay(data, resident, reference, packet_report):
    require(data["driver"] == sha256(driver(resident["HEADER"]).encode()).hexdigest(), "driver")
    for build, recorded in zip(data["builds"], packet_report["builds"], strict=True):
        for key in ("compiler", "assembly", "obj", "ld"):
            require(build[key] == recorded[key], key)
    answers = [s["result_u64"] for s in reference["cases"]["packets"]["samples"]]
    require(len(answers) == ROUNDS, "answer count")
    print("batch,mixed,old_ms,new_ms,lower_after,old_faults,new_faults,old_total_ms,new_total_ms")
    for (n, mixed), case in zip(conditions(), data["cases"], strict=True):
        require(case["batch"] == n and type(case["mixed"]) is int and case["mixed"] == mixed, "conditions")
        samples = case["samples"]
        require(len(samples) == ROUNDS + 1, "sample count")
        for r, sample in enumerate(samples, start=-1):
            require(tuple(sample) == (BUILDS if r % 2 == 0 else BUILDS[::-1]), "order")
            for row in sample.values():
                require(all(type(row[k]) is int for k in ("packet_ns", "total_ns", "faults"))
                        and 0 < row["packet_ns"] <= row["total_ns"] and row["faults"] >= 0, "counter")
                if r >= 0:
                    require(row["result"] == answers[r], "answer")
        pairs = samples[1:]
        def medians(key):
            return [median(row[name][key] for row in pairs) for name in BUILDS]
        wins = sum(r["after"]["packet_ns"] < r["before"]["packet_ns"] for r in pairs)
        print(n, int(mixed), *(f"{v/n/1e6:.4f}" for v in medians("packet_ns")), wins,
              *medians("faults"), *(f"{v/1e6:.4f}" for v in medians("total_ns")), sep=",")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", nargs=2, type=Path, metavar=("BEFORE", "AFTER"))
    parser.add_argument("--report", type=Path, default=HERE / "interleaved.json")
    parser.add_argument("--kernels", type=Path, default=HERE.parent / "kernels.json")
    parser.add_argument("--packets", type=Path, default=HERE / "packets.json")
    args = parser.parse_args()
    resident = runpy.run_path(str(RESIDENT))
    reference = json.loads(args.kernels.read_text())
    packets = json.loads(args.packets.read_text())
    if args.run:
        require(not args.report.exists(), "use a fresh report path")
        data = collect(args.run, resident)
        replay(data, resident, reference, packets)
        with args.report.open("x") as f:
            json.dump(data, f, indent=2)
            f.write("\n")
    else:
        replay(json.loads(args.report.read_text()), resident, reference, packets)


if __name__ == "__main__":
    main()
