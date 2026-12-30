"""Run the Pages installer offline with a temporary home and a local curl stand-in."""
import gzip
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
CURL = """#!/bin/sh
set -eu
dest=
url=
while [ "$#" -gt 0 ]; do
    case "$1" in
        -o|--output) dest=$2; shift ;;
        --proto|--proto-redir) test "$2" = '=https'; shift ;;
        -*) ;;
        *) url=$1 ;;
    esac
    shift
done
test "$url" = https://xcrap.github.io/vela/download/vela.tar.gz
test -n "$dest"
echo "$url" >> "$HOME/downloads"
cp "$PAYLOAD" "$dest"
"""


class Installer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(prefix="vela offline ")
        cls.addClassCleanup(temp.cleanup)
        cls.work = Path(temp.name)
        cls.tools = cls.work / "bin"
        cls.tools.mkdir()
        curl = cls.tools / "curl"
        curl.write_text(CURL)
        curl.chmod(0o755)
        if "VELA_INSTALL_SITE" in os.environ:
            site = Path(os.environ["VELA_INSTALL_SITE"]).resolve()
        else:
            site = cls.work / "published site"
            (site / "download").mkdir(parents=True)
            env = dict(PATH=os.environ["PATH"], HOME=str(cls.work))
            for tool, target in (("standalone.py", site / "download/vela.tar.gz"),
                                 ("prepare_install.py", site)):
                subprocess.run([sys.executable, "-B", ROOT / "tools" / tool, target],
                               env=env, check=True, timeout=120)
        cls.archive = site / "download/vela.tar.gz"
        cls.script = (site / "install.sh").read_text()
        cls.digest = hashlib.sha256(cls.archive.read_bytes()).hexdigest()
        cls.checksum = (site / "download/vela.tar.gz.sha256").read_text()

    def setUp(self):
        self.home = self.work / self._testMethodName / "new home"
        self.project = self.home.parent / "fresh project"
        self.home.mkdir(parents=True)
        self.project.mkdir()
        self.command = self.home / ".local/bin/vela"
        self.releases = self.home / ".local/share/vela"
        self.release = self.releases / self.digest
        self.env = dict(HOME=str(self.home), TMPDIR=str(self.home.parent),
                        PATH=os.pathsep.join((str(self.tools), str(self.command.parent), os.defpath)),
                        PAYLOAD=str(self.archive))

    def invoke(self, *args, script=None, success=True):
        result = subprocess.run(args, cwd=self.project, env=self.env, input=script,
                                text=True, capture_output=True, timeout=300)
        self.assertEqual(result.returncode == 0, success, (args, result.stdout, result.stderr))
        return result

    def test_publication(self):
        self.assertEqual(self.checksum, f"{self.digest}  vela.tar.gz\n")
        self.assertNotIn("__VELA_SHA256__", self.script)
        self.assertIn(self.digest, self.script)
        self.invoke("sh", "-n", script=self.script)

    def test_checksum_failure(self):
        # A valid tarball with an unexpected digest must still be rejected.
        wrong = "0" * 64
        failure = self.invoke("sh", script=self.script.replace(self.digest, wrong), success=False)
        self.assertIn("SHA-256 mismatch", failure.stderr)
        self.assertTrue((self.home / "downloads").is_file())
        self.assertFalse(self.command.exists())
        self.assertFalse((self.releases / wrong).exists())

    def test_existing_launcher(self):
        self.command.parent.mkdir(parents=True)
        original = self.project / "my launcher"
        original.write_text("unrelated launcher\n")
        for symlink in (False, True):
            with self.subTest(symlink=symlink):
                if symlink:
                    self.command.symlink_to(original)
                else:
                    self.command.write_bytes(original.read_bytes())
                self.invoke("sh", script=self.script, success=False)
                self.assertEqual(self.command.is_symlink(), symlink)
                self.assertEqual(self.command.read_text(), "unrelated launcher\n")
                self.command.unlink()

    def test_existing_directory(self):
        self.command.mkdir(parents=True)
        self.invoke("sh", script=self.script, success=False)
        self.assertEqual(list(self.command.iterdir()), [])

    @unittest.skipUnless((platform.system(), platform.machine()) in
                         {("Darwin", "arm64"), ("Linux", "x86_64")}, "requires standalone SQLite")
    def test_installed_sqlite(self):
        self.invoke("sh", script=self.script)
        source = self.project / "ledger.vel"
        source.write_text("""import sqlite
fn main() {
    db = arg(1)
    key = arg(2)
    sqlite.exec(db, "create table entries(k text unique, n integer)")?
    rows = sqlite.batch(db, "begin; insert into entries values(?,?); " +
        "insert into entries values(?,?); commit; select k,n from entries order by n",
        key, "1", "second", "2")?
    print(rows)
    bad = sqlite.batch(db, "begin; insert into entries values(?,3); insert into entries values(?,4); commit",
        "rollback", key)
    if bad.ok { fail("expected constraint failure") }
    for i in 0..10 {
        total = sqlite.scan(db, "select sum(n) as total from entries")?
        same = sqlite.query(db, "select sum(n) as total from entries")?
        if total != same { fail("scan disagrees with query") }
    }
    print(sqlite.query(db, "select k,n from entries order by n")?)
}
""")
        key = "Pico ' ; \"🌊\"\\\n"
        expected = [{"k": key, "n": 1}, {"k": "second", "n": 2}]
        self.invoke("vela", "build", source.name, "-o", "ledger")
        lines = self.invoke("./ledger", "entries with spaces.db", key).stdout.splitlines()
        self.assertEqual([json.loads(line) for line in lines], [expected, expected])
        if sys.platform == "darwin":
            self.assertIn("--sqlite", self.invoke("vela", "--help").stdout)
            self.assertTrue((self.release / "tools/darwin/sqlite.s").is_file())
            self.invoke("vela", "asm", source.name, "--sqlite", "-o", "ledger.s")
            self.assertIn("vx_sql", (self.project / "ledger.s").read_text())

    def test_install_and_update(self):
        profile = self.home / ".profile"
        profile.write_text("# existing profile\n")
        self.invoke("sh", script=self.script)
        self.assertTrue(os.access(self.command, os.X_OK))
        self.assertTrue((self.release / "examples/properties/test_property.vel").is_file())
        self.assertEqual(len((self.release / "REVISION").read_text().splitlines()), 4)
        self.invoke("sh", script=self.script)
        self.assertEqual(len((self.home / "downloads").read_text().splitlines()), 1)
        self.assertIn("vela ", self.invoke("vela", "--version").stdout)
        source = self.project / "hello.vel"
        source.write_text('fn main() { print("Hello, Vela!") }\n')
        check = self.invoke("vela", "check", source.name, "--json")
        self.assertTrue(json.loads(check.stdout)["ok"])
        self.assertEqual(self.invoke("vela", "run", source.name).stdout, "Hello, Vela!\n")
        self.invoke("vela", "build", source.name, "-o", "hello")
        self.assertEqual(self.invoke("./hello").stdout, "Hello, Vela!\n")
        self.assertIn("vela app FILE", self.invoke("vela", "--help").stdout)
        self.assertIn("--resource", self.invoke("vela", "app", "--help").stdout)
        if sys.platform == "darwin":
            self.invoke("vela", "app", source.name, "--name", "Hello", "--id", "org.example.hello",
                        "-o", "Hello.app")
            self.assertEqual(self.invoke("./Hello.app/Contents/MacOS/Hello").stdout, "Hello, Vela!\n")

        # A second valid archive with the same contents simulates an update.
        other = self.project / "update.tar.gz"
        other.write_bytes(gzip.compress(gzip.decompress(self.archive.read_bytes()), compresslevel=1, mtime=0))
        digest = hashlib.sha256(other.read_bytes()).hexdigest()
        self.assertNotEqual(digest, self.digest)
        update = self.script.replace(self.digest, digest)
        previous = self.command.read_bytes()
        failure = self.invoke("sh", script=update, success=False)
        self.assertIn("SHA-256 mismatch", failure.stderr)
        self.assertEqual(self.command.read_bytes(), previous)
        self.assertIn("vela ", self.invoke("vela", "--version").stdout)
        self.env["PAYLOAD"] = str(other)
        self.invoke("sh", script=update)
        self.assertIn(digest, self.command.read_text())
        self.assertTrue((self.releases / digest / "vela").is_file())
        self.assertTrue((self.release / "vela").is_file())
        self.assertIn("vela ", self.invoke("vela", "--version").stdout)
        self.assertEqual(profile.read_text(), "# existing profile\n")


if __name__ == "__main__":
    unittest.main()
