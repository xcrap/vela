"""Offline tests for the stream harness. They need no build and no network."""
import contextlib
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

import build
import controls
import corpora
import report as results
import run
import verdict

sys.path.append(str(build.ROOT / "bench"))
import counters
import lock


def commands(flags, apple):
    """Collect the build commands for one platform without running them."""
    seen = []
    with tempfile.TemporaryDirectory() as d:
        out = Path(d)
        (out / "main.blood").write_text("")
        with mock.patch.object(build, "run", lambda cmd, cwd, **env: seen.append(([str(c) for c in cmd], env))), \
                mock.patch.object(build, "APPLE", apple), mock.patch.object(build.shutil, "copy"), \
                mock.patch.object(build, "blood_source", lambda text: text), \
                mock.patch.dict(build.os.environ, {"CXX": "clang++"}):
            build.build_simdjson(out, flags)
            build.build_rust(out, flags=flags)
            build.build_blood(out, flags)
        return [([c.replace(d, "OUT") for c in cmd],
                 {k: str(v).replace(d, "OUT") for k, v in env.items()}) for cmd, env in seen]


class Build(unittest.TestCase):
    def test_linux_commands(self):
        # These are the commands of the published Linux x86-64 reports.
        self.assertEqual(commands(build.LINUX, False), [
            (["clang++", "-O3", "-march=x86-64-v3", "-mpclmul", "-flto=thin", "-std=c++17",
              "-DSIMDJSON_EXCEPTIONS=0", "-I.", "simdjson_bench.cpp", "simdjson.cpp", "-o", "simdjson-bench"], {}),
            (["./simdjson-bench", "info"], {}),
            (["cargo", "build", "--release", "--locked", "--offline"],
             {"RUSTFLAGS": "-C target-cpu=x86-64-v3", "CARGO_TARGET_DIR": "OUT/rust/target"}),
            (["git", "init", "--quiet"], {}),
            (["blood", "build", "bench_json.main", "--release", "--lto", "thin", "-o", "OUT/blood-json"],
             {"HOME": "OUT/blood/home", "BLOOD_DB": "OUT/blood/home/store", "XDG_CACHE_HOME": "OUT/blood/home/cache",
              "BLOOD_CPU": "x86-64-v3", "BLOOD_JOBS": "3"}),
        ])

    def test_darwin_targets_this_processor(self):
        text = json.dumps(commands(build.DARWIN, True))
        self.assertNotIn("x86", text)
        self.assertIn("-mcpu=", text)
        self.assertIn("target-cpu=", text)

    def test_program(self):
        with mock.patch.object(build, "APPLE", False):
            self.assertEqual(build.vela_program(), "stream.vel")
        with tempfile.TemporaryDirectory() as d, mock.patch.object(build, "APPLE", True), \
                mock.patch.object(build, "HERE", Path(d)):
            self.assertEqual(build.vela_program(), "stream.vel")
            (Path(d) / "columns.vel").touch()
            self.assertEqual(build.vela_program(), "columns.vel")

    def test_pins(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "x").write_bytes(b"changed")
            with self.assertRaises(ValueError):
                build.fetch_pins(Path(d), {"x": ("unused", "0" * 64)})


class Orders(unittest.TestCase):
    def test_every_size_is_balanced(self):
        for n in range(2, 9):
            labels = list(range(n))
            turns = run.orders(labels, n * (1 + n % 2))
            for column in zip(*turns):
                self.assertEqual({column.count(label) for label in labels}, {1 + n % 2})
            pairs = [p for turn in turns for p in zip(turn, turn[1:])]
            self.assertEqual({pairs.count((a, b)) for a in labels for b in labels if a != b}, {1 + n % 2})

    def test_incomplete_cycles(self):
        for n, rounds in ((3, 3), (4, 6), (1, 1), (4, 0)):
            with self.assertRaises(ValueError):
                run.orders(list(range(n)), rounds)


