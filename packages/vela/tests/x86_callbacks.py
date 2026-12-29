"""Cross the SysV register boundary in both directions for scoped callbacks."""
from pathlib import Path
import platform
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA


@unittest.skipUnless(sys.platform == "linux" and platform.machine() == "x86_64", "Linux x86-64")
class X86Callbacks(NativeCase):
    def checked(self, source):
        path = self.base / "callback.vel"
        path.write_text(source)
        self.run_cmd(VELA, "check", path, "--json")
        return path

    def test_retained_callback_and_library_exports(self):
        # The only reference to pipe is its address. Resolve the name even
        # when it collides with libc, then follow a recursive helper.
        path = self.checked("""
fn descend(n: u64) -> u64 {
    if n == 0 { return 7 }
    return 2 + descend(n - 1)
}
fn pipe(n: u64) -> u64 { return descend(n) }
fn dispatch(f: fn(u64) -> u64, n: u64) -> u64 { return f(n) }
fn unused() { print("unreachable-callback-marker") }
fn main() {
    input = arg(1)
    print(dispatch(pipe, input.len))
}
""")
        self.run_cmd(VELA, "asm", path, "-o", "symbols.s")
        asm = (self.base / "symbols.s").read_text()
        self.assertIn("vx_user.pipe:", asm)
        self.assertIn("vx_user.unused:", asm)
        self.run_cmd(VELA, "build", path, "-o", "program")
        program = self.base / "program"
        self.assertEqual(self.run_cmd(program, "abc").stdout, "13\n")
        self.assertNotIn(b"unreachable-callback-marker", program.read_bytes())

    def test_native_callbacks_across_result_boundary(self):
        path = self.checked("""
struct Pair { low: u64, high: u64 }
struct Triple { low: u64, high: u64, tag: u64 }
fn pairCall(cb: scoped fn(u64,u64,u64,u64,u64) -> Pair, n: u64) -> Pair {
    return cb(1,2,3,4,n)
}
fn tripleCall(cb: scoped fn(u64,u64,u64,u64,u64) -> Triple, n: u64) -> Triple {
    return cb(1,2,3,4,n)
}
fn forward(cb: fn(u64,u64,u64,u64,u64) -> Triple, n: u64) -> Triple {
    return tripleCall(cb, n)
}
""")
        self.run_cmd(VELA, "asm", path, "-o", "callback.s")
        # Six words fit in SysV registers. A three-word return consumes
        # the first argument register, moving the environment to the stack.
        (self.base / "caller.c").write_text("""
#include <stdint.h>
#include <assert.h>

typedef uint64_t W;
typedef struct { W x, y; } Pair;
typedef struct { W x, y, z; } Triple;

extern Pair pair(W, W, W) __asm__("vx_user.pairCall");
extern Triple triple(W, W, W) __asm__("vx_user.tripleCall");
extern Triple forward(W, W) __asm__("vx_user.forward");

static Pair first(W a, W b, W c, W d, W e, W env) {
    return (Pair){a + 10*b + 100*c + 1000*d + 10000*e, env};
}
static Triple plain(W a, W b, W c, W d, W e) {
    return (Triple){a + 10*b, c + 10*d, e};
}
static Triple captured(W a, W b, W c, W d, W e, W env) {
    return (Triple){a + 10*b + 100*c + 1000*d, e, env};
}
int main(void) {
    W high = UINT64_C(0xfedcba9876543210);
    Pair p = pair((W)first, high, 5);
    assert(p.x == 54321 && p.y == high);
    Triple t = triple((W)captured, high, 5);
    assert(t.x == 4321 && t.y == 5 && t.z == high);
    Triple u = forward((W)plain, high);
    assert(u.x == 21 && u.y == 43 && u.z == high);
}
""")
        self.run_cmd("cc", "-O2", "caller.c", "callback.s", "-o", "caller")
        self.run_cmd("./caller")

    def test_scoped_nine_word_result(self):
        path = self.checked("""
struct Row { a: u64, b: u64, c: u64, d: u64, e: u64, f: u64, g: u64, label: string }
fn named(a: u64, b: u64, c: u64, d: u64, e: u64) -> Result<Row> {
    return success(Row(a,b,c,d,e,6,7,"named"))
}
fn dispatch(next: scoped fn(u64,u64,u64,u64,u64) -> Result<Row>, n: u64) -> Result<Row> {
    row = next(1,2,3,4,n)?
    return success(row)
}
fn relay(cb: fn(u64,u64,u64,u64,u64) -> Result<Row>) -> Result<Row> {
    return dispatch(cb, 5)
}
fn show(row: Row) {
    print(row.label)
    print(row.a + 10*row.b + 100*row.c + 1000*row.d + 10000*row.e + 100000*row.f + 1000000*row.g)
}
fn main() {
    show(relay(named)?)
    show(dispatch(fn[](a,b,c,d,e) { return success(Row(e,d,c,b,a,8,9,"empty")) }, 5)?)
    prefix = "key " + arg(1)
    offset = 2
    row = dispatch(fn[prefix,offset](a,b,c,d,e) {
        return success(Row(a,b,c,d,e,offset,e + offset,prefix))
    }, 6)?
    prefix = "new " + arg(1)
    show(row)
    result = dispatch(fn[prefix](a,b,c,d,e) { return failure(prefix + text(e)) }, 7)
    print(result.error)
}
""")
        out = self.run_cmd(VELA, "run", path, "--", "A")
        self.assertEqual(out.stdout, "named\n7654321\nempty\n9812345\nkey A\n8264321\nnew A7\n")


if __name__ == "__main__":
    unittest.main(verbosity=2)
