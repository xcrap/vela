"""Compare complete error reports and exact fixes between the seed and Vela hosts."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
import diagnostics
import fixes


def run(driver, folder, name):
    reports = []
    for command in (["check", name, "--json"], ["check", name], ["fix", name]):
        done = subprocess.run([driver, *command], cwd=folder, capture_output=True, text=True, timeout=60)
        if done.returncode not in (0, 1):
            raise ValueError(f"{command} exited with {done.returncode} for {name}: {done.stderr}")
        reports.append((done.returncode, done.stdout, done.stderr))
    return reports


def sources():
    yield from (source for source, _ in diagnostics.PROGRAMS.values())
    yield from diagnostics.broken(120, seed=70)
    yield from (before for before, _ in fixes.KINDS.values())


def check(folder, seed, rebuilt):
    folder = folder / "recovery"
    folder.mkdir()
    programs = list(sources())
    seed, rebuilt = Path(seed).resolve(), Path(rebuilt).resolve()

    def compare(item):
        number, source = item
        name = f"case{number}.vel"
        (folder / name).write_text(source)
        expected, actual = run(seed, folder, name), run(rebuilt, folder, name)
        if expected != actual:
            raise ValueError(f"error reports differ for {source!r}: {expected!r} != {actual!r}")
        return expected[0][0]

    with ThreadPoolExecutor(4) as pool:
        rejected = sum(pool.map(compare, enumerate(programs)))
    print(f"Error reports and fixes matched on {len(programs)} programs, {rejected} rejected")
