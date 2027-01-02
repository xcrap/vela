"""Check the --with-gpu option from the launcher to the linked executable.

    python3 -B packages/vela/bootstrap/gpu/flag_test.py
    python3 -B packages/vela/bootstrap/gpu/flag_test.py --baseline DIR

With --baseline, also compare ordinary listings and executables with another
built checkout, such as the commit before a change to the toolchain.

The tests that need a GPU are skipped only if Metal itself, asked by metal.py,
lists no device that meets the requirements.
"""
from concurrent.futures import ThreadPoolExecutor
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

from metal import mac, settings, uses_device

ROOT = Path(__file__).resolve().parents[4]
TOOLS = ROOT / ".build/darwin-arm64"
VELA = ROOT / "vela"
BASELINE = None
EXAMPLES = ("hello", "closures", "double_booking", "islands/main", "properties/main")

LOOP = "for i in 0..a.len { out[i] = a[i] * u32(3) + u32(1) }"
TRIPLE = """
fn triple(a: u32[], mut out: u32[]) {
    %s
}
fn main() {
    n = 100000
    a = u32s(n)
    for i in 0..n { a[i] = u32(i * 40503) }
    out = u32s(n)
    triple(a, mut out)
    sum = 0
    for i in 0..n { sum = sum * 31 + u64(out[i]) }
    print(sum)
}
""" % LOOP
ARGS = 'fn main() {\n    for i in 1..6 { print("<" + arg(i) + ">") }\n}\n'


def triple_sum():
    total = 0
    for i in range(100000):
        total = (total * 31 + (i * 40503 * 3 + 1) % 2**32) % 2**64
    return f"{total}\n"


def clean(text):
    # The system assembler stamps its own version, which ld mentions when
    # the deployment target is older.
    return "".join(line for line in text.splitlines(True) if not line.startswith("ld: warning: object file"))


@unittest.skipUnless(platform.system() == "Darwin" and platform.machine() == "arm64", "requires Apple Silicon")
class Case(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name).resolve()
        self.source = self.write("triple.vel", TRIPLE)

    def write(self, name, text):
        path = self.work / name
        path.write_text(text)
        return path

    def vela(self, *args, status=0, root=ROOT, **env):
        # Apple's python3 exports SDKROOT, which is part of the toolchain's
        # stamp. Without this each run would rebuild the tools twice.
        base = {k: v for k, v in os.environ.items()
                if not k.startswith("VELA_") and k not in ("SDKROOT", "CPATH", "LIBRARY_PATH")}
        base.update(settings(), VELA_GPU_PLANNER="require")
        done = subprocess.run([root / "vela", *map(str, args)], cwd=self.work, env={**base, **env},
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=300)
        done.stderr = clean(done.stderr)
        self.assertEqual(done.returncode, status, f"{args} {env}\n{done.stdout}{done.stderr}")
        return done

    def libraries(self, path):
        return subprocess.check_output(["otool", "-L", path], text=True)


