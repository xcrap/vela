"""Interleave two Vela versions on the standard application fixtures."""
import argparse
from contextlib import contextmanager
import datetime
import hashlib
import importlib.util
import json
from pathlib import Path
import platform
import random
import socketserver
from statistics import median
import subprocess
import sys
import tempfile
import threading

ROOT = Path(__file__).resolve().parents[1]
APPS = ROOT / "apps"
sys.path.insert(0, str(APPS))
import bench as apps  # noqa: E402


def module(name):
    spec = importlib.util.spec_from_file_location(name, apps.app_dir(name) / "bench.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


http = module("httpbench")
net = module("netbench")
PROGRAMS = {name: "vela-" + name for name in apps.NAMES}
PROGRAMS.update({"http": "vela-httpbench", "http-patch": "vela-httpbench/structured",
                 "tcp": "vela-netbench", "fanout": "vela-fanout"})
PAIRS = 40
SEED = 106


@contextmanager
def fixture(name, work):
    if name in apps.NAMES:
        path = work / "fixture"
        yield path, apps.fixture(name, path)
        return
    if name.startswith("http"):
        patch = name == "http-patch"
        server = http.Loopback(("127.0.0.1", 0), http.StructuredFixture if patch else http.Fixture)
        arg = "http://%s:%d/fixture" % server.server_address
        expected = (http.structured_answer if patch else http.answer)("/fixture")
    else:
        cls = socketserver.ThreadingTCPServer if name == "fanout" else socketserver.TCPServer
        server = cls(("127.0.0.1", 0), net.Fixture)
        server.streams = 4 if name == "fanout" else 1
        server.barrier = threading.Barrier(server.streams)
        server.payload, server.fragment = net.DATA, False
        arg, expected = str(server.server_address[1]), net.answer(net.DATA) * server.streams
    with server:
        thread = threading.Thread(target=server.serve_forever, args=(.02,), daemon=True)
        thread.start()
        try:
            yield arg, expected
            if getattr(server, "failure", None):
                raise RuntimeError("fixture failed") from server.failure
        finally:
            server.shutdown()
            thread.join(5)


def paired(name, versions, rng):
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        binaries, digests = {}, {}
        db = work / "fresh.sqlite"
        for label, (root, compiler) in versions.items():
            src = root / "apps" / PROGRAMS[name] / "main.vel"
            exe = work / label / "program"
            exe.parent.mkdir()
            subprocess.run([compiler, "build", src, "-o", exe], cwd=root, check=True,
                           stdout=subprocess.DEVNULL)
            digests[label] = hashlib.sha256(exe.read_bytes()).hexdigest()
            binaries[label] = (exe, "import", db) if name == "expenses" else exe
        samples = []
        order = ["previous", "current"]
        orders = [order, order[::-1]] * (PAIRS // 2)
        rng.shuffle(orders)
        with fixture(name, work) as (arg, expected):
            records = apps.expenses.rows(arg.read_bytes()) if name == "expenses" else None
            for sequence in [order, *orders]:
                results = {}
                for label in sequence:
                    results[label] = apps.measure(binaries[label], arg, expected)
                    if records is not None:
                        apps.expenses.verify(db, records)
                        db.unlink()
                samples.append({"order": sequence, "results": results})
        samples = samples[1:]  # one unreported warm-up launch per version
    values = {key: [row["results"][key]["cpu_ns"] for row in samples] for key in order}
    medians = {k: median(v) for k, v in values.items()}
    faster = sum(new < old for new, old in zip(values["current"], values["previous"]))
    print(f"{name} · {medians['previous']/1e6:.3f} to {medians['current']/1e6:.3f} ms CPU · "
          f"{faster}/{PAIRS} faster", flush=True)
    return {"binary_sha256": digests, "median_cpu_ns": medians, "current_faster": faster,
            "samples": samples}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path, help="previous Vela checkout with matching apps")
    parser.add_argument("--previous-driver", type=Path, help="prebuilt driver for that checkout")
    parser.add_argument("--json", type=Path, required=True)
    args = parser.parse_args()
    if args.json.exists() or not args.json.parent.is_dir():
        parser.error("choose a new report file in an existing directory")
    old = args.previous.resolve()
    versions = {"previous": (old, (args.previous_driver or old / "vela").resolve()),
                "current": (ROOT, ROOT / "vela")}
    rng = random.Random(SEED)
    report = {"time_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
              "platform": platform.platform(), "pairs": PAIRS, "seed": SEED,
              "versions": {key: subprocess.check_output([exe, "--version"], cwd=repo,
                           text=True).strip() for key, (repo, exe) in versions.items()},
              "cases": {name: paired(name, versions, rng) for name in PROGRAMS}}
    with args.json.open("x") as out:
        json.dump(report, out, indent=2)
        out.write("\n")


if __name__ == "__main__":
    main()
