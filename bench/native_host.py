"""Host settings shared by native benchmark builds."""
import hashlib
import os
from pathlib import Path
import platform
import subprocess


LINUX_X86 = platform.system() == "Linux" and platform.machine() == "x86_64"
CPU = ["-O3", "-march=native" if LINUX_X86 else "-mcpu=native"]
RUNTIME_FLAGS = ["-ffp-contract=off", "-fno-strict-aliasing", "-fPIE",
                 "-ffunction-sections", "-fdata-sections", "-DVX_server"]
LINK = ["-Wl,--gc-sections", "-lm"]


ROOT = Path(__file__).resolve().parents[1]


def standalone():
    driver = os.environ.get("VELA_DRIVER", "default")
    if driver not in ("default", "self-hosted", "reference", "legacy"):
        raise ValueError("unknown VELA_DRIVER")
    if driver == "legacy" or not LINUX_X86:
        return False
    if (os.environ.get("VELA_STAGE", "0") != "0" or "VELA_LINKER" in os.environ
            or os.environ.get("VELA_REFERENCE_ARM64") == "1"):
        raise ValueError("standalone comparisons require the native host without reference overrides")
    return True


def compiler_info():
    if not standalone():
        return {"vela_driver": "legacy"}
    folder = ROOT / ".build/x86_64"
    tools = ("vela-core", "vela-core-link", "vela-optimize", "vela-bundle", "vela-manifest")
    driver = "self-hosted"
    if os.environ.get("VELA_DRIVER") == "reference":
        driver = "reference"
        tools += ("vela-reference0",)
    return {"vela_driver": driver,
            "vela_tools_sha256": {name: hashlib.sha256((folder / name).read_bytes()).hexdigest()
                                  for name in tools}}


def standalone_object(source, obj, exports=()):
    # Invoke the standalone path directly. Never retry a failed build with
    # the reference driver. The accompanying listing is used for provenance.
    subprocess.run(["sh", ROOT / "packages/vela/bootstrap/core/hosted.sh", "native-object",
                    source, obj, *exports], cwd=ROOT, check=True)
    return [obj, "-Xlinker", "-T", "-Xlinker", str(obj) + ".ld"]


def reference_env():
    if os.environ.get("VELA_DRIVER") == "self-hosted":
        raise ValueError("standalone comparisons require Linux x86-64")
    return dict(os.environ, VELA_DRIVER="legacy")


def cpu_name():
    if LINUX_X86:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            key, _, value = line.partition(":")
            if key.strip() == "model name":
                return value.strip()
        return platform.machine()
    return subprocess.check_output(["sysctl", "-n", "machdep.cpu.brand_string"], text=True).strip()


def runtime_object(folder, *, library=False):
    source = Path(__file__).resolve().parents[1] / "packages/vela/src/core.c"
    obj = folder / "runtime.o"
    flags = ["-DVX_NO_MAIN"] if library else []
    subprocess.run(["cc", *CPU, *RUNTIME_FLAGS, *flags, "-c", source, "-o", obj], check=True)
    return obj
