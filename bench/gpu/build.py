"""Build every implementation of a domain and describe the machine."""
from concurrent.futures import ThreadPoolExecutor
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import re
import shutil
import string
import subprocess

from protocol import Program, Rejected, environment

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RUST_FLAGS = ["-C", "opt-level=3", "-C", "target-cpu=native"]
BLOOD_FLAGS = ["--release", "--opt", "3"]
# The C code around a kernel must round like the other programs as well.
METAL_FLAGS = ["-ffp-contract=off", "-O3", "-fobjc-arc", "-framework", "Metal", "-framework", "Foundation"]
BLOOD = Path.home() / "Library/Developer/Blood/bin/blood"
# Kernel names as they occur in the shader source and in the tables that look
# them up. Generated names always have a number. A Metal program may keep the
# bare prefix in a string of its own and add the rest while it runs.
KERNELS = {"vela-gpu": re.compile(rb"vela_k(?=[0-9])"), "metal": re.compile(rb"bench_")}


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


def links_metal(path):
    return "/Metal.framework/" in (output("otool", "-L", path) or "")


def compile_one(name, domain, folder):
    """Return the executable, or a reason why there is none."""
    source = HERE / domain
    target = folder / name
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
                if digest(folder / domain / name) != sha:
                    raise Rejected(f"{folder / domain / name} changed since it was built")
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
    every = [Program("vela-gpu", [folder / "vela-gpu"], "vela-gpu", {**trace, "VELA_GPU": "require"}),
             Program("vela-auto", [folder / "vela-gpu"], "auto", trace),
             Program("vela", [folder / "vela"]),
             Program("rust-1", [folder / "rust"], extra=[1]),
             Program(f"rust-{cores}", [folder / "rust"], extra=[cores]),
             Program("blood", [folder / "blood"]),
             Program("metal", [folder / "metal"], "metal")]
    every += [Program(f"metal-{mode}", [folder / "metal"], "metal", extra=[mode])
              for mode in plan.get("metal_modes", [])]
    better = plan.get("cpu_reference", {})
    every += [Program(f"{p.name}:{better[p.family]}", p.command, extra=p.extra, workload=better[p.family])
              for p in every if p.evidence is None and p.family in better]
    return [p for p in every if Path(p.command[0]).name in available]


def salted(source, target, pattern):
    """Copy an executable and rename its kernels, so no shader cache matches.

    macOS caches compiled shaders by source and by generated code, in a folder
    that all programs share. Deleting that folder would slow down unrelated
    programs. A comment does not change the generated code, but a name does.
    """
    data = Path(source).read_bytes()
    found = pattern.findall(data)
    if len(found) < 2:
        raise Rejected(f"{Path(source).name} has no kernel names to replace for a cold start")
    random_name = random.SystemRandom()
    salt = "".join(random_name.choice(string.ascii_lowercase) for _ in found[0]).encode()
    Path(target).write_bytes(pattern.sub(salt, data))
    os.chmod(target, 0o755)
    # The changed pages no longer match the signature, and Apple Silicon kills
    # such a program.
    if platform.system() == "Darwin":
        subprocess.run(["codesign", "-f", "-s", "-", str(target)], check=True, capture_output=True)
    return target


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
