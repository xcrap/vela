"""Tests for compare.py with tiny programs instead of the real comparisons.
Run with python3.12 -B bench/io/test_compare.py."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import compare  # noqa: E402
import harness  # noqa: E402
import verdict  # noqa: E402

PY = str(Path(sys.executable).resolve())
CASES = """
import os
from harness import Case
def build(ctx): pass
def program(text, *rest): return [%r, "-c", text, *rest]
def cases(ctx):
    log = str(ctx.work / "log")
    note = "import sys; open(sys.argv[2], 'a').write(sys.argv[1] + chr(10)); print(5)"
    for i in range(6):
        yield Case(f"case {i}", {n: program(note, f"{i} {n}", log) for n in ("vela", "rust x", "blood")}, b"5\\n", native=("vela", "rust x", "blood"))
""" % PY
# Runs compare.py's main with this folder's cases and lock.
DRIVER = """
import os, sys, pathlib
sys.path.insert(0, sys.argv[1])
import compare, harness
here = pathlib.Path(sys.argv[2])
harness.HERE, harness.LOCK, compare.ROOT = here, str(here / "lock"), here
harness.HERE.joinpath(".build").mkdir(exist_ok=True)
harness.priority = lambda: {"nice": int(os.environ.get("TEST_NICE", 0))}
harness.driver = lambda *_: {"setting": os.environ.get("TEST_DRIVER", "default"), "stage": "0", "help": "vela 1 · standalone compiler", "programs": {}}
compare.OUT = here / "results"
compare.SECTIONS = {"one": ("One", "tiny", lambda n: n < "case 4"), "two": ("Two", "tiny", lambda n: n >= "case 4")}
compare.RIVALS = {"one": ("rust", "blood"), "two": ("rust", "blood")}
sys.argv = ["compare.py", *sys.argv[3:]]
sys.exit(compare.main())
"""


def row(ours, theirs, area="one", case="a", names=("vela", "rust"), turn=0, load=1.0):
    """A row as compare.py saves it, from CPU times in milliseconds."""
    turns = verdict.orders(names)
    rounds = len(ours)
    runs = {names[0]: ours, names[1]: theirs}
    samples = {n: [{"wall_ns": int(t * 1e6), "cpu_ns": int(t * 1e6), "max_rss": 1} for t in times] for n, times in runs.items()}
    return {"case": case, "bytes": 0, "native": list(names), "answers": {n: "5" for n in names}, "commands": {n: [n] for n in names},
            "order": turns * (rounds // len(turns)), "samples": compare.columns(samples), "loads": [load] * rounds,
            "holds": [{"id": h, "rounds": list(r), "waited_s": 0, "held_s": 1.0, "load": load, "load_after": load}
                      for h, r in enumerate((range(rounds // 2), range(rounds // 2, rounds)))],
            "programs": {n: {"bytes": 1, "sha256": n} for n in names}, "inputs": {}}


COMPILER = {"setting": "default", "stage": "0", "help": "vela 1 · standalone compiler", "programs": {"vela-core": {"bytes": 1, "sha256": "d0"}}}


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.out = Path(self.dir.name).resolve()

    def write(self, first, second, **changes):
        """Raw files of two passes over one section, each a list of rows."""
        top = {"schema": 7, "scale": "full", "rounds": 24, "rule": verdict.RULE, "section": "one",
               "checkout": {"path": "VELA", "commit": "c0", "modified": [], "vela": "vela 1", "driver": COMPILER},
               "host": {"cores": 14, "fast_cores": 10, "cpu": "M", "macos": "1", "power": "AC", "priority": {"nice": 0}, "tools": {"rustc": "1"}}}
        for turn, rows in enumerate((first, second), 1):
            report = dict(json.loads(json.dumps(top)), complete=True, planned=[r["case"] for r in rows], failures=[], rows=rows, **{"pass": turn})
            report.update(changes if turn == 2 else {})
            compare.save(self.out / "raw" / f"pass-{turn}" / "one.json", report)

    def gathered(self):
        with mock.patch.object(compare, "SECTIONS", {"one": ("One", "tiny", None)}):
            report, wrong = compare.gathered(self.out)
            return report, wrong, compare.summary(report, wrong, [["GNU grep", "No comparison."]])


FAST, SLOW = [1 + i % 5 / 1000 for i in range(24)], [2 + i % 5 / 1000 for i in range(24)]


class Workers(unittest.TestCase):
    def test_only_the_default_can_win_outside_scale_rows(self):
        batch = harness.load("batch")
        with tempfile.TemporaryDirectory() as work, mock.patch.object(batch, "performance_cores", return_value=10):
            ctx = harness.Context(work, "small")
            # A single file is enough to check which worker counts get timed.
            folder = ctx.data / "batch/small/mixed"
            folder.mkdir(parents=True)
            path = folder / "data.txt"
            path.write_bytes(b"a" * 4096)
            listing = ctx.data / "list"
            listing.write_text(str(path) + "\n")
            lists = dict.fromkeys(("few", "tiny", "mixed", "large"), listing)
            with mock.patch.object(batch, "fixtures", return_value=lists):
                cases = batch.cases(ctx)
        for case in cases:
            with self.subTest(case=case.name):
                if case.name.startswith("scale "):
                    self.assertEqual({cmd[-1] for cmd in case.commands.values()}, {int(case.name.split()[-1])})
                    continue
                self.assertEqual(case.commands["vela"][-1], 0)
                self.assertEqual(case.commands["vela per core"][-1], 10)
                ours = {name for name in case.commands if name.startswith("vela")}
                self.assertEqual(ours - compare.OPTIONS, {"vela"})
                if case.name in ("hash tiny", "hash mixed", "copy tiny"):
                    for rival in ("rust", "blood"):
                        counts = {int(cmd[3]) for name, cmd in case.commands.items() if name.startswith(rival)}
                        self.assertTrue({4, 6, 10} <= counts)


class Verdicts(Base):
    def verdicts(self, first, second):
        self.write([row(*first)], [row(*second)])
        report, wrong, text = self.gathered()
        self.assertEqual(wrong, [])
        entry, = compare.comparisons(report)
        return entry["cpu"]["verdict"], text

    def test_a_win_needs_both_passes(self):
        self.assertEqual(self.verdicts((FAST, SLOW), (FAST, SLOW))[0], "win")
        kind, text = self.verdicts((FAST, SLOW), (SLOW, FAST))
        self.assertEqual(kind, "undecided")
        self.assertIn("| Native programs | 1 undecided | 1 undecided |", text)
        self.assertEqual(self.verdicts((FAST, SLOW), (FAST, FAST))[0], "undecided")

    def test_losses_and_ties_are_reported(self):
        kind, text = self.verdicts((SLOW, FAST), (SLOW, FAST))
        self.assertEqual(kind, "loss")
        losses = text.split("## Losses and undecided rows")[1].split("##")[0]
        self.assertIn("| a | vela | rust |", losses)
        kind, text = self.verdicts((FAST, FAST), (FAST, FAST))
        self.assertEqual(kind, "tie")
        self.assertIn("None.", text)

    def test_two_percent_is_not_a_win(self):
        self.assertEqual(self.verdicts(([t * .98 for t in FAST], FAST), ([t * .98 for t in FAST], FAST))[0], "tie")

    def test_one_program_has_to_beat_every_native_rival(self):
        def entry(ours, kind, verdict, case="a"):
            return {"section": "one", "case": case, "ours": ours, "kind": kind, "cpu": {"verdict": verdict}}
        split = [entry("vela", "native", "win"), entry("vela", "native", "loss"),
                 entry("vela two", "native", "loss"), entry("vela two", "native", "win")]
        self.assertEqual(compare.swept(split, ["native"]), "0 of 1")
        self.assertEqual(compare.standing(split, ["native"]), (0, 1, 1))  # Each program loses somewhere.
        options = [entry("vela", "native", "loss"), *(entry(name, "native", "win") for name in sorted(compare.OPTIONS))]
        self.assertEqual(compare.swept(options, ["native"]), "0 of 1")
        mixed = [entry("vela", "native", "win"), entry("vela", "tool", "tie"), entry("vela", "native", "undecided", "b")]
        self.assertEqual(compare.swept(mixed, ["native"]), "1 of 2")
        self.assertEqual(compare.standing(mixed, ["native"]), (1, 0, 2))
        self.assertEqual(compare.standing(split[:2] + [entry("vela two", "native", "tie")], ["native"]), (0, 0, 1))
        self.assertEqual(compare.swept(mixed, compare.KINDS), "0 of 2")

    def test_long_holds_are_counted(self):
        slow = row(FAST, SLOW)
        slow["holds"][0]["held_s"] = 9.5
        self.write([slow], [row(FAST, SLOW)])
        self.assertIn("at most 9.5 s. Holds over the agreed 8 s: 1.", self.gathered()[2])

    def test_every_section_names_its_rivals(self):
        self.assertEqual(set(compare.RIVALS), set(compare.SECTIONS))

    def test_missing_tools_noise_and_dry_runs_are_named(self):
        self.write([row(FAST, SLOW, load=90.0)], [row(FAST, SLOW)])
        _, wrong, text = self.gathered()
        self.assertEqual(wrong, [])
        self.assertIn("**GNU grep** is not on this Mac", text)
        self.assertIn("win (noisy)", text)
        self.assertIn("| 90 / 1 |", text)
        self.assertNotIn("dry run", text)
        self.write([dict(row(FAST, SLOW))], [row(FAST, SLOW)], scale="small")
        self.assertIn("differs from the rest in scale", self.gathered()[1][0])


class Trust(Base):
    """Raw files that cannot support a summary."""
    def problem(self, *args, **changes):
        self.write(*args, **changes)
        _, wrong, text = self.gathered()
        self.assertIn("Do not quote them", text)
        return " ".join(wrong)

    def test_one_pass_is_not_enough(self):
        self.write([row(FAST, SLOW)], [row(FAST, SLOW)])
        (self.out / "raw/pass-2/one.json").unlink()
        report, wrong, _ = self.gathered()
        self.assertEqual(wrong, ["pass 2 of one did not run"])
        self.assertEqual(compare.comparisons(report)[0]["cpu"]["verdict"], "undecided")

    def test_an_unfinished_section(self):
        self.assertIn("pass 2 of one has 1 of 2 cases", self.problem([row(FAST, SLOW)], [row(FAST, SLOW)], complete=False, planned=["a", "b"]))

    def test_passes_from_different_commits_or_programs(self):
        other = {"path": "VELA", "commit": "c1", "modified": [], "vela": "vela 1", "driver": COMPILER}
        self.assertIn("checkout.commit", self.problem([row(FAST, SLOW)], [row(FAST, SLOW)], checkout=other))
        rebuilt = row(FAST, SLOW)
        rebuilt["programs"]["vela"] = {"bytes": 1, "sha256": "another"}
        self.assertIn("used other programs", self.problem([row(FAST, SLOW)], [rebuilt]))

    def test_a_lowered_priority(self):
        host = {"cores": 14, "fast_cores": 10, "cpu": "M", "macos": "1", "power": "AC", "priority": {"nice": 5}, "tools": {"rustc": "1"}}
        self.assertIn("host.priority.nice", self.problem([row(FAST, SLOW)], [row(FAST, SLOW)], host=host))
        for path in self.out.glob("raw/*/*.json"):  # Both passes, so that they agree.
            path.write_text(path.read_text().replace('"nice": 0', '"nice": 5'))
        _, wrong, text = self.gathered()
        self.assertEqual(wrong, ["everything ran with nice 5"])
        self.assertIn("Do not quote them", text)
        self.assertIn("- Priority of the harness and every program: nice 5", text)

    def test_dropped_rounds(self):
        short = row(FAST, SLOW)
        short["samples"]["vela"] = {k: v[:-1] for k, v in short["samples"]["vela"].items()}
        self.assertIn("missing samples", self.problem([short], [row(FAST, SLOW)]))

    def test_a_program_of_unknown_kind_is_refused(self):
        self.assertEqual(compare.kind("libdeflate", ("vela",)), "library")
        self.assertEqual(compare.kind("ripgrep", ("vela",)), "tool")
        self.assertEqual(compare.kind("blood", ("vela", "blood")), "native")
        with self.assertRaises(compare.Stop):
            compare.kind("mystery", ("vela",))

    def test_paths_of_this_machine_are_not_published(self):
        value = {"a": [f"{compare.ROOT}/x", f"/w/{'data'}"], str(Path.home() / "y"): 1}
        self.assertEqual(compare.scrub(value, Path("/w")), {"a": ["VELA/x", "WORK/data"], "~/y": 1})


class Running(Base):
    """The real command, in a process of its own."""
    def setUp(self):
        super().setUp()
        (self.out / "cases").mkdir()
        (self.out / "cases/tiny.py").write_text(CASES)
        self.log = self.out / ".build/io-compare/small/log"
        self.results = self.out / ".build/out"

    def command(self, action, *rest):
        return [PY, "-B", "-c", DRIVER, str(Path(compare.__file__).parent), str(self.out), action, "--out", str(self.results), "--group", "2", *rest]

    def run_it(self, action="dry", *rest, nice=0, driver="default"):
        done = subprocess.run(self.command(action, *rest), capture_output=True, text=True, timeout=120,
                              env=dict(os.environ, TEST_NICE=str(nice), TEST_DRIVER=driver))
        return done.returncode, done.stdout + done.stderr

    def saved(self):
        return {(p.parent.name, p.stem): json.loads(p.read_text()) for p in self.results.glob("raw/pass-*/*.json")}

    def test_missing_cargo_names_the_setup_command(self):
        cases = self.out / "cases/tiny.py"
        cases.write_text(CASES.replace("def build(ctx): pass", 'def build(ctx): ctx.run("cargo", env={"PATH": ""})'))
        code, text = self.run_it("check", "--scale", "small", "--answers-only")
        self.assertEqual(code, 3, text)
        self.assertIn("missing cargo", text)
        self.assertIn("./tools/measure-io.sh --check", text)
        self.assertNotIn("Traceback", text)

    def test_answers_only_runs_every_case_without_publishing_times(self):
        code, text = self.run_it("check", "--scale", "small", "--answers-only")
        self.assertEqual(code, 0, text)
        self.assertIn("6 cases passed across 2 sections, 0 failed", text)
        self.assertNotIn("round ", text)
        self.assertNotIn("clock time", text)
        self.assertEqual(len(self.log.read_text().splitlines()), 18)
        self.assertFalse(self.results.exists())
        cases = self.out / "cases/tiny.py"
        cases.write_text(CASES.replace('b"5\\n"', 'b"6\\n" if i == 1 else b"5\\n"'))
        code, text = self.run_it("check", "--scale", "small", "--answers-only")
        self.assertEqual(code, 1, text)
        self.assertIn("gave a wrong answer", text)
        self.assertIn("5 cases passed across 2 sections, 1 failed", text)

    def test_runs_everything_twice_and_then_skips_it(self):
        code, text = self.run_it()
        self.assertEqual(code, 0, text)
        saved = self.saved()
        self.assertEqual(sorted(saved), [("pass-1", "one"), ("pass-1", "two"), ("pass-2", "one"), ("pass-2", "two")])
        for report in saved.values():
            self.assertTrue(report["complete"])
            self.assertEqual(sorted(r["case"] for r in report["rows"]), report["planned"])
            for found in report["rows"]:
                self.assertEqual(len(found["loads"]), len(found["order"]))
                self.assertNotIn("versus", found)  # Raw files claim nothing.
        self.assertEqual([r["case"] for r in saved["pass-2", "one"]["rows"]], ["case 3", "case 2", "case 1", "case 0"])
        self.assertIn("This is a dry run", (self.results / "README.md").read_text())
        ran = self.log.read_text()
        self.assertEqual(self.run_it()[0], 0)
        self.assertEqual(self.log.read_text(), ran)
        self.assertEqual(self.run_it("audit"), (0, "consistent\n"))
        (self.results / "notes.json").write_text('{"findings": ["More is less."], "conditions": ["One core was busy."]}')
        self.assertIn("does not follow", self.run_it("audit")[1])
        self.run_it("report")
        for text in ("pass 1.\n\nMore is less.\n\n## By section", "Noted by hand.\n\n- One core was busy.\n"):
            self.assertIn(text, (self.results / "README.md").read_text())
        self.assertEqual(self.run_it("audit"), (0, "consistent\n"))
        page = self.results / "README.md"
        page.write_text(page.read_text().replace("loss", "win").replace("inconclusive", "win"))
        self.assertIn("does not follow", self.run_it("audit")[1])

    def stopped(self, how):
        """Stop a run once it has saved a case, and return what it had saved."""
        run = subprocess.Popen(self.command("dry"), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            end = time.monotonic() + 60
            while sum(len(r["rows"]) for r in self.saved().values()) < 2:
                self.assertIsNone(run.poll())
                self.assertLess(time.monotonic(), end)
                time.sleep(.01)
            run.send_signal(how)
            run.wait(30)
        finally:
            run.kill()
            run.wait()
        before = self.saved()
        self.assertTrue(any(not r["complete"] for r in before.values()) or len(before) < 4)
        return before

    def continues(self, how):
        before = self.stopped(how)
        # The summary of what there is says that it is not finished.
        code, text = self.run_it("report")
        self.assertEqual(code, 1, text)
        self.assertIn("did not run", text)
        code, text = self.run_it()
        self.assertEqual(code, 0, text)
        after = self.saved()
        for key, report in before.items():
            self.assertEqual(after[key]["rows"][:len(report["rows"])], report["rows"])
        self.assertEqual(sum(len(r["rows"]) for r in after.values()), 12)
        self.assertEqual(self.run_it("audit"), (0, "consistent\n"))
        self.assertEqual(list(self.log.parent.glob("timed-*")), [])

    def test_continues_after_a_kill(self):
        self.continues(signal.SIGKILL)

    def test_continues_after_being_told_to_stop(self):
        self.continues(signal.SIGTERM)

    def test_refuses_to_mix_two_runs(self):
        self.stopped(signal.SIGTERM)
        code, text = self.run_it("dry", "--rounds", "9")
        self.assertEqual(code, 3, text)
        self.assertIn("Changed: rounds", text)
        cases = self.out / "cases/tiny.py"
        cases.write_text(cases.read_text().replace('f"case {i}"', 'f"case {i}!"'))
        self.assertIn("the list of cases", self.run_it()[1])

    def test_a_wrong_answer_fails_and_runs_again_later(self):
        cases = self.out / "cases/tiny.py"
        good = cases.read_text()
        cases.write_text(good.replace('b"5\\n"', 'b"5\\n" if i else b"6\\n"'))
        code, text = self.run_it()
        self.assertEqual(code, 1, text)
        self.assertIn("gave a wrong answer", text)
        self.assertEqual(len(self.saved()["pass-1", "one"]["rows"]), 3)
        cases.write_text(good)
        self.assertEqual(self.run_it()[0], 0)
        self.assertEqual(len(self.saved()["pass-1", "one"]["rows"]), 4)

    def test_refuses_another_compiler(self):
        code, text = self.run_it(driver="legacy")
        self.assertEqual(code, 3, text)
        self.assertIn("does not use the standalone compiler", text)
        self.assertEqual(self.saved(), {})

    def test_only_a_dry_run_goes_on_at_a_lowered_priority(self):
        code, text = self.run_it("run", nice=5)
        self.assertEqual(code, 3, text)
        self.assertIn("not timing anything: this process has nice 5", text)
        self.assertEqual(self.saved(), {})
        code, text = self.run_it(nice=5)
        self.assertEqual(code, 0, text)
        self.assertIn("warning: this process has nice 5", text)
        self.assertEqual({r["host"]["priority"]["nice"] for r in self.saved().values()}, {5})
        code, text = self.run_it()
        self.assertEqual(code, 3, text)
        self.assertIn("Changed: host.priority.nice", text)

    def test_a_missing_rival_stops_the_run(self):
        cases = self.out / "cases/tiny.py"
        cases.write_text(cases.read_text().replace('"vela", "rust x", "blood"', '"vela", "rust x"'))
        code, text = self.run_it()
        self.assertEqual(code, 3, text)
        self.assertIn("has no blood program", text)

    def test_two_runs_do_not_share_a_folder(self):
        run = subprocess.Popen(self.command("dry"), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            end = time.monotonic() + 60
            while not self.saved():
                self.assertIsNone(run.poll())
                self.assertLess(time.monotonic(), end)
                time.sleep(.01)
            self.assertIn("another run", self.run_it()[1])
        finally:
            run.terminate()
            run.wait(30)


if __name__ == "__main__":
    unittest.main()
