#!/usr/bin/env python3
"""Compare the pinned Particles row in standalone Vela, Blood and Rust on Apple Silicon.

This is an extra comparison. It belongs to no strict gate. Checks run by
default. Times are collected only with --time.
"""
import argparse
from collections import Counter
import datetime
import hashlib
from itertools import permutations
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
BENCH = HERE.parent
ROOT = BENCH.parent
FULL = BENCH / "upstream/full"
sys.dont_write_bytecode = True
for folder in (ROOT / "tools/darwin", BENCH):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))
import bench_object  # noqa: E402
from native_host import CPU, cpu_name  # noqa: E402
from run import BLOOD_FLAGS, LANGS, MARGIN, RUST_FLAGS as BASE_RUST_FLAGS, compare, stats  # noqa: E402

ROW = "particles"
SIZE, STEPS = 4096, 20000
ROUNDS = 24
# Two comparisons, one workload. The same rule as bench/run.py.
ALPHA = 0.05 / 2
# The pinned Cargo profile compiles the row in a single codegen unit.
RUST_FLAGS = [*BASE_RUST_FLAGS, "-C", "codegen-units=1"]
C_FLAGS = [*CPU, "-std=c11", "-Wall", "-Wextra", "-Werror"]
PINNED = {
    "vela": FULL / "vela/compute.vel",
    "common": FULL / "vela/common.vel",
    "rust": FULL / "rust/src/compute.rs",
    "main": FULL / "rust/src/main.rs",
    "blood": FULL / "blood/suite.blood",
}
SOURCES = [*PINNED.values(), FULL / "sums.tsv", BENCH / "run.py", BENCH / "native_host.py",
           *(HERE / name for name in ("particles.py", "particles_driver.c", "particles_oracle.c")),
           ROOT / "tools/darwin/bench_object.py", ROOT / "tools/darwin/bench_entry.s"]


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def item(text, header, end="\n}\n"):
    """Cut one top-level item out of a pinned source, byte for byte.

    Its header must occur once, right after a blank line or a doc comment.
    An attribute added above it would change the code without changing the
    text cut here, so anything else on that line is an error.
    """
    mark = "\n" + header
    if text.count(mark) != 1:
        raise ValueError(f"expected exactly one {header!r} in the pinned source")
    start = text.index(mark) + 1
    above = text[:start].splitlines()[-1]
    if above and not above.startswith("///"):
        raise ValueError(f"unexpected line above {header!r} in the pinned source")
    stop = text.find(end, start)
    if stop < 0:
        raise ValueError(f"cannot find the end of {header!r} in the pinned source")
    return text[start:stop + len(end)]


def tail(function, marker):
    """Everything in a cut function from one line to its end."""
    if function.count("\n" + marker + "\n") != 1:
        raise ValueError(f"expected exactly one {marker.strip()!r} in the pinned function")
    return function[function.index("\n" + marker + "\n") + 1:]


def vela_source(probe=False):
    row = item(PINNED["vela"].read_text(), "fn particles(n: u64, steps: u64) -> u64 {\n")
    parts = ["import common\n", row]
    if probe:
        # The pinned step loop and digest, from a start chosen by the caller.
        # The cut text assigns x, y, vx and vy, so the inputs need other names.
        parts.append("""fn motion(px: u64, py: u64, sx: u64, sy: u64, n: u64, steps: u64) -> u64 {
    ps = array(n * 4)
    for i in 0..n {
        j = i * 4
        ps[j] = px + i
        ps[j + 1] = py - i
        ps[j + 2] = sx + 3 * i
        ps[j + 3] = sy - 5 * i
    }
""" + tail(row, "    for step in 0..steps {"))
    return "\n".join(parts)


