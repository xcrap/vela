"""Build the JSON stream comparison in a caller-supplied scratch directory."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import subprocess
import sys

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
APPLE = (sys.platform, platform.machine()) == ("darwin", "arm64")


def blood_cpu():
    """Name this chip for Blood, whose search prefers that to "native".

    Blood 0.0.24 knows the M1 to M4. A program for a newer chip may not run on
    an older one, so the name has to be the one of this Mac.
    """
    brand = subprocess.check_output(["sysctl", "-n", "machdep.cpu.brand_string"], text=True) if APPLE else ""
    found = re.match(r"Apple M([1-4])\b", brand)
    return f"apple-m{found[1]}" if found else "native"


# Flags for every rival. Each host gets the fastest setting we found for it,
# see variants.py and the README for the alternatives that were measured.
LINUX = {
    "cxx": ["-O3", "-march=x86-64-v3", "-mpclmul", "-flto=thin", "-std=c++17", "-DSIMDJSON_EXCEPTIONS=0"],
    "rustflags": "-C target-cpu=x86-64-v3",
    "cargo": [],
    "blood": ["--release", "--lto", "thin"],
    "blood_cpu": "x86-64-v3",
}
DARWIN = {
    "compiler": "/opt/homebrew/opt/llvm@22/bin/clang++",
    "cxx": ["-O3", "-mcpu=native", "-flto", "-fuse-ld=lld", "-std=c++17", "-DSIMDJSON_EXCEPTIONS=0"],
    "rustflags": "-C target-cpu=native",
    "cargo": ["--config", 'profile.release.lto="fat"'],
    "blood": ["--release", "--opt", "3", "--lto", "full"],
    "blood_cpu": blood_cpu(),
}
FLAGS = DARWIN if APPLE else LINUX
# Places where the macOS installers leave tools that are not on every PATH.
TOOLS = [Path.home() / "Library/Developer/Blood/bin", Path("/opt/homebrew/opt/lld/bin"),
         Path("/opt/homebrew/opt/lld@22/bin")] if APPLE else []


def search_path(environ=os.environ):
    """Keep the caller's PATH first and append the usual macOS tool folders."""
    return os.pathsep.join([environ.get("PATH", os.defpath), *(str(p) for p in TOOLS if p.is_dir())])


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fetch_pins(out, pins, fetch=False):
    for name, (url, wanted) in pins.items():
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


def dependencies(out, fetch=False):
    fetch_pins(out, PINS, fetch)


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
    env = {**os.environ, **env}
    if APPLE:
        env["PATH"] = search_path(env)
        # Resolve here because Popen searches the PATH of this process.
        cmd = [shutil.which(str(cmd[0]), path=env["PATH"]) or cmd[0], *cmd[1:]]
    subprocess.run(cmd, check=True, cwd=cwd, env=env)


def compiler(flags=FLAGS):
    """Return the C++ compiler as a list. CXX takes the place of the usual one."""
    return shlex.split(os.environ.get("CXX") or flags.get("compiler", "clang++"))


def build_simdjson(out, flags=FLAGS, source="simdjson_bench.cpp", name="simdjson-bench"):
    cpp = compiler(flags)
    run([*cpp, *flags["cxx"], "-I.", source, "simdjson.cpp", "-o", name], out)
    run(["./" + name, "info"], out)


def build_rust(out, fetch=False, flags=FLAGS, source=HERE / "stream.rs", name="rust-json"):
    rust = out / "rust"
    rust.mkdir(exist_ok=True)
    for file in ("Cargo.toml", "Cargo.lock"):
        shutil.copyfile(HERE / file, rust / file)
    shutil.copyfile(source, rust / "stream.rs")
    run(["cargo", "build", "--release", "--locked", *([] if fetch else ["--offline"]), *flags["cargo"]],
        rust, RUSTFLAGS=flags["rustflags"], CARGO_TARGET_DIR=str(rust / "target"))
    shutil.copy(rust / "target/release/stream-json", out / name)


def build_blood(out, flags=FLAGS, text=None, name="blood-json", native=None):
    """Build the Pull driver, or a changed copy that may call one C file."""
    home = out / "blood/home"
    src = out / "blood/src"
    home.mkdir(parents=True, exist_ok=True)
    src.mkdir(parents=True, exist_ok=True)
    run(["git", "init", "--quiet"], src)
    (src / "main.blood").write_text(text or blood_source((out / "main.blood").read_text()))
    extra = ""
    if native:
        shutil.copyfile(native, src / native.name)
        extra = f', ffi: Ffi {{ symbols: ["control_fold"], common: Link {{ c_sources: ["{native.name}"] }} }}'
    (src / "package.blood").write_text(f'Package {{ name: "bench_json", src: ".", entry: "bench_json.main"{extra} }}\n')
    run(["blood", "build", "bench_json.main", *flags["blood"], "-o", out / name],
        src, HOME=str(home), BLOOD_DB=str(home / "store"), XDG_CACHE_HOME=str(home / "cache"),
        BLOOD_CPU=flags["blood_cpu"], BLOOD_JOBS="3")


def build_others(out, fetch):
    dependencies(out, fetch)
    build_simdjson(out)
    build_rust(out, fetch)
    build_blood(out)


def vela_program():
    """Apple Silicon uses the column reader once the package provides it."""
    return "columns.vel" if APPLE and (HERE / "columns.vel").is_file() else "stream.vel"


def build_vela(out, program=None, name="vela-json"):
    program = program or HERE / vela_program()
    shutil.copyfile(program, out / program.name)
    run(["./vela", "check", out / program.name, "--json"], ROOT, VELA_DRIVER="self-hosted")
    run(["./vela", "build", out / program.name, "-o", out / name], ROOT, VELA_DRIVER="self-hosted")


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
    if vela_program() != "stream.vel":
        # Keep testing the program that the other platforms use.
        build_vela(directory, HERE / "stream.vel", "vela-stream")
