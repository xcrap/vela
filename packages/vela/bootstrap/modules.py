"""Build the same checked Vela front-end modules for both parser hosts."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SOURCES = tuple(sorted(HERE.glob("*.vel")))


def compile(driver, module, out):
    # Checks in the output name their source as given. Use a path that does
    # not depend on where the repository is.
    subprocess.run([Path(driver).absolute(), "asm", module.relative_to(ROOT), "-o", out.absolute()],
                   cwd=ROOT, check=True)


def assemble(driver, folder, *, reference=None):
    folder.mkdir(exist_ok=True)

    # A module that imports another carries its own copy of the functions, so
    # two objects can define the same name. Rust only calls entry points that
    # start with vela_. Keep every other symbol inside its object.
    def build(module):
        source = folder / (module.stem + ".s")
        obj = source.with_suffix(".o")
        compile(driver, module, source)
        if reference is not None and source.read_bytes() != (reference / source.name).read_bytes():
            raise ValueError(f"stage 1 changed assembly for {module.name}")
        if sys.platform == "linux":
            # ELF units also repeat the runtime helpers.
            subprocess.run(["cc", "-c", source, "-o", obj], check=True)
            subprocess.run(["objcopy", "--wildcard", "--keep-global-symbol=vx_user.vela_*", obj],
                           check=True)
            return obj
        # The tests rebuild and compare the file on disk, so filter a copy.
        text = "".join(line for line in source.read_text().splitlines(keepends=True)
                       if not line.startswith(".globl ") or line.startswith(".globl _vela_"))
        subprocess.run(["cc", "-x", "assembler", "-c", "-", "-o", obj], input=text, text=True, check=True)
        return obj

    # Distinct filenames for every translation unit. Consume results in the
    # original order, and propagate any failed subprocess before linking.
    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(pool.map(build, SOURCES))


if __name__ == "__main__":
    assemble(sys.argv[1], Path(sys.argv[2]))
