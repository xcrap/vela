"""Only reuse successful results after resolving all reachable sources."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import tempfile
import unittest

from toolchain import BIN, ROOT


class Incremental(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="vela source tests ")
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.leaf = self.work / "leaf.vel"
        self.leaf.write_text("fn value() -> u64 { return 1 }\n")
        (self.work / "mid.vel").write_text(
            "import leaf\nfn read() -> u64 { return leaf.value() }\n")
        self.test = self.work / "test_first_test.vel"
        self.test.write_text("import mid\nfn main() { print(mid.read()) }\n")
        self.other = self.work / "other_test.vel"
        self.other.write_text('fn main() { print("other") }\n')

    def invoke(self, *args, ok=True, incremental="trace"):
        env = dict(os.environ, VELA_DRIVER="self-hosted", VELA_INCREMENTAL=incremental)
        p = subprocess.run([ROOT / "vela", *args], cwd=self.work, env=env,
                           capture_output=True, text=True, timeout=120)
        self.assertEqual(p.returncode == 0, ok, (p.stdout, p.stderr))
        return p

    def test_check_json(self):
        args = ("check", self.test, "--json")
        first = self.invoke(*args)
        self.assertIn("cache miss", first.stderr)
        self.assertTrue(json.loads(first.stdout)["ok"])
        self.other.write_text("unreachable error")
        seen = self.invoke(*args)
        self.assertEqual(seen.stdout, first.stdout)
        self.assertIn("cache hit", seen.stderr)
        stamp = self.leaf.stat()
        self.leaf.write_text("fn value() -> u64 { return true }\n")
        os.utime(self.leaf, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        for _ in range(2):
            failed = self.invoke(*args, ok=False)
            self.assertFalse(json.loads(failed.stdout)["ok"])
            self.assertNotIn("cache hit", failed.stderr)
        self.leaf.unlink()
        self.invoke(*args, ok=False)

    def test_body_edits(self):
        for options in ((), ("--json",)):
            with self.subTest(options=options):
                args = ("check", self.test, *options)
                self.leaf.write_text("fn value() -> u64 { return 1 }\n")
                first = self.invoke(*args)
                self.assertRegex(first.stderr, r"bodies checked [1-9][0-9]* reused 0")
                self.assertNotIn("cache ", first.stdout)
                self.leaf.write_text("fn value() -> u64 { return 12345 }\n")
                changed = self.invoke(*args)
                self.assertEqual(changed.stdout, first.stdout)
                self.assertRegex(changed.stderr, r"bodies checked 1 reused [1-9]")
                self.assertIn("cache hit", self.invoke(*args).stderr)
                self.leaf.write_text("fn value() -> u64 { return false }\n")
                for _ in range(2):
                    self.invoke(*args, ok=False)
                # Reverting the failed edit restores the last successful hit.
                self.leaf.write_text("fn value() -> u64 { return 12345 }\n")
                self.assertIn("cache hit", self.invoke(*args).stderr)
                # A signature edit must recheck the caller, even when its
                # own body and the other declarations have not changed.
                self.leaf.write_text("fn value() -> bool { return false }\n")
                self.invoke(*args, ok=False)

    def test_check_diagnostics_match_cold(self):
        # The closing braces in the comment and string are not boundaries.
        # Both a closure and an unused function require full checks on edits.
        source = """const base = 41
struct Box { n: u64 }
fn use(f: scoped fn(u64) -> u64) -> u64 { return f(1) }
fn unused() -> u64 {
    print("} São {") // }
    return base
}
fn outer() -> u64 {
    n = Box(base)
    delta = n.n
    return use(fn[delta](i) { return delta + i })
}
fn main() { print(outer()) }
"""
        args = ("check", self.test, "--json")
        self.test.write_text(source)
        first = self.invoke(*args)
        for old, new in (("41", "40"), ("delta + i", "delta - i"),
                         ("return base", "return 43")):
            source = source.replace(old, new)
            self.test.write_text(source)
            changed = self.invoke(*args)
            self.assertEqual(changed.stdout, first.stdout)
            self.assertEqual(changed.stdout, self.invoke(*args, incremental="0").stdout)
            if old == "41":
                self.assertIn("reused 0", changed.stderr)
            else:
                self.assertRegex(changed.stderr, r"bodies checked 1 reused [1-9]")
        for old, new in (("delta - i", "delta - x"), ("return 43", "return true"),
                         ("n: u64", "n: bool"), ("40", "false"),
                         ("delta - i", "delta +"), ("return 43", 'print("oops)')):
            with self.subTest(edit=new):
                self.test.write_text(source.replace(old, new))
                cold = self.invoke(*args, ok=False, incremental="0")
                cached = self.invoke(*args, ok=False)
                self.assertFalse(json.loads(cold.stdout)["ok"])
                self.assertEqual(cached.stdout, cold.stdout)

    def test_renamed_reference(self):
        source = """fn left() -> u64 { return 7 }
