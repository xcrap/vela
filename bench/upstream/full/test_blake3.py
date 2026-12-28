"""Check the benchmark provider against the pinned, unmodified BLAKE3 C API."""
import ctypes as c
import json
from pathlib import Path
import random
import subprocess
import tempfile
import unittest

if __package__:
    from . import blake3_build, build
else:
    import blake3_build
    import build

# Compile the same call sites against each provider's own state layout.
PROBE = """
#include "blake3.h"

void digest(const uint8_t *input, size_t n, unsigned mode, unsigned incremental,
            uint64_t seek, uint8_t *out, size_t size) {
    blake3_hasher h;
    const uint8_t key[BLAKE3_KEY_LEN] = "0123456789abcdef0123456789abcdef";
    if (mode == 1) blake3_hasher_init_keyed(&h, key);
    else if (mode == 2) blake3_hasher_init_derive_key(&h, "Vela provider test");
    else blake3_hasher_init(&h);

    if (incremental) {
        const size_t pieces[] = {1, 63, 960, 4097, 8191, 32769, 17};
        blake3_hasher_update(&h, input, 0);
        for (size_t i = 0; n; ++i) {
            size_t take = pieces[i % (sizeof(pieces) / sizeof(pieces[0]))];
            if (take > n) take = n;
            blake3_hasher_update(&h, input, take);
            input += take;
            n -= take;
        }
    } else {
        blake3_hasher_update(&h, input, n);
    }
    if (seek) blake3_hasher_finalize_seek(&h, seek, out, size);
    else blake3_hasher_finalize(&h, out, size);
}
"""


def provider(source, target):
    files = [source / f"blake3{suffix}.c" for suffix in ("", "_dispatch", "_portable", "_neon")]
    subprocess.run(["clang", *build.CPU, "-dynamiclib", "-I", source, *files,
                    "-x", "c", "-", "-o", target], input=PROBE, text=True, check=True)
    digest = c.CDLL(str(target)).digest
    digest.argtypes = [c.c_void_p, c.c_size_t, c.c_uint, c.c_uint, c.c_uint64, c.c_void_p, c.c_size_t]
    digest.restype = None
    return digest


class Provider(unittest.TestCase):
    def output(self, digest, data, mode=0, incremental=False, seek=0, size=32):
        # Unaligned source with no trailing sentinel, plus unaligned output and canaries.
        src = c.create_string_buffer(b"!" + data, len(data) + 1)
        dst = c.create_string_buffer(b"!" * (size + 19), size + 19)
        digest(c.byref(src, 1), len(data), mode, incremental, seek, c.byref(dst, 3), size)
        self.assertEqual((dst.raw[:3], dst.raw[size + 3:]), (b"!!!", b"!" * 16))
        self.assertEqual(src.raw, b"!" + data)
        return dst.raw[3:size + 3]

    def test_fallback(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            fake = folder / "c"
            fake.mkdir()
            for item in blake3_build.HEADERS + blake3_build.SOURCES:
                (fake / item).write_text("different revision")
            for version in (blake3_build.VERSION, "0.0.0"):
                pkg = dict(name="blake3", manifest_path=folder / "Cargo.toml", version=version)
                root, label = blake3_build.prepare(pkg, folder)
                self.assertEqual(root, fake)
                self.assertNotEqual(label, blake3_build.LABEL)
                self.assertFalse((folder / "blake3-provider").exists())

    def test_provider(self):
        build.setup()
        metadata = json.loads(build.read("cargo", "metadata", "--locked", "--offline",
                                         "--format-version", "1", "--manifest-path", build.MANIFEST))
        crate = next(p for p in metadata["packages"] if p["name"] == "blake3")
        stock_dir = Path(crate["manifest_path"]).parent / "c"
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            candidate_dir, label = blake3_build.prepare(crate, folder)
            if label != blake3_build.LABEL:
                self.skipTest("stock BLAKE3 selected")
            self.assertNotEqual(candidate_dir.resolve(), stock_dir.resolve())
            stock = provider(stock_dir, folder / "stock.dylib")
            candidate = provider(candidate_dir, folder / "candidate.dylib")
            for digest in (stock, candidate):
                self.assertEqual(self.output(digest, b"").hex(),
                                 "af1349b9f5f9a1a6a0404dea36dcc9499bcb25c9adc112b7cc9a93cae41f3262")
                self.assertEqual(self.output(digest, b"abc").hex(),
                                 "6437b3ac38465133ffb63b75273a8db548c558465d79db03fd359c6cd5bd9d85")
            self.compare(stock, candidate)

    def compare(self, stock, candidate):
        # Both sides of the block, chunk and multi-chunk dispatch boundaries.
        edges = [64, *[1024 * k for k in (1, 2, 3, 4, 5, 7, 8, 9, 12, 16, 24, 32, 64, 128)]]
        sizes = [0, 1, *(n + delta for n in edges for delta in (-1, 0, 1)), 1048579]
        source = random.Random(603).randbytes(max(sizes))
        for n in sizes:
            data = source[:n]
            for mode in range(3):
                with self.subTest(length=n, mode=mode):
                    expected = self.output(stock, data, mode, size=257)
                    self.assertEqual(self.output(candidate, data, mode), expected[:32])
                    self.assertEqual(self.output(candidate, data, mode, True, size=257), expected)
                    self.assertEqual(self.output(candidate, data, mode, seek=61, size=132), expected[61:193])


if __name__ == "__main__":
    unittest.main()
