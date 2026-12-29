"""Build the Rust host once and retain only the native inputs needed by cc."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
ARTIFACTS = ("entry.o", "libvela_host.a")


def build(folder):
    # The rlib is only needed to compile the normal Rust startup shim. The
    # archive also contains the Rust standard library, so subsequent links
    # need only a platform linker driver and the regenerated Vela objects.
    cache = folder / "host"
    cache.mkdir()
    subprocess.run(["rustc", "--edition=2021", "-O", "--cfg", "vela_bootstrap",
                    "--crate-type=staticlib,rlib", "--crate-name=vela_host",
                    HERE.parent / "src/main.rs", "--emit=link,dep-info",
                    "--out-dir", cache], check=True)
    subprocess.run(["rustc", "--edition=2021", "-O", HERE / "entry.rs",
                    "--extern", f"vela_host={cache / 'libvela_host.rlib'}",
                    "--emit=obj", "-o", cache / "entry.o"], check=True)
    return cache


def link(cache, objects, dest):
    dest.parent.mkdir(exist_ok=True)
    command = ["cc", cache / "entry.o", *objects, cache / "libvela_host.a"]
    if sys.platform == "linux":
        command.extend(["-Wl,--gc-sections,-z,noexecstack", "-lgcc_s", "-lutil", "-lrt",
                        "-lpthread", "-lm", "-ldl"])
    else:
        # Do not embed temporary paths to the Rust archive in the Mach-O
        # debug map. The same inputs should relink identically from the cache.
        command.extend(["-Wl,-dead_strip,-S", "-lm"])
    subprocess.run([*command, "-o", dest], check=True)


def inputs():
    # Keep the host synchronized with embedded libraries, target helpers and
    # C runtime headers, but allow edits to the bootstrap Vela sources.
    sources = HERE.parent / "src"
    paths = {p for p in sources.rglob("*") if p.is_file() and
             p.suffix in (".rs", ".s", ".c", ".h", ".vel", ".txt")}
    for name in ("vela-json", "vela-http", "vela-sqlite", "vela-ui"):
        package = ROOT / "packages" / name
        for sub in ("src", "pure"):
            paths.update(p for p in (package / sub).rglob("*")
                         if p.suffix in (".vel", ".c", ".h", ".s") and p.is_file())
    paths.update([HERE / "entry.rs", HERE / "host.py", ROOT / "docs/primer.md",
                  ROOT / "vela", ROOT / "tools/linux/driver.sh"])
    return paths


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def sources():
    return {str(p.relative_to(ROOT)): digest(p) for p in sorted(inputs())}


def record(cache, driver, initial):
    if sources() != initial:
        raise ValueError("the compiler host changed during bootstrap")
    # Include any embedded file rustc read outside the source directories.
    for line in (cache / "vela_host.d").read_text().splitlines():
        if line.startswith("#") or not line.endswith(":"):
            continue
        path = Path(line[:-1].replace("\\ ", " ")).resolve()
        if path.is_relative_to(cache.parent):
            continue  # transient runtime objects from the build
        name = str(path.relative_to(ROOT))
        if name not in initial:
            raise ValueError(f"untracked compiler host input {name}")
    fingerprints = {n: digest(cache / n) for n in ARTIFACTS}
    data = dict(stage2=digest(driver), files=fingerprints, sources=initial)
    (cache / "manifest.json").write_text(json.dumps(data, sort_keys=True) + "\n")


def validate(cache, driver):
    data = json.loads((cache / "manifest.json").read_text())
    if data["stage2"] != digest(driver) or data["sources"] != sources():
        raise ValueError("the compiler host or the verified stage 2 has changed")
    for name in ARTIFACTS:
        if data["files"][name] != digest(cache / name):
            raise ValueError(f"changed host component {name}")
