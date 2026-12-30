#!/usr/bin/env python3
"""Stage and build the Linux x86-64 homepage codecs and decimal parsers."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BUILD = ROOT / ".build/homepage-media"
CACHE = ROOT / ".build/homepage-media-inputs"
DECIMAL = ROOT / "packages/vela/bootstrap/core/decimal.vel"
PINS = json.loads((HERE / "sources.json").read_text())
SILESIA = "dickens mozilla mr nci ooffice osdb reymont samba sao webster x-ray xml".split()
JPEG, WEBP = "photo_4k_420_q85.jpg", "ui_4k_vp8l.webp"
INPUTS = ["canada.txt", "corpus/floats_hard.txt", f"corpus/{JPEG}", f"corpus/{WEBP}",
          *(f"silesia/{file}" for file in SILESIA)]
WORKERS = "vcodec vfloats zdriver imgbench float_bench rust zlib images fast_float".split()


def sha(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def sources():
    files = [HERE / name for name in ("codec.vel", "codec.c", "files.c", "floats.vel", "worker.rs",
                                      "codec.link", "floats.link", "prepare.py", "sources.json")]
    return {str(p.relative_to(ROOT)): sha(p) for p in [*files, DECIMAL]}


def verify(work):
    manifest = json.loads((work / "build.json").read_text())
    for name in [*INPUTS, *(f"bin/{w}" for w in WORKERS)]:
        if manifest["sha256"][name] != sha(work / name):
            raise ValueError(f"modified build artifact {name}")
    if manifest["sources"] != sources():
        raise ValueError("driver sources changed, prepare a new build")
    return manifest


def materialize(cache, fetch):
    cache.mkdir(parents=True, exist_ok=True)
    for name, spec in PINS.items():
        dest = cache / name
        if not dest.exists() and fetch:
            with tempfile.NamedTemporaryFile(dir=cache) as tmp:
                subprocess.run(["curl", "-qfsSL", "--proto", "=https", "--proto-redir", "=https",
                                "--retry", "2", spec["url"], "-o", tmp.name], check=True)
                if sha(tmp.name) != spec["sha256"]:
                    raise ValueError(f"download checksum mismatch for {name}")
                shutil.copyfile(tmp.name, dest)
        if not dest.exists():
            raise ValueError(f"missing {name}, use --fetch or supply the pinned file in --cache")
        if sha(dest) != spec["sha256"]:
            raise ValueError(f"cached checksum mismatch for {name}")


def prepare(work, cache):
    def run(*cmd, cwd=work, **kwargs):
        subprocess.run(cmd, check=True, cwd=cwd, **kwargs)

    def version(*cmd):
        return subprocess.check_output(cmd, text=True, cwd=ROOT).splitlines()[0]

    source_hashes = sources()
    versions = {name: version(name, "--version") for name in ("cc", "c++", "rustc", "blood")}
    versions["vela"] = version(ROOT / "vela", "--version")
    if not versions["blood"].startswith("blood 0.0.24 "):
        raise ValueError("expected Blood 0.0.24")
    work.mkdir(parents=True)
    for directory in ("bin", "home", "code", "driver", "headers", "silesia", "corpus", "sdk", "fast", "benches"):
        (work / directory).mkdir()
    for package in PINS:
        if package.endswith(".deb"):
            run("dpkg-deb", "-x", cache / package, "headers")
    for archive, folder, patterns in [("blood", "sdk", ["*/pkg/image", "*/compiler"]),
                                      ("fast", "fast", []), ("bench", "benches", [])]:
        run("tar", "-xzf", cache / (archive + ".tar.gz"), "-C", folder,
            "--strip-components=1", "--wildcards", *patterns)

    with zipfile.ZipFile(cache / "silesia.zip") as corpus:
        if sorted(corpus.namelist()) != SILESIA:
            raise ValueError("expected the twelve original Silesia members")
        corpus.extractall(work / "silesia")
    shutil.copyfile(cache / "canada.txt", work / "canada.txt")
    benches = work / "benches/benches"
    run("python3", "-B", benches / "float-url/data/gen.py", "--hard", "corpus")

    static = Path("headers/usr/lib/x86_64-linux-gnu")
    libs = [static / f"lib{k}.a" for k in ("jpeg", "webp", "sharpyuv")]
    flags = ["-O3", "-march=native", "-Iheaders/usr/include", "-Iheaders/usr/include/x86_64-linux-gnu"]
    run("cc", *flags, benches / "image/c/main.c", static / "libpng16.a", *libs,
        "-lm", "-lz", "-pthread", "-o", "bin/images")
    run("cc", *flags, benches / "zlib/c/main.c", static / "libdeflate.a", "-o", "bin/zlib")
    run("c++", "-O3", "-march=native", "-std=c++20", "-DUSE_FAST_FLOAT", "-Ifast/include",
        benches / "float-url/float/cpp/main.cpp", "-o", "bin/fast_float")
    run("bin/images", "gen", "corpus")

    for name in ("codec.c", "files.c", "codec.vel", "floats.vel", "codec.link", "floats.link", "worker.rs"):
        shutil.copyfile(HERE / name, work / "driver" / name)
    shutil.copyfile(DECIMAL, work / "driver/decimal.vel")
    for name in ("floats", "codec"):
        source = work / f"driver/{name}.vel"
        run(ROOT / "vela", "check", source, "--json", cwd=ROOT)
        run(ROOT / "vela", "build", source, "--native", source.with_suffix(".link"),
            "-o", work / f"bin/v{name}", cwd=ROOT)
    run("cc", *flags, "-std=c11", "-c", "driver/codec.c", "-o", "driver/codec.o")
    run("rustc", "--edition", "2021", "-O", "-C", "target-cpu=native", "-C", "link-arg=driver/codec.o",
        "-L", static, "-l", "static=deflate", "-l", "static=jpeg", "-l", "static=webp",
        "-l", "static=sharpyuv", "driver/worker.rs", "-o", "bin/rust")

    # An isolated Git boundary keeps the Blood store outside its workspace.
    code = work / "code"
    run("git", "init", "--quiet", cwd=code)
    shutil.copytree(work / "sdk/pkg/image", code / "image")
    for name, src in [("img", "image"), ("zlib", "zlib"), ("float", "float-url/float")]:
        shutil.copytree(benches / src / "blood", code / name)
    (code / "workspace.blood").write_text('Workspace { members: ["image", "zlib", "img", "float"] }\n')
    env = dict(os.environ, HOME=str(work / "home"), BLOOD_DB=str(work / "home/db"),
               XDG_CACHE_HOME=str(work / "home/cache"), BLOOD_CPU="native")
    for name in ("zdriver", "imgbench", "float_bench"):
        run("blood", "build", name + ".main", "--release", "--opt", "3", "-o",
            work / "bin" / name, cwd=code, env=env)

    files = [*INPUTS, *(f"bin/{w}" for w in WORKERS)]
    manifest = dict(versions=versions, sources=source_hashes, inputs=PINS,
                    compiler={k: sha(ROOT / ".build/x86_64" / k)
                              for k in ("vela-core", "vela-core-link", "vela-optimize", "vela-bundle")},
                    sha256={k: sha(work / k) for k in files})
    (work / "build.json").write_text(json.dumps(manifest, indent=2) + "\n")
    verify(work)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true", help="download missing pinned inputs over HTTPS")
    parser.add_argument("--cache", type=Path, default=CACHE)
    parser.add_argument("--work", type=Path, default=BUILD, help="new directory for generated files")
    args = parser.parse_args()
    if (platform.system(), platform.machine()) != ("Linux", "x86_64"):
        parser.error("these pinned static archives require Linux x86-64")
    if args.work.exists():
        parser.error("--work must be a new directory")
    os.environ["VELA_DRIVER"] = "self-hosted"
    materialize(args.cache.resolve(), args.fetch)
    prepare(args.work.resolve(), args.cache.resolve())
