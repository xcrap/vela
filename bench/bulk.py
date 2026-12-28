"""Extra application checks with controlled database layouts and new stream sizes."""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import random
import socketserver
import sqlite3
import tempfile
import threading

from versions import ROOT, apps, net

SEED = 68531
PAGES = (4096, 16384)
SIZES = (128 * 1024 + 17, 12 * 1024 * 1024 + 73)
ALPHA = 0.05 / ((len(PAGES) + len(SIZES)) * (len(apps.LANGS) - 1))


def receipts():
    # Unsorted IDs, escaped text, non-ASCII and 100 updates in the same import.
    rng = random.Random(SEED)
    values = [apps.expenses.receipt(i + 10000) for i in range(4507)]
    rng.shuffle(values)
    for i, row in enumerate(values):
        row["merchant"] += f' "{rng.randrange(1000)}" – 東京'
        row["cents"] = rng.randint(1, 200000)
    values.extend(dict(row, cents=13) for row in values[:100])
    return json.dumps(values, ensure_ascii=False, separators=(",", ":")).encode()


def database(path, page):
    with sqlite3.connect(path) as db:
        db.execute(f"PRAGMA page_size={page}")
        db.executescript("CREATE TABLE init(v); DROP TABLE init; VACUUM;")
    db.close()
    return path.read_bytes()


def measure(name, inputs, answer, launch):
    print(name, flush=True)
    for language in apps.LANGS:
        launch(language)  # one untimed warm-up, checked like every subsequent launch
    samples = []
    for i in range(apps.ROUNDS):
        order = apps.ORDERS[i % len(apps.ORDERS)]
        results = {lang: launch(lang) for lang in order}
        samples.append({"round": i, "order": order, "results": results})
    case = {"samples": samples, "input_bytes": len(inputs), "output": answer.decode(),
            "input_sha256": hashlib.sha256(inputs).hexdigest()}
    for metric in ("cpu_ns", "wall_ns", "peak_rss_bytes"):
        times = {lang: [s["results"][lang][metric] for s in samples] for lang in apps.LANGS}
        case[metric] = {lang: apps.stats(values) for lang, values in times.items()}
        if metric == "cpu_ns":
            case["vs"] = {lang: apps.compare(times["vela"], times[lang], alpha=ALPHA)
                          for lang in apps.LANGS[1:]}
    return case


def expenses(work, programs):
    data = receipts()
    source = work / "receipts.json"
    source.write_bytes(data)
    expected = apps.expenses.reference(data)
    rows = apps.expenses.rows(data)
    db = work / "expenses.sqlite"
    for page in PAGES:
        template = database(db, page)

        def launch(language):
            db.write_bytes(template)
            exe = (*apps.command(programs[language]), "import", db)
            sample = apps.measure(exe, source, expected)
            apps.expenses.verify(db, rows)
            with sqlite3.connect(db) as con:
                if con.execute("PRAGMA page_size").fetchone()[0] != page:
                    raise ValueError(f"{language} changed page size")
            con.close()
            sample["database_bytes"] = db.stat().st_size
            db.unlink()
            return sample

        name = f"expenses-{page}"
        case = measure(name, data, expected, launch)
        case.update(page_bytes=page, template_sha256=hashlib.sha256(template).hexdigest())
        if source.read_bytes() != data:
            raise ValueError("expense input changed")
        yield name, case


def downloads(programs):
    with socketserver.TCPServer(("127.0.0.1", 0), net.Fixture) as server:
        server.streams, server.fragment = 1, False
        port = str(server.server_address[1])
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            for size in SIZES:
                server.payload = random.Random(SEED + size).randbytes(size)
                expected = net.answer(server.payload)
                name = f"tcp-{size}"
                yield name, measure(name, server.payload, expected,
                                    lambda lang: apps.measure(programs[lang], port, expected))
        finally:
            server.shutdown()
            thread.join(5)


def run():
    os.environ["PATH"] += os.pathsep + os.pathsep.join([
        str(Path.home() / ".cargo/bin"), str(Path.home() / "Library/Developer/Blood/bin"),
        "/opt/homebrew/opt/lld@22/bin",
    ])
    env = apps.environment()
    tcp = net.environment(apps.app_dir("netbench"))
    env["source_sha256"].update(tcp["source_sha256"])
    for f in (Path(__file__).resolve(), ROOT / "bench/versions.py"):
        env["source_sha256"][str(f.relative_to(ROOT))] = apps.sha(f)
    cases = {}
    with tempfile.TemporaryDirectory() as tmp:
        for name in ("expenses", "netbench"):
            work = Path(tmp) / name
            work.mkdir()
            if name == "expenses":
                apps.expenses.prepare(work)
            programs, builds = {}, {}
            for lang in apps.LANGS:
                if name == "expenses":
                    exe, info = apps.build(name, lang, work)
                else:
                    exe, info = net.build(lang, work, apps.app_dir(name))
                programs[lang], builds[lang] = exe, info
            group = expenses(work, programs) if name == "expenses" else downloads(programs)
            for key, case in group:
                case["builds"] = builds
                cases[key] = case
    passed = all(c["vs"][r]["verdict"] == "win" for c in cases.values() for r in apps.STRICT)
    return {"time_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "environment": env, "seed": SEED, "rounds": apps.ROUNDS,
            "per_comparison_alpha": ALPHA, "minimum_fraction": apps.MARGIN,
            "cases": cases, "strict_pass": passed}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path, required=True)
    args = parser.parse_args()
    if args.json.exists() or not args.json.parent.is_dir():
        parser.error("choose a new report file in an existing directory")
    data = run()
    apps.display(data)
    with args.json.open("x") as out:
        json.dump(data, out, indent=2)
