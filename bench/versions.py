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
def fixture(name, work, previous):
    if name == "expense-html":
        # Import outside the timer. Verify the input once, require the same
        # report bytes on every launch and check the database again on exit.
        path = work / "receipts.json"
        db = work / "report.sqlite"
        summary = apps.fixture("expenses", path)
        records = apps.expenses.rows(path.read_bytes())
        apps.validate(previous[0], ["import", db, path], summary, "report fixture")
        apps.expenses.verify(db, records)
        expected = subprocess.check_output([*previous, db])
        if not expected.strip():
            raise ValueError("empty expense report")
        yield db, expected
        apps.expenses.verify(db, records)
        return
    if name == "tokens-large":
        path = work / "fixture"
        yield path, apps.fixture("tokens", path, token_rows=30000)
        return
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


def paired(name, versions, rng, pairs=PAIRS):
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        binaries, digests = {}, {}
        db = work / "fresh.sqlite"
        for label, (root, compiler) in versions.items():
            app = {"expense-html": "expenses", "tokens-large": "tokens"}.get(name, name)
            src = root / "apps" / PROGRAMS[app] / "main.vel"
            exe = work / label / "program"
            exe.parent.mkdir()
            subprocess.run([compiler, "build", src, "-o", exe], cwd=root, check=True,
                           stdout=subprocess.DEVNULL)
            digests[label] = hashlib.sha256(exe.read_bytes()).hexdigest()
            if name == "expenses":
                binaries[label] = (exe, "import", db)
            elif name == "expense-html":
                binaries[label] = (exe, "html")
            else:
                binaries[label] = exe
        samples = []
        order = ["previous", "current"]
        orders = [order, order[::-1]] * (pairs // 2)
        rng.shuffle(orders)
        with fixture(name, work, binaries["previous"]) as (arg, expected):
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
          f"{faster}/{pairs} faster", flush=True)
    return {"binary_sha256": digests, "median_cpu_ns": medians, "current_faster": faster,
            "samples": samples}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path, help="previous Vela checkout with matching apps")
    parser.add_argument("--previous-driver", type=Path, help="prebuilt driver for that checkout")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--expense-html", action="store_true",
                      help="also measure rendering an existing receipt database separately")
    mode.add_argument("--large-tokens", action="store_true",
                      help="separate diagnostic on the 30,000-entry models export")
    mode.add_argument("--recheck", nargs="+", choices=PROGRAMS,
                      help="separate diagnostic with 160 extra pairs per named app")
    parser.add_argument("--json", type=Path, required=True)
    args = parser.parse_args()
    if args.json.exists() or not args.json.parent.is_dir():
        parser.error("choose a new report file in an existing directory")
    old = args.previous.resolve()
    versions = {"previous": (old, (args.previous_driver or old / "vela").resolve()),
                "current": (ROOT, ROOT / "vela")}
    names, seed, pairs = PROGRAMS, SEED, PAIRS
    if args.large_tokens:
        names, seed = ("tokens-large",), 634
    if args.recheck:
        if len(set(args.recheck)) != len(args.recheck):
            parser.error("list each application once")
        names, seed, pairs = args.recheck, 938, 160
    rng = random.Random(seed)
    report = {"time_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
              "platform": platform.platform(), "pairs": pairs, "seed": seed,
              "versions": {key: subprocess.check_output([exe, "--version"], cwd=repo,
                           text=True).strip() for key, (repo, exe) in versions.items()},
              "cases": {name: paired(name, versions, rng, pairs) for name in names}}
    if args.expense_html:
        # Keep the original ten workloads and their shuffle sequence intact.
        report["expense_html"] = paired("expense-html", versions, rng)
    with args.json.open("x") as out:
        json.dump(report, out, indent=2)
        out.write("\n")


if __name__ == "__main__":
    main()
