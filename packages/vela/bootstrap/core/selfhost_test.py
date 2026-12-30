"""Start without a cached build, reference driver, C/Rust sources or SDK."""
from pathlib import Path
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from toolchain import EMULATE, MACHINE, ROOT, SEED, TARGET, X86

PACKAGE = ROOT / "packages/vela-http"
sys.path.insert(0, str(ROOT / "packages/vela/tests"))
from hosted_http import audit
sys.path.insert(0, str(PACKAGE / "tests"))
from arm64 import executables
from static_api import loopback


class Standalone(unittest.TestCase):
    def checkout(self, root):
        for name in ("vela", "tools/linux/selfhost.sh", "docs/primer.md",
                     "packages/vela/src/inspect/natives.txt"):
            dest = root / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / name, dest)
        for directory in ("vela/bootstrap", "vela/native", "vela/src", "vela-json/src",
                          "vela-http/src", "vela-http/pure", "vela-http/examples"):
            source = ROOT / "packages" / directory
            for file in source.rglob("*"):
                if not file.is_file():
                    continue
                if file.suffix not in (".s", ".vel", ".sh") and file.parent.name != SEED:
                    continue
                dest = root / file.relative_to(ROOT)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(file, dest)
        for file in (ROOT / "examples").rglob("*.vel"):
            dest = root / file.relative_to(ROOT)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(file, dest)
        tools = root / "tools"
        # This is the complete allowlist. Deliberately omit the reference
        # driver, system assembler/linker, language runtimes and SDKs.
        for tool in ("sh", "cat", "chmod", "cmp", "cp", "dirname", "flock", "grep",
                     "head", "ln", "mkdir", "mktemp", "mv", "rm", "sha256sum",
                     "tail", "touch", "uname"):
            (tools / tool).symlink_to(Path(shutil.which(tool)).resolve())
        if EMULATE:
            (tools / "qemu-aarch64").symlink_to(Path(shutil.which("qemu-aarch64")).resolve())
        return dict(PATH=str(tools), HOME=str(root), QEMU_LD_PREFIX="/",
                    VELA_REFERENCE_ARM64="1" if EMULATE else "0",
                    LD_LIBRARY_PATH=os.environ.get("LD_LIBRARY_PATH", ""))

    def test_linux_selection(self):
        # Exercise only dispatch. No native compiler or SQLite SDK is needed.
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work) / "with spaces"
            folder.mkdir()
            core = folder / "packages/vela/bootstrap/core"
            core.mkdir(parents=True)
            (core / "hosted.sh").write_text(
                'if [ "${VELA_DRIVER-}" = reference ]; then echo reference; else echo hosted; fi\n'
            )
            cli = folder / "vela"
            cli.write_text('set -eu\nroot=$PWD\n. "$SELECTOR"\necho reference\n')
            env = dict(PATH=os.environ["PATH"], SELECTOR=str(ROOT / "tools/linux/selfhost.sh"))
            entry = folder / "main.vel"
            other = folder / "other.vel"
            service = folder / "service.vel"

            def select(*extra, command="build", **settings):
                return subprocess.check_output(
                    ["sh", cli, command, entry, *extra], cwd=folder,
                    env=dict(env, **settings), text=True, timeout=5).strip()

            entry.write_text('import other\nfn main() { print("import http") }\n')
            other.write_text('import service\n')
            service.write_text('// import http\nimport other\n')
            (folder / "unused.vel").write_text("import sqlite\n")
            self.assertEqual(select(), "hosted")
            self.assertEqual(select(VELA_DRIVER="reference"), "reference")
            self.assertEqual(select(VELA_STAGE="1"), "reference")
            self.assertEqual(select(VELA_STAGE="2", VELA_DRIVER="self-hosted"), "hosted")
            for driver in ("legacy", "reference"):
                self.assertEqual(select("--self-hosted", VELA_DRIVER=driver), "hosted")
            self.assertEqual(select("--target", "aarch64-linux-gnu", "--sysroot", "sdk"), "reference")
            self.assertEqual(select("--module", "other", command="map"), "hosted")
            self.assertEqual(select("--module", "other", "--offset", "1", "--json", command="map"), "hosted")
            self.assertEqual(select("--entry", "other.vel", command="brief"), "hosted")
            self.assertEqual(select("--module", "other", command="brief"), "hosted")
            self.assertEqual(select("--symbol", "main", command="brief"), "hosted")
            self.assertEqual(select("--symbol", "main", "--json", command="brief"), "hosted")
            service.write_bytes(b"// service\r\n\timport\thttp// transport\r\n")
            self.assertEqual(select(), "hosted")
            package = folder / "packages/service"
            package.mkdir()
            (package / "service.vel").write_text("import sqlite\n")
            self.assertEqual(select(), "hosted")
            service.unlink()
            native = "hosted" if os.uname().machine == "x86_64" else "reference"
            self.assertEqual(select(VELA_REFERENCE_ARM64="1"), "reference")
            self.assertEqual(select(), native)
            self.assertEqual(select("--self-hosted"), "hosted")
            for command in ("check", "map", "brief"):
                self.assertEqual(select(command=command), "hosted")
            self.assertEqual(select(VELA_DRIVER="self-hosted"), "hosted")
            (package / "service.vel").write_text("import http\n")
            self.assertEqual(select(), "hosted")
            (package / "service.vel").write_text("import net\n")
            self.assertEqual(select(), "hosted")
            service.write_text("import http\n")
            self.assertEqual(select(VELA_DRIVER="reference"), "reference")
            self.assertEqual(select("--native", "test.link"), native)
            self.assertEqual(select("--native", "test.link", VELA_REFERENCE_ARM64="1"), "reference")
            self.assertEqual(select(VELA_STAGE="2"), "reference")
            service.write_text("import sqlite")
            entry.write_text("import http\nimport other\n")
            self.assertEqual(select(), native)
            self.assertEqual(select("--self-hosted"), "hosted")
            self.assertEqual(select("--no-foreign"), "hosted")
            service.unlink()
            service.symlink_to(folder / "external.vel")
            (folder / "external.vel").write_text("import sqlite\n")
            self.assertEqual(select(), "hosted")

    def test_from_seed(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work) / "clean checkout"
            env = self.checkout(root)
            output = root / "out"
            output.mkdir()
            seed = root / "packages/vela/bootstrap/seed" / SEED
            build = root / (".build/x86_64" if X86 else ".build")
            cli = root / "vela"

            def run(*args, ok=True):
                result = subprocess.run([cli, *args], cwd=root, env=env, capture_output=True, timeout=180)
                if ok:
                    self.assertEqual(result.returncode, 0, (args, result.stderr))
                else:
                    self.assertNotEqual(result.returncode, 0, args)
                return result

            version = run("--version").stdout
            self.assertIn(b"Linux", version)
            self.assertEqual(run("-V").stdout, version)
            self.assertIn(b"build", run("--help").stdout)
            self.assertEqual(run("primer").stdout, (root / "docs/primer.md").read_bytes())
            self.assertFalse(build.exists())
            # A corrupt initial binary must be rejected before execution.
            linker = seed / "vela-core-link"
            original = linker.read_bytes()
            linker.write_bytes(original + b"bad")
            run("bootstrap-core", ok=False)
            self.assertFalse((build / "vela-core").exists())
            linker.write_bytes(original)
            run("bootstrap")
            examples = root / "packages/vela-http/examples"
            self.assertEqual(len(list(examples.glob("*.vel"))), 7)
            for source in sorted(examples.glob("*.vel")):
                dest = output / source.stem
                result = run("build", source, "-o", dest)
                self.assertEqual(result.stdout, b"")
                audit(self, dest, MACHINE)
                self.assertIn(b"user_9600_http.", dest.read_bytes())
            if X86:
                self.assertFalse((root / "tools" / "qemu-aarch64").exists())
                loopback(output)
            else:
                with executables(output, ["client", "server"]) as programs:
                    loopback(programs)
            tools = [build / name for name in ("vela-core", "vela-core-link", "vela-bundle", "vela-manifest", "vela-optimize")]
            first = [path.read_bytes() for path in tools]
            for tool in tools:
                audit(self, tool, MACHINE)
            self.assertFalse((root / ".build/vela-linux").exists())
            for command in ("bootstrap-core", "rebuild"):
                run(command)
                self.assertEqual([path.read_bytes() for path in tools], first)

            # No driver override or HTTP import should be necessary to use
            # the Vela compiler and its inspection commands on either host.
            samples = root / "examples"
            self.assertTrue(json.loads(run("check", samples / "native/main.vel", "--json").stdout)["ok"])
            sql = root / "db.vel"
            sql.write_text('import sqlite\nfn main() { print(sqlite.query("db", "SELECT 1")?) }\n')
            self.assertTrue(json.loads(run("check", sql, "--json").stdout)["ok"])
            run("build", sql, "--self-hosted", "-o", output / "db", ok=False)
            self.assertFalse((output / "db").exists())
            islands = samples / "islands/main.vel"
            self.assertEqual(run("run", islands).stdout, b"Pico rises to 2351 m\nDistinct bytes: 14\n")
            run("build", islands, "-o", output / "islands")
            audit(self, output / "islands", MACHINE)
            self.assertIn(b"vc_main:", run("asm", islands).stdout)
            self.assertIn(b"OK", run("check", islands).stdout)
            self.assertTrue(json.loads(run("check", islands, "--json").stdout)["ok"])
            self.assertIn(b"fn places.describe(", run("brief", islands).stdout)
            self.assertIn(b"fn places.describe(", run("brief", islands, "--module", "places").stdout)
            places = islands.with_name("places.vel")
            selected = run("brief", places, "--entry", islands, "--symbol", "describe").stdout
            self.assertIn(b"fn describe(", selected)
            self.assertIn(b"used by main", selected)
            self.assertIn(b"imports places", run("map", islands).stdout)
            index = json.loads(run("map", islands, "--json").stdout)
            names = {s["name"] for s in index["symbols"]}
            self.assertIn("places.describe", names)
            self.assertIn("main", names)
            self.assertFalse((root / ".build/vela-linux").exists())

            env["VELA_DRIVER"] = "self-hosted"
            for source in sorted(samples.glob("*.vel")):
                dest = output / ("example-" + source.stem)
                run("build", source, "-o", dest)
                audit(self, dest, MACHINE)
            for name, expected in {
                "hello.vel": "Hello, Vela!\n",
                "closures.vel": "Pico updates\n42\nmissing route\n",
                "enums.vel": "Pico ferry is boarding\n24\n2\n0\nunknown status 9\n",
                "islands/main.vel": "Pico rises to 2351 m\nDistinct bytes: 14\n",
                "async/main.vel": "served 2\nserved 1\n",
            }.items():
                with self.subTest(name=name):
                    self.assertEqual(run("run", samples / name).stdout.decode(), expected)
            for name in ("jobs", "pool"):
                dest = output / ("example-" + name)
                run("build", samples / "async" / (name + ".vel"), "-o", dest)
                audit(self, dest, MACHINE)
            library = samples / "islands/places.vel"
            self.assertIn(b"OK", run("check", library).stdout)
            self.assertIn(b"describe", run("asm", library).stdout)
            run("build", library, "-o", output / "library", ok=False)
            invalid_lib = root / "bad_library.vel"
            invalid_lib.write_text("fn unused() -> u64 { return false }")
            run("check", invalid_lib, ok=False)
            run("asm", invalid_lib, ok=False)
            listing = run("asm", samples / "hello.vel").stdout
            self.assertIn(b"vc_main:", listing)
            run("asm", samples / "hello.vel", "-o", output / "hello.s")
            self.assertEqual((output / "hello.s").read_bytes(), listing)
            self.assertIn(b"OK", run("check", samples / "closures.vel").stdout)
            self.assertFalse((root / ".build/vela-linux").exists())

            del env["VELA_DRIVER"]
            main = root / "app.vel"
            # The ordinary launcher must also select the Vela tools when
            # only a transitive sibling imports the HTTP package.
            service = root / "service.vel"
            service.write_text('import http\nfn method() -> string {\n'
                               '    q = http.request("PATCH", "http://example.test/")\n'
                               '    return q.method\n}\n')
            helper = root / "helper.vel"
            helper.write_text("import service\nfn answer() -> string { return service.method() }\n")
            main.write_text("import helper\nfn main() { print(helper.answer()) }\n")
            self.assertIn(b"OK", run("check", main).stdout)
            self.assertIn(b"vc_main:", run("asm", main).stdout)
            indirect = output / "indirect"
            run("build", main, "-o", indirect)
            audit(self, indirect, MACHINE)
            self.assertEqual(run("run", main).stdout, b"PATCH\n")
            # Move the same module to a project-local package. All four
            # commands must still work without a reference toolchain.
            package = root / "packages/service"
            package.mkdir()
            service.rename(package / service.name)
            self.assertIn(b"OK", run("check", main).stdout)
            self.assertIn(b"vc_main:", run("asm", main).stdout)
            packaged = output / "packaged"
            run("build", main, "-o", packaged)
            self.assertEqual(indirect.read_bytes(), packaged.read_bytes())
            # A user-selected project directory can be a link. Both a
            # sibling and the transitive package resolve under its target.
            linked = root.parent / "project link"
            linked.symlink_to(root, target_is_directory=True)
            via_link = linked / main.name
            self.assertEqual(run("check", via_link).stdout, f"OK  {via_link}\n".encode())
            run("build", via_link, "-o", output / "linked")
            self.assertEqual((output / "linked").read_bytes(), packaged.read_bytes())
            service.symlink_to(package / service.name)
            run("check", via_link, "--self-hosted", ok=False)
            service.unlink()
            entry_link = root / "entry-link.vel"
            entry_link.symlink_to(main)
            run("check", linked / entry_link.name, "--self-hosted", ok=False)
            self.assertEqual(run("run", main).stdout, b"PATCH\n")
            self.assertEqual(run("run", main, "--self-hosted").stdout, b"PATCH\n")
            self.assertFalse((root / ".build/vela-linux").exists())
            (root / "helper.vel").write_text("fn score(x: u64) -> u64 { return x * 2 }")
            main.write_text('import http\nimport helper\nfn main() { print(helper.score(21))\nprint(arg(1)) }')
            self.assertEqual(run("run", main, "--", "São Miguel").stdout, "42\nSão Miguel\n".encode())
            self.assertEqual(run("run", main, "--self-hosted", "--", "Pico").stdout, b"42\nPico\n")
            run("build", main)
            exe = main.with_suffix("")
            before = exe.read_bytes()
            targeted = output / "targeted"
            run("build", main, "--target", TARGET, "-o", targeted)
            self.assertEqual(targeted.read_bytes(), before)
            self.assertEqual(run("check", main, "--self-hosted").stdout, f"OK  {main}\n".encode())
            asm = run("asm", main, "--self-hosted").stdout
            self.assertIn(b"vc_main:", asm)
            self.assertIn(b"user_9600_helper_score", asm)
            checked = json.loads(run("check", main, "--self-hosted", "--json").stdout)
            self.assertTrue(checked["ok"])
            self.assertGreater(checked["functions"], 1)
            env["VELA_DRIVER"] = "self-hosted"
            self.assertIn(b"OK", run("check", main).stdout)
            self.assertEqual(json.loads(run("check", main, "--json").stdout), checked)
            hit = json.loads(run("map", main, "--symbol", "helper.score", "--limit", "60000", "--json").stdout)
            self.assertEqual(hit["symbol"]["callers"], ["main"])
            self.assertEqual(hit["impact"], ["main"])
            self.assertIn(b"fn helper.score(", run("map", main, "--symbol", "helper.score").stdout)
            self.assertIn(b"fn helper.score(", run("map", main, "--module", "helper").stdout)
            # This checkout has no Python or C tools for native links.
            run("build", main, "--native", "x.link", ok=False)
            self.assertEqual(exe.read_bytes(), before)
            self.assertIn(b"VELA_DRIVER=self-hosted", run("fix", main, ok=False).stderr)
            del env["VELA_DRIVER"]
            run("asm", main, "--self-hosted", "-o", exe, ok=False)
            valid = main.read_bytes()
            main.write_text("import http\nfn main() { x = vector()\ny = move x\nprint(x.len) }")
            for cmd in ("check", "asm"):
                error = run(cmd, main, "--self-hosted", ok=False)
                self.assertEqual(error.stdout, b"")
                self.assertIn(b"use after move", error.stderr)
            issue = json.loads(run("check", main, "--self-hosted", "--json", ok=False).stdout)
            self.assertEqual(json.loads(run("check", main, "--json", ok=False).stdout), issue)
            self.assertEqual(issue["code"], "use_after_move")
            self.assertEqual(Path(issue["file"]), main)
            self.assertEqual(issue["line"], 4)
            marked = root / 'invalid "São".vel'
            marked.write_text("import ghost\nfn main() {}")
            issue = json.loads(run("check", marked, "--self-hosted", "--json", ok=False).stdout)
            self.assertFalse(issue["ok"])
            self.assertEqual(Path(issue["file"]), marked)
            main.write_bytes(valid)
            # Nothing should be published on failure, even with -o.
            alias = output / "alias"
            alias.symlink_to(main)
            run("build", main, "-o", alias, ok=False)
            run("build", main, "-o", main, ok=False)
            run("build", main, "-o", tools[0], ok=False)
            for invalid in (
                "extern fn linuxsys_osClose(x: u64)\nfn main() {}",
                "fn main() { b = [0]\ncopyBytes(mut b, 0, view(b, 0, 1), 0, 1) }",
                "fn main() { print(http.missing(1)) }",
                "fn main() { print(linuxsys_osPid()) }",
                "fn main() { print(1 + true) }",
                "fn main() { x = vector()\ny = move x\nprint(x.len) }",
                "fn main() { x = net.socket()\nprint(x[0]) }",
                "fn bad() -> Socket { a = net.socket()\nreturn a }\nfn main() {}",
                "fn main() { data = heap(40)\nnet.close(mut data) }",
                "fn bad(mut data: u8[]) {}\nfn main() { x = net.socket()\nnet.spawn(mut x, bad)? }",
                "fn f(mut s: Socket, h: scoped fn(mut Socket)) { net.spawn(mut s, h)? }\nfn main() {}",
                "fn main() { q = net.reactor()\nprint(q[0]) }",
                "fn main() { q = array(32)\nprint(net.pending(q)) }",
            ):
                with self.subTest(invalid=invalid):
                    main.write_text("import http\nimport net\n" + invalid)
                    run("build", main, "-o", exe, ok=False)
                    self.assertEqual(exe.read_bytes(), before)
            self.assertEqual([path.read_bytes() for path in tools], first)


if __name__ == "__main__":
    unittest.main(verbosity=2)
