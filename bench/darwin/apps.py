#!/usr/bin/env python3
"""Check or compare standalone Vela apps with Blood and Rust on Apple Silicon.

The fixtures, edge cases, reference answers, sampling and thresholds all come
from apps/bench.py. This file only replaces how the Vela program is built and
records which apps the standalone toolchain cannot build yet.
"""
import argparse
import contextlib
import datetime
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TOOLS = ROOT / ".build/darwin-arm64"
TOOL_NAMES = ("vela-core", "vela-bundle", "vela-optimize")
# The system assembler, linker and Python. No Rust or Blood tool lives here.
VELA_PATH = "/usr/bin:/bin:/usr/sbin:/sbin"
# The Darwin bootstrap includes these in its fingerprint. Dropping one could
# trigger a rebuild with other settings, so pass them through unchanged.
SDK_VARIABLES = ("MACOSX_DEPLOYMENT_TARGET", "SDKROOT", "DEVELOPER_DIR")
OVERRIDES = ("VELA_STAGE", "VELA_LINKER", "VELA_REFERENCE_ARM64")
# The loader names the operation and the native service that it lacks.
MISSING = re.compile(r"(\w+\.\w+) requires (\w+), unavailable in a Vela-only build")
LINK_GATE = "Standalone native links require Linux x86-64"


def load(name, path):
    # apps/ and bench/ are folders without packages, so import by location.
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import apps_cases  # noqa: E402

suite = load("vela_apps_bench", ROOT / "apps/bench.py")
rival_build = suite.build
NAMES, THREE_WAY, STRICT = suite.NAMES, suite.THREE_WAY, suite.STRICT


class Unavailable(Exception):
    """The standalone toolchain lacks a native service that the app needs."""


def clean(text):
    """Drop local folders from anything that can end up in a log or report."""
    folders = {str(ROOT): "<repo>", os.path.realpath(tempfile.gettempdir()): "<tmp>",
               tempfile.gettempdir(): "<tmp>", str(Path.home()): "~"}
    for folder in sorted(folders, key=len, reverse=True):
        text = text.replace(folder, folders[folder])
    return text


def refuse_overrides(env, system=None, machine=None):
    """Stop before any build when the host or a variable selects another path."""
    if (system or platform.system(), machine or platform.machine()) != ("Darwin", "arm64"):
        raise ValueError("this comparison needs native Apple Silicon")
    if env.get("VELA_DRIVER", "self-hosted") != "self-hosted":
        raise ValueError("VELA_DRIVER must be unset or self-hosted")
    for name in OVERRIDES:
        if name in env:
            raise ValueError(f"unset {name} for standalone comparisons")


def vela_env(path=VELA_PATH):
    """A small environment for the Vela compiler, without any Rust tool."""
    for tool in ("rustc", "cargo", "blood"):
        if shutil.which(tool, path=path):
            raise ValueError(f"{tool} is reachable from the standalone build path")
    kept = {name: os.environ[name] for name in ("TMPDIR", *SDK_VARIABLES) if name in os.environ}
    return {**kept, "PATH": path, "HOME": "/var/empty", "VELA_DRIVER": "self-hosted"}


def vela(*args):
    return subprocess.run([ROOT / "vela", *args], cwd=ROOT, env=vela_env(), text=True,
                          capture_output=True)


def tool_state():
    """Fingerprint the compiler tools. Also notice any use of the reference driver."""
    driver = ROOT / ".build/vela"
    return {
        "vela_tools_sha256": {name: suite.sha(TOOLS / name) for name in TOOL_NAMES},
        "vela_tools_fingerprint": (TOOLS / "ready").read_text(),
    }, (driver.stat().st_mtime_ns, driver.stat().st_ino) if driver.exists() else None


def refresh_tools():
    # A stale tool set is rebuilt by its first use. Do that before hashing.
    result = vela("check", suite.app_dir("ledger") / "main.vel", "--self-hosted")
    if result.returncode:
        raise ValueError(f"standalone compiler check failed\n{clean(result.stderr)}")
    return tool_state()


def output(*args):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE, text=True).stdout


def macho(exe):
    """Record the linker and SDK that produced an executable."""
    build = output("/usr/bin/vtool", "-show-build", exe)
    return {key: re.search(rf"^\s*{key} (\S+)$", build, re.M).group(1)
            for key in ("minos", "sdk", "tool", "version")}


