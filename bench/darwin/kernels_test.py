"""Test the Apple Silicon kernel runner without collecting any timings."""
import contextlib
import copy
import io
from itertools import permutations
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import kernels
from kernels import BENCH, KERNELS, ROOT, RUN

NATIVE = (platform.system(), platform.machine()) == ("Darwin", "arm64")
ARCHIVE = json.loads((BENCH / "results/v0.9-linux-self-hosted/kernels.json").read_bytes())
SETTINGS = ("VELA_DRIVER", "VELA_STAGE", "VELA_LINKER", "VELA_REFERENCE_ARM64")
CLEAN = {k: v for k, v in os.environ.items() if k not in SETTINGS}


def cli(*args, **variables):
    return subprocess.run([sys.executable, "-B", BENCH / "darwin/kernels.py", *args], cwd=ROOT,
                          env={**CLEAN, **variables}, capture_output=True, text=True, timeout=120)


def folder(test):
    temp = tempfile.TemporaryDirectory()
    test.addCleanup(temp.cleanup)
    return Path(temp.name).resolve()


def driver_output(times):
    """Print synthetic samples in the driver's format. Blood and Rust take 100 ns."""
    _, steps = kernels.edge_cases()
    lines = [f"verified,{RUN.PREFLIGHT}"]
    for name in KERNELS:
        inputs = kernels.timed_cases(steps[name])[1:]
        for i, order in enumerate(list(permutations(RUN.LANGS)) * 4):
            clock = f"{times.get(name, 50)},100,100"
            lines.append(f"{name},{i},{inputs[i][0]},{inputs[i][1]},5,{'/'.join(order)},"
                         f"1,1,1,{clock},{clock}")
    return "\n".join(lines)


class Refusals(unittest.TestCase):
    def refuse(self, message, **variables):
        with patch.dict(os.environ, {**CLEAN, **variables}, clear=True):
            with self.assertRaisesRegex(ValueError, message):
                kernels.require_standalone()

    def test_other_compilers(self):
        for driver in ("reference", "default", ""):
            self.refuse("VELA_DRIVER", VELA_DRIVER=driver)
        # Even the values that mean "off" are refused. Nobody has to guess.
        for name in SETTINGS[1:]:
            self.refuse(name, **{name: "0"})

    def test_other_hosts(self):
        for system, machine in (("Linux", "arm64"), ("Darwin", "x86_64"), ("Linux", "x86_64")):
            with patch.object(platform, "system", return_value=system), \
                    patch.object(platform, "machine", return_value=machine):
                self.refuse("macOS on Apple Silicon")
        with patch.object(platform, "system", return_value="Darwin"), \
                patch.object(platform, "machine", return_value="arm64"):
            for state in (1, -1):
                with patch.object(kernels, "translated", return_value=state):
                    self.refuse("Rosetta")
            for driver in ({}, {"VELA_DRIVER": "self-hosted"}):
                with patch.object(kernels, "translated", return_value=0), \
                        patch.dict(os.environ, {**CLEAN, **driver}, clear=True):
                    kernels.require_standalone()

    def test_command_line(self):
        stopped = cli("--check", VELA_DRIVER="reference")
        self.assertEqual((stopped.returncode, stopped.stdout), (1, ""))
        self.assertIn("Benchmark failed: VELA_DRIVER=reference", stopped.stderr)
        for args in (["--check", "--strict"], ["--check", "--json", "x"], ["--probe", "--check"],
                     ["--probe", "--strict"], ["--json", BENCH / "run.py"], ["--keep", BENCH],
                     ["--json", BENCH / "missing/report.json"]):
            self.assertEqual(cli(*args).returncode, 2, args)

    def test_failed_build_has_no_fallback(self):
        error = subprocess.CalledProcessError(1, "hosted.sh")
        run = Mock()
        with patch.object(kernels.bench_object, "standalone_object", side_effect=error), \
                patch.object(RUN, "run", run), self.assertRaises(subprocess.CalledProcessError):
            kernels.build(folder(self))
        # Neither the reference compiler nor a rival was started.
        run.assert_not_called()


