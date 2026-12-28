"""Cross-build a self-contained smoke test directory for an ARM64 Debian host."""
from argparse import ArgumentParser
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
APP = ROOT / "packages/vela-web/example"
sys.path.insert(0, str(APP.parent))
from migrations import migrate


def prepare(out, sysroot):
    out.mkdir(parents=True, exist_ok=False)
    options = ["--target", "aarch64-linux-gnu"]
    with_libs = [*options, "--sysroot", sysroot]

    def build(name, source, *extra):
        subprocess.run([ROOT / "vela", "build", ROOT / source,
                        *extra, "-o", out / name], check=True)

    for name, source in [
        ("islands", "examples/islands/main.vel"),
        ("workers", "examples/net/workers.vel"),
        ("echo", "examples/net/main.vel"),
        ("handlers", "examples/handlers.vel"),
        ("rows", "examples/rows.vel"),
    ]:
        build(name, source, *options)
    if (ROOT / "examples/async/main.vel").exists():
        build("async", "examples/async/main.vel", *options)
        build("jobs", "examples/async/jobs.vel", *options)
    build("adapter", "examples/native/main.vel", *options, "--native",
          ROOT / "examples/native/vela.link")
    build("probe", HERE / "probe.vel", *with_libs)
    build("notes", APP / "main.vel", *with_libs)
    subprocess.run([ROOT / "vela", "web", "build", APP, *with_libs, "-o", out / "worker"],
                   check=True)
    migrate(APP, out / "fixture.sqlite3")
    shutil.copyfile(HERE / "check.sh", out / "check.sh")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--sysroot", type=Path, required=True)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    prepare(args.out, args.sysroot)
