"""Public standalone driver tests for trusted objects, C sources and SQLite."""
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "packages/vela/tests"))
import adapter_watch

DECODER = ROOT / "examples/native"
SQL = ROOT / "packages/vela-sqlite/src/linux-x86_64.s"


class Native(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="native, path ")
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.link = self.work / "decode.link"
        self.src = DECODER / "main.vel"
        self.output = self.work / "program"
        self.env = dict(os.environ, VELA_DRIVER="self-hosted")

    def without_cc(self):
        tools = self.work / "tools"
        tools.mkdir()
        for tool in ("sh", "cat", "chmod", "cmp", "cp", "dirname", "flock", "grep",
                     "head", "ln", "mkdir", "mktemp", "mv", "rm", "sha256sum",
                     "tail", "touch", "uname", "as", "ld", "python3"):
            (tools / tool).symlink_to(Path(shutil.which(tool)).resolve())
        self.env["PATH"] = str(tools)

    def vela(self, *args, ok=True):
        result = subprocess.run([ROOT / "vela", *args], env=self.env,
                                cwd=self.work, capture_output=True, timeout=90)
        self.assertEqual(result.returncode == 0, ok, (args, result.stderr[-500:]))
        return result.stdout if ok else result.stderr

    def adapter(self, asm):
        obj = self.work / "user object.o"
        source = asm + '\n.section .note.GNU-stack,"",@progbits\n'
        subprocess.run(["as", "--64", "-o", obj], check=True, input=source.encode())
        self.link.write_text(f"input {obj.name}\n")
        return obj

    def inspect(self):
        image = subprocess.check_output(["readelf", "-hlrdW", self.output], text=True)
        self.assertIn("DYN", image)
        self.assertNotIn("RWE", image)
        self.assertNotIn("TEXTREL", image)
        return image

    def test_bundled_exports_use_the_managed_runtime(self):
        # A library has no main function to mark the loader's runtime ABI.
        # Exercise the native entry from a real C caller, including a long
        # unaligned span, a nonzero seed, wraparound and the last word.
        src = self.work / "total.vel"
        src.write_text("""
fn total(data: u64[]) -> u64 {
    sum = 29
    for i in 0..data.len { sum = sum + data[i] }
    return sum
}
""")
        obj = self.work / "total.o"
        command = ["sh", ROOT / "packages/vela/bootstrap/core/hosted.sh",
                   "native-object", src, obj, "total:w"]
        subprocess.run(command, cwd=ROOT, env=self.env, check=True, timeout=90)
        listing = obj.with_suffix(".s").read_text()
        self.assertIn("bl .Ksum_words", listing)
        self.assertEqual(listing.count(".Lmanaged_pair_scans:"), 1)
        self.assertIn(bytes.fromhex("c5 fd d4 07 c5 f5 d4 4f 20"), obj.read_bytes())
        subprocess.run(["cc", obj, "-Xlinker", "-T", "-Xlinker", str(obj) + ".ld",
                        "-x", "c", "-", "-o", self.output], text=True, check=True, input="""
#include <assert.h>
#include <stdint.h>
extern uint64_t total(const uint64_t *, uint64_t) __asm__("vx_user.total");
int main(void) {
    _Alignas(32) uint64_t words[8230];
    uint64_t expected = 29;
    for (unsigned n = 0; n < 8228; n++) {
        words[0] = n;
        if (n <= 17 || n >= 8190) assert(total(words + 1, n) == expected);
        words[n + 1] = UINT64_MAX - n * 79;
        expected += words[n + 1];
    }
}
""")
        subprocess.run([self.output], check=True, timeout=10)
        # A user function cannot impersonate a built-in scan in this mode.
        src.write_text("fn scan_utf8(x: u64) -> u64 { return x }")
        attempt = subprocess.run([*command[:-1], "scan_utf8:u"], cwd=ROOT, env=self.env,
                                 capture_output=True, timeout=90)
        self.assertNotEqual(attempt.returncode, 0)
        self.assertIn(b"reserved identifier", attempt.stderr)

    def test_objects_and_archives(self):
        self.without_cc()
        obj = self.adapter("""
            .text
            .globl vx_ext_decode
            vx_ext_decode:
                jmp vx_ok
        """)
        archive = self.work / "decode.a"
        subprocess.run(["ar", "rcs", archive, obj], check=True)
        for item in (obj, archive):
            with self.subTest(item=item):
                self.link.write_text(f"include .\ninput {item.name}\n")
                self.vela("build", self.src, "--native", self.link, "-o", self.output)
                self.assertEqual(subprocess.check_output([self.output]), b"Pico\n")
                image = self.inspect()
                for dependency in ("INTERP", "NEEDED", "R_X86_64_"):
                    self.assertNotIn(dependency, image)
                self.vela("build", self.src, "--native", self.link, "-o", item, ok=False)

    def test_static_watch(self):
        # A prebuilt driver can pass a descriptor directly to the watch ABI.
        # The child receives a real nonblocking socket from its parent.
        self.without_cc()
        self.adapter("""
            .text
            .globl vx_ext_watch
            vx_ext_watch:
                jmp vx_net_watch_fd
        """)
        watcher, writer = socket.socketpair()
        with watcher, writer:
            watcher.setblocking(False)
            fd = watcher.fileno()
            app = self.work / "watch.vel"
            app.write_text(f"""
import net
extern fn watch(mut slot: Socket, fd: u64) -> Result<u64>
fn main() {{
    slot = net.socket()
    watch(mut slot, {fd})?
    net.wait(mut slot, false, net.now() + 2000)?
    net.close(mut slot)
    print("ready")
}}
""")
            self.vela("build", app, "--native", self.link, "-o", self.output)
            image = self.inspect()
            for dependency in ("INTERP", "NEEDED", "R_X86_64_"):
                self.assertNotIn(dependency, image)
            writer.sendall(b"x")
            out = subprocess.check_output([self.output], pass_fds=(fd,), timeout=5)
            self.assertEqual(out, b"ready\n")
            self.assertEqual(watcher.recv(1), b"x")

    def test_object_needing_initialization(self):
        self.without_cc()
        # There are no undefined foreign symbols. The constructor still
        # needs relocation and must run before the first Vela call.
        self.adapter("""
            .section .init_array,"aw"
            .quad init
            .bss
            initialized: .long 0
            .text
            init:
                movl $1, initialized(%rip)
                ret
            .globl vx_ext_decode
            vx_ext_decode:
                cmpl $1, initialized(%rip)
                jne 1f
                jmp vx_ok
            1:  ud2
        """)
        self.vela("build", self.src, "--native", self.link, "-o", self.output)
        self.assertIn("INTERP", self.inspect())
        self.assertEqual(subprocess.check_output([self.output]), b"Pico\n")

    def test_object_using_host_library(self):
        self.without_cc()
        self.adapter("""
            .text
            .globl vx_ext_log
            vx_ext_log:
                jmp puts@PLT
        """)
        app = self.work / "app.vel"
        app.write_text('extern fn log(s: string)\nfn main() { log(arg(1)) }')
        self.vela("build", app, "--native", self.link, "-o", self.output)
        self.assertIn("libc.so.6", self.inspect())
        # stdout is buffered on a pipe. Normal libc exit must flush it.
        self.assertEqual(subprocess.check_output([self.output, "Olá"]), "Olá\n".encode())

    @unittest.skipUnless(shutil.which("cc"), "an explicit .c input needs a C compiler")
    def test_explicit(self):
        shutil.copyfile(DECODER / "decode.c", self.work / "input file.c")
        self.link.write_bytes(b" # linked explicitly\r\ninclude .\r\n input input file.c\nlibrary m")
        self.vela("build", self.src, "--native", self.link, "-o", self.output)
        self.assertEqual(subprocess.check_output([self.output]), b"Pico\n")
        self.vela("run", self.src, ok=False)
        self.vela("run", self.src, "--no-foreign", "--native", self.link, ok=False)
        self.assertEqual(self.vela("run", self.src, "--self-hosted", "--native", self.link), b"Pico\n")

    def test_protect_inputs(self):
        src = self.work / "decode.c"
        shutil.copyfile(DECODER / "decode.c", src)
        self.link.write_text("input decode.c\n")
        for path in (self.link, src):
            copy = path.read_bytes()
            self.vela("build", self.src, "--native", self.link, "-o", path, ok=False)
            self.assertEqual(path.read_bytes(), copy)

    def test_bad_manifest_keeps_output(self):
        self.output.write_bytes(b"keep")
        for line in ("include .", "# comment", "input", "input missing.c", "library ../x",
                     "library m -o", "option -o", "include decode.link", "input decode.link"):
            self.link.write_text(line)
            self.vela("build", self.src, "--native", self.link, "-o", self.output, ok=False)
            self.assertEqual(self.output.read_bytes(), b"keep")

    @unittest.skipUnless(SQL.is_file(), "the SQLite submodule is absent")
    def test_sqlite(self):
        self.without_cc()
        app = self.work / "app.vel"
        app.write_text('import sqlite\nfn main() { print(sqlite.query(":memory:", "SELECT ? AS x", "Pico")?) }')
        self.vela("build", app, "--no-foreign", "-o", self.output, ok=False)
        self.assertFalse(self.output.exists())
        for options in ([], ["--self-hosted"]):
            self.assertIn(b"Pico", self.vela("run", app, *options))
        self.vela("build", app, "-o", self.output)
        self.assertIn("libsqlite3.so.0", self.inspect())

    @unittest.skipUnless(SQL.is_file(), "the SQLite submodule is absent")
    def test_sqlite_after_128_siblings(self):
        self.without_cc()
        names = [f"child{i}" for i in range(130)]
        for name in names:
            (self.work / f"{name}.vel").write_text("fn unused() {}\n")
        (self.work / "last.vel").write_text(
            'import sqlite\nfn ask() -> Result { return sqlite.query(":memory:", "SELECT 73 AS x") }\n')
        app = self.work / "app.vel"
        app.write_text("".join(f"import {name}\n" for name in names) +
                       "import last\nfn main() { print(last.ask()?) }\n")
        self.assertIn(b"73", self.vela("run", app))


