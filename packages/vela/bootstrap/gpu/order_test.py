"""Check in the generated Metal that no thread stores or finishes before it has
looked at what it found. trap_order.py explains the rules.

    python3 -B packages/vela/bootstrap/gpu/order_test.py
    ORDER_SEEDS=1-1000 python3 -B packages/vela/bootstrap/gpu/order_test.py Generated

This only reads text and needs no GPU.
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile
import unittest

import combine_test
import fuzz_program
import operand_test
import plan_test
import shader_test
import trap_order
import undefined
import updates_test
from plan_test import ROOT, TOOLS, environment

HERE = Path(__file__).resolve().parent
PROGRAMS = ("examples/gpu/*/main.vel", "examples/gpu/*/*_probe.vel", "bench/gpu/*/vela/main.vel", "packages/vela/bootstrap/gpu/*_program.vel")
TAKEN = {
    "test": re.compile(r"^ *if \(trap != 0\) \{\n *vela_report\(fault, trap\);\n *return;\n *\}\n", re.M),
    "guard": re.compile(r"(?<=; )trap == 0 && |(?<=while \()trap == 0 && |(?<=left\) && )trap == 0 && "),
    "turn": re.compile(r"vela_turn\(\d+, left\) && "),
    "note behind a loop": re.compile(r"^ *if \(left == 0\) trap \|= 16u;\n", re.M),
    "report": re.compile(r"^    vela_report\(fault, trap\);\n(?=\}\n)", re.M),
    "report before continue": re.compile(r"(?<!if \(trap != 0\) \{\n)^ *vela_report\(fault, trap\);\n(?= *return;)", re.M),
}
ESCAPED = re.compile(rb"\\([0-7]{3}|.)", re.S)


def flags_of(assembly):
    """The name and the flags of each kernel in the table."""
    text = assembly.decode()
    names = re.findall(r'^Lvela_gpu_name\d+:\n?\s*\.asciz "(\w*)"', text, re.M)
    flags = re.findall(r"^\s*\.quad Lvela_gpu_name\d+, .*\n\s*\.quad \d+, \d+, (\d+)", text, re.M)
    if not names or len(names) != len(flags):
        raise AssertionError("the table has an unknown form")
    return [(name, int(flag)) for name, flag in zip(names, flags)]


def silent(assembly, source):
    """Kernels that can report a trap although the table says that they cannot.
    The bridge does not look at the fault word after such a kernel."""
    quiet = {name for name, flag in flags_of(assembly) if flag & 1 == 0}
    # Its quick version reports for it, too.
    found = re.findall(r"^(?:kernel void vela|static bool quick|static void held)(_k\d+)\((.*?)^}", source, re.M | re.S)
    return ["vela" + name for name, body in found if "vela_report(" in body and "vela" + name in quiet]


def unpaid(assembly, source):
    """Ranges that could be as long as they like. Either their end is a number,
    or they pay from the budget, or the kernel has the flag which says that the
    bridge knows them."""
    known = {name for name, flag in flags_of(assembly) if flag & 16}
    return [f"{reader.name}: {line}" for reader in trap_order.read(source) if re.sub("^(quick|held)_", "vela_", reader.name) not in known for line in reader.lines
            if line.startswith("for (") and not re.search(r" = vela_span\(|; vela_turn\(| end\d+ = \d+ul; | < \d+u; ", line)]


def metal(assembly):
    """The source that the assembly holds."""
    def plain(found):
        code = found[1]
        return bytes([int(code, 8)]) if len(code) == 3 else {b"n": b"\n", b"t": b"\t"}.get(code, code)
    text = b"".join(ESCAPED.sub(plain, part) for part in re.findall(rb'^\s*\.ascii "(.*)"$', assembly, re.M))
    start = text.find(b"#include <metal_stdlib>")
    return "" if start < 0 else text[start:].split(b"\0")[0].decode()


HEAD = """kernel void vela_k0(
    device atomic_uint *fault [[buffer(1)]],
    uint at [[thread_position_in_grid]])
{
    uint trap = 0;
"""
TEST = """if (trap != 0) {
        vela_report(fault, trap);
        return;
    }
"""
LOAD = "const ulong value1 = vela_load(v_a, v_i, len_a, trap);\n"
STORE = "v_out[v_i] = value1;\n"
JOIN = "vela_join_add(v_gpuTotals + 0, v_sum);\n"
CHANGE = "vela_change_add(v_bins, at1, value1);\n"
ONCE, DONE = "do {\n", "} while (false);\n"
TURN = "while (vela_turn(5, left) && v_x < 3ul) {\n"
SPAN = "for (ulong v_j = 0ul, end1 = vela_span(v_j, v_n, 4, left); v_j < end1; v_j++) {\n"
SPENT = "}\nif (left == 0) trap |= 16u;\n"


class Reader(unittest.TestCase):
    """The rules on small texts, which needs neither the compiler nor a Mac."""
    def problems(self, body):
        # Only the brace that ends the kernel stands at the start of a line.
        return trap_order.problems(HEAD + "".join(f"    {line}\n" for line in body.splitlines()) + "}\n")

    def test_accepted(self):
        for name, body in {
                "test before the store": LOAD + TEST + STORE,
                "nothing to test": STORE,
                "report at the end": "ulong v_x = vela_load(v_a, v_i, len_a, trap);\nvela_report(fault, trap);\n",
                "test after a loop": "for (ulong v_j = 0ul; trap == 0 && v_j < 3ul; v_j++) {\nv_x = vela_load(v_a, v_j, len_a, trap);\n}\n" + TEST + "v_out[v_i] = v_x;\n",
                "test before a slot": ONCE + LOAD + "v_sum = v_sum + value1;\n" + DONE + TEST + JOIN + "vela_join_min(v_gpuTotals + 1, ulong(v_k));\n",
                "test before an update": LOAD + TEST + CHANGE + CHANGE + "vela_report(fault, trap);\n",
                "test behind a break": ONCE + LOAD + "if (v_i < 3ul) {\nbreak;\n}\n" + TEST + STORE + DONE + TEST + JOIN,
                "turn of a loop": TURN + "v_x = v_x + 1ul;\n" + SPENT + TEST + STORE,
                "store in a loop that pays": TURN + "v_out[v_x] = 1ul;\nv_x = v_x + 1ul;\n" + SPENT + "vela_report(fault, trap);\n",
                "store in a loop around one that pays": TURN + "v_out[v_x] = 1ul;\n" + TURN + "v_x = v_x + 1ul;\n" + SPENT + SPENT + "vela_report(fault, trap);\n",
                "range that pays at once": SPAN + "v_out[v_j] = 1ul;\n" + SPENT + "vela_report(fault, trap);\n",
                "body written twice": TURN + "{\nv_out[v_x] = 1ul;\n}\nif (v_x > 3ul) {\nbreak;\n}\n{\nv_out[v_x] = 2ul;\n}\n" + SPENT + "vela_report(fault, trap);\n",
                "one budget": "uint left = 9u;\n" + TURN + "v_x = v_x + 1ul;\n" + SPENT + TEST + STORE,
                "guard before the store": "for (ulong v_j = 0ul; trap == 0 && v_j < 3ul; v_j++) {\nv_out[v_i] = v_j;\nif (v_j == 1ul) {\nv_x = vela_load(v_a, v_j, len_a, trap);\ncontinue;\n}\n}\nvela_report(fault, trap);\n"}.items():
            with self.subTest(name):
                self.assertEqual(self.problems(body), [])

    def test_refused(self):
        loop = "for (ulong v_j = 0ul; trap == 0 && v_j < v_n; v_j++) {\n"
        for name, body in {
                "no test": LOAD + STORE + "vela_report(fault, trap);\n",
                "test after the store": LOAD + STORE + TEST,
                "no report at the end": "ulong v_x = vela_load(v_a, v_i, len_a, trap);\n",
                "test only in one branch": LOAD + "if (v_i < 3ul) {\n" + TEST + "} else {\nv_x = 1ul;\n}\n" + STORE,
                "trap in one branch": "if (v_i < 3ul) {\nv_x = vela_load(v_a, v_i, len_a, trap);\n} else {\nv_x = 1ul;\n}\n" + STORE,
                "test in a loop that may not run": LOAD + loop + TEST + "v_out[v_j] = 1ul;\n}\n",
                "trap in a loop": loop + "v_x = vela_load(v_a, v_j, len_a, trap);\n}\n" + STORE,
                "trap before a break": loop + "if (v_j == 1ul) {\nv_x = vela_load(v_a, v_j, len_a, trap);\nbreak;\n}\n}\n" + STORE,
                "trap in the first copy of a body": TURN + "{\nv_x = vela_load(v_a, v_x, len_a, trap);\n}\nif (v_x > 3ul) {\nbreak;\n}\n{\nv_out[v_x] = 2ul;\n}\n" + SPENT + "vela_report(fault, trap);\n",
                "trap in the condition of a loop": "while (trap == 0 && v_x < vela_load(v_a, v_x, len_a, trap)) {\nv_out[v_i] = 1ul;\n}\nvela_report(fault, trap);\n",
                "turn that costs nothing": "while (v_x < 3ul) {\nv_x = v_x + 1ul;\n}\n" + STORE,
                "turn for nothing": TURN.replace("5", "0") + "v_x = v_x + 1ul;\n" + SPENT + "vela_report(fault, trap);\n",
                "guard without a turn": TURN.replace("vela_turn(5, left)", "trap == 0") + "v_x = v_x + 1ul;\n" + SPENT + "vela_report(fault, trap);\n",
                "turn behind another condition": TURN.replace("vela_turn(5, left) && v_x < 3ul", "v_x < 3ul && vela_turn(5, left)") + "v_x = v_x + 1ul;\n" + SPENT + "vela_report(fault, trap);\n",
                "no test after the last turn": TURN + "v_x = v_x + 1ul;\n" + SPENT + STORE + "vela_report(fault, trap);\n",
                "no note behind a loop that pays": TURN + "v_x = v_x + 1ul;\n}\n" + TEST + STORE,
                "no note behind a range that pays": SPAN + "v_x = v_x + 1ul;\n}\n" + TEST + STORE,
                "store in a range around a loop that pays": SPAN + "v_out[v_j] = 1ul;\n" + TURN + "v_x = v_x + 1ul;\n" + SPENT + SPENT + "vela_report(fault, trap);\n",
                "no test after a range that pays": SPAN + "v_x = v_x + 1ul;\n" + SPENT + STORE + "vela_report(fault, trap);\n",
                "trap in the end of a range that pays": SPAN.replace("v_n", "vela_load(v_a, v_i, len_a, trap)") + "v_x = v_x + 1ul;\n" + SPENT + "vela_report(fault, trap);\n",
                "trap in a condition after the test": LOAD + TEST + "if (vela_load(v_a, v_j, len_a, trap) == 1ul) {\n" + STORE + "}\nvela_report(fault, trap);\n",
                "trap in the place of a store": "v_out[vela_load(v_a, v_i, len_a, trap)] = 1ul;\nvela_report(fault, trap);\n",
                "test joined with another condition": LOAD + TEST.replace("trap != 0", "trap != 0 && v_i == 0ul") + STORE,
                "no test before an update": LOAD + CHANGE + "vela_report(fault, trap);\n",
                "no test between two updates": LOAD + TEST + CHANGE + LOAD.replace("value1", "value2") + CHANGE + TEST,
                "no test before a slot": ONCE + LOAD + DONE + JOIN + "vela_report(fault, trap);\n",
                "test that a break skips": ONCE + LOAD + "if (v_i < 3ul) {\nbreak;\n}\n" + TEST + STORE + DONE + JOIN + "vela_report(fault, trap);\n",
                "no report behind a slot": ONCE + "v_x = 1ul;\n" + DONE + JOIN + LOAD,
                "loop without a guard": LOAD + "for (ulong v_j = 0ul; v_j < value1; v_j++) {\nv_x = v_x + 1ul;\n}\nvela_report(fault, trap);\n"}.items():
            with self.subTest(name):
                self.assertNotEqual(self.problems(body), [])

    def test_unknown_text(self):
        for name, body in {"statement": "do_something(trap);\n", "second budget": "uint left = 9u;\n" + TURN + "uint left = 9u;\n}\n", "budget that grows": "left = 9u;\n",
                "budget in a loop": TURN + "uint left = 9u;\n}\n", "missing brace": "if (v_i < 3ul) {\nv_x = 1ul;\n", "text after a jump": "return;\nv_x = 1ul;\n",
                "do loop that repeats": ONCE + "v_x = 1ul;\n} while (v_x < 3ul);\n", "unknown way to change": CHANGE.replace("add", "swap"),
                "unknown way to combine": "vela_join_mean(v_gpuTotals + 0, v_sum);\n"}.items():
            with self.subTest(name):
                self.assertRaises(trap_order.Unknown, self.problems, body)

    def test_what_a_function_shares_with_its_caller(self):
        # An argument may have trapped, so the loop has a guard.
        turn = TURN.replace("&& ", "&& trap == 0 && ")

        def function(words):
            return f"static ulong f_g(ulong v_x, {words})\n{{\n    {turn}        v_x = v_x + 1ul;\n    }}\n    {SPENT[2:]}    return v_x;\n}}\n"

        self.assertEqual(trap_order.problems(function("thread uint &left, thread uint &trap")), [])
        for words in ("uint left, thread uint &trap", "thread uint &left, uint trap"):
            with self.subTest(words):
                self.assertRaises(trap_order.Unknown, trap_order.problems, function(words))


@unittest.skipUnless(platform.system() == "Darwin" and platform.machine() == "arm64", "requires Apple Silicon")
class Generated(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.work = Path(directory.name).resolve()
        start = cls.work / "start.vel"
        start.write_text("fn main() {\n    a = u32s(100)\n    for i in 0..a.len { a[i] = u32(i) * u32(3) }\n}\n")
        # This also builds the planner, which the other tests run directly.
        subprocess.run([ROOT / "vela", "build", start, "--with-gpu", "-o", cls.work / "start"], check=True, capture_output=True, env=environment())
        cls.seen = Counter()
        # The Vela text behind each Metal text, for sanitizer_test.py.
        cls.programs = {}

    @classmethod
    def tearDownClass(cls):
        print(", ".join(f"{count} {name}" for name, count in cls.seen.items()), file=sys.stderr)

    def source(self, path):
        """The Metal source for a program, empty if no loop was selected."""
        with tempfile.TemporaryDirectory(dir=self.work) as work:
            outputs = [Path(work) / name for name in ("flat.vel", "out.vel", "out.s", "out.report")]
            done = subprocess.run([TOOLS / "vela-bundle", "--hosted", ROOT, path], capture_output=True, timeout=120)
            if done.returncode == 0:
                outputs[0].write_bytes(done.stdout)
                done = subprocess.run([TOOLS / "vela-gpu", *outputs], capture_output=True, timeout=120)
            if done.returncode:
                raise AssertionError(f"{path}: {done.stdout.decode()}{done.stderr.decode()}")
            assembly = outputs[2].read_bytes()
            source = metal(assembly)
            if source:
                self.assertEqual(silent(assembly, source), [], path)
                self.assertEqual(unpaid(assembly, source), [], path)
                self.programs[source] = outputs[1].read_text()
            return source

    def read(self, name, source):
        readers = trap_order.read(source)
        for reader in readers:
            self.seen[{"kernel": "checked kernels", "quick": "quick versions", "function": "functions"}[reader.kind]] += 1
            self.seen["stores"] += len(reader.stores)
            self.seen["exits"] += len(reader.exits)
            self.seen["tests"] += len(reader.tests)
        found = [text for reader in readers for text in reader.problems.values()]
        with self.subTest(name):
            self.assertEqual(found, [])
            # The same programs serve for the rules of undefined.py.
            self.assertEqual(undefined.problems(source), [])
        return len(readers)

    def test_programs(self):
        paths = sorted(path for pattern in PROGRAMS for path in ROOT.glob(pattern))
        with ThreadPoolExecutor(3) as pool:
            for path, source in zip(paths, pool.map(self.source, paths)):
                self.assertGreater(self.read(path.relative_to(ROOT), source), 0, f"{path} has no kernel")
        self.assertGreater(len(paths), 8)

    def test_kernels_of_the_shader_tests(self):
        shader_test.Program.prepare()
        written = "\n".join(shader_test.Written(seed).function(f"k_{seed}") for seed in range(200))
        sources = {name: getattr(shader_test, name) for name in ("CONTROL", "SUMS", "LIMITS")}
        sources["random"] = shader_test.MIXERS + written
        every = list(operand_test.statements())
        for i in range(0, len(every), operand_test.MANY):
            sources[f"operands{i}"] = operand_test.source_of(operand_test.groups_of(every[i:i + operand_test.MANY]))
        for name, text in sources.items():
            paths = [self.work / f"{name}.{end}" for end in ("vel", "metal", "s")]
            paths[0].write_text(text)
            subprocess.run([shader_test.Program.fixture, *paths], check=True, capture_output=True)
            self.programs[paths[1].read_text()] = text
            self.read(name, paths[1].read_text())
            self.assertEqual(silent(paths[2].read_bytes(), paths[1].read_text()), [], name)

    def test_combined_values(self):
        text = combine_test.forms() + "\n" + "\n".join(
            combine_test.SPOILED.split("fn main()")[0].replace(combine_test.FILL, "").replace("LOOP", loop).replace("fn work(", f"fn spoiled{at}(")
            for at, loop in enumerate([loop for _, loop in combine_test.FAULTS] + [loop for _, loop, _ in combine_test.TRAPS]))
        path = self.work / "combined.vel"
        path.write_text(text)
        source = self.source(path)
        kernels = len(plan_test.Reduction.LOOPS) + len(combine_test.MORE) + len(combine_test.FAULTS) + len(combine_test.TRAPS)
        self.assertEqual(source.count("} while (false);"), kernels)
        self.read("combined values", source)

    def test_bytes_of_strings(self):
        loops = plan_test.Bytes.LOOPS
        path = self.work / "strings.vel"
        path.write_text("\n".join(f"fn work{at}({plan_test.Bytes.PARAMETERS}) {{\n{before}\n{loop}\nprint({result})\n}}"
                                  for at, (before, loop, result) in enumerate(loops)) + "\nfn main() { print(1) }\n")
        source = self.source(path)
        self.assertEqual(source.count("kernel void "), len(loops))
        self.read("bytes of strings", source)

    def test_updates(self):
        loops = [loop for _, loop in updates_test.FAULTS] + [loop for _, loop, _ in updates_test.TRAPS]
        path = self.work / "updates.vel"
        path.write_text(updates_test.program() + "\n".join(
            updates_test.SPOILED.split("fn main()")[0].replace(combine_test.FILL, "").replace("LOOP", loop).replace("fn work(", f"fn spoiled{at}(")
            for at, loop in enumerate(loops)))
        source = self.source(path)
        kernels = re.findall(r"^kernel void .*?^}\n", source, re.M | re.S)
        tables = [kernel for kernel in kernels if re.match(r"kernel void vela_k\d+_table\(", kernel)]
        self.assertEqual(sum("vela_change_" in kernel for kernel in kernels if kernel not in tables), len(updates_test.LOOPS) + len(loops))
        self.assertGreater(len(tables), len(updates_test.LOOPS))
        # The bridge numbers the tables of a kernel in the order of their arrays.
        for kernel in tables:
            places = re.findall(r"threadgroup atomic_uint \*\w+ \[\[threadgroup\((\d+)\)\]\]", kernel)
            self.assertEqual(places, [str(place) for place in range(len(places))])
        self.read("updates", source)
        # Around the body of a loop, each barrier and each hidden index counts.
        seen = 0
        for kernel in {re.sub(r"\d+", "0", kernel): kernel for kernel in tables}.values():
            body = re.search(rf"^static void held_{re.search('k[0-9]+', kernel)[0]}\(.*?^}}\n", source, re.M | re.S)[0]
            trap_order.read(body + kernel)
            for part in re.finditer(r" \^ zero|^    threadgroup_barrier.*\n", kernel, re.M):
                with self.assertRaises(trap_order.Unknown, msg=part[0]):
                    trap_order.read(body + kernel[:part.start()] + kernel[part.end():])
                seen += 1
        self.assertGreater(seen, 50)

    def test_random_programs(self):
        first, _, last = os.environ.get("ORDER_SEEDS", "1-60").partition("-")
        seeds = range(int(first), int(last or first) + 1)

        def one(seed):
            path = self.work / f"fuzz{seed}.vel"
            path.write_text(fuzz_program.vela(fuzz_program.generate(seed)))
            return self.source(path)

        with ThreadPoolExecutor(3) as pool:
            kernels = sum(self.read(f"seed {seed}", source) for seed, source in zip(seeds, pool.map(one, seeds)))
        self.assertGreater(kernels, len(seeds) // 2)

    def test_the_reader_misses_nothing_that_is_taken_out(self):
        """Without any one test, guard or report the text has to be refused.
        Few are spare, because another one before them has already looked at
        the same traps. Without all of them the text has to be refused."""
        sources = [self.source(ROOT / name) for name in ("examples/gpu/particles/main.vel", "packages/vela/bootstrap/gpu/hostile_program.vel")]
        for seed in range(1, 41):
            path = self.work / f"taken{seed}.vel"
            path.write_text(fuzz_program.vela(fuzz_program.generate(seed)))
            sources.append(self.source(path))
        taken, covered = Counter(), Counter()
        for source in sources:
            before = source[:source.find("\nkernel void ")] + "\n"
            for kernel in re.findall(r"^kernel void .*?^}\n", source, re.M | re.S):
                for name, form in TAKEN.items():
                    for found in form.finditer(kernel):
                        without = kernel[:found.start()] + kernel[found.end():]
                        taken[name] += 1
                        if not trap_order.problems(before + without):
                            covered[name] += 1
                            for other in TAKEN.values():
                                without = other.sub("", without)
                            with self.subTest(name):
                                self.assertNotEqual(trap_order.problems(before + without), [], f"nobody misses {found[0]} in\n{kernel}")
        print(f"taken out: {dict(taken)}, spare: {dict(covered)}", file=sys.stderr)
        self.assertEqual(set(taken), set(TAKEN))
        self.assertLess(sum(covered.values()), sum(taken.values()) / 10)


if __name__ == "__main__":
    unittest.main()