class Options(Case):
    """Every rejection is one line and happens before any file changes."""

    def setUp(self):
        super().setUp()
        self.cases = []

    def reject(self, message, *args, **env):
        self.cases.append((message, args, env))

    def tearDown(self):
        out = self.write("out", "an earlier result")
        before, names = out.stat(), set(self.work.iterdir())
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(lambda case: self.vela(*case[1], status=1, **case[2]), self.cases))
        self.assertTrue(results)
        for (message, args, env), done in zip(self.cases, results):
            self.assertEqual((done.stdout, done.stderr), ("", message + "\n"), (args, env))
        after = out.stat()
        self.assertEqual((before.st_ino, before.st_mtime_ns), (after.st_ino, after.st_mtime_ns))
        self.assertEqual(out.read_text(), "an earlier result")
        self.assertEqual(set(self.work.iterdir()), names)

    def test_duplicates_and_order(self):
        file = self.source
        for args in (("--with-gpu", "--with-gpu"), ("--with-gpu", "--with-gpu", "-o", "out"),
                     ("--with-gpu", "-o", "out", "--with-gpu"), ("-o", "out", "--with-gpu", "--with-gpu")):
            self.reject("duplicate --with-gpu", "build", file, *args)
        self.reject("duplicate --with-gpu", "run", file, "--with-gpu", "--with-gpu", "--", "a")
        self.reject("duplicate -o", "build", file, "-o", "out", "--with-gpu", "-o", "other")
        self.reject("duplicate --with-gpu", "explain", file, "--with-gpu", "--json", "--with-gpu")
        self.reject("duplicate --json", "explain", file, "--json", "--with-gpu", "--json")
        usage = {"build": "usage: ./vela build FILE --with-gpu [-o EXE]",
                 "run": "usage: ./vela run FILE --with-gpu [-- ARGS...]",
                 "explain": "usage: ./vela explain FILE --with-gpu [--json]"}
        for args in (("build", "--with-gpu"), ("build", "--with-gpu", file), ("build", file, "--with-gpu", "-o"),
                     ("build", file, "--with-gpu", "-o", ""), ("build", file, "--with-gpu", "--", "a"),
                     ("build", file, "--with-gpu", "extra"), ("run", file, "--with-gpu", "a"),
                     ("run", file, "--with-gpu", "-o", "out"), ("run", file, "--with-gpu", "--fast"),
                     ("build", file, "--with-gpu", "--json"), ("explain", "--with-gpu", file),
                     ("explain", file, "--with-gpu", "-o", "out"), ("explain", file, "--with-gpu", "--", "a")):
            self.reject(usage[args[0]], *args)

    def test_combinations(self):
        for option in (["--sqlite"], ["--package", "ui"], ["--native", "x.link"], ["--no-foreign"],
                       ["--target", "wasm32-unknown-unknown"], ["--target", "wasm32-vela"],
                       ["--target", "x86_64-windows-gnu"], ["--target", "aarch64-linux-gnu"]):
            message = f"--with-gpu cannot be combined with {option[0]}"
            self.reject(message, "build", self.source, *option, "--with-gpu", "-o", "out")
            self.reject(message, "build", self.source, "--with-gpu", *option, "-o", "out")
            self.reject(message, "build", self.source, *option, "-o", "out", "--with-gpu")
            self.reject(message, "run", self.source, *option, "--with-gpu")
            self.reject(message, "explain", self.source, *option, "--with-gpu")
        for name, value in (("VELA_DRIVER", "reference"), ("VELA_DRIVER", "legacy"), ("VELA_STAGE", "1"),
                            ("VELA_STAGE", "2")):
            self.reject(f"--with-gpu cannot be combined with {name}={value}",
                        "build", self.source, "--with-gpu", "-o", "out", **{name: value})
        self.reject("--with-gpu cannot be combined with VELA_LINKER",
                    "build", self.source, "--with-gpu", "-o", "out", VELA_LINKER="/bin/ls")
        entry = self.write("store.vel", "import rows\nfn main() { rows.show() }\n")
        self.write("rows.vel", 'import sqlite\nfn show() { print(sqlite.query(":memory:", "select 1")?) }\n')
        self.reject("--with-gpu cannot be combined with import sqlite", "build", entry, "--with-gpu", "-o", "out")

    def test_other_commands(self):
        message = "--with-gpu works only with vela build, vela run and vela explain"
        for command in ("check", "asm", "map", "brief"):
            self.reject(message, command, self.source, "--with-gpu")
        self.reject(message, "test", "--with-gpu")

    def test_other_hosts(self):
        # The launcher asks uname, so a stand-in can answer as on Linux.
        tools = self.work / "bin"
        tools.mkdir()
        fake = tools / "uname"
        fake.write_text('#!/bin/sh\ncase "$1" in -s) echo Linux ;; -m) echo x86_64 ;; *) echo Linux x86_64 ;; esac\n')
        fake.chmod(0o755)
        path = f"{tools}:{os.environ['PATH']}"
        self.reject("--with-gpu requires Apple Silicon", "build", self.source, "--with-gpu", "-o", "out", PATH=path)
        self.reject("--with-gpu requires Apple Silicon", "run", self.source, "--with-gpu", PATH=path)
        self.reject("--with-gpu requires Apple Silicon", "explain", self.source, "--with-gpu", "--json", PATH=path)


class Ordinary(Case):
    def test_arguments_after_dashes(self):
        file = self.write("args.vel", ARGS)
        done = self.vela("run", file, "--", "--with-gpu", "-o", "x")
        self.assertEqual(done.stdout, "<--with-gpu>\n<-o>\n<x>\n<>\n<>\n")
        # An output may spell the flag too. It is still an ordinary build.
        self.vela("build", file, "-o", "--with-gpu")
        self.assertNotIn("Metal", self.libraries(self.work / "--with-gpu"))

    def test_nothing_else_enables_it(self):
        self.vela("build", self.source, "-o", "plain")
        self.vela("build", self.source, "-o", "wanted", VELA_GPU="require", VELA_GPU_TRACE="1", VELA_GPU_TEST="1",
                  VELA_WITH_GPU="1")
        plain, wanted = (self.work / name for name in ("plain", "wanted"))
        self.assertEqual(plain.read_bytes(), wanted.read_bytes())
        for name in ("Metal", "Foundation", "libobjc"):
            self.assertNotIn(name, self.libraries(plain))
        self.assertNotIn("vela_gpu", subprocess.check_output(["nm", plain], text=True))
        done = subprocess.run([plain], env={"VELA_GPU": "require", "VELA_GPU_TRACE": "1"}, capture_output=True,
                              text=True, timeout=60)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, triple_sum(), ""))

    def test_kernel_prefix(self):
        # The loader owns the prefix only in a flagged build.
        file = self.write("prefix.vel", "fn vx_gpu_0(a: u64) -> bool { return a > 1 }\nfn main() { print(vx_gpu_0(2)) }\n")
        self.assertEqual(self.vela("run", file).stdout, "true\n")
        declaration = "extern fn vx_gpu_0(a: u64, b: u64, c: u64) -> bool\n"
        file = self.write("declared.vel", "fn main() { print(vx_gpu_0(1, 2, 3)) }\n" + declaration)
        self.assertIn("unsupported external declaration", self.vela("run", file, status=1).stderr)

    def test_same_as_baseline(self):
        if BASELINE is None:
            self.skipTest("no --baseline")
        def compare(name):
            file, products = ROOT / "examples" / f"{name}.vel", []
            for root in (ROOT, BASELINE):
                out = self.work / root.name / name.replace("/", "_")
                out.parent.mkdir(exist_ok=True)
                self.vela("build", file, "-o", out, root=root)
                products.append((self.vela("asm", file, root=root).stdout, out.read_bytes()))
            return products[0] == products[1]
        with ThreadPoolExecutor(3) as pool:
            self.assertEqual(dict(zip(EXAMPLES, pool.map(compare, EXAMPLES))), dict.fromkeys(EXAMPLES, True))


