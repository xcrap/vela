"""Offline tests for the stream harness. They need no build and no network."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shlex
import signal
import statistics
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

import broken
import build
import controls
import corpora
import filters
import fourth
import malformed
import pages
import report as results
import run
import rerun
import short
import small
import third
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
                mock.patch.dict(build.os.environ):
            build.os.environ.pop("CXX", None)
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

    def test_blood_names_only_chips_that_it_knows(self):
        for brand, name in (("Apple M4 Pro", "apple-m4"), ("Apple M1", "apple-m1"), ("Apple M5", "native"), ("Apple M14", "native")):
            with mock.patch.object(build, "APPLE", True), mock.patch.object(build.subprocess, "check_output", lambda *a, **k: brand + "\n"):
                self.assertEqual(build.blood_cpu(), name)
        with mock.patch.object(build, "APPLE", False):
            self.assertEqual(build.blood_cpu(), "native")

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


    def test_schedule(self):
        """Any number of turns works, and a complete one is balanced."""
        for labels, turns in (("abcde", 24), ("abcde", 10), ("abcd", 2), ("abcdefg", 3)):
            order = run.schedule(list(labels), turns)
            self.assertEqual(len(order), turns)
            self.assertTrue(all(sorted(row) == list(labels) for row in order))
            self.assertGreater(len({tuple(row) for row in order}), 1)
        for column in zip(*run.schedule(list("abcde"), 10)):
            self.assertEqual(sorted(column), sorted("abcde" * 2))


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
    def check(self, apple=True, rounds=0):
        """Run the checks of one large file with stand-ins for all programs."""
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            (out / "mixed.json").write_bytes(b"[1]")
            answer = run.expected(b"[1]", 2).decode()
            for name in ("blood", "rust", "simdjson"):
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

    def test_linux_records_the_refusal_and_times_the_remaining_programs(self):
        info = self.check(apple=False, rounds=4)
        row = info["rows"]["mixed.json"]
        self.assertIn("mixed.json", info["inputs_sha256"])
        self.assertEqual(row["unsupported"], {"vela": "File too large"})
        for key in ("median_ns", "ns"):
            self.assertEqual(set(row[key]), {"blood", "rust", "simdjson"})
        self.assertTrue(all(len(samples) == 4 for samples in row["ns"].values()))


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
        return {"rounds": results.TURNS, "priority": {"nice": 0}, "revision": "abcdef123456", "simdjson": "v1", "commands": dict.fromkeys(base, []),
                "machine": {"cpu": "CPU", "performance_cores": 10, "efficiency_cores": 4, "macos": "1", "flags": build.DARWIN, "cxx": [build.DARWIN["compiler"]]},
                "tools": {"blood": "blood 1", "rust": "rustc 1 (x)", "rust_llvm": "LLVM version: 2", "cxx": "Homebrew clang version 3", "assembler": "Apple clang 4"},
                "binaries_sha256": dict.fromkeys(base, "same"), "inputs_sha256": {}, "rows": rows, "order": run.schedule(list(base), results.TURNS)}

    def fill(self, *more, **cycles):
        pairs = [[self.data(hour + n, **cycles) for n in (0, 1)] for hour in (10, 12)]
        return results.fill(*pairs[0], *more, controls=pairs[1])

    def search(self, *names, **relative):
        """A build search with the names in order of speed. `a` is the build in use."""
        other = {**build.DARWIN, "blood": ["--dev"]}
        rows = {file: {"counters": {n: {"cycles": [3e6, 1e6, 2e6]} for n in names}} for file in results.FILES}
        return {"blood": {"priority": {"nice": 0}, "order_by_speed": list(names), "relative": {**dict.fromkeys(names, 1.0), **relative}, "rows": rows,
                          "flags": {n: build.DARWIN if n == "a" else other for n in names},
                          "lead": {"first": names[0], "second": names[-1], "ahead": 30, "behind": 18, "p": 0.11, "settled": False}}}

    def test_clock_and_order(self):
        """The limits show the clock, the first samples and who came first."""
        one, two = self.data(), self.data(11)
        for row in one["rows"].values():
            for n in row["counters"].values():
                n["cycles"] = [4.0 * t for t in n["cpu_ns"]]
        with self.assertRaisesRegex(ValueError, "clock differed"):
            results.clock([one, two])
        one["rows"]["canada.json"]["counters"]["rust"]["cycles"][3] /= 2
        self.assertIn("Its median was 4.00 GHz for every program, and the slowest single sample ran at 2.00 GHz.", results.clock([one]))
        self.assertIn("without a pause", results.clock([one]))
        self.assertTrue(results.clock([{**one, "lock_waited_s": 40.2}]).startswith("Between batches of programs, the harness waited 40 s in all"))
        first = one["rows"]["canada.json"]["counters"]["rust"]["cpu_ns"]
        first[0] *= 1.5
        self.assertRegex(results.warmup([one]), r"^no uncounted run came first\. .* and 50\.0% more in the worst$")
        with self.assertRaisesRegex(ValueError, "had an uncounted run"):
            results.warmup([{**one, "uncounted_runs": 1}])
        two["order"] = one["order"] = [["vela", "rust"], ["rust", "vela"]] * 12
        self.assertEqual(results.first_places([one, two]), {"vela": 12, "rust": 12})
        for row in two["rows"].values():
            row["counters"]["vela"]["cpu_ns"] = [110.0, 100.0] * 12
        self.assertAlmostEqual(results.first_cost([two], "vela"), 0.1)
        two["order"] = two["order"][::-1]
        with self.assertRaisesRegex(ValueError, "order of the programs"):
            results.first_places([one, two])

    def test_faster_build_found_later(self):
        """A win has to hold against the fastest known build of a rival."""
        close = {"vela": 96.5, "vela_each": 96.5, "vela_parse_each": 96.5}
        win = self.fill(None, self.search("a", "b", b=1.009), **close)
        self.assertEqual(win["headline"].count("wins against all three"), 3)
        self.assertNotIn("slower than", win["public"])
        self.assertIn("**Vela also parses this document faster.**", win["claim"])
        # Ours is 0.9% slower than the first build, so 3.5% is not enough any more.
        values = self.fill(None, self.search("b", "a", a=1.009), **close)
        self.assertEqual(values["headline"].count("has no clear lead over Blood (0.97× / 0.97× the CPU time)."), 3)
        self.assertIn("the Blood build used here, `a`, was 0.9% slower than `b`.**", values["public"])
        self.assertIn("inconclusive, 0.97× / 0.97×", values["public"])
        self.assertIn("`b` was ahead of `a` in 30 trials and behind in 18. **That order is not stable.**", values["search"])
        # Two builds with the same code show how large the noise is.
        same = self.search("a", "b", "c", b=1.002, c=1.2)
        self.assertNotIn("the same machine code", self.fill(None, same)["search"])
        same["blood"]["code_sha256"] = {"a": "1", "b": "1", "c": "2"}
        self.assertIn("- Blood: `a` and `b` contain the same machine code, so the difference between them is noise.\n\n|", self.fill(None, same)["search"])
        # A search at a lowered priority chooses nothing.
        slow = self.search("a", "b", b=1.2)
        slow["blood"]["priority"] = {"nice": 5}
        with self.assertRaisesRegex(ValueError, "normal priority, and one has nice 5"):
            self.fill(None, slow)
        # The gap counts for the controls of that rival as well, and for no other one.
        self.assertIn("does not win the public workload", values["claim"])
        self.assertEqual(values["gsoc"].count("inconclusive"), 4)
        self.assertEqual(values["gsoc"].count("| win, 3% less | win, 3% less |"), 4)
        with self.assertRaisesRegex(ValueError, "fastest blood build, b"):
            self.fill(None, self.search("b", "a", a=1.011))
        with self.assertRaisesRegex(ValueError, "fastest blood build, b"):
            self.fill(None, self.search("b", "c"))

    def test_win(self):
        values = self.fill()
        self.assertIn("**Vela also parses this document faster.**", values["claim"])
        self.assertEqual(values["headline"].count("wins against all three"), 3)
        self.assertIn("50% less CPU time", values["headline"])
        self.assertEqual(values["load"], "3.0 to 9.0")

    def test_large_file(self):
        """Every row is judged once Vela can read it, and its reading is equal."""
        more = [self.data(), self.data(11)]
        for r in more:
            r["rows"] = {"mixed.json": {**r["rows"]["canada.json"], "passes": 1}}
        text = self.fill(more)["extended"]
        self.assertIn("| mixed, 0.0 MB | 50.0 / 50.0 | 100.0 / 100.0 | 100.0 / 100.0 | 100.0 / 100.0 | win, 50% less |", text)
        self.assertIn("Every program reads the whole file. On mixed the peak memory in MB was Vela 50 / 50, Blood 100 / 100,", text)
        self.assertIn("all four check UTF-8 equally often", text)
        self.assertNotIn("cannot read", text)

    def small(self, hour, **cpu):
        """A report of two small documents, in nanoseconds or cycles for one pass."""
        data = self.data(hour)
        cpu = {"vela-small": 200, "vela": 300, "blood": 50, "rust": 250, "simdjson": 199, **cpu}
        samples = {name: {key: [n + turn / 100 for turn in range(results.TURNS)] for key in small.KEYS} for name, n in cpu.items()}
        old = data["rows"][results.GSOC]
        row = {"bytes": 5, "passes": dict.fromkeys(cpu, 1000), **run.summary(samples, old["load_1m"], old["started"])}
        data.update(rows={name: row for name in ("small-decimal.json", "small-point.json")}, commands=dict.fromkeys(cpu, []))
        return data

    def test_small_documents(self):
        pairs = [self.data(), self.data(11)]
        values = results.fill(*pairs, small=[self.small(14), self.small(15)])
        self.assertIn("- **Blood:** Vela loses 2 of 2 documents. Its weakest result is 3.99× / 3.99× the CPU time. "
                      "The public program loses 2 of 2 documents. Its weakest result is 5.99× / 5.99× the CPU time.", values["small_headline"])
        self.assertIn("- **simdjson:** Vela has no clear lead in 2 of 2 documents.", values["small_headline"])
        self.assertIn("- **Rust:** Vela wins 2 of 2 documents. Its weakest result is 0.80× / 0.80× the CPU time. The public program loses 2", values["small_headline"])
        self.assertIn("| `[0.1]`, 5 bytes | 200 / 200 | 50 / 50 | 250 / 250 | 199 / 199 | loss, 3.99× / 3.99× | win, 20% less |", values["small"])
        self.assertEqual(values["small_passes"], "1,000 to 1,000")
        # A faster build of a rival found later counts here as well.
        values = results.fill(*pairs, search=self.search("b", "a", a=1.009), small=[self.small(14, blood=207), self.small(15, blood=207)])
        self.assertIn("- **Blood:** Vela has no clear lead in 2 of 2", values["small_headline"])
        self.assertIn("- **Blood:** Vela wins 2 of 2", results.fill(*pairs, small=[self.small(14, blood=207), self.small(15, blood=207)])["small_headline"])

    def test_tally(self):
        cell = {"win": {"verdict": "win", "ratios": [0.5, 0.5]}, "loss": {"verdict": "loss", "ratios": [2, 3]},
                "inconclusive": {"verdict": "inconclusive", "ratios": [1, 1]}}
        judged = {f"{n}": dict.fromkeys(results.RIVALS, cell[v]) for n, v in enumerate(("loss", "inconclusive", "win", "win"))}
        text = results.tally(judged, {"0": dict.fromkeys(results.RIVALS, cell["loss"])}, {"0": 2, "1": 30, "2": 600, "3": 3193})
        self.assertIn("- **Rust:** Vela loses 1, has no clear lead in 1 and wins 2 of 4 documents. It wins at 600 and 3,193 bytes. "
                      "Its weakest result is 2.00× / 3.00× the CPU time. The public program loses 1 of 1 documents. Its", text)

    def test_runs_that_disagree(self):
        """A verdict that one run shows alone stays visible."""
        runs = [{"verdict": "loss"}, {"verdict": "inconclusive"}]
        cell = {"verdict": "inconclusive", "ratios": [1.031, 1.026], "runs": runs}
        self.assertEqual(results.describe(cell), "inconclusive, 1.03× / 1.03×, loss in run one")
        self.assertEqual(results.describe({**cell, "runs": [runs[1]] * 2}), "inconclusive, 1.03× / 1.03×")
        report = [{"rows": {"f": {"median": {"rust": {"cpu_ns": 5}}}}}] * 2
        self.assertEqual(results.headline(report, {"f": {"rust": cell}}, {"f": "F"}),
                         "- **F:** Rust was about 3% ahead in both runs, a loss in run one and inconclusive in run two.")
        report[0]["rows"]["f"]["median"]["blood"] = {"cpu_ns": 6}
        level = {"verdict": "inconclusive", "ratios": [1.01, 0.99], "runs": [runs[1]] * 2}
        self.assertEqual(results.headline(report, {"f": {"rust": cell, "blood": level}}, {"f": "F"}),
                         "- **F:** Vela has no clear lead over Blood (1.01× / 0.99× the CPU time). "
                         "Rust was about 3% ahead in both runs, a loss in run one and inconclusive in run two.")
        apart = {"verdict": "inconclusive", "ratios": [0.96, 1.01], "runs": [{"verdict": "win"}, runs[1]]}
        self.assertEqual(results.headline(report, {"f": {"rust": apart}}, {"f": "F"}),
                         "- **F:** Vela has no clear lead over Rust (0.96× / 1.01× the CPU time, a win in run one).")

    def test_hash_note(self):
        """The top of the page says how much of the GSoC lead is the hash."""
        def cells(ratio, verdict="win", suffix=""):
            return {name + suffix: {"verdict": verdict, "ratios": [ratio + n / 10] * 2} for n, name in enumerate(results.RIVALS)}

        self.assertEqual(results.hash_note(cells(0.5, suffix="-kernel"), cells(0.1)),
                         " Most of this lead comes from the way Vela computes the sum of the hashes. With the same hash code and a "
                         "UTF-8 check on every pass, it uses 30% less than simdjson, then the closest rival.")
        self.assertIn(" Part of this lead", results.hash_note(cells(0.5, suffix="-kernel"), cells(0.45)))
        self.assertIn("Vela does not win.", results.hash_note(cells(0.99, "inconclusive", "-kernel"), cells(0.1)))
        self.assertEqual(results.hash_note(cells(0.5, suffix="-kernel"), cells(1.2, "loss")), "")

    def test_doubts(self):
        search = self.search("a", "b", b=1.009)
        for row in search["blood"]["rows"].values():
            row["load_1m"] = [42.2, 253.3]
        self.assertIn("ran at loads of 42 to 253, and the order it found was not stable for any rival. Profile-guided", results.doubts(search))
        search["blood"]["lead"]["settled"] = True
        self.assertIn("found was stable.", results.doubts(search))

    def test_background(self):
        text = """== before run one
