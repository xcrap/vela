"""Run native Vela code with guarded, non-reusing allocations.

Only the test program and runtime allocator references change. The linked C
harness keeps released pages inaccessible until process exit, so an access
through any former owner fails even if the allocator would reuse the address.
"""
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[3]
VELA = ROOT / "vela"

HELPERS = """
struct Pair { left: string, right: string }

fn pair(prefix: string, n: u64) -> Pair {
    value = prefix + text(n)
    return Pair(value, value)
}

fn swap(p: Pair) -> Pair {
    return Pair(p.right, p.left)
}

fn recurse(s: string, n: u64) -> string {
    local = heap(n)
    if n == 0 { return s }
    local[0] = n
    return recurse(s + text(local[0]), n - 1)
}

fn evaluate(n: u64) -> bool {
    print("evaluated")
    return contains("island " + text(n), text(n))
}

fn maybe(n: u64) -> Result<Pair> {
    if n & 1 == 0 { return failure("missing " + text(n)) }
    return success(pair("ok ", n))
}

fn unpack(label: string, item: Pair) -> Result {
    return success(label + item.left + item.right)
}

fn report(n: u64) -> Result {
    scratch = heap(64)
    // An early return must also release the first argument and scratch.
    return unpack("n " + text(n), maybe(n)?)
}

fn checked(n: u64) -> Result<Pair> {
    value = report(n)?
    return success(Pair(value, value))
}

fn find(n: u64) -> string {
    outer = heap(128 + n)
    prefix = "Açores " + text(n)
    for i in 0..12 {
        scratch = heap(32 + i)
        moved = move scratch
        moved[0] = i
        item = pair(prefix, moved[0])
        if i == n {
            result = item.left + "!"
            return result
        }
    }
    return prefix
}
"""

PROGRAM = """
import helpers

fn invoke(cb: scoped fn() -> string) -> string { return cb() }
fn forward(cb: scoped fn() -> string) -> string { return invoke(cb) }

fn trial(which: u64) {
    if which == 7 {
        for i in 0..32 {
            label = "Pico " + text(i)
            result = forward(fn[label]() { return label })
            label = "replaced"
            print(result)
        }
    }
    if which == 0 {
        a = helpers.pair("Pico ", 3)
        copy = a
        a.left = a.left + "!"
        a.right = a.right
        a = helpers.swap(a)
        a = helpers.Pair(a.right, a.left)
        print(a.left)
        print(a.right)
        a = a
        copy.left = "literal"
        print(copy.right)
        helpers.pair("discard", 4)
    }
    if which == 1 {
        print(false && helpers.evaluate(12))
        print(true || helpers.evaluate(34))
        print(true && helpers.evaluate(56))
        print(false || helpers.evaluate(78))
        print(contains(text(100), text(1)) && (false || text(2) != text(3)))
    }
    if which == 2 {
        s = "São " + "Miguel"
        alias = s
        s = helpers.recurse(s, 6)
        print(s)
        print(alias)
        print(helpers.find(8))
        print(helpers.find(15))
    }
    if which == 3 {
        i = 0
        total = 0
        label = "start"
        while text(i) != "80" {
            n = 20_000 + i
            input = heap(n)
            output = move input
            final = move output
            n = 0
            j = final.len - 1
            final[j] = final[j] + i
            total = total + final[j]
            label = "n=" + text(i)
            i = i + 1
        }
        print(total)
        print(label)
    }
    if which == 4 {
        empty = heap(0)
        print(empty.len)
        print("item " + text(7))
    }
    if which == 5 {
        ORIGINALS
        REPLACEMENTS
        USES
    }
    if which == 6 {
        for i in 0..24 {
            r = helpers.checked(i)
            copy = r
            r = failure("replace " + text(i))
            r = r
            if copy.ok {
                item = copy.value
                item.left = "changed"
                print(item.right)
            } else {
                print(copy.error)
            }
        }
    }
}
"""