@unittest.skipUnless(shutil.which("cc"), "the opt-in adapter fixture uses C")
@patch.dict(os.environ, VELA_DRIVER="self-hosted")
class Watch(adapter_watch.NativeCase):
    # Exercise the original public ABI through this driver too, including
    # readiness, expiry, aborts, and linking without any Socket use.
    test_native_readiness = adapter_watch.AdapterWatch.test_native_readiness
    test_mixed_adapter_without_network = adapter_watch.AdapterWatch.test_mixed_adapter_without_network

    def test_watch_lifetime(self):
        # Use the driver's socket inode instead of inspecting opaque vx_socket
        # storage. The original descriptor must retain its own descriptor flags.
        (self.base / "db.c").write_text(adapter_watch.ADAPTER + r"""
#include <dirent.h>
#include <netinet/in.h>
#include <sys/stat.h>

uint64_t vx_ext_descriptors(uint64_t expected) {
    struct stat original;
    if (fstat(pair[0], &original) || fcntl(pair[0], F_GETFD) != 0) abort();
    DIR *dir = opendir("/proc/self/fd");
    if (!dir) abort();
    uint64_t count = 0, copies = 0;
    struct dirent *entry;
    while ((entry = readdir(dir))) {
        if (entry->d_name[0] == '.') continue;
        int fd = atoi(entry->d_name);
        if (fd == dirfd(dir)) continue;
        ++count;
        if (fd == pair[0]) continue;
        struct stat st;
        if (fstat(fd, &st)) abort();
        if (st.st_dev == original.st_dev && st.st_ino == original.st_ino) {
            int flags = fcntl(fd, F_GETFD);
            if (fd < 3 || flags < 0 || !(flags & FD_CLOEXEC)) abort();
            ++copies;
        }
    }
    if (closedir(dir) || copies != expected) abort();
    return count;
}

// A bound IP socket has a valid port. Only the watch restriction should
// prevent net.port from returning it after the adapter closes its own fd.
vx_count vx_ext_bound(vx_socket *slot) {
    int fd = socket(AF_INET, SOCK_DGRAM | SOCK_NONBLOCK, 0);
    struct sockaddr_in addr = {.sin_family = AF_INET, .sin_addr.s_addr = htonl(INADDR_LOOPBACK)};
    socklen_t len = sizeof(addr);
    if (fd < 0 || bind(fd, (struct sockaddr *)&addr, len) ||
        getsockname(fd, (struct sockaddr *)&addr, &len) || !addr.sin_port) abort();
    vx_count result = vx_net_watch_fd(slot, fd);
    if (close(fd)) abort();
    return result;
}
""")
        (self.base / "db.link").write_text("input db.c\n")
        (self.base / "main.vel").write_text("""
import net
extern fn watch(mut slot: Socket, id: u64) -> Result<u64>
extern fn bound(mut slot: Socket) -> Result<u64>
extern fn descriptors(expected: u64) -> u64
extern fn ready() -> u64
extern fn consume() -> u64
extern fn finish() -> u64

fn main() {
    s = net.socket()
    missing = watch(mut s, 9)
    if missing.ok { fail("negative descriptor") }
    base = descriptors(0)
    for i in 0..128 {
        blocking = watch(mut s, 8)
        if blocking.ok { fail("blocking socket") }
        file = watch(mut s, 7)
        if file.ok { fail("not a socket") }
    }
    if descriptors(0) != base { fail("rejected descriptor leaked") }
    for i in 0..128 {
        watch(mut s, 1)?
        if descriptors(1) != base + 1 { fail("expected one duplicate") }
        busy = watch(mut s, 1)
        if busy.ok { fail("occupied slot") }
        net.cancel(mut s)
        if descriptors(0) != base { fail("cancel leaked") }
        cancelled = watch(mut s, 1)
        if cancelled.ok { fail("cancelled slot") }
        net.close(mut s)
    }
    bound(mut s)?
    port = net.port(s)
    if port.ok { fail("watch returned a port") }
    net.close(mut s)
    if descriptors(0) != base { fail("close leaked") }
    print(ready())
    print(consume())
    print(finish())
}
""")
        out = self.run_cmd(ROOT / "vela", "run", "main.vel", "--native", "db.link")
        self.assertEqual(out.stdout, "1\n65\n1\n")


if __name__ == "__main__":
    unittest.main()