class Oracle(unittest.TestCase):
    def test_parse_only_keeps_sizes(self):
        fields = dict(f.split("=") for f in run.expected('{"é":"ab"}'.encode(), 3, hashing=False).decode().split())
        self.assertEqual((fields["key_bytes"], fields["str_bytes"], fields["keys"]), ("6", "6", "3"))
        self.assertEqual((fields["key_hash"], fields["str_hash"]), ("0" * 16, "0" * 16))

    def test_wrong_answer_fails(self):
        for timed in (False, True):
            with self.assertRaises(ValueError):
                run.execute([sys.executable, "-c", "print('no')"], b"yes\n", timed)
            with self.assertRaises(ValueError):
                run.execute([sys.executable, "-c", "print('yes'); raise SystemExit(3)"], b"yes\n", timed)


class Corpora(unittest.TestCase):
    def test_members(self):
        text = ' {"a" : [1, {"b":"]}"} ] ,\n"\\u0061":2.50e1, "c":{}}'
        self.assertEqual([(k, text[s:e]) for k, s, e in corpora.members(text, 1)],
                         [("a", '[1, {"b":"]}"} ]'), ("a", "2.50e1"), ("c", "{}")])
        self.assertEqual(corpora.records('{"x":[[1.0],[]]}', ["x", 0]), ["1.0"])
        self.assertEqual(corpora.records(" [1] ", None), ["[1]"])
        self.assertEqual(list(corpora.members("[]", 0)), [])
        with self.assertRaises(ValueError):
            list(corpora.members("[1 2]", 0))

    def test_generator(self):
        texts = {name: f"[{i}]" for i, name in enumerate(corpora.RECORDS)}
        with mock.patch.object(corpora, "RECORDS", {name: [] for name in texts}):
            data = corpora.generate(texts)
            self.assertEqual(data, corpora.generate(texts))
            values = json.loads(data)
            self.assertEqual(sorted(values), sorted(list(range(len(texts))) * corpora.SHUFFLES))
            self.assertNotEqual(values[:len(texts)], values[len(texts):2 * len(texts)])
            for limit in range(len(data) - 40, len(data) + 2):
                cut = corpora.generate(texts, limit)
                self.assertLessEqual(len(cut), limit)
                self.assertEqual(values[:len(json.loads(cut))], json.loads(cut))
            self.assertEqual(corpora.generate(texts, len(data)), data)

    def test_sizes(self):
        limits = [limit for limit, _, _ in corpora.MIXED.values()]
        self.assertEqual(limits, [16 << 20, None])
        self.assertEqual(run.LARGE, {"mixed.json"})


class Refusal(unittest.TestCase):
    def test_only_the_size_limit_counts(self):
        def program(text, status):
            return [sys.executable, "-c", f"import sys; sys.stderr.write({text!r}); sys.exit({status})"]

        self.assertEqual(run.refusal(program("/private/x.json: File too large\n", 1)), "File too large")
        self.assertIsNone(run.refusal(program("/private/x.json: invalid escape\n", 1)))
        self.assertIsNone(run.refusal(program("", 0)))


class Large(unittest.TestCase):
    def check(self, *programs, apple=True, rounds=0):
        """Run the checks of one large file with stand-ins for all programs."""
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            (out / "mixed.json").write_bytes(b"[1]")
            answer = run.expected(b"[1]", 2).decode()
            for name in ("blood", "rust", "simdjson", *programs):
                path = out / name
                path.write_text("#!/bin/sh\nprintf '%s' '" + answer + "'\n")
                path.chmod(0o755)
            path = out / "vela"
            path.write_text("#!/bin/sh\necho \"$1: File too large\" >&2\nexit 1\n")
            path.chmod(0o755)
            drivers = {name: [name] for name in ("vela", "blood", "rust", "simdjson")}
            with mock.patch.object(run, "dependencies"), mock.patch.object(run, "version", lambda *a: "1"), \
                    mock.patch.object(run, "APPLE", apple), contextlib.redirect_stdout(io.StringIO()):
                return run.check(out, drivers, rows={"mixed.json": 2}, rounds=rounds)

    def test_refusal_is_reported(self):
        row = self.check()["rows"]["mixed.json"]
        self.assertEqual(row["unsupported"], {"vela": "File too large"})
        self.assertNotIn("reading", row)

    def test_linux_records_the_refusal_and_times_the_remaining_programs(self):
        info = self.check(apple=False, rounds=4)
        row = info["rows"]["mixed.json"]
        self.assertIn("mixed.json", info["inputs_sha256"])
        self.assertEqual(row["unsupported"], {"vela": "File too large"})
        for key in ("median_ns", "ns"):
            self.assertEqual(set(row[key]), {"blood", "rust", "simdjson"})
        self.assertTrue(all(len(samples) == 4 for samples in row["ns"].values()))

    def test_windows_are_disclosed(self):
        info = self.check("vela-windows")
        row = info["rows"]["mixed.json"]
        self.assertNotIn("unsupported", row)
        self.assertEqual(row["reading"], {"vela": "bounded windows", "blood": "whole file", "rust": "whole file",
                                          "simdjson": "whole file"})
        self.assertIn("vela-windows", info["binaries_sha256"])


