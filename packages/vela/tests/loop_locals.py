"""A loop body's locals let go of their buffers before the next pass.

Every mode of PROGRAM reads one large file again and again, and may hold one
copy at a time. VALUES checks that everything still in use survives: outer
bindings, moved buffers, captures, borrowed views and nested loops. It runs
with a collection at every large allocation.
"""
import os
from pathlib import Path
import platform
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
MIB = 1 << 20
SIZE = 64 * MIB
PROGRAM = """struct Page { name: string, body: Blob }
enum Step { Plain, Skip, Stop }

fn open(path: string) -> Result<Page> {
    body = readBlob(path)?
    return success(Page(path, body))
}

fn check(data: Blob, i: u64) -> Result<u64> {
    if data.len != 67108864 || data[i] != 'v' || data[data.len - 1 - i] != 'v' {
        return failure("lost the data")
    }
    return success(1)
}

fn step(i: u64) -> Step { return Step(i % 3) }

fn run(mode: string, path: string) -> Result<u64> {
    n = 0
    if mode == "for" {
        for i in 0..6 {
            data = readBlob(path)?
            n = n + check(data, i)?
        }
    }
    if mode == "while" {
        while n < 6 {
            data = readBlob(path)?
            n = n + check(data, n)?
        }
    }
    if mode == "continue" {
        for i in 0..6 {
            data = readBlob(path)?
            n = n + check(data, i)?
            if data[i] == 'v' { continue }
            n = 100
        }
    }
    if mode == "break" {
        for i in 0..6 {
            while true {
                data = readBlob(path)?
                n = n + check(data, i)?
                if data[i] == 'v' { break }
            }
        }
    }
    if mode == "nested" {
        for i in 0..2 {
            label = text(i)
            for j in 0..3 {
                data = readBlob(path)?
                n = n + check(data, j)?
            }
            if label != text(i) { return failure("lost the label") }
        }
    }
    if mode == "block" {
        for i in 0..6 {
            if i < 7 {
                data = readBlob(path)?
                n = n + check(data, i)?
            } else { n = 100 }
        }
    }
    if mode == "match" {
        for i in 0..6 {
            match step(i) {
                Plain, Skip {
                    data = readBlob(path)?
                    n = n + check(data, i)?
                }
                Stop {
                    data = readBlob(path)?
                    n = n + check(data, i)?
                    continue
                }
            }
        }
    }
    if mode == "result" {
        for i in 0..6 {
            read = readBlob(path)
            if !read.ok { return failure(read.error) }
            n = n + check(read.value, i)?
        }
    }
    if mode == "struct" {
        for i in 0..6 {
            page = open(path)?
            n = n + check(page.body, i)?
        }
    }
    if mode == "text" {
        for i in 0..6 {
            words = readFile(path)?
            if words.len != 67108864 || words[i] != 'v' { return failure("lost the text") }
            n = n + 1
        }
    }
    if mode == "alias" {
        // The second name came from no call. Both die with the body.
        for i in 0..6 {
            data = readBlob(path)?
            other = data
            n = n + check(other, i)?
        }
    }
    return success(n)
}

fn main() { print(run(arg(1), arg(2))?) }
"""
VALUES = """struct Row { name: string, data: Blob }

// Enough large allocations to reuse whatever the collector believes dead.
fn churn(c: u64) -> u64 {
    total = 0
    for i in 0..40 {
        fresh = heap(262144)
        fresh[0] = c
        fresh[262143] = c
        total = total + fresh[i * 6553]
    }
    return total
}

fn filled(n: u64, c: u64) -> u8[] {
    out = heap(n)
    for i in 0..n { out[i] = c }
    return move out
}

fn sum(data: u8[]) -> u64 {
    churn('x')
    n = 0
    for c in data { n = n + c }
    return n
}

fn word(c: u64) -> string {
    out = ""
    for i in 0..3000 { out = out + text(c) }
    return out
}

fn same(s: string, c: u64) -> bool { return s == word(c) }

fn each(f: scoped fn(u64) -> bool) -> bool {
    good = true
    for i in 0..3 {
        churn('y')
        if !f(i) { good = false }
    }
    return good
}

fn find(limit: u64) -> string {
    for i in 0..limit {
        found = word(i)
        churn('z')
        if i == 3 { return found }
    }
    return ""
}

fn fill(n: u64) -> Result<Row> {
    for i in 0..n {
        data = filled(5000, 'r')
        row = Row(word(7), freeze(data))
        churn('q')
        if i == 2 { return success(row) }
    }
    return failure("no row")
}

fn say(name: string, good: bool) {
    if good { print("ok " + name) } else { print("bad " + name) }
}

fn main() {
    // An outer name keeps the value of an earlier pass.
    kept = ""
    for i in 0..4 {
        line = word(i)
        churn('a')
        if i == 1 { kept = line }
    }
    say("kept", same(kept, 1))

    // The right side reads the binding it replaces.
    good = true
    for i in 0..3 {
        line = text(0)
        for j in 0..2999 {
            line = line + text(0)
            if j % 1000 == 0 { churn('b') }
        }
        if !same(line, 0) { good = false }
    }
    say("joined", good)

    // So does a call given the old value, in an inner loop and a block.
    for i in 0..2 {
        line = word(5)
        for j in 0..2 {
            if j < 2 {
                line = slice(line, 0, line.len)?
                churn('c')
            }
        }
        if !same(line, 5) { good = false }
    }
    say("replaced", good)

    // Collections and structs own references of their own.
    words = stringVector(0)
    for i in 0..5 {
        line = word(i)
        push(mut words, line)
        churn('d')
    }
    for i in 0..5 { if !same(words[i], i) { good = false } }
    say("collected", good)

    last = Row("", freeze(filled(1, 0)))
    for i in 0..3 {
        data = filled(4000, 'e')
        row = Row(word(i), freeze(data))
        last = row
        churn('f')
    }
    body = last.data
    say("struct", same(last.name, 2) && body.len == 4000 && body[3999] == 'e')

    // A closure reads a local of the running pass, several times.
    for i in 0..3 {
        line = word(i)
        if !each(fn[line, i](n) {
            for k in 0..2 {
                inner = word(i + k)
                churn('g')
                if !same(inner, i + k) { return false }
            }
            return same(line, i)
        }) { good = false }
        if !same(line, i) { good = false }
    }
    say("closure", good)

    // A borrowed view is read while the callee allocates.
    for i in 0..3 {
        data = filled(3000, i + 1)
        for j in 0..2 {
            if sum(view(data, 1000, 1000)) != 1000 * (i + 1) { good = false }
            scratch = filled(70000, 9)
            if scratch[69999] != 9 { break }
            if j == 0 { continue }
        }
        if sum(data) != 3000 * (i + 1) { good = false }
    }
    say("view", good)

    // Leaving an inner loop keeps what the outer body declared.
    for i in 0..3 {
        data = filled(5000, 'h')
        line = word(i)
        seen = 0
        for c in data {
            extra = text(c)
            seen = seen + 1
            if seen == 4 { continue }
            if seen == 6 { break }
            if extra != "104" { good = false }
        }
        churn('i')
        while true {
            extra = word(i)
            if extra == line { break }
            good = false
            break
        }
        churn('j')
        if !same(line, i) || data[4999] != 'h' || seen != 6 { good = false }
    }
    say("left", good)

    // The moved buffer lives on under its new name.
    for i in 0..3 {
        data = filled(200000, 'k')
        owner = move data
        churn('l')
        for mut c in owner { c = c + 1 }
        churn('m')
        if owner[0] != 'l' || owner[199999] != 'l' { good = false }
    }
    say("moved", good)

    say("returned", same(find(9), 3))
    row = fill(5)?
    churn('n')
    body = row.data
    say("propagated", same(row.name, 7) && body.len == 5000 && body[0] == 'r')
}
"""
# Loops that own nothing keep their exact code. The literal zero of these
# functions is movz, so a cleared local is the only possible mov, apart
# from the hidden index of a loop over a sequence.
QUIET = """fn total(words: stringVector, data: u8[], name: string) -> u64 {
    n = 0
    for i in 0..words.len {
        word = words[i]
        other = name
        tag = "n" + text(i)  // stays on the stack
        n = n + word.len + other.len + tag.len
    }
    for c in data {
        half = c / 2
        twice = half * 2
        n = n + twice
    }
    once = text(n)
    while n > once.len {
        size = n >> 1
        n = size
    }
    return n
}

fn busy(path: string) -> u64 {
    n = 0
    for i in 0..3 {
        name = path + "!"
        if i == 1 { continue }
        n = n + name.len
    }
    return n
}

fn main() {
    words = stringVector(0)
    push(mut words, arg(1))
    data = heap(8)
    print(total(words, data, arg(1)) + busy(arg(1)))
}
"""