def audit_binary(exe, listing):
    """Require the runtime and every function from the self-hosted listing."""
    labels = set(re.findall(r"^(vc_main|user_\w+):", listing, re.M))
    symbols = {line.split()[-1] for line in output("/usr/bin/nm", exe).splitlines() if line.strip()}
    runtime = {"vc_main", "vc_array", "vc_read_file", "vc_print", "_vela_darwin_syscall"}
    if "vc_main" not in labels or not any(name.startswith("user_9600_") for name in labels):
        raise ValueError("the listing does not come from the standalone compiler")
    if not labels | runtime <= symbols:
        raise ValueError("the executable does not carry the standalone runtime and program")
    libraries = [line.split()[0] for line in output("/usr/bin/otool", "-L", exe).splitlines()[1:]]
    if libraries != ["/usr/lib/libSystem.B.dylib"]:
        raise ValueError(f"unexpected libraries in a standalone executable: {len(libraries)}")


def standalone_build(name, work, *, check=False):
    """Build with the self-hosted compiler once. Never retry another driver."""
    source, exe = suite.app_dir(name) / "main.vel", work / "vela"
    start = None if check else time.perf_counter_ns()
    result = vela("build", source, "--self-hosted", "-o", exe)
    elapsed = None if check else time.perf_counter_ns() - start
    if result.returncode:
        message = clean(result.stderr.strip())
        # Only a missing native service is a skip. Any other failure is a
        # compiler or app error and has to stop the run.
        if not exe.exists() and (MISSING.fullmatch(message) or message == LINK_GATE):
            raise Unavailable(message)
        raise ValueError(f"{name} standalone build failed\n{message}")
    listing = work / "vela.s"
    result = vela("asm", source, "--self-hosted", "-o", listing)
    if result.returncode:
        raise ValueError(f"{name} standalone listing failed\n{clean(result.stderr)}")
    audit_binary(exe, listing.read_text(encoding="utf-8"))
    return exe, {"build_wall_ns": elapsed, "executable_bytes": exe.stat().st_size,
                 "sha256": suite.sha(exe), "listing_sha256": suite.sha(listing), "macho": macho(exe)}


@contextlib.contextmanager
def captured(label):
    """Hold back build output, which names local folders, unless a step fails."""
    sys.stderr.flush()
    saved = os.dup(2)
    with tempfile.TemporaryFile() as log:
        os.dup2(log.fileno(), 2)
        try:
            yield
        except subprocess.CalledProcessError as error:
            log.seek(0)
            detail = clean(log.read().decode("utf-8", "replace"))[-4000:]
            raise ValueError(f"{label} failed with exit {error.returncode}\n{detail}") from None
        finally:
            os.dup2(saved, 2)
            os.close(saved)


def skip_entry(message):
    entry = {"reason": message}
    match = MISSING.fullmatch(message)
    if match:
        entry.update(operation=match.group(1), runtime=match.group(2))
    return entry


def run_app(name, work, check, langs=THREE_WAY):
    """Run one app through apps/bench.py. Return its case and a summary line."""
    binaries = {}

    def build(name, language, folder, *, check=False):
        if language == "vela":
            exe, info = standalone_build(name, folder, check=check)
        else:
            with captured(f"{name} {language} build"):
                exe, info = rival_build(name, language, folder, check=check)
            info["macho"] = macho(exe)
        binaries[language] = exe
        return exe, info

    suite.build = build
    shared = io.StringIO()
    try:
        with contextlib.redirect_stdout(shared):
            case = suite.benchmark(name, work, langs, check)
    finally:
        suite.build = rival_build
    # These inputs extend the shared preflight, which keeps its own count.
    extra = apps_cases.EXTRA.get(name)
    count = extra(binaries, work, suite.reference) if extra else 0
    if case is not None:
        case["extended_cases"] = count
    summary = shared.getvalue().strip() + (f" and {count} extended inputs" if count else "")
    return case, f"{summary} in {', '.join(langs)}"


def environment(tools):
    env = suite.environment(THREE_WAY)
    sources = [ROOT / "bench/native_host.py", ROOT / "bench/darwin/apps.py",
               ROOT / "bench/darwin/apps_cases.py", ROOT / "tools/linux/selfhost.sh"]
    boot = ROOT / "packages/vela/bootstrap"
    for folder, pattern in ((ROOT / "tools/darwin", "*"), (boot, "*.vel"), (boot / "core", "*.vel"),
                            (boot / "core", "*.s"), (boot / "core", "*.sh"),
                            (boot / "seed/darwin-arm64", "*")):
        sources.extend(path for path in folder.glob(pattern) if path.is_file())
    hashes = {**env.pop("source_sha256"), **{str(p.relative_to(ROOT)): suite.sha(p) for p in sources}}
    # The exact runtime text that is assembled into every hosted program. It
    # is the shortest way to tell two runtime versions apart.
    runtime = load("vela_darwin_assembly", ROOT / "tools/darwin/assembly.py").listing("", "hosted")
    return {
        "vela_driver": "self-hosted", **tools,
        "vela_runtime_sha256": hashlib.sha256(runtime.encode()).hexdigest(),
        "vela_flags": ["build", "SOURCE", "--self-hosted", "-o", "EXE"],
        "macos_deployment_target": os.environ.get("MACOSX_DEPLOYMENT_TARGET"),
        "lld": output("ld64.lld", "--version").splitlines()[0],
        **env, "source_sha256": dict(sorted(hashes.items())),
    }


