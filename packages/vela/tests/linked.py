"""Opt-in local native linking and checked byte-count results."""
from pathlib import Path
import json
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA


class Link(NativeCase):
    def test_checked_count_package(self):
        package = self.base / "packages" / "wire"
        package.mkdir(parents=True)
        (package / "wire.vel").write_text("extern fn read(mut buf: u8[], n: u64) -> Result<u64>\n")
        (package / "wire.c").write_text("""
#include "vela.h"
vx_count vx_ext_read(uint8_t *buf, uint64_t len, uint64_t n) {
    if (len < n) return (vx_count){0, vx_error("short buffer").error};
    for (uint64_t i = 0; i < n; ++i) buf[i] = 255 - i;
    return (vx_count){n, vx_ok("", 0).error};
}
""")
        (package / "native.link").write_text("# A local native package\ninput wire.c\nlibrary m\n")
        (self.base / "main.vel").write_text("""
import wire
fn read(n: u64) -> Result<u64> {
    buf = bytes(4)
    count = wire.read(mut buf, n)?
    return success(count + buf[0])
}
fn main() {
    for i in 0..128 {
        bad = read(5)
        if bad.error != "short buffer" { fail("unexpected error") }
    }
    print(read(4)?)
    print(arg(1))
}
""")
        args = ["main.vel", "--native", "packages/wire/native.link"]
        info = json.loads(self.run_cmd(VELA, "map", "main.vel", "--json").stdout)
        self.assertIn("wire.read", [s["name"] for s in info["symbols"]])
        self.assertIn("extern_link", self.run_cmd(VELA, "run", "main.vel", status=1).stderr)
        self.run_cmd(VELA, "build", *args, "-o", "demo")
        self.assertEqual(self.run_cmd("./demo", "build").stdout, "259\nbuild\n")
        self.assertEqual(self.run_cmd(VELA, "run", *args, "--", "run").stdout, "259\nrun\n")
        for target in ["wire.c", "native.link"]:
            self.run_cmd(VELA, "build", *args, "-o", package / target, status=1)

    def test_reject_implicit_link_and_package_escape(self):
        path = self.base / "x.link"
        (self.base / "main.vel").write_text("fn main() {}")
        for text in ["", "shell touch bad", "library ../bogus", "input main.vel", "include main.vel"]:
            path.write_text(text)
            self.run_cmd(VELA, "run", "main.vel", "--native", path, status=1)
        self.run_cmd(VELA, "check", "main.vel", "--native", path, status=1)
        self.assertFalse((self.base / "bad").exists())
        (self.base / "packages").mkdir()
        (self.base / "elsewhere").mkdir()
        (self.base / "elsewhere/test.vel").write_text("fn hello() {}")
        (self.base / "packages/test").symlink_to(self.base / "elsewhere", target_is_directory=True)
        (self.base / "main.vel").write_text("import test\nfn main() { test.hello() }")
        out = self.run_cmd(VELA, "check", "main.vel", "--json", status=1)
        self.assertEqual(json.loads(out.stdout)["code"], "module_path")


from adapter_watch import AdapterWatch

if __name__ == "__main__":
    unittest.main(verbosity=2)