Sat Jan  2 04:08:54 -01 2027
1719:01.21
 4:08  up 16 days, 20:02, 1 user, load averages: 2.85 3.39 3.15
== after run one, exit code 0
Sat Jan  2 04:12:54 -01 2027
1723:01.76
 4:12  up 16 days, 20:06, 1 user, load averages: 2.66 3.09 3.07
== after run two, exit code 0
Sat Jan  2 04:16:53 -01 2027
1727:02.23
"""
        mac = {"performance_cores": 10, "efficiency_cores": 4}
        self.assertIn("kept one of the 14 cores busy the whole time. It used 4:00.6 minutes of processor time in run one and 4:00.5 in run two. "
                      "The runs took 4:00 and 3:59 minutes.", results.background(text, mac))
        for old, new in (("1723:01.76", "1720:01.76"), ("Sat Jan  2 04:12:54 -01 2027\n", ""), ("04:12", "04:02")):
            with self.assertRaises(ValueError, msg=new):
                results.background(text.replace(old, new), mac)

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
        self.assertIn("**GSoC:** Vela loses to Blood (1.25× / 1.25× the CPU time) and has no clear lead over Rust (1.00× / 1.00× the CPU time).", values["headline"])
        self.assertIn("does not win the public workload", values["claim"])

    def test_page(self):
        page = results.render(self.fill())
        self.assertEqual(set(re.findall(r"\{\{(\w+)\}\}", page)), {
            "background", "doubts", "newer", "broken", "broken_count", "broken_valid", "broken_seconds", "extended", "numbers", "numbers_headline", "number_passes",
            "small", "small_cycles", "small_headline", "small_passes"})
        self.assertIn(f"- Blood: `BLOOD_CPU={build.DARWIN['blood_cpu']} --release --opt 3 --lto full`", page)
        self.assertIn("do not claim that they are the best", page)
        self.assertIn("- **simdjson:** Homebrew's Clang, Homebrew clang version 3, with `-O3 -mcpu=native -flto -fuse-ld=lld", page)
        self.assertIn("Apple's assembler, Apple clang 4, and Apple's linker finish the program.", page)
        self.assertNotIn("variants.json", page)
        more = [self.data(), self.data(11)]
        for r in more:
            r["rows"] = {"small.json": r["rows"][results.GSOC], "mixed.json": {**r["rows"]["canada.json"], "bytes": 9,
                         "unsupported": {"vela": "File too large"}}}
            counters_ = r["rows"]["mixed.json"]["counters"] = dict(r["rows"]["mixed.json"]["counters"])
            for name in list(counters_):
                if name.startswith("vela"):
                    del counters_[name]
        search = self.search("a", "b", b=1.2)
        numbers = [self.data(simdjson=10), self.data(11, simdjson=10)]
        for r in numbers:
            r["rows"] = {name: r["rows"]["canada.json"] for name in results.NUMBERS}
        tiny = [self.small(14), self.small(15)]
        pairs = [[self.data(hour), self.data(hour + 1)] for hour in (10, 12)]
        rest = {"documents": 2, "valid": 4, "seconds": 20, "failed": [], "unread": [], "found": {"stream": {"vela": {"refused": [1, 2]}}},
                "binaries_sha256": {"stream": dict.fromkeys(results.NAMES, "same")}}
        found = results.fill(*pairs[0], more, search, "folder", numbers, pairs[1], tiny, rest)
        page = results.render({**found, "newer": "", "background": "Quiet.", "doubts": "Some."})
        self.assertNotIn("{{", page)
        self.assertIn("| mixed, 0.0 MB | cannot read it |", page)
        self.assertIn("loses that row to all three", page)
        self.assertNotIn("reads the whole file", page)
        self.assertIn("- **Exponents:** Vela loses to simdjson (5.00× / 5.00× the CPU time).", page)
        self.assertIn("| Doubles | 50.0 / 50.0 | 100.0 / 100.0 | 100.0 / 100.0 | 10.0 / 10.0 | win, 50% less | win, 50% less "
                      "| loss, 5.00× / 5.00× |", page)
        # Losing the number files changes nothing about the public ones, and the reverse.
        self.assertEqual(page.count("wins against all three"), 3)
        numbers[0]["binaries_sha256"]["vela"] = "other"
        with self.assertRaisesRegex(ValueError, "same programs"):
            self.fill(more, search, "folder", numbers)
        self.assertIn("| Blood a | 2.0 | 2.0 | 2.0 | 1.000 |", page)
        self.assertIn("We use Blood `a` everywhere.", page)
        self.assertIn("[variants.json](variants.json)", page)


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
        source = (build.HERE / "columns.vel").read_text()
        self.assertNotIn("json.hashSpans", controls.vela(source, parse=True))
        for change in ({"each": True}, {"parse": True, "each": True}):
            text = controls.vela(source, **change)
            # The only reader takes bytes, and a state of 16 words would make it fail.
            self.assertIn("json.streamBytes(source, mut state,", text)
            self.assertNotIn("json.stream(", text)
            self.assertIn("    state = array(17)\n", text)

    def test_check_every_pass_in_the_portable_program(self):
        """stream.vel has no reader for bytes and loads large files on its own."""
        text = controls.vela((controls.HERE.parent / "stream.vel").read_text(), each=True)
        self.assertIn("    doc = document(arg(1))?\n    source = scan.asBytes(doc)?\n", text)
        self.assertIn("    for i in 0..u64(count.value) {\n        if !scan.utf8(source, 0, source.len) {", text)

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
            seen, uncounted = [], []

            def execute(command, want, timed):
                self.assertTrue(timed or not seen)
                (seen if timed else uncounted).append((Path(command[0]).name, want))
                return sample

            names = ["vela", "blood", "blood-kernel", "vela-parse"]
            with mock.patch.object(controls.run, "execute", execute), \
                    mock.patch.object(run.lock, "turns", lambda items: items), \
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
            # Each program runs once before the first counted sample.
            self.assertEqual([name for name, _ in uncounted], ["vela-json", "blood-json", "blood-kernel", "vela-parse"])
            self.assertEqual(report["uncounted_runs"], 1)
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


class Filters(unittest.TestCase):
    def test_layouts(self):
        """A layout may drop or add fields, but the answer stays the same."""
        rows = [{"id": n, "status": 200 + n % 400, "user": f"u{n}", "ok": n % 3 == 0} for n in range(500)]
        made = filters.layouts(rows)
        self.assertEqual(made, filters.layouts(rows))
        self.assertEqual(json.loads(made["spaced"]), rows)
        self.assertEqual(json.loads(made["pretty"]), rows)
        for text in made.values():
            self.assertEqual([(r["id"], r["status"]) for r in json.loads(text)], [(r["id"], r["status"]) for r in rows])
        self.assertEqual(len({tuple(r) for r in json.loads(made["shuffled"])}), 24)
        self.assertEqual(len({tuple(r) for r in json.loads(made["optional"])}), 4)
        self.assertEqual({len(r["meta"]["tags"]) for r in json.loads(made["nested"])}, set(range(5)))

    def test_commands(self):
        """Python finds the answer, and every program gets the same file and limit."""
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "a.json").write_text('[{"id":7,"status":500},{"status":499,"id":8},{"id":9,"status":501}]')
            row = filters.cells(Path(d), ["a.json"])["a.json"]
            self.assertEqual({want for _, want in row.values()}, {b"7\n9\n"})
            self.assertEqual(row["rust-lto"][0], [Path(d) / "rust-filter-lto", "filter", f"{d}/a.json", "500"])
            self.assertEqual(row["blood"][0][1:], ["-r", ".[] | select(.status >= 500) | .id", f"{d}/a.json"])


    def test_build_record(self):
        """A program without a matching record is refused, and so are other sources of bjq."""
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            builds = {}
            for name, (exe, *_) in filters.COMMANDS.items():
                (out / exe).write_text(name)
                builds[name] = {"binary_sha256": build.digest(out / exe)}
            (out / "filter-build.json").write_text(json.dumps(builds))
            self.assertEqual(filters.recorded(out), builds)
            (out / "blood-filter").write_text("another build")
            with self.assertRaisesRegex(ValueError, "blood-filter is not the program"):
                filters.recorded(out)
            for name in ("bjq/a", "regex/b", "workspace.blood", "other/c"):
                (out / name).parent.mkdir(exist_ok=True)
                (out / name).write_text(name)
            first = filters.tree(out, filters.BLOOD_SOURCES)
            (out / "other/c").write_text("changed")
            self.assertEqual(filters.tree(out, filters.BLOOD_SOURCES), first)
            (out / "regex/b").rename(out / "regex/c")
            self.assertNotEqual(filters.tree(out, filters.BLOOD_SOURCES), first)
            with mock.patch.object(build, "run"), mock.patch.object(run, "version", lambda *a: "1"), \
                    self.assertRaisesRegex(ValueError, "pinned sources"):
                filters.build_all(out, out)

    def test_malformed(self):
        """Python rejects each document, and the record around it is fine."""
        self.assertEqual(len(filters.malformed()), 10)
        for name, document in filters.malformed().items():
            with self.assertRaises(ValueError, msg=name):
                json.loads(document)


class Malformed(unittest.TestCase):
    def test_documents(self):
        """The mistakes are those of the record filter, and only they are wrong."""
        self.assertEqual(list(malformed.documents()), list(filters.malformed()))
        for name, document in malformed.documents().items():
            with self.assertRaises(ValueError, msg=name):
                json.loads(document)
        rows = json.loads(malformed.valid())["rows"]
        # simdjson On-Demand needs the order of the timed records.
        self.assertTrue(all(list(row) == ["id", "name", "age", "score", "x"] for row in rows))
        self.assertEqual(len(rows), 80)
        for text in malformed.GOOD:
            json.loads(text)
        self.assertIn(b'"age":70,"score":1.5,"x":01}', malformed.documents()["the number `01`"])
        default = hashlib.sha256(b"".join(filters.malformed().values())).hexdigest()
        self.assertEqual(default, "621dd79eecfef0ffa02a627ad608738783d4c00cfbeefddee34d632df0452a02")

    def test_answers(self):
        self.assertTrue(broken.reads("minify", b'{"x": 1.2e+3}', b'{"x":1200.0}'))
        self.assertFalse(broken.reads("minify", b'{"x": 1}', b'{"x":2}'))
        row = b'{"rows":[{"id":1,"name":"a","age":%d,"score":1.5,"x":1}]}'
        self.assertTrue(broken.reads("filter", row % 60, b'[{"id":1,"name":"a","score":1.5}]'))
        self.assertTrue(broken.reads("filter", row % 59, b"[]"))
        self.assertFalse(broken.reads("filter", row % 60, b"[]"))
        self.assertFalse(broken.reads("filter", row % 60, b""))

    def test_programs(self):
        """A wrong call, a slow program and a mistake of Vela are noticed."""
        def shell(script):
            return ["/bin/sh", "-c", script, "sh", "{file}"]

        good = shell('/usr/bin/grep -q u12a4 "$1" && exec /bin/cat "$1"; exit 1')
        found = malformed.check({"minify": {"vela": good, "refuses": shell("exit 1"), "silent": shell("exit 0")}})
        self.assertEqual({name: row["valid"] for name, row in found["minify"].items()},
                         {"vela": "accepted", "refuses": "refused", "silent": "wrong output"})
        self.assertEqual(set(found["minify"]["vela"]["found"].values()), {"refused"})
        self.assertEqual(set(found["minify"]["silent"]["found"].values()), {"accepted"})
        self.assertEqual(malformed.problems(found), ["minify refuses: the valid document was refused", "minify silent: the valid document was wrong output"])
        slow = malformed.check({"filter": {"vela": ["/bin/sleep", "20"]}}, 0.05, 0.12)["filter"]["vela"]
        self.assertEqual((slow["valid"], list(slow["found"].values())[-1]), ("unfinished", "not run"))
        self.assertEqual(len(malformed.problems({"filter": {"vela": slow}})), 11)


class Broken(unittest.TestCase):
    def test_documents(self):
        """Python rejects each document, and accepts the records before the open one."""
        with mock.patch.object(broken, "SIZES", (70, 200)):
            for head, tail in ((b"[", b"]"), (b'{"rows":[', b"]}")):
                found = dict(broken.documents(head))
                self.assertEqual(len(found), 100)
                good = dict(broken.valid(head))
                self.assertEqual(len(good), 4)
                for (before, size), document in good.items():
                    rows = json.loads(document)
                    rows = rows["rows"] if head != b"[" else rows
                    self.assertEqual((len(rows), rows[-1]["x"]), (41, "1" * (size // 2)))
                    # simdjson On-Demand needs this order, and no record may lack a field.
                    self.assertTrue(all([k for k in row if k in ("id", "name", "age", "score")] == ["id", "name", "age", "score"] for row in rows))
                    self.assertTrue(all(row["status"] == 500 for row in rows))
                    label = ("a missing value", "spaces", before, size)
                    self.assertLess(abs(len(document) - len(found[label])), 10)
                for label, document in found.items():
                    with self.assertRaises(ValueError, msg=label):
                        json.loads(document)
        for records in broken.BEFORE.values():
            rows = json.loads(b"[" + b",".join(records) + b"]")
            self.assertTrue(all(row["id"] == 7 and row["status"] == 500 and row["age"] == 70 for row in rows))
        # Two neighbours with one layout would keep the reader for repeated ones going.
        keys = [list(row) for row in rows]
        self.assertTrue(all(a != b for a, b in zip(keys, keys[1:])))

    def test_answers(self):
        """A right answer for each kind of program, and a wrong one."""
        with mock.patch.object(broken, "SIZES", (70,)):
            _, document = next(broken.valid())
            _, rows = next(broken.valid(b'{"rows":['))
        self.assertTrue(broken.answers("stream", "rust", document, run.expected(document, 1)))
        self.assertFalse(broken.answers("stream", "vela-parse-each", document, run.expected(document, 1)))
        self.assertTrue(broken.answers("stream", "vela-parse-each", document, run.expected(document, 1, False)))
        self.assertTrue(broken.answers("records", "vela", document, b"7\n" * 41))
        self.assertFalse(broken.answers("records", "vela", document, b"7\n" * 40))
        kept = json.dumps([{"id": 7, "name": "a", "score": 1.0}] * 41).encode()
        self.assertTrue(broken.answers("filter", "vela", rows, kept))
        self.assertTrue(broken.answers("minify", "vela", rows, json.dumps(json.loads(rows)).encode()))
        self.assertFalse(broken.answers("minify", "vela", rows, kept))

    def test_outcomes(self):
        ends = {"exit 0": ("accepted", 0), "exit 3": ("refused", 3), "echo 7; exit 1": ("refused after output", 1),
                "kill -ABRT $$": ("aborted", -signal.SIGABRT),
                "kill -SEGV $$": ("crashed with SIGSEGV", -signal.SIGSEGV),
                "kill -BUS $$": ("crashed with SIGBUS", -signal.SIGBUS)}
        for script, want in ends.items():
            self.assertEqual(broken.execute(["/bin/sh", "-c", script])[:2], want, script)
        with mock.patch.object(broken, "SECONDS", 0.2):
            self.assertEqual(broken.execute(["/bin/sleep", "20"]), ("unfinished", None, b""))

    def test_vela_has_to_refuse(self):
        """A crash, a runtime error, output or an accepted document fails for Vela alone."""
        ends = {"good": "exit 1", "crash": "kill -BUS $$", "fault": "exit 70", "output": "echo 7; exit 1", "accepts": "exit 0"}
        table = {f"{maker}-{name}": ["/bin/sh", "-c", script, "{file}"] for maker in ("vela", "rust") for name, script in ends.items()}
        one = [(("an open array", "0x01", "like records", 5), b"[")]
        with mock.patch.object(broken, "documents", lambda head: one):
            found, failed, unread = broken.check({"stream": (b"[", table)})
        self.assertEqual([line.split(":")[0] for line in failed], [f"stream vela-{name}" for name in list(ends)[1:]])
        self.assertEqual(found["stream"]["rust-crash"], {"crashed with SIGBUS": [one[0][0]]})
        # No program here can read anything, and that is noticed too.
        self.assertEqual(len(unread), 4 * len(table))
        self.assertIn("stream rust-accepts: wrong answer, exit code 0, like records, 1048576", unread)
        report = {"documents": 1, "valid": 4, "seconds": 20, "found": found, "failed": failed, "unread": []}
        with self.assertRaisesRegex(ValueError, "has to refuse"):
            results.long_documents(report)
        text = results.long_documents({**report, "failed": []})
        self.assertIn("| Read all values | Rust, crash | 0 | 0 | 0 | 1 | 0 |", text)
        self.assertIn("- Read all values, Rust, crash, crashed with SIGBUS: an open array with 0x01.", text)
        with self.assertRaisesRegex(ValueError, "did not get every"):
            results.long_documents({**report, "failed": [], "documents": 2})
        for change in ({"unread": ["rust"]}, {"valid": 0}):
            with self.assertRaisesRegex(ValueError, "answer the valid"):
                results.long_documents({**report, "failed": [], **change})


class Pages(unittest.TestCase):
    """The filter and transform pages follow their samples."""

    def filter(self, hour, **cpu):
        cpu = {"vela": 50, **dict.fromkeys(pages.FILTERS, 100), **{k.replace("_", "-"): n for k, n in cpu.items()}}
        turns = pages.TURNS["filter"]
        samples = {name: {key: [n * 1e6 + turn for turn in range(turns)] for key in counters.KEYS} for name, n in cpu.items()}
        row = {"bytes": 9, **run.summary(samples, [4.0] * turns, [f"2027-01-02T{hour}:{n:02}:00Z" for n in range(turns)])}
        taken = {"vela": [], **dict.fromkeys(("rust", "rust-lto"), ["x", "y"]), **dict.fromkeys(("blood", "blood-lto"), ["y"])}
        return {"rounds": turns, "priority": {"nice": 0}, "revision": "abcdef123", "simdjson": "v1", "commands": dict.fromkeys(cpu, []), "inputs_sha256": {},
                "binaries_sha256": {name: name * 9 for name in cpu}, "machine": {"cpu": "CPU", "performance_cores": 10, "efficiency_cores": 4, "macos": "1"}, "tools": {"blood": "blood 1", "rust": "rustc 1 (x)"},
                "malformed": {"documents": ["x", "y", "z"], "accepted": taken}, "rows": {"filter-array.json": row}, "order": run.schedule(list(cpu), turns),
                "builds": {name: {"compiler": "compiler 1 (x)", "settings": f"--{name}", "source_sha256": "a" * 64,
                                  "binary_sha256": name * 9} for name in cpu}}

    def test_filter(self):
        one, two = self.filter(10), self.filter(11)
        page = results.render({**pages.filter_values([one, two]), "folder": "F", "newer": "", "background": "Quiet.", "doubts": "Some."}, "filter.md")
        self.assertNotIn("{{", page)
        self.assertIn("- **`array`:** Vela wins against all four. It uses 50% less CPU time than Rust, the fastest rival.", page)
        self.assertIn("only finds where values end.** It never checks UTF-8. It accepts 2 of our 3 malformed documents: x and y.", page)
        self.assertIn("It rejects all 3 of our malformed documents.", page)
        # One of the two builds is enough to lose.
        page = pages.filter_values([self.filter(10, rust_lto=40), self.filter(11, rust_lto=40)])["headline"]
        self.assertIn("loses to Rust with LTO (1.25× / 1.25× the CPU time)", page)
        self.assertIn(f"| Blood with LTO | compiler 1 | `--blood-lto` | `{'a' * 12}` | `blood-ltoblo` |", pages.filter_values([one, two])["programs"])
        two["builds"]["blood"]["settings"] = "other"
        with self.assertRaisesRegex(ValueError, "how the programs were built"):
            pages.filter_values([one, two])
        two = self.filter(11)
        one["binaries_sha256"]["rust"] = two["binaries_sha256"]["rust"] = "other"
        with self.assertRaisesRegex(ValueError, "does not describe rust"):
            pages.filter_values([one, two])
        one, two = self.filter(10), self.filter(11)
        two["malformed"] = {"documents": [], "accepted": {}}
        with self.assertRaisesRegex(ValueError, "malformed"):
            pages.filter_values([one, two])

    def transforms(self, hour, turns=20, **cpu):
        def case(names):
            samples = {n: {key: [cpu.get(n, 50 if n == "vela" else 100) * 1e6 + t for t in range(turns)]
                           for key in ("cycles", "instructions", "cpu_ns")} for n in names}
            notes = {n: {"started": [f"2027-01-02T{hour}:{t:02}:00Z" for t in range(turns)], "load_1m": [5.0] * turns} for n in names}
            return {"bytes": 50, "samples": samples, "notes": notes, "input_sha256": "same"}

        partial = {"filter": ["simdjson on-demand"], "minify": ["simdjson minify"]}
        return {"revision": "abcdef123", "priority": {"nice": 0}, "binaries_sha256": dict.fromkeys(["vela", *pages.PARTIAL, *(n for names in pages.TRANSFORMS.values() for n in names)], "same"),
                "cases": {f"{mode} a": case(["vela", *names, *partial.get(mode, [])]) for mode, names in pages.TRANSFORMS.items()}}

    def malformed(self, **ends):
        """A report of malformed.py. ends holds what a program does with x, by its name."""
        def row(name):
            return {"sha256": "same", "valid": "accepted", "found": {"x": ends.get(name, "refused"), "y": "refused", "z": "aborted"}}

        ends = {"simdjson on-demand": "accepted", "simdjson minify": "accepted", **ends}
        less = {"filter": "simdjson on-demand", "minify": "simdjson minify"}
        return {"documents_sha256": dict.fromkeys("xyz", "same"),
                "programs": {mode: {name: row(name) for name in ("vela", *pages.TRANSFORMS[mode], less[mode])} for mode in less}}

    def test_malformed(self):
        """Nobody is said to validate the whole document after accepting a malformed one."""
        runs = [self.transforms(10), self.transforms(11)]
        values = pages.transform_values(runs, self.malformed())
        self.assertIn("- **Remove whitespace:** Vela, Rust, Blood's document reader, Blood Pull and simdjson refuse all 3. "
                      "`simdjson::minify` accepts 1 of our 3 malformed documents: x.", values["malformed"])
        self.assertIn("all four that validate the whole document", values["headline"])
        for how, text in (("accepted", "accepts"), ("crashed with SIGSEGV", "crashes with SIGSEGV on"), ("unfinished", "does not finish")):
            values = pages.transform_values(runs, self.malformed(**{"blood pull": how}))
            note = f"Blood Pull {text} 1 of our 3 malformed documents: x."
            self.assertIn("It wins against all four that decide this row. It uses 50% less CPU time than Rust, the fastest of them. " + note, values["headline"])
            self.assertIn("all five that validate the whole document", values["headline"])
            self.assertIn("and simdjson refuse all 3. " + note, values["malformed"])
        every = self.malformed()
        every["programs"]["minify"]["simdjson minify"]["found"] = dict.fromkeys("xyz", "accepted")
        self.assertIn("`simdjson::minify` accepts all 3 of our malformed documents.", pages.transform_values(runs, every)["malformed"])
        # The sentence is there without a win too.
        slow = pages.transform_values([self.transforms(h, **{"blood pull": 45}) for h in (10, 11)], self.malformed(**{"blood pull": "accepted"}))
        self.assertIn("Vela loses to Blood Pull (1.11× / 1.11× the CPU time). Blood Pull accepts 1 of", slow["headline"])
        for ends, text in (({"vela": "accepted"}, "Vela has to refuse"), ({"blood pull": "not run"}, "did not get every"),
                           ({"simdjson minify": "refused"}, "checks less")):
            with self.assertRaisesRegex(ValueError, text):
                pages.transform_values(runs, self.malformed(**ends))
        for key, text in (("sha256", "another build"), ("valid", "does not read the valid")):
            wrong = self.malformed()
            wrong["programs"]["filter"]["rust raw"][key] = "other"
            with self.assertRaisesRegex(ValueError, text):
                pages.transform_values(runs, wrong)

    def again(self, hour, **cpu):
        """A run in the balanced order, with the control."""
        r = self.transforms(hour, 24, **cpu)
        r["cases"] = {case: row for case, row in r["cases"].items() if not case.startswith("quote")}
        r["binaries_sha256"][pages.CONTROL] = "other"
        for row in r["cases"].values():
            names = [*row["samples"], pages.CONTROL]
            row["order"] = run.complete(names, 24)
            n = len(row["order"])
            row["samples"] = {name: {key: [cpu.get(name, 50 if name.startswith("vela") else 100) * 1e6 + t for t in range(n)]
                                     for key in ("cycles", "instructions", "cpu_ns")} for name in names}
            row["notes"] = {name: {"started": [f"2027-01-02T{hour}:{t:02}:00Z" for t in range(n)], "load_1m": [2.0] * n} for name in names}
        return r

    def test_balanced(self):
        """The later runs never touch a published figure, and every change of a verdict is named."""
        readings = "".join(f"Sat Jan  2 09:0{n}:00 -01 2027\n   1:{10 * n:02}.00\n up\n" for n in range(3))

        def page(one, two):
            values = pages.transform_values([self.transforms(10), self.transforms(11)], self.malformed(), [one, two], readings)
            return values, values["balanced"]

        plain = pages.transform_values([self.transforms(10), self.transforms(11)], self.malformed())
        self.assertEqual(plain["balanced"], "")
        self.assertIn("We did not measure", plain["utf8_cost"])
        values, text = page(self.again(12, **{"vela utf8": 52}), self.again(13, **{"vela utf8": 52}))
        self.assertEqual({k: v for k, v in values.items() if k not in ("balanced", "utf8_cost", "places")},
                         {k: v for k, v in plain.items() if k not in ("balanced", "utf8_cost", "places")})
        self.assertIn("in 24 turns for the filter and 28 for the whitespace.", text)
        self.assertIn("- **Order:** Every verdict is the same as in the published runs.", text)
        self.assertIn("Vela still wins against every rival that decides a row. No verdict changes.", text)
        self.assertIn("4.0 / 4.0% for filter a and 4.0 / 4.0% for minify a, in run one and run two.", text)
        self.assertIn("fseventsd, a macOS service, used 17% of one core in run one and 17% in run two.", text)
        self.assertIn("| minify a | Blood Pull | win, 50% less | win, 50% less | win, 48% less |", text)
        page_text = results.render({**values, "folder": "F", "newer": "", "background": "Quiet.", "doubts": "Some."}, "transforms.md")
        self.assertIn("around both runs.\n\n## Limits\n", page_text)
        self.assertNotIn("With a UTF-8 check", values["headline"])
        # If the check alone costs Vela the result against On-Demand, the top of the page says so.
        values, _ = page(*(self.again(hour, **{"vela utf8": 106}) for hour in (12, 13)))
        self.assertIn("- **filter a:** Vela wins against simdjson On-Demand (0.50× / 0.50× the CPU time), which does not check the contents of fields "
                      "that it does not read. With a UTF-8 check in every pass, as On-Demand does, Vela loses to it (1.06× / 1.06× the CPU time). "
                      "Vela wins against all five that validate the whole document.", values["headline"])
        self.assertEqual(values["headline"].count("With a UTF-8 check"), 1)
        # A result against Vela comes out in words.
        _, text = page(*(self.again(hour, **{"vela utf8": 120, "rust": 50}) for hour in (12, 13)))
        self.assertIn("These verdicts change: minify a against Rust (win, 50% less, now inconclusive, 1.00× / 1.00×).", text)
        self.assertIn("Vela no longer wins filter a against Rust, raw (loss, 1.20× / 1.20×), ", text)
        self.assertIn("minify a against `simdjson::minify` (win, 50% less, now loss, 1.20× / 1.20×).", text)
        # Anything else than the announced runs is refused.
        for change, error in ((lambda r: r["binaries_sha256"].update(rust="new"), "published programs"),
                              (lambda r: r["cases"]["minify a"].update(order=pages.rotation(list(r["cases"]["minify a"]["samples"]), 28)), "not balanced"),
                              (lambda r: r["cases"]["filter a"].update(input_sha256="new"), "published inputs"),
                              (lambda r: r["cases"].pop("filter a"), "published inputs")):
            one, two = self.again(12), self.again(13)
            change(one), change(two)
            with self.assertRaisesRegex(ValueError, error):
                page(one, two)
        with self.assertRaisesRegex(ValueError, "one after the other"):
            page(self.again(13), self.again(12))

    def test_transforms(self):
        fast = {"simdjson minify": 10}
        values = pages.transform_values([self.transforms(10, **fast), self.transforms(11, **fast)], self.malformed())
        page = results.render({**values, "folder": "F", "newer": "", "background": "Quiet.", "doubts": "Some."}, "transforms.md")
        self.assertNotIn("{{", page)
        # A program that checks less decides nothing, but the list names it with what it leaves out.
        self.assertIn("- **quote a:** Vela wins against all four. It uses", page)
        self.assertIn("- **minify a:** Vela loses to `simdjson::minify` (5.00× / 5.00× the CPU time), which does not validate and accepts "
                      "invalid documents. It wins against all four that validate the whole document. It uses", page)
        self.assertIn("simdjson On-Demand", page.split("Times are medians")[0])
        self.assertIn("| minify a | `simdjson::minify` | 50.00 / 50.00 | 10.00 / 10.00 | loss, 5.00× / 5.00× |", page)
        # The official runs had this order. A report that holds its own order is used as it is.
        self.assertIn("only Rust, Blood Pull and `simdjson::minify` ever came first.", page)
        self.assertIn("a program came first 2 to 4 times, and in the quote rows 4 times.", page)
        names = ["vela", *pages.TRANSFORMS["minify"], "simdjson minify"]
        balanced = [self.transforms(10), self.transforms(11)]
        for r in balanced:
            r["cases"]["minify a"]["order"] = run.schedule(names, 20)
        with self.assertRaisesRegex(ValueError, "follows only two|another order"):
            pages.transform_values(balanced, self.malformed())
        slow = pages.transform_values([self.transforms(10, blood=45), self.transforms(11, blood=45)], self.malformed())["headline"]
        self.assertIn("- **quote a:** Vela loses to Blood (1.11× / 1.11× the CPU time).", slow)
        with self.assertRaisesRegex(ValueError, "20 complete turns"):
            pages.transform_values([self.transforms(10), self.transforms(11, 19)], self.malformed())
        with self.assertRaisesRegex(ValueError, "after the first one"):
            pages.transform_values([self.transforms(10, **fast), self.transforms(10)], self.malformed())
        for state, text in (({"nice": 5}, "nice 5"), (None, "no record of its priority")):
            with self.assertRaisesRegex(ValueError, text):
                pages.transform_values([self.transforms(10), {**self.transforms(11), "priority": state}], self.malformed())


class Small(unittest.TestCase):
    def test_documents(self):
        """The inputs cannot change without notice, and Python reads each of them."""
        sizes = {name: len(text.encode()) for name, text in small.DOCUMENTS.items()}
        self.assertEqual(list(sizes.values()), [2, 5, 15, 33, 61, 149, 602, 793, 3193])
        self.assertEqual(set(sizes), set(results.SMALL))
        for text in small.DOCUMENTS.values():
            json.loads(text)
        digest = hashlib.sha256("\n".join(small.DOCUMENTS.values()).encode()).hexdigest()
        self.assertEqual(digest, "be80bfffd8ac147e5d01f76e9e0e4093b0b26cbaf44b06e8dfc82fb6b78c52f3")

    def test_one_pass(self):
        """A sample leaves out the cost of the process around the passes."""
        def measure(command, want, timed):
            n = int(command[-1])
            self.assertEqual(want, b"%d" % n)
            return dict.fromkeys(small.KEYS, 5000 + 30 * n)

        with mock.patch.object(run, "execute", measure):
            self.assertEqual(small.sample(["x"], "doc", 400, (b"1", b"401")), dict.fromkeys(small.KEYS, 30))
            with mock.patch.object(run, "expected", lambda raw, n: b"%d" % n), tempfile.NamedTemporaryFile() as f:
                self.assertEqual(small.calibrate(["x"], Path(f.name)), small.CYCLES // 30)

    def test_measure(self):
        """The report has the shape that the page reads, without the process cost."""
        cost = {"vela-small": 2000, "vela-json": 3000, "blood-json": 100, "rust-json": 2500, "simdjson-bench": 1000}

        def measure(command, want, timed):
            path, n = command[-2], int(command[-1])
            self.assertEqual(want, run.expected(Path(path).read_bytes(), n))
            self.assertTrue(timed)
            return dict.fromkeys(counters.KEYS, 5_000_000 + cost[Path(command[0]).name] * n)

        with tempfile.TemporaryDirectory() as d, mock.patch.object(run, "execute", measure), \
                mock.patch.object(run.lock, "turns", lambda items: items), contextlib.redirect_stdout(io.StringIO()):
            out = Path(d)
            small.write(out)
            report = {"rows": {}, "commands": small.COMMANDS}
            small.measure(report, out, list(small.DOCUMENTS), 4, out / "report.json")
            self.assertEqual(json.loads((out / "report.json").read_text()), report)
        self.assertEqual(list(report["rows"]), list(small.DOCUMENTS))
        for row in report["rows"].values():
            self.assertEqual({name: m["cycles"] for name, m in row["median"].items()},
                             dict(zip(small.COMMANDS, (2000, 3000, 100, 2500, 1000))))
            self.assertEqual(row["passes"]["blood"], small.CYCLES // 100)
            self.assertEqual({len(n) for s in row["counters"].values() for n in s.values()}, {4})
            self.assertEqual([len(row["load_1m"]), len(row["started"])], [4, 4])

    def test_both_loops_do_the_same_work(self):
        """small.vel keeps the calls of columns.vel, with the check on every pass."""
        here = Path(run.__file__).parent
        texts = [(here / name).read_text() for name in ("small.vel", "columns.vel")]
        calls = [re.findall(r"json\.\w+\([^)]*\)", text) for text in texts]
        self.assertEqual([c.replace("streamBytes(source", "stream(doc") for c in calls[0]], calls[1])
        self.assertIn("for pass in 0..times {\n        state = array(17)\n", texts[0])


class Short(unittest.TestCase):
    """The second official runs, beside the first ones."""

    def report(self, kind, hour, minute, new=True, **cpu):
        programs = {"small": ["vela-small", "vela", *results.RIVALS], "values": ["vela-small", "vela", *results.RIVALS, short.BEFORE],
                    "controls": [n for n in results.NAMES if n not in ("blood-once", "blood-kernel-once")]}.get(kind, ["vela", *results.RIVALS])
        files = {"small": ["small-decimal.json", "small-point.json"], "values": ["value-true.json"], "numbers": ["doubles.json"],
                 "extended": ["twitter.json", "mixed.json"]}.get(kind, list(results.FILES))
        turns = short.TURNS[kind] if new else results.TURNS
        unit = 1 if kind in short.OURS else 1e6
        base = {n: {"vela": 50, "vela-small": 50, short.BEFORE: 45}.get(n, 50 if n.startswith("vela") else 100) for n in programs}
        base.update({n: v for n, v in cpu.items() if n in base})
        row = {"bytes": 5, "passes": dict.fromkeys(programs, 1000) if kind in short.OURS else 2,
               **run.summary({n: {key: [v * unit + turn / 1000 for turn in range(turns)] for key in counters.KEYS} for n, v in base.items()},
                             [3.0] * turns, [f"2027-01-02T{hour:02}:{minute:02}:{n:02}Z" for n in range(turns)])}
        hashes = {n: ("new" if new and n != short.BEFORE else "old") if n.startswith("vela") else "same" for n in programs}
        data = Report.data(Report(), hour)
        data.update(rows={file: {**row, "counters": dict(row["counters"]), "median": dict(row["median"])} for file in files}, rounds=turns,
                    order=run.schedule(programs, turns), commands=dict.fromkeys(programs, []), revision=("b" if new else "a") * 40, binaries_sha256=hashes,
                    inputs_sha256=dict.fromkeys(files, "input"))
        return data

    def sets(self, kinds=tuple(short.TURNS), **cpu):
        first = {kind: [self.report(kind, 5, 2 * n + k, False) for k in (0, 1)] for n, kind in enumerate(short.TURNS) if kind != "values"}
        now = {kind: [self.report(kind, 10, 2 * n + k, **cpu.get(kind, {})) for k in (0, 1)] for n, kind in enumerate(short.TURNS) if kind in kinds}
        lines = []
        for n, kind in enumerate(short.TURNS):
            for k, word in enumerate(("one", "two")):
                if kind in kinds:
                    lines += [f"{when} {kind}-{word} 2027-01-02T10:{2 * n + k:02}:{at}Z fseventsd 1719:{2 * n + k:02}.{part} load 2.85 3.39 3.15"
                              for when, at, part in (("before", "00", "00"), ("after", "50", "50"))]
        broken_ = {"documents": 2, "valid": 4, "seconds": 20, "failed": [], "unread": [], "found": {"stream": {"vela": {"refused": [1, 2]}}},
                   "binaries_sha256": {"stream": {n: "new" if n.startswith("vela") else "same" for n in results.NAMES}}}
        return first, now, "\n".join(lines) + "\n", broken_, None, "folder"

    def page(self, *args):
        return results.render({**short.fill(*args), "newer": ""}, "short.md")

    def test_page(self):
        page = self.page(*self.sets())
        self.assertNotIn("{{", page)
        self.assertIn("- **Small documents:** Vela wins 6 of 6 comparisons. In the first runs, it won 6 of 6.", page)
        self.assertIn("- **Single values:** Vela wins 3 of 3 comparisons. These were not in the first runs.", page)
        self.assertIn("- **Worse:** none\n- **Better:** none\n", page)
        self.assertIn("No run was stopped or repeated.", page)
        self.assertIn("fseventsd, a macOS service, used 1% of one core while they ran.", page)
        self.assertIn("| `true` | 50.0 / 50.0 | 100.0 / 100.0 | 100.0 / 100.0 | 100.0 / 100.0 | 45.0 / 45.0 | win, 50% less | win, 50% less | win, 50% less | +11% / +11% |", page)
        self.assertIn("The first runs used Vela at `aaaaaaa` and these use `bbbbbbb`.", page)
        self.assertNotIn("We did not run these groups", page)
        self.assertIn("differs between the two sets by 0.0% in the median and by at most 0.0%.", page)
        # The turns that the text names are those of the runs.
        self.assertEqual([short.TURNS[k] for k in ("small", "values", "public", "numbers", "extended", "controls")], [30, 30, 24, 24, 24, 42])
        self.assertIn("30 for the small documents and the single values, 24 for the other files and 42 for the controls", page)

    def test_losses_come_first(self):
        """A loss against one rival stands in the first lines, and a verdict that got worse before the better ones."""
        page = self.page(*self.sets(small={"blood": 40, "rust": 50}))
        self.assertIn("- **Small documents:** Vela loses 2, has no clear lead in 2 and wins 2 of 6 comparisons. In the first runs, it won 6 of 6.\n"
                      "  - Loses to Blood: `[0.1]` (1.25× / 1.25×) and Two coordinates (1.25× / 1.25×)\n"
                      "  - No clear lead over Rust: `[0.1]` (1.00× / 1.00×) and Two coordinates (1.00× / 1.00×)\n"
                      "- **Public files:** Vela wins 9 of 9", page)
        self.assertIn("- **Worse:**\n  - Against Blood: `[0.1]` (from win to loss) and Two coordinates (from win to loss)\n"
                      "  - Against Rust: `[0.1]` (from win to no clear lead) and", page)
        # Vela against itself is never a verdict, however large the change.
        self.assertEqual(short.brief({"a": "`[]`, 2 bytes", "b": "Decimals, 793 bytes", "c": "Decimals, 3,193 bytes"}),
                         {"a": "`[]`", "b": "Decimals of 793 bytes", "c": "Decimals of 3,193 bytes"})
        page = self.page(*self.sets(small={"vela-small": 10}))
        self.assertIn("| -80% / -80% |", page)
        self.assertIn("- **Better:** none\n", page)

    def test_groups_left_out(self):
        first, now, text, *rest = self.sets(("small", "public", "numbers"))
        page = self.page(first, now, text, *rest)
        self.assertNotIn("{{", page)
        self.assertIn("We did not run these groups again: single values, more documents and controls.", page)
        self.assertIn("We have no two new runs of the controls.", page)
        now["numbers"].pop()
        page = self.page(first, now, "\n".join(line for line in text.splitlines() if "numbers-two" not in line), *rest)
        self.assertIn("These have only one run, which is not enough for a verdict: number files.", page)
        self.assertNotIn("- **Number files:**", page)
        for kind in ("small", "public"):
            with self.assertRaisesRegex(ValueError, "both runs of the small documents"):
                self.page(first, {k: v for k, v in now.items() if k != kind}, text, *rest)

    def test_only_vela_may_differ(self):
        def change(kind, key, name, value):
            args = self.sets()
            for r in args[1][kind]:
                r[key] = {**r[key], name: value} if name else value
            return args

        for args, text in ((change("numbers", "binaries_sha256", "rust", "other"), "a rival is another program"),
                           (change("controls", "binaries_sha256", "vela-each", "old"), "newer Vela"),
                           (change("values", "binaries_sha256", short.BEFORE, "new"), "both versions"),
                           (change("public", "inputs_sha256", "canada.json", "other"), "documents and the programs"),
                           (change("extended", "revision", "", "c" * 40), "one revision"),
                           (change("small", "order", "", run.schedule(["vela", "vela-small", *results.RIVALS], 30)), "order of small")):
            with self.assertRaisesRegex(ValueError, text):
                self.page(*args)
        self.page(*change("controls", "binaries_sha256", "vela-stream", "old"))
        args = self.sets()
        for r in args[1]["controls"]:
            r["rounds"] = 24
        with self.assertRaisesRegex(ValueError, "42 complete turns"):
            self.page(*args)

    def test_conditions(self):
        first, now, text, *rest = self.sets()
        lines = text.splitlines()
        # A run that stopped leaves its start behind.
        page = self.page(first, now, "\n".join([lines[0].replace("10:00:00", "09:59:00"), *lines]), *rest)
        self.assertIn("These runs stopped early and started again from the beginning: small-one. Their first samples", page)
        for wrong in ([*lines, *lines[:2]], lines[1:], lines[2:], [*lines[:1], "something"], [lines[0].replace("10:00:00", "10:00:01"), *lines[1:]]):
            with self.assertRaises(ValueError, msg=wrong[:3]):
                self.page(first, now, "\n".join(wrong), *rest)


class Invented:
    """Invented runs beside the published files. plan is the module of a set."""
    plan = third

    def invented(self, kind, old, hour, factors):
        """A report with the medians of a published one, times a factor for each program."""
        rows = {}
        for file, row in old["rows"].items():
            programs = list(row["counters"])
            if kind == "transforms" and not file.startswith("quote"):
                programs.append(third.CONTROL)
            turns = len(third.latin.complete(programs, 24)) if kind == "transforms" else self.plan.TURNS[kind]
            cost = {n: row["median"]["vela" if n == third.CONTROL else n]["cpu_ns"] * factors.get(n, 1) for n in programs}
            samples = {n: {"cpu_ns": [c * (1 + k / 1e5) for k in range(turns)], "cycles": [4 * c * (1 + k / 1e5) for k in range(turns)]} for n, c in cost.items()}
            rows[file] = {**row, "counters": samples, "started": [f"2027-01-03T{hour:02}:00:{k:02}Z" for k in range(turns)], "load_1m": [3.0] * turns,
                          "median": {n: {key: statistics.median(v) for key, v in s.items()} for n, s in samples.items()}}
            if kind == "transforms":
                rows[file]["order"] = third.latin.complete(programs, 24)
        hashes = {n: "new" if n.startswith("vela") else d for n, d in old["binaries_sha256"].items()}
        data = {**old, "rows": rows, "rounds": self.plan.TURNS[kind], "revision": "c" * 40, "priority": {"nice": 0}, "binaries_sha256": hashes}
        if kind == "transforms":
            hashes[third.CONTROL] = "new"
            data["commands"] = {**old["commands"], third.CONTROL: None}
        else:
            data["order"] = run.schedule(list(old["commands"]), self.plan.TURNS[kind])
        return data

    def sets(self, kinds=None, **factors):
        kinds = kinds or self.plan.TURNS
        here = build.ROOT / "bench/results"
        before = {kind: third.load(here / folder, [kind])[kind] for kind, folder in self.plan.PREVIOUS.items()}
        now = {kind: [self.invented(kind, before[kind][0], 2 * n + k, factors.get(kind, {})) for k in (0, 1)] for n, kind in enumerate(self.plan.TURNS) if kind in kinds}
        for r in now.get("values", ()):
            r["binaries_sha256"][third.BEFORE] = before["small"][0]["binaries_sha256"]["vela-small"]
        for r in now.get("filter", ()):
            r["builds"] = {**r["builds"], "vela": {"binary_sha256": "new"}}
        text = "".join(f"{when} {kind}-{word} 2027-01-03T{2 * n + k:02}:{at}Z fseventsd {2 * n + k}:{part}.00 load 2 3 3\n" for n, kind in enumerate(self.plan.TURNS)
                       if kind in kinds for k, word in enumerate(("one", "two")) for when, at, part in (("before", "00:00", "00"), ("after", "00:50", "50")))
        control, (broken_, wrong) = ([pages.adapt(json.loads((here / "v0.9-mac-json-transforms" / f"balanced-{n}.json").read_text())) for n in ("one", "two")],
                                     (json.loads((here / name).read_text()) for name in ("v0.9-mac-json-short/broken.json", "v0.9-mac-json-transforms/malformed.json")))
        broken_["binaries_sha256"]["stream"]["vela-small"] = "new"
        for programs in wrong["programs"].values():
            programs["vela"]["sha256"] = "new"
        return before, control, now, text, broken_, wrong, json.loads((here / short.FIRST / "variants.json").read_text()), "folder"


class Third(Invented, unittest.TestCase):
    """The third official runs, beside the published files of the first two."""

    def page(self, *args):
        return results.render(third.fill(*args), "third.md")

    def test_page(self):
        page = self.page(*self.sets())
        self.assertNotIn("{{", page)
        # The same medians give the published verdicts, in every group.
        self.assertIn("- **Small documents:** Vela loses 17, has no clear lead in 2 and wins 8 of 27 comparisons. In the published runs, it lost 17, had no clear lead in 2 and won 8 of 27.\n"
                      "  - Loses to Blood: `[]` (6.23× / 6.23×)", page)
        self.assertIn("- **Single values:** Vela loses 12 of 12 comparisons. In the published runs, it lost 12 of 12.", page)
        # The same medians with more turns turn a near miss into a loss. The rules on the page say that this can happen.
        self.assertIn("- **Record filter:** Vela loses 1, has no clear lead in 1 and wins 26 of 28 comparisons. In the published runs, it had no clear lead in 2 and won 26 of 28.\n"
                      "  - Loses to Rust with LTO: `mixed` (1.03× / 1.03×)", page)
        self.assertIn("- **Transforms, programs that check less:** Vela loses 3 and has no clear lead in 1 of 4 comparisons. In the published runs, it lost 3 and had no clear lead in 1 of 4.\n"
                      "  - Loses to `simdjson::minify`: minify records (3.63× / 3.63×)", page)
        self.assertIn("- **Worse:**\n  - Record filter against Rust with LTO: `mixed` (from no clear lead to loss)\n- **Better:**\n  - With a UTF-8 check in every pass, transforms against simdjson On-Demand: filter records (from loss to no clear lead)\n", page)
        self.assertIn("The published ones", self.page(*self.sets(("small", "values", "filter", "transforms"))).replace("[published ones]", "The published ones"))
        self.assertIn("`ccccccc`", page)
        self.assertIn("No run was stopped or repeated.", page)

    def test_losses(self):
        """A loss in any group stands at the top, with its name."""
        page = self.page(*self.sets(filter={"blood": 0.1, "vela": 0.9}, transforms={"rust raw": 0.1, third.CONTROL: 20}))
        self.assertIn("- **Record filter:** Vela loses 7 and wins 21 of 28 comparisons. In the published runs, it had no clear lead in 2 and won 26 of 28.\n  - Loses to Blood: `array`", page)
        self.assertRegex(page, r"- \*\*Transforms:\*\* Vela loses 1 and wins 40 of 41 comparisons\..*\n  - Loses to Rust, raw: filter records \(")
        self.assertRegex(page, r"- \*\*Transforms with a UTF-8 check in every pass:\*\* Vela loses \d+ ")
        self.assertRegex(page, r"- \*\*Worse:\*\*\n  - Record filter against Blood: `array` \(from win to loss\)")

    def test_groups_left_out(self):
        page = self.page(*self.sets(("small", "values", "filter", "transforms")))
        self.assertNotIn("{{", page)
        self.assertIn("We did not run these groups again: public files and number files.", page)
        self.assertNotIn("- **Public files:**", page)
        page = self.page(*self.sets(("small",)))
        self.assertNotIn("{{", page)
        self.assertIn("[published ones](../v0.9-mac-json-filter/README.md) stay the latest", page)
        args = self.sets()
        args[2]["transforms"].pop()
        args = [*args[:3], "".join(line for line in args[3].splitlines(True) if "transforms-two" not in line), *args[4:]]
        page = self.page(*args)
        self.assertIn("only one run, which is not enough for a verdict: transforms.", page)
        self.assertNotIn("- **Transforms:**", page)

    def test_refused(self):
        def change(work):
            args = self.sets()
            work(args)
            return args

        def each(kind, key, **new):
            def work(args):
                for r in args[2][kind]:
                    r[key] = {**r[key], **new}
            return work

        for work, text in ((each("filter", "binaries_sha256", blood="x"), "a rival is another program"), (each("transforms", "binaries_sha256", rust="x"), "a rival is another"),
                           (each("small", "binaries_sha256", **{"vela-small": self.sets()[0]["small"][0]["binaries_sha256"]["vela-small"]}), "newer Vela"),
                           (each("values", "binaries_sha256", **{third.BEFORE: "new"}), "small program of the second"),
                           (each("filter", "inputs_sha256", **{"filter-array.json": "x"}), "documents of the published runs"),
                           (each("filter", "builds", rust={}), "built in another way"),
                           (lambda args: args[2]["filter"][0].update(revision="d" * 40), "one revision"),
                           (lambda args: [r["rows"]["minify records"].update(order=pages.rotation(list(r["rows"]["minify records"]["counters"]), 28)) for r in args[2]["transforms"]], "not balanced"),
                           (lambda args: args[4]["binaries_sha256"]["stream"].update({"vela-small": "x"}), "other programs"),
                           (lambda args: args[5]["programs"]["minify"]["vela"].update(sha256="x"), "another build")):
            with self.assertRaisesRegex(ValueError, text):
                self.page(*change(work))

    def test_rules(self):
        """The turns that a program has to lead come from the sign test and the size of the group."""
        text = (Path(third.__file__).parent / "third.md").read_text()
        compare = verdict.native().compare

        def least(pairs, turns):
            return next(k for k in range(turns // 2, turns + 1) if compare([1] * k + [3] * (turns - k), [2] * turns, 0.05 / pairs)["sign_test_p"] <= 0.05 / pairs)

        self.assertEqual([least(28, 30), least(28, 24)], [24, 20])
        self.assertIn("ahead in 24 of 30 turns, and before in 20 of 24", text)
        self.assertEqual([least(41, n) for n in (30, 24, 28, 20)], [25, 21, 23, 18])
        self.assertIn("ahead in 25, 21 or 23 of them, and before in 18 of 20", text)
        self.assertEqual([len(third.latin.complete(range(n), third.TURNS["transforms"])) for n in (5, 8, 7)], [30, 24, 28])
        for kind, programs in (("small", 5), ("values", 6), ("filter", 5), ("public", 4), ("numbers", 4)):
            third.latin.orders(list(range(programs)), third.TURNS[kind])
        # 24 turns are no complete order for the five programs of the filter.
        with self.assertRaises(ValueError):
            third.latin.orders(list(range(5)), pages.TURNS["filter"])

    def test_link_to_later_runs(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(results.newer(Path(d) / "old", "new", "x", "y"), "")
            (Path(d) / "new").mkdir()
            (Path(d) / "new/small-one.json").write_text("{}")
            self.assertIn("**[Later runs](../new/README.md)", results.newer(Path(d) / "old", "new", "x", "y"))
            self.assertNotIn("fourth", results.newer(Path(d) / "old", "new", "x", "y", "last"))
            (Path(d) / "last").mkdir()
            (Path(d) / "last/small-one.json").write_text("{}")
            self.assertIn("The [fourth runs](../last/README.md) did that again. This page", results.newer(Path(d) / "old", "new", "x", "y", "last"))


class Fourth(Invented, unittest.TestCase):
    """The fourth official runs, beside the published files of the third."""
    plan = fourth
    ALL = tuple(fourth.TURNS)

    def sets(self, kinds=ALL, code="new", program="new", **factors):
        before, _, now, text, broken_, _, search, folder = super().sets(kinds, **factors)
        for reports in now.values():
            for r in reports:
                r["source_sha256"] = {**r["source_sha256"], "hash.s": code, "cli.vel": program}
        for r in now.get("filter", ()):
            r["builds"]["vela"]["source_sha256"] = program
            for file, row in r["rows"].items():
                for n, peak in {"vela": 4e7, **{n: before["filter"][0]["rows"][file]["median"][n]["peak_rss"] for n in pages.FILTERS}}.items():
                    row["median"][n]["peak_rss"] = peak
        return [before, now, text, broken_, search, folder, broken_["binaries_sha256"]["minify"]["vela"]]

    def page(self, *args):
        return results.render(fourth.fill(*args), "fourth.md")

    def old_program(self):
        return self.sets()[0]["filter"][0]["builds"]["vela"]["source_sha256"]

    def test_page(self):
        page = self.page(*self.sets())
        self.assertNotIn("{{", page)
        self.assertNotIn("second runs took", page)
        # The same medians give the verdicts of the third runs.
        self.assertIn("- **Small documents:** Vela loses 16 and wins 11 of 27 comparisons. In the published runs, it lost 16 and won 11 of 27.\n  - Loses to Blood: `[]` (4.28× / 4.28×)", page)
        self.assertIn("- **Single values:** Vela loses 12 of 12 comparisons. In the published runs, it lost 12 of 12.", page)
        self.assertIn("In the same turns, the small program of the third runs took:", page)
        self.assertIn("| Document | vs Blood, third runs | vs Blood, now |", page)
        for text in ("Up to seven strings have a loop of their own.", "hash code from before this change.", "is not the one of the published runs.**", "above 79,691,756 bytes",
                     "[Its section](#record-filter)", "`small`, `values`, `filter` and `numbers` each have"):
            self.assertIn(text, page)
        self.assertNotIn("**Transforms:** Vela", page)
        self.assertIn("Their Vela program is byte for byte that of the third runs.", page)
        self.assertIn("because it shares code with the others", self.page(*self.sets()[:-1], "older"))
        self.assertRegex(page, r"\| `array` \| 15\.1 \| 30\.6 / 30\.6 \| 40\.0 / 40\.0 \| 17\.2 / 17\.2 \| 18\.6 / 18\.6 \|")
        self.assertNotIn("malformed.json", page)

    def test_losses(self):
        page = self.page(*self.sets(filter={"vela": 3}, small={"vela-small": 2}))
        self.assertRegex(page, r"- \*\*Record filter:\*\* Vela loses \d+ .*In the published runs, it had no clear lead in 2 and won 26 of 28\.\n  - Loses to Rust: `array`")
        self.assertRegex(page, r"- \*\*Worse:\*\*\n  - Small documents against Blood: 8 decimals \(from win to loss\)")

    def test_published_filter(self):
        """Without a new Vela program, the filter takes no part and the page says why."""
        kinds, old = [kind for kind in self.ALL if kind != "filter"], self.old_program()
        page = self.page(*self.sets(kinds, program=old))
        self.assertNotIn("{{", page)
        self.assertIn("We did not run these groups again: record filter.", page)
        self.assertIn("A new version of the Vela program was not ready before these runs", page)
        self.assertNotIn("We changed the Vela program itself", page)
        self.assertIn("`small`, `values` and `numbers` each have", page)
        # A group that ran out of time is another case.
        self.assertIn("is not the one of the published runs.**", self.page(*self.sets(kinds)))
        with self.assertRaisesRegex(ValueError, "needs its new Vela program"):
            self.page(*self.sets(program=old))
        for source, count in ((old, 4), ("new", 5)):
            with mock.patch.object(build, "digest", lambda _: source):
                self.assertEqual(len(fourth.groups()), count)
                self.assertEqual("filter" in fourth.groups(), count == 5)

    def test_published_hash(self):
        page = self.page(*self.sets(code=fourth.HASH))
        self.assertNotIn("Hash of keys and strings", page)
        self.assertIn("This code has not changed since.", page)
        args = self.sets()
        args[1]["small"][0]["source_sha256"]["hash.s"] = "other"
        with self.assertRaisesRegex(ValueError, "same sources"):
            self.page(*args)

    def test_two_speeds(self):
        """The published samples show the two speeds that the third page names, and even samples show none."""
        args = self.sets()
        page = self.page(*args)
        self.assertRegex(page, r"\| `0\.1` \| Vela \| 10 / 11, \+31% cycles \| 161 / 164 \| 0 / 0 \| \d+ / \d+ \|")
        self.assertRegex(page, r"\| `48213` \| Vela \| 8 / 11, \+20% cycles \| 125 / 125 \| 0 / 0 \| \d+ / \d+ \|")
        self.assertRegex(page, r"\| `\[0\.1\]` \| Vela \| 7 / 5, \+27% cycles \| 167 / 161 \| 0 / 0 \| \d+ / \d+ \|")
        self.assertNotIn("Added after the runs", page)
        self.assertRegex(page, r"\| `\[6\.02214076e23\]` \| Rust \| 7 / 3, ")
        for turn, much in ((0, 1.3), (9, 1.3), (20, 1.3), (25, 1.11)):
            args[1]["values"][1]["rows"]["value-true.json"]["counters"][third.BEFORE]["cycles"][turn] *= much
        self.assertRegex(self.page(*args), r"\| `true` \| Vela of the third runs, in the same turns \|  \|  \| 0 / 3, \+30% cycles \| \d+ / \d+ \|")
        even = [{"rows": {"small-empty.json": {"bytes": 2, "counters": {n: {"cycles": [1.0] * 30} for n in ("vela-small", *results.RIVALS)}}}}] * 2
        self.assertEqual(fourth.speeds({"small": even}, {"small": even}), "No program ran at two speeds, in either set.")

    def test_hindsight(self):
        """The paragraph added after the runs takes its numbers from them, and refuses samples that do not fit."""
        here = build.ROOT / "bench/results"

        def sets():
            return third.published(here, fourth.PREVIOUS), third.load(here / "v0.9-mac-json-fourth", fourth.TURNS)

        text = fourth.hindsight(*sets())
        for part in ("Its fastest process needed 154 cycles, and the slowest one of the third runs 151.", "from 125 / 125 to 157 / 157 cycles, or from 30.8 / 30.9 to 38.9 / 38.9 ns",
                     "with 159 / 159 cycles. We do not know why.", "+27% for `48213`", "had 4 / 4 in the same turns"):
            self.assertIn(part, text)

        def faster(now):
            now["values"][0]["rows"]["value-integer.json"]["counters"]["vela-small"]["cycles"][3] *= 0.8

        def fitted(now):
            for r in now["values"]:
                r["rows"]["value-decimal.json"]["counters"][third.BEFORE]["cycles"] = [172.0] * 30

        def other(now):
            now["values"][0]["binaries_sha256"][third.BEFORE] = "x"

        for change, error in ((faster, "describes other samples"), (fitted, "describes other samples"), (other, "not the one of the third runs")):
            before, now = sets()
            change(now)
            with self.assertRaisesRegex(ValueError, error):
                fourth.hindsight(before, now)
        # The top of the page points there, right below the sentence that it corrects.
        self.assertIn("The unchanged Vela program of the third runs differs by up to 27%", fourth.pointer(*sets()))
        self.assertRegex((here / "v0.9-mac-json-fourth/README.md").read_text(), r"how much the Mac alone can change a time\.\n\n\*\*Added after the runs:\*\* This limit does not")
        # Later runs with the same plan get no such paragraph.
        before, now = sets()
        now["small"][0]["revision"] = "c" * 40
        self.assertEqual((fourth.hindsight(before, now), fourth.pointer(before, now)), ("", ""))

    def test_rules(self):
        """Only the groups differ from the third runs."""
        self.assertEqual(fourth.TURNS, {kind: turns for kind, turns in third.TURNS.items() if kind != "transforms"})
        self.assertEqual(list(fourth.EXPECTED), list(fourth.TURNS))
        text = " ".join((Path(fourth.__file__).parent / "fourth.md").read_text().split())
        self.assertIn("ahead in 24 of 30 turns, or in 20 of 24", text)
        compare = verdict.native().compare
        for kind, pairs in (("small", 27), ("values", 12), ("filter", 28), ("public", 9), ("numbers", 12)):
            turns = fourth.TURNS[kind]
            least = next(k for k in range(turns // 2, turns + 1) if compare([1] * k + [3] * (turns - k), [2] * turns, 0.05 / pairs)["sign_test_p"] <= 0.05 / pairs)
            self.assertEqual(least, {30: 24, 24: 20}[turns])


class Rerun(unittest.TestCase):
    def measure(self, folder, out, commands, minutes=None, stop=None):
        """Run the real loop with programs that only write their report, and take the expected time."""
        clock = [0]

        def python(*args, **_):
            path = Path(args[-1])
            commands.append(path.name)
            clock[0] += third.EXPECTED[path.name.split("-")[1]]
            path.write_text("{}")
            if path.name == stop:
                raise KeyboardInterrupt

        # Keep the real condition log, but don't depend on a running
        # macOS file system daemon for these offline scheduling tests.
        def inspect(command, **kwargs):
            outputs = {("pgrep", "-x", "fseventsd"): "123\n", ("ps", "-o", "time=", "-p", "123"): "0:01.00\n"}
            return subprocess.CompletedProcess(command, 0, stdout=outputs[tuple(command)])

        with mock.patch.multiple(rerun, python=python, revision=lambda: "r", hashes=lambda _: {}, rivals=lambda _: 0,
                                 subprocess=mock.Mock(run=inspect)), \
                mock.patch.object(run.lock, "refuse_held_back"), mock.patch.object(run.lock, "PATH", str(out / "lock")), \
                mock.patch.object(rerun.time, "monotonic", lambda: clock[0]), contextlib.redirect_stdout(io.StringIO()) as said:
            rerun.measure(out, folder, minutes)
        return said.getvalue()

    def test_resume(self):
        """Finished runs stay, and a stopped one starts again and leaves a trace."""
        with tempfile.TemporaryDirectory() as d:
            out, folder, commands = Path(d) / "out", Path(d) / "folder", []
            out.mkdir()
            (out / "rerun.json").write_text('{"revision": "r", "binaries_sha256": {}}')
            (out / "broken.json").write_text("{}")
            (out / "malformed.json").write_text("{}")
            with self.assertRaises(KeyboardInterrupt):
                self.measure(folder, out, commands, stop="measured-filter-two.json")
            self.assertEqual(sorted(p.name for p in folder.glob("*.json")), ["broken.json", "filter-one.json", "malformed.json", "small-one.json", "small-two.json", "values-one.json", "values-two.json"])
            commands.clear()
            self.assertIn("all done", self.measure(folder, out, commands))
            self.assertEqual(commands[0], "measured-filter-two.json")
            self.assertEqual(len(commands), 2 * len(third.TURNS) - 5)
            self.assertTrue((out / "measured-filter-two-stopped-1.json").exists())
            done, stopped = short.spans((folder / "conditions.txt").read_text())
            self.assertEqual((len(done), stopped), (12, ["filter-two"]))
            self.assertEqual(len(list(folder.glob("*-one.json")) + list(folder.glob("one.json"))), len(third.TURNS))
            self.measure(folder, out, commands)
            self.assertEqual(len(commands), 7)

    def test_taken_lock(self):
        """Nothing starts while another program holds the lock, and no start is noted."""
        with tempfile.TemporaryDirectory() as d:
            out, commands, path = Path(d), [], str(Path(d) / "lock")
            (out / "rerun.json").write_text('{"revision": "r", "binaries_sha256": {}}')
            (out / "broken.json").write_text("{}")
            (out / "malformed.json").write_text("{}")
            hold = "import fcntl, sys; f = open(sys.argv[1], 'a'); fcntl.flock(f, fcntl.LOCK_EX); print('held', flush=True); sys.stdin.read()"
            with subprocess.Popen([sys.executable, "-c", hold, path], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as other:
                other.stdout.readline()
                with contextlib.redirect_stderr(io.StringIO()) as said, self.assertRaises(SystemExit) as stopped:
                    self.measure(out / "folder", out, commands)
                other.stdin.close()
            self.assertEqual((stopped.exception.code, commands, (out / "folder").exists()), (4, [], False))
            self.assertIn("another program holds the benchmark lock", said.getvalue())
            self.assertIn("all done", self.measure(out / "folder", out, commands))

    def test_clean_checkout(self):
        """A change, a staged change and a new file all stop the runs. Only new results may lie around."""
        with tempfile.TemporaryDirectory() as d, mock.patch.object(build, "ROOT", Path(d)):
            def git(*args):
                return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=d, check=True, capture_output=True, text=True).stdout.strip()

            git("init", "-q")
            source, results_ = Path(d) / "docs/a.md", Path(d) / "bench/results/new/one.json"
            for path in (source, results_):
                path.parent.mkdir(parents=True)
            source.write_text("a")
            git("add", ".")
            git("commit", "-qm", "a")
            results_.write_text("{}")
            self.assertEqual(rerun.revision(), git("rev-parse", "HEAD"))
            source.write_text("b")
            with self.assertRaisesRegex(SystemExit, "docs/a.md"):
                rerun.revision()
            git("add", "docs")
            with self.assertRaisesRegex(SystemExit, "docs/a.md"):
                rerun.revision()
            git("commit", "-qm", "b")
            (Path(d) / "docs/new.vel").write_text("")
            with self.assertRaisesRegex(SystemExit, "docs/new.vel"):
                rerun.revision()

    def test_too_little_time(self):
        """The last groups of the fixed order go first, and both runs of a group have to fit."""
        with tempfile.TemporaryDirectory() as d:
            out, commands = Path(d), []
            (out / "rerun.json").write_text('{"revision": "r", "binaries_sha256": {}}')
            (out / "broken.json").write_text("{}")
            (out / "malformed.json").write_text("{}")
            self.assertIn("no time for public, numbers.", self.measure(out / "folder", out, commands, minutes=6))
            self.assertEqual(len(commands), 8)
        self.assertLess(2 * sum(third.EXPECTED.values()), 7 * 60)
        self.assertEqual(list(third.EXPECTED), list(third.TURNS))

    def test_fourth(self):
        """The plan decides the groups, and its page needs no short malformed documents."""
        for kinds in (list(fourth.TURNS), ["small", "values", "public", "numbers"]):
            with tempfile.TemporaryDirectory() as d, mock.patch.object(rerun, "plan", fourth), mock.patch.object(fourth, "groups", lambda: kinds):
                out, commands = Path(d), []
                (out / "rerun.json").write_text('{"revision": "r", "plan": "fourth", "binaries_sha256": {}}')
                (out / "broken.json").write_text("{}")
                self.assertIn("all done", self.measure(out / "folder", out, commands, minutes=7))
                self.assertEqual(commands, [f"measured-{kind}-{n}.json" for kind in kinds for n in ("one", "two")])
                self.assertFalse((out / "folder/malformed.json").exists())
        self.assertLess(2 * sum(fourth.EXPECTED.values()), 4 * 60)

    def test_hash_code_of_the_controls(self):
        """A changed hash.s only matters to a plan that measures the rivals with it."""
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            (out / "kernel.c").write_text("published")
            small_ = json.loads((build.ROOT / "bench/results/v0.9-mac-json-third/small-one.json").read_text())["binaries_sha256"]["vela-small"]
            hashes = {out / third.BEFORE: small_, out / "rival": "r"}
            with mock.patch.multiple(rerun, plan=fourth, published=lambda: {("stream", "rival"): "r"}, programs=lambda _: {("stream", "rival"): out / "rival"}), \
                    mock.patch.object(build, "digest", hashes.get), mock.patch.object(controls, "assembly", lambda: "changed"):
                with mock.patch.object(fourth, "groups", lambda: list(fourth.TURNS)):
                    self.assertEqual(rerun.rivals(out), 1)
                with mock.patch.object(fourth, "groups", lambda: [*fourth.TURNS, "controls"]):
                    with self.assertRaisesRegex(SystemExit, "hash.s has changed"):
                        rerun.rivals(out)
                    (out / "kernel.c").write_text("changed")
                    self.assertEqual(rerun.rivals(out), 1)
                # A changed rival is refused in any case.
                hashes[out / "rival"] = "x"
                with mock.patch.object(fourth, "groups", lambda: list(fourth.TURNS)), self.assertRaisesRegex(SystemExit, "not the program of the first official runs"):
                    rerun.rivals(out)

    def test_plan_of_a_build(self):
        """A directory belongs to one plan. Those of the third runs did not name it."""
        with tempfile.TemporaryDirectory() as d, mock.patch.multiple(rerun, revision=lambda: "r" * 40, steps=lambda *_: {}, hashes=lambda _: {}, rivals=lambda _: 31):
            out = Path(d)
            for state, plan, fits in (({"revision": "r" * 40, "done": []}, third, True), ({"revision": "r" * 40, "done": []}, fourth, False),
                                      ({"revision": "r" * 40, "plan": "fourth", "done": []}, fourth, True), ({"revision": "s" * 40, "plan": "fourth", "done": []}, fourth, False)):
                (out / "rerun.json").write_text(json.dumps(state))
                with mock.patch.object(rerun, "plan", plan), contextlib.redirect_stdout(io.StringIO()) as said:
                    if fits:
                        rerun.prepare(out, out, out)
                        self.assertIn("groups: small, values, ", said.getvalue())
                    else:
                        with self.assertRaisesRegex(SystemExit, "Use a fresh directory for rrrrrrrr and the fourth runs"):
                            rerun.prepare(out, out, out)

    def test_commands(self):
        for kind, turns in third.TURNS.items():
            words = list(map(str, rerun.command(kind, Path("o"), Path("p"))))
            self.assertEqual(words[words.index("--turns" if kind == "transforms" else "--repeat") + 1], str(turns))
            self.assertEqual(words[-1], "p")


class Priority(unittest.TestCase):
    """Programs inherit a lowered priority, so nothing may be timed with one.
    These tests start real processes, since the tests themselves may run at nice 5."""
    ASK = "import json, sys; sys.path.insert(0, sys.argv[1]); import lock; print(json.dumps(lock.priority()))"

    def state(self, *prefix):
        command = [*prefix, sys.executable, "-B", "-c", self.ASK, str(Path(lock.__file__).parent)]
        return json.loads(subprocess.run(command, capture_output=True, text=True, check=True).stdout)

    def test_lowered(self):
        normal = {"nice": 0, "background": False, "qos": "user interactive", "disk": "default"}
        self.assertEqual(lock.lowered(normal), "")
        self.assertEqual(lock.lowered({"nice": 0}), "")
        self.assertIn("nice -5", lock.lowered({"nice": -5}))
        nice = os.getpriority(os.PRIO_PROCESS, 0) + 5
        self.assertIn(f"nice {nice}", lock.lowered(self.state("nice", "-n", "5")))
        # A program inherits it from the process that measures it.
        self.assertEqual(self.state("nice", "-n", "5", sys.executable, "-c",
                                    "import subprocess, sys; sys.exit(subprocess.call(sys.argv[1:]))")["nice"], nice)

    @unittest.skipUnless(sys.platform == "darwin", "macOS")
    def test_taskpolicy(self):
        self.assertIn("the throttle disk policy", lock.lowered(self.state("taskpolicy", "-d", "throttle")))
        # A busy Mac may never run a process in one of these states, so no test
        # waits for a real one.
        for state, text in (({"background": True}, "the background state"), ({"qos": "utility"}, "the utility QoS class"),
                            ({"qos": "background"}, "the background QoS class")):
            self.assertIn(text, lock.lowered({"nice": 0, **state}))

    @unittest.skipUnless(Path("/bin/zsh").exists(), "no zsh")
    def test_zsh_lowers_what_it_starts_in_the_background(self):
        command = shlex.join([sys.executable, "-B", "-c", self.ASK, str(Path(lock.__file__).parent)])
        for setup, more in (("", 5), ("setopt nobgnice; ", 0)):
            done = subprocess.run(["/bin/zsh", "-fc", f"{setup}{command} & wait"], capture_output=True, text=True, check=True)
            self.assertEqual(json.loads(done.stdout)["nice"], os.getpriority(os.PRIO_PROCESS, 0) + more)

    def test_every_runner_refuses(self):
        here = Path(run.__file__).parent
        runners = [(here / "run.py", "--wall", "{}"), (here / "variants.py", "--json", "{}"),
                   (here.parent / "json" / "run.py", "--turns", "20", "--json", "{}")]
        if run.APPLE:
            runners += [(here / "controls.py", "--json", "{}"), (here / "controls.py", "--table", "--json", "{}"),
                        (here / "controls.py", "--search"), (here / "filters.py", "--json", "{}"),
                        (here / "small.py", "--json", "{}")]
        with tempfile.TemporaryDirectory() as d:
            for runner, *options in runners:
                report = Path(d) / "report.json"
                command = ["nice", "-n", "5", sys.executable, "-B", runner, d, *(o.format(report) for o in options)]
                done = subprocess.run(command, capture_output=True, text=True)
                with self.subTest(runner=runner, options=options):
                    self.assertEqual(done.returncode, 3, done.stderr)
                    self.assertIn("not timing anything: this process has nice", done.stderr)
                    self.assertIn("setopt nobgnice", done.stderr)
                    self.assertEqual(list(Path(d).iterdir()), [])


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
            # A process that measures says how long others kept it waiting.
            code = ("import sys\nsys.path.insert(0, sys.argv[2])\nimport lock\nlock.held_back = lambda: ''\n"
                    "lock.refuse_held_back()\nprint('up', flush=True)\nwith lock.exclusive(sys.argv[1]): pass\n")
            with subprocess.Popen([sys.executable, "-B", "-c", code, path, str(Path(lock.__file__).parent)], stdout=subprocess.PIPE, text=True) as waiting:
                with lock.exclusive(path):
                    self.assertEqual(waiting.stdout.readline(), "up\n")
                    time.sleep(1.2)
                self.assertRegex(waiting.stdout.read(), r"^waited [1-9]\d* s for the benchmark lock\n$")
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
                # Items of 3, 1, 1, 4, 9 and 1 seconds. No batch may plan
                # beyond 8 seconds, and an item that takes longer runs alone.
                clock, batches = [0], []
                with mock.patch.object(lock.time, "monotonic", lambda: clock[0]):
                    for seconds in lock.turns([3, 1, 1, 4, 9, 1], 8, path):
                        batches.append((len(taken), seconds))
                        clock[0] += seconds
                self.assertEqual(batches, [(2, 3), (2, 1), (2, 1), (2, 4), (3, 9), (4, 1)])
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
