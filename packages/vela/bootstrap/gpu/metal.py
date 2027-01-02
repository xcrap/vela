"""Ask Metal which GPU tests this Mac can run.

The bridge cannot answer that, because a broken bridge would then skip the
tests that should notice it. There are three cases:

    a  Metal lists no device. Only a virtual Mac may have none.
    b  A device meets the requirements of docs/gpu.md. Every test must use it.
    c  Metal lists only devices that do not meet them.

A virtual Mac has a device without Apple7. suite.py --trial uses it
nevertheless, in test builds that accept any device, to learn what it gets right.
"""
import atexit
import functools
import itertools
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import tempfile
from typing import NamedTuple
import unittest

HERE = Path(__file__).resolve().parent
# macOS keeps the compiled shaders of a program without a bundle identifier in
# one folder for all such programs, and with gigabytes in it each of them starts
# slowly. Apple does not document this variable, which names a folder next to
# that one. test_shaders_have_a_cache_of_their_own notices if it stops working.
CACHE = "DIRHELPER_USER_DIR_SUFFIX"
STARTS = itertools.count(1)  # numbers the folders of empty_cache


class Mac(NamedTuple):
    case: str
    device: str
    reason: str  # why no test can use a device, empty in case b


def caches():
    """Where macOS keeps the shader caches of this user."""
    found = Path(os.confstr(65538))  # _CS_DARWIN_USER_CACHE_DIR, which Python has no name for
    # Once the variable is set, this could name the folder inside.
    return found.parent if found.name == os.environ.get(CACHE) else found


def running(process):
    try:
        os.kill(process, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    return True


def own_cache():
    """Give the programs that this process starts a shader cache that goes with it.

    Each test file is a process, so programs of two files never share one."""
    for left in caches().iterdir():
        found = re.fullmatch(r"local\.vela\.tests\.([0-9]+)(\.[0-9]+)?", left.name)
        # A test that was killed could not remove its folder.
        if found and not left.is_symlink() and left.is_dir() and not running(int(found[1])):
            shutil.rmtree(left, ignore_errors=True)
    folder = caches() / f"local.vela.tests.{os.getpid()}"
    os.environ[CACHE] = folder.name
    atexit.register(shutil.rmtree, folder, ignore_errors=True)
    return folder


if platform.system() == "Darwin":
    own_cache()


def empty_cache():
    """Settings for one start of a program that has to compile its shaders again.

    A new folder is safer than an emptied one, in which the last program may
    still store its shaders."""
    folder = caches() / f"{os.environ[CACHE]}.{next(STARTS)}"
    atexit.register(shutil.rmtree, folder, ignore_errors=True)
    return {CACHE: folder.name}


def trial():
    """Whether suite.py --trial started this process."""
    return os.environ.get("GPU_TRIAL") == "1"


@functools.lru_cache(None)
def mac():
    if (platform.system(), platform.machine()) != ("Darwin", "arm64"):
        return Mac("a", "none", "this is not a Mac with Apple silicon")
    with tempfile.TemporaryDirectory() as work:
        probe = Path(work) / "probe"
        subprocess.run(["/usr/bin/clang", "-fobjc-arc", "-Wall", "-Wextra", "-Werror", HERE / "metal_probe.m",
                        "-framework", "Metal", "-framework", "Foundation", "-o", probe], check=True, timeout=120)
        listed = subprocess.run([probe], check=True, capture_output=True, text=True, timeout=60).stdout
    devices = [line.split("\t") for line in listed.splitlines()]
    for name, lacking in devices:
        if not lacking:
            return Mac("b", name, "")
    if devices:
        name, lacking = devices[0]
        if trial() and lacking == "Apple7":
            return Mac("c", name, "")
        return Mac("c", name, f"Metal lists {name}, which lacks {lacking}")
    virtual = subprocess.run(["sysctl", "-n", "kern.hv_vmm_present"], capture_output=True, text=True).stdout.strip()
    if virtual != "1":
        raise AssertionError("Metal lists no device on this physical Mac. A sandbox may hide it.")
    return Mac("a", "none", "Metal lists no device on this virtual Mac")


def settings():
    """What every program of a test needs, even one that gets no other variables:
    the shader cache, and in a trial what makes it accept the device."""
    cache = {CACHE: os.environ[CACHE]} if CACHE in os.environ else {}
    return cache | ({"VELA_GPU_TEST": "1", "VELA_GPU_ANY_DEVICE": "1"} if trial() else {})


def environment(**variables):
    """The environment for a build or a run in a test, without the caller's GPU settings.

    A planner that fails must fail the build here. A user would get a warning
    and an ordinary program, which passes every comparison with the CPU."""
    # Apple's python3 adds an SDK, which would select another build of the
    # compiler than a shell does.
    kept = {k: v for k, v in os.environ.items()
            if k not in ("SDKROOT", "CPATH", "LIBRARY_PATH") and not k.startswith("VELA_GPU")}
    return {**kept, "VELA_GPU_PLANNER": "require", **settings(), **variables}


# The device of GitHub's Macs sometimes hangs or does not build a pipeline, each
# time in another test. Only a trial lets that pass, only where a test asks for
# it, and never when a value or the end of a program is wrong. suite.py lists
# the lines that start with these words.
ITSELF = "the device failed by itself:"


def own_failures(trace):
    """The reasons of fallbacks in a trace that the device of a trial caused itself."""
    found = re.findall(r"^vela-gpu: fallback (kernel=\S+) .*?reason=(\w+) .*?detail=(Caused_GPU_Hang_Error|Compilation_failed)",
                       trace, re.M) if trial() else []
    for kernel, _, detail in found[:1]:
        print(ITSELF, kernel, detail, f"and {len(found) - 1} more" if found[1:] else "", flush=True)
    return {reason for _, reason, _ in found}


def start_again(start):
    """Start a program that uses Metal directly, and in a trial once more if it got no pipeline."""
    done = start()
    if trial() and done.returncode and b"no pipeline" in done.stderr:
        print(ITSELF, "no pipeline, started again", flush=True)
        done = start()
    return done


def uses_device(test):
    """Mark a test or a class for suite.py --trial. Alone, this is for a test that
    passes without a device but compares less."""
    test.uses_device = True
    return test


def needs_device(but=()):
    """Skip a test, or each test of a class except those named, without a usable device."""
    def mark(test):
        uses_device(test)
        for name in but:
            getattr(test, name).uses_device = False
        if but and not set(but) <= set(unittest.defaultTestLoader.getTestCaseNames(test)):
            raise ValueError(f"{test.__name__} has no test of that name: {but}")
        if not mac().reason:
            return test
        if not but:
            return unittest.skip(mac().reason)(test)
        for name in unittest.defaultTestLoader.getTestCaseNames(test):
            if name not in but:
                setattr(test, name, unittest.skip(mac().reason)(getattr(test, name)))
        return test
    return mark
