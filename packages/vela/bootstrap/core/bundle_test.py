"""Exercise package selection and flattening with detached Vela tools."""
import re
import subprocess
import unittest

import test as core_test


ROOT = core_test.ROOT
SOURCE = core_test.HERE / "bundle.vel"
HTTP = ROOT / "packages/vela-http"


class Bundles(core_test.Core):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.bundle = cls().compile(cls.core, SOURCE, "vela-bundle",
                                   core_test.HERE / "diagnostic.vel", core_test.HERE / "symbols.vel",
                                   core_test.HERE / "injection.vel")

    def combine(self, entry, status=0, **sibling):
        paths = []
        for name, body in {"main": entry, **sibling}.items():
            file = self.work / (name + ".vel")
            file.write_text(body)
            paths.append(file)
        return self.invoke(self.bundle, ROOT, *paths, status=status).decode()

    def parse(self, body):
        file = self.work / "flat.vel"
        file.write_text(body)
        self.assertEqual(self.invoke(self.core, "--syntax", file), b"Parsed 1 files\n")
        return file

    def test_package_map(self):
        # Catch drift in the compiler's ordered package manifest.
        project = (ROOT / "packages/vela/src/project.rs").read_text()
        source = SOURCE.read_text()

        def names(function):
            body = source.split(f"fn {function}()", 1)[1].split("}", 1)[0]
            return "".join(re.findall(r'"([^"]*)"', body)).split()

        embedded = project.split('Some("@std/http.vel") =>', 1)[1].split(")),", 1)[0]
        self.assertEqual(names("httpImports"), re.findall(r'"import (\w+)\\n"', embedded))
        self.assertEqual(names("httpParts"), re.findall(r'/vela-http/src/(\w+)\.vel"', embedded))
        self.assertEqual(names("privateFiles"), re.findall(r'/vela-http/pure/(\w+)\.vel"', project))

    def test_closure_and_names(self):
        flat = self.combine(r'''
import outer
import inner
fn total() -> u64 { return 73 }
fn main() {
    a = outer.total(6)
    b = inner.total(7)
    print(total())
    print(a.total)
    print(b)
    print("// outer.total(9) \" { São }") // inner.unused()
}
''', outer="""
import inner
struct Pair { total: u64 }
const offset = 3
fn total(x: u64) -> Pair {
    offset = offset + 1
    return Pair(inner.total(x) + offset)
}
fn unused() -> u64 { return 0 }
""", inner="""
fn total(n: u64) -> u64 {
    if n == 0 { return 0 }
    return total(n - 1) + n
}
fn unused() -> u64 { return 1 }
""")
        self.assertIn("struct outer_Pair { total: u64 }", flat)
        self.assertIn("offset = outer_offset + 1", flat)
        self.assertIn("return outer_Pair(inner_total(x) + offset)", flat)
        self.assertIn("print(a.total)", flat)
        self.assertIn("// inner.unused()", flat)
        self.assertIn("fn outer_unused(", flat)
        self.assertIn("fn inner_unused(", flat)
        app = self.compile(self.core, self.parse(flat), "app")
        self.assertEqual(self.invoke(app), '73\n25\n28\n// outer.total(9) " { São }\n'.encode())

    def test_sibling_lookup(self):
        nested = self.work / "project"
        nested.mkdir()
        entry = nested / "start.vel"
        other = nested / "other.vel"
        dep = nested / "dep.vel"
        entry.write_text("import other\nfn main() { print(other.answer()) }\n")
        other.write_text("import dep\nfn answer() -> u64 { return dep.one() + 41 }\n")
        dep.write_text("fn one() -> u64 { return 1 }\n")
        flat = self.invoke(self.bundle, ROOT, entry)
        self.assertEqual(flat, self.invoke(self.bundle, ROOT, entry, other, dep))
        self.invoke(self.bundle, ROOT, entry, other, status=1)
        self.assertEqual(self.invoke(self.compile(self.core, self.parse(flat.decode()), "auto")), b"42\n")
        for invalid in ("../dep", "dep.tool", "dep/other", "0invalid", "dep .. other"):
            entry.write_text(f"import {invalid}\nfn main() {{}}\n")
            self.invoke(self.bundle, ROOT, entry, status=1)

        escaped = nested / "escaped.vel"
        outside = self.work / "outside.vel"
        outside.write_text("fn echo() { print(1) }")
        escaped.symlink_to(outside)
        entry.write_text("import escaped\nfn main() { escaped.echo() }")
        self.invoke(self.bundle, ROOT, entry, status=1)

    def test_project_packages(self):
        project = self.work / "local project"
        project.mkdir()
        entry = project / "main.vel"
        entry.write_text("import left\nimport right\nfn main() { print(left.get() + right.get()) }")
        left = project / "left.vel"
        left.write_text("import leaf\nfn get() -> u64 { return leaf.value() }")
        packages = project / "packages"
        for name in ("right", "leaf"):
            (packages / name).mkdir(parents=True)
        right = packages / "right/right.vel"
        right.write_text(left.read_text())
        leaf = packages / "leaf/leaf.vel"
        leaf.write_text("fn value() -> u64 { return 3 }")
        # A package imports from the entry's root, never its own directory.
        (right.parent / "leaf.vel").write_text("fn value() -> u64 { return 100 }")

        def load():
            flat = self.invoke(self.bundle, ROOT, entry)
            app = self.compile(self.core, self.parse(flat.decode()), "local")
            return self.invoke(app)

        self.assertEqual(load(), b"6\n")
        self.invoke(self.bundle, ROOT, entry, left, right, status=1)
        sibling = project / "leaf.vel"
        sibling.write_text("fn value() -> u64 { return 9 }")
        self.assertEqual(load(), b"18\n")
        # An inaccessible or malformed sibling cannot be replaced with
        # the entry under packages/. Missing is the only fallback case.
        for value in (b"\x00", b"\xff", b"invalid", b" " * (1024 * 1024 + 1)):
            sibling.write_bytes(value)
            self.invoke(self.bundle, ROOT, entry, status=1)
        sibling.unlink()
        sibling.symlink_to(project / "missing.vel")
        self.invoke(self.bundle, ROOT, entry, status=1)
        sibling.unlink()
        sibling.mkdir()
        self.invoke(self.bundle, ROOT, entry, status=1)
        sibling.rmdir()
        leaf.write_text("import right\nfn value() -> u64 { return 1 }")
        self.invoke(self.bundle, ROOT, entry, status=1)
        leaf.write_text("fn value() -> u64 { return 3 }")
        for target in (leaf, leaf.parent, packages):
            hidden = project / "elsewhere"
            target.rename(hidden)
            target.symlink_to(hidden)
            self.invoke(self.bundle, ROOT, entry, status=1)
            target.unlink()
            hidden.rename(target)
        self.assertEqual(load(), b"6\n")

    def test_hosted_runtime_helpers(self):
        entry = self.work / "format.vel"
        entry.write_text("""
import http
fn main() { print(escapeHtml(arg(1))) }
""")
        flat = self.invoke(self.bundle, "--hosted", ROOT, entry).decode()
        self.parse(flat)
        for symbol in ("coreFloat", "coreSigned", "coreHtml", "sortWords", "sortBytes"):
            self.assertEqual(flat.count(f"fn scan_{symbol}("), 1)
        self.assertIn("print(scan_coreHtml(arg(1)))", flat)
        self.assertIn("scan_asText(scan_byteView(output, 0, at))", flat)
        self.assertIn("scan_asText(scan_byteView(output, 0, next))", flat)
        self.assertNotIn("fn http_send(", flat)

    def test_dead_user_code_is_checked(self):
        flat = self.combine("import a\nfn main() {}\n", a="fn dead() -> u64 { return false }")
        self.assertIn("fn a_dead(", flat)
        self.invoke(self.core, self.parse(flat), status=1)

    def test_managed_sources(self):
        flat = self.combine("""
import scan
import hex
fn main() {
    a = bytes(16)
    a[0] = 'x'
    b = bytes(16)
    if scan.equal(a, b) { fail("equal") }
    print(scan.find(a, 0, "x"))
    print(scan.words(" a   b c "))
    if !scan.utf8(a, 0, a.len) { fail("utf8") }
    if !hex.decode("000102030405060708090a0b0c0d0e0f", mut b) { fail("decode") }
    print(b[15])
    n = scan.putVarint(mut a, 3, 300)
    parsed = scan.varint(a, 3, n)
    print(parsed.value)
    b[1] = '2'
    number = scan.unsigned(b, 1, 2)
    if !number.ok { fail("unsigned") }
    print(number.value)
}
""")
        self.assertIn("fn scan_find(", flat)
        self.assertIn("struct scan_Varint {", flat)
        self.assertIn("struct scan_Unsigned {", flat)
        self.assertNotIn("fn scan_lineLengths(", flat)
        self.assertNotIn("fn hex_encode(", flat)
        app = self.compile(self.core, self.parse(flat), "managed")
        self.assertEqual(self.invoke(app), b"0\n3\n15\n300\n2\n")

    def test_managed_bridges(self):
        flat = self.combine("""
import scan
import hex
import json
fn main() {
    fields = dict()
    print(json.project("{}", 0, mut fields))
    print(jsonQuote("item"))
    data = bytes(1)
    sizes = scan.lineLengths(data)
    print(hex.encode(data))
    value = scan.integer("21", 0)
    print(value.end)
}
""")
        self.parse(flat)
        for signature in ("fn scan_lineLengths(", "fn hex_encode(", "fn scan_integer(",
                          "struct scan_Integer {", "fn json_portableFields(", "fn json_portableQuote(",
                          "fn json_bootstrapFields(", "resetDict(mut fields, projected)"):
            self.assertIn(signature, flat)
        self.assertLess(flat.index("resetDict(mut fields, projected)"),
                        flat.index("return json_portableFields("))

    def test_network_services(self):
        flat = self.combine("""
import net
import http
fn socketOpen() -> u64 { return 7 }
fn sortStrings() -> u64 { return 12 }
fn main() {
    sock = net.socket()
    net.listen(mut sock, "127.0.0.1", 0)?
    print(net.port(sock)?)
    print(net.now())
    print(net.workerId())
    print(home())
    print(files(slice(arg(1), 0, 3)?)?)
    print(files(arg(1), "dir,sub")?)
    print(socketOpen() + sortStrings())
}
""")
        self.parse(flat)
        for signature in ("fn net_close(", "fn net_listen(", "fn net_port(", "fn net_now(",
                          "fn net_private_socketOpen(", "fn net_sortStrings(", "fn net_directoryWalk(",
                          "extern fn linuxsys_directoryOpen(", "extern fn linuxsys_monotonicClock(",
                          "extern fn linuxsys_osClose(", "extern fn linuxsys_workerStop("):
            self.assertEqual(flat.count(signature), 1, signature)
        self.assertIn("print(net_listFiles(slice(arg(1), 0, 3)?)?)", flat)
        self.assertIn('print(net_listUnder(arg(1), "dir,sub")?)', flat)
        self.assertIn("print(socketOpen() + sortStrings())", flat)
        self.assertNotIn("fn net_connect(", flat)
        self.assertNotIn("fn net_private_socketStart(", flat)
        flat = self.combine("fn main() { print(files(arg(1))?) }")
        self.assertIn("fn net_listFiles(", flat)
        self.assertNotIn("fn net_listUnder(", flat)

    def test_socket_api(self):
        flat = self.invoke(self.bundle, "--hosted", ROOT, ROOT / "examples/net/main.vel").decode()
        self.parse(flat)
        self.assertIn("fn echo(mut peer: Socket)", flat)
        self.assertIn("fn net_close(", flat)
        self.assertIn("fn net_accept(", flat)
        self.assertIn("extern fn linuxsys_socketSend(", flat)
        self.assertIn("extern fn linuxsys_socketReceive(", flat)
        self.assertNotIn("net_sortStrings", flat)
        flat = self.combine("""
import net
fn worker(mut channel: Socket) { net.close(mut channel) }
fn main() {
    s = net.socket()
    net.spawn(mut s, worker)?
    net.dispatch(mut s, worker)?
}
""")
        self.parse(flat)
        self.assertIn("return net_private_socketStart(mut s, handler, false)", flat)
        self.assertIn("return net_private_socketStart(mut s, handler, true)", flat)
        self.assertIn("extern fn linuxsys_workerTake(", flat)
        self.assertEqual(flat.count("extern fn linuxsys_osClose("), 1)

    def test_reactor_api(self):
        flat = self.invoke(self.bundle, "--hosted", ROOT, ROOT / "examples/async/main.vel").decode()
        self.parse(flat)
        self.assertIn("q = net_reactor()", flat)
        self.assertIn("handler: fn(mut Reactor, mut Socket, mut u8[], mut u64[], u64, u64) -> u64", flat)
        for signature in ("fn net_schedule(", "fn net_step(", "fn net_pending(",
                          "fn net_private_reactorRegister(", "extern fn linuxsys_reactorInstall(",
                          "extern fn linuxsys_osPollMany(", "extern fn linuxsys_osError("):
            self.assertEqual(flat.count(signature), 1, signature)
        self.assertNotIn("fn net_at(", flat)
        self.assertNotIn("fn net_resume(", flat)

    def test_unsupported_runtime_calls(self):
        # Imports, unrelated fields and string literals alone are harmless.
        prefix = "import net\nimport sqlite\n"
        self.parse(self.combine(prefix + 'fn main() { print("sqlite.query net.reactor") }'))
        entry = self.work / "native.vel"
        for call, symbol in [('sqlite.query("x", "select 1")', b"vx_sql"),
                             ('net.reactorInstall()', b"unknown member net.reactorInstall"),
                             ('net.step', b"opaque net operations require a direct call")]:
            entry.write_text(prefix + "fn main() { value = " + call + " }")
            result = subprocess.run([*self.runner, self.bundle, ROOT, entry], env=self.env,
                                    cwd=self.work, capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 1)
            self.assertIn(symbol, result.stderr)
            self.assertEqual(result.stdout, b"")

    def test_function_values(self):
        flat = self.combine("""
import jobs
fn main() { print(jobs.answer(4)) }
""", jobs="""
import math
fn twice(x: u64) -> u64 { return x * 2 }
fn run(twice: fn(u64) -> u64, x: u64) -> u64 { return twice(x) }
fn answer(x: u64) -> u64 {
    return run(twice, run(math . plus, x))
}
""", math="fn plus(n: u64) -> u64 { return n+1 }\n")
        self.assertIn("fn jobs_twice(", flat)
        self.assertIn("fn math_plus(", flat)
        self.assertIn("return twice(x)", flat)
        self.assertRegex(flat, r"jobs_run\(jobs_twice, jobs_run\(math_plus\s*, x\)\)")
        self.parse(flat)

    def test_http_selection_and_execution(self):
        flat = self.combine("""
import http
fn main() {
    if http.supportsVersion(arg(1)) && http.hasCodec(arg(2)) { print("ok") }
    else { print("unsupported") }
}
""")
        self.assertIn("fn http_supportsVersion(", flat)
        self.assertIn("fn http_hasCodec(", flat)
        self.assertNotIn("http_send(", flat)
        self.assertNotIn("extern fn", flat)
        app = self.compile(self.core, self.parse(flat), "http")
        for version, codec in (("HTTP/1.1", "gzip"), ("HTTP/2", "br"), ("HTTP/3", "zstd")):
            self.assertEqual(self.invoke(app, version, codec), b"ok\n")
        self.assertEqual(self.invoke(app, "HTTP/9", "br"), b"unsupported\n")
        self.assertEqual(self.invoke(app, "HTTP/3", "unknown"), b"unsupported\n")

    def test_real_transport_closure(self):
        for name in ("client", "secure", "stream", "protocol", "server", "content", "early"):
            with self.subTest(example=name):
                flat = self.invoke(self.bundle, ROOT, HTTP / "examples" / (name + ".vel")).decode()
                self.assertNotRegex(flat, r"(?m)^import ")
                self.assertIn("extern fn linuxsys_osCellGet(", flat)
                self.assertIn("scan_asText(", flat)
                if name == "client":
                    for prefix in ("tls", "quic", "qpath", "qrecovery", "qupdate", "qretry", "h2", "h3"):
                        self.assertIn("fn http_" + prefix + "_", flat)
                    self.assertIn("fn json_portableUnquote(", flat)
                    self.assertIn("fn json_portableQuote(", flat)
                    self.assertIn("struct http_Request {", flat)
                if name == "secure":
                    self.assertIn("fn handle(", flat)
                    self.assertIn("http_run(server, 4, 0, handle)", flat)
                    self.assertIn("fn http_hqAdmit(", flat)
                self.parse(flat)

    def test_rejects_bad_module_boundaries(self):
        for entry, sibling in [
            ("import unknown\nfn main() {}", {}),
            ("import a\nimport a\nfn main() {}", {"a": ""}),
            ("import a\nfn main() {}", {"a": "import b\n", "b": "import a\n"}),
            ("fn main() {}", {"unused": ""}),
            ("import http\nfn main() {}", {"http": ""}),
            ("fn main() { a.go() }", {"a": "fn go() {}"}),
            ("fn main() { http.supportsVersion(\"HTTP/3\") }", {}),
            ("import http\nfn main() { http.quic.init() }", {}),
            ("import linuxsys\nfn main() { linuxsys.osCellGet(1) }", {}),
            ("fn main() { linuxsys_osCellGet(1) }", {}),
            ("fn hex_encode() {}\nfn main() {}", {}),
            ("import a\nfn main() {}", {"a": "fn hex_decode() {}"}),
            ("fn scan_asText() {}\nfn main() {}", {}),
            ("import a\nfn main() {}", {"a": "fn scan_coreFloat() {}"}),
            ("import a\nfn main() {}", {"a": "fn print() {}"}),
            ("fn main() { scan_asText(0) }", {}),
            ("fn main() { scan_byteView(0, 0, 0) }", {}),
            ("import scan\nfn main() { scan.byteView(0, 0, 0) }", {}),
            ("fn main() { resetDict(0) }", {}),
            ("import json\nfn main() { json.bootstrapFields(0) }", {}),
            ("import scan\nfn main() { scan.coreFloat(0) }", {}),
            ("import net\nfn main() { net.socketOpen() }", {}),
            ("import net\nfn main() { net.directoryOpen() }", {}),
            ("import net\nfn main() { net.listFiles() }", {}),
            ("import net\nfn main() { net_private_socketOpen() }", {}),
            ("import net\nimport linuxsys\nfn main() { linuxsys.workerTake() }", {}),
            ("fn main() { files(1, 2, 3) }", {}),
            ("import a\nfn a_go() {}\nfn main() {}", {"a": "fn go() {}"}),
            ("import a\nfn go() {}\nfn main() { a.use() }", {"a": "fn use() { go() }"}),
            ("extern fn osRead()\nfn main() {}", {}),
            ("import a\nfn main() {}", {"a": "extern fn osRead()"}),
            ("fn main() { print(\"broken) }", {}),
        ]:
            with self.subTest(entry=entry):
                self.assertEqual(self.combine(entry, status=1, **sibling), "")


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(Bundles(name) for name in vars(Bundles) if name.startswith("test_"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
