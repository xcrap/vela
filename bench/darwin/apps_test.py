"""Refusal, provenance and report tests, plus Ledger and SQLite app checks."""
import contextlib
import copy
import io
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import apps  # noqa: E402
import apps_cases as cases  # noqa: E402

NATIVE = platform.system() == "Darwin" and platform.machine() == "arm64"
RIVALS = (os.path.expanduser("~/.cargo/bin"), os.path.expanduser("~/Library/Developer/Blood/bin"),
          "/opt/homebrew/opt/lld@22/bin")
SQL = "sqlite.scan requires vx_sql, unavailable in a Vela-only build"


def failed(text):
    return subprocess.CompletedProcess([], 1, "", text + "\n")


def script(folder, name, body):
    path = Path(folder) / name
    path.write_text("#!/bin/sh\n" + body + "\n")
    path.chmod(0o755)
    return path


def sample_report(skipped=None, faster="vela"):
    """A report with invented times, built by the code that writes real ones."""
    names = [name for name in apps.NAMES if name not in (skipped or {})]
    orders = list(apps.suite.permutations(apps.THREE_WAY))
    preflight = dict(textstat=11, ledger=18, manifest=14, balance=10, tokens=14, expenses=17)
    result = {}
    for name in names:
        samples = []
        for i in range(apps.suite.ROUNDS):
            samples.append({"round": i, "order": orders[i % 6], "results": {
                lang: {"cpu_ns": (1000 if lang == faster else 2000) + i, "wall_ns": 3000 + i,
                       "peak_rss_bytes": 4096} for lang in apps.THREE_WAY}})
        built = {"build_wall_ns": 1, "executable_bytes": 1, "sha256": ""}
        case = {"builds": {lang: built for lang in apps.THREE_WAY}, "samples": samples,
                "preflight_cases": preflight[name], "input_bytes": 1, "input_sha256": "", "output": ""}
        for metric in ("cpu_ns", "wall_ns", "peak_rss_bytes"):
            case[metric] = {lang: apps.suite.stats([s["results"][lang][metric] for s in samples])
                            for lang in apps.THREE_WAY}
        times = {lang: [s["results"][lang]["cpu_ns"] for s in samples] for lang in apps.THREE_WAY}
        case["vs"] = {lang: apps.suite.compare(times["vela"], times[lang], alpha=apps.suite.ALPHA)
                      for lang in apps.STRICT}
        result[name] = case
    env = {"architecture": "arm64", "os": "macOS"}
    report = apps.make_report(result, env, apps.NAMES)
    if skipped:
        # Historical reports skipped SQLite. Keep replaying those faithfully.
        report.update(skipped=skipped, strict_pass=False)
    return report


class Refusals(unittest.TestCase):
    def test_overrides(self):
        def refuse(env, system="Darwin", machine="arm64"):
            apps.refuse_overrides(env, system, machine)
        refuse({})
        refuse({"VELA_DRIVER": "self-hosted"})
        for env in ({"VELA_DRIVER": "reference"}, {"VELA_DRIVER": "default"}, {"VELA_DRIVER": ""},
                    {"VELA_STAGE": "0"}, {"VELA_STAGE": "2"}, {"VELA_LINKER": ""},
                    {"VELA_REFERENCE_ARM64": "1"}):
            with self.subTest(env), self.assertRaisesRegex(ValueError, next(iter(env))):
                refuse(env)
        for host in (("Linux", "aarch64"), ("Linux", "x86_64"), ("Darwin", "x86_64")):
            with self.subTest(host), self.assertRaisesRegex(ValueError, "Apple Silicon"):
                refuse({}, *host)

    def test_command_line(self):
        with tempfile.TemporaryDirectory() as folder:
            old = Path(folder) / "old.json"
            old.write_text("keep")
            for args in (["--check", "--strict"], ["--check", "--json", "new.json"], ["--json", str(old)],
                         ["--only", "httpbench"]):
                with self.subTest(args), contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit) as stop:
                        apps.main(args)
                    self.assertEqual(stop.exception.code, 2)
            self.assertEqual(old.read_text(), "keep")

    def test_overrides_stop_the_command(self):
        for name, value in (("VELA_STAGE", "1"), ("VELA_LINKER", "ld"), ("VELA_DRIVER", "reference")):
            with self.subTest(name):
                proc = subprocess.run([sys.executable, "-B", HERE / "apps.py", "--check"], text=True,
                                      env={**os.environ, name: value}, capture_output=True, timeout=30)
                self.assertEqual((proc.returncode, proc.stdout), (1, ""))
                self.assertIn(name if NATIVE else "Apple Silicon", proc.stderr)

    def test_no_rust_for_vela(self):
        with mock.patch.dict(os.environ, {"CARGO_HOME": "x", "VELA_STAGE": "2", "RUSTFLAGS": "y",
                                          "SDKROOT": "sdk"}):
            env = apps.vela_env()
        self.assertEqual(env["VELA_DRIVER"], "self-hosted")
        self.assertEqual(env["SDKROOT"], "sdk")
        self.assertLessEqual(set(env), {"PATH", "HOME", "VELA_DRIVER", "TMPDIR", *apps.SDK_VARIABLES})
        self.assertNotIn(".cargo", env["PATH"])
        with tempfile.TemporaryDirectory() as folder:
            for tool in ("rustc", "cargo", "blood"):
                path = script(folder, tool, "exit 0")
                with self.subTest(tool), self.assertRaisesRegex(ValueError, tool):
                    apps.vela_env(folder + ":" + apps.VELA_PATH)
                path.unlink()


