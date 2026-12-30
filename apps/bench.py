#!/usr/bin/env python3
"""Check or compare the Vela, Blood, Rust, C and PHP apps on the same files."""
import argparse
import datetime
from decimal import Decimal, ROUND_HALF_UP
import hashlib
from itertools import permutations
import json
import os
from pathlib import Path
import platform
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time

APPS = Path(__file__).resolve().parent
ROOT = APPS.parent
PROJECT = "vela"
PACKAGES = ROOT / "packages"
COMPILER = PACKAGES / PROJECT / "src"


def app_dir(name):
    """Keep workload IDs independent of the application directory prefix."""
    return APPS / f"{PROJECT}-{name}"


def package_sources():
    # Folder aliases are local conveniences. Only record real package inputs
    # so a clean checkout can reproduce every fingerprint in the report.
    for package in PACKAGES.iterdir():
        if package.is_symlink() or not package.is_dir():
            continue
        yield from (src for src in (package / "src").rglob("*") if src.is_file())
        # The web package keeps its launcher and transport at package level.
        yield from package.glob("*.py")


sys.path.insert(0, str(app_dir("expenses")))
sys.path.insert(0, str(ROOT / "bench"))
import workload as expenses  # noqa: E402
from run import MARGIN, compare, stats  # noqa: E402
from native_host import LINUX_X86, cpu_name, standalone, compiler_info  # noqa: E402

NAMES = ("textstat", "ledger", "manifest", "balance", "tokens", "expenses")
CARGO_APPS = ("manifest", "tokens", "expenses")
LANGS = ("vela", "blood", "rust", "c", "php")
STRICT = ("blood", "rust")
THREE_WAY = ("vela", *STRICT)
ALPHA = 0.05 / (len(NAMES) * (len(LANGS) - 1))
# Balanced Williams design. Every language occupies each position equally often
# and immediately precedes each of the others the same number of times.
FORWARD = [tuple(LANGS[(i + j) % 5] for j in (0, 1, 4, 2, 3)) for i in range(5)]
ORDERS = FORWARD + [order[::-1] for order in FORWARD]
ROUNDS = len(ORDERS) * 3
C_FLAGS = ["-O3", "-mcpu=native", "-std=c11", "-Wall", "-Wextra"]
BREW = Path(os.environ.get("HOMEBREW_PREFIX", "/opt/homebrew")) / "opt"
RUST_FLAGS = ["--edition=2021", "-C", "panic=abort", "-C", "opt-level=3", "-C", "target-cpu=native"]
BLOOD_FLAGS = ["--release", "--opt", "3"]
CARGO_FLAGS = ["--locked", "--offline", "--release"]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def environment(langs=LANGS):
    def version(*args):
        return subprocess.check_output(args, cwd=ROOT, text=True).splitlines()[0]

    sources = [APPS / "bench.py", APPS / "input.php", APPS / "input.h",
               ROOT / "bench/run.py", ROOT / "vela", app_dir("expenses") / "workload.py"]
    sources.extend(package_sources())
    for name in NAMES:
        for pattern in ("main.*", "*.vel", "Cargo.*", "blood/*.blood"):
            sources.extend(app_dir(name).glob(pattern))
    if LINUX_X86:
        sources.append(ROOT / "bench/native_host.py")
    extra = {}
    if langs == LANGS:
        extra = {
            "php": version("php", "-v"), "php_sqlite": version("php", "-r", 'echo SQLite3::version()["versionString"];'),
            "php_cli_opcache": version("php", "-r", 'echo (int)ini_get("opcache.enable_cli");'),
            "system_sqlite": version("/usr/bin/sqlite3", "--version"),
            "c_libraries": {name: str((BREW / name).resolve()) for name in ("json-c", "simdutf")},
            "c_flags": C_FLAGS,
        }
    if standalone():
        subprocess.run(["sh", ROOT / "packages/vela/bootstrap/core/build.sh", "--x86-64", "refresh"],
                       check=True)
        extra.update(**compiler_info(), cc=version("cc", "--version"),
                     sqlite_assembler=version("as", "--version"), sqlite_linker=version("ld", "--version"),
                     sqlite_adapter_flags=["--64"])
        sources.extend(ROOT / "tools/linux" / name
                       for name in ("native.py", "adapters.s", "bridge.py", "bridge.s"))
    elif LINUX_X86:
        extra.update(cc=version("cc", "--version"),
                     vela_cc_flags=["-O3", "-march=native", "-ffp-contract=off", "-fno-strict-aliasing"])
        sources.extend([ROOT / "packages/vela/src/x86.rs",
                        ROOT / "packages/vela/src/x86/prelude.h",
                        ROOT / "packages/vela/src/x86/runtime.rs"])
    return {
        **extra,
        "os": platform.platform(), "architecture": platform.machine(),
        "cpu": cpu_name(),
        "vela": version("./vela", "--version"),
        "blood": version("blood", "--version"), "rust": version("rustc", "--version"),
        "clang": version("clang", "--version"), "cargo": version("cargo", "--version"),
        "python": platform.python_version(), "sqlite_fixture_version": sqlite3.sqlite_version,
        "rust_flags": RUST_FLAGS, "blood_flags": BLOOD_FLAGS, "BLOOD_CPU": "native",
        "cargo_flags": CARGO_FLAGS, "cargo_RUSTFLAGS": "-C target-cpu=native",
        "source_sha256": {str(src.relative_to(ROOT)): sha(src) for src in sorted(sources)},
    }


