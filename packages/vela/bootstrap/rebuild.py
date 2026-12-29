"""Rebuild Vela compiler modules twice against one native host."""
from pathlib import Path
import subprocess
import sys

import check
import modules
import host

def rebuild(seed, folder):
    # Match the basename too. Mach-O signing includes the executable name.
    first, second = folder / "one/vela", folder / "two/vela"
    original, regenerated = folder / "front", folder / "rebuilt"
    inputs = host.initial(folder)
    archive = host.build(folder)
    # A Linux driver locates the hosted C runtime two levels above its
    # executable. Mirror that layout for the real argv test before install.
    if sys.platform == "linux":
        (folder / "packages").symlink_to(modules.ROOT / "packages", target_is_directory=True)
    host.link(archive, modules.assemble(seed, original), first)
    # Reject any change in generated assembly *before* running its compiler.
    objects = modules.assemble(first, regenerated, reference=original)
    host.link(archive, objects, second)
    print(f"Stage 1 reproduced all {len(objects)} modules for stage 2", flush=True)
    # Test the actual second link, including the independent seed probes.
    # This also regenerates every module with stage 2 and compares its bytes.
    check.verify(seed, second, regenerated)
    for name in check.REFERENCES:
        expected = check.compile_asm(seed, modules.ROOT / name, folder / "reference.s")
        if check.compile_asm(first, modules.ROOT / name, folder / "actual.s") != expected:
            raise ValueError(f"stage 1 changed assembly for {name}")
    host.record(archive, second, inputs)
    host.install(folder, first, second)
    print("Seed, stage 1 and stage 2 agree on Islands, Expenses, Tokens and the 41 workloads")


if __name__ == "__main__":
    rebuild(Path(sys.argv[1]).absolute(), Path(sys.argv[2]).absolute())
