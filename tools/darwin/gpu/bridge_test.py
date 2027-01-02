"""Run the Metal bridge with its own kernels and compare every result with C."""
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "packages/vela/bootstrap/gpu"))
from metal import CACHE, caches, environment, needs_device, trial  # noqa: E402

SOURCES = ("bridge_driver.m", "bridge.m", "device.m", "trace.m", "encode.m", "stream.m", "batch.m", "memory.m", "buffers.m")
LINE = re.compile(r"vela-gpu: (dispatch|batch|fallback|summary)((?: [a-z_]+=\S+)+)")


@needs_device(but=("test_off_never_creates_a_device", "test_ranges_that_no_grid_can_number",
                   "test_small_loops_stay_on_the_cpu"))
class Bridge(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.work = Path(temp.name)
        test = ["-DVELA_GPU_TEST"]
        other = test if trial() else []
        builds = {"driver": other, "broken": ["-DBROKEN_SOURCE", *other], "failing": test}
        running = [subprocess.Popen(
            ["/usr/bin/clang", "-arch", "arm64", "-O2", "-fobjc-arc", "-Wall", "-Wextra", "-Werror",
             "-mmacosx-version-min=11.0", *flags, *(HERE / name for name in SOURCES),
             "-framework", "Metal", "-framework", "Foundation", "-o", cls.work / name])
            for name, flags in builds.items()]
        if any([build.wait() for build in running]):
            raise AssertionError("the bridge does not compile without warnings")

    def run_case(self, *args, mode=None, trace=True, program="driver", status=0, **more):
        env = environment(**more)
        if more.get("VELA_GPU_FAIL") == "family" and "VELA_GPU_ANY_DEVICE" not in more:
            # In a trial, accepting any device would win over this failure.
            env.pop("VELA_GPU_ANY_DEVICE", None)
        if mode is not None:
            env["VELA_GPU"] = mode
        if trace:
            env["VELA_GPU_TRACE"] = "1"
        result = subprocess.run([self.work / program, *map(str, args)], env=env, text=True,
                                capture_output=True, timeout=300)
        self.assertEqual(result.returncode, status, result.stdout[-2000:] + result.stderr[-2000:])
        if not status:
            self.assertTrue(result.stdout.endswith("done\n"), result.stdout)
        events = []
        for line in result.stderr.splitlines():
            match = LINE.fullmatch(line)
            if match:
                events.append((match[1], dict(pair.split("=", 1) for pair in match[2].split())))
        self.events, self.errors = events, result.stderr
        return result.stdout

    def of(self, kind):
        return [fields for event, fields in self.events if event == kind]

    def one_fallback(self, reason):
        """One line for the kernel, no dispatch, and a summary that agrees."""
        self.assertEqual([f["reason"] for f in self.of("fallback")], [reason])
        self.assertEqual(self.of("dispatch"), [])
        self.assertEqual(self.of("summary")[0]["dispatches"], "0")
        return self.of("fallback")[0]

    def test_shaders_have_a_cache_of_their_own(self):
        # Without it every test run slows down other programs, see metal.py.
        self.run_case("lengths", mode="require")
        folder = caches() / os.environ[CACHE]
        # The system may store them a moment after the program has ended.
        late = time.monotonic() + 5
        while not (found := [*folder.glob("com.apple.metal/*/*.data")]) and time.monotonic() < late:
            time.sleep(0.05)
        self.assertTrue(found, "the shaders went to another folder")

    def test_lengths_and_ranges_match_the_cpu(self):
        # require makes a silent CPU run impossible.
        self.run_case("lengths", mode="require")
        sizes = {int(f["n"]) for f in self.of("dispatch")}
        self.assertLessEqual({1, 31, 32, 33, 1023, 1024, 1025, (1 << 20) + 3}, sizes)
        self.assertNotIn(0, sizes)
        for fields in self.of("dispatch"):
            self.assertEqual(list(fields), ["kernel", "place", "n", "gpu_ns", "wall_ns", "zero_copy", "copied_bytes"])
            self.assertGreater(int(fields["gpu_ns"]), 0)
            self.assertGreater(int(fields["wall_ns"]), int(fields["gpu_ns"]))
        summary, = self.of("summary")
        self.assertEqual(list(summary), ["device", "dispatches", "fallbacks", "setup_ns"])
        self.assertEqual(int(summary["dispatches"]), len(self.of("dispatch")))
        self.assertEqual(summary["fallbacks"], "0")
        self.assertTrue(summary["device"].startswith("Apple_"))
        # Even if the program ends before the last kernel is compiled.
        self.assertGreater(int(summary["setup_ns"]), 0)

    def test_planes_through_views(self):
        self.run_case("planes", mode="require")
        self.assertIn(1019 * 1029, {int(f["n"]) for f in self.of("dispatch")})

    def test_each_fault_restores_the_arrays(self):
        self.run_case("faults", mode="force")
        self.assertEqual([(f["reason"], f["code"]) for f in self.of("fallback")],
                         [("fault", code) for code in "12341"])
        # A fault does not retire the kernel.
        self.assertEqual(len(self.of("dispatch")), 1)
        self.run_case("faults", mode="require", status=70)
        self.assertIn("VELA_GPU=require, but the loop in trapped (trap) did not complete", self.errors)

    def test_a_kernel_that_keeps_faulting_pauses(self):
        self.run_case("subnormal")
        seen = [(f["reason"], int(f["code"])) for f in self.of("fallback")]
        # Loops 1, 3, 7, 15 and 31 fault, each followed by a longer pause. The
        # last pause ends in the good loops, and the rest of them run.
        self.assertEqual(seen, [step for n in range(1, 6) for step in (("fault", 4), ("backoff", 2 ** n - 1))])
        self.assertEqual(len(self.of("dispatch")), 80 - 31 - 31)
        self.assertEqual(self.of("summary")[0]["fallbacks"], "62")
        self.run_case("subnormal", mode="force")
        self.assertEqual([f["reason"] for f in self.of("fallback")], ["fault"] * 40)

    def test_batches_match_the_cpu(self):
        self.run_case("batches", mode="require")
        batches = self.of("batch")
        self.assertEqual(len(batches), 38)
        self.assertEqual(self.of("fallback"), [])
        for fields in batches:
            self.assertEqual(list(fields), ["place", "steps", "dispatches", "gpu_ns", "wall_ns", "zero_copy", "copied_bytes"])
            self.assertEqual(int(fields["dispatches"]), 3 * int(fields["steps"]))
            self.assertGreater(int(fields["gpu_ns"]), 0)
        self.assertEqual(int(self.of("summary")[0]["dispatches"]), sum(int(f["dispatches"]) for f in batches))

    def test_a_broken_batch_restores_every_array(self):
        self.run_case("broken", mode="force")
        self.assertEqual([(f["kernel"], f["reason"], f["code"]) for f in self.of("fallback")[:8]], [("batch", "fault", "4")] * 8)
        self.assertEqual([f["reason"] for f in self.of("fallback")[8:]], ["abandoned"])
        self.assertEqual(self.of("summary")[0]["fallbacks"], "16")
        self.assertEqual(len(self.of("batch")), 1)

    def test_an_empty_range_breaks_a_batch(self):
        # No columns, no rows, neither, an empty range in one dimension and the
        # same for a kernel that never gets a pipeline. Each comes first,
        # second and last.
        for case in range(15):
            with self.subTest(case=case):
                self.run_case("hollow", case, mode="force")
                only = self.one_fallback("range")
                self.assertEqual((only["kernel"], only["detail"]), ("batch", "empty_range_in_a_batch"))
                self.assertEqual(self.of("summary")[0]["fallbacks"], "2")
                self.assertEqual(self.of("batch"), [])
                # With little work the first batch may not wait for the shaders.
                self.run_case("hollow", case, 20000000)
                self.assertLessEqual({f["reason"] for f in self.of("fallback")}, {"compiling", "range"})
                self.assertIn("range", {f["reason"] for f in self.of("fallback")})
                self.assertEqual(self.of("summary")[0]["fallbacks"], "2")

    def test_leaving_in_the_middle_of_a_batch(self):
        for _ in range(5):
            self.run_case("leave", mode="force")
            self.assertEqual(self.of("summary")[0]["dispatches"], "0")

    def test_failures_inside_a_batch(self):
        for point, reason in (("buffer", "memory"), ("encoder", "command"), ("command", "command"),
                              ("command:5", "command"), ("fault", "fault"), ("pipeline:2", "pipeline")):
            with self.subTest(point=point):
                self.run_case("batch", mode="force", program="failing", VELA_GPU_FAIL=point)
                self.assertEqual([f["reason"] for f in self.of("fallback")], [reason])

    def test_a_zero_follows_the_arguments(self):
        # A kernel takes it from there for its divisions, see prelude.vel. The
        # second program fills the words of each call with ones beforehand.
        for more in ({}, {"program": "failing", "VELA_GPU_PIECE_NS": "1000"}):
            self.run_case("spare", mode="require", **more)
            self.assertEqual([f["kernel"] for f in self.of("dispatch")], ["most", "few", "many", "few"] * 2)
            self.assertEqual([f["dispatches"] for f in self.of("batch")], ["40"])
        # The longer loops ran in pieces.
        self.assertTrue(all(int(f.get("pieces", 1)) > 4 for f in self.of("dispatch")[4:]), self.of("dispatch"))
        # Metal takes 512 words, so the last one cannot be an argument.
        self.run_case("over", mode="force")
        self.assertEqual(self.one_fallback("arguments")["place"], "spare512")

    def test_a_long_loop_runs_in_pieces(self):
        # The limit is so low that every loop with enough threads is split. At
        # 1,000 ns the large plane stayed whole after a small one that took less
        # than 2,500, because both have the same estimate here.
        for case in ("spin", "lengths", "planes", "wide", "batches"):
            with self.subTest(case=case):
                self.run_case(case, mode="require", program="failing", VELA_GPU_PIECE_NS="1000" if case == "batches" else "1")
                pieces = [int(f["pieces"]) for f in self.of("dispatch") if "pieces" in f]
                if case != "batches":
                    self.assertGreater(max(pieces), 4)
                    # Each loop counts once.
                    self.assertEqual(int(self.of("summary")[0]["dispatches"]), len(self.of("dispatch")))
        # A grid with few rows is cut across its columns.
        self.run_case("wide", mode="require", program="failing", VELA_GPU_PIECE_NS="1000")
        self.assertTrue(all(int(f["pieces"]) > 2 for f in self.of("dispatch")), self.of("dispatch"))
        # A wrong rate shows only while the device is fast, so on some runs.
        for _ in range(3):
            self.run_case("grows", mode="require", program="failing", VELA_GPU_PIECE_NS="100")
            self.assertGreater(int(self.of("dispatch")[-1].get("pieces", 1)), 4)
        # An ordinary loop stays whole once its rate is known.
        self.run_case("spin", mode="require")
        self.assertNotIn("pieces", self.of("dispatch")[-1])

    def test_only_a_bounded_estimate_starts_a_loop_whole(self):
        # An estimate without the promise may be far too low. With it, one
        # above the limit still says nothing about the time.
        for work, whole in ((100_000_000, True), (40_000_000_000, False)):
            with self.subTest(work=work):
                self.run_case("first", work, mode="require")
                plain, bounded = self.of("dispatch")
                self.assertGreater(int(plain.get("pieces", 1)), 2)
                self.assertEqual("pieces" not in bounded, whole)

    def test_a_thread_that_may_start_over_counts_twice(self):
        for work, whole in ((212_000_000, True), (213_000_000, False)):
            self.run_case("twice", work, mode="require")
            self.assertEqual("pieces" not in self.of("dispatch")[0], whole)
        self.run_case("again")
        self.assertEqual([int(f["n"]) for f in self.of("dispatch")], [200000, 300, 101, 201])
        self.assertEqual([(f["reason"], f.get("detail")) for f in self.of("fallback")], [("cost", "long_iterations")])
        self.assertEqual(self.of("summary")[0]["fallbacks"], "2")

    def test_a_failure_in_a_later_piece_restores_everything(self):
        few = {"mode": "force", "program": "failing", "VELA_GPU_PIECE_NS": "1000"}
        self.run_case("late", **few)
        self.assertEqual([(f["reason"], f["code"]) for f in self.of("fallback")], [("fault", code) for code in "1234"])
        self.assertGreater(int(self.of("dispatch")[0]["pieces"]), 4)
        for point in ("command:3", "encoder:3"):
            self.run_case("spin", VELA_GPU_FAIL=point, **few)
            self.one_fallback("command")

    def test_ranges_that_no_grid_can_number(self):
        self.run_case("ranges", mode="force")
        self.assertEqual(self.one_fallback("range")["kernel"], "scale")
        self.assertEqual(self.of("summary")[0]["fallbacks"], "3")

    def test_off_never_creates_a_device(self):
        self.run_case("lengths", mode="off")
        self.assertEqual({f["reason"] for f in self.of("fallback")}, {"off"})
        self.assertEqual(self.of("summary")[0]["device"], "none")
        self.assertEqual(self.of("summary")[0]["setup_ns"], "0")

    def test_small_loops_stay_on_the_cpu(self):
        self.run_case("small")
        self.one_fallback("cost")
        self.assertEqual(self.of("summary")[0]["fallbacks"], "1000")
        self.assertEqual(self.of("summary")[0]["device"], "none")

    def test_few_or_long_iterations_stay_on_the_cpu(self):
        # With the same work, first 1, 3 and 1,000 iterations are too long by
        # themselves, and then only 1 and 3 are too few to share it.
        for work, taken, first in ((110_000_000_000, [32767, 32768], "long_iterations"),
                                   (400_000_000, [1000, 32767, 32768], "few_iterations")):
            with self.subTest(work=work):
                self.run_case("threads", work)
                self.assertEqual([int(f["n"]) for f in self.of("dispatch")], [1 << 20, *taken])
                self.assertEqual([(f["reason"], f["detail"]) for f in self.of("fallback")], [("cost", first)])
                self.assertEqual(int(self.of("summary")[0]["fallbacks"]), 5 - len(taken))
                self.run_case("threads", work, mode="require")
                self.assertEqual(len(self.of("dispatch")), 6)

    def test_a_loop_that_the_cpu_shortens(self):
        # The CPU makes 64 turns of a linear inner loop at once, so the same
        # estimate is worth a dispatch only if the kernel is not marked.
        every = [1 << 20] + [65536, 65536, 40000, 40000, 1280, 1279, 12794, 12792] * 2
        self.run_case("linear")
        self.assertEqual([int(f["n"]) for f in self.of("dispatch")], [1 << 20, 65536, 40000, 1280, 12794, *every[9:]])
        self.assertEqual([(f["place"], f["reason"], f["detail"]) for f in self.of("fallback")], [("linear", "cost", "linear_steps")])
        self.assertEqual(self.of("summary")[0]["fallbacks"], "4")
        for mode in ("force", "require"):
            self.run_case("linear", mode=mode)
            self.assertEqual([int(f["n"]) for f in self.of("dispatch")], every)
            self.assertEqual(self.of("fallback"), [])
        # A batch counts such loops in the same way, each for all its steps.
        self.run_case("steps")
        self.assertEqual(len(self.of("batch")), 2)
        self.assertEqual([(f["reason"], f["detail"]) for f in self.of("fallback")], [("cost", "linear_steps_in_a_batch")])
        self.run_case("steps", mode="require")
        self.assertEqual(len(self.of("batch")), 3)

    def test_how_long_an_iteration_may_take(self):
        # Up to 100 ms any loop may, and up to 500 ms one that gains ten times.
        self.run_case("holds")
        self.assertEqual([int(f["n"]) for f in self.of("dispatch")], [1 << 20, 1 << 20, 100, 201, 300, 100, 300])
        self.assertEqual([(f["reason"], f.get("detail")) for f in self.of("fallback")][:3],
                         [("cost", "long_iterations")] * 2 + [("cost", "long_iterations_in_a_batch")])
        self.assertEqual(len(self.of("batch")), 3)

    def test_long_iterations_run_in_waves(self):
        # More than the device runs at once would hold it for twice as long.
        for n, pieces in ((4096, None), (4097, "2"), (8191, "2")):
            self.run_case("long", n, mode="require")
            self.assertEqual(self.of("dispatch")[0].get("pieces"), pieces)
        # That holds for the first pieces as well, before any is measured. The
        # limit is so low that no piece grows.
        self.run_case("long", 1 << 20, mode="require", program="failing", VELA_GPU_PIECE_NS="1")
        self.assertEqual(self.of("dispatch")[0]["pieces"], "256")

    def test_a_loop_of_unknown_length_keeps_its_pieces_small(self):
        # Each iteration might use up its budget. So no more than 12,288 run
        # at once before a piece was measured, and then 126,976.
        for n, pieces in ((12288, None), (12289, "2")):
            self.run_case("crowd", n, mode="require")
            self.assertEqual(self.of("dispatch")[0].get("pieces"), pieces)
        # What comes before the long loop is not part of that budget.
        for n, pieces in ((8192, None), (8193, "2")):
            self.run_case("later", n, mode="require")
            self.assertEqual(self.of("dispatch")[0].get("pieces"), pieces)
        self.run_case("crowd", 1 << 22, mode="require")
        # One second, as for known lengths, would make 170 pieces and more.
        self.assertIn(int(self.of("dispatch")[0]["pieces"]), range(34, 120))
        # Small loops of a batch do not share a command before one was measured.
        self.run_case("few", mode="force", program="failing", VELA_GPU_FAIL="command:3")
        self.one_fallback("command")

    def test_iterations_that_turn_out_short_do_not_lift_the_limit(self):
        # The next ones may take as long as the estimate says, here 60 ms. So
        # no more than 65,536 run at once, in the first run and in the next.
        self.run_case("masked", 1 << 22, mode="force")
        self.assertEqual(len(self.of("dispatch")), 2)
        for line in self.of("dispatch"):
            self.assertGreaterEqual(int(line.get("pieces", 1)), 64)
        # Nor does more than one second of them share the command of a batch.
        self.run_case("harmless", mode="force")
        self.assertEqual(len(self.of("batch")), 1)
        self.run_case("harmless", mode="force", program="failing", VELA_GPU_FAIL="command:190")
        self.one_fallback("command")

    def test_long_rows_are_cut(self):
        # One row of 13,000 columns could take too long. So the 100 rows are
        # cut into pieces of 40 columns, with and without a known length.
        self.run_case("rows", mode="require", program="failing", VELA_GPU_PIECE_NS="1")
        self.assertEqual([f["pieces"] for f in self.of("dispatch")], ["325", "325"])

    def test_a_long_iteration_breaks_a_batch(self):
        self.run_case("heavy", 1000)
        # Four offers: two break and each is followed by a pause.
        self.assertEqual([(f["reason"], f["code"], f.get("detail")) for f in self.of("fallback")],
                         [("cost", "0", "long_iterations_in_a_batch"), ("backoff", "1", None), ("backoff", "3", None)])
        self.assertEqual(self.of("summary")[0]["fallbacks"], "4")
        self.assertEqual(self.of("batch"), [])

    def test_the_default_does_not_wait_for_a_shader(self):
        self.run_case("warming")
        self.assertEqual({f["reason"] for f in self.of("fallback")}, {"compiling"})
        self.assertTrue(self.of("dispatch"))
        self.run_case("trap")  # enough work to wait
        self.assertEqual(len(self.of("dispatch")), 1)

    def test_a_wait_in_vain_is_short_and_not_repeated(self):
        # Setup takes more than 200 ms here. A loop that waited 2.9 ms at each
        # offer would be refused some 70 times, and one with 25 ms 8 times.
        for work, least in ((11_649_024, 0), (79_999_996, 0), (100_000_000, 25_000_000), (4_000_000_000, None)):
            with self.subTest(work=work):
                out = self.run_case("hasty", work, program="failing", VELA_GPU_FAIL="slow")
                refused, waited = map(int, re.search(r"refused (\d+) times, first after (\d+) ns", out).groups())
                if least is None:
                    self.assertEqual(refused, 0)
                else:
                    self.assertGreater(refused, 1000)
                    self.assertGreaterEqual(waited, least)
                self.assertEqual(len(self.of("dispatch")), 1)
        # All turns of this one would take the CPU 240 ms, and it needs 4.
        out = self.run_case("hasty linear", 5003 * (7 + 3 * 64000), program="failing", VELA_GPU_FAIL="slow")
        self.assertGreater(int(re.search(r"refused (\d+) times", out)[1]), 1000)

    def test_modes_without_a_trace_are_silent(self):
        for mode in (None, "", "off", "force", "require"):
            self.run_case("trap", mode=mode, trace=False)
            self.assertEqual(self.errors, "")
        self.run_case("trap", mode="required", trace=False, status=70)
        self.assertEqual(self.errors, "vela-gpu: VELA_GPU must be off, force or require\n")

    def test_shaders_that_do_not_build(self):
        self.run_case("trap", mode="force", program="broken")
        self.assertIn("error:", self.one_fallback("library")["detail"])
        self.run_case("absent", mode="force")
        self.assertIn("missing", self.one_fallback("pipeline")["detail"])
        self.assertEqual(self.of("summary")[0]["fallbacks"], "3")
        for program, case in (("broken", "trap"), ("driver", "absent")):
            self.run_case(case, mode="require", program=program, trace=False, status=70)
            self.assertRegex(self.errors, r"\Avela-gpu: VELA_GPU=require, but [^\n]+\n")

    def test_injected_failures(self):
        reasons = {"device": "device", "queue": "device", "library": "library", "pipeline": "pipeline",
                   "buffer": "memory", "encoder": "command", "command": "command", "fault": "fault"}
        for point, reason in reasons.items():
            with self.subTest(point=point):
                self.run_case("trap", mode="force", program="failing", VELA_GPU_FAIL=point)
                self.one_fallback(reason)
                self.run_case("trap", mode="require", program="failing", status=70, VELA_GPU_FAIL=point)
                self.assertIn("VELA_GPU=require, but the loop in trapped (trap)", self.errors)
        for point, detail in (("device", "no_Metal_device"),
                              ("family", r"unsupported_device_Apple_\w+,_which_lacks_Apple7")):
            self.run_case("trap", mode="force", program="failing", VELA_GPU_FAIL=point)
            self.assertRegex(self.one_fallback("device")["detail"], f"^{detail}$")
        # A test build can use a device without Apple7, but not without a device.
        self.run_case("trap", mode="require", program="failing", VELA_GPU_FAIL="family", VELA_GPU_ANY_DEVICE="1")
        self.run_case("trap", mode="force", program="failing", VELA_GPU_FAIL="device", VELA_GPU_ANY_DEVICE="1")
        self.one_fallback("device")
        if trial():
            return  # every program is a test build
        # An ordinary build has no such switches.
        self.run_case("trap", mode="require", VELA_GPU_FAIL="device")
        for name in (b"VELA_GPU_FAIL", b"VELA_GPU_ANY_DEVICE"):
            self.assertNotIn(name, (self.work / "driver").read_bytes())
            self.assertIn(name, (self.work / "failing").read_bytes())

    def test_a_crashed_compiler_loses_only_the_kernel_at_fault(self):
        for nth in range(1, 5):
            self.run_case("lengths", mode="require", program="failing", VELA_GPU_FAIL=f"compiler:{nth}")
            self.assertEqual(self.of("fallback"), [])
        self.run_case("trap", mode="force", program="failing", VELA_GPU_FAIL="compiler:0")
        self.assertEqual(self.one_fallback("pipeline")["detail"], "crashed")

    def test_a_failed_command_retires_only_its_kernel(self):
        self.run_case("lengths", mode="force", program="failing", VELA_GPU_FAIL="command:3")
        self.assertEqual([f["reason"] for f in self.of("fallback")], ["command"])
        self.assertGreater(len(self.of("dispatch")), 10)

    def test_a_forked_child_uses_the_cpu(self):
        out = self.run_case("fork", mode="force")
        self.assertIn("child done\n", out)
        self.assertIn("child status 0\n", out)
        self.assertEqual([f["reason"] for f in self.of("fallback")], ["fork", "fork"])
        child, parent = self.of("summary")
        self.assertEqual((child["device"], child["dispatches"], child["fallbacks"]), ("none", "0", "2"))
        self.assertEqual((parent["dispatches"], parent["fallbacks"]), ("2", "0"))
        self.assertIn("child status 70\n", self.run_case("fork", mode="require"))
        # Fork while another thread is still compiling the shader.
        for _ in range(5):
            self.assertIn("child status 0\n", self.run_case("fork", 5000000))
            self.assertEqual(self.of("fallback")[0]["reason"], "compiling")
        for first in range(8):
            self.run_case("storm", first)
            self.assertLessEqual({f["reason"] for f in self.of("fallback")}, {"compiling", "fork"})

    def test_shell_commands_run_as_usual(self):
        for mode in (None, "off"):
            self.run_case("commands", mode=mode)
            self.assertEqual(len(self.of("dispatch")) >= 20, mode is None)
            self.assertEqual(len(self.of("summary")), 1)
        names = subprocess.run(["/usr/bin/nm", "-m", self.work / "driver"], text=True, capture_output=True, check=True).stdout
        self.assertRegex(names, r"non-external \(was a private external\) _fork\n")

    def test_repeated_dispatches_keep_memory_flat(self):
        out = self.run_case("repeat", 5000, mode="require", trace=False)
        self.assertLess(int(re.search(r"grown (-?\d+)", out)[1]), 2 << 20)


if __name__ == "__main__":
    unittest.main()
