"""Build the prompt and the optional language guide."""
import re
import subprocess

from .languages import BUILD, OUTPUT
from .tasks import HERE

NAMES = {"vela": "Vela", "rust": "Rust", "blood": "Blood"}
LAYOUT = {
    "vela": "The program starts in `main.vel`. Further modules go in other `.vel` files next to it. The `vela` command is on the PATH.",
    "rust": "The program starts in `src/main.rs`. Further modules go in other `.rs` files next to it. The `cargo` and `rustc` commands are on the PATH.",
    "blood": "The program starts in `main.blood`. Further files go in other `.blood` files next to it. The `blood` command is on the PATH.",
}
GUIDE_FILE = "GUIDE.md"
RULES = """\
Work in the current folder on a program written in {name}.

{task}
## Rules for this folder

- Write the whole program in {name} and use only its standard library. {layout}
- To check your work, the folder is built with `{build}`. The result `{output}` is then run as `./app` with inputs that are not shown here. The checks compare standard output exactly, the exit status and any files that the program writes. They also look for what the task asks an error message to contain.
- Input files are UTF-8 text without carriage returns or NUL characters, unless the task says otherwise.
- On success the program exits with status 0. On an error it prints a message to standard error and nothing to standard output, and it exits with status 1.
- There is no network access. Only this folder and `$TMPDIR` are writable. Nobody can answer questions, so finish the work on your own.{guide}
"""
GUIDE_LINE = "\n- `{file}` in the current folder describes {name}."


def build(task, lang, guide):
    name = NAMES[lang]
    return RULES.format(name=name, task=task.prompt, layout=LAYOUT[lang],
                        build=" ".join(BUILD[lang]), output=OUTPUT[lang],
                        guide=GUIDE_LINE.format(file=GUIDE_FILE, name=name) if guide else "")


def guide_vela(stage):
    """The primer for agents if the checkout under test has one. Otherwise the
    language guide in its README with the companions that it links to."""
    primer = stage.vela / "docs/primer.md"
    if primer.is_file():
        return primer.read_text()
    readme = (stage.vela / "README.md").read_text()
    parts = [re.search(r"^## Language guide$.*?(?=^## Coding agents$)", readme, re.M | re.S).group(0)]
    parts += [(stage.vela / "docs" / f"{n}.md").read_text() for n in ("typed-results", "vectors", "bytes")]
    # The function contracts sit in the compiler's guide. Its other sections
    # describe the implementation.
    package = (stage.vela / "packages/vela/README.md").read_text()
    parts.append(re.search(r"^## Scanning text and bytes$.*?(?=^## )", package, re.M | re.S).group(0))
    return "\n\n".join(parts)


def guide_blood(stage):
    blood = str(stage.tools["blood"]["blood"])
    topics = ("overview", "language", "std", "ownership", "effects", "bytes", "traps")
    return "\n\n".join(subprocess.run([blood, "guide", t], stdout=subprocess.PIPE, check=True)
                       .stdout.decode() for t in topics)


def guide_rust(stage):
    return (HERE / "guides/rust.md").read_text()


def guide(lang, stage, override=None):
    if override:
        with open(override) as f:
            return f.read()
    return {"vela": guide_vela, "rust": guide_rust, "blood": guide_blood}[lang](stage)
