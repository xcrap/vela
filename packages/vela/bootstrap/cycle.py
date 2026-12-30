"""Rebuild the Vela portion of the compiler without calling rustc."""
from pathlib import Path
import subprocess
import tempfile

import check
import host
import modules


def build_again(cache, trusted, folder):
    # A change made mid-cycle must never be published as a checked rebuild.
    initial = {p: host.digest(p) for p in modules.SOURCES}
    first, second = folder / "first/vela", folder / "second/vela"
    original = folder / "original"
    host.link(cache, modules.assemble(trusted, original), first)
    objects = modules.assemble(first, folder / "again", reference=original)
    host.link(cache, objects, second)
    for source in modules.SOURCES:
        expected = (original / (source.stem + ".s")).read_bytes()
        if check.compile_asm(second, source, folder / "result.s") != expected:
            raise ValueError(f"rebuilding {source.name} changed its assembly")
    for name in check.REFERENCES:
        values = [check.compile_asm(c, modules.ROOT / name, folder / "program.s")
                  for c in (trusted, first, second)]
        if len(set(values)) != 1:
            raise ValueError(f"compiler output changed for {name}")
    current = {p: host.digest(p) for p in modules.HERE.glob("*.vel")}
    if not current or current != initial:
        raise ValueError("the module sources changed during the rebuild")
    return second


def rebuild(build):
    # The archive, entry point and verified driver must always come from
    # one installation, even if a full bootstrap finishes during a cycle.
    with host.lock(build):
        rebuild_locked(build)


def rebuild_locked(build):
    cache = build / "vela-host"
    trusted = build / "vela-stage2"
    host.validate(cache, trusted)
    with tempfile.TemporaryDirectory(dir=build, prefix="relink-") as directory:
        candidate = build_again(cache, trusted, Path(directory))
        host.validate(cache, trusted)
        candidate.replace(build / "vela-rebuilt")
    print(f"Rebuilt {len(modules.SOURCES)} Vela modules twice without rustc. "
          "The verified native host was reused. Output is .build/vela-rebuilt")


if __name__ == "__main__":
    try:
        rebuild(modules.ROOT / ".build")
    except (OSError, KeyError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"vela rebuild: {error}. Run VELA_DRIVER=reference ./vela bootstrap to refresh the host.")