class Saving(unittest.TestCase):
    def test_interrupted_run(self):
        """A killed run keeps every finished turn with its start and load."""
        sample = dict.fromkeys(counters.KEYS, 7)
        done = []

        def execute(command, want, timed):
            if timed:
                done.append(command)
                if len(done) > 10:
                    raise KeyboardInterrupt
                return sample

        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            (out / "a.json").write_bytes(b"[1]")
            info = {"rows": {}}
            with mock.patch.object(run, "dependencies"), mock.patch.object(run, "describe", lambda *a: info), \
                    mock.patch.object(run, "APPLE", True), mock.patch.object(run, "execute", execute), \
                    mock.patch.object(run.lock, "turns", lambda turns: turns), \
                    contextlib.redirect_stdout(io.StringIO()), self.assertRaises(KeyboardInterrupt):
                run.check(out, {name: [name] for name in run.DRIVERS}, 4, {"a.json": 2}, save=out / "report")
            row = json.loads((out / "report").read_text())["rows"]["a.json"]
        self.assertEqual([len(row["load_1m"]), len(row["started"])], [2, 2])
        self.assertEqual({len(v["cycles"]) for v in row["counters"].values()}, {2})


class Report(unittest.TestCase):
    """The page has to follow the samples, whatever the outcome."""

    def data(self, hour=10, **cycles):
        base = {name: 100 for name in results.NAMES}
        for name in base:
            if name.startswith("vela"):
                base[name] = 50
        base.update({name.replace("_", "-"): n for name, n in cycles.items()})
        rows = {}
        for file in results.FILES:
            samples = {name: {key: [n * 1e6 + turn for turn in range(results.TURNS)] for key in counters.KEYS}
                       for name, n in base.items()}
            rows[file] = {"passes": 2, "bytes": 5, **run.summary(samples, [3.0] * 23 + [9.0], [f"2027-01-02T{hour:02}:{n:02}:00Z" for n in range(results.TURNS)])}
        return {"rounds": results.TURNS, "revision": "abcdef123456", "simdjson": "v1", "commands": dict.fromkeys(base, []),
                "machine": {"cpu": "CPU", "macos": "1", "flags": build.DARWIN}, "tools": {"blood": "blood 1", "rust": "rustc 1 (x)"},
                "binaries_sha256": dict.fromkeys(base, "same"), "inputs_sha256": {}, "rows": rows}

    def fill(self, *more, **cycles):
        one, two = self.data(**cycles), self.data(11, **cycles)
        return results.fill(one, two, *more)

    def test_win(self):
        values = self.fill()
        self.assertIn("**Vela also parses this document faster.**", values["claim"])
        self.assertEqual(values["headline"].count("wins against all three"), 3)
        self.assertIn("50% less CPU time", values["headline"])
        self.assertEqual(values["load"], "3 to 9")

    def test_planned_turns(self):
        """A run cannot end early or go on until the result looks better."""
        for change in ("rounds", "samples", "load_1m", "started"):
            one, two = self.data(), self.data(11)
            row = two["rows"][results.GSOC]
            if change == "rounds":
                two["rounds"] = results.TURNS * 2
            elif change == "samples":
                row["counters"]["vela"]["cpu_ns"].pop()
            else:
                row[change].pop()
            with self.assertRaisesRegex(ValueError, "complete turns"):
                results.fill(one, two)
        with self.assertRaisesRegex(ValueError, "after the first one has finished"):
            results.fill(self.data(), self.data(10, blood=90))

    def test_no_parsing_claim(self):
        """A tie or a loss in any of the six comparisons withdraws the claim."""
        for name, n, word in (("simdjson_kernel", 51, "inconclusive"), ("blood_kernel", 40, "loss"),
                              ("rust_parse", 50, "inconclusive"), ("simdjson_parse", 45, "loss")):
            claim = self.fill(**{name: n})["claim"]
            self.assertIn("because of the hash, and we do not claim faster parsing", claim)
            self.assertIn(results.NAMES[name.replace("_", "-")] + f" ({word}", claim)
        # The check on every pass decides, not the cheaper public program.
        self.assertIn("do not claim", self.fill(vela_each=99)["claim"])
        self.assertIn("do not claim", self.fill(vela_parse_each=99)["claim"])

    def test_public_loss(self):
        values = self.fill(blood=40, rust=50)
        self.assertIn("**GSoC:** Vela loses to Blood (1.25× / 1.25× the CPU time) and has no clear lead over Rust.", values["headline"])
        self.assertIn("does not win the public workload", values["claim"])

    def test_page(self):
        page = results.render(self.fill())
        self.assertEqual(set(re.findall(r"\{\{(\w+)\}\}", page)), {"extended", "numbers", "numbers_headline", "number_passes"})
        self.assertIn("- Blood: `--release --opt 3 --lto full native`", page)
        self.assertIn("do not claim that they are the best", page)
        self.assertNotIn("variants.json", page)
        more = [self.data(), self.data(11)]
        for r in more:
            r["rows"] = {"small.json": r["rows"][results.GSOC], "mixed.json": {**r["rows"]["canada.json"],
                         "unsupported": {"vela": "File too large"}}}
            counters_ = r["rows"]["mixed.json"]["counters"] = dict(r["rows"]["mixed.json"]["counters"])
            for name in list(counters_):
                if name.startswith("vela"):
                    del counters_[name]
        search = {"blood": {"order": ["a"], "relative": {"a": 1.0}, "flags": {"a": [None, build.DARWIN]},
                            "cycles": {file: {"a": [3e6, 1e6, 2e6]} for file in results.FILES}}}
        numbers = [self.data(simdjson=10), self.data(11, simdjson=10)]
        for r in numbers:
            r["rows"] = {name: r["rows"]["canada.json"] for name in results.NUMBERS}
        page = results.render(self.fill(more, search, "folder", numbers))
        self.assertNotIn("{{", page)
        self.assertIn("| mixed, 0.0 MB | cannot read it |", page)
        self.assertIn("loses that row to all three", page)
        self.assertIn("- **Exponents:** Vela loses to simdjson (5.00× / 5.00× the CPU time).", page)
        self.assertIn("| Doubles | 50.0 / 50.0 | 100.0 / 100.0 | 100.0 / 100.0 | 10.0 / 10.0 | win, 50% less | win, 50% less "
                      "| loss, 5.00× / 5.00× |", page)
        # Losing the number files changes nothing about the public ones, and the reverse.
        self.assertEqual(page.count("wins against all three"), 3)
        numbers[0]["binaries_sha256"]["vela"] = "other"
        with self.assertRaisesRegex(ValueError, "same programs"):
            self.fill(more, search, "folder", numbers)
        self.assertIn("| Blood a | 2.0 | 2.0 | 2.0 | 1.000 |", page)
        self.assertIn("[variants.json](variants.json)", page)
        search["blood"]["flags"]["a"] = [None, {**build.DARWIN, "blood": ["--dev"]}]
        with self.assertRaisesRegex(ValueError, "fastest blood build"):
            self.fill(more, search)


