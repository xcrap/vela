#!/usr/bin/env python3
"""Compare the standalone Vela compiler with Blood and Rust on Apple Silicon.

The 13 kernels, the C driver, the edge cases, the measurement plan and the
verdicts all come from bench/run.py. Only the Vela object differs.
"""
import argparse
import ctypes
import datetime
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import shutil
import signal
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
BENCH = HERE.parent
ROOT = BENCH.parent
DARWIN = ROOT / "tools/darwin"
sys.path.append(str(DARWIN))

import assembly  # noqa: E402
import bench_object  # noqa: E402
import bench_tools as bootstrap  # noqa: E402


def load_runner():
    """Load a private copy of bench/run.py. Two files here are called run."""
    spec = importlib.util.spec_from_file_location("vela_kernel_runner", BENCH / "run.py")
    module = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(BENCH))
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(BENCH))
    # Unchanged, this file starts the reference compiler on Darwin. Select
    # the standalone branch here. build() supplies the object adapter.
    module.standalone = lambda: True
    module.compiler_info = bench_object.compiler_info
    return module


RUN = load_runner()
KERNELS = RUN.KERNELS
SOURCE = BENCH / "kernels.vel"
# Drivers and stages of the reference compiler. None may appear or change.
REFERENCE = ("vela", "vela-bootstrap", "vela-stage2")
# The slowest probe takes well under a second for all of its cases.
LIMIT = 60


def translated():
    """Return 0 for a native process and 1 under Rosetta."""
    value, size = ctypes.c_int(-1), ctypes.c_size_t(ctypes.sizeof(ctypes.c_int))
    failed = ctypes.CDLL(None).sysctlbyname(b"sysctl.proc_translated", ctypes.byref(value),
                                            ctypes.byref(size), None, ctypes.c_size_t(0))
    return -1 if failed else value.value


def require_standalone():
    driver = os.environ.get("VELA_DRIVER", "self-hosted")
    if driver != "self-hosted":
        raise ValueError(f"VELA_DRIVER={driver} selects another compiler. Unset it or use self-hosted")
    for name in ("VELA_STAGE", "VELA_LINKER", "VELA_REFERENCE_ARM64"):
        if name in os.environ:
            raise ValueError(f"{name} belongs to the reference compiler. Unset it")
    if (platform.system(), platform.machine()) != ("Darwin", "arm64"):
        raise ValueError("this comparison requires macOS on Apple Silicon")
    if translated() != 0:
        raise ValueError("this comparison requires a native process, not Rosetta")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sources():
    """Name every file that shapes the race, relative to bench/ and to the root."""
    bench = [BENCH / name for name in (
        "driver.c", "run.py", "native_host.py", "kernels.vel", "rates.vel", "kernels.rs",
        "rates.rs", "darwin/kernels.py")]
    bench += (BENCH / "blood").glob("*.blood")
    tools = [path for suffix in ("py", "c", "s") for path in DARWIN.glob("*." + suffix)
             if not path.stem.startswith("test_") and not path.stem.endswith("_test")]
    tools += [DARWIN / name for name in ("bootstrap.sh", "main.vel", "assembly.vel")]
    tools += [*assembly.CORE.glob("*.s"), assembly.CORE / "hosted.sh", assembly.DESCRIPTORS,
              bootstrap.SEED / "SHA256SUMS", bootstrap.SEED / "vela-core.s.gz",
              bootstrap.SEED / "runtime.s.gz"]
    for paths in bootstrap.SOURCES.values():
        tools += paths
    return ({path.relative_to(BENCH).as_posix(): path for path in sorted(bench)},
            {path.relative_to(ROOT).as_posix(): path for path in sorted(set(tools))})


def snapshot():
    """Fingerprint the sources, the standalone tools and any reference driver."""
    bench, tools = sources()
    drivers = {}
    for name in REFERENCE:
        path = ROOT / ".build" / name
        if path.exists():
            info = path.stat()
            drivers[name] = [info.st_ino, info.st_size, info.st_mtime_ns]
    return {"source_sha256": {name: digest(path) for name, path in bench.items()},
            "vela_source_sha256": {name: digest(path) for name, path in tools.items()},
            "vela_tools_sha256": {name: digest(bootstrap.BIN / name) for name in bootstrap.SOURCES},
            "reference_driver": drivers}


def require_unchanged(before, after):
    changed = [name for group in before for name in sorted(before[group].keys() | after[group].keys())
               if before[group].get(name) != after[group].get(name)]
    if changed:
        raise ValueError("changed during the build: " + ", ".join(changed))