fn next() -> u64 { return 8 }
fn route() -> u64 { return left() }
fn main() { print(route()) }
"""
        args = ("test", "--changed", self.test)
        self.test.write_text(source)
        self.assertIn("7\npassed", self.invoke(*args).stdout)
        source = source.replace("return left", "return next")
        self.test.write_text(source)
        self.assertIn("8\npassed", self.invoke(*args).stdout)
        self.test.write_text(source.replace("return 7", "return 6"))
        self.assertIn("unchanged", self.invoke(*args).stdout)
        self.test.write_text(source.replace("return 8", "return 5"))
        self.assertIn("5\npassed", self.invoke(*args).stdout)

    def test_unrelated_field_name(self):
        # A field whose name is also an unrelated function is not a call.
        source = """struct Box { amount: u64 }
fn amount() -> u64 { return 9 }
fn limit() -> u64 { return 1 }
fn main() {
    b = Box(5)
    for i in 0..limit() { print(b.amount) }
}
"""
        args = ("test", "--changed", self.test)
        self.test.write_text(source)
        self.assertIn("5\npassed", self.invoke(*args).stdout)
        source = source.replace("return 9", "return 6")
        self.test.write_text(source)
        self.assertIn("unchanged", self.invoke(*args).stdout)
        self.test.write_text(source.replace("return 1", "return 2"))
        self.assertIn("5\n5\npassed", self.invoke(*args).stdout)

    def cache_path(self, command, json_mode):
        parts = (command, json_mode, self.work.resolve(), self.test.resolve())
        slot = hashlib.sha256(b"".join(os.fsencode(v) + b"\0" for v in parts)).hexdigest()
        tools = ROOT / ".build/darwin-arm64" if platform.system() == "Darwin" else BIN
        return tools / "incremental" / slot

    def test_parallel_writers_and_partial_entry(self):
        # Exercise larger flattened input and manifests spanning multiple
        # I/O buffers. The marker must never be copied into either cache.
        marker = "incremental_private_fixture"
        self.test.write_text("import builder\nimport mid\nfn main() {\n"
                             "    out = byteVector()\n"
                             f'    builder.append(mut out, "{marker}")\n'
                             "    builder.appendU64(mut out, mid.read())\n"
                             "    print(builder.finish(out)?)\n}\n")
        source = "fn value() -> u64 { return sample95() }\n" + "".join(
            f"fn sample{i}() -> u64 {{ return {1000+i} }}\n" for i in range(96))
        self.leaf.write_text(source)
        args = ("check", self.test, "--json")
        cold = self.invoke(*args, incremental="0")
        self.assertGreater(json.loads(cold.stdout)["functions"], 96)
        self.assertEqual(self.invoke(*args).stdout, cold.stdout)
        path = self.cache_path("check", "yes")
        original = path.read_bytes()
        self.assertNotIn(marker.encode(), original)
        self.assertNotIn(b"sample95", original)
        with ThreadPoolExecutor(max_workers=4) as pool:
            jobs = [pool.submit(self.invoke, *args, incremental=mode)
                    for mode in ("refresh", "refresh", "trace", "trace")]
            for job in jobs:
                result = job.result()
                self.assertEqual(result.stdout, cold.stdout)
                self.assertNotIn("cache miss", result.stderr)
        self.assertEqual(path.read_bytes(), original)
        for partial in (b"", original[:23], original[:-1]):
            path.write_bytes(partial)
            rebuilt = self.invoke(*args)
            self.assertIn("cache miss", rebuilt.stderr)
            self.assertIn("reused 0", rebuilt.stderr)
            self.assertEqual(rebuilt.stdout, cold.stdout)
            self.assertEqual(path.read_bytes(), original)

        tests = ("test", "--changed", self.test)
        self.assertIn(marker + "1095", self.invoke(*tests).stdout)
        test_path = self.cache_path("test-source", "no")
        self.assertNotIn(marker.encode(), test_path.read_bytes())
        stamp = self.leaf.stat()
        for value in ("1096", "true"):
            self.leaf.write_text(source.replace("1095", value))
            os.utime(self.leaf, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            self.assertEqual(self.leaf.stat().st_size, stamp.st_size)
            valid = value != "true"
            cached = self.invoke(*args, ok=valid)
            self.assertEqual(cached.stdout, self.invoke(*args, ok=valid, incremental="0").stdout)
            result = self.invoke(*tests, ok=valid)
            self.assertNotIn("unchanged", result.stdout)
            if valid:
                self.assertRegex(cached.stderr, r"bodies checked 1 reused [1-9]")
                self.assertIn(marker + value, result.stdout)

    def test_redirected_import(self):
        # Swap two equally long module names while preserving the original
        # modification time. The old module must stop affecting both caches.
        mid = self.work / "mid.vel"
        other = self.work / "twig.vel"
        other.write_text("fn value() -> u64 { return 7 }\n")
        args = ("check", self.test, "--json")
        tests = ("test", "--changed", self.test)
        self.invoke(*args)
        self.assertIn("1\npassed", self.invoke(*tests).stdout)
        stamp = mid.stat()
        mid.write_text(mid.read_text().replace("leaf", "twig"))
        os.utime(mid, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        self.leaf.write_text("broken old import")
        changed = self.invoke(*args)
        self.assertIn("cache miss", changed.stderr)
        self.assertEqual(changed.stdout, self.invoke(*args, incremental="0").stdout)
        self.assertIn("7\npassed", self.invoke(*tests).stdout)
        self.leaf.unlink()
        self.assertIn("cache hit", self.invoke(*args).stderr)
        self.assertIn("unchanged", self.invoke(*tests).stdout)
        other.unlink()
        self.invoke(*args, ok=False)
        self.invoke(*tests, ok=False)

    def test_forced_failure_clears_previous_success(self):
        self.test.write_text('fn main() { print(readFile("input.txt")?) }\n')
        external = self.work / "input.txt"
        external.write_text("available")
        args = ("test", "--changed", self.test)
        self.assertIn("available", self.invoke(*args).stdout)
        self.assertIn("unchanged", self.invoke(*args).stdout)
        external.unlink()
        self.invoke("test", "--all", self.test, ok=False)
        self.invoke(*args, ok=False)
        external.write_text("restored")
        self.assertIn("restored", self.invoke(*args).stdout)

    def test_check_integrity_and_modes(self):
        args = ("check", self.test, "--json")
        first = self.invoke(*args)
        path = self.cache_path("check", "yes")
        lines = path.read_text().splitlines()
        self.assertRegex(lines[0], r"^[0-9a-f]{64}$")
        self.assertRegex(lines[1], r"^[0-9a-f]{64} [0-9]+$")
        self.assertGreater(len(lines), 3)
        for line in lines[2:]:
            self.assertRegex(line, r"^cache [0-9a-f]{64}$")
        # A damaged manifest cannot authorize any reuse, even if most
        # of its body digests are intact and the interface still matches.
        path.write_text("\n".join(lines[:-1] + [lines[-2]]) + "\n")
        self.leaf.write_text("fn value() -> u64 { return 2 }\n")
        rebuilt = self.invoke(*args)
        self.assertRegex(rebuilt.stderr, r"bodies checked [1-9][0-9]* reused 0")
        original = path.read_bytes()
        self.leaf.write_text("fn value() -> u64 { return 3 }\n")
        self.assertEqual(self.invoke(*args, incremental="0").stdout, first.stdout)
        self.assertEqual(path.read_bytes(), original)
        refreshed = self.invoke(*args, incremental="refresh")
        self.assertNotIn("bodies checked", refreshed.stderr)
        self.assertNotEqual(path.read_bytes(), original)
        self.assertIn("cache hit", self.invoke(*args).stderr)

    def test_changed_selection(self):
        cmd = ("test", "--changed", ".")
        first = self.invoke(*cmd)
        self.assertEqual(first.stdout.count("passed  "), 2)
        self.assertEqual(self.invoke(*cmd).stdout.count("unchanged  "), 2)
        self.leaf.write_text("fn value() -> u64 { return 2 }\n")
        update = self.invoke(*cmd)
        self.assertIn("2\npassed  ./test_first_test.vel", update.stdout)
        self.assertIn("unchanged  ./other_test.vel", update.stdout)
        self.assertEqual(self.invoke("test", "--all", ".").stdout.count("passed  "), 2)
        self.test.write_text('fn main() { fail("retry") }')
        for _ in range(2):
            self.assertIn("retry", self.invoke("test", "--changed", self.test, ok=False).stderr)
        self.assertIn("passed  ", self.invoke("test", "--changed", self.other, incremental="0").stdout)

    def test_shared_module_selection(self):
        self.other.write_text("import leaf\nfn main() { print(leaf.second()) }\n")
        source = ("fn value() -> u64 { return 1 }\n"
                  "fn second() -> u64 { return 2 }\n"
                  "fn unused() -> u64 { return 3 }\n")
        self.leaf.write_text(source)
        cmd = ("test", "--changed", ".")
        self.assertEqual(self.invoke(*cmd).stdout.count("passed  "), 2)
        source = source.replace("return 1", "return 1234")
        self.leaf.write_text(source)
        changed = self.invoke(*cmd)
        self.assertIn("1234\npassed  ./test_first_test.vel", changed.stdout)
        self.assertIn("unchanged  ./other_test.vel", changed.stdout)
        self.assertIn("test inputs unchanged  ./other_test.vel", changed.stderr)
        self.assertEqual(self.invoke(*cmd).stderr.count("cache hit"), 2)
        source = source.replace("return 2", "return 47")
        self.leaf.write_text(source)
        changed = self.invoke(*cmd)
        self.assertIn("47\npassed  ./other_test.vel", changed.stdout)
        self.assertIn("unchanged  ./test_first_test.vel", changed.stdout)
        self.leaf.write_text(source.replace("return 3", "return 222"))
        self.assertEqual(self.invoke(*cmd).stdout.count("unchanged  "), 2)
        self.leaf.write_text(source.replace("return 3", "return true"))
        for _ in range(2):
            failed = self.invoke(*cmd, ok=False)
            self.assertNotIn("unchanged  ", failed.stdout)

    def test_callback_dependency(self):
        self.test.write_text("import leaf\n"
                             "fn apply(f: fn(u64) -> u64, n: u64) -> u64 { return f(n) }\n"
                             "fn main() { print(apply(leaf.plus, 10)) }\n")
        source = "fn plus(n: u64) -> u64 { return n + 4 }\nfn unused() -> u64 { return 2 }\n"
        self.leaf.write_text(source)
        cmd = ("test", "--changed", self.test)
        self.assertIn("14\npassed  ", self.invoke(*cmd).stdout)
        self.leaf.write_text(source.replace("+ 4", "+ 7"))
        self.assertIn("17\npassed  ", self.invoke(*cmd).stdout)
        self.leaf.write_text(source.replace("+ 4", "+ 7").replace("return 2", "return 22"))
        self.assertIn("unchanged  ", self.invoke(*cmd).stdout)
        self.assertIn("passed  ", self.invoke("test", "--all", self.test).stdout)
        path = self.cache_path("test-source", "no")
        lines = path.read_text().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertRegex(lines[1], r"^[0-9a-f]{64} [0-9a-f]{64}$")
        path.write_text("0" * 64 + "\n" + lines[1] + "\n")
        self.assertIn("17\npassed  ", self.invoke(*cmd).stdout)

    def test_no_tests_or_bad_path(self):
        (self.work / "empty").mkdir()
        for bad in ("empty", "no.vel", "bogus"):
            self.invoke("test", "--changed", bad, ok=False)


if __name__ == "__main__":
    unittest.main()