def build(name, language, work, *, check=False):
    src = work / name if name == "expenses" and language != "vela" else app_dir(name)
    exe = work / language
    cwd = ROOT
    env = os.environ.copy()
    if language == "vela":
        if standalone():
            env["VELA_DRIVER"] = "self-hosted"
        else:
            env.setdefault("VELA_DRIVER", "legacy")
        cmd = ["./vela", "build", src / "main.vel", "-o", exe]
    elif language == "blood":
        # Blood writes package-local metadata. Isolate that store in the temporary tree.
        cwd = work / "package"
        cwd.mkdir()
        for source in (src / "blood").glob("*.blood"):
            shutil.copyfile(source, cwd / source.name)
        if LINUX_X86 and name in ("balance", "expenses"):
            # Only change the platform key in the temporary package. The
            # exported functions, native SQLite library and SQL stay identical.
            package = cwd / "package.blood"
            original = package.read_text()
            declaration = 'macos: Link { libs: ["sqlite3"] }'
            if original.count(declaration) != 1 or "linux:" in original:
                raise ValueError(f"{name} needs review of its Blood SQLite link settings")
            package.write_text(original.replace(declaration, 'linux: Link { libs: ["sqlite3"] }'))
        env["BLOOD_CPU"] = "native"
        cmd = ["blood", "build", name + ".main", *BLOOD_FLAGS, "-o", exe]
    elif language == "php":
        script = src / "main.php"
        return ("php", script), {"build_wall_ns": None, "executable_bytes": None,
                                 "source_bytes": script.stat().st_size + (APPS / "input.php").stat().st_size}
    elif language == "c":
        cmd = ["clang", *C_FLAGS, src / "main.c", "-o", exe]
        if name in ("balance", "expenses"):
            cmd += ["-lsqlite3"]
        if name != "balance":
            libraries = ["simdutf", "json-c"] if name in CARGO_APPS else ["simdutf"]
            for library in libraries:
                prefix = BREW / library
                cmd += ["-I", prefix / "include", "-L", prefix / "lib", "-l" + library]
    elif name in CARGO_APPS:
        # A fresh target directory includes compilation of the locked JSON library.
        cwd = src
        env.update(CARGO_TARGET_DIR=str(work / "target"), RUSTFLAGS="-C target-cpu=native")
        cmd = ["cargo", "build", *CARGO_FLAGS]
        exe = work / "target" / "release" / name
    else:
        cmd = ["rustc", *RUST_FLAGS, src / "main.rs", "-o", exe]
    start = None if check else time.perf_counter_ns()
    subprocess.run(cmd, check=True, cwd=cwd, env=env, stdout=subprocess.DEVNULL)
    elapsed = None if check else time.perf_counter_ns() - start
    return exe, {"build_wall_ns": elapsed, "executable_bytes": exe.stat().st_size, "sha256": sha(exe)}


def database(path, values):
    with sqlite3.connect(path) as con:
        con.execute("CREATE TABLE ledger(cents INTEGER NOT NULL)")
        con.executemany("INSERT INTO ledger VALUES (?)", ((v,) for v in values))
    con.close()
    # Expected totals are arithmetic on the source values, independent of SQLite.
    rows = [{"entries": len(values), "net_cents": sum(values)}]
    return (json.dumps(rows, separators=(",", ":")) + "\n").encode()


