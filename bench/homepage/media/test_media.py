#!/usr/bin/env python3
"""Focused checks for the media drivers, validation and report rejection."""
import argparse
import copy
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
import zlib

import run


class Rejections(unittest.TestCase):
    def test_stream_range(self):
        # A stub codec verifies that the adapter lends the original storage
        # and forwards the exact output capacity, even for an empty end view.
        with tempfile.TemporaryDirectory(dir=WORK) as directory:
            main = Path(directory) / "check.c"
            main.write_text("""
#include <stdint.h>
#include <stdlib.h>

uint64_t vx_ext_transformPart(const uint8_t *, uint64_t, uint64_t, uint64_t,
                              uint8_t *, uint64_t);
static uint8_t src[5], dst[7];
static uint64_t start, stop;

uint64_t vx_ext_transform(const uint8_t *p, uint64_t n, uint8_t *out, uint64_t room) {
    if (start > stop || stop > sizeof src) exit(3);
    if (p != src + start || n != stop - start || out != dst || room != sizeof dst) exit(4);
    return 17;
}

int main(int argc, char **argv) {
    if (argc != 3) return 1;
    start = strtoull(argv[1], NULL, 10);
    stop = strtoull(argv[2], NULL, 10);
    return vx_ext_transformPart(src, sizeof src, start, stop, dst, sizeof dst) != 17;
}
""")
            exe = Path(directory) / "check"
            subprocess.run(["cc", "-O3", main, WORK / "driver/span.c",
                            "-I", WORK / "headers/usr/include",
                            WORK / "headers/usr/lib/x86_64-linux-gnu/libdeflate.a",
                            "-o", exe], check=True)
            for start, stop, status in ((0, 5, 0), (1, 4, 0), (5, 5, 0), (4, 3, 2),
                                        (0, 6, 2), (6, 6, 2), (1, 2**64 - 1, 2)):
                proc = subprocess.run([exe, str(start), str(stop)])
                self.assertEqual(proc.returncode, status, (start, stop))

    def test_codec_pages(self):
        # Exercise the workspace through the actual library with both
        # outcomes of the hint, independent of the host's huge-page policy.
        with tempfile.TemporaryDirectory(dir=WORK) as directory:
            main = Path(directory) / "pages.c"
            main.write_text("""
#include <stdint.h>
#include <stdlib.h>
#include <sys/mman.h>
#include <libdeflate.h>

void vx_ext_preferCodecPages(void);
static int requests;
static int denied;
static const size_t page = 2 * 1024 * 1024;

int __wrap_madvise(void *address, size_t length, int advice) {
    if ((uintptr_t)address % page || length != page || advice != MADV_HUGEPAGE) exit(2);
    ++requests;
    return denied ? -1 : 0;
}

int main(void) {
    vx_ext_preferCodecPages();
    for (denied = 0; denied <= 1; ++denied) {
        struct libdeflate_compressor *encoder = libdeflate_alloc_compressor(6);
        if (!encoder || requests != denied + 1) return 1;
        unsigned char raw[2048] = {0}, out[4096];
        if (!libdeflate_zlib_compress(encoder, raw, sizeof raw, out, sizeof out)) return 3;
        libdeflate_free_compressor(encoder);
    }
    return 0;
}
""")
            exe = Path(directory) / "pages"
            subprocess.run(["cc", "-O3", "-ffunction-sections", main, WORK / "driver/span.c",
                            "-I", WORK / "headers/usr/include",
                            WORK / "headers/usr/lib/x86_64-linux-gnu/libdeflate.a",
                            "-Wl,--wrap=madvise,--gc-sections", "-o", exe], check=True)
            subprocess.run([exe], check=True)

    def test_bad_stream(self):
        with tempfile.TemporaryDirectory() as directory:
            raw = Path(directory) / "raw"
            stream = Path(directory) / "stream"
            raw.write_bytes(b"abc")
            compressed = zlib.compress(b"abc")
            stream.write_bytes(compressed)
            self.assertEqual(run.check_stream(stream, raw)["size"], len(compressed))
            for invalid in (compressed[:-1], compressed + b"junk", zlib.compress(b"abd")):
                stream.write_bytes(invalid)
                with self.assertRaises(ValueError):
                    run.check_stream(stream, raw)

    def test_stream_buffers(self):
        # Vary lengths in both directions. An empty member must not hash
        # any bytes left in the output by a previous stream.
        with tempfile.TemporaryDirectory(dir=WORK) as directory:
            dest = Path(directory)
            members = [b"", b"\x00\xff", bytes(range(256)) * 17, b"abc", b""]
            paths = [dest / f"raw{i}" for i in range(len(members))]
            for path, data in zip(paths, members):
                path.write_bytes(data)
            raw = b"".join(members)
            digest = 14695981039346656037
            for byte in raw:
                digest = (digest ^ byte) * 1099511628211 & 0xffffffffffffffff
            for level, passes in [("1", "1"), ("6", "2"), ("9", "1")]:
                encoded = run.run(WORK, ["bin/vcodec", level, passes, dest, *paths])
                parts = [run.check_stream(dest / f"in{i}.zz", path) for i, path in enumerate(paths)]
                self.assertEqual(list(map(int, encoded.stdout.split())),
                                 [len(raw), sum(part["size"] for part in parts)])
                cmd = ["bin/vcodec", "0", "3", dest, *paths]
                decoded = run.run(WORK, cmd)
                self.assertEqual(list(map(int, decoded.stdout.split())), [len(raw), len(raw), digest])

            paths[1].write_bytes(b"\x00")
            p = subprocess.run(cmd, cwd=WORK, capture_output=True, timeout=30)
            self.assertEqual(p.returncode, 1)
            self.assertIn(b"bad decoded length", p.stderr)

    def test_page_boundaries(self):
        # The second and third files begin at non-page offsets in the
        # shared input. Include a short final page and a large empty run.
        with tempfile.TemporaryDirectory(dir=WORK) as directory:
            dest = Path(directory)
            paths = [dest / f"part{i}" for i in range(4)]
            for path, n in zip(paths, (4095, 4097, 2**21 + 7, 0)):
                path.write_bytes(bytes(range(256)) * (n // 256) + bytes(range(n % 256)))
            run.run(WORK, ["bin/vcodec", "1", "1", dest, *paths])
            for i, path in enumerate(paths):
                run.check_stream(dest / f"in{i}.zz", path)
            oversized = dest / "oversized"
            with oversized.open("wb") as f:
                f.truncate(67108865)
            for bad in (dest, oversized, dest / "absent"):
                proc = subprocess.run(["bin/vcodec", "1", "1", "-", bad], cwd=WORK,
                                      capture_output=True, timeout=30)
                self.assertEqual(proc.returncode, 2, bad)

    def test_inflate_input_window(self):
        # The originals are read completely, even when only their sizes survive.
        # Force short reads and an interruption. Detect early EOF and growth.
        with tempfile.TemporaryDirectory(dir=WORK) as directory:
            main = Path(directory) / "read.c"
            main.write_text("""
#include <stdint.h>
#include <errno.h>
#include <unistd.h>
#include <stdlib.h>

uint64_t vx_ext_consumeFile(const char *, uint8_t *, uint64_t);
static size_t done;
static int mode, calls;
static uint8_t data[2 * 1024 * 1024 + 19];

ssize_t __wrap_read(int fd, void *to, size_t count) {
    (void)fd;
    if (done < sizeof data && (to != data || !count || count > 512 * 1024 ||
                               count > sizeof data - done)) exit(3);
    if (++calls == 1) { errno = EINTR; return -1; }
    if (done == sizeof data) {
        if (count != 1) exit(4);
        return mode == 2 ? 1 : 0;
    }
    if (mode == 1 && done) return 0;
    if (count > 301397) count = 301397;
    done += count;
    return (ssize_t) count;
}

int main(int argc, char **argv) {
    if (argc != 3) return 1;
    mode = atoi(argv[1]);
    size_t n = vx_ext_consumeFile(argv[2], data, sizeof data);
    return n != sizeof data || done != n;
}
""")
            exe = Path(directory) / "read"
            subprocess.run(["cc", "-O3", main, WORK / "driver/files.c", "-Wl,--wrap=read",
                            "-o", exe], check=True)
            file = Path(directory) / "raw"
            with file.open("wb") as f:
                f.truncate(2 * 1024 * 1024 + 19)
            for mode, expected in (("0", 0), ("1", 2), ("2", 2)):
                proc = subprocess.run([exe, mode, file], timeout=10)
                self.assertEqual(proc.returncode, expected, mode)

    def test_preload_before_dump(self):
        # The first dump replaces a later input. It must already be in memory.
        with tempfile.TemporaryDirectory(dir=WORK) as directory:
            dest = Path(directory)
            first, last = dest / "first", dest / "in0.zz"
            first.write_bytes(b"first")
            last.write_bytes(b"last")
            run.run(WORK, ["bin/vcodec", "6", "1", dest, first, last])
            run.check_stream(last, first)
            self.assertEqual(zlib.decompress((dest / "in1.zz").read_bytes()), b"last")

    def test_wrong_report(self):
        # Fabricated nanoseconds here only exercise the offline replay validator.
        row = "canada"
        expected = run.GOLD[row]
        answers = {lane: expected for lane in run.LANES}
        samples = []
        for i in range(run.rounds(row)):
            order = run.order(i)
            results = {lane: dict(answer=expected, elapsed_ns=i + 1, cpu_ns=i + 1) for lane in order}
            samples.append(dict(order=order, results=results))
        correct = dict(iterations=1, answers=answers, samples=samples, median_ns=run.medians(samples))
        run.validate_case(row, correct, True)
        for key, bad in [("cpu_ns", 0), ("elapsed_ns", -3), ("answer", [1, "0", "0"])]:
            case = copy.deepcopy(correct)
            case["samples"][0]["results"]["vela"][key] = bad
            with self.assertRaises(ValueError):
                run.validate_case(row, case, True)
        for key, bad in [("order", list(reversed(run.LANES))), ("results", {})]:
            case = copy.deepcopy(correct)
            case["samples"][0][key] = bad
            with self.assertRaises(ValueError):
                run.validate_case(row, case, True)
        correct["median_ns"]["blood"] += 1
        with self.assertRaises(ValueError):
            run.validate_case(row, correct, True)

    def test_bad_inputs(self):
        with tempfile.TemporaryDirectory(dir=WORK) as directory:
            path = Path(directory) / "bad"
            path.write_bytes(b"1.2.3\n")
            for lane in ("vela", "rust"):
                for row in ("canada", "webp", "jpeg"):
                    cmd = run.command(row, lane)
                    cmd[-1] = str(path)
                    p = subprocess.run(cmd, cwd=WORK, capture_output=True, timeout=30)
                    self.assertGreater(p.returncode, 0, (lane, row, p.stdout, p.stderr))

    def test_each_decimal(self):
        for case, filename in run.FLOATS.items():
            p = run.run(WORK, [*run.command(case, "vela"), "--bits"])
            lines = p.stdout.splitlines()
            self.assertEqual(len(lines), run.GOLD[case][0] + 3)
            with (WORK / filename).open("rb") as f:
                values = (raw for raw in f if raw.strip())
                for i, (raw, actual) in enumerate(zip(values, lines[:-3], strict=True), 1):
                    bits, = struct.unpack("<Q", struct.pack("<d", float(raw)))
                    self.assertEqual(bits, int(actual), (filename, i, raw))
            summary = " ".join(lines[-3:])
            self.assertEqual(run.GOLD[case], run.normalize(case, "vela", summary, p.stderr))

    def test_decimal_ranges(self):
        with tempfile.TemporaryDirectory(dir=WORK) as directory:
            path = Path(directory) / "values"
            cmd = ["bin/vfloats", str(path)]
            # Empty, CRLF and final unterminated lines share the same source.
            path.write_bytes(b"\r\n-0.0\r\n\n-2.7E+12\n0.1\n9007199254740993")
            p = run.run(WORK, cmd)
            self.assertEqual(run.decimal_reference(path), run.normalize("canada", "vela", p.stdout, p.stderr))
            for invalid in (b"-", b".", b"2e+", b"1e999", b"1\xff", b"0\x00",
                            b"12.34567890123456789e", b"1.234567890123456789e-",
                            b"1.234567890123456789e++1", b"1.234567890123456789e+1\x00"):
                path.write_bytes(b"0.125\n" + invalid + b"\n3.14")
                p = subprocess.run(cmd, cwd=WORK, capture_output=True, timeout=30)
                self.assertGreater(p.returncode, 0, (invalid, p.stdout, p.stderr))

    def test_checked_digit_blocks(self):
        with tempfile.TemporaryDirectory(dir=WORK) as directory:
            path = Path(directory) / "blocks"
            cmd = ["bin/vfloats", str(path), "--bits"]
            values = [b".5", b"4.", b"0.0000000000000000000000000001", b"-1.2_3e+0_2",
                      b"1234567890123456789.0", b"9.9999999999999999999e-000000000010"]
            # The point and the integral part can end on either
            # side of the eight-byte prefix or the 19-digit limit.
            for length in range(1, 22):
                whole = b"8" * length
                values.extend((whole, whole + b".", whole + b".25", whole + b".25e-8"))
            # Exercise each suffix lane for an exponent marker and sign.
            for digits in range(1, 9):
                for sign in (b"", b"+", b"-"):
                    values.append(b"1.012345678901234567891e" + sign + b"2".zfill(digits))
            # Exercise each lane of the packed one- to three-digit field.
            prefix = b"1.012345678901234567891E"
            for sign in (b"", b"+", b"-"):
                for exponent in (b"7", b"42", b"123", b"000"):
                    values.append(prefix + sign + exponent)
            for zeros in (1, 7, 18, 34, 60):
                prefix = b"0." + b"0" * zeros
                values.extend((prefix + b"1234567890123456789", prefix + b"1e+14",
                               prefix + b"9876543210987654321000000000000001E-15"))
            for width in range(1, 105):
                digits = (b"1234567890" * 11)[:width]
                values.extend((b"1." + digits, b"-98." + digits + b"E-12"))
            path.write_bytes(b"\r\n".join(values))
            lines = run.run(WORK, cmd).stdout.splitlines()
            self.assertEqual(len(lines), len(values) + 3)
            for raw, actual in zip(values, lines[:-3], strict=True):
                bits, = struct.unpack("<Q", struct.pack("<d", float(raw)))
                self.assertEqual(bits, int(actual), raw)

            for field in (b"/", b":8", b"12:", b"0\x009", b"12\xff", b"8 1"):
                path.write_bytes(b"1.012345678901234567891E-" + field)
                p = subprocess.run(cmd, cwd=WORK, capture_output=True, timeout=30)
                self.assertGreater(p.returncode, 0, (field, p.stdout, p.stderr))

            # Even digits too distant to affect rounding must be checked.
            token = b"8." + b"2" * 68 + b"e+04"
            for at in (0, 1, 2, 7, 8, 19, 20, 35, 36, 51, 52, 67, 68, 69, 70, 71, 72, 73):
                for c in (b"\0", b"\xff", b"x"):
                    path.write_bytes(b"1.0\n" + token[:at] + c + token[at+1:] + b"\n3.0")
                    p = subprocess.run(cmd, cwd=WORK, capture_output=True, timeout=30)
                    self.assertGreater(p.returncode, 0, (at, c, p.stdout, p.stderr))

    def test_float_edges(self):
        with tempfile.TemporaryDirectory(dir=WORK) as directory:
            path = Path(directory) / "values"
            path.write_bytes(b"-0.0\n0.1\n9007199254740993.0\n-2.2250738585072014e-308\n5e-324\n")
            expected = run.decimal_reference(path)
            for lane in run.LANES:
                cmd = run.command("canada", lane)
                cmd[-1] = str(path)
                p = run.run(WORK, cmd)
                self.assertEqual(expected, run.normalize("canada", lane, p.stdout, p.stderr), lane)


WORK = run.BUILD
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=WORK)
    WORK = parser.parse_args().work.resolve()
    unittest.main(argv=[__file__])
