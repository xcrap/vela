"""Reproducible, offline builds of all three native BVR workers."""
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys

if __package__:
    from . import blake3_build
    from .zstd_build import prepare as prepare_zstd
else:
    import blake3_build
    from zstd_build import prepare as prepare_zstd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "bench"))
from native_host import (CPU, LINUX_X86, LINK, RUNTIME_FLAGS, cpu_name, reference_env,
                         runtime_object, standalone, standalone_object, compiler_info)
sys.path.pop(0)

MANIFEST = HERE / "rust/Cargo.toml"
BLOOD = ["--release", "--opt", "3"]
CARGO = ["--release", "--locked", "--offline"]
REV = "41b020de0f8213cccfbd1d538d937ca0eb4b9c1a"
PINS = {
    "sums.tsv": "01e4ce8f38fb925f04dcae5d20b6a2db786863f494bd5fff31e99e80f84a18af",
    "blood/suite.blood": "2bfc7f956efd2b6505a6baeec70058ad131bd41e2318a3d6cd2f5a1533ac96fa",
    "blood/suite_ext.blood": "7c00246d54de77853e30f1a5feebf1058a9e485449aa2e2e30dd274795cfbca7",
    "fixtures/zstd_frame.bin": "77e73cfeb68a293e758cea4513758abefb665d9aae6dbfbed77bbd8f51ea04e0",
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(*cmd):
    return subprocess.check_output(cmd, cwd=ROOT, text=True).strip()


def setup():
    os.environ["PATH"] += os.pathsep + os.pathsep.join([
        str(Path.home() / ".cargo/bin"), str(Path.home() / "Library/Developer/Blood/bin"),
        "/opt/homebrew/opt/lld@22/bin",
    ])
    os.environ.update(BVR_ZSTD_FRAME=str(HERE / "fixtures/zstd_frame.bin"),
                      BVR_SUMS=str(HERE / "sums.tsv"), BLOOD_CPU="native",
                      RUSTFLAGS="-C target-cpu=native")
    os.environ.pop("BVR_CHECK", None)
    for name, digest in PINS.items():
        if sha(HERE / name) != digest:
            raise ValueError(f"modified upstream file {name}")
    lines = (HERE / "sums.tsv").read_text().splitlines()
    rows = [line.split("\t") for line in lines if not line.startswith("#")]
    if len(rows) != 41 or len(dict(rows)) != 41:
        raise ValueError("expected exactly 41 distinct workloads")
    return dict(rows)


def decimal_backend():
    # fmt 12 supplies the header-only Dragonbox conversion. Older installations
    # retain the standard C++20 formatter and are identified in the snapshot.
    fmt = Path("/opt/homebrew/opt/fmt")
    header = fmt / "include/fmt/base.h"
    if header.is_file() and any(line.startswith("#define FMT_VERSION 12")
                                for line in header.read_text().splitlines()):
        return ["-DVELA_USE_FMT", "-I", fmt / "include"], "fmt " + fmt.resolve().name
    return [], "std::to_chars"


def blake3_sources(b3):
    lib = [b3 / f"blake3{suffix}.c" for suffix in ("", "_dispatch", "_portable")]
    if LINUX_X86:
        lib.extend(b3 / f"blake3_{isa}_x86-64_unix.S" for isa in ("sse2", "sse41", "avx2", "avx512"))
    else:
        lib.append(b3 / "blake3_neon.c")
    return lib


def build_vela(folder):
    # Build both native providers from locked offline sources in private folders.
    metadata = json.loads(read("cargo", "metadata", "--locked", "--offline", "--format-version", "1",
                               "--manifest-path", MANIFEST))
    crate = next(p for p in metadata["packages"] if p["name"] == "blake3")
    b3, b3label = blake3_build.prepare(crate, folder)
    includes = ["-I", ROOT / "packages/vela/src", "-I", b3]
    assembly = folder / "program.s"
    if standalone():
        inputs = standalone_object(HERE / "vela/main.vel", folder / "program.o")
    else:
        subprocess.run([ROOT / "vela", "asm", HERE / "vela/main.vel", "-o", assembly],
                       check=True, env=reference_env())
        inputs = [assembly]
    lib = blake3_sources(b3)
    native = HERE / "native"
    objects = []
    system = Path("/usr" if LINUX_X86 else "/opt/homebrew/opt/zstd")
    zinclude, link, zlabel = prepare_zstd(metadata, folder, system, CPU)
    if LINUX_X86:
        cc, cxx = "cc", "c++"
        if not standalone():
            objects.append(runtime_object(folder))
        if "-lzstd" in link:
            zlabel = "system libzstd " + read("pkg-config", "--modversion", "libzstd")
            link = ["-lzstd"]
        else:
            includes.extend(["-I", zinclude])
        link.extend(["-lcrypto", *LINK])
        info = {**compiler_info(), "runtime_flags": [] if standalone() else RUNTIME_FLAGS, "cc_flags": CPU,
                "cc": read(cc, "--version").splitlines()[0],
                "cxx": read(cxx, "--version").splitlines()[0],
                "sha256_provider": "OpenSSL " + read("pkg-config", "--modversion", "libcrypto")}
    else:
        cc, cxx = "clang", "clang++"
        includes.extend(["-I", zinclude])
        info = {"clang_flags": CPU}
    for path in [*sorted(native.glob("*.c")), *lib]:
        obj = folder / (path.stem + ".o")
        subprocess.run([cc, *CPU, *includes, "-c", path, "-o", obj], check=True)
        objects.append(obj)
    decimal_flags, formatter = decimal_backend()
    subprocess.run([cxx, *CPU, "-std=c++20", *decimal_flags, *includes, *sorted(native.glob("*.cpp")),
                    *inputs, *objects, *link, "-o", folder / "vx"], check=True)
    return {"assembly_sha256": sha(assembly), "formatter": formatter, "blake3_c": crate["version"],
            "blake3_provider": b3label,
            "zstd": zlabel, **info}


def build(folder):
    sources = {str(f.relative_to(HERE)): sha(f) for f in sorted(HERE.rglob("*"))
               if f.is_file() and f.suffix in (".rs", ".toml", ".lock", ".vel", ".cpp", ".hpp", ".h",
                                               ".c", ".blood", ".py", ".tsv", ".bin")}
    env = build_vela(folder)
    shutil.copytree(HERE / "blood", folder / "blood")
    subprocess.run(["blood", "build", "bench.bvr.suite.main", *BLOOD, "-o", folder / "bvr"],
                   cwd=folder / "blood", check=True)
    target = ROOT / ".build/bvr-rust"
    subprocess.run(["cargo", "build", *CARGO, "--manifest-path", MANIFEST, "--target-dir", target],
                   check=True)
    shutil.copy2(target / "release/bvr-rust", folder / "rs")
    if LINUX_X86:
        sources["../../native_host.py"] = sha(ROOT / "bench/native_host.py")
        env.update(os=platform.platform(), architecture=platform.machine(),
                   binary_sha256={k: sha(folder / k) for k in ("vx", "rs", "bvr")})
    else:
        env["macos"] = read("sw_vers", "-productVersion")
    env.update(source_sha256=sources, vela=read(ROOT / "vela", "--version"),
               rust=read("rustc", "--version"), rustflags=os.environ["RUSTFLAGS"], cargo_flags=CARGO,
               blood=read("blood", "--version"), blood_flags=BLOOD, blood_cpu=os.environ["BLOOD_CPU"],
               clang=read("clang", "--version").splitlines()[0], hardware=cpu_name())
    return env