def reference(name, data):
    if name == "expenses":
        return expenses.reference(data)
    if name == "textstat":
        lines = data.count(b"\n")
        return f"lines {lines}\nwords {len(data.split())}\nbytes {len(data)}\n".encode()
    if name == "ledger":
        values = [int(x) for x in data.splitlines()]
        credits = sum(x > 0 for x in values)
        debits = sum(x < 0 for x in values)
        return (f"entries {len(values)}\ncredits {credits}\ndebits {debits}\n"
                f"net_cents {sum(values)}\n").encode()
    if name == "tokens":
        rows = json.loads(data, parse_float=Decimal, parse_int=Decimal)["entries"]
        messages = sum(row["messageCount"] for row in rows)
        tokens = sum(row[key] for row in rows for key in ("input", "output", "cacheRead", "cacheWrite"))
        micros = sum(int((row["cost"] * 10**6).quantize(1, rounding=ROUND_HALF_UP)) for row in rows)
        return (f"models {len(rows)}\nmessages {messages}\ntokens {tokens}\n"
                f"cost_usd {micros // 10**6}.{micros % 10**6:06d}\n").encode()
    doc = json.loads(data)
    return f"{doc['name']}@{doc['version']}\n".encode()


def token_entry(index):
    return {"client": "claude", "model": f"demo-{index}", "input": index * 19_877 % 10**9,
            "output": index * 6_557 % 10**9, "cacheRead": index * 11 % 10**6,
            "cacheWrite": index % 89, "reasoning": index % 43, "messageCount": index % 37 + 1,
            "cost": [0.00512, 0.5078419, 0.0012932, 0.00001, 1.2345674][index % 5]}


def fixture(name, path, *, token_rows=1009):
    if name == "expenses":
        data = expenses.fixture()
    elif name == "textstat":
        data = ("Faial\tSão Jorge  🌊\r\nPico\vTerceira\fFlores\n".encode() * 100_003
                + b"Corvo")
    elif name == "tokens":
        data = json.dumps({"entries": [token_entry(i) for i in range(token_rows)],
                           "totalCost": 42, "totalTokens": 999}).encode()
    elif name == "manifest":
        packages = {f"node_modules/pkg-{i}": {"version": f"1.{i % 40}.0",
                    "optional": i % 2 == 0, "license": "MIT"} for i in range(12_007)}
        data = json.dumps({"name": "@azores/açores", "lockfileVersion": 3,
                           "packages": packages, "version": "0.3.0"}).encode()
    else:
        amounts = [((i * 7919) % 200_001) - 100_000 for i in range(300_007)]
        if name == "balance":
            return database(path, amounts)
        data = "\n".join(f"{n:+d}" for n in amounts).encode()
    path.write_bytes(data)
    return reference(name, data)


def edges(name, work):
    # None means the app must reject the input with a normal nonzero exit.
    yield [], None
    yield [work / "missing"], None
    yield [work / "unused", work / "unused"], None
    if name == "balance":
        for i, values in enumerate(([], [0], [1, -3, 5], [-(2**63)], [2**63 - 1, 1])):
            path = work / f"case {i}.db"
            expected = database(path, values)
            yield [path], expected if sum(values) < 2**63 else None
        bad = work / "bad.db"
        bad.write_bytes(b"invalid database")
        yield [bad], None
        return
    if name == "expenses":
        good, bad = expenses.edges()
    elif name == "textstat":
        good = [b"", b"\t\r\f\v ", b"one", b"one\n\ntwo\n",
                "São\u00a0Miguel\tFaial 🌊\r\n".encode()]
        bad = [b"bad\0text", b"bad\xfftext"]
    elif name == "ledger":
        good = [b"", b"0", b"-0\n+0\r\n", b"-400\r\n+125\n99",
                b"999999999999999999\n-999999999999999999\n"]
        bad = [b"+", b"12x\n", b"\n", b"7\n\n", b"15\r", b"1.99",
               b"1000000000000000000", b"999999999999999999\n" * 10,
               b"-999999999999999999\n" * 10]
    elif name == "tokens":
        def report(*entries):
            return json.dumps({"entries": entries}).encode()
        row = token_entry(1)
        good = [report(), report(row), report(row, row, token_entry(3)),
                report(dict(row, input=10**9, output=10**9, cacheRead=10**9, cacheWrite=10**9,
                            messageCount=10**9, cost=0))]
        bad = [b"{}", b'{"entries":{}}', b'{"entries":[', report({}),
               report(dict(row, cost=-0.05)), report(dict(row, output=-1))]
    else:
        good = [b'{"name":"p","version":"1"}',
                br'{"name":"old","other":[1,false,null],"n\u0061me":"S\u00e3o","version":"2"}',
                br'{"version":"\uD83C\uDF0A","name":"\"quote\""}']
        bad = [b"", b"[]", b'{"name":"x"}', b'{"name":1,"version":"x"}',
               br'{"name":"\u0000","version":"x"}', good[0] + b" {}",
               b'{"name":"x","version":"y","other":[1,]}']
    path = work / "input with spaces"
    for data in good:
        path.write_bytes(data)
        yield [path], reference(name, data)
    for data in bad:
        path.write_bytes(data)
        yield [path], None


