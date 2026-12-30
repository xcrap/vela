"""Cross-check hosted line lengths and force collection during result allocation."""
from pathlib import Path
import random
import subprocess
import tempfile
import unittest

import arena_test
from toolchain import EMULATE, ROOT, X86


PROGRAM = """
import scan

fn check(data: u8[]) {
    lines = scan.lineLengths(data)
    row = 0
    size = 0
    for b in data {
        if b == 10 {
            if lines[row] != size { fail("terminated line") }
            row = row + 1
            size = 0
        } else { size = size + 1 }
    }
    if size != 0 {
        if lines[row] != size { fail("unterminated line") }
        row = row + 1
    }
    if row != lines.len { fail("line count") }
    for mut item in lines { item = ~item }
}

fn main() {
    input = readBlob(arg(1))?
    data = thaw(input)
    check(data)
    at = 0
    while at < data.len {
        n = data[at] + data[at + 1] * 256
        part = heap(n)
        for i in 0..n { part[i] = data[at + 3 + i] }
        check(part)
        check(view(data, at + 3, n))
        at = at + n + 4
    }
    print(at)
}
"""


class LineLengths(unittest.TestCase):
    probe = arena_test.Arena.probe

    def test_buffers_and_unaligned_views(self):
        rng = random.Random(137)
        corpus = bytearray()
        for n in [*range(132), 4095, 4096, 4097, 65535]:
            for raw in (bytes(n), b"\n" * n, (b"\r\n\n\x00\xff" * (1 + n // 5))[:n],
                        bytes(rng.choices(b"abcde\n", k=n))):
                # Newlines just outside the view must not affect its result.
                corpus.extend(n.to_bytes(2, "little") + b"\n" + raw + b"\n")

        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            source, data, app = (folder / f for f in ("main.vel", "data", "app"))
            source.write_text(PROGRAM)
            data.write_bytes(corpus)
            subprocess.run([ROOT / "vela", "build", source, "--self-hosted", "-o", app],
                           cwd=ROOT, timeout=90, check=True)
            if X86:
                # The hosted entry must contain the two packed LF counts.
                self.assertEqual(app.read_bytes().count(bytes.fromhex("66 0f f6 cc 66 0f f6 d4")), 1)
            runner = ["qemu-aarch64", "-L", "/"] if EMULATE else []
            out = subprocess.check_output([*runner, app, data], timeout=30)
            self.assertEqual(out, f"{len(corpus)}\n".encode())

    @unittest.skipUnless(X86, "x86-64 native prefix")
    def test_view_survives_array_collection(self):
        # The tagged descriptor is the only argument. Force the allocator
        # to reclaim a dead block before the second pass over its bytes.
        self.probe(f"""
    mov x0, #132
    bl vc_bytes
    mov x1, #10
    mov x2, #128
.fill_lines:
    strb w1, [x0, x2]
    subs x2, x2, #1
    b.ne .fill_lines
    mov x1, #1
    mov x2, #129
    bl vc_view
    mov x19, x0
    mov x0, #3584
    bl vc_bytes
    mov x0, x19
    {arena_test.clear(0)}
    bl user_9600_scan_lineLengths
    ldur x1, [x0, #-8]
    cmp x1, #129
    b.ne vc_trap
    ldr x1, [x0, #1024]
    cmp x1, #1
    b.ne vc_trap
    b .done_lines
.Lmanaged_pair_scans:
user_9600_scan_lineLengths:
    b vc_trap
.done_lines:
""")


if __name__ == "__main__":
    unittest.main(verbosity=2)
