"""Build the JSON transform comparison in a caller-supplied scratch directory."""
import argparse
import importlib.util
from pathlib import Path
import shutil

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
spec = importlib.util.spec_from_file_location("stream_build", HERE.parent / "streams/build.py")
streams = importlib.util.module_from_spec(spec)
spec.loader.exec_module(streams)

# Start from the stream flags. Arrays of strings have a faster writer in
# C++20, and full LTO is the faster Blood setting.
FLAGS = {**streams.FLAGS,
         "cxx": [f if not f.startswith("-std=") else "-std=c++20" for f in streams.FLAGS["cxx"]],
         "blood": ["--release", "--opt", "3", "--lto", "full"]}


def build_rust(out):
    rust = out / "rust"
    rust.mkdir(exist_ok=True)
    for name in ("Cargo.toml", "Cargo.lock", "transform.rs"):
        shutil.copyfile(HERE / name, rust / name)
    streams.run(["cargo", "build", "--release", "--locked", "--offline"], rust,
                RUSTFLAGS=FLAGS["rustflags"], CARGO_TARGET_DIR=str(rust / "target"))
    shutil.copy(rust / "target/release/transform", out / "rust-transform")


def build_vela(out, root=ROOT, name="vela-transform"):
    shutil.copyfile(HERE / "transform.vel", out / "transform.vel")
    streams.run(["./vela", "build", out / "transform.vel", "-o", out / name], root, VELA_DRIVER="self-hosted")


def utf8_each(text):
    """Let transform.vel check the UTF-8 of the whole document in every round.

    readFile checks it once, and the timing leaves that part out. scan.utf8 reads
    a borrowed view, so no round copies the document.
    """
    for old, new in (("import json\n", "import json\nimport scan\n"),
                     ("    doc = readFile(arg(2))?\n", "    doc = readFile(arg(2))?\n    source = scan.asBytes(doc)?\n"),
                     ("        clear(mut out)\n", "        clear(mut out)\n"
                      '        if !scan.utf8(source, 0, source.len) { fail("invalid UTF-8") }\n')):
        if text.count(old) != 1:
            raise ValueError(f"expected one {old!r}")
        text = text.replace(old, new)
    return text


def build_control(out):
    """Build the Vela program with this check, for `run.py --also`."""
    source = out / "transform-utf8.vel"
    source.write_text(utf8_each((HERE / "transform.vel").read_text()))
    streams.run(["./vela", "check", source, "--json"], ROOT, VELA_DRIVER="self-hosted")
    streams.run(["./vela", "build", source, "-o", out / "vela-transform-utf8"], ROOT, VELA_DRIVER="self-hosted")


def build_others(out, pinned):
    """Use simdjson.h and simdjson.cpp from a directory made by streams/build.py."""
    for name in ("simdjson.h", "simdjson.cpp", "citm_catalog.json"):
        if streams.digest(pinned / name) != streams.PINS[name][1]:
            raise ValueError(f"incorrect {name}")
        if not (out / name).exists():
            shutil.copyfile(pinned / name, out / name)
    shutil.copyfile(HERE / "transform.cpp", out / "transform.cpp")
    streams.run([*streams.compiler(), *FLAGS["cxx"], "-I.", "transform.cpp", "simdjson.cpp", "-o", "simdjson-transform"], out)
    build_rust(out)
    streams.build_blood(out, FLAGS, (HERE / "transform.blood").read_text(), "blood-transform")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("pinned", type=Path, help="a finished streams/build.py directory")
    parser.add_argument("--vela-only", action="store_true")
    parser.add_argument("--control", action="store_true", help="build only vela-transform-utf8, which checks UTF-8 in every round")
    args = parser.parse_args()
    directory = args.out.resolve()
    directory.mkdir(parents=True, exist_ok=True)
    if args.control:
        build_control(directory)
        raise SystemExit
    if not args.vela_only:
        build_others(directory, args.pinned.resolve())
    build_vela(directory)
