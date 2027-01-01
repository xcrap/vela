"""Compare complete outputs, short writes and rejected frames with system Zstd."""
import ctypes as c
import json
from pathlib import Path
import random
import shutil
import subprocess
import tempfile
import unittest

if __package__:
    from . import build, zstd_build
else:
    import build
    import zstd_build

SYSTEM = Path("/usr" if build.LINUX_X86 else "/opt/homebrew/opt/zstd")
PTR, SIZE = c.c_void_p, c.c_size_t


def lib(path):
    z = c.CDLL(str(path))
    z.ZSTD_decompress.argtypes = [PTR, SIZE, PTR, SIZE]
    z.ZSTD_decompress.restype = SIZE
    z.ZSTD_isError.argtypes = [SIZE]
    z.ZSTD_isError.restype = c.c_uint
    z.ZSTD_createDCtx.argtypes = []
    z.ZSTD_createDCtx.restype = PTR
    z.ZSTD_freeDCtx.argtypes = [PTR]
    z.ZSTD_freeDCtx.restype = SIZE
    z.ZSTD_decompress_usingDict.argtypes = [PTR, PTR, SIZE, PTR, SIZE, PTR, SIZE]
    z.ZSTD_decompress_usingDict.restype = SIZE
    return z


class Provider(unittest.TestCase):
    def test_fallback(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            pkg = dict(name="zstd-sys", version=zstd_build.VERSION, manifest_path=folder / "Cargo.toml")
            for packages in ([], [pkg]):
                inc, link, label = zstd_build.prepare(dict(packages=packages), folder, SYSTEM, build.CPU)
                self.assertEqual((inc, link[-1], label),
                                 (SYSTEM / "include", "-lzstd", SYSTEM.resolve().name))
            self.assertFalse(list(folder.iterdir()))

    def test_frames(self):
        build.setup()
        metadata = json.loads(build.read("cargo", "metadata", "--locked", "--offline",
                                         "--format-version", "1", "--manifest-path", build.MANIFEST))
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            _, objects, label = zstd_build.prepare(metadata, folder, SYSTEM, build.CPU)
            if label != (zstd_build.X86_LABEL if build.LINUX_X86 else zstd_build.LABEL):
                self.skipTest("system Zstd selected")
            dylib = folder / "test.dylib"
            linker = ["cc", "-shared", "-Wl,-z,defs"] if build.LINUX_X86 else ["clang", "-dynamiclib"]
            subprocess.run([*linker, *objects, "-o", dylib], check=True)
            self.candidate = lib(dylib)
            self.reference = lib("libzstd.so.1" if build.LINUX_X86 else SYSTEM / "lib/libzstd.dylib")
            self.reference.ZSTD_compressBound.argtypes = [SIZE]
            self.reference.ZSTD_compressBound.restype = SIZE
            self.reference.ZSTD_compress.argtypes = [PTR, SIZE, PTR, SIZE, c.c_int]
            self.reference.ZSTD_compress.restype = SIZE
            self.frames()
            self.dictionary_frames()
            self.fold_tails(folder, metadata)

    def standalone_unpack(self, folder, library):
        # The standalone bridge passes a Vela byte view as one argument.
        # Enter through a checked Vela caller instead of fabricating its ABI.
        for module in ("binary.vel", "common.vel", "timer.vel"):
            shutil.copyfile(build.HERE / "vela" / module, folder / module)
        main = folder / "main.vel"
        main.write_text("""import binary
import scan

fn main() {
    frame = readBlob(arg(1))?
    limit = scan.integer(arg(2), 0)
    print(binary.unpack(view(frame, 0, frame.len), frame.len, u64(limit.value)))
}
""")
        inputs = build.standalone_object(main, folder / "main.o")
        exe = folder / "unpack"
        subprocess.run(["c++", *inputs, library, *build.LINK, "-o", exe], check=True)
        path = folder / "frame.zst"

        def unpack(frame, cap):
            path.write_bytes(frame)
            return int(subprocess.check_output([exe, path, str(cap)]))

        return unpack

    def fold_tails(self, folder, metadata):
        # Exercise the actual Vela unpack loop and adapter with input sizes
        # on both sides of each 8-byte and 16-byte boundary.
        native = build.HERE / "native"
        crate = next(p for p in metadata["packages"] if p["name"] == "blake3")
        b3 = Path(crate["manifest_path"]).parent / "c"
        asm = folder / "binary.s"
        library = folder / "unpack.dylib"
        objects = []
        if not build.standalone():
            subprocess.run([build.ROOT / "vela", "asm", build.HERE / "vela/binary.vel",
                            "-o", asm], check=True, env=build.reference_env())
            objects.append(asm)
        sources = [native / "timer.c", *build.blake3_sources(b3)]
        if build.LINUX_X86 and not build.standalone():
            runtime = folder / "runtime.o"
            subprocess.run(["cc", *build.CPU, *build.RUNTIME_FLAGS, "-DVX_NO_MAIN", "-fPIC", "-c",
                            build.ROOT / "packages/vela/src/core.c", "-o", runtime], check=True)
            objects.append(runtime)
        if build.LINUX_X86:
            cc, linker, extra = "cc", ["c++", "-shared", "-Wl,-z,defs", "-fPIC"], ["-lcrypto"]
        else:
            cc, linker, extra = "clang", ["clang++", "-dynamiclib"], []
        for source in sources:
            obj = folder / (source.stem + ".o")
            subprocess.run([cc, *build.CPU, "-fPIC", "-c", source, "-o", obj], check=True)
            objects.append(obj)
        if build.LINUX_X86:
            # Capture the exact advised range and emulate a host refusing the hint.
            wrap = folder / "pages.cpp"
            wrap.write_text("""
#include <sys/mman.h>
#include <stddef.h>
extern "C" {
    void *advised = nullptr;
    size_t extent = 0;
    int __wrap_madvise(void *address, size_t size, int advice) {
        if (advice == MADV_HUGEPAGE) { advised = address; extent = size; }
        return -1;
    }
}
""")
            extra = [*extra, wrap, "-Wl,--wrap=madvise"]
        subprocess.run([*linker, *build.CPU, "-std=c++20", "-I", b3,
                        "-I", folder / "zstd-provider", native / "binary.cpp",
                        *objects, folder / "test.dylib", *extra, "-o", library], check=True)
        adapter = c.CDLL(str(library))
        if build.LINUX_X86:
            self.check_pages(adapter)
        if build.standalone():
            unpack = self.standalone_unpack(folder, library)
        else:
            fn = getattr(adapter, "vx_user.unpack" if build.LINUX_X86 else "unpack")
            fn.argtypes = [PTR, SIZE, SIZE, SIZE]
            fn.restype = c.c_uint64

            def unpack(frame, cap):
                return fn(frame, len(frame), len(frame), cap)
        rng = random.Random(463)
        mask = (1 << 64) - 1
        for size in [*range(66), 127, 128, 129, 4097, 131079]:
            raw = rng.randbytes(size)
            frame = self.frame(raw, 1)
            h = ((0xcbf29ce484222325 ^ size) * 0x100000001b3) & mask if size else 0
            end = size - size % 8
            for i in range(0, end, 8):
                h = ((h ^ int.from_bytes(raw[i:i + 8], "little")) * 0x100000001b3) & mask
            for byte in raw[end:]:
                h = ((h ^ byte) * 0x100000001b3) & mask
            for cap in (size, size + 27):
                self.assertEqual(unpack(frame, cap), h, (size, cap))

    def check_pages(self, adapter):
        import mmap
        page = mmap.PAGESIZE
        decode = adapter.vx_ext_decompress
        decode.argtypes = [PTR, SIZE, SIZE, PTR, SIZE]
        decode.restype = SIZE
        advised = PTR.in_dll(adapter, "advised")
        extent = SIZE.in_dll(adapter, "extent")
        for size in (4097, (2 << 20) - 1, (2 << 20) + 7, (4 << 20) + 11):
            raw = b"q" * size
            frame = self.frame(raw, 3)
            room = size + page * 2
            buf = c.create_string_buffer(b"!" * (room + 6), room + 6)
            start = c.addressof(buf) + 3
            advised.value, extent.value = None, 0
            self.assertEqual(decode(frame, len(frame), len(frame), start, room), size)
            # Zstd may use spare output capacity as temporary literal storage.
            self.assertEqual(buf.raw[3:3+size], raw)
            self.assertEqual(buf.raw[:3] + buf.raw[-3:], b"!!!!!!")
            if size < 2 << 20:
                self.assertIsNone(advised.value)
            else:
                first = start + (-start % page)
                self.assertEqual(advised.value, first)
                self.assertEqual(extent.value, (start + size) // page * page - first)

    def frame(self, data, level):
        dst = c.create_string_buffer(self.reference.ZSTD_compressBound(len(data)))
        n = self.reference.ZSTD_compress(dst, len(dst), data, len(data), level)
        self.assertFalse(self.reference.ZSTD_isError(n))
        return dst.raw[:n]

    def decode(self, library, frame, cap, dictionary=None):
        src = c.create_string_buffer(b"!" + frame, len(frame) + 1)
        dst = c.create_string_buffer(b"!" * (cap + 19), cap + 19)
        args = (c.byref(dst, 3), cap, c.byref(src, 1), len(frame))
        if dictionary is None:
            n = library.ZSTD_decompress(*args)
        else:
            ctx = library.ZSTD_createDCtx()
            self.assertTrue(ctx)
            try:
                n = library.ZSTD_decompress_usingDict(ctx, *args, c.byref(dictionary, 5), len(dictionary) - 5)
            finally:
                library.ZSTD_freeDCtx(ctx)
        self.assertEqual((dst.raw[:3], dst.raw[cap + 3:]), (b"!!!", b"!" * 16))
        if library.ZSTD_isError(n):
            return None
        self.assertLessEqual(n, cap)
        return dst.raw[3:n + 3]

    def compare(self, frame, cap, expected):
        for library in (self.reference, self.candidate):
            self.assertEqual(self.decode(library, frame, cap), expected)

    def dictionary_frames(self):
        z = self.reference
        z.ZSTD_createCCtx.argtypes = []
        z.ZSTD_createCCtx.restype = PTR
        z.ZSTD_freeCCtx.argtypes = [PTR]
        z.ZSTD_freeCCtx.restype = SIZE
        z.ZSTD_compress_usingDict.argtypes = [PTR, PTR, SIZE, PTR, SIZE, PTR, SIZE, c.c_int]
        z.ZSTD_compress_usingDict.restype = SIZE
        rng = random.Random(5291)
        history = rng.randbytes(8192)
        dictionary = c.create_string_buffer(b"!" * 5 + history, len(history) + 5)
        ctx = z.ZSTD_createCCtx()
        self.assertTrue(ctx)
        try:
            for width in (0, 1, 15, 16, 17, 31, 32, 33):
                # Repetition across the dictionary/prefix boundary plus short literal runs.
                raw = history[-241:] * 8 + rng.randbytes(width) + history[100:3000]
                dst = c.create_string_buffer(z.ZSTD_compressBound(len(raw)))
                n = z.ZSTD_compress_usingDict(ctx, dst, len(dst), raw, len(raw),
                                              c.byref(dictionary, 5), len(history), 5)
                self.assertFalse(z.ZSTD_isError(n))
                frame = dst.raw[:n]
                for name, library in (("system", self.reference), ("candidate", self.candidate)):
                    with self.subTest(literal_width=width, library=name):
                        # Require a genuine dictionary reference in the generated frame.
                        self.assertIsNone(self.decode(library, frame, len(raw)))
                        self.assertEqual(self.decode(library, frame, len(raw), dictionary), raw)
                        self.assertIsNone(self.decode(library, frame, len(raw) - 1, dictionary))
                self.assertEqual(dictionary.raw, b"!" * 5 + history)
        finally:
            z.ZSTD_freeCCtx(ctx)

    def in_place(self, frame, raw):
        # Put the compressed frame at the very end of the destination using
        # the reference decoder's minimum margin. Require actual overlap.
        margin = self.reference.ZSTD_decompressionMargin
        margin.argtypes = [PTR, SIZE]
        margin.restype = SIZE
        extra = margin(frame, len(frame))
        self.assertFalse(self.reference.ZSTD_isError(extra))
        cap = len(raw) + extra
        start = cap - len(frame)
        self.assertTrue(0 <= start < len(raw))
        for name, library in (("system", self.reference), ("candidate", self.candidate)):
            with self.subTest(in_place=name):
                buf = c.create_string_buffer(b"!" * (cap + 19), cap + 19)
                src = c.byref(buf, 3 + start)
                c.memmove(src, frame, len(frame))
                n = library.ZSTD_decompress(c.byref(buf, 3), cap, src, len(frame))
                self.assertEqual(n, len(raw))
                self.assertEqual(buf.raw[3:n + 3], raw)
                self.assertEqual((buf.raw[:3], buf.raw[cap + 3:]), (b"!!!", b"!" * 16))

    def frames(self):
        rng = random.Random(2089)
        for size in (0, 1, 15, 16, 31, 32, 33, 63, 64, 65, 4095, 131071, 131072, 131073, 400019):
            for period in (1, 15, 16, 31, 32, 33, 65, 1024, size + 1):
                seed = rng.randbytes(min(size, period))
                data = (seed * (size // period + 1))[:size]
                frame = self.frame(data, 3)
                with self.subTest(size=size, period=period):
                    self.compare(frame, size, data)
                    self.compare(frame, size + 97, data)
                    if size:
                        self.compare(frame, size - 1, None)
                    self.compare(frame[:-1], size, None)
        chunks = [rng.randbytes(rng.randrange(1, 80)) for _ in range(512)]
        raw = b"".join(rng.choices(chunks, k=12000))
        for level in (-3, 1, 5, 12):
            frame = self.frame(raw, level)
            self.compare(frame, len(raw), raw)
            self.compare(frame * 2, len(raw) * 2, raw * 2)
        # Mix short, fully coded lengths with lengths requiring extra bits.
        # Flip bits inside the payload and compare both acceptance and bytes.
        lengths = (0, 1, 4, 7, 15, 16, 17, 31, 32, 33, 64, 65, 257, 513)
        pool = [rng.randbytes(1024) for _ in range(24)]
        raw = b"".join(rng.randbytes(rng.choice(lengths)) + rng.choice(pool)[:rng.choice(lengths)]
                       for _ in range(3200))
        encoded = self.frame(raw, 4)
        self.compare(encoded, len(raw), raw)
        self.in_place(encoded, raw)
        for i in range(120):
            damaged = bytearray(encoded)
            at = rng.randrange(8, len(damaged))
            damaged[at] ^= 1 << (i % 8)
            data = bytes(damaged)
            with self.subTest(offset=at, bit=i % 8):
                self.assertEqual(self.decode(self.candidate, data, len(raw)),
                                 self.decode(self.reference, data, len(raw)))
        frame = (build.HERE / "fixtures/zstd_frame.bin").read_bytes()
        plain = self.decode(self.reference, frame, 1 << 22)
        self.assertEqual(len(plain), 1 << 22)
        self.compare(frame, len(plain), plain)
        # Zstd accepts an empty concatenation. A partial frame must fail.
        self.compare(b"", len(plain), b"")
        for cut in (1, 3, 100, len(frame) - 1):
            self.compare(frame[:cut], len(plain), None)
        for index in (0, len(frame) - 1):
            bad = bytearray(frame)
            bad[index] ^= 1
            self.compare(bytes(bad), len(plain), None)


if __name__ == "__main__":
    unittest.main()