# Protect all pages of a freed allocation. Never recycle their addresses.
# A small red zone catches writes inside each page's alignment padding.
HARNESS = r"""
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

#ifdef __linux__
extern void trial(uint64_t which) __asm__("vx_user.trial");
#else
extern void trial(uint64_t which);
#endif

struct Block {
    unsigned char *pages, *ptr;
    size_t span, size;
    int released;
};
static struct Block blocks[2048];
static int count, strings, buffers, live, peak, fail_mode;

static void fail(const char *why) {
    fprintf(stderr, "allocation test failed: %s\n", why);
    exit(2);
}

static void *guarded(size_t n, int zero) {
    if (!n || n > 1024*1024 || count >= 2048) fail("unexpected allocation size or count");
    size_t page = (size_t)sysconf(_SC_PAGESIZE);
    size_t aligned = (n+15) & ~(size_t)15;
    size_t span = (aligned + 16 + page-1) / page * page;
    unsigned char *mem = mmap(NULL, span + page*2, PROT_NONE,
                              MAP_PRIVATE | MAP_ANON, -1, 0);
    if (mem == MAP_FAILED) fail("mmap");
    unsigned char *pages = mem + page;
    if (mprotect(pages, span, PROT_READ | PROT_WRITE)) fail("mprotect");
    unsigned char *ptr = pages + span - aligned;
    memset(ptr-16, 0xa5, aligned+16);
    if (zero) memset(ptr, 0, n);
    blocks[count++] = (struct Block){pages, ptr, span, n, 0};
    live++;
    if (live > peak) peak = live;
    return ptr;
}

void *track_malloc(size_t n) {
    if (fail_mode == 1) return NULL;
    strings++;
    return guarded(n, 0);
}

void *track_calloc(size_t count, size_t width) {
    if (fail_mode == 2) return NULL;
    if (!count || width > SIZE_MAX / count) fail("invalid calloc");
    buffers++;
    return guarded(count * width, 1);
}

void track_free(void *ptr) {
    for (int i = count-1; i >= 0; --i) {
        struct Block *b = &blocks[i];
        if (b->ptr != ptr) continue;
        if (b->released) fail("double free");
        for (int k = 1; k <= 16; k++)
            if (b->ptr[-k] != 0xa5) fail("write before allocation");
        for (unsigned char *p = b->ptr + b->size; p < b->pages + b->span; ++p)
            if (*p != 0xa5) fail("write beyond allocation");
        if (mprotect(b->pages, b->span, PROT_NONE)) fail("quarantine");
        b->released = 1;
        live--;
        return;
    }
    fail("free of foreign pointer");
}

int main(int argc, char **argv) {
    if (argc != 3) fail("arguments");
    fail_mode = atoi(argv[2]);
    trial((uint64_t)atoi(argv[1]));
    if (live != 0) fail("outstanding allocations on return");
    fprintf(stderr, "{\"malloc\":%d,\"calloc\":%d,\"peak\":%d}\n", strings, buffers, peak);
    return 0;
}
"""


def guarded_executable(base):
    """Instrument the Darwin assembly or the ELF program and its separate runtime."""
    (base / "harness.c").write_text(HARNESS, encoding="utf-8")
    asm = subprocess.check_output([VELA, "asm", "trial.vel"], cwd=base, text=True, timeout=30)
    symbols = ("malloc", "calloc", "free")
    if sys.platform == "linux":
        # Discard the runtime entry point. The harness owns main and calls trial.
        runtime = ROOT / "packages/vela/src/core.c"
        subprocess.run(["cc", "-O2", "-ffunction-sections", "-fdata-sections", "-Dmain=runtime_main",
                        "-c", runtime, "-o", "core.o"], cwd=base, check=True, timeout=30)
        flags = ["cc", "-O2", "core.o", "-Wl,--gc-sections"]
        for name in symbols:
            flags += [f"-Wl,--wrap={name}", f"-Dtrack_{name}=__wrap_{name}"]
    else:
        flags = ["/usr/bin/clang", "-O2"]
        for name in symbols:
            asm, count = re.subn(rf"\b_{name}\b", "_track_" + name, asm)
            if not count:
                raise AssertionError(f"unobserved allocator symbol {name}")
    (base / "instrumented.s").write_text(asm, encoding="utf-8")
    exe = base / "instrumented"
    subprocess.run([*flags, "instrumented.s", "harness.c", "-o", exe], cwd=base, check=True, timeout=30)
    return exe


