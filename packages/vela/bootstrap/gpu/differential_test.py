"""Run random programs on the CPU, on the GPU and in C, and compare everything.

    python3 differential_test.py                   a short run for the test suite
    python3 differential_test.py --seeds 100-400   more programs
    python3 differential_test.py --seeds 17 --show print one program
    python3 differential_test.py --default         large programs in default mode
    python3 differential_test.py --pieces          longer loops in many command buffers
    python3 differential_test.py --cpu             check the CPU compiler against C

Each program runs about ten cases with different sizes, scalars and contents.
A case prints a checksum of every array, including the ones it only reads. A
trap ends the process, so the next run starts after the case that trapped. A
failure is reduced automatically and written to .build/gpu-fuzz/SEED.vel.
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import copy
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

import fuzz_program
from metal import environment, mac, needs_device

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
FAILURES = ROOT / ".build" / "gpu-fuzz"
TRACE = re.compile(r"^vela-gpu: .*\n?", re.M)


class BuildError(Exception):
    pass


def build(source, path, gpu=False):
    """Compile one Vela source and return the executable."""
    path.mkdir(exist_ok=True)
    file = path / "fuzz.vel"
    file.write_text(source)
    command = [ROOT / "vela", "build", file, *(["--with-gpu"] if gpu else []), "-o", path / "fuzz"]
    # A build for tests knows VELA_GPU_PIECE_NS and the failure points.
    variables = environment()
    if gpu == "pieces":
        variables["VELA_GPU_TEST"] = "1"
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=180, env=variables)
    if result.returncode:
        raise BuildError(f"{'GPU' if gpu else 'CPU'} build: {result.stdout}{result.stderr}")
    return path / "fuzz", result.stderr


def build_c(source, path):
    path.mkdir(exist_ok=True)
    (path / "fuzz.c").write_text(source)
    # Without optimization clang keeps operand order, which decides which NaN survives.
    subprocess.run(["clang", "-std=gnu11", "-O0", "-w", "-ffp-contract=off", path / "fuzz.c", "-o", path / "fuzz"], check=True, timeout=120)
    return path / "fuzz"


def run(program, cases, gpu=None):
    """Return the output, status and messages of every case, and the trace."""
    results, trace, first = [], [], 0
    variables = environment()
    if gpu:
        variables["VELA_GPU_TRACE"] = "1"
    if gpu in ("force", "pieces"):
        variables["VELA_GPU"] = "force"
    if gpu == "off":
        variables["VELA_GPU"] = "off"
    if gpu == "pieces":
        variables["VELA_GPU_PIECE_NS"] = "1000"
    while first < cases:
        try:
            done = subprocess.run([program, "x" * first], capture_output=True, text=True, timeout=120, env=variables)
            status, out, err = done.returncode, done.stdout, done.stderr
        except subprocess.TimeoutExpired as stopped:
            out, err = ((text or b"").decode(errors="replace") for text in (stopped.stdout, stopped.stderr))
            # With VELA_GPU=force a loop on the CPU may send a tiny one to the
            # device a million times. That is slow, but it is not stuck.
            status = "unfinished" if len(re.findall(r"^vela-gpu: (?:dispatch|fallback) ", err, re.M)) > 5000 else "timeout"
        trace += re.findall(r"^vela-gpu: .*", err, re.M)
        parts = re.split(r"^case \d+\n", out, flags=re.M)
        finished = len(parts) - 1
        results += [(part, 0, "") for part in parts[:-1]]
        first += finished
        if first == cases and status == 0:
            break
        # The remaining text belongs to the case that stopped the program.
        results.append((parts[-1], status, TRACE.sub("", err)))
        first += 1
    return results, trace


def difference(names, runs):
    """Describe the first case in which two runs disagree."""
    for name, other in zip(names[1:], runs[1:]):
        for case, (want, got) in enumerate(zip(runs[0], other)):
            if got[1] == "unfinished" and want[0].startswith(got[0]):
                continue
            if want != got:
                return f"case {case}: {names[0]} {shorten(want)} but {name} {shorten(got)}", case
        if len(runs[0]) != len(other):
            return f"{names[0]} has {len(runs[0])} cases but {name} {len(other)}", 0
    return None


def shorten(result):
    out, status, err = result
    return f"status {status} {out.split()} {err.strip()!r}"


# The generator promises valid programs, so this is its own error. It says
# nothing about the GPU, but what the seed was meant to test went untested.
REJECTED = "invalid program, rejected by the ordinary build"


class Check:
    """Compare one program. The name of a mode says what runs beside the CPU."""

    def __init__(self, modes):
        self.modes = modes

    def __call__(self, program):
        stats = Counter()
        with tempfile.TemporaryDirectory(prefix="vela-gpu-fuzz-") as directory:
            directory = Path(directory)
            source, count = fuzz_program.vela(program), len(program["cases"])
            names, runs = ["cpu"], []
            try:
                executable, _ = build(source, directory / "cpu")
            except BuildError as error:
                stats["programs rejected by the ordinary build"] += 1
                return f"{REJECTED}: {error}", None, stats
            runs.append(run(executable, count)[0])
            stats["cases"] += count
            stats["traps"] += sum(status == 70 for _, status, _ in runs[0])
            if "c" in self.modes:
                names.append("c")
                runs.append(run(build_c(fuzz_program.c(program), directory / "c"), count)[0])
            if "gpu" in self.modes:
                try:
                    executable, _ = build(source, directory / "gpu", gpu="pieces" if "pieces" in self.modes else True)
                except BuildError as error:
                    return str(error), None, stats
                trace = []
                # The first run in default mode may end before its kernels
                # are compiled. The second one finds them in Metal's cache.
                for mode in ("default", "default again") if "default" in self.modes else ("pieces",) if "pieces" in self.modes else ("off",) if "off" in self.modes else ("force",):
                    results, lines = run(executable, count, mode)
                    names.append(f"gpu ({mode})")
                    runs.append(results)
                    trace += lines
                stats["loops in pieces"] += sum(" pieces=" in line for line in trace)
                ran = {line.split()[1] for line in trace}
                stats["programs on the device"] += bool(ran & {"dispatch", "batch"})
                stats["programs with a batch"] += "batch" in ran
                for line in trace:
                    words = line.split()
                    if words[1] == "dispatch":
                        stats["dispatches"] += 1
                    elif words[1] == "batch":
                        stats["batches"] += 1
                    elif words[1] == "fallback" and {"reason=library", "reason=pipeline"} & set(words):
                        return f"GPU build: {line}", None, stats
                    elif words[1] == "fallback":
                        stats["fallback " + next((w for w in words if w.startswith("reason=")), "reason=?")] += 1
            slow = sum(status == "unfinished" for results in runs[1:] for _, status, _ in results)
            if slow:
                stats["cases too slow in force mode"] += slow
            found = difference(names, runs)
            return (found[0], found[1], stats) if found else (None, None, stats)


# Reduction. A candidate is a smaller tree. Keep it if it still fails.

def statements(body, path=()):
    for i, s in enumerate(body):
        yield path + (i,)
        for part, value in enumerate(s):
            if s[0] == "do" and part != 5:
                continue  # A call keeps its arguments.
            if isinstance(value, list) and value and isinstance(value[0], list):
                yield from statements(value, path + (i, part))


def expressions(tree, path=()):
    """Paths of every typed expression below a statement or expression."""
    for i, part in enumerate(tree):
        if not isinstance(part, list) or not part:
            continue
        if isinstance(part[0], str) and len(part) > 1 and part[1] in ("u64", "i64", "u32", "f32", "bool") and part[0] not in ("let", "set", "store", "for", "each"):
            yield path + (i,)
        yield from expressions(part, path + (i,))


def at(tree, path):
    for step in path:
        tree = tree[step]
    return tree


def replace(tree, path, value):
    tree = copy.deepcopy(tree)
    if path:
        at(tree, path[:-1])[path[-1]] = copy.deepcopy(value)
        return tree
    return value


def candidates(program, case):
    if case is not None and len(program["cases"]) > 1:
        yield dict(program, cases=[program["cases"][case]])
        return
    kernels = program["kernels"]
    if len(kernels) > 1:
        for k in range(len(kernels)):
            yield dict(program, kernels=kernels[:k] + kernels[k + 1:])
    for k, kernel in enumerate(kernels):
        rebuilt = lambda body: dict(program, kernels=kernels[:k] + [dict(kernel, body=body)] + kernels[k + 1:])
        body = kernel["body"]
        for path in list(statements(body)):
            smaller = copy.deepcopy(body)
            del at(smaller, path[:-1])[path[-1]]
            yield rebuilt(smaller)
            s = at(body, path)
            if s[0] == "if":
                # Replace a condition with what it guards.
                smaller = copy.deepcopy(body)
                at(smaller, path[:-1])[path[-1]:path[-1] + 1] = copy.deepcopy(s[2])
                yield rebuilt(smaller)
        for path in list(expressions(body)):
            e = at(body, path)
            if e[0] in ("const", "var", "len", "size", "text"):
                continue
            for part in e[2:]:
                if isinstance(part, list) and part[1] == e[1]:
                    yield rebuilt(replace(body, path, part))
            yield rebuilt(replace(body, path, ["const", e[1], 1 if e[1] != "f32" else 0x3F800000]))
        used = json.dumps(body)
        for a, array in enumerate(kernel["arrays"]):
            if f'"{array["name"]}"' not in used and len(kernel["arrays"]) > 1 and not any(b.get("alias") == array["name"] for b in kernel["arrays"]):
                arrays = kernel["arrays"][:a] + kernel["arrays"][a + 1:]
                yield dict(program, kernels=kernels[:k] + [dict(kernel, arrays=arrays)] + kernels[k + 1:])
            if array["view"]:
                arrays = copy.deepcopy(kernel["arrays"])
                arrays[a]["view"] = False
                yield dict(program, kernels=kernels[:k] + [dict(kernel, arrays=arrays)] + kernels[k + 1:])
    used = json.dumps([k["body"] for k in kernels] + [h["body"] for h in program["helpers"]])
    for h, helper in enumerate(program["helpers"]):
        if f'"{helper["name"]}"' not in used:
            yield dict(program, helpers=program["helpers"][:h] + program["helpers"][h + 1:])
    if len(program["cases"]) == 1:
        case = program["cases"][0]
        if case[0] > 1:
            for n in (1, 64, case[0] // 2, case[0] - 1):
                if n < case[0]:
                    yield dict(program, cases=[[n] + case[1:]])


def kind(message):
    """Keep a reduction on the same sort of failure."""
    return REJECTED if message.startswith(REJECTED) else "build" if " build: " in message else "timeout" if "timeout" in message else "result"


def shrink(check, program, message, case, limit=250):
    tried = 0
    progress = True
    while progress and tried < limit:
        progress = False
        for smaller in candidates(program, case):
            tried += 1
            if tried >= limit:
                break
            try:
                found, where, _ = check(smaller)
            except (subprocess.SubprocessError, KeyError, IndexError):
                continue
            if found and kind(found) == kind(message):
                program, message, case, progress = smaller, found, where, True
                break
    return program, message, tried


def examine(seed, modes, reduce=True):
    check = Check(modes)
    program = fuzz_program.generate(seed, "large" if "default" in modes else "medium" if "pieces" in modes else None)
    message, case, stats = check(program)
    if message:
        if reduce and kind(message) != REJECTED:
            program, message, _ = shrink(check, program, message, case)
        FAILURES.mkdir(parents=True, exist_ok=True)
        (FAILURES / f"{seed}.vel").write_text(f"// seed {seed}, {' '.join(message.split())}\n" + fuzz_program.vela(program))
        (FAILURES / f"{seed}.c").write_text(fuzz_program.c(program))
    return seed, message, stats


def say(text):
    print(text, flush=True)


def sweep(seeds, modes, jobs=3, reduce=True, report=say):
    total, failed = Counter(), []
    with ThreadPoolExecutor(jobs) as pool:
        for seed, message, stats in pool.map(lambda s: examine(s, modes, reduce), seeds):
            total += stats
            if message:
                failed.append((seed, message))
                report(f"seed {seed}: {message}\n  {FAILURES / f'{seed}.vel'}")
    rejected = [seed for seed, message in failed if kind(message) == REJECTED]
    report(f"{len(seeds)} programs, {len(failed) - len(rejected)} failures, " + ", ".join(f"{v} {k}" for k, v in sorted(total.items())))
    if rejected:
        report(f"ERROR IN THE GENERATOR: {len(rejected)} programs are not valid Vela and tested nothing, seeds {rejected}")
    return failed, total


class Differential(unittest.TestCase):
    def test_cpu_agrees_with_c(self):
        failed, total = sweep(range(1, 13), ("c",), report=lambda text: None)
        self.assertEqual(failed, [])
        self.assertGreater(total["cases"], 100)

    def test_rewritten_programs_without_the_device(self):
        failed, total = sweep(range(100, 124), ("gpu", "off"), report=lambda text: None)
        self.assertEqual(failed, [])
        self.assertEqual(total["programs on the device"], 0)
        self.assertGreater(total["fallback reason=off"], 50)

    @needs_device()
    def test_gpu_agrees_with_cpu(self):
        failed, total = sweep(range(100, 124), ("gpu",), report=lambda text: None)
        self.assertEqual(failed, [])
        self.assertGreater(total["dispatches"], 50)


# What the device runs of hostile_program.vel, by function. A smaller number
# means lost coverage. A larger one means that a guard let an unsafe call pass.
HOSTILE = {
    "indices": (0, {"twist": 29, "octets": 29, "wrapped": 29, "strided": 58, "folded": 29, "rows": 67,
                    "still": 58, "overlap": 0, "mirror": 0, "follow": 0}),
    "batches": (0, {"steps": 10}),
    "stop": (1, {"steps": 9}),
    "stale": (0, {"spin": 3, "halve": 0, "stale": 0}),
    "reach": (70, {"reach": 0}),
    "spill": (0, {"spill": 0}),
    "leave": (0, {"leave": 0}),
    "hollow": (70, {}),
    "narrowing": (70, {}),
    "level": (0, {"hollow": 0}),
    "late": (0, {"late": 0}),
    "later": (70, {"late": 0}),
    "fade": (0, {"fade": 8}),
    "banner": (0, {"banner": 10}),
}


class Hostile(unittest.TestCase):
    @needs_device()
    def test_fixed_programs(self):
        source = (HERE / "hostile_program.vel").read_text()
        with tempfile.TemporaryDirectory(prefix="vela-gpu-hostile-") as directory:
            cpu, _ = build(source, Path(directory) / "cpu")
            gpu, _ = build(source, Path(directory) / "gpu", gpu=True)
            pieces, _ = build(source, Path(directory) / "pieces", gpu="pieces")
            split = 0
            for name, (status, expected) in HOSTILE.items():
                want = self.launch(cpu, name)
                self.assertEqual(want.returncode, status, name)
                for mode in ("force", "default", "pieces"):
                    with self.subTest(name=name, mode=mode):
                        got = self.launch(pieces if mode == "pieces" else gpu, name, mode)
                        split += len(re.findall(r" pieces=\d+", got.stderr))
                        self.assertEqual((got.returncode, got.stdout, TRACE.sub("", got.stderr)), (status, want.stdout, want.stderr))
                        self.assertNotIn("reason=library", got.stderr)
                        if mode != "default":
                            kind = "batch" if {"steps", "hollow", "late", "fade"} & set(expected) else "dispatch"
                            ran = Counter(re.findall(rf"^vela-gpu: {kind} .*?place=(\w+)", got.stderr, re.M))
                            self.assertEqual({place: ran[place] for place in expected}, expected)
            self.assertGreater(split, 50, "hardly any loop ran in pieces")

    def test_fixed_programs_without_the_device(self):
        source = (HERE / "hostile_program.vel").read_text()
        with tempfile.TemporaryDirectory(prefix="vela-gpu-hostile-") as directory:
            cpu, _ = build(source, Path(directory) / "cpu")
            gpu, _ = build(source, Path(directory) / "gpu", gpu=True)
            for name, (status, _) in HOSTILE.items():
                with self.subTest(name=name):
                    want, got = self.launch(cpu, name), self.launch(gpu, name, "off")
                    self.assertEqual(want.returncode, status)
                    self.assertEqual((got.returncode, got.stdout, TRACE.sub("", got.stderr)), (status, want.stdout, want.stderr))
                    self.assertNotRegex(got.stderr, r"(?m)^vela-gpu: (dispatch|batch) ")

    def launch(self, program, name, mode=None):
        variables = environment()
        if mode:
            variables["VELA_GPU_TRACE"] = "1"
        if mode in ("force", "pieces"):
            variables["VELA_GPU"] = "force"
        if mode == "off":
            variables["VELA_GPU"] = "off"
        if mode == "pieces":
            variables["VELA_GPU_PIECE_NS"] = "1000"
        return subprocess.run([program, name], capture_output=True, text=True, timeout=120, env=variables)


# The planner drops the check of a byte or a u32 where a value cannot be too
# large. Each of these can be too large by one, for a single x.
LIMITS = [("bytes", text, x) for text, x in (
    ("x % 257", 256), ("(x & 512) / 2", 512), ("(x & 512) >> 1", 512), ("(x & 255) + 1", 255), ("(x & 128) * 2", 128),
    ("(x & 256) | (x & 1)", 256), ("(x & 256) ^ (x & 3)", 256), ("x & 256", 256), ("x * 2", 128))]
LIMITS += [("words", text, x) for text, x in (
    (f"x % {2**32 + 1}", 2**32), (f"(x & {2**33}) / 2", 2**33), (f"(x & {2**33}) >> 1", 2**33), (f"(x & {2**32 - 1}) + 1", 2**32 - 1),
    (f"(x & {2**31}) * 2", 2**31), (f"(x & {2**32}) | (x & 1)", 2**32), (f"(x & {2**32}) ^ (x & 3)", 2**32), (f"x & {2**32}", 2**32), ("x", 2**32))]


def limits_program():
    """A loop for each of LIMITS. The second argument asks for the value that is too large."""
    loops, calls = [], []
    for k, (array, text, x) in enumerate(LIMITS):
        kind, value = ("u8[]", text) if array == "bytes" else ("u32[]", f"u32({text})")
        loops.append(f"fn limit{k}(mut o: {kind}, a: u64[]) {{ for i in 0..o.len {{ x = a[i]\n        o[i] = {value} }} }}\n")
        calls.append(f"    if name == \"{k}\" {{\n        if arg(2) == \"over\" {{ a[777] = {x} }}\n        limit{k}(mut {array}, a)\n    }}\n")
    return "".join(loops) + f"""fn main() {{
    name = arg(1)
    a = array(1000)
    for i in 0..a.len {{ a[i] = i & 63 }}
    bytes = heap(1000)
    words = u32s(1000)
{"".join(calls)}    h = 7
    for i in 0..a.len {{ h = h * 31 + u64(bytes[i]) * 3 + u64(words[i]) }}
    print(h)
}}
"""


class Limits(unittest.TestCase):
    @needs_device()
    def test_values_that_are_too_large_by_one(self):
        with tempfile.TemporaryDirectory(prefix="vela-gpu-limits-") as directory:
            cpu, _ = build(limits_program(), Path(directory) / "cpu")
            gpu, _ = build(limits_program(), Path(directory) / "gpu", gpu=True)
            for k, (array, text, x) in enumerate(LIMITS):
                for last, status, line in (("under", 0, "dispatch"), ("over", 70, "fallback")):
                    with self.subTest(array=array, text=text, x=x if last == "over" else None):
                        want = subprocess.run([cpu, str(k), last], capture_output=True, text=True, timeout=60)
                        self.assertEqual(want.returncode, status)
                        got = subprocess.run([gpu, str(k), last], capture_output=True, text=True, timeout=60,
                                             env=environment(VELA_GPU="force", VELA_GPU_TRACE="1"))
                        self.assertEqual((got.returncode, got.stdout, TRACE.sub("", got.stderr)), (status, want.stdout, want.stderr))
                        self.assertRegex(got.stderr, rf"(?m)^vela-gpu: {line} .*place=limit{k} ")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds", default="1-50")
    parser.add_argument("--cpu", action="store_true", help="compare only the CPU build with C")
    parser.add_argument("--all", action="store_true", help="compare the CPU, the GPU and C")
    parser.add_argument("--default", action="store_true", help="large programs without VELA_GPU=force")
    parser.add_argument("--pieces", action="store_true", help="longer loops, each cut into many pieces")
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--no-shrink", action="store_true")
    parser.add_argument("--show", action="store_true", help="print the programs and stop")
    options = parser.parse_args()
    first, _, last = options.seeds.partition("-")
    seeds = range(int(first), int(last or first) + 1)
    if options.show:
        for seed in seeds:
            print(fuzz_program.vela(fuzz_program.generate(seed, "large" if options.default else "medium" if options.pieces else None)))
        return 0
    modes = ("c",) if options.cpu else ("c", "gpu") if options.all else ("gpu",)
    if options.default:
        modes += ("default",)
    if options.pieces:
        modes += ("pieces",)
    if "gpu" in modes:
        reason = mac().reason
        if reason:
            print(reason, file=sys.stderr)
            return 2
    failed, _ = sweep(seeds, modes, options.jobs, not options.no_shrink)
    # 1 means a difference, 3 that only the generator was wrong.
    return 1 if any(kind(message) != REJECTED for _, message in failed) else 3 if failed else 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1].startswith("--"):
        sys.exit(main())
    unittest.main()
