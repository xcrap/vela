"""Run one process and read its CPU time and hardware counters on macOS.

The kernel keeps the final counters of a child until its parent collects the
exit status. Wait without collecting it, read them, then reap the child. The
numbers cover the whole process, including startup and exit, and no other
process. `p_cycles` and `p_instructions` count the part that ran on performance
cores, so a sample that was moved to an efficiency core is visible. `peak_rss`
is the largest resident size in bytes.
"""
import ctypes
import os
import subprocess
import sys
import tempfile
import threading
import time

# struct rusage_info_v6 in <sys/resource.h>. It starts with a 16-byte UUID.
FIELDS = """user_time system_time pkg_idle_wkups interrupt_wkups pageins wired_size
resident_size phys_footprint proc_start_abstime proc_exit_abstime child_user_time
child_system_time child_pkg_idle_wkups child_interrupt_wkups child_pageins
child_elapsed_abstime diskio_bytesread diskio_byteswritten cpu_time_qos_default
cpu_time_qos_maintenance cpu_time_qos_background cpu_time_qos_utility
cpu_time_qos_legacy cpu_time_qos_user_initiated cpu_time_qos_user_interactive
billed_system_time serviced_system_time logical_writes lifetime_max_phys_footprint
instructions cycles billed_energy serviced_energy interval_max_phys_footprint
runnable_time flags user_ptime system_ptime pinstructions pcycles energy_nj
penergy_nj secure_time_in_system secure_ptime_in_system neural_footprint
lifetime_max_neural_footprint interval_max_neural_footprint conclave_footprint
page_wait_time_mach page_cache_hits""".split()
FLAVOR = 6
P_PID, WEXITED, WNOWAIT = 1, 4, 0x20
KEYS = ("wall_ns", "cpu_ns", "cycles", "instructions", "p_cycles", "p_instructions", "peak_rss")
available = sys.platform == "darwin"


class Usage(ctypes.Structure):
    _fields_ = ([("uuid", ctypes.c_uint8 * 16)] + [(name, ctypes.c_uint64) for name in FIELDS] +
                [("reserved", ctypes.c_uint64 * 6)])


class Timebase(ctypes.Structure):
    _fields_ = [("numer", ctypes.c_uint32), ("denom", ctypes.c_uint32)]


def _library():
    if not available:
        raise OSError("process counters need macOS")
    return ctypes.CDLL("/usr/lib/libSystem.dylib", use_errno=True)


def _usage(lib, pid):
    """Wait for the exit of a child and return its counters. Do not reap it."""
    info = (ctypes.c_uint8 * 256)()
    while lib.waitid(P_PID, ctypes.c_uint32(pid), info, WEXITED | WNOWAIT):
        if ctypes.get_errno() != 4:  # EINTR
            raise OSError(ctypes.get_errno(), "waitid")
    usage = Usage()
    if lib.proc_pid_rusage(pid, FLAVOR, ctypes.byref(usage)):
        raise OSError(ctypes.get_errno(), "proc_pid_rusage")
    return usage


def measure(command, timeout=120, env=None):
    """Return (status, stdout, stderr, sample), with the sample keyed by KEYS.

    `env` adds variables to the inherited environment.
    """
    lib = _library()
    base = Timebase()
    lib.mach_timebase_info(ctypes.byref(base))
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        start = time.perf_counter_ns()
        child = subprocess.Popen([str(c) for c in command], stdin=subprocess.DEVNULL, stdout=out, stderr=err,
                                 env={**os.environ, **env} if env else None)
        guard = threading.Timer(timeout, child.kill)
        guard.start()
        try:
            usage = _usage(lib, child.pid)
            wall = time.perf_counter_ns() - start
        finally:
            guard.cancel()
            _, status, final = os.wait4(child.pid, 0)
            child.returncode = os.waitstatus_to_exitcode(status)
        out.seek(0)
        err.seek(0)
        ticks = usage.user_time + usage.system_time
        sample = dict(zip(KEYS, (wall, ticks * base.numer // base.denom, usage.cycles, usage.instructions,
                                 usage.pcycles, usage.pinstructions, final.ru_maxrss)))
        return child.returncode, out.read(), err.read(), sample
