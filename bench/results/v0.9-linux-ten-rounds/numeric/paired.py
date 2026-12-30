"""Repeat one comparison with Vela-only workers on an idle Linux host."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

BASE = "446c9633ca280080672731e73aca147750aacdb3"
PAIRS = 12


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sample(folder, row, index, sums):
    if row == "smooth":
        answer, ns = subprocess.check_output([folder / "smooth", str(index)]).split()
        return int(answer), int(ns)
    with subprocess.Popen([folder / "vx", row], stdout=subprocess.PIPE,
                          env=dict(os.environ, BVR_CHECK="1")) as proc:
        _, status, usage = os.wait4(proc.pid, 0)
        proc.returncode = os.waitstatus_to_exitcode(status)
        data = proc.stdout.read().decode().split()
        if proc.returncode or data != ["ROW", row, sums[row], "0"]:
            raise ValueError((folder, row, data))
        return int(sums[row]), round(1e9 * (usage.ru_utime + usage.ru_stime))


def compare(folders):
    pins = Path("bench/upstream/full/sums.tsv")
    if sha(pins) != "01e4ce8f38fb925f04dcae5d20b6a2db786863f494bd5fff31e99e80f84a18af":
        raise ValueError("unexpected full suite golden file")
    if sha(Path("bench/driver.c")) != "4a87de8d7f4efcad1bee8a945f0449eabeb820f7f8858c1dfdb40e9f5fb46d22":
        raise ValueError("unexpected Smooth reference")
    sums = dict(row.split() for row in pins.read_text().splitlines() if not row.startswith("#"))
    cpus = sorted(os.sched_getaffinity(0))
    report = dict(labels=[folder.name for folder in folders], pairs=PAIRS, cpus=cpus, source_base=BASE,
                  golden=sha(pins), cases={}, smooth_reference_sha256=sha(Path("bench/driver.c")),
                  order="alternate, baseline first on even pairs, same core per pair",
                  warmup="one checked unmeasured process per worker per workload; "
                         "each smooth process also verifies one untimed call")
    for row in ("smooth", "nbody", "particles"):
        exe = "smooth" if row == "smooth" else "vx"
        samples, answers = [], []
        clock = ("CLOCK_THREAD_CPUTIME_ID over 16 checked invocations" if row == "smooth"
                 else "fresh process user+system via wait4 per invocation")
        report["cases"][row] = dict(binary_sha256=[sha(f / exe) for f in folders],
                                    cpu_ns=samples, answers=answers, clock=clock)
        for folder in folders:
            sample(folder, row, 0, sums)
        for i in range(PAIRS):
            os.sched_setaffinity(0, [cpus[i // 2 % len(cpus)]])
            pair, checked = [0, 0], [0, 0]
            for j in (i % 2, 1 - i % 2):
                checked[j], pair[j] = sample(folders[j], row, i, sums)
            if checked[0] != checked[1] or min(pair) <= 0:
                raise ValueError((row, checked, pair))
            samples.append(pair)
            answers.append(checked[0])
    return report


if __name__ == "__main__":
    old, new = map(Path, sys.argv[1:])
    print(json.dumps(compare([old.resolve(), new.resolve()]), indent=2))