class CompilerMode(Case):
    """The --gpu mode alone, with a C function in place of the bridge."""

    def compile(self, source, status=0):
        self.vela("check", self.source)  # refresh the tools
        file = self.write("kernel.vel", source)
        done = subprocess.run([TOOLS / "vela-core", "--darwin", "--gpu", file], capture_output=True, text=True)
        self.assertEqual(done.returncode, status, done.stderr)
        return done

    def test_declarations(self):
        body = "fn main() { print(1) }\n"
        good = "extern fn vx_gpu_%s(%s) -> bool\n"
        base = "a: u64, b: u64, c: u64"
        kinds = "d: u64, e: i64, f: u32, g: f32, h: bool, i: u8[], mut j: u32[], k: f32[], mut l: u64[], m: string"
        for name, extra in (("0", ""), ("9999", ", " + kinds)):
            self.compile(body + good % (name, base + extra))
        for name in ("", "00", "01", "x", "1x", "10000"):
            self.assertIn("reserved GPU kernel name", self.compile(body + good % (name, base), 1).stderr)
        for kind in ("f64", "f64[]", "Blob", "vector", "dict"):
            done = self.compile(body + good % ("0", f"{base}, d: {kind}"), 1)
            self.assertIn("unsupported GPU kernel argument d", done.stderr)
        # A kernel reads a string and never changes it.
        self.assertIn("expected mutable array", self.compile(body + good % ("0", f"{base}, mut d: string"), 1).stderr)
        for line in ("extern fn vx_gpu_0(a: u64, b: u64) -> bool\n", "extern fn vx_gpu_0(%s) -> u64\n" % base,
                     "extern fn vx_gpu_0(%s)\n" % base):
            self.assertIn("invalid GPU kernel signature", self.compile(body + line, 1).stderr)
        self.assertIn("reserved GPU kernel name", self.compile(body + "fn vx_gpu_0() { print(1) }\n", 1).stderr)
        for name in ("other", "vx_external_puts", "linuxsys_osExit2"):
            self.assertIn("invalid Linux adapter",
                          self.compile(body + f"extern fn {name}({base}) -> bool\n", 1).stderr)

    def test_hosted_mode_has_no_kernels(self):
        self.vela("check", self.source)
        file = self.write("kernel.vel", "fn main() { print(1) }\nextern fn vx_gpu_0(a: u64, b: u64, c: u64) -> bool\n")
        for mode in ("--hosted", "--sqlite", "--package-ui"):
            done = subprocess.run([TOOLS / "vela-core", "--darwin", mode, file], capture_output=True, text=True)
            self.assertEqual(done.returncode, 1, mode)

    def test_call(self):
        # Every kind of argument, through the optimizer, with a callee that
        # destroys each register the platform ABI lets it destroy.
        source = """
fn offer(a: u32[], data: u8[], f: f32[], w: u64[], flag: bool, k: u32, q: f32, z: i64, mut out: u32[]) -> u64 {
    before = a.len + 7
    done = 0
    for round in 0..3 {
        if !vx_gpu_42(a.len * 2, round, a.len, a, data, f, w, flag, k, q, z, mut out) {
            for i in 0..a.len { out[i] = a[i] * k + u32(round) }
            done = done + 1
        }
        before = before + k * 2
    }
    return u64(before) * 1000 + done * 100 + a.len + u64(k)
}
fn main() {
    a = u32s(10)
    for i in 0..10 { a[i] = u32(i) }
    out = u32s(8)
    data = heap(100)
    for i in 0..100 { data[i] = i }
    f = f32s(4)
    f[3] = f32(2.5)
    w = array(5)
    w[1] = 11
    print(offer(view(a, 1, 8), view(data, 3, 9), f, view(w, 1, 2), true, u32(3), f32(1.5), i64(0) - 2, mut out))
    for i in 0..8 { print(u64(out[i])) }
}
""".replace("before = before + k * 2", "before = before + u64(k) * 2")
        flat = self.write("offer.vel", source.replace("vx_gpu_42", "offered"))
        flat.write_text(flat.read_text() + "fn offered(a0: u64, a1: u64, a2: u64, a3: u32[], a4: u8[], a5: f32[], "
                        "a6: u64[], a7: bool, a8: u32, a9: f32, a10: i64, mut a11: u32[]) -> bool { return false }\n")
        self.vela("check", flat)
        program = subprocess.check_output([TOOLS / "vela-bundle", "--hosted", ROOT, flat], text=True)
        program, count = re.subn(r"fn offered\((.*)\) -> bool \{ return false \}",
                                 r"extern fn vx_gpu_42(\1) -> bool", program)
        self.assertEqual(count, 1)
        listing = self.write("raw.s", self.compile(program.replace("offered(", "vx_gpu_42(")).stdout)
        listing = self.write("program.s", subprocess.check_output([TOOLS / "vela-optimize", listing], text=True))
        self.assertEqual(listing.read_text().count("bl _vela_gpu_run\n"), 1)
        driver = TOOLS / "vela-darwin"
        app = subprocess.check_output([driver, "render", ROOT, "hosted", "vector"], text=True)
        app += subprocess.check_output([driver, "program", listing, "vector"], text=True)
        self.write("app.s", app)
        self.write("abi.s", ".set VELA_HOSTED, 1\n.set VELA_GPU, 1\n" + (ROOT / "tools/darwin/abi.s").read_text())
        self.write("bridge.c", r"""
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#define TAG (UINT64_C(1) << 63)
static uint64_t rounds;
static const uint64_t *elements(uint64_t word, uint64_t *count) {
    const uint64_t *p = (const uint64_t *)(word & ~TAG);
    *count = p[-1];
    return word & TAG ? (const uint64_t *)*p : p;
}
__attribute__((noinline)) static void clobber(void) {
    __asm__ volatile(
        "mov x0, #-1\n mov x1, #-1\n mov x2, #-1\n mov x3, #-1\n mov x4, #-1\n mov x5, #-1\n"
        "mov x6, #-1\n mov x7, #-1\n mov x8, #-1\n mov x9, #-1\n mov x10, #-1\n mov x11, #-1\n"
        "mov x12, #-1\n mov x13, #-1\n mov x14, #-1\n mov x15, #-1\n mov x16, #-1\n mov x17, #-1\n"
        ::: "x0", "x1", "x2", "x3", "x4", "x5", "x6", "x7", "x8", "x9", "x10", "x11", "x12", "x13",
            "x14", "x15", "x16", "x17", "cc", "memory");
}
uint64_t vela_gpu_run(uint64_t kernel, const uint64_t *args) {
    uint64_t n[4], sp;
    __asm__("mov %0, sp" : "=r"(sp));
    const uint32_t *a = (const uint32_t *)elements(args[-6], &n[0]);
    const uint8_t *data = (const uint8_t *)elements(args[-8], &n[1]);
    const float *f = (const float *)elements(args[-10], &n[2]);
    const uint64_t *w = elements(args[-12], &n[3]);
    uint64_t out_count;
    uint32_t *out = (uint32_t *)elements(args[-22], &out_count), q = (uint32_t)args[-18];
    float half;
    memcpy(&half, &q, 4);
    int ok = kernel == 42 && args[0] == 16 && args[-2] == rounds && args[-4] == 8 && sp % 16 == 0 &&
        args[-6] >> 63 && args[-8] >> 63 && !(args[-10] >> 63) && args[-12] >> 63 && !(args[-22] >> 63) &&
        n[0] == 8 && a[0] == 1 && a[7] == 8 && n[1] == 9 && data[0] == 3 && data[8] == 11 &&
        n[2] == 4 && f[3] == 2.5f && n[3] == 2 && w[0] == 11 && args[-14] == 1 && (uint32_t)args[-16] == 3 &&
        half == 1.5f && (int64_t)args[-20] == -2 && out_count == 8;
    printf("call %llu %s\n", (unsigned long long)rounds, ok ? "ok" : "bad");
    fflush(stdout);
    if (rounds++ == 1) for (int i = 0; i < 8; i++) out[i] = 7;
    clobber();
    return rounds == 2;
}
void vela_gpu_unmap(uint64_t address, uint64_t size) { (void)address; (void)size; }
void vela_gpu_exit(void) { clobber(); printf("exit\n"); fflush(stdout); }
""")
        subprocess.run(["/usr/bin/clang", "-arch", "arm64", "-O2", "-Wall", "-Werror", "bridge.c", "app.s", "abi.s",
                        "-o", "offer"], cwd=self.work, check=True, stderr=subprocess.DEVNULL)
        done = subprocess.run([self.work / "offer"], capture_output=True, text=True, timeout=60)
        expected = ["call 0 ok", "call 1 ok", "call 2 ok", str((8 + 7 + 18) * 1000 + 200 + 8 + 3)]
        expected += [str(i * 3 + 2) for i in range(1, 9)] + ["exit"]
        self.assertEqual((done.returncode, done.stdout.split("\n")[:-1]), (0, expected))

    def test_hooks(self):
        # Exit status and munmap arguments must survive the two hooks.
        self.write("abi.s", ".set VELA_GPU, 1\n" + (ROOT / "tools/darwin/abi.s").read_text())
        self.write("call.s", """
.text
.p2align 2
.globl _call
_call:
    stp x29, x30, [sp, #-16]!
    mov x8, x2
    bl _vela_darwin_syscall
    ldp x29, x30, [sp], #16
    ret
""")
        self.write("main.c", r"""
#include <stdint.h>
#include <stdio.h>
#include <sys/mman.h>
uint64_t call(uint64_t a, uint64_t b, uint64_t number);
static uint64_t seen[2];
static char *pages;
void vela_gpu_unmap(uint64_t address, uint64_t size) {
    seen[0] = address;
    seen[1] = size;
    pages[0]++; // still mapped
}
void vela_gpu_exit(void) { printf("exit hook\n"); fflush(stdout); }
int main(void) {
    size_t size = 1 << 20;
    pages = mmap(0, size, PROT_READ | PROT_WRITE, MAP_ANON | MAP_PRIVATE, -1, 0);
    uint64_t status = call((uint64_t)pages, size, 215);
    char resident;
    int gone = mincore(pages, 1, &resident) != 0 || msync(pages, size, MS_ASYNC) != 0;
    printf("unmap %llu %d %d\n", status, seen[0] == (uint64_t)pages && seen[1] == size, gone);
    fflush(stdout);
    call(70, 0, 93);
}
""")
        subprocess.run(["/usr/bin/clang", "-arch", "arm64", "-Wno-format", "main.c", "call.s", "abi.s", "-o", "hooks"],
                       cwd=self.work, check=True, stderr=subprocess.DEVNULL)
        done = subprocess.run([self.work / "hooks"], capture_output=True, text=True, timeout=60)
        self.assertEqual((done.returncode, done.stdout), (70, "unmap 0 1 1\nexit hook\n"))