def wins(cases):
    return bool(cases) and all(case["vs"][lang]["verdict"] == "win"
                               for case in cases.values() for lang in STRICT)


def make_report(cases, skipped, env, selected):
    """Keep the apps/bench.py layout and add the skipped apps."""
    return {"time_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(), "languages": THREE_WAY,
            "strict_languages": STRICT, "environment": env, "rounds": suite.ROUNDS,
            "primary_clock": "child_user_plus_system_cpu_ns", "minimum_fraction": suite.MARGIN,
            "per_comparison_alpha": suite.ALPHA, "strict_pass": wins(cases) and not skipped,
            "selected": list(selected), "cases": cases, "skipped": skipped}


def verify_report(report):
    """Recompute every median and verdict from the raw samples."""
    replay = load("vela_replay_native", ROOT / "bench/replay_native.py")
    replay.check(sorted([*report["cases"], *report["skipped"]]) == sorted(report["selected"]), "app list")
    replay.check(report["strict_pass"] is (wins(report["cases"]) and not report["skipped"]), "strict gate")
    for name, case in report["cases"].items():
        orders = [tuple(sample["order"]) for sample in case["samples"]]
        replay.check({o: orders.count(o) for o in orders} ==
                     {o: suite.ROUNDS // 6 for o in suite.permutations(THREE_WAY)}, f"{name} order")
        replay.check_metrics(name, case, True)
    if report["cases"]:
        # The shared replay knows no skipped apps. Give it the verdict over
        # the measured ones after checking the real gate above.
        replay.replay_cpu(dict(report, strict_pass=wins(report["cases"])), len(report["cases"]),
                          suite.ROUNDS, len(STRICT), family=len(NAMES) * 2)
    text = json.dumps(report)
    if clean(text) != text:
        raise ValueError("the report contains a local folder")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="check outputs without benchmarking")
    parser.add_argument("--json", type=Path, help="write the full report including raw samples")
    parser.add_argument("--strict", action="store_true",
                        help="exit 2 unless every comparison wins and no app was skipped")
    parser.add_argument("--only", choices=NAMES, action="append", metavar="NAME",
                        help="run one app, repeat for more: " + ", ".join(NAMES))
    args = parser.parse_args(argv)
    if args.check and (args.json or args.strict):
        parser.error("--check cannot be combined with --json or --strict")
    if args.json and args.json.exists():
        parser.error("Use a fresh output path")
    refuse_overrides(os.environ)
    # The shared code starts ./vela for its version and shared SQL. Pin the
    # driver there too. Only the rivals see the folders added to PATH.
    os.environ["VELA_DRIVER"] = "self-hosted"
    os.environ["PATH"] += os.pathsep + os.pathsep.join([
        os.path.expanduser("~/.cargo/bin"), os.path.expanduser("~/Library/Developer/Blood/bin"),
        "/opt/homebrew/opt/lld@22/bin"])
    tools, driver = refresh_tools()
    env = None if args.check else environment(tools)
    selected = [name for name in NAMES if not args.only or name in args.only]
    cases, skipped = {}, {}
    with tempfile.TemporaryDirectory(prefix="vela-apps-") as directory:
        for name in selected:
            try:
                case, summary = run_app(name, Path(directory) / name, args.check)
            except Unavailable as reason:
                skipped[name] = skip_entry(str(reason))
                print(f"{name} skipped, the standalone build is unavailable: {reason}", flush=True)
                if args.check:
                    # Keep the rivals checked, ready for the day it builds.
                    print(run_app(name, Path(directory) / (name + "-rivals"), True, STRICT)[1], flush=True)
                continue
            cases[name] = case
            print(summary, flush=True)
    if tool_state() != (tools, driver):
        raise ValueError("the compiler tools changed during the run")
    if args.check:
        return 0
    if environment(tools) != env:
        raise ValueError("sources or toolchains changed during the run")
    report = make_report(cases, skipped, env, selected)
    verify_report(report)
    suite.display(report)
    for name, entry in skipped.items():
        print(f"{name} skipped, which rules out a strict pass: {entry['reason']}")
    if args.json:
        with args.json.open("x", encoding="utf-8") as file:
            file.write(json.dumps(report, indent=2) + "\n")
    return 2 if args.strict and not report["strict_pass"] else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f"App benchmark failed: {clean(str(error))}")
