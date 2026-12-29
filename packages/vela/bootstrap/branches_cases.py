"""Compare complete rewritten branches and their values for both outcomes."""
from pathlib import Path
import subprocess


def check(folder, objects):
    probe = Path(__file__).with_name("branches_probe.rs")
    exe = folder / "branches"
    command = ["rustc", "--edition=2021", "--cfg", "vela_bootstrap", probe, "-o", exe]
    for obj in objects:
        if obj.stem in ("branches", "integers", "peepholes"):
            command.extend(["-C", f"link-arg={obj}"])
    subprocess.run(command, check=True)
    subprocess.run([exe], check=True)
