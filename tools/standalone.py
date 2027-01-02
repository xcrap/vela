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
    "LICENSE docs/primer.md docs/library.md docs/macos-app.md docs/nested-records.md docs/packed.md "
    "docs/derive.md docs/builder.md docs/incremental.md docs/taskgroup.md docs/modelcheck.md tools/derive.py tools/standalone/vela tools/standalone/README.md "
    "tools/library/build.sh tools/library/exports.vel tools/library/entries.vel tools/library/darwin.sh tools/darwin/bench_entry.s "
    "tools/linux/selfhost.sh tools/linux/bootstrap-link.sh tools/fix.py tools/darwin/abi.s "
    "tools/linux/native.py tools/linux/bridge.py tools/linux/bridge.s tools/linux/adapters.s "
    "examples/freestanding/main.vel examples/double_booking.vel examples/async/race.vel "
    "tools/darwin/services.s tools/darwin/utf8.s tools/darwin/native/*.s packages/vela-json/src/arm64/*.s tools/darwin/host.s tools/darwin/app.sh tools/darwin/sqlite.s "
    "tools/darwin/bootstrap.sh tools/darwin/main.vel tools/darwin/assembly.vel "
    "packages/vela/bootstrap/*.vel packages/vela/bootstrap/core/*.s packages/vela/bootstrap/core/*.sh "
    "packages/vela/bootstrap/seed packages/vela/native/*.vel "
    "packages/vela/src/hostsys_darwin.s packages/vela/src/hostsys_linux.s "
    "packages/vela/src/freestanding.s packages/vela/src/inspect/natives.txt "
    "packages/vela/src/runtime/*.vel packages/vela-json/src/*.vel "
    "examples/islands/*.vel examples/properties/*.vel examples/providers/*.vel "
    "examples/wasm/math.vel examples/hello.vel examples/closures.vel"
).split()
# Compiled only for --with-gpu on Apple Silicon. Name each file, because the
# tests and their drivers live in the same two directories.
BRIDGE = tuple("tools/darwin/gpu/" + name for name in (
    "bridge.m batch.m stream.m encode.m device.m trace.m memory.m buffers.m bridge.h buffers.h memory.h vela_gpu.h").split())
GPU = [*BRIDGE, ":(glob)packages/vela/bootstrap/gpu/*.vel"]
# Only an explicitly requested C example needs the C ABI header.
NATIVE = (
    "tools/darwin/adapter.c tools/darwin/adapter.sh packages/vela/src/runtime/text.c packages/vela/src/runtime/utf8.c "
    "packages/vela/src/vela.h examples/native/main.vel examples/native/decode.c examples/native/vela.link"
).split()
PACKAGES = {
    "packages/vela-http": ["LICENSE", "src/*.vel", "pure/*.vel"],
    "packages/vela-sqlite": ["LICENSE", "src/linux-x86_64.s"],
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
    inputs = dict(collect(ROOT, commit, MAIN + GPU + (NATIVE if with_native else [])))
    # The archive moves tools/standalone/README.md to its root.
    inputs["README.md"] = inputs["README.md"].replace(b"](../../docs/", b"](docs/")
    # Keep examples local. Point to guides outside the distribution at
    # the exact revision with which the archive was built.
    for name in ("docs/taskgroup.md", "docs/modelcheck.md"):
        for target in ("callbacks.md", "jobs.md", "async.md"):
            url = f"https://github.com/xcrap/vela/blob/{commit}/docs/{target}"
            inputs[name] = inputs[name].replace(f"]({target}".encode(), f"]({url}".encode())
    revisions = [f"{commit} vela"]
    for folder, paths in PACKAGES.items():
        pin = git(ROOT, "rev-parse", f"{commit}:{folder}").decode().strip()
        if with_native and folder == "packages/vela-ui":
            paths = paths + ["desktop", "native"]
        inputs.update(collect(ROOT / folder, pin, paths, folder + "/"))
        revisions.append(f"{pin} {folder}")
    if not with_native and any(
            Path(name).suffix in {".c", ".h", ".m", ".rs"} for name in inputs.keys() - set(BRIDGE)):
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
    parser.add_argument("--with-native", action="store_true", help="include the C adapter example, header and Apple Silicon UI adapter")
    args = parser.parse_args()
    files = bundle(args.with_native)
    with args.archive.open("xb") as stream:
        write(files, stream)
    print(f"Packaged {len(files)} files in {args.archive}")