class Builds(unittest.TestCase):
    def build(self, *results, name="balance"):
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(apps, "vela", side_effect=results) as compiler:
            try:
                return apps.standalone_build(name, Path(folder), check=True)
            finally:
                self.calls = [call.args[0] for call in compiler.call_args_list]

    def test_only_the_vela_build_is_replaced(self):
        built = []

        def benchmark(name, work, langs, check):
            for lang in langs:
                apps.suite.build(name, lang, work, check=check)
            print(f"{name} passed 14 inputs per language")
            return None if check else {"samples": []}

        def record(kind):
            return lambda name, *args, check: (built.append((kind, args[0], check)), ("exe", {}))[1]
        with mock.patch.object(apps.suite, "benchmark", benchmark), \
                mock.patch.multiple(apps, standalone_build=record("standalone"),
                                    rival_build=record("shared"), macho=lambda exe: {}):
            case, summary = apps.run_app("manifest", Path("work"), False)
            # The shared module gets its own builder back after each app.
            self.assertIs(apps.suite.build, apps.rival_build)
        apps.suite.build = apps.rival_build
        self.assertEqual(case, {"samples": [], "extended_cases": 0})
        self.assertEqual(summary, "manifest passed 14 inputs per language in vela, blood, rust")
        self.assertEqual(built, [("standalone", Path("work"), False), ("shared", "blood", False),
                                 ("shared", "rust", False)])

    def test_missing_service_is_a_build_error(self):
        for name in ("balance", "expenses"):
            with self.subTest(name), self.assertRaisesRegex(ValueError, "standalone build failed"):
                self.build(failed(SQL), name=name)
            self.assertEqual(self.calls, ["build"])

    def test_only_sqlite_apps_link_system_sqlite(self):
        system = "/usr/lib/libSystem.B.dylib"
        lib = "/usr/lib/libsqlite3.dylib"
        symbols = ("vc_main vc_array vc_read_file vc_print _vela_darwin_syscall user_9600_main "
                   "vx_sql _sqlite3_open_v2").split()
        listing = "vc_main:\nuser_9600_main:\n"
        for sql, libraries, ok in (
                (False, [system], True), (False, [lib, system], False),
                (True, [system], False), (True, [lib, system], True),
                (True, [system, "/usr/lib/libsqlite3.0.dylib"], True),
                (True, [system, "/tmp/libsqlite3.dylib"], False),
                (True, [system, lib, "/tmp/unrelated.dylib"], False)):
            output = ["\n".join(symbols), "exe:\n" + "\n".join(libraries)]
            with self.subTest(sql=sql, libraries=libraries), mock.patch.object(apps, "output", side_effect=output):
                if ok:
                    apps.audit_binary("exe", listing, sqlite=sql)
                else:
                    with self.assertRaisesRegex(ValueError, "unexpected libraries"):
                        apps.audit_binary("exe", listing, sqlite=sql)

    def test_other_failures_are_errors(self):
        for message in ("undefined name total", "error: " + SQL, SQL + "\nvela-core: trap", ""):
            with self.subTest(message), self.assertRaisesRegex(ValueError, "standalone build failed"):
                self.build(failed(message))
            self.assertEqual(self.calls, ["build"])

    def test_errors_hide_folders(self):
        source = apps.ROOT / "apps/x.vel"
        with self.assertRaises(ValueError) as stop:
            self.build(failed(f"{source}:1 bad, {Path.home()}/notes"))
        self.assertIn("<repo>/apps/x.vel", str(stop.exception))
        self.assertNotIn(str(Path.home()), str(stop.exception))

    def test_rival_failure_is_reported_without_folders(self):
        with self.assertRaisesRegex(ValueError, "blood build failed with exit 3\nsee ~/x") as stop:
            with apps.captured("ledger blood build"):
                subprocess.run(["sh", "-c", f"echo 'see {Path.home()}/x' >&2; exit 3"], check=True)
        self.assertNotIn(str(Path.home()), str(stop.exception))

    def main(self, *args, faster="vela"):
        """Exercise all selected builds without collecting timings."""
        ran = []
        reference = sample_report(faster=faster)["cases"]

        def run_app(name, work, check, langs=apps.THREE_WAY):
            ran.append((name, langs))
            return (None if check else reference[name]), f"{name} passed"

        log = io.StringIO()
        with mock.patch.multiple(apps, run_app=run_app, refuse_overrides=mock.DEFAULT,
                                 refresh_tools=lambda: ({}, None), tool_state=lambda: ({}, None),
                                 environment=lambda tools: {"architecture": "arm64"}), \
                mock.patch.dict(os.environ), contextlib.redirect_stdout(log):
            return apps.main(list(args)), log.getvalue(), ran

    def test_full_report_and_checks_include_sqlite(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "report.json"
            status, _, _ = self.main("--strict", "--json", str(path))
            report = json.loads(path.read_text())
        self.assertEqual(status, 0)
        self.assertTrue(report["strict_pass"])
        self.assertEqual(report["skipped"], {})
        self.assertEqual(list(report["cases"]), list(apps.NAMES))
        status, _, ran = self.main("--check")
        self.assertEqual(status, 0)
        self.assertEqual(ran, [(name, apps.THREE_WAY) for name in apps.NAMES])

    def test_strict_depends_on_every_comparison(self):
        self.assertEqual(self.main("--strict", "--only", "ledger")[0], 0)
        self.assertEqual(self.main("--strict", "--only", "ledger", faster="rust")[0], 2)
        for name in ("balance", "expenses"):
            self.assertEqual(self.main("--strict", "--only", name)[0], 0)
            self.assertEqual(self.main("--strict", "--only", name, faster="rust")[0], 2)


class Reports(unittest.TestCase):
    def test_replay(self):
        skipped = {name: {"reason": SQL} for name in ("balance", "expenses")}
        for report in (sample_report(), sample_report(skipped), sample_report(skipped, faster="blood")):
            apps.verify_report(json.loads(json.dumps(report)) | {"languages": apps.THREE_WAY})
        self.assertIs(sample_report()["strict_pass"], True)
        self.assertIs(sample_report(skipped)["strict_pass"], False)

    def test_tampering(self):
        good = sample_report({"balance": {"reason": SQL}})

        def gate(r): r["strict_pass"] = True
        def median(r): r["cases"]["ledger"]["cpu_ns"]["vela"]["median"] -= 1
        def verdict(r): r["cases"]["ledger"]["vs"]["rust"]["verdict"] = "loss"
        def sample(r): r["cases"]["ledger"]["samples"][3]["results"]["rust"]["cpu_ns"] += 9
        def dropped(r): r["cases"]["ledger"]["samples"].pop()
        def order(r): r["cases"]["ledger"]["samples"][0]["order"] = apps.THREE_WAY[::-1]
        def preflight(r): r["cases"]["ledger"]["preflight_cases"] -= 1
        def hidden(r): del r["skipped"]["balance"]
        def threshold(r): r["minimum_fraction"] = 0.01
        def correction(r): r["per_comparison_alpha"] = 0.05
        def folder(r): r["environment"]["os"] = str(Path.home())
        for change in (gate, median, verdict, sample, dropped, order, preflight, hidden, threshold,
                       correction, folder):
            report = copy.deepcopy(good)
            change(report)
            with self.subTest(change.__name__), self.assertRaises(ValueError):
                apps.verify_report(report)

    def test_shared_method_is_unchanged(self):
        bench = apps.load("vela_apps_bench_again", apps.ROOT / "apps/bench.py")
        for name in ("ROUNDS", "ALPHA", "MARGIN", "THREE_WAY", "STRICT", "NAMES", "RUST_FLAGS",
                     "BLOOD_FLAGS", "CARGO_FLAGS"):
            self.assertEqual(getattr(apps.suite, name), getattr(bench, name), name)
        self.assertEqual((bench.ROUNDS, bench.ALPHA), (30, 0.05 / 24))

    def test_linux_replay_does_not_take_this_report(self):
        # replay_native.py is for complete Linux x86-64 suites. Pin why it
        # refuses, so a later change to either side is noticed.
        replay = apps.load("vela_replay_native_test", apps.ROOT / "bench/replay_native.py")
        with self.assertRaisesRegex(ValueError, "inconsistent host"):
            replay.replay(sample_report())
        linux = {"environment": {"architecture": "x86_64", "os": "Linux"}}
        self.assertEqual(replay.replay({**sample_report(), **linux})[0], "apps")
        skipped = sample_report({"balance": {"reason": SQL}})
        with self.assertRaisesRegex(ValueError, "inconsistent applications"):
            replay.replay({**skipped, **linux})


class Oracle(unittest.TestCase):
    """The checks are only as good as the reference and the comparison."""

    def test_answers(self):
        report, limit = cases.report, 2**63
        for data, stdout in ((b"", report(0, 0, 0, 0)), (b"5\n-7\r\n+0", report(3, 1, 1, -2)),
                             (b"9" * 18, report(1, 1, 0, 10**18 - 1))):
            self.assertEqual(cases.ledger(data), (stdout, None))
        for data, line in ((b"\n", 1), (b"1\n\n", 2), (b"1\r", 1), (b"1\r\r\n", 1), (b"1\n2\r3\n", 2),
                           (b"1\n+\n", 2), (b"0" * 19, 1), ("1\n\u0662".encode(), 2)):
            self.assertEqual(cases.ledger(data), (None, f"invalid amount on line {line}"), data)
        for data in (b"1\0", b"1\n\xff", b"\xed\xa0\x80", b"x\n\0"):
            self.assertEqual(cases.ledger(data), (None, cases.TEXT), data)
        nines = [cases.NINES] * 9
        rest = limit - 1 - sum(nines)
        self.assertEqual(cases.ledger(cases.lines(*nines, rest))[0], report(10, 10, 0, limit - 1))
        self.assertEqual(cases.ledger(cases.lines(*nines, rest, 1))[1], "balance overflow on line 11")
        negative = [-n for n in nines]
        self.assertEqual(cases.ledger(cases.lines(*negative, -rest - 1))[0], report(10, 0, 10, -limit))
        self.assertEqual(cases.ledger(cases.lines(*negative, -rest - 1, -1))[1], "balance overflow on line 11")

    def test_agrees_with_shared_reference(self):
        accepted = rejected = 0
        for _, data in cases.ledger_inputs():
            stdout, message = cases.ledger(data)
            if stdout is None:
                rejected += 1
                self.assertRegex(message, r"^(invalid amount|balance overflow) on line \d+$|^expected NUL-free")
            else:
                accepted += 1
                self.assertEqual(stdout, apps.suite.reference("ledger", data))
        self.assertGreater(accepted, 100)
        self.assertGreater(rejected, 900)

    def test_inputs_cover_the_requirements(self):
        inputs = list(cases.ledger_inputs())
        results = [cases.ledger(data) for _, data in inputs]
        nets = {int(out.split()[-1]) for out, _ in results if out}
        self.assertLessEqual({2**63 - 1, -(2**63)}, nets)
        messages = [message for _, message in results if message]
        for kind in ("invalid amount", "balance overflow", cases.TEXT):
            self.assertGreater(sum(m.startswith(kind) for m in messages), 10, kind)
        self.assertGreater(len({m for m in messages if "line" in m}), 20)

    def test_wrong_programs_are_caught(self):
        good = cases.report(1, 1, 0, 1)
        with tempfile.TemporaryDirectory() as folder:
            for name, body, want in (
                ("wrong total", "echo 'entries 1'", (good, None)),
                ("missing exit status", "echo 'invalid amount on line 1' >&2", (None, "invalid amount on line 1")),
                ("wrong line", "echo 'invalid amount on line 2' >&2; exit 1", (None, "invalid amount on line 1")),
                ("partial output", "echo entries; echo 'invalid amount on line 1' >&2; exit 1",
                 (None, "invalid amount on line 1")),
                ("killed", "kill -9 $$", (None, "invalid amount on line 1")),
                ("silent", "exit 1", (None, cases.TEXT)),
            ):
                result = cases.run(script(folder, "program", body))
                for language in ("vela", "rust"):
                    with self.subTest(name, language=language), self.assertRaises(ValueError):
                        cases.expect(language, result, *want, name)


@unittest.skipUnless(NATIVE, "requires native Apple Silicon")
class Native(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(prefix="vela-apps-")
        cls.addClassCleanup(temp.cleanup)
        cls.work = Path(temp.name)
        variables = mock.patch.dict(os.environ, {
            "VELA_DRIVER": "self-hosted", "PATH": os.pathsep.join([os.environ["PATH"], *RIVALS])})
        variables.start()
        cls.addClassCleanup(variables.stop)
        cls.tools = apps.refresh_tools()

    def folder(self, name):
        path = self.work / name
        path.mkdir()
        return path

    def test_standalone_provenance(self):
        first, info = apps.standalone_build("ledger", self.folder("first"), check=True)
        self.assertIsNone(info["build_wall_ns"])
        again = apps.standalone_build("ledger", self.folder("second"), check=True)[1]
        self.assertEqual(info, again, "standalone builds are not reproducible")
        listing = (self.work / "first/vela.s").read_text()
        apps.audit_binary(first, listing)
        with self.assertRaisesRegex(ValueError, "listing"):
            apps.audit_binary(first, ".globl _main\n_main:\n    ret\n")
        # An ordinary native program must not pass for a Vela one.
        source = self.work / "plain.c"
        source.write_text("int main(void) { return 0; }\n")
        subprocess.run(["/usr/bin/clang", source, "-o", self.work / "plain"], check=True)
        with self.assertRaisesRegex(ValueError, "standalone runtime"):
            apps.audit_binary(self.work / "plain", listing)
        # Neither may a Vela program that belongs to a different listing.
        with self.assertRaisesRegex(ValueError, "standalone runtime"):
            apps.audit_binary(first, listing + "\nuser_9600_scan_unknown:\n    ret\n")
        self.assertEqual(apps.tool_state(), self.tools)

    def test_sqlite_fixtures(self):
        # The shared checks use independent totals and inspect every persisted
        # expense. No rival toolchain is needed to exercise the Vela binaries.
        for name, count in (("balance", 10), ("expenses", 17)):
            with self.subTest(name):
                case, summary = apps.run_app(name, self.work / name, True, ("vela",))
                self.assertIsNone(case)
                self.assertEqual(summary, f"{name} passed {count} inputs per language in vela")
        self.assertEqual(apps.tool_state(), self.tools)

    def test_environment(self):
        env = apps.environment(self.tools[0])
        self.assertEqual(env["vela_driver"], "self-hosted")
        self.assertEqual(set(env["vela_tools_sha256"]), set(apps.TOOL_NAMES))
        for digest in (*env["vela_tools_sha256"].values(), env["vela_tools_fingerprint"],
                       env["vela_runtime_sha256"], *env["source_sha256"].values()):
            self.assertRegex(digest, "^[0-9a-f]{64}$")
        sources = set(env["source_sha256"])
        for folder in ("tools/darwin", "packages/vela/bootstrap/core"):
            for path in (apps.ROOT / folder).iterdir():
                if path.suffix in (".s", ".vel", ".c") or folder == "tools/darwin" and path.is_file():
                    self.assertIn(str(path.relative_to(apps.ROOT)), sources)
        self.assertLessEqual({"apps/bench.py", "bench/run.py", "apps/vela-ledger/main.vel",
                              "apps/vela-ledger/main.rs", "apps/vela-ledger/blood/main.blood",
                              "bench/darwin/apps.py", "bench/darwin/apps_cases.py"}, sources)
        text = json.dumps(env)
        self.assertEqual(apps.clean(text), text)
        self.assertIsNone(re.search(r"/Users/|/private/|/var/folders/", text))

    def test_ledger_in_all_languages(self):
        case, summary = apps.run_app("ledger", self.work / "ledger", True)
        self.assertIsNone(case)
        self.assertRegex(summary, r"^ledger passed 18 inputs per language and 1\d\d\d extended inputs "
                                  r"in vela, blood, rust$")
        self.assertEqual(apps.tool_state(), self.tools)


if __name__ == "__main__":
    unittest.main(verbosity=2)
