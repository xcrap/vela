"""Correctness of the pinned Particles row in all three languages, without timing.

The worker links the pinned functions, cut byte for byte from the full
suite, next to an independent C reference. A second entry point runs the same
pinned step loop and digest from a start chosen here. The pinned row only
takes sizes, so this is the only way to reach the walls and the overflows.
"""
from contextlib import redirect_stdout
from io import StringIO
from itertools import permutations, product
import json
import platform
from pathlib import Path
import subprocess
import tempfile
import unittest

import particles

W = 1048576
MAX, MIN = (1 << 63) - 1, -(1 << 63)
MASK = (1 << 64) - 1


def signed(x):
    x &= MASK
    return x - (1 << 64) if x >> 63 else x


def digest(*fields):
    h = 0
    for value in fields:
        h = (h * 1000003 + value) & MASK
    return h


@unittest.skipUnless((platform.system(), platform.machine()) == ("Darwin", "arm64"),
                     "requires native Apple Silicon")
class Particles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.folder = Path(temp.name)
        cls.worker = particles.build(cls.folder, probe=True)

    def ask(self, probes):
        """One answer line per probe, in the order Vela, Blood, Rust, reference."""
        text = "".join(" ".join(str(v & MASK) for v in probe) + "\n" for probe in probes)
        out = subprocess.run([self.worker, "serve"], input=text, check=True,
                             stdout=subprocess.PIPE, universal_newlines=True).stdout.splitlines()
        self.assertEqual(len(out), len(probes))
        return [tuple(map(int, line.split())) for line in out]

    def test_pinned_row(self):
        (vela, blood, rust, reference), = self.ask([(particles.SIZE, particles.STEPS)])
        self.assertEqual({str(v) for v in (vela, blood, rust, reference)}, {particles.golden()})

    def test_sizes_and_odd_tails(self):
        sizes = [0, 1, 2, 3, 5, 7, 8, 9, 15, 16, 17, 31, 33, 63, 65, 127, 1001]
        probes = list(product(sizes, [0, 1, 2, 3, 17, 1024, 4097]))
        for probe, answers in zip(probes, self.ask(probes)):
            self.assertEqual(len(set(answers)), 1, (probe, answers))

    def test_walls_against_a_written_table(self):
        # The place after moving, then the place and speed after both walls.
        # A particle on the far wall itself turns back, one short of it does not.
        table = {
            # target: (place, speed kept or reversed)
            0: (0, 1), -1: (1, -1), 1: (1, 1),
            W - 1: (W - 1, 1), W: (W - 2, -1), W + 1: (W - 3, -1),
            # Past the far wall by a whole width lands exactly on zero, and
            # further away stays outside until the next step.
            2 * (W - 1): (0, -1), 2 * W: (-2, -1),
            # Below zero by more than a width meets both walls in one step.
            -W: (W - 2, 1), 1 - W: (W - 1, -1), -2 * W: (-2, 1),
        }
        probes, expected = [], []
        for (tx, (x, kx)), (ty, (y, ky)) in product(table.items(), repeat=2):
            for sx, sy in ((0, 0), (-1, 1), (1, -1), (1000, -1000), (-1000, 1000)):
                # The second axis gains one unit of speed before it moves.
                probes.append((tx - sx, ty - sy, sx, sy - 1, 1, 1))
                expected.append(digest(x, y, kx * sx, ky * sy))
        for probe, answer, answers in zip(probes, expected, self.ask(probes)):
            self.assertEqual(set(answers), {answer}, (probe, answers))

    def test_reflections_over_many_rows_and_steps(self):
        starts = [(0, 0, -1000, -1000), (W - 1, W - 1, 1000, 1000), (-1, W, 1, -1),
                  (W, -1, -1, 1), (1, W - 2, -2, 2), (524288, 524288, 999, -1000)]
        probes = [(*start, n, steps) for start in starts
                  for n in (1, 2, 3, 5, 7, 8, 9, 31, 33) for steps in (0, 1, 2, 3, 4099)]
        for probe, answers in zip(probes, self.ask(probes)):
            self.assertEqual(len(set(answers)), 1, (probe, answers))

    def test_wrapping_arithmetic(self):
        edges = [0, 1, -1, 2, W - 1, W, -W, 2 * W - 2, MAX, MAX - 1, MAX - W, MIN, MIN + 1,
                 MIN + 2 * W - 2, MIN + 2 * W - 1, 1 << 62, -(1 << 62)]
        probes = []
        for place, speed in product(edges, repeat=2):
            for steps in (1, 2, 3):
                probes.append((place, 5, speed, 7, 1, steps))
                probes.append((5, place, 7, speed - 1, 1, steps))
                probes.append((place, place, speed, speed - 1, 3, steps))
        parted = 0
        for probe, answers in zip(probes, self.ask(probes)):
            vela, blood, rust, signed_wall, unsigned_wall = answers
            self.assertEqual((blood, rust), (signed_wall, signed_wall), probe)
            self.assertEqual(vela, unsigned_wall, probe)
            parted += signed_wall != unsigned_wall
        # The corner below must be among these probes, or they prove little.
        self.assertGreater(parted, 0)

    def test_only_the_lowest_word_separates_the_ports(self):
        # Vela compares the far wall as unsigned words, Blood and Rust as
        # signed words. Negating -2^63 wraps to itself. Vela then reflects it
        # at the far wall and the others leave it. Nothing else differs.
        for total in (MIN, MIN + 1, MIN - 1, MIN + W, MAX, -1, W):
            for speed in (0, 1, -1, 12345, MIN, MAX):
                probe = (total - speed, 0, speed, -1, 1, 1)
                (vela, blood, rust, _, _), = self.ask([probe])
                self.assertEqual(blood, rust, probe)
                if total != MIN:
                    self.assertEqual(vela, rust, probe)
                    continue
                self.assertEqual(rust, digest(MIN, 0, -speed, 0), probe)
                self.assertEqual(vela, digest(MIN + 2 * W - 2, 0, speed, 0), probe)

    def test_pinned_row_never_leaves_the_field(self):
        # Speeds start within 1000 and grow by at most one per step, so for
        # 20,000 steps they stay below one width. Both walls then return
        # every place to 0..W-1 and no sum comes near an overflow.
        self.assertLess(1000 + particles.STEPS, W)
        for place, speed in product((0, 1, W // 2, W - 2, W - 1), (0, 1, 999, 21000, W - 1)):
            for s in (speed, -speed):
                moved = place + s
                after = -moved if moved < 0 else moved
                after = 2 * (W - 1) - after if after >= W else after
                self.assertTrue(0 <= after < W)
                (vela, *_), = self.ask([(place, 0, s, -1, 1, 1)])
                kept = s * (-1 if moved < 0 or moved >= W else 1)
                self.assertEqual(vela, digest(after, 0, kept, 0))

    def test_impossible_sizes_stop_the_program(self):
        # The byte length of each of these wraps to zero or a small number.
        for lang, n in product(particles.LANGS, (1 << 59, 1 << 62, MASK)):
            with self.subTest(lang=lang, n=n):
                result = subprocess.run([self.worker, "one", lang, str(n), "0"],
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, b"")

    def test_provenance_has_no_private_paths(self):
        env = particles.environment(self.folder)
        self.assertEqual(env["vela_driver"], "self-hosted")
        self.assertEqual(env["adapter"]["exports"], ["particles:uu", "motion:uuuuuu"])
        self.assertEqual(env["vela_tools_sha256"], env["adapter"]["vela_tools_sha256"])
        text = json.dumps(env)
        for private in (str(Path.home()), str(self.folder), str(particles.ROOT)):
            self.assertNotIn(private, text)

    def test_probe_does_not_change_the_pinned_function(self):
        # The timed build leaves the probe out. The row must be identical.
        plain = self.folder / "plain"
        plain.mkdir()
        (plain / "common.vel").write_bytes(particles.PINNED["common"].read_bytes())
        (plain / "particles.vel").write_text(particles.vela_source())
        particles.bench_object.standalone_object(plain / "particles.vel", plain / "vela.o", ["particles:uu"])
        rows = []
        for listing in (self.folder / "vela.s", plain / "vela.s"):
            text = listing.read_text()
            start = text.index("user_9600_particles:\n")
            rows.append(text[start:text.index("\nret\n", start)])
        self.assertEqual(*rows)


class Extraction(unittest.TestCase):
    def test_generated_sources_hold_the_pinned_text(self):
        pinned = {name: path.read_text() for name, path in particles.PINNED.items()}
        row = particles.item(pinned["vela"], "fn particles(")
        self.assertEqual(particles.vela_source(), "import common\n\n" + row)
        self.assertIn(particles.tail(row, "    for step in 0..steps {"), particles.vela_source(True))
        for name in ("fn particles_step(", "fn row_particles(", "fn lcg_raw(", "fn pmix("):
            self.assertEqual(particles.blood_source().count(name), 1)
        # Rust compiles the whole pinned file. Only the helpers are cut.
        self.assertIn('include!("compute.rs");', particles.rust_source())
        for text, source in ((particles.blood_source(), pinned["blood"]),
                             (particles.rust_source(), pinned["main"])):
            for part in text.split("\n\n"):
                if "_particles" not in part.split("\n")[0] and "fn lcg" in part:
                    self.assertIn(part, source)

    def test_changed_markers_fail(self):
        good = "\n\nfn f() {\n    1\n}\n"
        self.assertEqual(particles.item(good, "fn f("), "fn f() {\n    1\n}\n")
        self.assertEqual(particles.item("\n/// Why.\nfn f() {\n}\n", "fn f("), "fn f() {\n}\n")
        for text in ("", good + good, "\n@inline\nfn f() {\n}\n", "\n#[inline]\nfn f() {\n}\n",
                     "\n\nfn f() {\n", "\n\nfn g() {\n}\n"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                particles.item(text, "fn f(")
        with self.assertRaises(ValueError):
            particles.tail("fn f() {\n    loop {\n    }\n    loop {\n    }\n}\n", "    loop {")


class Reports(unittest.TestCase):
    def output(self, rounds, **changes):
        orders = list(permutations(particles.LANGS))
        lines = ["verified,318"]
        for i in range(rounds):
            order = "/".join(orders[i % 6])
            lines.append(f"{i},42,{order},{90 + i % 3},100,200,95,105,205,7,8,9")
        for line, text in changes.items():
            lines[int(line[1:])] = text
        return "\n".join(lines)

    def test_balanced_rounds(self):
        count, case = particles.summarize(self.output(12), 12, "42")
        self.assertEqual(count, 318)
        self.assertEqual(case["cpu_ns"]["rust"]["median"], 200)
        self.assertEqual(case["vs"]["rust"]["verdict"], "win")
        self.assertEqual(case["vs"]["blood"]["paired_faster"], 12)
        self.assertEqual(case["instructions"]["blood"]["median"], 8)

    def test_virtualized_counters(self):
        measured = self.output(12)
        _, normal = particles.summarize(measured, 12, "42")
        self.assertTrue(normal["instructions_available"])
        self.assertEqual(particles.summarize(measured, 12, "42", allow_missing_instructions=True),
                         (318, normal))
        zeros = measured.replace(",7,8,9", ",0,0,0")
        with self.assertRaises(ValueError):
            particles.summarize(zeros, 12, "42")
        count, case = particles.summarize(zeros, 12, "42", allow_missing_instructions=True)
        for key in ("cpu_ns", "wall_ns", "vs"):
            self.assertEqual(case[key], normal[key])
        self.assertFalse(case["instructions_available"])
        self.assertIsNone(case["instructions"])
        for sample in case["samples"]:
            self.assertEqual(sample["instructions"], dict.fromkeys(particles.LANGS, 0))
        out = StringIO()
        with redirect_stdout(out):
            particles.display({"preflight_calls": count, "cases": {"particles": case}})
        self.assertIn("instruction counts unavailable", out.getvalue())
        self.assertNotIn("instructions per particle step", out.getvalue())

    def test_partial_or_invalid_readings_are_refused(self):
        zeros = self.output(12).replace(",7,8,9", ",0,0,0")
        for bad in (",0,1,0", ",0,0,-1", ",1,2,3", ",0,0", ",0,0,0,0"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                particles.summarize(zeros.replace(",0,0,0", bad, 1), 12, "42",
                                    allow_missing_instructions=True)
        for counts in (",0,8,9", ",7,-8,9", ",-7,-8,-9"):
            with self.subTest(counts=counts), self.assertRaises(ValueError):
                particles.summarize(self.output(12).replace(",7,8,9", counts), 12, "42",
                                    allow_missing_instructions=True)
        for field, value in product(range(3, 9), ("0", "-1")):
            lines = zeros.splitlines()
            row = lines[-1].split(",")
            row[field] = value
            lines[-1] = ",".join(row)
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                particles.summarize("\n".join(lines), 12, "42", allow_missing_instructions=True)

    def test_bad_output_is_refused(self):
        row = "0,42,vela/blood/rust,1,1,1,1,1,1,7,8,9"
        for name, text in {
            "unfinished checks": self.output(12, _0="verified,0"),
            "short run": self.output(6),
            "wrong answer": self.output(12, _1=row.replace("42", "43")),
            "zero clock": self.output(12, _1=row.replace("rust,1", "rust,0")),
            "unbalanced": self.output(12, _2=row.replace("0,42", "1,42")),
            "empty": "",
        }.items():
            with self.subTest(name), self.assertRaises(ValueError):
                particles.summarize(text, 12, "42")
            zeros = text.replace(",7,8,9", ",0,0,0")
            with self.subTest(name, virtualized=True), self.assertRaises(ValueError):
                particles.summarize(zeros, 12, "42", allow_missing_instructions=True)

    def test_times_need_the_flag(self):
        for args in (["--json", "x.json"], ["--rounds", "24"], ["--time", "--rounds", "6"],
                     ["--time", "--rounds", "25"], ["--time", "--count"],
                     ["--allow-missing-instructions"], ["--count", "--allow-missing-instructions"]):
            result = subprocess.run(["/usr/bin/python3", "-B", particles.HERE / "particles.py", *args],
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.assertEqual(result.returncode, 2, args)


if __name__ == "__main__":
    unittest.main()