@unittest.skipUnless(platform.system() == "Darwin" and platform.machine() == "arm64",
                     "needs the native Mac compiler")
class LoopLocals(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.folder = Path(folder.name)

    def build(self, name, source):
        path = self.folder / f"{name}.vel"
        path.write_text(source)
        subprocess.run([ROOT / "vela", "build", path, "-o", self.folder / name], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return self.folder / name

    def test_one_buffer_at_a_time(self):
        program = self.build("program", PROGRAM)
        data = self.folder / "data"
        with data.open("wb") as file:
            for _ in range(SIZE // MIB): file.write(b"v" * MIB)
        modes = re.findall(r'mode == "(\w+)"', PROGRAM)
        self.assertEqual(len(modes), 11)
        for mode in modes:
            with self.subTest(mode=mode):
                child = subprocess.Popen([program, mode, data], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                out = child.stdout.read()
                child.stdout.close()
                _, status, usage = os.wait4(child.pid, 0)
                child.returncode = os.waitstatus_to_exitcode(status)
                self.assertEqual((child.returncode, out), (0, b"6\n"))
                self.assertLess(usage.ru_maxrss, SIZE * 3 // 2)

    def test_live_values_survive(self):
        out = subprocess.run([self.build("values", VALUES)], capture_output=True, text=True, timeout=120)
        self.assertEqual((out.returncode, out.stderr), (0, ""))
        names = re.findall(r'say\("(\w+)"', VALUES)
        self.assertEqual(out.stdout.splitlines(), [f"ok {name}" for name in names])

    def test_other_loops_are_unchanged(self):
        path = self.folder / "quiet.vel"
        path.write_text(QUIET)
        code = subprocess.run([ROOT / "vela", "asm", path], check=True, capture_output=True, text=True).stdout
        bodies = {name: body for name, body in re.findall(r"^user_9600_(\w+):\n(.*?)^ret$", code, re.M | re.S)}
        self.assertEqual(bodies["total"].count("mov x0, #0\n"), 1)
        # Once for continue and once for the end of the body.
        self.assertEqual(bodies["busy"].count("mov x0, #0\n"), 2)


    def test_dictionary_keys_keep_their_batched_loop(self):
        # A dictionary owns its keys. Clearing a copy would only hide the loop.
        path = self.folder / "keys.vel"
        path.write_text("""fn main() {
    keys = dict()
    ids = dict(128)
    for i in 0..103 { keys["item" + text(i)] = i }
    for i in 0..keys.len {
        key = keyAt(keys, i)
        ids[key] = i
    }
    print(ids["item102"])
}
""")
        run = subprocess.run([ROOT / "vela", "asm", path], capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertRegex(run.stdout, r"bl \S*vc_index_range\b")


if __name__ == "__main__":
    unittest.main()
