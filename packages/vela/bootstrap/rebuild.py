"""Rebuild Vela compiler modules twice against one native host."""
from pathlib import Path
import subprocess
import sys

import check
import modules

HERE = Path(__file__).resolve().parent


def host_library(folder):
    # Compile the remaining Rust host once. Each stage has a normal Rust
    # entry point (including runtime startup and stdio cleanup) and its own
    # set of compiler modules. No seed scanner goes into this library.
    host = folder / "libvela_host.rlib"
    subprocess.run(["rustc", "--edition=2021", "-O", "--cfg", "vela_bootstrap",
                    "--crate-type=rlib", "--crate-name=vela_host", HERE.parent / "src/main.rs",
                    "-o", host], check=True)
    return host


def link(host, objects, dest):
    dest.parent.mkdir(exist_ok=True)
    command = ["rustc", "--edition=2021", "-O", HERE / "entry.rs",
               "--extern", f"vela_host={host}", "-o", dest]
    if sys.platform == "linux":
        command.extend(["-C", "link-arg=-Wl,-z,noexecstack"])
    for obj in objects:
        command.extend(["-C", f"link-arg={obj}"])
    subprocess.run(command, check=True)


def rebuild(seed, folder):
    # Match the basename too. Mach-O signing includes the executable name.
    first, second = folder / "one/vela", folder / "two/vela"
    original, regenerated = folder / "front", folder / "rebuilt"
    host = host_library(folder)
    link(host, modules.assemble(seed, original), first)
    # Reject any change in generated assembly *before* running its compiler.
    objects = modules.assemble(first, regenerated, reference=original)
    link(host, objects, second)
    print(f"Stage 1 reproduced all {len(objects)} modules for stage 2", flush=True)
    # Test the actual second link, including the independent seed probes.
    # This also regenerates every module with stage 2 and compares its bytes.
    check.verify(seed, second, regenerated)
    for name in check.REFERENCES:
        expected = check.compile_asm(seed, modules.ROOT / name, folder / "reference.s")
        if check.compile_asm(first, modules.ROOT / name, folder / "actual.s") != expected:
            raise ValueError(f"stage 1 changed assembly for {name}")
    print("Seed, stage 1 and stage 2 agree on Islands, Expenses, Tokens and the 41 workloads")


if __name__ == "__main__":
    rebuild(Path(sys.argv[1]).absolute(), Path(sys.argv[2]).absolute())
