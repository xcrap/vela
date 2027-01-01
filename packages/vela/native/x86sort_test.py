"""Check managed sort dispatch, prefix collisions and partition boundaries."""
from pathlib import Path
import platform
import random
import shutil
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
from native_case import NativeCase, VELA

LINK = ROOT / ".build/x86_64/vela-core-link"
RUNTIME = ROOT / "packages/vela/bootstrap/core/runtime.sh"
SOURCE = r"""
import scan

fn main() {
    input = readFile(arg(1))?
    names = stringVector()
    start = 0
    for i in 0..input.len {
        if input[i] == 10 {
            part = slice(input, start, i)?
            push(mut names, part)
            start = i + 1
        }
    }
    items = stringVector(names)
    sort(mut items)
    push(mut items, "after")
    print(joinText(items, "\n"))
    print(joinText(names, "\n"))
    raw = readBlob(arg(2))?
    data = thaw(raw)
    n = data.len / 16
    words = array(n)
    for i in 0..n { words[i] = scan.little64(data, 8*i) }
    sort(mut words)
    for i in 0..n {
        if words[i] != scan.little64(data, 8*(n+i)) { fail("word " + text(i)) }
    }
}
"""


def cases():
    rng = random.Random(1837)
    for n in (1, 31, 32, 33, 63, 64, 97, 127, 128, 129, 255, 256, 511, 512, 513, 2047, 4095, 4096, 4097, 5119, 5120, 5121):
        # The first varying bit can be anywhere, including byte seven.
        labels = [f"{i*0x9e3779b1 & 0xffffffff:08x}" for i in range(n)]
        yield labels, [rng.getrandbits(64) for _ in range(n)]
    # Limit and limit+1 for one group, including an inversion at slot 0.
    for size in (24, 25):
        words = [(bucket << 52) + i for bucket in range(10) for i in reversed(range(size))]
        yield [f"雪島{i:02x}" for i in reversed(range(10*size))], words
    # Short word partitions, sparse and crowded, and a fallback before scattering.
    for size in (24, 25):
        words = [(bucket << 56) + i for bucket in (0, 1, 255) for i in reversed(range(size))]
        yield ["short"], words
    yield ["short"], [42] * 100
    yield ["short"], list(range(97, 0, -1))
    varied = [f"{i*0x9e3779b1 & 0xffffffff:08x}" for i in range(300)]
    # The last pair collides only after many earlier groups have moved.
    for tail in (["zzzzzzzzé", "zzzzzzzz"], ["abcdefgh", "abcdefgh"], ["x"], [""]):
        yield varied + tail, list(range(300, -1, -1))
    yield ["identical" + str(i) for i in reversed(range(300))], [42] * 300
    yield [""] + varied, [0, (1 << 64) - 1] * 128


@unittest.skipUnless(platform.machine() == "x86_64", "requires the x86-64 linker")
class ManagedSort(NativeCase):
    def test_native_and_fallback(self):
        src = self.base / "probe.vel"
        src.write_text(SOURCE)
        asm = self.run_cmd(VELA, "asm", src, "--self-hosted").stdout
        kernel = self.base / "kernel.s"
        kernel.write_text(self.run_cmd("sh", RUNTIME).stdout)
        versions = {
            "native": asm,
            "unmarked": asm.replace(".Lmanaged_pair_scans", ".Lother_scans"),
            "renamed": asm.replace("user_9600_net_sortStrings", "user_9600_app_sortStrings")
                          .replace("user_9600_scan_sortWords", "user_9600_app_sortWords"),
        }
        labels, data = self.base / "labels", self.base / "data"
        for name, listing in versions.items():
            source, exe = self.base / "probe.s", self.base / name
            source.write_text(listing)
            self.run_cmd(LINK, source, "-o", exe, "--kernel", kernel)
            exe.chmod(0o700)
            image = exe.read_bytes()
            for code in ("48 c1 ea 38 66 ff 04 57", "4c 39 d1 49 0f 42 ca 49 0f 47 d2", "4d 8b 5c c9 f8 49 8b 3b 48 0f cf"):
                self.assertEqual(bytes.fromhex(code) in image, name == "native")
            programs = [exe]
            if name == "native" and shutil.which("cc") and shutil.which("as"):
                # The C bridge keeps its own host stack and shares only
                # the 64 KiB bank layout with the standalone entry point.
                obj, app = self.base / "bridge.o", self.base / "bridged"
                self.run_cmd(sys.executable, ROOT / "tools/linux/bridge.py", exe, obj, "--main")
                self.run_cmd("cc", obj, ROOT / "tools/linux/adapters.s", "-Wl,--gc-sections",
                             "-Xlinker", "-T", "-Xlinker", str(obj)+".ld", "-o", app)
                programs.append(app)
            for names, values in cases():
                with self.subTest(version=name, count=len(names), tail=names[-1]):
                    labels.write_text("".join(item + "\n" for item in names))
                    data.write_bytes(struct.pack(f"<{2*len(values)}Q", *values, *sorted(values)))
                    for program in programs:
                        out = self.run_cmd(program, labels, data).stdout
                        self.assertEqual(out, "\n".join([*sorted(names), "after", *names, ""]))

    def test_reserved_names(self):
        src = self.base / "fake.vel"
        for key in ("scan_sortWords", "net_sortStrings"):
            src.write_text(f"fn {key}() {{}}\nfn main() {{}}\n")
            self.run_cmd(VELA, "asm", src, "--self-hosted", status=1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
