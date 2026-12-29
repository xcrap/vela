"""Run HTTP package modules with a detached compiler and linker pair."""
import re
import unittest

import test as core_test


PURE = core_test.ROOT / "packages/vela-http/pure"
# Closed Vela-only tests with no stdlib or operating-system imports.
PROGRAMS = """aes chacha dns ed25519 gcm gzip h3 hkdf hpack huff inflate multipart
              qpack qpacket sha256 sha512 wsauth wsframe x25519""".split()


def dependencies(entry):
    seen = set()

    def visit(path):
        if path not in seen:
            seen.add(path)
            for name in re.findall(r"^import (\w+)", path.read_text(), re.M):
                visit(PURE / (name + ".vel"))

    visit(entry)
    return sorted(seen - {entry})


class Protocols(core_test.Core):
    def test_programs(self):
        for name in PROGRAMS:
            with self.subTest(program=name):
                src = PURE / ("test_" + name + ".vel")
                exe = self.compile(self.core, src, name, *dependencies(src))
                self.invoke(exe)
                print("Passed", src.name, flush=True)


def load_tests(loader, tests, pattern):
    return unittest.TestSuite([Protocols("test_programs")])


if __name__ == "__main__":
    unittest.main(verbosity=2)