class Changes(unittest.TestCase):
    def test_names_every_difference(self):
        before = {"source_sha256": {"driver.c": "a", "run.py": "b"},
                  "vela_tools_sha256": {"vela-core": "c"}, "reference_driver": {}}
        kernels.require_unchanged(before, copy.deepcopy(before))
        for group, name, value in (("source_sha256", "driver.c", "z"),
                                   ("source_sha256", "added.blood", "z"),
                                   ("vela_tools_sha256", "vela-core", "z"),
                                   ("reference_driver", "vela", [1, 2, 3])):
            after = copy.deepcopy(before)
            after[group][name] = value
            for pair in ((before, after), (after, before)):
                with self.assertRaisesRegex(ValueError, "changed during the build: " + re.escape(name)):
                    kernels.require_unchanged(*pair)

    def test_notices_a_reference_driver(self):
        root = folder(self)
        (root / ".build").mkdir()
        with patch.object(kernels, "ROOT", root), \
                patch.object(kernels, "sources", return_value=({}, {})), \
                patch.object(kernels.bootstrap, "SOURCES", {}):
            before = kernels.snapshot()
            (root / ".build/vela").write_text("driver")
            with self.assertRaisesRegex(ValueError, "changed during the build: vela$"):
                kernels.require_unchanged(before, kernels.snapshot())

    def test_edit_during_the_build_stops_the_run(self):
        work = folder(self)
        source = work / "driver.c"
        source.write_text("before")
        (work / "vela-core").write_text("tool")

        def edit(tmp):
            source.write_text("after")
            return []

        with patch.object(kernels, "sources", return_value=({"driver.c": source}, {})), \
                patch.object(kernels.bootstrap, "BIN", work), \
                patch.object(kernels.bootstrap, "SOURCES", {"vela-core": []}), \
                patch.object(kernels.bootstrap, "prepare"), \
                patch.object(kernels, "require_standalone"), \
                patch.object(kernels, "build", side_effect=edit), \
                patch.object(kernels, "verify_vela") as verify, \
                patch.object(sys, "argv", ["kernels.py", "--check"]), \
                patch.dict(os.environ), \
                self.assertRaisesRegex(ValueError, "changed during the build: driver.c"):
            kernels.main()
        verify.assert_not_called()

    def test_sources_cover_the_whole_path(self):
        bench, tools = kernels.sources()
        self.assertLessEqual(ARCHIVE["environment"]["source_sha256"].keys(), bench.keys())
        self.assertIn("darwin/kernels.py", bench)
        core = "packages/vela/bootstrap/core/"
        for name in ("tools/darwin/assembly.py", "tools/darwin/bench_tools.py", "tools/darwin/utf8.s",
                     "tools/darwin/abi.s", "tools/darwin/services.s", "tools/darwin/host.s",
                     "tools/darwin/main.vel", "tools/darwin/assembly.vel", "tools/darwin/bootstrap.sh",
                     "packages/vela/bootstrap/seed/darwin-arm64/runtime.s.gz",
                     "tools/darwin/bench_object.py", core + "hosted.sh", core + "kernel.s",
                     core + "compiler.vel", core + "optimize.vel"):
            self.assertIn(name, tools)
        self.assertFalse([name for name in tools if "test" in name])


class Plan(unittest.TestCase):
    def test_uses_the_shared_runner(self):
        self.assertEqual(Path(RUN.__file__), BENCH / "run.py")
        self.assertEqual((len(KERNELS), RUN.PREFLIGHT, RUN.ROUNDS, RUN.MARGIN, RUN.ALPHA),
                         (13, 819, 24, 0.03, 0.05 / 26))

    def test_edge_cases_come_from_the_driver(self):
        pairs, steps = kernels.edge_cases()
        self.assertEqual((len(pairs), pairs[0], pairs[-1]), (63, (0, 0), (65537, (1 << 64) - 1)))
        self.assertEqual((tuple(steps), steps["fib"], steps["packets"]), (KERNELS, 8000000, 1048576))
        with patch.object(RUN, "PREFLIGHT", 818), self.assertRaisesRegex(ValueError, "no longer matches"):
            kernels.edge_cases()

    def test_timed_inputs_match_an_archived_run(self):
        _, steps = kernels.edge_cases()
        for name in KERNELS:
            samples = ARCHIVE["cases"][name]["samples"]
            self.assertEqual(kernels.timed_cases(steps[name])[1:], [(s["steps"], s["seed"]) for s in samples])

    def test_report_keeps_losses_and_ties(self):
        cases = RUN.summarize(driver_output({"fib": 200, "heap": 100}))
        report = kernels.summary({"architecture": "x86_64", "os": "Linux stand-in"}, cases)
        self.assertEqual(list(report), list(ARCHIVE))
        self.assertEqual(list(report["cases"]["fib"]), list(ARCHIVE["cases"]["fib"]))
        self.assertEqual(list(report["cases"]["fib"]["samples"][0]),
                         list(ARCHIVE["cases"]["fib"]["samples"][0]))
        self.assertIs(report["strict_pass"], False)
        with contextlib.redirect_stdout(io.StringIO()) as shown:
            RUN.display(report)
        self.assertIn("gate FAIL", shown.getvalue())
        # The stand-in host gets past the only check that names a platform.
        path = folder(self) / "report.json"
        path.write_text(json.dumps(report))
        replay = subprocess.run([sys.executable, "-B", BENCH / "replay_native.py", path],
                                capture_output=True, text=True)
        self.assertEqual(replay.returncode, 0, replay.stderr)
        rows = {line.split()[0]: line.split()[1:] for line in replay.stdout.splitlines()[2:-1]}
        self.assertEqual(rows["fib"], ["loss", "loss"])
        self.assertEqual(rows["heap"], ["inconclusive", "inconclusive"])
        self.assertEqual(rows["lcg"], ["win", "win"])
        self.assertIn("11/13", replay.stdout)
        self.assertIs(kernels.summary({}, RUN.summarize(driver_output({})))["strict_pass"], True)

    def test_incomplete_output_is_refused(self):
        good = driver_output({}).splitlines()
        for lines in ([], good[:-1], good[1:], ["verified,818", *good[1:]], good + [good[-1]],
                      [*good[:-1], good[-1].replace(",50,", ",0,")]):
            with self.assertRaises(ValueError):
                RUN.summarize("\n".join(lines))