def rust_source(probe=False):
    main = PINNED["main"].read_text()
    row = item(PINNED["rust"].read_text(), "pub fn particles(n: usize, steps: usize) -> u64 {\n")
    parts = ["#![allow(dead_code)]\nuse std::hint::black_box;\n",
             item(main, "const SEED: u64 = ", ";\n"), item(main, "fn fold("), item(main, "fn lcg("),
             "mod compute {\n    include!(\"compute.rs\");\n"]
    if probe:
        parts.append("""    pub fn motion(x: i64, y: i64, vx: i64, vy: i64, n: i64, steps: usize) -> u64 {
        let mut ps: Vec<_> = (0..n)
            .map(|i| [
                x.wrapping_add(i),
                y.wrapping_sub(i),
                vx.wrapping_add(i.wrapping_mul(3)),
                vy.wrapping_sub(i.wrapping_mul(5)),
            ])
            .collect();
""" + tail(row, "    for _ in 0..steps {"))
    # The pinned worker passes both sizes through black_box as well.
    parts.append("""}

#[no_mangle]
pub extern "C" fn rust_particles(n: usize, steps: usize) -> u64 {
    compute::particles(black_box(n), black_box(steps))
}
""")
    if probe:
        parts.append("""#[no_mangle]
pub extern "C" fn rust_motion(x: i64, y: i64, vx: i64, vy: i64, n: i64, steps: usize) -> u64 {
    compute::motion(x, y, vx, vy, n, steps)
}
""")
    return "\n".join(parts)


def blood_source(probe=False):
    text = PINNED["blood"].read_text()
    row = item(text, "pub fn row_particles(n: u64, steps: u64) -> u64 {\n")
    parts = ["namespace particles;\n",
             item(text, "@overflow(wrap)\npriv fn opaque(x: u64) -> u64 {\n"),
             item(text, "priv fn lcg_raw("), item(text, "priv fn lcg_next31("),
             item(text, "pub struct Particle {\n"), item(text, "pub const PARTICLE_W: i64 = ", ";\n"),
             item(text, "priv fn pmix("),
             item(text, "@overflow(wrap)\npub fn particles_step(mut ps: [Particle]) {\n"), row,
             """@export("blood_particles")
pub fn particles(n: u64, steps: u64) -> u64 {
    row_particles(n, steps)
}
"""]
    if probe:
        parts.append("""@export("blood_motion")
@overflow(wrap)
pub fn motion(x: i64, y: i64, vx: i64, vy: i64, n: u64, sb: u64) -> u64 {
    provide { Arena } {
        let ps: [Particle] = std.slice.new<Particle>(n, Particle { x: 0, y: 0, vx: 0, vy: 0 });
        for i: u64 in 0..ps.len {
            let k: i64 = i.to_i64();
            ps[i] = Particle { x: x + k, y: y - k, vx: vx + 3 * k, vy: vy - 5 * k }
        };
""" + tail(row, "        for s: u64 in 0..sb {"))
    return "\n".join(parts)


def golden():
    rows = [line.split("\t") for line in (FULL / "sums.tsv").read_text().splitlines()
            if not line.startswith("#")]
    found = [value for name, value in rows if name == ROW]
    if len(found) != 1:
        raise ValueError("expected exactly one pinned checksum for the row")
    return found[0]


def tool_path():
    """Paths for the Rust and Blood builds. The adapter ignores them."""
    extra = [str(Path.home() / ".cargo/bin"), str(Path.home() / "Library/Developer/Blood/bin"),
             "/opt/homebrew/opt/lld@22/bin"]
    current = os.environ.get("PATH", "").split(os.pathsep)
    os.environ["PATH"] = os.pathsep.join(current + [p for p in extra if p not in current])


def build(tmp, probe=False):
    """Link one worker from the three pinned implementations."""
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        raise ValueError("this comparison requires native Apple Silicon")
    tool_path()
    vela, rust, blood = (tmp / name for name in ("vela", "rust", "blood"))
    for folder in (vela, rust, blood):
        folder.mkdir()
    (vela / "particles.vel").write_text(vela_source(probe))
    (vela / "common.vel").write_bytes(PINNED["common"].read_bytes())
    exports = ["particles:uu", *(["motion:uuuuuu"] if probe else [])]
    inputs = bench_object.standalone_object(vela / "particles.vel", tmp / "vela.o", exports)

    (rust / "lib.rs").write_text(rust_source(probe))
    (rust / "compute.rs").write_bytes(PINNED["rust"].read_bytes())
    subprocess.run(["rustc", *RUST_FLAGS, "lib.rs", "-o", tmp / "librust.a"], cwd=rust, check=True)

    symbols = ["blood_particles", *(["blood_motion"] if probe else [])]
    (blood / "main.blood").write_text(blood_source(probe))
    (blood / "package.blood").write_text(
        'Package {\n    name: "particles"\n    caps: [.Clock]\n'
        '    ffi: Ffi { symbols: [' + ", ".join(f'"{s}"' for s in symbols) + '] }\n}\n')
    subprocess.run(["blood", "build", "particles", *BLOOD_FLAGS, "-o", tmp / "libblood.a",
                    "--emit-header", tmp / "blood.h"], cwd=blood, check=True,
                   stdout=subprocess.DEVNULL, env=dict(os.environ, BLOOD_CPU="native"))

    define = ["-DPARTICLES_MOTION"] if probe else []
    subprocess.run(["/usr/bin/clang", *C_FLAGS, *define, "-I", tmp, HERE / "particles_driver.c",
                    HERE / "particles_oracle.c", *inputs, tmp / "librust.a", tmp / "libblood.a",
                    "-o", tmp / "worker"], check=True)
    return tmp / "worker"