class Controls(unittest.TestCase):
    def test_patch_is_strict(self):
        self.assertEqual(controls.patch("a b a", ("a", "c", 2), ("b", "d")), "c d c")
        for text in ("", "a a"):
            with self.assertRaises(ValueError):
                controls.patch(text, ("a", "b"))

    def test_sources_still_match(self):
        source = (build.HERE / "stream.rs").read_text()
        for change in ({"parse": True}, {"lanes": 6}, {"kernel": True}, {"once": True}, {"kernel": True, "once": True}):
            self.assertNotEqual(controls.rust(source, **change), source)
        for name in ("stream.vel", "columns.vel"):
            if (build.HERE / name).exists():
                text = (build.HERE / name).read_text()
                self.assertIn("if !scan.utf8(source, 0, source.len)", controls.vela(text, each=True))
        if (build.HERE / "columns.vel").exists():
            self.assertNotIn("json.hashSpans", controls.vela((build.HERE / "columns.vel").read_text(), parse=True))

    def test_embedded_kernel(self):
        if not (build.ROOT / "packages/vela-json/src/arm64/hash.s").exists():
            self.skipTest("no hash kernel")
        text = controls.assembly()
        # Every label is local to the assembler, and the fallback has a body.
        self.assertNotRegex(text, r"\.N\w|:lo12:")
        self.assertIn("LNjson_hashSpans_body:\\n", text)
        self.assertEqual(text.count("_control_kernel:"), 1)

    def test_table(self):
        """Every program runs in every turn, and a wrong answer stops the run."""
        sample = dict.fromkeys(counters.KEYS, 7)
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            (out / "a.json").write_text('["text"]')
            for name in ("vela-json", "blood-json", "blood-kernel", "vela-parse"):
                (out / name).write_text(name)
            seen = []

            def execute(command, want, timed):
                seen.append((Path(command[0]).name, want))
                return sample

            names = ["vela", "blood", "blood-kernel", "vela-parse"]
            with mock.patch.object(controls.run, "execute", execute), \
                    mock.patch.object(controls.lock, "turns", lambda items, seconds: items), \
                    mock.patch.object(controls.run, "describe", lambda *args: {"rows": {}}), \
                    contextlib.redirect_stdout(io.StringIO()):
                controls.table(out, {"a.json": 2}, 3, out / "report", names)
            report = json.loads((out / "report").read_text())
            row = report["rows"]["a.json"]
            self.assertEqual({k: len(v["cycles"]) for k, v in row["counters"].items()}, dict.fromkeys(names, 3))
            self.assertEqual(row["median"]["vela"]["cycles"], 7)
            self.assertEqual(len(row["load_1m"]), 3)
            self.assertRegex(row["started"][2], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
            self.assertEqual(report["hashing"], {name: name != "vela-parse" for name in names})
            self.assertEqual(len(seen), 12)
            self.assertNotEqual(seen[0][0], seen[4][0])
            plain, parse = (run.expected(b'["text"]', 2, hashing) for hashing in (True, False))
            self.assertTrue(all(want == (parse if name == "vela-parse" else plain) for name, want in seen))

    def test_numbers(self):
        """The number files reuse one pass count and leave their pins to the generator."""
        fake = mock.Mock(numeric=lambda out: {"doubles.json": 20, "integers.json": 20})
        with mock.patch.dict(sys.modules, number_corpora=fake):
            self.assertEqual(corpora.numbers(Path("x")), {"doubles.json": 10, "integers.json": 10})

    def test_drivers(self):
        for name in controls.CONTROLS:
            self.assertEqual(list(controls.drivers(name)), list(run.DRIVERS))
        self.assertEqual(controls.drivers("ideal")["simdjson"], ["simdjson-kernel-once", "ondemand-reuse"])
        self.assertEqual(controls.drivers("lanes")["vela"], run.DRIVERS["vela"])


class Lock(unittest.TestCase):
    def test_exclusion(self):
        with tempfile.TemporaryDirectory() as d:
            path = str(Path(d) / "lock")
            code = ("import fcntl, sys\nf = open(sys.argv[1], 'a')\n"
                    "try: fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)\nexcept OSError: sys.exit(7)\n")
            with lock.exclusive(path):
                self.assertEqual(subprocess.run([sys.executable, "-c", code, path]).returncode, 7)
                with self.assertRaises(RuntimeError):
                    with lock.exclusive(path):
                        pass
            self.assertEqual(subprocess.run([sys.executable, "-c", code, path]).returncode, 0)
            with self.assertRaises(KeyError), lock.exclusive(path):
                raise KeyError
            with lock.exclusive(path):
                pass

    def test_turns(self):
        with tempfile.TemporaryDirectory() as d:
            path = str(Path(d) / "lock")
            real, taken = lock.exclusive, []

            @contextlib.contextmanager
            def counted(path):
                with real(path):
                    taken.append(path)
                    yield

            with mock.patch.object(lock, "exclusive", counted):
                self.assertEqual(list(lock.turns(range(5), 60, path)), list(range(5)))
                self.assertEqual(len(taken), 1)
                self.assertEqual(list(lock.turns([], 60, path)), [])
                self.assertEqual(len(taken), 1)
                clock = iter(range(100))
                with mock.patch.object(lock.time, "monotonic", lambda: next(clock)):
                    self.assertEqual(list(lock.turns(range(6), 3, path)), list(range(6)))
                self.assertEqual(len(taken), 4)
            # Leaving early must release the lock as well.
            for _ in lock.turns(range(5), 60, path):
                break
            with lock.exclusive(path):
                pass


@unittest.skipUnless(counters.available, "process counters need macOS")
class Counters(unittest.TestCase):
    def test_sample(self):
        status, out, err, sample = counters.measure(
            [sys.executable, "-c", "import sys; print(sum(range(3000000))); sys.stderr.write('e' * 100000); sys.exit(5)"])
        self.assertEqual((status, out, len(err)), (5, b"4499998500000\n", 100000))
        self.assertEqual(tuple(sample), counters.KEYS)
        self.assertGreater(sample["cycles"], 10 ** 6)
        self.assertGreater(sample["instructions"], 10 ** 6)
        self.assertLessEqual(sample["p_cycles"], sample["cycles"])
        self.assertGreater(sample["cpu_ns"], 10 ** 6)
        self.assertLess(sample["cpu_ns"], 10 ** 11)
        self.assertGreater(sample["peak_rss"], 10 ** 6)

    def test_timeout(self):
        start = time.monotonic()
        status, *_ = counters.measure(["/bin/sleep", "30"], timeout=0.3)
        self.assertEqual(status, -9)
        self.assertLess(time.monotonic() - start, 10)


def report(offset, ours=100, unsupported=False):
    """A synthetic report with 12 paired turns. Vela has no large file limit unless asked."""
    def series(base):
        return [base + (i + offset) % 3 for i in range(12)]

    used = {"rust": series(200), "simdjson": series(101)}
    if not unsupported:
        used["vela"] = series(ours)
    rows = {"a.json": {"counters": {k: {"cpu_ns": v, "cycles": v} for k, v in used.items()},
                       "median": {k: {"cpu_ns": 1, "cycles": 1} for k in used}}}
    if unsupported:
        rows["a.json"]["unsupported"] = {"vela": "File too large"}
    return {"binaries_sha256": {}, "inputs_sha256": {}, "commands": {"vela": 0, "rust": 0, "simdjson": 0},
            "rows": rows, "offset": offset}


class Verdict(unittest.TestCase):
    def judge(self, *reports):
        return verdict.judge(reports, verdict.native().compare)["a.json"]

    def test_win_needs_the_margin(self):
        found = self.judge(report(0), report(1))
        self.assertEqual(found["rust"]["verdict"], "win")
        # A lead of 1% is repeatable but below the 3% margin.
        self.assertEqual(found["simdjson"]["verdict"], "inconclusive")

    def test_both_runs_must_agree(self):
        self.assertEqual(self.judge(report(0), report(1, ours=300))["rust"]["verdict"], "inconclusive")
        self.assertEqual(self.judge(report(0, ours=300), report(1, ours=300))["rust"]["verdict"], "loss")

    def test_unsupported_is_a_loss(self):
        found = self.judge(report(0, unsupported=True), report(1, unsupported=True))
        self.assertEqual({c["verdict"] for c in found.values()}, {"loss"})
        rows = [report(i, unsupported=True) for i in (0, 1)]
        text = "\n".join(verdict.table(rows, {"a.json": found}, "cpu_ns"))
        self.assertIn("File too large", text)

    def test_mismatched_reports(self):
        other = {**report(1), "binaries_sha256": {"vela": "x"}}
        for pair in ((report(0), other), (report(0), report(0))):
            with self.assertRaises(ValueError):
                self.judge(*pair)


if __name__ == "__main__":
    unittest.main()
