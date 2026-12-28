"""Measure library and surrounding work separately. These probes have no CPU verdict."""
import argparse
import datetime
import json
from pathlib import Path
import shutil
from statistics import median
import subprocess
import tempfile

from upstream.full import build

PROBE = Path(__file__).with_name("codec_probe.c")
STAGES = ("setup", "adapter", "finish")
ROWS = ("zstd_decompress", "blake3_16mb")


def instrument(work):
    # Compile a private copy of the native adapter. Use the normal driver,
    # locked dependencies and library flags. Leave all Vela sources untouched.
    original = build.HERE
    (work / "vela").symlink_to(original / "vela", target_is_directory=True)
    native = shutil.copytree(original / "native", work / "native")
    shutil.copyfile(PROBE, native / PROBE.name)
    for file, functions in (("timer.c", ("begin", "end")),
                            ("binary.cpp", ("digest256", "decompress"))):
        path = native / file
        rename = "".join(f"#define vx_ext_{f} probe_{f}\n" for f in functions)
        path.write_text(rename + path.read_text())
    try:
        build.HERE = work
        return build.build_vela(work)
    finally:
        build.HERE = original


def sample(exe, name, checksum):
    proc = subprocess.run([exe, name], capture_output=True, text=True, timeout=90, check=True)
    fields = proc.stdout.split()
    if len(fields) != 4 or fields[:3] != ["ROW", name, checksum] or int(fields[3]) <= 0:
        raise ValueError(f"{name} checksum or timer mismatch")
    rows = [list(map(int, line.split())) for line in proc.stderr.splitlines()]
    if len(rows) != 5 or any(len(row) != 6 or min(row) < 0 for row in rows):
        raise ValueError(f"{name} incomplete probe")
    return [{stage: {"wall_ns": t, "minor_faults": faults}
             for stage, t, faults in zip(STAGES, row[::2], row[1::2])} for row in rows]


def summarize(samples):
    groups = {"first": [s[0] for s in samples], "later": [r for s in samples for r in s[1:]]}
    return {phase: {stage: {key: median(r[stage][key] for r in group)
                            for key in ("wall_ns", "minor_faults")}
                    for stage in STAGES} for phase, group in groups.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, required=True, help="ordinary full-suite report")
    parser.add_argument("--json", type=Path, required=True)
    args = parser.parse_args()
    if args.json.exists():
        parser.error("Choose a fresh output file")
    reference = json.loads(args.reference.read_bytes())
    golden = build.setup()
    if reference["upstream_commit"] != build.REV:
        parser.error("Blood suite revisions differ")
    for path, digest in reference["environment"]["source_sha256"].items():
        source = (build.HERE / path).resolve()
        if build.HERE not in source.parents or build.sha(source) != digest:
            parser.error(f"Changed full-suite source {path}")
    with tempfile.TemporaryDirectory() as name:
        work = Path(name)
        env = instrument(work)
        if any(reference["environment"][key] != value for key, value in env.items()):
            parser.error("Assembly or native build settings differ from the reference")
        env.update(probe_sha256=build.sha(PROBE), runner_sha256=build.sha(Path(__file__)),
                   reference_sha256=build.sha(args.reference), clang=build.read("clang", "--version").splitlines()[0],
                   os=build.read("sw_vers", "-productVersion"), cpu=build.read("sysctl", "-n", "machdep.cpu.brand_string"))
        cases = {}
        for row in ROWS:
            samples = [sample(work / "vx", row, golden[row]) for _ in range(12)]
            cases[row] = dict(checksum=golden[row], samples=samples, medians=summarize(samples))
            print(row, cases[row]["medians"])
    with args.json.open("x") as out:
        json.dump(dict(time_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                       environment=env, cases=cases), out, indent=2)
        out.write("\n")


if __name__ == "__main__":
    main()