def version(*command):
    # The driver setting keeps ./vela away from the reference compiler.
    return subprocess.run(command, check=True, stdout=subprocess.PIPE, text=True,
                          env=dict(os.environ, VELA_DRIVER="self-hosted")).stdout.splitlines()[0].strip()


def name_of(path):
    return Path(path).resolve().relative_to(ROOT).as_posix()


def environment(tmp):
    record = bench_object.provenance(tmp / "vela.o")
    return {
        **bench_object.compiler_info(),
        "vela": version(ROOT / "vela", "--version"),
        "adapter": record,
        "worker_sha256": sha(tmp / "worker"),
        "library_sha256": {"vela.o": sha(tmp / "vela.o"), "librust.a": sha(tmp / "librust.a"),
                           "libblood.a": sha(tmp / "libblood.a")},
        "generated_sha256": {"particles.vel": sha(tmp / "vela/particles.vel"),
                             "lib.rs": sha(tmp / "rust/lib.rs"),
                             "main.blood": sha(tmp / "blood/main.blood"),
                             "package.blood": sha(tmp / "blood/package.blood")},
        "source_sha256": {name_of(path): sha(path) for path in SOURCES},
        "os": "macOS " + version("sw_vers", "-productVersion"),
        "architecture": platform.machine(),
        "cpu": cpu_name(),
        "rust": version("rustc", "--version"), "rust_flags": RUST_FLAGS,
        "blood": version("blood", "--version"), "blood_flags": BLOOD_FLAGS, "BLOOD_CPU": "native",
        "clang": version("/usr/bin/clang", "--version"), "clang_flags": C_FLAGS,
    }


def verified(line):
    match = re.fullmatch(r"verified,(\d+)", line)
    if not match or int(match[1]) == 0:
        raise ValueError("the worker did not finish its correctness checks")
    return int(match[1])