class Explain(Case):
    """Loops appear under their place and names in the user's modules."""

    def setUp(self):
        super().setUp()
        # Line endings, wide characters and two loops in one line.
        self.write("tile.vel", "// A module.\r\nfn note(x: u64) -> u64 {\r\n    print(x)\r\n    return x\r\n}\r\n\r\n"
                   "fn mark(mut a: u64[]) {\r\n    for i in 0..a.len { a[i] = note(i) * 2 + 1 }\r\n}\r\n")
        self.entry = self.write("entry.vel", """import tile
import scan
fn grid(k: u64, mut a: u64[]) {
    n = 100
    if "é" != "e" { for i in 0..n { for j in 0..n { a[i * n + j] = i * j + k } } }
}
fn main() {
    a = array(10000)
    grid(3, mut a)
    tile.mark(mut a)
    for i in 0..3 { print(a[i]) }
}
""")

    def test_places(self):
        done = self.vela("explain", self.entry, "--json", "--with-gpu")
        self.assertEqual(done.stderr, "")
        report = json.loads(done.stdout)
        self.assertEqual((report["ok"], report["file"], report["static"]), (True, str(self.entry), True))
        rows = [(Path(x["file"]).name, x["line"], x["column"], x["function"], x["decision"], x["kernel"])
                for x in report["loops"]]
        self.assertEqual(rows, [("entry.vel", 5, 21, "grid", "accepted", "vela_k0"),
                                ("entry.vel", 5, 37, "grid", "inner", "vela_k0"),
                                ("entry.vel", 11, 5, "main", "refused", None),
                                ("tile.vel", 8, 5, "tile.mark", "refused", None)])
        self.assertEqual((report["accepted"], report["refused"]), (1, 2))
        self.assertEqual(report["loops"][3]["reason"], "calls tile.note, which calls print")
        self.assertEqual(self.vela("explain", self.entry, "--with-gpu", "--json").stdout, done.stdout)

    def test_text(self):
        # Paths keep the folder as the user wrote it.
        folder = self.work / "sub"
        folder.mkdir()
        for name, prefix in (("entry.vel", ""), ("sub/../entry.vel", "sub/../"), (self.entry, f"{self.work}/")):
            lines = self.vela("explain", name, "--with-gpu").stdout.splitlines()
            self.assertEqual(lines[0], f"{prefix}entry.vel:5:21  [accepted] grid: vela_k0, two dimensions")
            self.assertEqual(lines[3], f"{prefix}tile.vel:8:5  [refused] tile.mark: calls tile.note, which calls print")
            self.assertEqual(lines[4], "1 loop accepted and 2 refused.")
        # A module without an entry function has loops too.
        done = self.vela("explain", "tile.vel", "--with-gpu")
        self.assertIn("tile.vel:8:5  [refused] mark: calls note, which calls print\n", done.stdout)

    def test_loader_is_ordinary_vela(self):
        # The loader is also a valid hosted program, apart from its dialect.
        self.vela("check", ROOT / "packages/vela/bootstrap/core/bundle.vel")

    def test_library_loops(self):
        # Loops outside the user's modules never run on the GPU.
        report = json.loads(self.vela("explain", ROOT / "examples/async/race.vel", "--with-gpu", "--json").stdout)
        self.assertEqual((report["accepted"], report["refused"], report["loops"]), (0, 0, []))

    def test_errors(self):
        file = self.write("bad.vel", "fn main() {\n    for i in 0..3 { x = y }\n}\n")
        for json_option in ([], ["--json"]):
            gpu, cpu = (self.vela("explain", file, *flag, *json_option, status=1) for flag in (["--with-gpu"], []))
            self.assertEqual((gpu.stdout, gpu.stderr), (cpu.stdout, cpu.stderr))
        # The ordinary report is a different question and stays as it was.
        self.assertIn("No remarks for", self.vela("explain", self.entry).stdout)


