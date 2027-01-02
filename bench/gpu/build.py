"""Build every implementation of a domain and describe the machine."""
from concurrent.futures import ThreadPoolExecutor
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import plistlib
import re
import shutil
import subprocess
import tempfile

from protocol import Program, Rejected, environment

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RUST_FLAGS = ["-C", "opt-level=3", "-C", "target-cpu=native"]
BLOOD_FLAGS = ["--release", "--opt", "3"]
# The C code around a kernel must round like the other programs as well.
METAL_FLAGS = ["-ffp-contract=off", "-O3", "-fobjc-arc", "-framework", "Metal", "-framework", "Foundation"]
BLOOD = Path.home() / "Library/Developer/Blood/bin/blood"
BUNDLED = ("vela-gpu", "metal")  # the executables that compile shaders
IDENTIFIER = re.compile(r"vela-gpu-bench\.[a-z0-9-]+\.[0-9a-f]{12}")


def blood():
    return shutil.which("blood") or str(BLOOD)


def output(*command):
    try:
        done = subprocess.run([str(c) for c in command], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def caches():
    """The folder in which macOS keeps a cache folder for each program."""
    return Path(output("getconf", "DARWIN_USER_CACHE_DIR") or "/nonexistent")


def bundle(folder, name):
    """Where to put an executable that gets a shader cache of its own.

    Programs without an identifier share one cache. Thousands of test shaders
    made it so large that starting Metal took 100 ms longer, for every program
    that uses it. In a folder like that of an app, macOS reads an identifier
    and keeps a separate cache. The path makes the identifier unique, so that
    no other run empties the cache in between.
    """
    contents = Path(folder).resolve() / f"{name}.app/Contents"
    target = contents / "MacOS" / name
    found = f"vela-gpu-bench.{name}.{hashlib.sha256(str(target).encode()).hexdigest()[:12]}"
    target.parent.mkdir(parents=True)
    (contents / "Info.plist").write_bytes(plistlib.dumps(
        {"CFBundleIdentifier": found, "CFBundleExecutable": name, "CFBundlePackageType": "APPL"}))
    return target


def cache(path):
    """The cache folder of a bundled executable, or None for any other one.
    Nothing outside a folder with a name from `bundle` is ever deleted."""
    facts = Path(path).parents[1] / "Info.plist"
    if Path(path).parent.name != "MacOS" or not facts.exists():
        return None
    found = plistlib.loads(facts.read_bytes())["CFBundleIdentifier"]
    if not IDENTIFIER.fullmatch(found):
        raise Rejected(f"{path} has the identifier {found}, which is not from this runner")
    folder = caches() / found
    if folder.is_symlink():
        raise Rejected(f"{folder} is a link")
    return folder


def forget_shaders(path):
    """Empty the cache of compiled shaders of one bundled executable.

    The folder com.apple.metalfe beside it stays. It holds the standard
    library of Metal in a prepared form. Every user has that already, and
    making it again takes 600 ms in a program whose shader includes it.
    """
    folder = cache(path)
    if folder and (folder / "com.apple.metal").exists():
        shutil.rmtree(folder / "com.apple.metal")


def has_shaders(path):
    folder = cache(path)
    return folder is None or any((folder / "com.apple.metal").rglob("*.data"))


def forget(path):
    """Remove the whole cache folder of a program that will not run again."""
    folder = cache(path)
    if folder and folder.exists():
        shutil.rmtree(folder)


@contextlib.contextmanager
def workspace(prefix, where=None):
    """A temporary folder for programs. Their shader caches go with it."""
    with tempfile.TemporaryDirectory(prefix=prefix, dir=where) as name:
        folder = Path(name).resolve()
        try:
            yield folder
        finally:
            for path in folder.rglob("*.app/Contents/MacOS/*"):
                forget(path)


def cache_bytes(path):
    folder = cache(path)
    return sum(f.stat().st_size for f in folder.rglob("*") if f.is_file()) if folder else None


def executable(folder, name):
    """The path of a program in its build folder."""
    return Path(folder) / f"{name}.app/Contents/MacOS/{name}" if name in BUNDLED else Path(folder) / name


def links_metal(path):
    return "/Metal.framework/" in (output("otool", "-L", path) or "")


def compile_one(name, domain, folder):
    """Return the executable, or a reason why there is none."""
    source = HERE / domain
    target = bundle(folder, name) if name in BUNDLED else folder / name
    cwd = ROOT
    env = environment({})
    if name in ("vela", "vela-gpu"):
        main = source / "vela/main.vel"
        command = ["./vela", "build", main, "-o", target] + (["--with-gpu"] if name == "vela-gpu" else [])
        # A planner that fails must not pass for a program without a loop.
        env.update(VELA_DRIVER="self-hosted", VELA_GPU_PLANNER="require")
    elif name == "rust":
        main = source / "rust/main.rs"
        command = ["rustc", *RUST_FLAGS, main, "-o", target]
    elif name == "metal":
        main = source / "metal/main.m"
        command = ["clang", main, *METAL_FLAGS, "-o", target]
    else:
        main = source / "blood/main.blood"
        # Blood writes its store next to the package, so build a copy.
        cwd = folder / "blood-package"
        if main.exists():
            shutil.copytree(main.parent, cwd)
        env["BLOOD_CPU"] = "native"
        command = [blood(), "build", domain + ".main", *BLOOD_FLAGS, "-o", target]
    if not main.exists():
        return None, "no source yet"
    try:
        done = subprocess.run([str(c) for c in command], cwd=cwd, env=env, text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=600)
    except OSError as error:
        return None, f"cannot build: {error.strerror}"
    if done.returncode or not target.exists():
        return None, "build failed: " + " / ".join(done.stdout.strip().splitlines()[-3:])
    if name == "vela" and links_metal(target):
        raise Rejected(f"the ordinary Vela build of {domain} links Metal")
    if name == "vela-gpu" and not links_metal(target):
        return None, "no eligible loop, the flagged build is an ordinary CPU program"
    return target, None


def build_domain(domain, folder):
    """Build every implementation. Return hashes and reasons for missing ones."""
    def vela():
        # Both builds can refresh the same compiler tools, so run one at a time.
        return [(name, *compile_one(name, domain, folder)) for name in ("vela", "vela-gpu")]

    folder.mkdir(parents=True)
    with ThreadPoolExecutor(4) as pool:
        both = pool.submit(vela)
        rest = {name: pool.submit(compile_one, name, domain, folder) for name in ("rust", "blood", "metal")}
        built = both.result() + [(name, *job.result()) for name, job in rest.items()]
    return {"sha256": {name: digest(path) for name, path, _ in built if path},
            "missing": {name: reason for name, path, reason in built if not path}}


def prepare(folder, domains):
    """Build the domains, or reuse what an earlier run built there."""
    with open(folder / "lock", "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Rejected(f"another run is building in {folder}") from None
        return prepared(folder, domains)


def prepared(folder, domains):
    record = folder / "builds.json"
    if record.exists():
        known = json.loads(record.read_text())
        for domain in domains:
            for name, sha in known["domains"].get(domain, {}).get("sha256", {}).items():
                path = executable(folder / domain, name)
                if digest(path) != sha:
                    raise Rejected(f"{path} changed since it was built")
        absent = [d for d in domains if d not in known["domains"]]
        if absent:
            raise Rejected(f"{folder} holds no {', '.join(absent)} programs, use a fresh folder")
        return known
    if any((folder / domain).exists() for domain in domains):
        raise Rejected(f"{folder} holds an unfinished build, use a fresh folder")
    found = {"revision": revision(), "toolchains": toolchains(),
             "domains": {domain: build_domain(domain, folder / domain) for domain in domains}}
    record.write_text(json.dumps(found, indent=1) + "\n")
    return found


def programs(folder, available, cores, plan):
    """The programs to run for one workload."""
    trace = {"VELA_GPU_TRACE": "1"}
    flagged, metal = executable(folder, "vela-gpu"), executable(folder, "metal")
    every = [Program("vela-gpu", [flagged], "vela-gpu", {**trace, "VELA_GPU": "require"}),
             Program("vela-auto", [flagged], "auto", trace),
             Program("vela", [folder / "vela"]),
             Program("rust-1", [folder / "rust"], extra=[1]),
             Program(f"rust-{cores}", [folder / "rust"], extra=[cores]),
             Program("blood", [folder / "blood"]),
             Program("metal", [metal], "metal")]
    every += [Program(f"metal-{mode}", [metal], "metal", extra=[mode])
              for mode in plan.get("metal_modes", [])]
    better = plan.get("cpu_reference", {})
    every += [Program(f"{p.name}:{better[p.family]}", p.command, extra=p.extra, workload=better[p.family])
              for p in every if p.evidence is None and p.family in better]
    return [p for p in every if Path(p.command[0]).name in available]


def machine():
    def sysctl(key):
        return output("sysctl", "-n", key)

    return {"cpu": sysctl("machdep.cpu.brand_string"), "cores": os.cpu_count(),
            "performance_cores": sysctl("hw.perflevel0.physicalcpu"),
            "memory_bytes": sysctl("hw.memsize"), "arch": platform.machine(),
            "os": output("sw_vers", "-productVersion"), "build": output("sw_vers", "-buildVersion")}


def toolchains():
    clang = output("clang", "--version")
    return {"rust": output("rustc", "--version"), "blood": output(blood(), "--version"),
            "clang": clang and clang.splitlines()[0], "xcode": output("xcodebuild", "-version"),
            "rust_flags": RUST_FLAGS, "blood_flags": BLOOD_FLAGS, "metal_flags": METAL_FLAGS}


def revision():
    status = output("git", "-C", ROOT, "status", "--porcelain")
    return {"commit": output("git", "-C", ROOT, "rev-parse", "HEAD"), "clean": status == ""}
