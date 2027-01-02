"""Public driver checks for numeric tables, record vectors and file updates."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from toolchain import ROOT


class AppPorts(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name).resolve()
        self.main = self.directory / "main.vel"

    def invoke(self, source, *args, command="run", status=0):
        self.main.write_text(source)
        cmd = [ROOT / "vela", command, self.main, "--self-hosted"]
        if command in ("map", "check"):
            cmd.append("--json")
        if args:
            cmd.extend(["--", *args])
        proc = subprocess.run(cmd, text=True, capture_output=True, timeout=90)
        self.assertEqual(proc.returncode, status, proc.stdout + proc.stderr)
        return proc.stdout if not status or command == "check" else proc.stderr

    def reject(self, source):
        data = json.loads(self.invoke(source, command="check", status=1))
        self.assertFalse(data["ok"])
        self.assertTrue(data["message"])
        return data

    def test_file_changes(self):
        folder = self.directory / "docs"
        path = folder / "test"
        output = self.invoke("""import fs
fn main() {
    path = arg(1)
    data = [97, 98, 99, 100]
    print(fs.makeFolder(path)?)
    print(fs.createPrivate(path + "/first", data)?)
    print(fs.rename(path + "/first", path + "/test")?)
    print(fs.writeAt(path + "/test", 1, view(data, 2, 2))?)
    print(fs.writeAt(path + "/test", 0, view(data, 0, 0))?)
    duplicate = fs.createPrivate(path + "/test", data)
    large = fs.writeAt(path + "/test", 0x7fffffffffffffff, data)
    print(duplicate.ok)
    print(large.ok)
    meta = fs.info(path + "/test")?
    print(meta.kind == fs.Kind.File)
    print(meta.size)
    print(meta.modified)
    print(meta.nanoseconds)
}
""", folder)
        self.assertEqual(output.splitlines()[:9], ["0", "4", "0", "2", "0", "false", "false", "true", "4"])
        self.assertEqual(path.read_bytes(), b"acdd")
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(folder.stat().st_mode & 0o777, 0o700)
        self.assertEqual(tuple(map(int, output.splitlines()[9:])), divmod(path.stat().st_mtime_ns, 10**9))

    def test_remove_stays_in_folder(self):
        folder = self.directory / "docs"
        folder.mkdir()
        (folder / "empty").mkdir()
        other = self.directory / "other"
        other.mkdir()
        target = other / "keep"
        target.write_bytes(b"safe")
        (folder / "link").symlink_to(target)
        (folder / "alias").symlink_to(other)
        output = self.invoke("""import fs
fn remove(fd: u64) -> Result<u64> {
    a = fs.removeAt(fd, "..")
    b = fs.removeAt(fd, "alias/keep")
    c = fs.removeAt(fd, "/other/keep")
    d = fs.removeAt(fd, "")
    e = fs.removeAt(fd, "empty")
    f = fs.removeFolderAt(fd, "alias")
    print(a.ok || b.ok || c.ok || d.ok || e.ok || f.ok)
    meta = fs.infoAt(fd, "link")?
    print(meta.kind == fs.Kind.Other)
    print(fs.removeAt(fd, "link")?)
    return fs.removeFolderAt(fd, "empty")
}
fn main() {
    path = arg(1)
    data = [33]
    update = fs.writeAt(path + "/link", 0, data)
    follow = fs.folder(path + "/alias", remove)
    print(update.ok || follow.ok)
    print(fs.folder(path, remove)?)
}
""", folder)
        self.assertEqual(output, "false\nfalse\ntrue\n0\n0\n")
        self.assertEqual(target.read_bytes(), b"safe")
        self.assertEqual(list(folder.iterdir()), [folder / "alias"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