# Workers for the probe that behave like the references, with chosen faults.
FAULTS = r"""
#define main unused_main
#include "driver.c"
#undef main
static int trapped, shared;
static int fault(const char *name) { const char *on = getenv("FAULT"); return on && !strcmp(on, name); }
int32_t blood_last_trap_code(void) { return trapped; }
#define PLAIN(lang, name) u64 lang##_##name(u64 n, u64 seed) { return ref_##name(n, seed); }
#define ALL(name) PLAIN(vela, name) PLAIN(blood, name) PLAIN(rust, name)
ALL(remainder) ALL(hailstone) ALL(strings) ALL(structs) ALL(modules) ALL(signed) ALL(counts)
PLAIN(blood, fib) PLAIN(rust, fib) PLAIN(vela, lcg) PLAIN(blood, lcg) PLAIN(blood, heap)
PLAIN(rust, heap) PLAIN(vela, smooth) PLAIN(rust, smooth) PLAIN(blood, window)
PLAIN(rust, window) PLAIN(blood, packets) PLAIN(rust, packets)
u64 vela_fib(u64 n, u64 seed) {
    shared = 1;
    return ref_fib(n, seed) + (fault("mixed") && n == 7 && seed < 2);
}
u64 vela_heap(u64 n, u64 seed) {
    if (fault("mixed") && n == 997 && seed == 3) __builtin_trap();
    return ref_heap(n, seed);
}
u64 rust_lcg(u64 n, u64 seed) {
    if (fault("mixed") && n == 31 && seed == 0) { fputs("index out of bounds\nmore\n", stderr); exit(9); }
    return ref_lcg(n, seed);
}
u64 blood_smooth(u64 n, u64 seed) {
    if (fault("mixed") && n == 64 && seed == 1) { trapped = 7; return 0; }
    return ref_smooth(n, seed);
}
u64 vela_window(u64 n, u64 seed) {
    while (fault("hang") && n == 65537 && seed == 3) __asm__ volatile("");
    return ref_window(n, seed);
}
u64 vela_packets(u64 n, u64 seed) {
    return ref_packets(n, seed) + (fault("shared") && shared && n == 0 && seed == 0);
}
"""


