"""Replay the numerical compiler experiments from the archived CPU samples."""
import hashlib
import json
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
BENCH = HERE.parents[2]
BASE = "446c9633ca280080672731e73aca147750aacdb3"
REPORTS = ("base-r3", "base-r7", "r3-r7", "base-r10", "r7-r10")
ROWS = ("smooth", "nbody", "particles")
PAIRS = 12


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def smooth_answer(i):
    # The upper 32 bits of the wrapping recurrence never enter the sample.
    state = 0x82ad92c7 + (i + 1) * 0x100008007
    level = 0.0
    score = 0
    for _ in range(1_000_000 + (i * 11 + 1) % 64):
        state = (state * 1664525 + 1013904223) & 0xffffffff
        level += ((state >> 16) - level) / 8.0
        score += int(level * 65536.0)
    return score


def replay():
    sums = BENCH / "upstream/full/sums.tsv"
    expected = dict(line.split() for line in sums.read_text().splitlines() if not line.startswith("#"))
    answers = {name: [int(expected[name])] * PAIRS for name in ROWS[1:]}
    answers["smooth"] = [smooth_answer(i) for i in range(PAIRS)]
    binaries = {}
    print("| Builds | Workload | Paired ratio | Before ms | After ms | Faster | Tied | Slower |")
    print("| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |")
    for run in REPORTS:
        report = json.loads((HERE / f"{run}.json").read_bytes())
        assert report["source_base"] == BASE and report["labels"] == run.split("-")
        assert report["golden"] == sha(sums)
        assert report["smooth_reference_sha256"] == sha(BENCH / "driver.c")
        assert report["pairs"] == PAIRS and report["cpus"] == [0, 1, 2, 3, 4]
        assert report["order"] == "alternate, baseline first on even pairs, same core per pair"
        assert set(report["cases"]) == set(ROWS)
        for name in ROWS:
            row = report["cases"][name]
            assert row["answers"] == answers[name]
            clock = ("CLOCK_THREAD_CPUTIME_ID over 16 checked invocations" if name == "smooth"
                     else "fresh process user+system via wait4 per invocation")
            assert row["clock"] == clock
            assert len(row["binary_sha256"]) == 2
            for label, digest in zip(report["labels"], row["binary_sha256"]):
                key = label, "smooth" if name == "smooth" else "vx"
                assert len(bytes.fromhex(digest)) == 32
                assert binaries.setdefault(key, digest) == digest
            samples = row["cpu_ns"]
            assert len(samples) == PAIRS
            assert all(len(p) == 2 and all(type(t) == int and t > 0 for t in p) for p in samples)
            divisor = 16_000_000 if name == "smooth" else 1_000_000
            before, after = (median(values) / divisor for values in zip(*samples))
            ratio = median(y / x for x, y in samples)
            faster = sum(y < x for x, y in samples)
            tied = sum(y == x for x, y in samples)
            print(f"| [{run}]({run}.json) | {name} | {ratio:.4f} | {before:.3f} | {after:.3f} | "
                  f"{faster} | {tied} | {PAIRS - faster - tied} |")


if __name__ == "__main__":
    replay()
