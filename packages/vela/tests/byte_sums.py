"""Sums over every byte of an array, Blob, view or text.

The optimizer hands a loop over a proven range to one helper, which the Mac
runtime replaces with a vector kernel for 16 bytes or more. Compare every
spelling with Python, and run the kernel itself against unreadable pages."""
import os
import platform
import random
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
VELA = [str(ROOT / "vela")]
MASK = (1 << 64) - 1
LENGTHS = sorted({0, 1, 2, 7, 8, 9, *(n + d for n in (16, 32, 48, 64, 128, 256, 384) for d in (-1, 0, 1)), 1000, 5003})

FOLDS = """
fn each(data: u8[], seed: u64) -> u64 {
    total = seed
    for b in data { total = total + u64(b) }
    return total
}
fn plain(data: u8[], seed: u64) -> u64 {
    total = seed
    for b in data { total = total + b }
    return total
}
fn swapped(data: u8[], seed: u64) -> u64 {
    total = seed
    for b in data { total = u64(b) + total }
    return total
}
fn index(data: u8[], seed: u64) -> u64 {
    total = seed
    for i in 0..data.len { total = total + u64(data[i]) }
    return total
}
fn range(data: u8[], seed: u64, start: u64, stop: u64) -> u64 {
    total = seed
    for i in start..stop { total = total + data[i] }
    return total
}
fn blobEach(data: Blob, seed: u64) -> u64 {
    total = seed
    for b in data { total = total + u64(b) }
    return total
}
fn blobIndex(data: Blob, seed: u64) -> u64 {
    total = seed
    for i in 0..data.len { total = total + u64(data[i]) }
    return total
}
fn textEach(data: string, seed: u64) -> u64 {
    total = seed
    for b in data { total = total + u64(b) }
    return total
}
fn words(data: u64[], seed: u64) -> u64 {
    total = seed
    for w in data { total = total + u64(w) }
    return total
}
"""
PROGRAM = FOLDS + """
fn main() {
    read = readBlob(arg(1))
    all = read.value
    whole = thaw(all)
    content = readFile(arg(2))
    letters = content.value
    numbers = array(64)
    for i in 0..numbers.len { numbers[i] = ~i * 11400714819323198485 }
    sizes = array(COUNT)
LENGTHS    for k in 0..sizes.len {
        n = sizes[k]
        seed = 0 - 1000
        copy = snapshot(whole, 3, n)
        owned = copy.value
        front = slice(letters, 0, n)
        start = front.value
        line = text(each(owned, seed)) + " " + text(plain(owned, seed)) + " " + text(blobEach(owned, seed)) +
               " " + text(blobIndex(owned, seed)) + " " + text(textEach(start, seed))
        print(line)
        for at in 0..17 {
            a = text(each(view(whole, at, n), seed)) + " " + text(plain(view(all, at, n), seed))
            b = text(swapped(view(whole, at, n), seed)) + " " + text(index(view(all, at, n), seed))
            print(a + " " + b + " " + text(range(whole, seed, at, at + n)))
        }
    }
    for n in 0..65 { print(words(view(numbers, 0, n), 5)) }
    print(range(whole, 9, 40, 40))
    print(range(whole, 9, 40, 12))
}
"""
FAULT = """
fn main() {
    data = bytes(100)
    for i in 0..data.len { data[i] = 1 }
    total = 0
    print("before")
    word = arg(1)
    for i in 90..word.len * 10 { total = total + u64(data[i]) }
    print(total)
}
"""
# Each loop changes, reads or leaves something that a plain sum does not.
OTHERS = """
fn main() {
    data = bytes(200)
    for i in 0..data.len { data[i] = i }
    total = 0
    last = 0
    for b in data { total = total + u64(b)
        last = b
    }
    print(text(total) + " " + text(last))
    total = 0
    for b in data { if b == 150 { break }
        total = total + u64(b)
    }
    print(total)
    total = 0
    for b in data { total = total + u64(b) * 3 }
    print(total)
    total = 0
    for b in data { total = total ^ u64(b) }
    print(total)
    total = 1
    for b in data { total = total + total }
    print(total)
    total = 1
    for i in 0..data.len { data[i] = 7
        total = total + u64(data[i])
    }
    print(total)
}
"""
DRIVER = r"""
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
uint64_t guarded(uint64_t seed, uint64_t count, const uint8_t *data, uint64_t *kept);
int main(void) {
    size_t page = getpagesize(), room = 4 * page;
    uint8_t *map = mmap(0, room + 2 * page, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON, -1, 0);
    if (map == MAP_FAILED || mprotect(map, page, PROT_NONE) || mprotect(map + page + room, page, PROT_NONE)) return 2;
    uint8_t *first = map + page, *end = first + room;
    for (int fill = 0; fill < 2; fill++) {
        for (size_t i = 0; i < room; i++) first[i] = fill ? 255 : (uint8_t)(i * 167 + i / 251);
        for (size_t n = 0; n <= room; n += n < 700 ? 1 : 977) {
            for (size_t shift = 0; shift < 33 && shift + n <= room; shift++) {
                const uint8_t *at[2] = {first + shift, end - shift - n};
                for (int k = 0; k < 2; k++) {
                    uint64_t seed = (uint64_t)0 - n * shift, want = seed, kept = 0;
                    for (size_t i = 0; i < n; i++) want += at[k][i];
                    if (guarded(seed, n, at[k], &kept) != want || kept != 0) {
                        printf("length %zu shift %zu side %d kept %llu\n", n, shift, k, kept);
                        return 1;
                    }
                }
            }
        }
    }
    puts("ok");
}
"""
# Fill every register a caller may rely on, and report any that changed.
SAVED = [f"x{i}" for i in range(19, 29)]
VECTORS = [f"d{i}" for i in range(8, 16)]
WRAPPER = "\n.globl _guarded\n.p2align 2\n_guarded:\n    stp x29, x30, [sp, #-176]!\n    str x3, [sp, #16]\n" + \
    "".join(f"    stp x{i}, x{i + 1}, [sp, #{32 + (i - 19) * 8}]\n" for i in range(19, 29, 2)) + \
    "".join(f"    stp d{i}, d{i + 1}, [sp, #{112 + (i - 8) * 8}]\n" for i in range(8, 16, 2)) + \
    "".join(f"    mov {r}, #{r[1:]}00\n" for r in SAVED) + \
    "".join(f"    fmov {r}, x{19 + i}\n" for i, r in enumerate(VECTORS)) + "    mov x29, sp\n    bl .Ksum_bytes\n" + \
    "    mov x9, sp\n    sub x10, x9, x29\n" + \
    "".join(f"    sub x9, {r}, #{r[1:]}00\n    orr x10, x10, x9\n" for r in SAVED) + \
    "".join(f"    fmov x9, {r}\n    sub x9, x9, x{19 + i}\n    orr x10, x10, x9\n" for i, r in enumerate(VECTORS)) + \
    "    ldr x3, [sp, #16]\n    str x10, [x3]\n" + \
    "".join(f"    ldp x{i}, x{i + 1}, [sp, #{32 + (i - 19) * 8}]\n" for i in range(19, 29, 2)) + \
    "".join(f"    ldp d{i}, d{i + 1}, [sp, #{112 + (i - 8) * 8}]\n" for i in range(8, 16, 2)) + \
    "    ldp x29, x30, [sp], #176\n    ret\n"


