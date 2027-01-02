"""Hosted process operations on Linux and Apple Silicon."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[4]


class System(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name).resolve()
        self.source = self.work / "main.vel"
        self.app = self.work / "program with spaces"

    def build(self, source):
        self.source.write_text("import system\n" + source)
        subprocess.run([ROOT / "vela", "build", self.source, "-o", self.app],
                       cwd=self.work, timeout=180, check=True)

    def test_environment_stderr_and_exit(self):
        self.build('''
fn main() {
    print(system.env("VELA_PROBE")?)
    blank = system.env("VELA_EMPTY")
    print(blank.ok)
    print(blank.value.len)
    missing = system.env("VELA_PRO")
    print(missing.ok)
    bad = system.env("A=B")
    print(bad.ok)
    print(system.stderr("failed")?)
    system.exit(23)
}
''')
        env = dict(VELA_PROBE_LONG="wrong", VELA_PROBE="São", VELA_EMPTY="")
        proc = subprocess.run([self.app], env=env, capture_output=True, timeout=10)
        self.assertEqual(proc.returncode, 23)
        self.assertEqual(proc.stdout, "São\ntrue\n0\nfalse\nfalse\n7\n".encode())
        self.assertEqual(proc.stderr, b"failed\n")

    def test_run(self):
        self.build('''
fn main() {
    if arg(1) == "child" {
        print(arg(2))
        blank = arg(3)
        print(blank.len)
        print(arg(4))
        print(system.env("VELA_PROBE")?)
        system.exit(127)
    }
    args = stringVector()
    push(mut args, "child")
    push(mut args, "one word; $HOME *")
    push(mut args, "")
    push(mut args, "São")
    print(system.run(arg(1), args)?)
    missing = system.run("./missing", args)
    print(missing.ok)
    empty = stringVector()
    print(system.run("/usr/bin/true", empty)?)
}
''')
        proc = subprocess.run([self.app, self.app], cwd=self.work, capture_output=True, timeout=10,
                              env=dict(os.environ, VELA_PROBE="inherited"))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout, "one word; $HOME *\n0\nSão\ninherited\n127\nfalse\n0\n".encode())
        self.assertEqual(proc.stderr, b"")

    def test_existing_modules_win(self):
        package = self.work / "packages/system"
        package.mkdir(parents=True)
        (package / "system.vel").write_text("fn answer() -> u64 { return 12 }\n")
        for expected in [b"12\n", b"42\n"]:
            self.build("fn main() { print(system.answer()) }\n")
            self.assertEqual(subprocess.check_output([self.app], timeout=10), expected)
            (self.work / "system.vel").write_text("fn answer() -> u64 { return 42 }\n")


if __name__ == "__main__":
    unittest.main(verbosity=2)