@unittest.skipUnless(NATIVE, "requires native Apple Silicon")
class Probe(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        work = Path(temp.name)
        declared = [f"uint64_t blood_{name}(uint64_t n, uint64_t seed);" for name in KERNELS]
        (work / "blood.h").write_text("\n".join(
            ["#include <stdint.h>", *declared, "int32_t blood_last_trap_code(void);", ""]))
        (work / "faults.c").write_text(FAULTS)
        cls.binary = work / "probe"
        subprocess.run(["clang", "-O1", "-std=c11", "-I", work, "-I", BENCH, work / "faults.c",
                        BENCH / "darwin/kernels_probe.c", "-o", cls.binary], check=True)

    def diagnose(self, fault, **options):
        with patch.dict(os.environ, FAULT=fault):
            return kernels.diagnose(self.binary, **options)

    def test_lists_every_failure(self):
        failures, count = self.diagnose("mixed", timed=False)
        self.assertEqual(count, 3 * RUN.PREFLIGHT)
        self.assertEqual(failures, [
            "vela_fib(7, 0) returned 14, expected 13",
            "vela_fib(7, 1) returned 22, expected 21",
            "rust_lcg(31, 0) exited with status 9. index out of bounds",
            "vela_heap(997, 3) stopped with SIGTRAP",
            "blood_smooth(64, 1) trapped with code 7",
        ])

    def test_clean_run_covers_the_timed_inputs(self):
        failures, count = self.diagnose("", timed=True)
        self.assertEqual(failures, [])
        # Isolated edge and timed cases, then one shared pass over the edges.
        self.assertEqual(count, 39 * (63 + 25) + 3 * RUN.PREFLIGHT)

    def test_hang_and_shared_state(self):
        with patch.object(kernels, "LIMIT", 1):
            failures, _ = self.diagnose("hang", timed=False)
        self.assertEqual(failures, ["vela_window(65537, 3) did not finish within 1 s",
                                    "vela_window skipped 3 later cases after the timeout"])
        failures, _ = self.diagnose("shared", timed=False)
        self.assertEqual(failures, ["vela_packets(0, 0) returned 1, expected 0, "
                                    "only after earlier kernels in the same process"])

    def test_unknown_request(self):
        for request in (("fib", "php", 1, 1), ("sort", "vela", 1, 1)):
            with self.assertRaisesRegex(ValueError, "could not run"):
                kernels.attempt(self.binary, [request])

    def test_failed_race_reports_the_cases(self):
        error = subprocess.CalledProcessError(-5, "race")
        for check in (True, False):
            with patch.object(RUN, "run", side_effect=error), \
                    patch.object(kernels, "probe", return_value=["vela_heap(997, 3) stopped"]) as probe, \
                    contextlib.redirect_stderr(io.StringIO()), \
                    self.assertRaisesRegex(ValueError, "lists 1 failures"):
                kernels.race(Path(), [], check=check)
            self.assertIs(probe.call_args.kwargs["timed"], not check)


@unittest.skipUnless(NATIVE, "requires native Apple Silicon")
class Build(unittest.TestCase):
    """Build the real race once. Every test tampers with a copy."""

    @classmethod
    def setUpClass(cls):
        settings = patch.dict(os.environ, {**CLEAN, "VELA_DRIVER": "self-hosted"}, clear=True)
        settings.start()
        cls.addClassCleanup(settings.stop)
        kernels.add_rival_tools()
        missing = [name for name in ("rustc", "blood") if not shutil.which(name)]
        if missing:
            raise unittest.SkipTest("missing " + ", ".join(missing))
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name).resolve()
        cls.tmp, cls.before, cls.flags = cls.make("first")

    @classmethod
    def make(cls, name):
        tmp = cls.root / name
        (tmp / "tools").mkdir(parents=True)
        kernels.bootstrap.prepare(tmp / "tools")
        before = kernels.snapshot()
        flags = kernels.build(tmp)
        kernels.require_unchanged(before, kernels.snapshot())
        return tmp, before, flags

    def copy(self):
        work = folder(self)
        for name in ("vela.o", "vela.s", "vela.json", "race", "race.map"):
            shutil.copy2(self.tmp / name, work / name)
        (work / "tools").symlink_to(self.tmp / "tools")
        return work

    def refuse(self, message, work, before=None):
        with self.assertRaisesRegex(ValueError, message):
            kernels.verify_vela(work, before or self.before)

    def edit_record(self, work, **values):
        path = work / "vela.json"
        path.write_text(json.dumps({**json.loads(path.read_text()), **values}))

    def test_accepts_the_real_build(self):
        kernels.verify_vela(self.copy(), self.before)

    def test_refuses_an_altered_record(self):
        for key, value in (("vela_driver", "reference"), ("source", "bench/other.vel"),
                           ("source_sha256", "0"), ("exports", []), ("vela_tools_sha256", {})):
            work = self.copy()
            self.edit_record(work, **{key: value})
            self.refuse("unexpected " + key, work)
        before = copy.deepcopy(self.before)
        before["vela_tools_sha256"]["vela-core"] = "0"
        self.refuse("unexpected vela_tools_sha256", self.copy(), before)

    def test_refuses_a_listing_from_elsewhere(self):
        # The reference compiler prints _vela_fib without the user_9600_ label.
        for old, new, message in (("user_9600_vela_fib:", "_vela_fib:", "standalone labels for vela_fib"),
                                  ("\n", "\n// edited\n", "do not reproduce the listing")):
            work = self.copy()
            listing = work / "vela.s"
            listing.write_text(listing.read_text().replace(old, new, 1))
            self.refuse("does not match its provenance record", work)
            self.edit_record(work, listing_sha256=kernels.digest(listing))
            self.refuse(message, work)

    def test_refuses_another_vela_object_in_the_race(self):
        work = self.copy()
        text = (work / "race.map").read_text(errors="replace")
        moved = re.sub(r"\[\s*\d+\] _vela_fib$", "[  0] _vela_fib", text, flags=re.M)
        self.assertNotEqual(moved, text)
        (work / "race.map").write_text(moved)
        self.refuse("vela_fib was not linked from vela.o", work)
        # Aliases to the Rust kernels give correct answers from the wrong worker.
        other = work / "alias.s"
        other.write_text(".text\n" + "".join(
            f".globl _vela_{name}\n_vela_{name}: b _rust_{name}\nuser_9600_vela_{name}: nop\n"
            for name in KERNELS))
        subprocess.run(["clang", "-std=c11", "-I", self.tmp, BENCH / "driver.c", other,
                        self.tmp / "librust.a", self.tmp / "libblood.a", "-o", work / "race"], check=True)
        self.refuse("does not contain the Vela object", work)

    def test_environment_record(self):
        env = kernels.environment(self.tmp, self.before, self.flags)
        self.assertEqual((env["vela_driver"], env["architecture"]), ("self-hosted", "arm64"))
        self.assertLessEqual(ARCHIVE["environment"].keys() - {"cc", "runtime_flags"}, env.keys())
        for key, name in (("binary_sha256", "race"), ("vela_object_sha256", "vela.o"),
                          ("rust_library_sha256", "librust.a"), ("blood_library_sha256", "libblood.a"),
                          ("vela_assembly_sha256", "vela.s")):
            self.assertEqual(env[key], kernels.digest(self.tmp / name))
        self.assertEqual(env["vela_provenance"]["vela_tools_sha256"], env["vela_tools_sha256"])
        leaked = {**env, "cc": str(self.tmp / "race")}
        with patch.object(RUN, "environment", return_value=leaked), \
                self.assertRaisesRegex(ValueError, "local path"):
            kernels.environment(self.tmp, self.before, self.flags)

    def test_builds_are_reproducible(self):
        # Repeated reports can only be compared when their hashes agree.
        again, before, flags = self.make("second")
        for name in ("vela.o", "librust.a", "libblood.a", "race"):
            self.assertEqual(kernels.digest(self.tmp / name), kernels.digest(again / name), name)
        self.assertEqual(kernels.environment(self.tmp, self.before, self.flags),
                         kernels.environment(again, before, flags))

    def test_crash_in_one_kernel_is_named(self):
        work = self.copy()
        for name in ("blood.h", "librust.a", "libblood.a"):
            (work / name).symlink_to(self.tmp / name)
        broken = work / "broken.s"
        broken.write_text(".text\n_stop: brk #1\n" + "".join(
            f".globl _vela_{name}\n_vela_{name}:\n"
            + ("cmp x0, #997\nb.eq _stop\n" if name == "heap" else "") + f"b _rust_{name}\n"
            for name in KERNELS))
        subprocess.run(["clang", "-c", broken, "-o", work / "vela.o"], check=True)
        subprocess.run(["clang", "-std=c11", "-I", work, BENCH / "driver.c", work / "vela.o",
                        work / "librust.a", work / "libblood.a", "-o", work / "race"], check=True)
        with contextlib.redirect_stdout(io.StringIO()) as shown, \
                contextlib.redirect_stderr(io.StringIO()), \
                self.assertRaisesRegex(ValueError, "lists 7 failures"):
            kernels.race(work, self.flags, check=True)
        lines = shown.getvalue().splitlines()
        self.assertEqual(lines[0], "vela_heap(997, 0) stopped with SIGTRAP")
        self.assertIn("7 failures in 2457 cases", lines[-1])

    def test_check_from_the_command_line(self):
        kept = self.root / "kept"
        reference = ROOT / ".build/vela"
        existed = reference.exists()
        done = cli("--check", "--keep", kept)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.splitlines()[-1], "All 819 edge cases matched in all three languages.")
        self.assertEqual(reference.exists(), existed)
        self.assertEqual({path.name for path in kept.iterdir()},
                         {"vela.s", "vela.json", "vela.o", "librust.a", "libblood.a", "race"})
        self.assertIn("user_9600_vela_fib:", (kept / "vela.s").read_text())


if __name__ == "__main__":
    unittest.main()
