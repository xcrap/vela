"""Prepare toolchains outside the repository and build submitted programs."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys

from . import sandbox
from .files import write_tree

REPO = Path(__file__).resolve().parents[3]
SHIM = Path(__file__).with_name("shim.py")
PYTHON = "/usr/bin/python3" if os.access("/usr/bin/python3", os.X_OK) else sys.executable
SYSTEM_PATH = "/usr/bin:/bin:/usr/sbin:/sbin"
BLOOD_HOME = Path.home() / "Library/Developer/Blood"
# The launcher and what it needs to run without the rest of the checkout.
# Add a file here when `vela` or its MCP server starts to depend on it.
VELA_FILES = ("vela", "packages/vela/bootstrap/select.sh", "tools/agent.py")

BUILD = {
    "vela": ["vela", "build", "main.vel", "-o", "app"],
    "rust": ["cargo", "build", "--release", "--offline", "--quiet"],
    "blood": ["blood", "build", ".", "-o", "app"],
}
OUTPUT = {"vela": "app", "rust": "target/release/app", "blood": "app"}
TOOLS = {"vela": ("vela",), "rust": ("cargo", "rustc"), "blood": ("blood",)}


class ToolchainError(Exception):
    pass


def output(command, **kw):
    done = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **kw)
    if done.returncode:
        raise ToolchainError(f"{command[0]} failed: {done.stdout.decode(errors='replace')[-800:]}")
    return done.stdout.decode(errors="replace").strip()


class Stage:
    """Toolchains shared by every run in a batch, plus one folder per run."""

    def __init__(self, root, langs, vela=REPO, sandboxed=True):
        self.root = Path(root).resolve()
        self.vela, self.langs, self.sandboxed = Path(vela).resolve(), langs, sandboxed
        self.tools, self.versions = {}, {}
        self.caches = self.root / "cache"
        self.caches.mkdir(parents=True)
        for lang in langs:
            getattr(self, "stage_" + lang)()

    def stage_vela(self):
        # The launcher rebuilds a stale compiler before it prints the version.
        version = output([str(self.vela / "vela"), "--version"], cwd=self.vela)
        root = self.root / "vela"
        for name in VELA_FILES:
            if (self.vela / name).is_file():
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(self.vela / name, root / name)
        driver = root / ".build/vela"
        driver.parent.mkdir()
        shutil.copy(self.vela / ".build/vela", driver)
        # The copy depends on itself only, so the launcher never rebuilds it.
        (root / ".build/vela.deps").write_text(str(driver) + "\n")
        self.tools["vela"] = {"vela": root / "vela"}
        self.versions["vela"] = {
            "version": version.splitlines()[0],
            "driver_sha256": hashlib.sha256(driver.read_bytes()).hexdigest(),
        }

    def stage_rust(self):
        cargo = Path(output(["rustup", "which", "cargo"], cwd=self.root))
        self.tools["rust"] = {"cargo": cargo, "rustc": cargo.with_name("rustc")}
        self.versions["rust"] = {"version": output([str(cargo.with_name("rustc")), "--version"]),
                                 "cargo": output([str(cargo), "--version"])}

    def stage_blood(self):
        blood = (BLOOD_HOME / "bin/blood").resolve()
        if not blood.is_file():
            raise ToolchainError("Blood is missing from ~/Library/Developer/Blood")
        self.tools["blood"] = {"blood": blood}
        self.versions["blood"] = {"version": output([str(blood), "--version"])}
        # Build the standard library once. Each run starts from a private copy,
        # because Blood's store would otherwise hold sources from other runs.
        from .tasks import SCAFFOLD, tree
        warm = self.root / "warm"
        write_tree(warm, tree(SCAFFOLD / "blood"))
        env = self.env("blood", self.root / "warm-home", self.caches / "blood")
        for verb in (["check"], ["build", ".", "-o", "app"], ["build", ".", "--dev", "-o", "app"],
                     ["test"]):
            subprocess.run([str(blood), *verb], cwd=warm, env=env, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=300)
        shutil.rmtree(warm)

    def env(self, lang, home, blood_cache=None):
        """A small, fixed environment. Nothing from the caller leaks in."""
        home = Path(home)
        for part in ("tmp", "shell"):
            (home / part).mkdir(parents=True, exist_ok=True)
        env = {"HOME": str(Path.home()), "USER": os.environ.get("USER", "user"),
               "LOGNAME": os.environ.get("USER", "user"), "SHELL": "/bin/zsh", "TERM": "dumb",
               "LANG": "en_US.UTF-8", "PATH": SYSTEM_PATH, "TMPDIR": str(home / "tmp"),
               "ZDOTDIR": str(home / "shell"), "TMPPREFIX": str(home / "tmp/zsh"), "NO_COLOR": "1"}
        if lang == "rust":
            # Some Rust installations cannot run their own rust-objcopy and
            # print a long warning for each release build. Skip that step.
            env.update(CARGO_NET_OFFLINE="true", CARGO_PROFILE_RELEASE_STRIP="false", RUSTC=str(self.tools["rust"]["rustc"]),
                       CARGO_HOME=str(home / "cargo"))
        if lang == "blood":
            cache = Path(blood_cache or home / "blood")
            if not cache.exists() and (self.caches / "blood").is_dir():
                clone(self.caches / "blood", cache)
            env.update(BLOOD_CACHE_DIR=str(cache), BLOOD_DAEMON="0", BLOOD_OFFLINE="1")
        return env

    def readable(self, lang):
        """Toolchain folders that live inside a hidden location."""
        if lang == "rust":
            return [self.tools["rust"]["cargo"].parents[1]]
        return [self.root / "vela"] if lang == "vela" else [BLOOD_HOME]

    def manuals(self, lang):
        """Guides and example programs that a toolchain brings along. Some of them
        come close to solving a task, and only the prompt decides about guides."""
        if lang == "rust":
            return [self.tools["rust"]["cargo"].parents[1] / "share"]
        return [p.resolve() for p in BLOOD_HOME.glob("toolchains/*/share")] if lang == "blood" else []

    def fence(self, path, lang, write, read=(), ports=()):
        if not self.sandboxed:
            return sandbox.Fence()
        return sandbox.Fence(path, read=[*self.readable(lang), *read], write=write, ports=ports,
                             hide=[REPO, self.vela], never=self.manuals(lang))

    def path(self, lang, shims):
        """The PATH of an agent. Cargo finds its own helpers, such as clippy, there."""
        extra = [str(self.tools["rust"]["cargo"].parent)] if lang == "rust" else []
        return ":".join([str(shims), SYSTEM_PATH, *extra])

    def shims(self, lang, folder, port):
        """Commands on the agent's PATH that record each use, then run the tool."""
        self.shim(folder, self.tools[lang], port)

    def mcp(self, folder, project, port):
        """Vela's MCP server, with its compiler calls recorded like any other."""
        self.shim(folder / ".build", {"vela": self.root / "vela/.build/vela"}, port)
        (folder / "tools").mkdir()
        shutil.copy(self.root / "vela/tools/agent.py", folder / "tools")
        return {"command": PYTHON, "args": [str(folder / "tools/agent.py"), "--root", str(project)]}

    @staticmethod
    def shim(folder, tools, port):
        folder.mkdir(parents=True)
        for name, real in tools.items():
            path = folder / name
            path.write_text(f'#!/bin/sh\nexec {PYTHON} -E -S -B "{folder}/.shim.py" '
                            f'"{name}" "{real}" {port} "$@"\n')
            path.chmod(0o755)
        shutil.copy(SHIM, folder / ".shim.py")


def clone(source, target):
    """Copy a folder, sharing blocks where the file system can."""
    if sys.platform == "darwin":
        subprocess.run(["/bin/cp", "-Rc", str(source), str(target)], check=True)
    else:
        shutil.copytree(source, target, symlinks=True)