class Lifetimes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        (ROOT / ".build").mkdir(exist_ok=True)
        temp = tempfile.TemporaryDirectory(prefix="lifetime-", dir=ROOT / ".build")
        cls.addClassCleanup(temp.cleanup)
        base = Path(temp.name)
        lines = lambda fmt: "\n".join(fmt.format(i=i) for i in range(20))
        code = (PROGRAM.replace("ORIGINALS", lines('p{i} = helpers.pair("v", {i})'))
                .replace("REPLACEMENTS", lines('p{i}.left = "new" + text({i})'))
                .replace("USES", lines("print(p{i}.right + p{i}.left)")))
        (base / "trial.vel").write_text(code, encoding="utf-8")
        (base / "helpers.vel").write_text(HELPERS, encoding="utf-8")
        cls.exe = guarded_executable(base)

    def invoke(self, case, fail=0):
        proc = subprocess.run([self.exe, str(case), str(fail)], capture_output=True,
                              text=True, timeout=10)
        self.assertEqual(proc.returncode, 70 if fail else 0, (proc.stdout, proc.stderr))
        if fail:
            self.assertIn("allocation failed", proc.stderr)
            return
        return proc.stdout, json.loads(proc.stderr)

    def test_scoped_text_survives_outer_reassignment(self):
        text, counts = self.invoke(7)
        self.assertEqual(text, "".join(f"Pico {i}\n" for i in range(32)))
        self.assertEqual(counts["malloc"], 32)
        self.assertEqual(counts["calloc"], 0)

    def test_returned_records_and_aliases(self):
        text, counts = self.invoke(0)
        self.assertEqual(text, "Pico 3!\nPico 3\nPico 3\n")
        self.assertGreater(counts["malloc"], 0)

    def test_short_circuit_temporaries(self):
        text, counts = self.invoke(1)
        self.assertEqual(text, "false\ntrue\nevaluated\ntrue\nevaluated\ntrue\ntrue\n")
        self.assertGreater(counts["malloc"], 0)

    def test_recursive_calls_and_early_returns(self):
        text, counts = self.invoke(2)
        self.assertEqual(text, "São Miguel654321\nSão Miguel\nAçores 88!\nAçores 15\n")
        self.assertGreater(counts["calloc"], 0)

    def test_moves_and_loop_cleanup(self):
        text, counts = self.invoke(3)
        self.assertEqual(text, "3160\nn=79\n")
        self.assertEqual(counts["calloc"], 80)
        self.assertGreater(counts["malloc"], 0)
        self.assertLessEqual(counts["peak"], 6, "allocations accumulated across iterations")

    def test_empty_buffers_and_allocation_failure(self):
        text, _ = self.invoke(4)
        self.assertEqual(text, "0\nitem 7\n")
        self.invoke(4, fail=1)
        self.invoke(4, fail=2)

    def test_checked_records_and_cross_type_errors(self):
        text, counts = self.invoke(6)
        self.assertEqual(text, "".join(f"n {i}ok {i}ok {i}\n" if i & 1 else f"missing {i}\n"
                                         for i in range(24)))
        self.assertEqual(counts["calloc"], 24)
        self.assertLessEqual(counts["peak"], 12)

    def test_spilled_string_fields(self):
        text, counts = self.invoke(5)
        self.assertEqual(text, "".join(f"v{i}new{i}\n" for i in range(20)))
        self.assertGreaterEqual(counts["peak"], 20)


if __name__ == "__main__":
    unittest.main(verbosity=2)