def build(tmp):
    """Build the race with bench/run.py and return the extra link flags."""
    flags = []

    def vela_object(source, obj, exports):
        link = bench_object.standalone_object(source, obj, exports)
        # Debug maps name the temporary folder, so every build would get its
        # own hash. -S omits them and leaves the code alone.
        flags.extend([*(str(arg) for arg in link if arg != obj), "-Wl,-S"])
        return [obj, *flags, f"-Wl,-map,{obj.with_name('race.map')}"]

    RUN.standalone_object = vela_object
    RUN.build(tmp)
    return flags


def compile_again(tools):
    """Compile the kernels with the pinned tools directly, without the adapter."""
    def tool(name, *args):
        return subprocess.check_output([tools / name, *args])

    program, listing = tools / "program.vel", tools / "program.s"
    program.write_bytes(tool("vela-bundle", "--inspect", ROOT, SOURCE))
    listing.write_bytes(tool("vela-core", "--darwin", "--inspect", program))
    return tool("vela-optimize", listing)


def symbols(path):
    """Read defined symbols as {name: (kind, address)}. Capitals are external."""
    found = {}
    for line in subprocess.check_output(["/usr/bin/nm", path], text=True).splitlines():
        match = re.fullmatch(r"([0-9a-f]{16}) ([A-Za-z]) (\S+)", line)
        if match:
            address, kind, name = match.groups()
            if name in found and name.startswith(("_vela_", "user_9600_")):
                raise ValueError(f"{path.name} defines {name} twice")
            found[name] = kind, int(address, 16)
    return found


def suppliers(path):
    """Read which file supplied each symbol from the linker's own map."""
    files, found = {}, {}
    for line in path.read_text(errors="replace").splitlines():
        match = re.fullmatch(r"\[\s*(\d+)\] (.+)", line)
        if match:
            files[match[1]] = Path(match[2].split("(")[0]).name
        match = re.fullmatch(r"0x[0-9A-F]+\s+0x[0-9A-F]+\s+\[\s*(\d+)\] (\S+)", line)
        if match:
            found.setdefault(match[2], set()).add(files[match[1]])
    return found


def verify_vela(tmp, before):
    """Show that the linked Vela worker came from the standalone tools."""
    obj, listing = tmp / "vela.o", tmp / "vela.s"
    record = bench_object.provenance(obj)
    exports = ["vela_" + name for name in KERNELS]
    expected = {"vela_driver": "self-hosted", "vela_tools_sha256": before["vela_tools_sha256"],
                "source": SOURCE.relative_to(ROOT).as_posix(),
                "source_sha256": before["source_sha256"][SOURCE.name],
                "listing_sha256": digest(listing), "object_sha256": digest(obj),
                "exports": [name + ":uu" for name in exports]}
    for key, value in expected.items():
        if record.get(key) != value:
            raise ValueError(f"the object record has an unexpected {key}")
    # The reference compiler exports plain names and never prints this prefix.
    labels = set(re.findall(r"^user_9600_(\w+):", listing.read_text(encoding="utf-8"), re.M))
    missing = [name for name in exports if name not in labels]
    if missing:
        raise ValueError("the listing lacks standalone labels for " + ", ".join(missing))
    if compile_again(tmp / "tools") != listing.read_bytes():
        raise ValueError("the standalone tools do not reproduce the listing")

    ours, race = symbols(obj), symbols(tmp / "race")
    external = {name for name, (kind, _) in ours.items() if kind.isupper()}
    if external != {"_" + name for name in exports}:
        raise ValueError("the Vela object exports unexpected symbols")
    # The linker moves the object as one piece, so all distances must match.
    names = [prefix + name for prefix in ("_", "user_9600_") for name in exports]
    if any(name not in ours or name not in race for name in names):
        raise ValueError("a Vela kernel is missing from the object or the race")
    if len({race[name][1] - ours[name][1] for name in names}) != 1:
        raise ValueError("the race does not contain the Vela object as built")
    origin = suppliers(tmp / "race.map")
    for lang, library in (("vela", "vela.o"), ("rust", "librust.a"), ("blood", "libblood.a")):
        for name in KERNELS:
            if origin.get(f"_{lang}_{name}") != {library}:
                raise ValueError(f"{lang}_{name} was not linked from {library}")


def tool_versions(race):
    def first(*args):
        return subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                              check=True).stdout.splitlines()[0]

    target = subprocess.check_output(["/usr/bin/otool", "-l", race], text=True)
    minimum, sdk = (re.search(rf"^\s*{key} (\S+)$", target, re.M)[1] for key in ("minos", "sdk"))
    verbose = subprocess.check_output(["rustc", "-vV"], text=True)
    return {
        "os_build": first("sw_vers", "-buildVersion"), "minimum_macos": minimum, "macos_sdk": sdk,
        "rust_llvm": re.search(r"^LLVM version: (\S+)$", verbose, re.M)[1],
        "linker": first("/usr/bin/ld", "-v"),
        "lld": first("ld64.lld", "--version") if shutil.which("ld64.lld") else None,
        "python": platform.python_version(),
    }


