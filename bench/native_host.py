"""Host settings shared by native benchmark builds."""
import os
from pathlib import Path
import platform
import subprocess


LINUX_X86 = platform.system() == "Linux" and platform.machine() == "x86_64"
CPU = ["-O3", "-march=native" if LINUX_X86 else "-mcpu=native"]
RUNTIME_FLAGS = ["-ffp-contract=off", "-fno-strict-aliasing", "-fPIE",
                 "-ffunction-sections", "-fdata-sections", "-DVX_server"]
LINK = ["-Wl,--gc-sections", "-lm"]


def reference_env():
    # The comparison drivers link C-callable Vela libraries. The standalone
    # dialect is input to Vela's linker and has a different calling convention.
    if os.environ.get("VELA_DRIVER") == "self-hosted":
        raise ValueError("the native comparison harness requires the reference compiler ABI")
    return dict(os.environ, VELA_DRIVER="reference")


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
