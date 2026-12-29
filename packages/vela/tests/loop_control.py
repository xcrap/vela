"""break and continue: results, nested targets, cleanup on every exit and diagnostics."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lifetimes import guarded_executable  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
VELA = ROOT / "vela"

# Each function has a straightforward Python reference below. The shapes
# resemble loops that the optimizer rewrites, so a jump that leaves the
# body must keep the ordinary loop.
PROGRAM = """
fn skipSum(n: u64, skip: u64, stop: u64) -> u64 {
    total = 0
    for i in 0..n {
        if i == skip { continue }
        if i == stop { break }
        total = total + i
    }
    return total
}

fn offsetSum(from: u64, to: u64) -> u64 {
    total = 0
    for i in from..to {
        if i & 1 == 1 { continue }
        total = total + i * 3
    }
    return total
}

fn untilZero(data: u8[]) -> u64 {
    count = 0
    for b in data {
        if b == 0 { break }
        count = count + 1
    }
    return count
}

fn countOdd(data: u8[]) -> u64 {
    count = 0
    for b in data {
        if b & 1 == 0 { continue }
        count = count + 1
    }
    return count
}

fn bumpUntil(mut data: u8[], limit: u64) {
    for mut b in data {
        if b == 9 { continue }
        if b > limit { break }
        b = b + 1
    }
}

fn collatz(start: u64) -> u64 {
    n = start
    steps = 0
    while true {
        if n == 1 { break }
        steps = steps + 1
        if n & 1 == 0 {
            n = n / 2
            continue
        }
        n = 3 * n + 1
    }
    return steps
}

fn pairs(n: u64) -> u64 {
    hits = 0
    for a in 0..n {
        if a == 4 { continue }
        for b in 0..n {
            if b > a { break }
            if b == 1 { continue }
            j = 0
            while j < 10 {
                j = j + 1
                if j == b { break }
                if j & 1 == 1 { continue }
                hits = hits + 1
            }
        }
        if a == 7 { break }
    }
    return hits
}

fn firstSpace(s: string) -> u64 {
    at = 0
    for c in s {
        if c == ' ' { break }
        at = at + 1
    }
    return at
}

fn vectorSum(n: u64) -> u64 {
    v = vector()
    for i in 0..n { push(mut v, i * i) }
    total = 0
    for x in v {
        if x % 3 == 0 { continue }
        if x > 200 { break }
        total = total + x
    }
    return total
}

fn shrinking(n: u64) -> u64 {
    limit = n
    count = 0
    for i in 0..limit {
        limit = 0
        if i == 2 { continue }
        count = count + 1
    }
    return count
}

fn found(n: u64, want: u64) -> bool {
    for i in 0..n {
        if i == want { return true }
        if i & 3 == 0 { continue }
    }
    return false
}

fn emptyRange(n: u64) -> u64 {
    total = 7
    for i in n..n {
        total = total + i
        break
    }
    for i in 0..n {
        continue
    }
    return total
}

fn main() {
    sizes = [0, 1, 5, 20]
    skips = [0, 3, 30]
    for n in sizes {
        for k in skips {
            print(skipSum(n, k, 12))
        }
    }
    print(offsetSum(3, 3))
    print(offsetSum(5, 17))
    data = [4, 7, 0, 9, 3]
    print(untilZero(data))
    print(countOdd(data))
    empty = heap(0)
    print(untilZero(empty))
    bump = [1, 9, 2, 8, 0]
    bumpUntil(mut bump, 5)
    print(bump[0] + bump[1] * 10 + bump[2] * 100 + bump[3] * 1000 + bump[4] * 10000)
    print(collatz(27))
    print(pairs(10))
    print(firstSpace("São Jorge"))
    print(firstSpace(""))
    print(vectorSum(30))
    print(shrinking(5))
    print(found(10, 6))
    print(found(10, 12))
    print(emptyRange(4))
}
"""


def skip_sum(n, skip, stop):
    total = 0
    for i in range(n):
        if i == skip:
            continue
        if i == stop:
            break
        total += i
    return total


def collatz(n):
    steps = 0
    while n != 1:
        steps += 1
        n = n // 2 if n % 2 == 0 else 3 * n + 1
    return steps


def pairs(n):
    hits = 0
    for a in range(n):
        if a == 4:
            continue
        for b in range(n):
            if b > a:
                break
            if b == 1:
                continue
            j = 0
            while j < 10:
                j += 1
                if j == b:
                    break
                if j & 1:
                    continue
                hits += 1
        if a == 7:
            break
    return hits


def vector_sum(n):
    total = 0
    for x in (i * i for i in range(n)):
        if x % 3 == 0:
            continue
        if x > 200:
            break
        total += x
    return total


def expected():
    rows = [skip_sum(n, k, 12) for n in (0, 1, 5, 20) for k in (0, 3, 30)]
    rows += [0, sum(i * 3 for i in range(5, 17) if i % 2 == 0)]
    rows += [2, 3, 0]
    bump = [2, 9, 3, 8, 0]  # 8 > 5 stops before the last element
    rows.append(bump[0] + bump[1] * 10 + bump[2] * 100 + bump[3] * 1000 + bump[4] * 10000)
    rows += [collatz(27), pairs(10), 4, 0, vector_sum(30), 4, "true", "false", 7]
    return "".join(f"{row}\n" for row in rows)


# Every exit path releases text, buffers and checked results declared since
# the loop body began. The guarded allocator fails on leaks or reuse.
LIFETIMES = """
fn maybe(n: u64) -> Result {
    if n & 1 == 0 { return failure("even " + text(n)) }
    return success("odd " + text(n))
}