def environment(tmp, before, flags):
    env = RUN.environment(tmp)
    if env["vela_tools_sha256"] != before["vela_tools_sha256"]:
        raise ValueError("the standalone tools changed during the build")
    env.update({key: before[key] for key in ("source_sha256", "vela_source_sha256")})
    env.update(
        vela_provenance=bench_object.provenance(tmp / "vela.o"),
        binary_sha256=digest(tmp / "race"), vela_object_sha256=digest(tmp / "vela.o"),
        rust_library_sha256=digest(tmp / "librust.a"), blood_library_sha256=digest(tmp / "libblood.a"),
        cc_flags=[*RUN.CPU, "-std=c11"], link_flags=flags, **tool_versions(tmp / "race"))
    # Check before the long run. A report must be safe to publish as written.
    text = json.dumps(env)
    if str(Path.home()) in text or re.search(r"/(Users|home|private|tmp|var)/", text):
        raise ValueError("the environment record contains a local path")
    return env


def edge_cases():
    """Read the preflight inputs from the driver, in the order it checks them."""
    text = (BENCH / "driver.c").read_text()

    def values(name):
        body = re.search(rf"const u64 {name}\[\] = \{{([^}}]+)\}};", text)[1]
        return [(1 << 64) - 1 if word == "UINT64_MAX" else int(word.rstrip("UL"), 0)
                for word in re.split(r",\s*", body)]

    work = re.findall(r"WORK\((\w+), (\d+)\)", text)
    pairs = [(n, seed) for n in values("lengths") for seed in values("seeds")]
    if tuple(name for name, _ in work) != KERNELS or len(pairs) * len(work) != RUN.PREFLIGHT:
        raise ValueError("the driver no longer matches bench/run.py")
    return pairs, {name: int(steps) for name, steps in work}


def timed_cases(steps):
    """Return the inputs of the pilot and all timed rounds of one kernel."""
    return [(steps + (0 if i < 0 else (i * 11 + 1) % 64), 0x82ad92c7 + (i + 1) * 0x100008007)
            for i in range(-1, RUN.ROUNDS)]


def attempt(binary, requests):
    """Run requests in one process. Return each outcome reached, None when correct."""
    text = "".join("{} {} {} {}\n".format(*request) for request in requests)
    try:
        child = subprocess.run([binary], input=text.encode(), stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, timeout=LIMIT)
        output, message, status = child.stdout, child.stderr, child.returncode
    except subprocess.TimeoutExpired as error:
        output, message, status = error.output or b"", b"", None
    outcomes = []
    for line in output.decode().splitlines():
        kind, *words = line.split()
        if kind == "start":
            outcomes.append("")
        elif kind == "ok":
            outcomes[-1] = None
        elif kind == "wrong":
            outcomes[-1] = "returned {}, expected {}".format(*words)
        elif kind == "trap":
            outcomes[-1] = "trapped with code " + words[0]
    if status != 0 or len(outcomes) != len(requests) or "" in outcomes:
        if not outcomes or "" in outcomes[:-1]:
            raise ValueError("the probe could not run its cases")
        if outcomes[-1] == "":
            reason = (f"did not finish within {LIMIT} s" if status is None else
                      "stopped with " + signal.Signals(-status).name if status < 0 else
                      f"exited with status {status}")
            lines = message.decode(errors="replace").strip().splitlines()
            outcomes[-1] = ". ".join([reason, *lines[:1]])
        elif status in (0, None) or status < 0:
            raise ValueError("the probe stopped between two cases")
    return outcomes, status is None


def describe(request, outcome):
    name, lang, n, seed = request
    return f"{lang}_{name}({n}, {seed}) {outcome}"


def diagnose(binary, *, timed):
    """Try every kernel in its own process. Return the failures and case count."""
    pairs, steps = edge_cases()
    failures, count = [], 0
    for name in KERNELS:
        for lang in RUN.LANGS:
            rest = [(name, lang, *pair) for pair in pairs + (timed_cases(steps[name]) if timed else [])]
            while rest:
                # A crash ends the process. Continue with the case after it.
                outcomes, hung = attempt(binary, rest)
                failures += [describe(*item) for item in zip(rest, outcomes) if item[1] is not None]
                count += len(outcomes)
                rest = rest[len(outcomes):]
                if hung and rest:
                    failures.append(f"{lang}_{name} skipped {len(rest)} later cases after the timeout")
                    rest = []
    if not failures:
        # State kept between kernels only shows when they share a process.
        shared = [(name, lang, *pair) for name in KERNELS for pair in pairs for lang in RUN.LANGS]
        outcomes, _ = attempt(binary, shared)
        failures = [describe(*item) + ", only after earlier kernels in the same process"
                    for item in zip(shared, outcomes) if item[1] is not None]
        count += len(outcomes)
    return failures, count


