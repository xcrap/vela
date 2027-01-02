"""The Metal source in several libraries that the bridge compiles at once.

    python3 -B packages/vela/bootstrap/gpu/libraries_test.py

libraries.vel divides the source into pieces and says which library needs each.
Most of this needs no device. The results of divided programs are compared with
the CPU by the tests of the examples and by most others here.
"""
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile
import unittest

from library_test import Image
from metal import environment, needs_device
from plan_test import ROOT

HERE = Path(__file__).resolve().parent
MOST = 4
SHARE = int(re.search(r"fn share\(\) -> u64 \{ return (\d+) \}", (HERE / "libraries.vel").read_text())[1])
DIVIDED = ["bench/gpu/image/vela/main.vel", "bench/gpu/matrix/vela/main.vel", "bench/gpu/particles/vela/main.vel",
           "packages/vela/bootstrap/gpu/bound_program.vel", "packages/vela/bootstrap/gpu/batch_program.vel"]
WHOLE = ["bench/gpu/first/vela/main.vel"]
DEFINED = re.compile(r"^(?:template <typename T> )?(?:static|kernel) (?:\w+ )+(\w+)\(", re.M)


def built(target, source, *options):
    done = subprocess.run([ROOT / "vela", "build", source, *options, "-o", target], cwd=ROOT, env=environment(), capture_output=True, text=True, timeout=300)
    if done.returncode:
        raise AssertionError(done.stdout + done.stderr)
    return target


class Divided(Image):
    """The libraries of a program as the bridge puts them together."""

    def __init__(self, path):
        super().__init__(path)
        self.names, self.source = self.kernels()
        self.names = [name for name, _ in self.names if name]
        count, = struct.unpack_from("<Q", self.data, self.offset(self.symbols["_vela_gpu_piece_count"]))
        table = self.offset(self.symbols["_vela_gpu_pieces"])
        self.pieces, at = [], 0
        for i in range(count):
            size, needs = struct.unpack_from("<2Q", self.data, table + 16 * i)
            self.pieces.append((at, self.source[at:at + size], needs))
            at += size
        self.end = at
        used = 0
        for _, _, needs in self.pieces:
            used |= needs
        self.used = used
        self.libraries = ["".join(text for _, text, needs in self.pieces if needs >> i & 1) for i in range(used.bit_length())]


class Libraries(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.work = Path(directory.name).resolve()
        cls.programs = {path: Divided(built(cls.work / f"p{i}", ROOT / path, "--with-gpu")) for i, path in enumerate(DIVIDED + WHOLE)}

    def test_pieces_cover_the_source(self):
        for path, program in self.programs.items():
            with self.subTest(path):
                self.assertEqual(program.end, len(program.source))
                for at, text, needs in program.pieces:
                    self.assertTrue(text and needs)
                    self.assertTrue(at == 0 or program.source[at - 1] == "\n")
                # No number is left out.
                self.assertEqual(program.used, (1 << len(program.libraries)) - 1)
                # The head belongs to each.
                self.assertEqual(program.pieces[0][2], program.used)

    def test_every_library_is_complete(self):
        """It has each of its kernels alone, whatever they need and nothing else."""
        for path, program in self.programs.items():
            with self.subTest(path):
                kernels = [set(re.findall(r"^kernel void (\w+)\(", text, re.M)) for text in program.libraries]
                self.assertEqual(sorted(name for names in kernels for name in names), sorted(set(program.names)))
                self.assertTrue(all(kernels))
                everything = set(DEFINED.findall(program.source))
                head = set(DEFINED.findall(program.pieces[0][1]))
                for text in program.libraries:
                    defined, called = set(DEFINED.findall(text)), set(re.findall(r"\b(\w+)\(", text))
                    self.assertLessEqual(everything & called, defined)
                    self.assertEqual({name for name in defined - head if not name.startswith("vela_k")} - called, set())

    def test_sizes(self):
        for path, program in self.programs.items():
            with self.subTest(path):
                count = len(program.libraries)
                self.assertEqual(count, min(MOST, len(set(program.names)), 1 + len(program.source) // SHARE))
                self.assertEqual(count == 1, path in WHOLE)
                # The largest kernel comes first, so none can be much longer.
                sizes = [len(text) for text in program.libraries]
                longest = max(len(text) for _, text, needs in program.pieces[1:])
                self.assertLessEqual(max(sizes) - min(sizes), longest + len(program.source) // 20)

    def test_one_library_is_the_whole_source(self):
        for path in WHOLE:
            program = self.programs[path]
            self.assertEqual(program.libraries, [program.source])

    def changed(self, name, old, new):
        """A copy of the divided program with other Metal text of the same length."""
        target, data = self.work / name, (self.work / "p0").read_bytes()
        self.assertEqual((data.count(old.encode()), len(old)), (1, len(new)))
        target.write_bytes(data.replace(old.encode(), new.encode()))
        target.chmod(0o755)
        # Apple Silicon ends a program whose pages do not match its signature.
        subprocess.run(["codesign", "-f", "-s", "-", target], check=True, capture_output=True)
        return target

    def runs(self, program):
        """Each workload on the CPU and with the changed program."""
        plain = built(self.work / "plain", ROOT / DIVIDED[0])
        traces = []
        for workload in ("grayscale", "sobel", "blur"):
            want = subprocess.run([plain, workload, "512", "1"], capture_output=True, text=True, timeout=60)
            got = subprocess.run([program, workload, "512", "1"], capture_output=True, text=True, timeout=60, env=environment(VELA_GPU="force", VELA_GPU_TRACE="1"))
            self.assertEqual((workload, got.returncode, self.checksum(got)), (workload, 0, self.checksum(want)))
            traces.append((workload, got.stderr))
        return traces

    @needs_device()
    def test_an_error_in_one_library_refuses_all(self):
        """As with a single library. The message names the line of the whole source."""
        program = self.programs[DIVIDED[0]]
        text, line_of = program.source, lambda at: text.count("\n", 0, at) + 1
        for library in range(len(program.libraries)):
            # A kernel that only this library has, so the others could be ready.
            at = next(at for at, piece, needs in program.pieces if needs == 1 << library and "\nkernel void " in "\n" + piece)
            name = re.compile(r"^kernel void (\w+)\(", re.M).search(text, at)
            broken = self.changed(f"broken{library}", name[0], name[0].replace("void", "vold"))
            for _, trace in self.runs(broken):
                self.assertNotIn(" dispatch ", trace)
                self.assertEqual(set(re.findall(r"fallback kernel=\S+ place=\S+ reason=(\w+)", trace)), {"library"}, trace)
                self.assertIn(f"program_source:{line_of(name.start())}:", trace)

    @needs_device()
    def test_a_kernel_that_no_library_has_is_refused_alone(self):
        program = self.programs[DIVIDED[0]]
        names = {place: name for name, place in program.kernels()[0] if name}
        name = names["pixels_sobel"]
        for workload, trace in self.runs(self.changed("lost", f"kernel void {name}(", f"kernel void {name.replace('vela', 'lost')}(")):
            refused = re.findall(r"fallback kernel=(\S+) place=\S+ reason=(\w+)", trace)
            self.assertEqual(set(refused), {(name, "pipeline")} if workload == "sobel" else set(), trace)
            self.assertEqual(bool(re.search("function.is.missing", trace)), workload == "sobel")
            self.assertIn(" dispatch ", trace)

    def checksum(self, done):
        return re.findall(r"^checksum .*", done.stdout, re.M) or self.fail(done.stdout + done.stderr)


if __name__ == "__main__":
    unittest.main()
