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


def assemble(driver, folder):
    folder.mkdir(exist_ok=True)
    def build(module):
        source = folder / (module.stem + ".s")
        obj = source.with_suffix(".o")
        compile(driver, module, source)
        subprocess.run(["cc", "-c", source, "-o", obj], check=True)
        if sys.platform == "linux":
            # ELF units repeat runtime helpers. Keep those local and expose
            # only the Vela front-end entry points consumed by Rust.
            subprocess.run(["objcopy", "--wildcard", "--keep-global-symbol=vx_user.vela_*", obj],
                           check=True)
        return obj

    # Distinct filenames for every translation unit. Consume results in the
    # original order, and propagate any failed subprocess before linking.
    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(pool.map(build, SOURCES))


if __name__ == "__main__":
    assemble(sys.argv[1], Path(sys.argv[2]))