class Flagged(Case):
    """Complete builds with the real planner and bridge."""

    def built(self, *args, **env):
        self.vela("build", self.source, *args, **env)
        return self.work / "out"

    def require_device(self):
        if mac().reason:
            self.skipTest(mac().reason)

    @uses_device
    def test_dispatch(self):
        out = self.built("--with-gpu", "-o", "out")
        self.assertIn("Metal.framework", self.libraries(out))
        self.require_device()
        run = lambda **env: subprocess.run([out], env={"HOME": os.environ["HOME"], **settings(), **env}, capture_output=True,
                                           text=True, timeout=120)
        done = run(VELA_GPU="require", VELA_GPU_TRACE="1")
        self.assertEqual((done.returncode, done.stdout), (0, triple_sum()), done.stderr)
        line = re.search(r"^vela-gpu: dispatch kernel=vela_k\d+ place=triple n=100000 gpu_ns=(\d+) ", done.stderr, re.M)
        self.assertTrue(line, done.stderr)
        self.assertGreater(int(line[1]), 0)
        self.assertRegex(done.stderr, r"(?m)^vela-gpu: summary device=Apple_\S+ dispatches=[1-9]")
        done = run(VELA_GPU="off", VELA_GPU_TRACE="1")
        self.assertEqual((done.returncode, done.stdout), (0, triple_sum()), done.stderr)
        self.assertNotIn("vela-gpu: dispatch", done.stderr)

    def test_only_test_builds_accept_any_device(self):
        # Exact results were established for Apple7 and later. What a build
        # does not contain, no variable can switch on.
        for test, switches in (("", 0), ("1", 1)):
            out = self.built("--with-gpu", "-o", "out", VELA_GPU_TEST=test)
            self.assertEqual(out.read_bytes().count(b"VELA_GPU_ANY_DEVICE\0"), switches)

    def test_any_machine(self):
        # Correct with or without a device, and quiet unless asked.
        out = self.built("--with-gpu", "-o", "out")
        for mode in ({}, {"VELA_GPU": "off"}, {"VELA_GPU": "force"}):
            done = subprocess.run([out], env={"HOME": os.environ["HOME"], **settings(), **mode}, capture_output=True, text=True,
                                  timeout=300)
            self.assertEqual((done.returncode, done.stdout, done.stderr), (0, triple_sum(), ""), mode)

    @uses_device
    def test_exits(self):
        # The summary comes from the hook before _exit, whatever ends the
        # program. Status, messages and output match the ordinary executable.
        file = self.write("exits.vel", """
fn fill(mut a: u32[], k: u32) { for i in 0..a.len { a[i] = u32(i) ^ k } }
fn main() {
    for r in 0..3 {
        a = u32s(1000000)
        fill(mut a, u32(r))
        print(u64(a[999999]))
    }
    b = u32s(2000)
    if arg(1) == "fail" { fail("stopped") }
    if arg(1) == "trap" { print(u64(b[b.len + 9])) }
    if arg(1) == "fault" { for i in 0..3000 { b[i] = u32(i) } }
}
""")
        self.vela("build", file, "--with-gpu", "-o", "gpu")
        self.require_device()
        self.vela("build", file, "-o", "cpu")
        for word, status, fallbacks in (("", 0, 0), ("fail", 1, 0), ("trap", 70, 0), ("fault", 70, 1)):
            env = {"HOME": os.environ["HOME"], "VELA_GPU": "force", "VELA_GPU_TRACE": "1", **settings()}
            gpu, cpu = (subprocess.run([self.work / name, word], env=env, capture_output=True, text=True, timeout=120)
                        for name in ("gpu", "cpu"))
            lines = gpu.stderr.splitlines(True)
            self.assertEqual((gpu.returncode, cpu.returncode), (status, status), gpu.stderr)
            self.assertEqual(gpu.stdout, cpu.stdout)
            self.assertEqual("".join(line for line in lines if not line.startswith("vela-gpu: ")), cpu.stderr)
            self.assertRegex(lines[-1], rf"^vela-gpu: summary device=Apple_\S+ dispatches=3 fallbacks={fallbacks} ")

    def test_option_positions(self):
        for args in (("-o", "out", "--with-gpu"), ("--self-hosted", "--with-gpu", "-o", "out")):
            out = self.built(*args)
            self.assertIn("Metal.framework", self.libraries(out))
            out.unlink()
        self.vela("build", self.source, "--with-gpu")
        self.assertIn("Metal.framework", self.libraries(self.work / "triple"))
        file = self.write("args.vel", TRIPLE.replace("    print(sum)\n", ARGS.split("\n", 1)[1][:-2]))
        done = self.vela("run", file, "--with-gpu", "--", "--with-gpu", "--", "-o", "x")
        self.assertEqual(done.stdout, "<--with-gpu>\n<-->\n<-o>\n<x>\n<>\n")

    def test_no_eligible_loop(self):
        file = self.write("none.vel", 'fn main() { print("extern fn vx_gpu_0") }\n')
        done = self.vela("build", file, "--with-gpu", "-o", "gpu")
        warning = "warning: no loop in %s can run on the GPU, building an ordinary CPU executable\n"
        self.assertEqual(done.stderr, warning % file + "  It has no counted loop, such as `for i in 0..n`.\n")
        self.vela("build", file, "-o", "cpu")
        self.assertEqual((self.work / "gpu").read_bytes(), (self.work / "cpu").read_bytes())
        # Name the first reasons and where to find the others.
        file = self.write("none.vel", "fn main() {\n" + "    for i in 0..3 { print(i) }\n" * 5 + "}\n")
        lines = self.vela("run", file, "--with-gpu").stderr.splitlines()
        self.assertEqual(lines[0] + "\n", warning % file)
        self.assertEqual([line.split("  ")[1] for line in lines[1:4]], [f"{file}:{n}:5" for n in (2, 3, 4)])
        self.assertEqual(lines[4:], [f"  Run vela explain {file} --with-gpu to see every loop."])

    def test_kernel_prefix(self):
        for text in ("fn vx_gpu_0(a: u64) -> bool { return a > 1 }\nfn main() { print(vx_gpu_0(2)) }\n",
                     "extern fn vx_gpu_0(a: u64, b: u64, c: u64) -> bool\nfn main() { print(1) }\n",
                     "fn main() { vx_gpu_0 = 1\n print(vx_gpu_0) }\n",
                     "fn main() { print(vx_gpu_0(1, 2, 3)) }\n",
                     "fn use(vx_gpu_0: fn(u64) -> bool) -> bool { return vx_gpu_0(1) }\nfn main() { print(1) }\n",
                     "struct vx_gpu_0 { a: u64 }\nfn main() { print(1) }\n",
                     "const vx_gpu_0 = 1\nfn main() { print(1) }\n"):
            done = self.vela("run", self.write("prefix.vel", text), "--with-gpu", status=1)
            self.assertRegex(done.stderr, "^(reserved identifier vx_gpu_0|unsupported external declaration)\n$", text)
        self.write("vx.vel", "fn gpu_0(a: u64) -> bool { return a > 1 }\n")
        file = self.write("module.vel", "import vx\nfn main() { print(vx.gpu_0(2)) }\n")
        self.assertEqual(self.vela("run", file).stdout, "true\n")
        self.assertEqual(self.vela("run", file, "--with-gpu", status=1).stderr, "reserved identifier vx_gpu_0\n")

    def test_failed_build_keeps_output(self):
        out = self.work / "out"
        out.write_text("an earlier result")
        before = out.stat()
        for text in ("fn main() { print(missing) }\n", "fn main() { x = 1 + true }\n", "fn main() {\n", "",
                     TRIPLE.replace("u32(3)", "3")):
            file = self.write("bad.vel", text)
            flagged = self.vela("build", file, "--with-gpu", "-o", "out", status=1)
            # The same mistake gets the same words without the flag.
            self.assertEqual(flagged.stderr, self.vela("build", file, "-o", "out", status=1).stderr)
        for name in ("triple.vel", "link", "folder"):
            path = self.work / name
            if name == "link": path.symlink_to(out)
            if name == "folder": path.mkdir()
            self.vela("build", self.source, "--with-gpu", "-o", name, status=1)
        self.assertEqual(self.source.read_text(), TRIPLE)
        after = out.stat()
        self.assertEqual((before.st_ino, before.st_mtime_ns), (after.st_ino, after.st_mtime_ns))
        self.assertEqual([p for p in self.work.iterdir() if p.name.startswith(".vela")], [])

    def checkout(self):
        """Copy the compiler with its tools, so that a test may damage it."""
        root = self.work / "a checkout"
        files = subprocess.check_output(["git", "-C", ROOT, "ls-files", "-co", "--exclude-standard", "--", "vela",
                                         "tools/linux", "tools/darwin", "packages/vela/bootstrap", "packages/vela/src"],
                                        text=True).splitlines()
        for name in files:
            if (ROOT / name).is_file():
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ROOT / name, root / name)
        shutil.copytree(TOOLS, root / ".build/darwin-arm64", ignore=shutil.ignore_patterns("hosted.*", "prepare.*"))
        return root

    def test_a_planner_that_fails(self):
        self.built("--with-gpu", "-o", "flagged")
        self.vela("build", self.source, "-o", "ordinary")
        ordinary = (self.work / "ordinary").read_bytes()
        root = self.checkout()
        planner = root / ".build/darwin-arm64/vela-gpu"
        planner.rename(planner.with_name("real"))
        # A short limit for the script that never ends.
        hosted = root / "packages/vela/bootstrap/core/hosted.sh"
        text = hosted.read_text()
        self.assertEqual(text.count("ulimit -t 20 "), 1)
        hosted.write_text(text.replace("ulimit -t 20 ", "ulimit -t 1 "))
        none = self.write("none.vel", "fn main() { print(1) }\n")
        real = f"'{planner.with_name('real')}' \"$@\" || exit 9\n"
        cases = (
            (self.source, "echo first >&2\necho second >&2\nexit 3\n", "exit status 3, first"),
            (self.source, "echo partial >$2\nkill -SEGV $$\n", "ended by signal 11"),
            (self.source, "while :; do :; done\n", "no result after 20 seconds of CPU time"),
            (self.source, real + "echo '}' >>$2\n", "invalid program, gpu.vel:"),
            # Without a loop for the GPU it runs again to say why.
            (none, f"[ $1 != --explain ] || exit 4\n{real}", "exit status 4, "),
        )
        for source, script, cause in cases:
            with self.subTest(cause=cause):
                planner.unlink(missing_ok=True)
                planner.write_text("#!/bin/sh\n" + script)
                planner.chmod(0o755)
                out = self.write("out", "an earlier result")
                done = self.vela("build", source, "--with-gpu", "-o", out, status=1, root=root)
                self.assertRegex(done.stderr, rf"\Ainternal error: the GPU planner failed: {cause}.*\n\Z")
                self.assertEqual(out.read_text(), "an earlier result")
                done = self.vela("build", source, "--with-gpu", "-o", out, root=root, VELA_GPU_PLANNER="")
                warning = f"warning: the GPU planner failed, building an ordinary CPU executable: {cause}"
                self.assertRegex(done.stderr, rf"\A{warning}.*\n\Z")
                if source == self.source:
                    self.assertEqual(out.read_bytes(), ordinary)
                done = self.vela("run", source, "--with-gpu", root=root, VELA_GPU_PLANNER="")
                self.assertEqual(done.stdout, self.vela("run", source).stdout)
                if "invalid" not in cause:
                    done = self.vela("explain", source, "--with-gpu", status=1, root=root, VELA_GPU_PLANNER="")
                    self.assertRegex(done.stderr, rf"\Ainternal error: the GPU planner failed: {cause}.*\n\Z")
                    self.assertEqual(done.stdout, "")

    def test_separate_products(self):
        # Edit the planner and the bridge in a copy. Ordinary tools, stamps and
        # executables stay the same. A broken bridge leaves the output alone.
        self.built("--with-gpu", "-o", "out")
        root = self.checkout()
        tools = root / ".build/darwin-arm64"
        self.vela("build", self.source, "-o", "before", root=root)

        def state():
            return {p.name: p.stat().st_ino for p in tools.iterdir() if not p.name.startswith(("bridge-", "gpu", "vela-gpu"))}

        ordinary, planner = state(), (tools / "gpu.ready").read_text()
        bridges = {p.name for p in tools.glob("bridge-*")}
        with (root / "packages/vela/bootstrap/gpu/main.vel").open("a") as stream:
            stream.write("// A later edit\n")
        with (root / "tools/darwin/gpu/trace.m").open("a") as stream:
            stream.write("// A later edit\n")
        self.vela("build", self.source, "-o", "after", root=root)
        self.assertEqual(ordinary, state())
        self.assertEqual((tools / "gpu.ready").read_text(), planner)
        self.assertEqual((self.work / "before").read_bytes(), (self.work / "after").read_bytes())
        self.vela("build", self.source, "--with-gpu", "-o", "gpu", root=root)
        self.assertEqual(ordinary, state())
        self.assertNotEqual((tools / "gpu.ready").read_text(), planner)
        self.assertEqual(len({p.name for p in tools.glob("bridge-*")} - bridges), 1)
        kept = (self.work / "gpu").read_bytes()
        with (root / "tools/darwin/gpu/trace.m").open("a") as stream:
            stream.write("#error broken on purpose\n")
        done = self.vela("build", self.source, "--with-gpu", "-o", "gpu", status=1, root=root)
        self.assertIn("could not compile the Metal bridge", done.stderr)
        (root / "tools/darwin/gpu/trace.m").unlink()
        done = self.vela("build", self.source, "--with-gpu", "-o", "gpu", status=1, root=root)
        self.assertIn("incomplete Metal bridge", done.stderr)
        self.assertEqual((self.work / "gpu").read_bytes(), kept)
        self.assertEqual(ordinary, state())


def complete():
    parts = [ROOT / "packages/vela/bootstrap/gpu/main.vel"]
    parts += [ROOT / f"tools/darwin/gpu/{name}.m" for name in ("bridge", "batch", "stream", "encode", "device", "trace", "memory", "buffers")]
    return all(path.is_file() for path in parts)


if not complete():
    Flagged = unittest.skip("the planner or the Metal bridge is missing")(Flagged)
    Explain = unittest.skip("the planner or the Metal bridge is missing")(Explain)

if __name__ == "__main__":
    if "--baseline" in sys.argv:
        at = sys.argv.index("--baseline")
        BASELINE = Path(sys.argv[at + 1]).resolve()
        del sys.argv[at:at + 2]
    unittest.main()
