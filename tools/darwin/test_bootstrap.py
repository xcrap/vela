"""Rebuild and run the standalone compiler from a source-only Mac checkout."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]


def checkout(root):
    # Copy just the sources and seed needed for the Apple Silicon tools.
    for pattern in (
        "vela", "tools/linux/selfhost.sh",
        "tools/darwin/abi.s", "tools/darwin/host.s", "tools/darwin/bootstrap.sh",
        "tools/darwin/services.s", "tools/darwin/utf8.s", "tools/darwin/native/*.s", "packages/vela-json/src/arm64/*.s", "tools/darwin/sqlite.s",
        "packages/vela/src/hostsys_darwin.s",
        "tools/darwin/main.vel", "tools/darwin/assembly.vel",
        "packages/vela/bootstrap/reference/*.vel", "packages/vela/bootstrap/wasm/*.vel",
        "packages/vela/bootstrap/recovery/*.vel", "packages/vela/bootstrap/explain/*.vel",
        "examples/wasm/math.vel",
        "packages/vela/bootstrap/*.vel", "packages/vela/bootstrap/core/*.vel",
        "packages/vela/src/runtime/*.vel", "packages/vela/src/inspect/natives.txt",
        "packages/vela/bootstrap/core/*.s", "packages/vela/bootstrap/core/*.sh",
        "packages/vela/bootstrap/seed/darwin-arm64/vela-core.s.gz",
        "packages/vela/bootstrap/seed/darwin-arm64/runtime.s.gz",
        "packages/vela/bootstrap/seed/darwin-arm64/SHA256SUMS",
        "examples/hello.vel", "examples/islands/*.vel", "examples/closures.vel",
        "examples/blob_copy.vel", "examples/net/main.vel", "examples/net/workers.vel",
        "examples/async/pool.vel", "examples/native/main.vel",
    ):
        for source in ROOT.glob(pattern):
            dest = root / source.relative_to(ROOT)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, dest)
    tools = root / "bin"
    tools.mkdir()
    for name in ("cargo", "rustc", "python", "python3"):
        blocker = tools / name
        blocker.write_text('#!/bin/sh\necho "$0" >> "$HOME/unexpected-tool"\nexit 1\n')
        blocker.chmod(0o755)
    return dict(PATH=f"{tools}:/usr/bin:/bin:/usr/sbin:/sbin", HOME=str(root),
                VELA_DRIVER="self-hosted")


@unittest.skipUnless(platform.system() == "Darwin", "requires native Apple Silicon")
class Standalone(unittest.TestCase):
    def setUp(self):
        self.assertEqual(platform.machine(), "arm64")
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "standalone checkout"
        self.env = checkout(self.root)
        self.assertEqual(list(self.root.rglob("*.py")), [])

    def invoke(self, *args, status=0):
        proc = subprocess.run(["./vela", *args], env=self.env, cwd=self.root, capture_output=True,
                              text=True, timeout=300)
        self.assertFalse((self.root / "unexpected-tool").exists(), args)
        self.assertEqual(proc.returncode, status, (args, proc.stdout[-2000:], proc.stderr[-2000:]))
        return proc.stdout

    def test_cache_integrity(self):
        root, run = self.root, self.invoke
        seeds = root / "packages/vela/bootstrap/seed/darwin-arm64"
        # Both invocations start with an empty cache. A second request must
        # never observe a partially published compiler or miss a helper.
        with ThreadPoolExecutor(max_workers=2) as pool:
            hello = pool.submit(run, "run", "examples/hello.vel")
            check = pool.submit(run, "check", "examples/islands/main.vel", "--json")
            self.assertEqual(hello.result(), "Hello, Vela!\n")
            self.assertTrue(json.loads(check.result())["ok"])

        tools = root / ".build/darwin-arm64"
        self.assertRegex((tools / "ready").read_text(), r"^[0-9a-f]{64}\Z")
        for output in (tools / "vela-host", tools / "vela-darwin", seeds / "runtime.s.gz"):
            self.assertTrue(output.is_file(), output)
            run("build", "examples/hello.vel", "-o", output, status=1)

        # A stale source with its original timestamp must invalidate the
        # cache. If rebuilding fails, keep the last complete generation.
        bundle = root / "packages/vela/bootstrap/core/bundle.vel"
        previous = bundle.read_bytes()
        stamp = bundle.stat()
        names = ("vela-core", "vela-optimize", "vela-bundle", "vela-darwin", "ready")
        installed = {name: (tools / name).read_bytes() for name in names}
        bundle.write_bytes(previous + b"\nfn broken(")
        os.utime(bundle, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        try:
            run("run", "examples/hello.vel", status=1)
            for name in names:
                self.assertEqual((tools / name).read_bytes(), installed[name], name)
        finally:
            bundle.write_bytes(previous)
        self.assertEqual(run("run", "examples/hello.vel"), "Hello, Vela!\n")

    def check_paired_append(self):
        # Both zero and one slot left must follow the checked growth path.
        source = self.root / "paired.vel"
        source.write_text("""