def summarize(output, rounds, checksum, *, allow_missing_instructions=False):
    lines = output.splitlines()
    count = verified(lines[0] if lines else "")
    samples = []
    for line in lines[1:]:
        index, answer, order, *numbers = line.split(",")
        numbers = [int(value) for value in numbers]
        if int(index) != len(samples) or answer != checksum:
            raise ValueError("missing, duplicate or incorrect timing sample")
        if len(numbers) != 9 or min(numbers[:6]) <= 0:
            raise ValueError("missing or nonpositive clock reading")
        samples.append({
            "round": int(index), "result_u64": answer, "order": order.split("/"),
            "cpu_ns": dict(zip(LANGS, numbers[:3])), "wall_ns": dict(zip(LANGS, numbers[3:6])),
            "instructions": dict(zip(LANGS, numbers[6:])),
        })
    if len(samples) != rounds:
        raise ValueError(f"expected {rounds} samples, found {len(samples)}")
    orders = Counter(tuple(s["order"]) for s in samples)
    if orders != {order: rounds // 6 for order in permutations(LANGS)}:
        raise ValueError("unbalanced call orders")
    # Virtualized Macs may report zero for every retired-instruction counter.
    # Preserve the raw readings. One missing value in a measured run is an error.
    counts = [n for sample in samples for n in sample["instructions"].values()]
    available = min(counts) > 0
    if not available and (not allow_missing_instructions or any(counts)):
        raise ValueError("missing or nonpositive retired instruction count")
    case = {"n": SIZE, "steps": STEPS, "result_u64": checksum, "calls_per_sample": 1,
            "instructions_available": available}
    for clock in ("cpu_ns", "wall_ns", "instructions"):
        if clock == "instructions" and not available:
            case[clock] = None
            continue
        values = {lang: [s[clock][lang] for s in samples] for lang in LANGS}
        case[clock] = {lang: stats(values[lang]) for lang in LANGS}
        if clock == "cpu_ns":
            case["vs"] = {lang: compare(values["vela"], values[lang], ALPHA) for lang in LANGS[1:]}
    case["samples"] = samples
    return count, case


def display(report):
    case = report["cases"][ROW]
    print(f"All {report['preflight_calls']} checks and every timed result matched the reference.")
    print(f"Particles, {SIZE} rows and {STEPS} steps. Thread CPU per call in ms, "
          "median [p25, p75]. Lower is faster.")
    for lang in LANGS:
        cells = ", ".join(f"{case['cpu_ns'][lang][k] / 1e6:.3f}" for k in ("p25", "p75"))
        row = f"{lang.title():<6} {case['cpu_ns'][lang]['median'] / 1e6:9.3f} [{cells}]"
        if case["instructions"] is not None:
            each = case["instructions"][lang]["median"] / (SIZE * STEPS)
            row += f"  {each:6.2f} instructions per particle step"
        print(row)
    if case["instructions"] is None:
        print("Retired instruction counts unavailable. All counters returned zero.")
    for lang, result in case["vs"].items():
        print(f"Vela against {lang.title():<5} {result['verdict']}, "
              f"{result['vela_time_over_rival']:.3f} times its CPU time")
    print("This extra comparison belongs to no strict gate.")


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--time", action="store_true", help="measure after the checks, on an idle machine")
    parser.add_argument("--rounds", type=int, help=f"timed rounds, a multiple of six (default {ROUNDS})")
    parser.add_argument("--json", type=Path, help="save the full results including every raw sample")
    parser.add_argument("--count", action="store_true",
                        help="print retired instructions per particle step, without any times")
    parser.add_argument("--allow-missing-instructions", action="store_true",
                        help="allow all-zero instruction counters on virtualized CI hosts with --time")
    args = parser.parse_args()
    if not args.time and (args.json or args.rounds is not None or args.allow_missing_instructions):
        parser.error("--json, --rounds and --allow-missing-instructions require --time")
    if args.time and args.count:
        parser.error("--time already records instructions")
    rounds = ROUNDS if args.rounds is None else args.rounds
    # With only six pairs, even six wins of six do not reach the threshold.
    if rounds % 6 or not 12 <= rounds <= 600:
        parser.error("--rounds must be a multiple of six between 12 and 600")
    if args.json and args.json.exists():
        parser.error("Use a fresh output path")
    checksum = golden()
    with tempfile.TemporaryDirectory(prefix="vela-particles-") as directory:
        tmp = Path(directory)
        worker = build(tmp)
        if not args.time:
            command = [worker, "count" if args.count else "check", checksum]
            output = subprocess.run(command, check=True, stdout=subprocess.PIPE, text=True).stdout
            if not args.count:
                print(f"All {verified(output.strip())} calls matched the reference in all three languages.")
                return 0
            for line in output.splitlines():
                lang, setup, whole = line.split(",")
                each = (int(whole) - int(setup)) / (SIZE * STEPS)
                print(f"{lang.title():<6} {each:6.2f} instructions per particle step")
            return 0
        env = environment(tmp)
        result = subprocess.run([worker, "time", str(rounds), checksum], check=True,
                                stdout=subprocess.PIPE, text=True)
        count, case = summarize(result.stdout, rounds, checksum,
                                allow_missing_instructions=args.allow_missing_instructions)
    report = {
        "time_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "comparison": "extra", "strict_gate": None, "environment": env, "rounds": rounds,
        "preflight_calls": count, "primary_clock": "cpu_ns", "minimum_fraction": MARGIN,
        "per_comparison_alpha": ALPHA, "cases": {ROW: case},
    }
    display(report)
    if args.json:
        with args.json.open("x", encoding="utf-8") as file:
            file.write(json.dumps(report, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"Particles failed: {error}")
