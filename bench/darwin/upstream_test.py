#!/usr/bin/env python3
"""Refusals, provenance, memory contract and reports of the Darwin BVR runner."""
from contextlib import redirect_stdout, redirect_stderr
import importlib.util
import io
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
RUNNER = HERE / "upstream_rows.py"
# Load by path under a private name, like the runner does with run.py.
spec = importlib.util.spec_from_file_location("darwin_upstream", RUNNER)
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)
bvr = runner.bvr
NATIVE = (platform.system(), platform.machine()) == ("Darwin", "arm64")

# A correct kernel set in C, with one fault selected by the preprocessor.
STUB = r"""
#include <stdint.h>
#include <stdlib.h>
typedef uint64_t u64;
extern u64 c_vec_sum_i64(const u64 *, size_t), c_u64_to_str(const u64 *, size_t), c_vec_index_write(u64);
u64 vela_vec_sum_i64(const u64 *p, size_t n) {
    static const volatile u64 *kept;
    volatile u64 *data = (volatile u64 *)p;
    if (data[-1] != n) exit(70);
    if (FAULT == 1 && n) data[0] = data[0];
    if (FAULT == 2) data[-1] = n;
    if (FAULT == 3) (void)data[n];
    if (FAULT == 4) (void)data[-2];
    if (FAULT == 5) {
        u64 sum = 0;
        for (size_t i = 0; i < n; ++i) if (__builtin_add_overflow(sum, p[i], &sum)) return UINT64_MAX;
        return sum;
    }
    if (FAULT == 6) { if (kept) (void)*kept; if (n) kept = data; }
    return c_vec_sum_i64(p, n);
}
u64 vela_u64_to_str(const u64 *p, size_t n) {
    if (FAULT == 7) (void)*(const volatile u64 *)p;
    return c_u64_to_str(p, n);
}
u64 vela_vec_index_write(u64 n) {
    static u64 v[4096];
    if (FAULT != 8) return c_vec_index_write(n);
    for (u64 i = 0; i < n; ++i) v[(i * 7) & 4095] = i;
    return v[0] ^ v[4095];
}
"""
FAULTS = {1: "outside its borrowed slice", 2: "outside its borrowed slice", 3: "outside its borrowed slice",
          4: "outside its borrowed slice", 5: "vec_sum_i64 on read-only pages: wrong answer",
          6: "outside its borrowed slice", 7: "u64_to_str on read-only pages: touched",
          8: "vec_index_write: wrong answer"}

# Answers every request without computing or timing anything. The costs
# are invented nanoseconds per call in the order Vela, Blood, Rust, C.
WORKER = """#!/usr/bin/env python3
import sys
for line in sys.stdin:
    name, lang, offset, n, answer, calls = line.split()
    ns = int(calls) * COSTS[int(lang)]
    print(ns, ns and ns + 1, flush=True)
"""


def clean(**extra):
    env = {k: v for k, v in os.environ.items() if not k.startswith("VELA_")}
    return {**env, **extra}


def command(*args, **env):
    return subprocess.run([sys.executable, "-B", RUNNER, *args], env=clean(**env), text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)