def command(exe):
    return exe if isinstance(exe, tuple) else (exe,)


def validate(exe, args, expected, label):
    result = subprocess.run([*command(exe), *args], capture_output=True, timeout=30)
    if expected is None:
        if result.returncode <= 0 or result.stdout:
            raise ValueError(f"{label} should have rejected the input, got {result}")
    elif result.returncode != 0 or result.stdout != expected:
        raise ValueError(f"{label} expected {expected!r}, got {result}")


def child_process_clock(pid):
    # Linux keeps a child's process clock available after exit until wait4
    # reaps it. Query the kernel for its clock ID instead of encoding a PID.
    import ctypes
    clock = ctypes.c_int()
    error = ctypes.CDLL(None).clock_getcpuclockid(pid, ctypes.byref(clock))
    if error:
        raise OSError(error, os.strerror(error))
    return time.clock_gettime_ns(clock.value)


def measure(exe, path, expected, *, process_clock=False):
    # Reap this child directly so RSS and CPU are not polluted by prior runs.
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        start = time.perf_counter_ns()
        with subprocess.Popen([*command(exe), path], stdout=out, stderr=err) as child:
            if process_clock:
                os.waitid(os.P_PID, child.pid, os.WEXITED | os.WNOWAIT)
                wall_ns = time.perf_counter_ns() - start
                process_ns = child_process_clock(child.pid)
            _, status, usage = os.wait4(child.pid, 0)
            if not process_clock:
                wall_ns = time.perf_counter_ns() - start
            child.returncode = os.waitstatus_to_exitcode(status)
        out.seek(0)
        err.seek(0)
        if child.returncode or out.read() != expected:
            raise ValueError(f"{exe} failed timed output check, stderr {err.read()!r}")
    wait4_ns = round((usage.ru_utime + usage.ru_stime) * 1e9)
    cpu_ns = process_ns if process_clock else wait4_ns
    if min(cpu_ns, wall_ns, usage.ru_maxrss) <= 0:
        raise ValueError(f"{exe} invalid child resource measurement (CPU={cpu_ns} ns) "
                         f"(user={usage.ru_utime}, system={usage.ru_stime}, "
                         f"wall_ns={wall_ns}, maxrss={usage.ru_maxrss})")
    # Linux reports KiB, Darwin reports bytes.
    peak = usage.ru_maxrss * (1024 if sys.platform == "linux" else 1)
    result = {"cpu_ns": cpu_ns, "wall_ns": wall_ns, "peak_rss_bytes": peak}
    if process_clock:
        result["wait4_cpu_ns"] = wait4_ns
    return result


def benchmark(name, work, langs, check, *, token_rows=1009, process_clock=False):
    work.mkdir()
    binaries, builds = {}, {}
    db = work / "fresh.sqlite"
    if name == "expenses" and any(lang != "vela" for lang in langs):
        expenses.prepare(work)
    for language in langs:
        exe, builds[language] = build(name, language, work, check=check)
        binaries[language] = (*command(exe), "import", db) if name == "expenses" else exe

    def check_database(records):
        if name == "expenses":
            if records is not None:
                expenses.verify(db, records)
            db.unlink(missing_ok=True)

    count = 0
    for count, (args, answer) in enumerate(edges(name, work), 1):
        rows = expenses.rows(args[0].read_bytes()) if name == "expenses" and answer is not None else None
        for language, exe in binaries.items():
            validate(exe, args, answer, f"{name}/{language} input {count}")
            check_database(rows)
    path = work / "fixture"
    answer = fixture(name, path, token_rows=token_rows)
    rows = expenses.rows(path.read_bytes()) if name == "expenses" else None
    for language, exe in binaries.items():
        validate(exe, [path], answer, f"{name}/{language} full fixture")
        check_database(rows)
    print(f"{name} passed {count + 1} inputs per language", flush=True)
    if check:
        return
    case = {"builds": builds, "preflight_cases": count + 1, "input_bytes": path.stat().st_size,
            "input_sha256": sha(path), "output": answer.decode(), "samples": []}
    # For three languages use all six orders five times. Keep the original
    # correction for 24 comparisons even when C and PHP are not requested.
    orders = list(permutations(THREE_WAY)) if langs == THREE_WAY else ORDERS
    for i in range(ROUNDS):
        order = orders[i % len(orders)]
        sample = {}
        for lang in order:
            sample[lang] = measure(binaries[lang], path, answer, process_clock=process_clock)
            check_database(rows)
        case["samples"].append({"round": i, "order": order, "results": sample})
    for metric in ("cpu_ns", "wall_ns", "peak_rss_bytes"):
        times = {lang: [s["results"][lang][metric] for s in case["samples"]] for lang in langs}
        case[metric] = {lang: stats(times[lang]) for lang in langs}
        if metric == "cpu_ns":
            case["vs"] = {lang: compare(times["vela"], times[lang], alpha=ALPHA)
                          for lang in langs[1:]}
    if sha(path) != case["input_sha256"]:
        raise ValueError(f"{name} changed its input file")
    return case