fn trial(which: u64) {
    if which == 0 {
        for i in 0..24 {
            label = "item " + text(i)
            scratch = heap(8)
            scratch[0] = i
            if i % 3 == 0 { continue }
            r = maybe(i)
            if i == 19 { break }
            if r.ok { print(label + " " + r.value) }
        }
    }
    if which == 1 {
        n = 0
        kept = "start"
        while n < 30 {
            n = n + 1
            outer = "outer " + text(n)
            if n % 4 == 0 { continue }
            for j in 0..n {
                inner = heap(4)
                word = outer + text(j)
                if j == 2 { break }
                if j == 1 { continue }
                kept = word
            }
            if n == 13 { break }
        }
        print(kept)
    }
    if which == 2 {
        words = stringVector()
        for i in 0..6 { push(mut words, "w" + text(i)) }
        total = 0
        for w in words {
            copy = w + "!"
            if w == "w2" { continue }
            if w == "w4" { break }
            total = total + copy.len
        }
        print(total)
    }
}
"""


class LoopControl(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        (ROOT / ".build").mkdir(exist_ok=True)
        temp = tempfile.TemporaryDirectory(prefix="loop-control-", dir=ROOT / ".build")
        cls.addClassCleanup(temp.cleanup)
        cls.base = Path(temp.name)

    def write(self, name, source):
        path = self.base / name
        path.write_text(source, encoding="utf-8")
        return path

    def check(self, source):
        path = self.write("check.vel", source)
        proc = subprocess.run([VELA, "check", path, "--json"], capture_output=True, text=True,
                              timeout=60)
        return json.loads(proc.stdout)

    def test_results_match_reference(self):
        path = self.write("main.vel", PROGRAM)
        proc = subprocess.run([VELA, "run", path], capture_output=True, text=True, timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout, expected())

    def test_every_exit_releases_its_scope(self):
        base = self.base / "lifetimes"
        base.mkdir()
        (base / "trial.vel").write_text(LIFETIMES, encoding="utf-8")
        exe = guarded_executable(base)
        outputs = {
            0: "".join(f"item {i} odd {i}\n" for i in range(1, 19, 2) if i % 3),
            1: "outer 130\n",
            2: "9\n",
        }
        for which, want in outputs.items():
            proc = subprocess.run([exe, str(which), "0"], capture_output=True, text=True, timeout=10)
            self.assertEqual(proc.returncode, 0, (which, proc.stdout, proc.stderr))
            self.assertEqual(proc.stdout, want, which)
            counts = json.loads(proc.stderr)
            self.assertLessEqual(counts["peak"], 8, f"case {which} accumulated allocations")

    def test_outside_a_loop(self):
        for source, line, column in (
            ("fn main() {\n    break\n}\n", 2, 5),
            ("fn main() {\n    if true { continue }\n}\n", 2, 15),
            # A closure body is a separate function, even inside a loop.
            ("fn apply(f: scoped fn(u64), x: u64) {\n    f(x)\n}\n\nfn main() {\n    for i in 0..3 {\n"
             "        apply(fn[](x) {\n            break\n        }, i)\n    }\n}\n", 8, 13),
        ):
            result = self.check(source)
            self.assertFalse(result["ok"], source)
            codes = [(d["code"], d["line"], d["column"]) for d in result["diagnostics"]]
            self.assertIn(("outside_loop", line, column), codes, (source, result))

    def test_statements_after_a_jump(self):
        result = self.check("fn main() {\n    while true {\n        break\n        print(1)\n    }\n}\n")
        self.assertEqual(result["code"], "unreachable")
        self.assertEqual((result["line"], result["column"]), (4, 9))
        self.assertIn("after break", result["message"])

    def test_reserved_words(self):
        for word in ("break", "continue"):
            result = self.check(f"fn main() {{\n    {word} = 1\n}}\n")
            self.assertFalse(result["ok"], word)
        self.assertTrue(self.check("fn main() {\n    breaker = 1\n    print(breaker)\n}\n")["ok"])


if __name__ == "__main__":
    unittest.main()