class Refusals(unittest.TestCase):
    def refuse(self, env, host=("Darwin", "arm64")):
        with patch.dict(os.environ, clean(**env), clear=True), \
                patch.object(platform, "system", return_value=host[0]), \
                patch.object(platform, "machine", return_value=host[1]):
            runner.refuse()

    def test_accepts_only_the_standalone_driver(self):
        self.refuse({})
        self.refuse({"VELA_DRIVER": "self-hosted"})
        for driver in ("reference", "default", "", "SELF-HOSTED"):
            with self.assertRaisesRegex(ValueError, "VELA_DRIVER"):
                self.refuse({"VELA_DRIVER": driver})

    def test_rejects_overrides_even_when_they_look_harmless(self):
        for name in ("VELA_STAGE", "VELA_LINKER", "VELA_REFERENCE_ARM64"):
            for value in ("0", "", "2"):
                with self.assertRaisesRegex(ValueError, name):
                    self.refuse({name: value})

    def test_rejects_other_hosts_and_rosetta(self):
        for host in (("Linux", "x86_64"), ("Linux", "aarch64"), ("Darwin", "x86_64")):
            with self.assertRaisesRegex(ValueError, "native Darwin arm64"):
                self.refuse({}, host)

    @unittest.skipUnless(NATIVE, "needs Apple Silicon")
    def test_command_line_stops_before_any_build(self):
        with tempfile.TemporaryDirectory() as temp:
            report = Path(temp) / "new.json"
            for env in ({"VELA_DRIVER": "reference"}, {"VELA_STAGE": "2"}, {"VELA_LINKER": "x"}):
                result = command("--check", "--json", report, **env)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn("BVR failed: " + next(iter(env)), result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertFalse(report.exists())
            report.write_text("kept")
            for path, text in ((report, "preserve prior results"),
                               (Path(temp) / "missing/new.json", "does not exist")):
                result = command("--check", "--json", path)
                self.assertEqual(result.returncode, 2)
                self.assertIn(text, result.stderr)
            self.assertEqual(report.read_text(), "kept")


@unittest.skipUnless(NATIVE, "needs Apple Silicon")
class Builds(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        env = patch.dict(os.environ, clean(), clear=True)
        env.start()
        self.addCleanup(env.stop)

    def test_failed_build_never_reaches_another_compiler(self):
        source = self.tmp / "broken.vel"
        source.write_text("fn vela_vec_sum_i64(data: u64[]) -> u64 { return missing }\n")
        with patch.object(runner, "KERNELS", source), patch.object(bvr, "run") as run, \
                redirect_stderr(io.StringIO()):
            with self.assertRaises(subprocess.CalledProcessError) as raised:
                runner.build(self.tmp)
        # run() starts the rivals and could start the reference driver.
        run.assert_not_called()
        self.assertIn("hosted.sh", " ".join(map(str, raised.exception.cmd)))
        self.assertEqual([p.name for p in self.tmp.iterdir()], ["broken.vel"])

    def test_failed_build_leaves_no_report(self):
        report = self.tmp / "new.json"
        failure = subprocess.CalledProcessError(1, ["hosted.sh"])
        with patch.object(runner.bench_object, "standalone_object", side_effect=failure), \
                patch.object(sys, "argv", ["upstream_rows.py", "--check", "--json", str(report)]):
            with self.assertRaises(subprocess.CalledProcessError):
                runner.main()
        self.assertFalse(report.exists())

    def test_provenance_must_describe_the_linked_object(self):
        obj = self.tmp / "decimal.o"
        inputs, record = runner.vela_object(runner.DECIMAL, obj, runner.DECIMAL_EXPORTS)
        self.assertEqual(inputs[0], obj)
        self.assertEqual(record["vela_driver"], "self-hosted")
        self.assertEqual(record["object_sha256"], runner.sha256(obj))
        with patch.object(runner.bench_object, "standalone_object", return_value=inputs):
            for key in ("vela_driver", "source", "source_sha256", "listing_sha256", "object_sha256",
                        "exports", "vela_tools_sha256"):
                with patch.object(runner.bench_object, "provenance", return_value={**record, key: "other"}):
                    with self.assertRaisesRegex(ValueError, "provenance: " + key):
                        runner.vela_object(runner.DECIMAL, obj, runner.DECIMAL_EXPORTS)
            # The adapter itself notices a changed object.
            obj.write_bytes(obj.read_bytes() + b"\0")
            with self.assertRaisesRegex(ValueError, "provenance record"):
                runner.vela_object(runner.DECIMAL, obj, runner.DECIMAL_EXPORTS)

    def test_source_hashes_cover_the_runtime_and_adapter(self):
        hashes = runner.sources()
        for name in ("run.py", "../run.py", "driver.c", "kernels.vel", "kernels.rs", "blood/main.blood",
                     "../darwin/upstream_rows.py", "../darwin/upstream_probe.c",
                     "../../tools/darwin/bench_object.py", "../../tools/darwin/bench_entry.s",
                     "../../tools/darwin/abi.s", "../../packages/vela/bootstrap/core/kernel.s",
                     "../../packages/vela/bootstrap/core/arena.s"):
            self.assertRegex(hashes[name], "^[0-9a-f]{64}$", name)
        self.assertFalse([name for name in hashes if name.startswith("/") or "test" in name])

    def test_local_paths_are_refused(self):
        runner.private({"vela": "vela 0.9.0"}, self.tmp)
        for folder in (runner.ROOT, self.tmp, Path.home()):
            with self.assertRaisesRegex(ValueError, "local path"):
                runner.private({"flags": ["-I", folder / "x"]}, self.tmp)

    def stub(self, fault):
        source, program = self.tmp / "stub.c", self.tmp / f"stub-{fault}"
        source.write_text(STUB)
        subprocess.run(["/usr/bin/clang", "-std=c11", "-O1", f"-DFAULT={fault}", source,
                        runner.UPSTREAM / "kernels.c", HERE / "upstream_probe.c", "-o", program], check=True)
        return subprocess.run([program], text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def test_array_probe_finds_each_kind_of_fault(self):
        good = self.stub(0)
        self.assertEqual((good.returncode, good.stderr), (0, ""))
        self.assertGreater(int(good.stdout), 10_000)
        for fault, message in FAULTS.items():
            with self.subTest(fault=fault):
                result = self.stub(fault)
                self.assertEqual((result.returncode, result.stdout), (1, ""), result.stderr)
                self.assertIn(message, result.stderr)

    def test_array_probe_accepts_the_vela_object(self):
        inputs, _ = runner.vela_object(runner.KERNELS, self.tmp / "vela.o", runner.EXPORTS)
        self.assertGreater(runner.probe_arrays(self.tmp, inputs), 10_000)

    def test_decimal_probe_finds_one_wrong_middle_digit(self):
        values = runner.decimal_values()
        self.assertGreater(len(values), 300_000)
        self.assertEqual({len(str(x)) for x in values}, set(range(1, 21)))
        self.assertEqual(runner.probe_decimal(self.tmp), len(values))
        # Both helpers copy pairs of digits from one table. Damage the tens
        # digit of 37. No program is signed yet, so the object stays valid.
        obj = self.tmp / "decimal.o"
        data = obj.read_bytes()
        table = b"".join(b"%02d" % n for n in range(100))
        self.assertEqual(data.count(table), 1)
        at = data.index(table) + 2 * 37
        obj.write_bytes(data[:at] + b"4" + data[at + 1:])
        with patch.object(runner, "vela_object", return_value=([obj], None)), \
                patch.object(subprocess, "run", side_effect=quiet(subprocess.run)):
            with self.assertRaises(subprocess.CalledProcessError):
                runner.probe_decimal(self.tmp)
        result = subprocess.run([self.tmp / "decimal", self.tmp / "decimal.bin"], text=True,
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        self.assertIn("text in a stack slot is wrong", result.stderr)


def quiet(run):
    return lambda *args, **options: run(*args, **{"stderr": subprocess.DEVNULL, **options})


class Reports(unittest.TestCase):
    def report(self, costs, *options):
        """Run the original main() with a worker that only invents timings."""
        checksums = dict(line.split() for line in (runner.UPSTREAM / "sums.tsv").read_text().splitlines())
        golden = {name: int(value) for name, value in checksums.items()}

        def build(tmp, native_only):
            self.assertTrue(native_only)
            (tmp / "native").write_text(WORKER.replace("COSTS", repr(costs)))
            (tmp / "native").chmod(0o755)
            return {"vela_driver": "self-hosted"}

        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, clean(), clear=True), \
                patch.object(runner, "build", build), patch.object(runner, "refuse"), \
                patch.object(bvr, "build", bvr.build), \
                patch.object(bvr, "fixtures", return_value=[(0, bvr.N, golden)] * 16), \
                patch.object(sys, "argv", ["upstream_rows.py", "--json", temp + "/new.json", *options]), \
                redirect_stdout(io.StringIO()) as output:
            status = runner.main()
            path = Path(temp) / "new.json"
            # The audit code checks the plan, medians, sign tests and verdicts.
            # It runs apart from this process, where run and upstream are taken.
            audit = subprocess.run(
                [sys.executable, "-B", "-c", "import json, sys; sys.path.insert(0, sys.argv[1]);"
                 "import replay_native as r; print(sorted(r.upstream(json.load(open(sys.argv[2])))[1].values()))",
                 runner.BENCH, path], text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            return status, json.loads(path.read_text()), output.getvalue(), audit

    def test_wins_pass_the_original_audit(self):
        status, report, output, audit = self.report((2_000_000, 3_000_000, 4_000_000, 1_000_000), "--strict")
        self.assertEqual(status, 0)
        self.assertIs(report["strict_pass"], True)
        self.assertEqual((audit.returncode, audit.stdout), (0, str(["win"] * 6) + "\n"), audit.stderr)
        self.assertEqual((report["rounds"], report["preflight_cases"], report["minimum_fraction"],
                          report["per_comparison_alpha"]), (24, 48, 0.03, 0.05 / 6))
        self.assertEqual(report["clocks"], {"native": "thread CPU"})
        self.assertIn("Strict performance gate PASS", output)

    def test_one_loss_fails_the_strict_gate(self):
        costs = (2_000_000, 3_000_000, 1_500_000, 1_000_000)
        status, report, output, audit = self.report(costs, "--strict")
        self.assertEqual(status, 2)
        self.assertIs(report["strict_pass"], False)
        self.assertEqual(audit.stdout, str(["loss"] * 3 + ["win"] * 3) + "\n", audit.stderr)
        self.assertIn("Strict performance gate FAIL", output)
        # Without --strict the same losses are reported and the run succeeds.
        self.assertEqual(self.report(costs)[0], 0)


@unittest.skipUnless(NATIVE, "needs Apple Silicon")
class Check(unittest.TestCase):
    def test_check_is_complete_and_reproducible(self):
        reports = []
        with tempfile.TemporaryDirectory() as temp:
            for name in ("one.json", "two.json"):
                path = Path(temp) / name
                result = command("--check", "--json", path, VELA_DRIVER="self-hosted")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("All 48 cases matched in all 4 languages", result.stdout)
                self.assertNotIn("Median CPU", result.stdout)
                text = path.read_text() + result.stdout
                for private in (str(runner.ROOT), str(Path.home()), "/Users/", "/private/", "/var/"):
                    self.assertNotIn(private, text)
                reports.append(json.loads(path.read_text()))
        one, two = reports
        # Repeated runs are only comparable when every build hash agrees.
        self.assertEqual(one["environment"], two["environment"])
        self.assertEqual((one["cases"], one["rounds"], one["strict_pass"]), ({}, 0, None))
        env = one["environment"]
        self.assertEqual(env["vela_driver"], "self-hosted")
        self.assertEqual(set(env["vela_tools_sha256"]), {"vela-core", "vela-bundle", "vela-optimize"})
        self.assertEqual(env["vela_object"]["exports"], runner.EXPORTS)
        for value in (env["binary_sha256"], env["rust_library_sha256"], env["blood_library_sha256"],
                      env["vela_object"]["object_sha256"]):
            self.assertRegex(value, "^[0-9a-f]{64}$")


if __name__ == "__main__":
    unittest.main(verbosity=2)