def display(report):
    print("All app results matched the reference. CPU and elapsed times are medians per process.")
    print("App        Language     CPU ms   Wall ms   RSS MiB  Build ms     Bytes  Vela verdict")
    for name, case in report["cases"].items():
        # HTTP and TCP reports always run the full set and omit languages.
        for lang in report.get("languages", LANGS):
            cpu = case["cpu_ns"][lang]["median"] / 1e6
            wall = case["wall_ns"][lang]["median"] / 1e6
            rss = case["peak_rss_bytes"][lang]["median"] / 2**20
            build = case["builds"][lang]
            verdict = case["vs"].get(lang, {}).get("verdict", "")
            compile_ms = "-" if lang == "php" else f"{build['build_wall_ns']/1e6:.1f}"
            size = build["executable_bytes"] or "-"
            print(f"{name:<10} {lang:<9} {cpu:9.3f} {wall:9.3f} {rss:9.2f}"
                  f" {compile_ms:>9} {size:>9}  {verdict}")
    print("Strict app comparison against Blood and Rust", "PASS" if report["strict_pass"] else "FAIL")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="check outputs without benchmarking")
    parser.add_argument("--vela-only", action="store_true", help="only with --check")
    parser.add_argument("--three-way", action="store_true",
                        help="Vela, Blood and Rust only, keeping the five-language correction")
    parser.add_argument("--process-clock", action="store_true",
                        help="Linux three-way runs only, use the POSIX process CPU clock throughout")
    parser.add_argument("--large-tokens", action="store_true",
                        help="separate 30,000-entry Tokens export comparison, at the same thresholds")
    parser.add_argument("--strict", action="store_true", help="exit 2 unless all Rust and Blood comparisons win")
    parser.add_argument("--json", type=Path, help="write the full report including raw samples")
    args = parser.parse_args()
    if args.process_clock and (not LINUX_X86 or not args.three_way or args.check):
        parser.error("--process-clock needs a timed Linux x86-64 --three-way run")
    if args.three_way and args.vela_only:
        parser.error("--three-way cannot be combined with --vela-only")
    if LINUX_X86 and not (args.three_way or args.vela_only):
        parser.error("Linux x86-64 supports --three-way or --check --vela-only")
    if args.vela_only and not args.check:
        parser.error("--vela-only requires --check")
    if args.check and (args.json or args.strict):
        parser.error("--check cannot be combined with --json or --strict")
    if args.json and args.json.exists():
        parser.error("Use a fresh output path")
    os.environ["PATH"] += os.pathsep + os.pathsep.join([
        os.path.expanduser("~/.cargo/bin"), os.path.expanduser("~/Library/Developer/Blood/bin"),
        "/opt/homebrew/opt/lld@22/bin",
    ])
    langs = ("vela",) if args.vela_only else THREE_WAY if args.three_way else LANGS
    env = None if args.check else environment(langs)
    with tempfile.TemporaryDirectory(prefix="vela-apps-") as directory:
        if args.large_tokens:
            cases = {"tokens-large": benchmark("tokens", Path(directory) / "tokens", langs,
                                               args.check, token_rows=30000, process_clock=args.process_clock)}
        else:
            cases = {name: benchmark(name, Path(directory) / name, langs, args.check,
                                     process_clock=args.process_clock) for name in NAMES}
    if args.check:
        return 0
    passed = all(case["vs"][lang]["verdict"] == "win" for case in cases.values() for lang in STRICT)
    report = {"time_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(), "languages": langs,
              "strict_languages": STRICT, "environment": env, "rounds": ROUNDS,
              "primary_clock": "posix_child_process_cpu_ns" if args.process_clock else "child_user_plus_system_cpu_ns",
              "minimum_fraction": MARGIN, "per_comparison_alpha": ALPHA, "strict_pass": passed,
              "cases": cases}
    display(report)
    if args.json:
        with args.json.open("x", encoding="utf-8") as file:
            file.write(json.dumps(report, indent=2) + "\n")
    return 2 if args.strict and not passed else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f"App benchmark failed: {error}")