def probe(tmp, flags, *, timed):
    binary = tmp / "probe"
    subprocess.run(["clang", *RUN.CPU, "-std=c11", "-I", tmp, HERE / "kernels_probe.c",
                    tmp / "vela.o", *flags, tmp / "librust.a", tmp / "libblood.a", "-o", binary],
                   check=True)
    failures, count = diagnose(binary, timed=timed)
    print("\n".join(failures + [f"Diagnosis only. {len(failures)} failures in {count} cases, "
                                "one process per kernel and language. Nothing was timed."]))
    return failures


def race(tmp, flags, *, check):
    try:
        return RUN.run(tmp / "race", *(["--check"] if check else []), capture=True)
    except subprocess.CalledProcessError as error:
        # The driver names a wrong answer but not the case behind a crash.
        print(f"The race stopped with status {error.returncode}. Looking for the cases.",
              file=sys.stderr)
        failures = probe(tmp, flags, timed=not check)
        raise ValueError(f"the race failed. The diagnosis lists {len(failures)} failures") from error


def summary(env, cases):
    """Assemble the report with the fields and order of bench/run.py."""
    return {
        "time_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "environment": env, "rounds": RUN.ROUNDS, "preflight_cases": RUN.PREFLIGHT,
        "primary_clock": "cpu_ns", "minimum_fraction": RUN.MARGIN,
        "per_comparison_alpha": RUN.ALPHA,
        "strict_pass": all(r["verdict"] == "win" for case in cases.values()
                           for r in case["vs"].values()),
        "cases": cases,
    }


def keep(tmp, folder):
    folder.mkdir()
    for name in ("vela.s", "vela.json", "vela.o", "librust.a", "libblood.a", "race"):
        if (tmp / name).exists():
            shutil.copy2(tmp / name, folder / name)


def add_rival_tools():
    # The same folders as bench/run.py. The Vela build never sees them.
    os.environ["PATH"] += os.pathsep + os.pathsep.join([
        os.path.expanduser("~/.cargo/bin"), os.path.expanduser("~/Library/Developer/Blood/bin"),
        "/opt/homebrew/opt/lld@22/bin",
    ])


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", type=Path, help="save full results including every raw sample")
    parser.add_argument("--strict", action="store_true", help="exit 2 unless Vela wins all comparisons")
    parser.add_argument("--check", action="store_true", help="check edge cases only, without collecting timings")
    parser.add_argument("--probe", action="store_true",
                        help="list every failing case with one process per kernel, without timings")
    parser.add_argument("--keep", type=Path, metavar="DIR",
                        help="copy the Vela listing, its record and the linked files to a new folder")
    args = parser.parse_args()
    if args.check and (args.json or args.strict):
        parser.error("--check cannot be combined with --json or --strict")
    if args.probe and (args.check or args.json or args.strict):
        parser.error("--probe cannot be combined with --check, --json or --strict")
    for path in filter(None, (args.json, args.keep)):
        if path.exists() or not path.parent.is_dir():
            parser.error("Use a fresh output path in an existing folder")
    require_standalone()
    os.environ["VELA_DRIVER"] = "self-hosted"
    add_rival_tools()
    with tempfile.TemporaryDirectory(prefix="vela-race-") as directory:
        tmp = Path(directory).resolve()
        # Refresh stale tools first, then hold on to one generation of them.
        (tmp / "tools").mkdir()
        bootstrap.prepare(tmp / "tools")
        before = snapshot()
        try:
            flags = build(tmp)
            require_unchanged(before, snapshot())
            verify_vela(tmp, before)
        finally:
            if args.keep:
                keep(tmp, args.keep)
        if args.probe:
            return 1 if probe(tmp, flags, timed=True) else 0
        if args.check:
            if race(tmp, flags, check=True) != f"verified,{RUN.PREFLIGHT}":
                raise ValueError("the driver did not finish its correctness checks")
            print(f"All {RUN.PREFLIGHT} edge cases matched in all three languages.")
            return 0
        env = environment(tmp, before, flags)
        report = summary(env, RUN.summarize(race(tmp, flags, check=False)))
    RUN.display(report)
    if args.json:
        with args.json.open("x", encoding="utf-8") as file:
            file.write(json.dumps(report, indent=2) + "\n")
    return 2 if args.strict and not report["strict_pass"] else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"Benchmark failed: {error}")