fn add(mut v: stringVector, left: string, right: string) {
    push(mut v, left)
    push(mut v, right)
}
fn split(mut a: vector, mut b: vector, x: u64, y: u64) {
    push(mut a, x)
    push(mut b, y)
}
fn main() {
    v = stringVector()
    a = vector()
    b = vector()
    for prefix in 0..2 {
        clear(mut v)
        if prefix == 1 { push(mut v, "kept") }
        for i in 0..8193 {
            add(mut v, text(i), "R" + text(i))
            split(mut a, mut b, i, 0-i)
        }
        if v.len != 16386 + prefix { fail("length") }
        if prefix == 1 && v[0] != "kept" { fail("prefix") }
        for i in 0..8193 {
            if v[2*i+prefix] != text(i) || v[2*i+prefix+1] != "R" + text(i) { fail("values") }
            if a[i] != i || b[i] != 0-i { fail("distinct vectors") }
        }
        v2 = stringVector()
        if prefix == 0 { push(mut v2, "kept") }
        for i in 0..5 { add(mut v2, "a", "b") }
        if v2.len != 11-prefix || v2[v2.len-1] != "b" { fail("one spare slot") }
    }
    print("ok")
}
""")
        asm = self.root / "paired.s"
        self.invoke("asm", source, "-o", asm)
        self.assertEqual(asm.read_text().count("bl vc_push_pair"), 1)
        self.assertEqual(self.invoke("run", source), "ok\n")

    def test_from_seed(self):
        root, run, env = self.root, self.invoke, self.env
        self.assertIn("arm64", run("--version"))
        seeds = root / "packages/vela/bootstrap/seed/darwin-arm64"
        for seed in (seeds / "vela-core.s.gz", seeds / "runtime.s.gz"):
            with self.subTest(seed=seed.name):
                saved = seed.read_bytes()
                seed.write_bytes(saved + b"bad")
                try:
                    run("bootstrap-core", status=1)
                finally:
                    seed.write_bytes(saved)
        run("bootstrap-core")
        env["VELA_DRIVER"] = "reference"
        run("bootstrap")
        env["VELA_STAGE"] = "2"
        self.assertIn("Pico rises", run("run", "examples/islands/main.vel"))
        run("build", "examples/wasm/math.vel", "--target", "wasm32-unknown-unknown", "-o", "math.wasm")
        self.assertEqual((root / "math.wasm").read_bytes()[:4], b"\0asm")
        del env["VELA_STAGE"]
        env["VELA_DRIVER"] = "self-hosted"

        self.check_paired_append()

        # Generated assembly has the linker's 16 MiB limit, even though
        # the compiler and bundle loader take at most 2 MiB of source.
        optimizer = root / ".build/darwin-arm64/vela-optimize"
        large = root / "large.s"
        comment = b"//" + b" " * (16 * 1024 * 1024 - 3) + b"\n"
        large.write_bytes(comment)
        self.assertEqual(subprocess.check_output([optimizer, large], cwd=root, env=env, timeout=30),
                         comment)
        with large.open("ab") as stream:
            stream.write(b"\n")
        failed = subprocess.run([optimizer, large], cwd=root, env=env, capture_output=True, timeout=30)
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn(b"input exceeds 16 MiB", failed.stderr)

        # One block of 64 updates followed by a single scalar iteration.
        loop = root / "loop.vel"
        loop.write_text("fn main() {\n    total = 3\n    for i in 0..65 { total = total + 2 }\n"
                        "    print(total)\n}\n")
        self.assertIn("b.lo .Lscalar", run("asm", loop))
        self.assertEqual(run("run", loop), "133\n")

        entry = "examples/islands/main.vel"
        expected = "Pico rises to 2351 m\nDistinct bytes: 14\n"
        self.assertIn("OK", run("check", entry))
        self.assertTrue(json.loads(run("check", entry, "--json"))["ok"])
        self.assertIn("places.describe", run("brief", entry))
        self.assertIn("places.describe", run("brief", entry, "--module", "places"))
        selected = run("brief", "examples/islands/places.vel", "--entry", entry,
                       "--symbol", "describe")
        self.assertIn("fn describe(", selected)
        self.assertIn("used by main", selected)
        self.assertIn("places.describe", run("map", entry))
        symbols = json.loads(run("map", entry, "--json"))["symbols"]
        self.assertIn("places.describe", {item["name"] for item in symbols})
        listing = run("asm", entry)
        self.assertIn("vc_main:", listing)
        run("bootstrap-core")
        self.assertEqual(run("asm", entry), listing)
        self.assertEqual(run("run", entry), expected)
        exe = root / "my program"
        run("build", entry, "-o", exe)
        self.assertEqual(subprocess.check_output([exe], cwd=root, env=env, text=True, timeout=30), expected)

        bad = root / "bad.vel"
        bad.write_text("fn main() { b = heap(2)\nc = move b\nprint(b.len) }\n")
        error = json.loads(run("check", bad, "--json", status=1))
        self.assertFalse(error["ok"])
        self.assertEqual((error["code"], error["line"]), ("use_after_move", 3))
        previous = exe.read_bytes()
        run("build", bad, "-o", exe, status=1)
        self.assertEqual(exe.read_bytes(), previous)

        self.assertEqual(run("run", "examples/closures.vel"), "Pico updates\n42\nmissing route\n")
        data = bytes(range(256)) * 8193  # exceeds the compiler's input limit
        (root / "dados").write_bytes(data)
        (root / "cópia").write_bytes(data + b"trailing bytes")
        copy = ("run", "examples/blob_copy.vel", "--", "dados")
        self.assertEqual(run(*copy, "cópia"), f"{len(data)}\n")
        self.assertEqual((root / "cópia").read_bytes(), data)
        protected = root / "keep"
        protected.write_bytes(b"keep")
        (root / "link").symlink_to(protected)
        run(*copy, "link", status=1)
        self.assertEqual(protected.read_bytes(), b"keep")

        folder = root / "items"
        folder.mkdir()
        names = [f"items/file-{i:04d}" for i in range(400)]
        for name in reversed(names):
            (root / name).touch()
        (folder / "skip").symlink_to(protected)
        (root / "files.vel").write_text('fn main() { print(files("items")?) }\n')
        self.assertEqual(run("run", "files.vel").splitlines(), names)
        self.assertEqual(run("run", "examples/net/main.vel"), "0\n255\n65\n66\n")
        self.assertEqual(run("run", "examples/net/workers.vel"), "42\n0\n")
        self.assertEqual(run("run", "examples/async/pool.vel"), "Hello, Pico\nHello, Faial\n")

        del env["VELA_DRIVER"]
        # The default selection must be independent of rustc on PATH.
        self.assertEqual(run("run", "examples/hello.vel"), "Hello, Vela!\n")
        self.assertTrue(json.loads(run("check", "examples/native/main.vel", "--json"))["ok"])
        self.assertIn("extern fn decode", run("brief", "examples/native/main.vel"))
        sql = root / "database.vel"
        sql.write_text('import sqlite\nfn main() { print(sqlite.query(":memory:", "SELECT 1 AS n")?) }\n')
        self.assertTrue(json.loads(run("check", sql, "--json"))["ok"])
        run("build", sql, "--self-hosted", "-o", exe)
        self.assertEqual(subprocess.check_output([exe], cwd=root, env=env, text=True, timeout=30),
                         '[{"n":1}]\n')
        self.assertEqual(run("run", sql, "--sqlite"), '[{"n":1}]\n')


if __name__ == "__main__":
    unittest.main(verbosity=2)
