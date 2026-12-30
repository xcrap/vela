#!/usr/bin/env python3
"""Package the committed Vela toolchain with both self-hosted compiler profiles."""
import argparse
import gzip
import io
from pathlib import Path, PurePosixPath
import subprocess
import tarfile


ROOT = Path(__file__).resolve().parents[1]
# Use explicit paths. A developer checkout can also hold private inputs,
# benchmark runs, local build caches and uncommitted package changes.
MAIN = (
    "LICENSE docs/primer.md docs/derive.md docs/builder.md docs/incremental.md tools/derive.py tools/standalone/vela tools/standalone/README.md "
    "tools/linux/selfhost.sh tools/linux/bootstrap-link.sh tools/fix.py tools/darwin/abi.s "
    "tools/darwin/services.s tools/darwin/bootstrap.py tools/darwin/assembly.py "
    "packages/vela/bootstrap/*.vel packages/vela/bootstrap/core/*.s packages/vela/bootstrap/core/*.sh "
    "packages/vela/bootstrap/seed packages/vela/native/*.vel "
    "packages/vela/src/hostsys_darwin.s packages/vela/src/hostsys_linux.s "
    "packages/vela/src/freestanding.s packages/vela/src/inspect/natives.txt "
    "packages/vela/src/runtime/*.vel packages/vela-json/src/*.vel "
    "examples/islands/*.vel examples/wasm/math.vel examples/hello.vel examples/closures.vel"
).split()
# Explicit host adapters are useful to existing users but are not part of
# either compiler. Keep them out of the default source distribution.
NATIVE = (
    "tools/linux/native.py tools/linux/bridge.py tools/linux/bridge.s tools/linux/adapters.c "
    "packages/vela/src/vela.h examples/native/main.vel examples/native/decode.c examples/native/vela.link"
).split()
NATIVE.extend("packages/vela/src/runtime/" + name for name in
              "text.c x86_values.c utf8.c x86_utf8.c utf8_pack.c simd.h encoding.c".split())
PACKAGES = {
    "packages/vela-http": ["LICENSE", "src/*.vel", "pure/*.vel"],
    "packages/vela-sqlite": ["LICENSE", "src/sqlite.c", "src/rows.h", "src/output.h", "src/ahead.h"],
    "packages/vela-ui": ["LICENSE", "src/ui.vel"],
}


def git(repo, *args):
    return subprocess.check_output(["git", "-C", repo, *args])


def collect(repo, commit, paths, prefix=""):
    data = git(repo, "archive", "--format=tar", commit, "--", *paths)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as source:
        for member in source:
            if member.isdir():
                continue
            path = PurePosixPath(member.name)
            if (not member.isfile() or path.is_absolute() or ".." in path.parts
                    or path.suffix == ".rs" or path.name.startswith("Cargo.")):
                raise ValueError(f"unexpected standalone input {path}")
            name = prefix + member.name
            yield name.removeprefix("tools/standalone/"), source.extractfile(member).read()


def bundle(with_native=False):
    commit = git(ROOT, "rev-parse", "HEAD").decode().strip()
    inputs = dict(collect(ROOT, commit, MAIN + (NATIVE if with_native else [])))
    # The archive moves tools/standalone/README.md to its root.
    inputs["README.md"] = inputs["README.md"].replace(b"](../../docs/", b"](docs/")
    revisions = [f"{commit} vela"]
    for folder, paths in PACKAGES.items():
        if not with_native and folder == "packages/vela-sqlite":
            continue
        pin = git(ROOT, "rev-parse", f"{commit}:{folder}").decode().strip()
        inputs.update(collect(ROOT / folder, pin, paths, folder + "/"))
        revisions.append(f"{pin} {folder}")
    if not with_native and any(Path(name).suffix in {".c", ".h", ".rs"} for name in inputs):
        raise ValueError("unexpected foreign source in the standalone compiler")
    inputs["REVISION"] = ("\n".join(revisions) + "\n").encode()
    return inputs


def write(files, output):
    # No timestamps, local ownership or working-tree permission bits.
    with gzip.GzipFile(filename="", fileobj=output, mode="wb", mtime=0) as compressed:
        with tarfile.open(fileobj=compressed, mode="w") as archive:
            for name, content in sorted(files.items()):
                entry = tarfile.TarInfo("vela/" + name)
                entry.mode = 0o755 if name == "vela" else 0o644
                entry.size = len(content)
                archive.addfile(entry, io.BytesIO(content))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="new .tar.gz output path")
    parser.add_argument("--with-native", action="store_true", help="include optional Linux C adapters")
    args = parser.parse_args()
    files = bundle(args.with_native)
    with args.archive.open("xb") as stream:
        write(files, stream)
    print(f"Packaged {len(files)} files in {args.archive}")
