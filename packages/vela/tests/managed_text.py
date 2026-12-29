"""Compare managed ARM64 byte-to-text conversion with Python's strict UTF-8 decoder."""
from pathlib import Path
import struct
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase

SOURCE = Path(__file__).resolve().parents[1] / "src/freestanding/text.s"

# Keep a real HTTP function reachable. An unused import, asm, or --native
# would put this program on the C runtime instead. Check both Result words.
PROGRAM = """
import http
import scan
fn main() {
    input = readBlob(arg(1))?
    at = 0
    while at < input.len {
        size = input[at] + input[at + 1] * 256
        valid = input[at + 2] == 1
        at = at + 3
        r = http.bytesText(view(input, at, size))
        owner = snapshot(input, at, size)?
        shared = scan.asText(owner)
        owner = snapshot(input, 0, 0)?
        if shared.value != r.value || shared.error != r.error { fail("wrong shared text") }
        s = r.value
        if r.ok != valid { fail("wrong verdict at byte " + text(at)) }
        if valid {
            if s.len != size || r.error != "" { fail("wrong text length") }
            for i in 0..size {
                if s[i] != input[at + i] { fail("changed UTF-8 bytes") }
            }
        } else if s != "" || r.error != "expected NUL-free UTF-8 text" {
            fail("wrong conversion error")
        }
        at = at + size
    }
    print(at)
}
"""

# Give the same validator a span ending precisely at a protected page.
# Even for length zero the pointer may not be dereferenced.
GUARD = r"""
#include <stdint.h>
#include <stdio.h>
#include <sys/mman.h>
#include <unistd.h>
typedef struct { const char *value, *error; } result;
extern result convert(const unsigned char *, size_t) __asm__("_vx_blob_to_text");
int main(void) {
    size_t page = sysconf(_SC_PAGESIZE);
    unsigned char *p = mmap(NULL, 2 * page, PROT_READ | PROT_WRITE,
                            MAP_PRIVATE | MAP_ANON, -1, 0);
    if (p == MAP_FAILED || mprotect(p + page, page, PROT_NONE)) return 1;
    unsigned char header[3];
    while (fread(header, 1, 3, stdin) == 3) {
        size_t n = header[0] + 256 * header[1];
        if (n > page || fread(p + page - n, 1, n, stdin) != n) return 2;
        result r = convert(p + page - n, n);
        if ((!*r.error) != header[2]) return 3;
    }
    return ferror(stdin);
}
"""


def cases():
    for length in range(257):
        yield b"x" * length
    for byte in range(256):
        yield bytes([byte])
        yield b"a" * 31 + bytes([byte]) + b"b" * 64
    # Valid limits, overlongs, surrogates, above U+10FFFF, stray
    # continuations, missing continuations and NUL in every vector lane.
    valid = [chr(n).encode() for n in (1, 127, 128, 2047, 2048, 0xd7ff, 0xe000, 0xffff, 0x10000, 0x10ffff)]
    bad = [bytes.fromhex(s) for s in ("00", "80", "c080", "c1bf", "e09fbf", "eda080", "edbfbf",
                                      "f08fbfbf", "f4908080", "f5808080", "e08041", "f0900080", "ff")]
    for pos in (*range(13, 18), *range(48, 81), 95, 127, 255):
        head = b"a" * pos
        for seq in valid + bad:
            yield head + seq + b"z" * 64
            yield head + seq
        for seq in valid:
            for stop in range(1, len(seq)):
                yield head + seq[:stop]
    yield "Açores ⚓ 🌊".encode() * 200
    yield b"x" * 4096
    yield b"x" * 4095 + b"\xf0"


def frame(data):
    try:
        valid = "\0" not in data.decode("utf-8")
    except UnicodeDecodeError:
        valid = False
    return struct.pack("<HB", len(data), valid) + data


class ManagedText(NativeCase):
    def test_conversion(self):
        data = b"".join(frame(raw) for raw in cases())
        path = self.base / "bytes"
        path.write_bytes(data)
        exe = self.build(PROGRAM)
        symbols = {row.split()[-1].lstrip("_") for row in self.run_cmd("nm", exe).stdout.splitlines() if row.strip()}
        self.assertIn("vx_blob_to_text", symbols)
        self.assertIn("vx_blob_share_text", symbols)
        self.assertIn("vx_new", symbols)  # managed allocation entry
        self.assertNotIn("vx_utf8", symbols)  # no C validator
        self.assertEqual(self.run_cmd(exe, path).stdout, f"{len(data)}\n")

        # Keep the actual tables and validation instructions. Put constants
        # nearby for ADR on both hosts and stub just the successful copy.
        text = SOURCE.read_text()
        constants = text.split(".macro address_of", 1)[0].replace('.section .rodata.managed,"a",@progbits', '.text')
        body = text.split("entry _vx_blob_to_text\n", 1)[1].split("entry _vx_text_less", 1)[0]
        asm = self.base / "guard.s"
        asm.write_text(constants + r"""
.macro address_of reg, sym
    adr \reg, \sym
.endm
.p2align 2
_vx_freeze:
    ret
_vx_blob_from_text:
    brk #0  // A borrowed range must always take the copying path.
.globl _vx_blob_to_text
_vx_blob_to_text:
""" + body)
        src = self.base / "guard.c"
        src.write_text(GUARD)
        guard = self.base / "guard"
        self.run_cmd("cc", src, asm, "-o", guard)
        subprocess.run([guard], input=data, timeout=10, check=True)


if __name__ == "__main__":
    unittest.main()
