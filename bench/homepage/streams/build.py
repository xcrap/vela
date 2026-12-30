"""Build the JSON stream comparison in a caller-supplied scratch directory."""
import argparse
import hashlib
import os
from pathlib import Path
import shlex
import shutil
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BENCH = "510e46f8465c8fdc10e6c19ef990510a5fadd637"
DATA = "4197c425e857f0ec38e89822fdd0bd9ea21f4daf"
SIMD = "v5.4.1"
BASE = "https://raw.githubusercontent.com/"
CORPUS = BASE + "simdjson/simdjson-data/" + DATA + "/jsonexamples/"
API = BASE + "simdjson/simdjson/" + SIMD + "/singleheader/"
DRIVER = BASE + "anomalyco/blood-benchmarks/" + BENCH + "/benches/json/"
PINS = {
    "canada.json": (CORPUS + "canada.json", "f83b3b354030d5dd58740c68ac4fecef64cb730a0d12a90362a7f23077f50d78"),
    "gsoc-2018.json": (CORPUS + "gsoc-2018.json", "72f1ef4898d88049da856c2ab8f4ec3e2c968ce209b2bbfd16cef842eb2e185f"),
    "citm_catalog.json": (CORPUS + "citm_catalog.json", "a73e7a883f6ea8de113dff59702975e60119b4b58d451d518a929f31c92e2059"),
    "simdjson.h": (API + "simdjson.h", "c2bd73e053456b3095dfa583c599ae223c17a5c980932ba3ab9b2ff8ddf48560"),
    "simdjson.cpp": (API + "simdjson.cpp", "f22871a7a0205bceb721620015e616bfad571f110f1b35e4bc1c65d459c55302"),
    "simdjson_bench.cpp": (DRIVER + "cpp/simdjson_bench.cpp", "7b4f7f4251984712910ff7976d49dd1d5030d4f520a43d178d773fdf723cf8ea"),
    "main.blood": (DRIVER + "blood/main.blood", "7b8ca97762e05a3490a0d8c83e2b45dee85359a32476c91257abd67df3475411"),
}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def dependencies(out, fetch=False):
    for name, (url, wanted) in PINS.items():
        path = out / name
        if not path.exists() and fetch:
            data = subprocess.check_output(["curl", "-q", "--proto", "=https", "--proto-redir",
                                            "=https", "--retry", "2", "-fsSL", url])
            if hashlib.sha256(data).hexdigest() != wanted:
                raise ValueError(f"{name} download hash mismatch")
            with path.open("xb") as f:
                f.write(data)
        if not path.is_file() or digest(path) != wanted:
            raise ValueError(f"missing or incorrect {name}, fetch into a fresh directory")


def blood_source(src):
    # Extract the exact Pull driver. Its other modes import optional
    # typed schemas and DOM APIs from an older Blood release.
    def span(a, b):
        return src[src.index(a):src.index(b, src.index(a))]

    return (span("namespace bench_json;", "@inline(always)\npriv fn walk_doc") +
            span("@inline(always)\npriv fn walk_pull_kind", "priv fn sum_strmap") +
            span("priv fn run(mode:", '    if mode == "dom"') +
            span('    if mode == "pull"', '    if mode == "typed-canada"') +
            src[src.index('    fail std.json.Bad { at: 0u64, field: .None, expected: "valid mode"'):])


def run(cmd, cwd, **env):
    subprocess.run(cmd, check=True, cwd=cwd, env={**os.environ, **env})


def build_others(out, fetch):
    dependencies(out, fetch)
    cpp = shlex.split(os.environ.get("CXX", "clang++"))
    run([*cpp, "-O3", "-march=x86-64-v3", "-mpclmul", "-flto=thin", "-std=c++17",
         "-DSIMDJSON_EXCEPTIONS=0", "-I.", "simdjson_bench.cpp", "simdjson.cpp",
         "-o", "simdjson-bench"], out)
    run(["./simdjson-bench", "info"], out)
    rust = out / "rust"
    rust.mkdir(exist_ok=True)
    for name in ("Cargo.toml", "Cargo.lock", "stream.rs"):
        shutil.copyfile(HERE / name, rust / name)
    run(["cargo", "build", "--release", "--locked", *([] if fetch else ["--offline"])],
        rust, RUSTFLAGS="-C target-cpu=x86-64-v3", CARGO_TARGET_DIR=str(rust / "target"))
    shutil.copy(rust / "target/release/stream-json", out / "rust-json")
    home = out / "blood/home"
    src = out / "blood/src"
    home.mkdir(parents=True, exist_ok=True)
    src.mkdir(parents=True, exist_ok=True)
    run(["git", "init", "--quiet"], src)
    (src / "main.blood").write_text(blood_source((out / "main.blood").read_text()))
    (src / "package.blood").write_text('Package { name: "bench_json", src: ".", entry: "bench_json.main" }\n')
    run(["blood", "build", "bench_json.main", "--release", "--lto", "thin", "-o", out / "blood-json"],
        src, HOME=str(home), BLOOD_DB=str(home / "store"), XDG_CACHE_HOME=str(home / "cache"),
        BLOOD_CPU="x86-64-v3", BLOOD_JOBS="3")


def build_vela(out):
    # Share the compiler's exact arbitrary-precision decimal fallback.
    shutil.copyfile(HERE / "stream.vel", out / "stream.vel")
    shutil.copyfile(ROOT / "packages/vela/bootstrap/core/decimal.vel", out / "decimal.vel")
    run(["./vela", "check", out / "stream.vel", "--json"], ROOT, VELA_DRIVER="self-hosted")
    run(["./vela", "build", out / "stream.vel", "-o", out / "vela-json"], ROOT, VELA_DRIVER="self-hosted")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--fetch", action="store_true", help="download missing pinned files and Cargo dependencies")
    parser.add_argument("--vela-only", action="store_true")
    args = parser.parse_args()
    directory = args.out.resolve()
    directory.mkdir(parents=True, exist_ok=True)
    if not args.vela_only:
        build_others(directory, args.fetch)
    build_vela(directory)