class Sums(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="vela-sums-")
        self.addCleanup(self.temp.cleanup)
        self.dir = Path(self.temp.name)

    def vela(self, source, *args, name="sums"):
        path = self.dir / f"{name}.vel"
        path.write_text(source)
        return subprocess.run([*VELA, "run", str(path), *(["--", *args] if args else [])], capture_output=True, text=True)

    def test_every_spelling(self):
        data = random.Random(5).randbytes(6000)
        text = "".join(random.Random(6).choices("abcxyz 0189~", k=6000))
        (self.dir / "data").write_bytes(data)
        (self.dir / "text").write_text(text)
        source = PROGRAM.replace("COUNT", str(len(LENGTHS)))
        source = source.replace("LENGTHS", "".join(f"    sizes[{k}] = {n}\n" for k, n in enumerate(LENGTHS)))
        run = self.vela(source, str(self.dir / "data"), str(self.dir / "text"))
        self.assertEqual(run.returncode, 0, run.stderr)
        seed, want = MASK + 1 - 1000, []
        for n in LENGTHS:
            own = (seed + sum(data[3:3 + n])) & MASK
            want.append(" ".join(map(str, [own] * 4 + [(seed + sum(text[:n].encode())) & MASK])))
            want += [" ".join([str((seed + sum(data[at:at + n])) & MASK)] * 5) for at in range(17)]
        numbers = [((MASK - i) * 11400714819323198485) & MASK for i in range(64)]
        want += [str((5 + sum(numbers[:n])) & MASK) for n in range(65)] + ["9", "9"]
        self.assertEqual(run.stdout.splitlines(), want)

    def test_sums_reach_the_helper(self):
        path = self.dir / "folds.vel"
        path.write_text(FOLDS + "fn main() {\n    a = bytes(3)\n    w = array(3)\n    b = freeze(a)\n"
                        "    print(each(a, 1) + plain(a, 1) + swapped(a, 1) + index(a, 1) + range(a, 1, 0, 2) + "
                        "blobEach(b, 1) + blobIndex(b, 1) + textEach(\"abc\", 1) + words(w, 1))\n}\n")
        run = subprocess.run([*VELA, "asm", str(path)], capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(len(re.findall(r"bl \.?L?\.?Ksum_bytes\b", run.stdout)), 8)
        self.assertEqual(len(re.findall(r"bl \.?L?\.?Ksum_words\b", run.stdout)), 1)

    def test_a_range_past_the_end_still_stops(self):
        run = self.vela(FAULT, "x" * 10)
        self.assertEqual((run.returncode, run.stdout), (0, "before\n10\n"), run.stderr)
        run = self.vela(FAULT, "x" * 11)
        self.assertNotEqual(run.returncode, 0)
        self.assertEqual(run.stdout, "before\n")
        self.assertRegex(run.stderr, r"index 100\b.*\b100\b")

    def test_other_loops_keep_their_meaning(self):
        run = self.vela(OTHERS)
        self.assertEqual(run.returncode, 0, run.stderr)
        xor = 0
        for i in range(200):
            xor ^= i
        self.assertEqual(run.stdout.split("\n")[:-1],
                         [f"{sum(range(200))} 199", str(sum(range(150))), str(3 * sum(range(200))), str(xor),
                          str((1 << 200) & MASK), "1401"])

    @unittest.skipUnless(sys.platform == "darwin" and platform.machine() == "arm64", "Mac kernel")
    def test_kernel_beside_unreadable_pages(self):
        sys.path.insert(0, str(ROOT / "tools/darwin"))
        import assembly
        services = (ROOT / "tools/darwin/services.s").read_text()
        kernel = services[services.index("\nLsum_bytes:\n"):]
        kernel = kernel[:kernel.index("    b .Ksum_bytes_tail\n") + len("    b .Ksum_bytes_tail\n")]
        checks = assembly.replace((ROOT / "packages/vela/bootstrap/core/checks.s").read_text(), assembly.SUM)
        start = checks.index(".Ksum_bytes:\n")
        shared = checks[start:checks.index("    ret\n", start) + 8]
        (self.dir / "sum.s").write_text(".text\n.p2align 2\n" + shared + kernel + WRAPPER)
        (self.dir / "driver.c").write_text(DRIVER)
        subprocess.run(["clang", "-arch", "arm64", "-O2", "-Wno-format", "-o", str(self.dir / "driver"),
                        str(self.dir / "driver.c"), str(self.dir / "sum.s")], check=True, env=os.environ)
        run = subprocess.run([str(self.dir / "driver")], capture_output=True, text=True)
        self.assertEqual((run.returncode, run.stdout), (0, "ok\n"), run.stderr)


if __name__ == "__main__":
    unittest.main()
