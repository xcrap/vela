#!/usr/bin/env python3
"""Run the pinned TCP and HTTP client fixtures on self-hosted Linux x86-64."""
import argparse
import datetime
import importlib.util
from itertools import permutations
import json
import os
from pathlib import Path
import shutil
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace

from native_host import standalone_object

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / "packages/vela/bootstrap/core"
LINUX = ROOT / "tools/linux"
C_FLAGS = ["-O3", "-march=native", "-ffunction-sections", "-fdata-sections"]
LINK = ["-Wl,--gc-sections", "-ldl", "-pthread", "-lm"]


def load_suite(http):
    name = "httpbench" if http else "netbench"
    path = ROOT / "apps" / ("vela-" + name) / "bench.py"
    spec = importlib.util.spec_from_file_location(name, path)
    suite = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(suite)
    # The pinned suites compute their original four-comparison alpha on import.
    # Run every permutation five times, like apps/bench.py --three-way.
    apps = suite.apps
    suite.apps = SimpleNamespace(**vars(apps))
    suite.apps.LANGS = apps.THREE_WAY
    suite.apps.ORDERS = list(permutations(apps.THREE_WAY))
    if apps.ROUNDS % len(suite.apps.ORDERS) or suite.ALPHA != 0.05 / 4:
        raise ValueError("review the pinned suite schedule and significance threshold")
    return suite


def http_build(apps, source, work, check):
    # Use the same native bridge, C runtime and startup path for all counters.
    # The external pair shares a single client object, as in the pinned suite.
    shutil.copyfile(source / "main.vel", work / "main.vel")
    (work / "counter.vel").write_text("extern fn count(data: string) -> u64\n")
    # As in the pinned suite, exclude the shared transport build from both
    # external counter build times.
    transport = work / "client.o"
    shared_client = standalone_object(work / "main.vel", transport)
    shutil.copytree(source / "blood", work / "package")
    binaries, builds = {}, {}
    for lang in apps.THREE_WAY:
        start = None if check else time.perf_counter_ns()
        obj = work / "vela.o" if lang == "vela" else transport
        client = standalone_object(source / "main.vel", obj) if lang == "vela" else shared_client
        extras = []
        if lang != "vela":
            lib = work / (lang + ".a")
            if lang == "blood":
                subprocess.run(["blood", "build", "httpbench", *apps.BLOOD_FLAGS,
                                "--emit", "staticlib", "-o", lib,
                                "--emit-header", work / "httpbench.h"], check=True,
                               cwd=work / "package", env=dict(os.environ, BLOOD_CPU="native"))
            else:
                subprocess.run(["rustc", *apps.RUST_FLAGS, "--crate-type=staticlib",
                                source / "main.rs", "-o", lib], check=True)
            extras = ["-D" + lang.upper() + "_CLIENT", source / "main.c", lib]
        exe = binaries[lang] = work / lang
        subprocess.run(["cc", *C_FLAGS, "-I", apps.COMPILER, "-I", work,
                        *client, LINUX / "adapters.c", *extras, *LINK, "-o", exe], check=True)
        builds[lang] = {"build_wall_ns": None if check else time.perf_counter_ns() - start,
                        "executable_bytes": exe.stat().st_size, "sha256": apps.sha(exe),
                        "client_object_sha256": apps.sha(obj)}
    return binaries, builds


def execute(suite, source, work, workload, http, check):
    apps = suite.apps
    if http:
        binaries, builds = http_build(apps, source, work, check)
        patch = workload == "structured"
        server = suite.Loopback(("127.0.0.1", 0), suite.StructuredFixture if patch else suite.Fixture)
        params = ("http://%s:%d" % server.server_address, binaries, builds, check, patch)
    else:
        fanout = workload == "fanout"
        binaries, builds = {}, {}
        for lang in apps.THREE_WAY:
            binaries[lang], builds[lang] = apps.build(source.name.removeprefix("vela-"), lang,
                                                      work, check=check)
        server_type = socketserver.ThreadingTCPServer if fanout else socketserver.TCPServer
        server = server_type(("127.0.0.1", 0), suite.Fixture)
        server.streams = 4 if fanout else 1
        server.barrier = threading.Barrier(server.streams)
        server.payload, server.fragment = b"", False
        params = (server, binaries, builds, check)
    with server:
        thread = threading.Thread(target=server.serve_forever, args=(.02,), daemon=True)
        thread.start()
        try:
            case = suite.benchmark(*params)
        finally:
            server.shutdown()
            thread.join(5)
        if http and server.failure:
            raise ValueError(f"loopback fixture failed: {server.failure}") from server.failure
    return case


def environment(suite, source, http):
    apps = suite.apps
    env = apps.environment(apps.THREE_WAY)
    env.pop("sqlite_adapter_flags", None)
    files = [Path(__file__).resolve(), suite.HERE / "bench.py", LINUX / "selfhost.sh",
             *source.glob("main.*"), *source.glob("blood/*.blood"), *CORE.glob("*.vel"),
             *CORE.glob("*.sh")]
    if http:
        files += [source / "counter.vel", LINUX / "native.py", LINUX / "adapters.c",
                  LINUX / "bridge.py", LINUX / "bridge.s",
                  *(ROOT / "packages/vela-http/pure").glob("*.vel")]
        env.update(c_flags=C_FLAGS, link_flags=LINK,
                   rust_flags=[*apps.RUST_FLAGS, "--crate-type=staticlib"],
                   blood_flags=[*apps.BLOOD_FLAGS, "--emit", "staticlib"],
                   transport="Shared self-hosted Vela HTTP client with three counters")
    env["source_sha256"].update({str(p.relative_to(ROOT)): apps.sha(p) for p in sorted(files)})
    return env


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workload", choices=("tcp", "fanout", "http", "structured"))
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    if args.check and (args.strict or args.json):
        parser.error("--check cannot be combined with --strict or --json")
    if args.json and args.json.exists():
        parser.error("choose a fresh JSON path")
    os.environ.setdefault("VELA_DRIVER", "self-hosted")
    http = args.workload in ("http", "structured")
    suite = load_suite(http)
    apps = suite.apps
    if not apps.LINUX_X86 or os.environ["VELA_DRIVER"] != "self-hosted":
        parser.error("requires self-hosted Vela on Linux x86-64")
    source = {"fanout": apps.app_dir("fanout"),
              "structured": suite.HERE / "structured"}.get(args.workload, suite.HERE)
    env = None if args.check else environment(suite, source, http)
    with tempfile.TemporaryDirectory(prefix="vela-loopback-") as directory:
        case = execute(suite, source, Path(directory), args.workload, http, args.check)
    if args.check:
        return 0
    passed = all(case["vs"][lang]["verdict"] == "win" for lang in apps.STRICT)
    name = "http-patch" if args.workload == "structured" else args.workload
    report = {"time_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
              "environment": env, "languages": apps.THREE_WAY, "strict_languages": apps.STRICT,
              "rounds": apps.ROUNDS, "primary_clock": "child_user_plus_system_cpu_ns",
              "minimum_fraction": apps.MARGIN, "per_comparison_alpha": suite.ALPHA,
              "strict_pass": passed, "cases": {name: case}}
    apps.display(report)
    if args.json:
        with args.json.open("x") as stream:
            stream.write(json.dumps(report, indent=2) + "\n")
    return 2 if args.strict and not passed else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f"Loopback comparison failed: {error}")
