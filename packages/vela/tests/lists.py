"""Owned strings, checked collection mutations and native sorting."""
import json
from pathlib import Path
import random
import re
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA
from lifetimes import HARNESS


class Lists(NativeCase):
    def test_medium_sort_skew_and_full_width(self):
        # Exercise all partition boundaries plus a highly skewed high digit.
        program = """
            fn check(n: u64, shift: u64) {
                state = 17
                data = array(n)
                for i in 0..n {
                    state = state * 6364136223846793005 + 1442695040888963407
                    data[i] = state >> shift
                }
                sort(mut data)
                for x in data { print(x) }
            }
            fn main() {
        """
        expected = []
        for n in (513, 1024, 1025, 2048, 2049, 4096, 4097, 8192, 8193):
            for shift in (0, 56):
                state, values = 17, []
                program += f"check({n}, {shift})\n"
                for _ in range(n):
                    state = (state * 6364136223846793005 + 1442695040888963407) % (1 << 64)
                    values.append(state >> shift)
                expected.extend(sorted(values))
        exe = self.build(program + "}")
        self.assertEqual(list(map(int, self.run_cmd(exe).stdout.split())), expected)

    def test_numeric_order(self):
        src = """
fn check(n: u64, seed: u64, mask: u64) {
    a = array(n)
    v = vector()
    b = byteVector()
    state = seed
    for i in 0..n {
        state = state * 6364136223846793005 + 1442695040888963407
        a[i] = state & mask
        push(mut v, a[i])
        push(mut b, a[i] & 255)
    }
    sort(mut v)
    sort(mut a)
    sort(mut a)
    sort(mut b)
    for i in 0..n {
        if a[i] != v[i] { fail("mismatch") }
        print(a[i])
        print(b[i])
    }
    clear(mut v)
    push(mut v, 3)
    print(pop(mut v))
}
fn main() {
    bytesIn = [255, 0, 255, 10, 128]
    sort(mut bytesIn)
    for x in bytesIn { print(x) }
"""
        expected = [0, 10, 128, 255, 255]
        full = (1 << 64) - 1
        for n in (0, 1, 2, 7, 64, 65, 95, 96, 97, 257, 512, 513, 1024, 4097, 65537):
            for mask in ([full] if n > 1024 else [0, 255, 0x80000000000000ff, 0xff0000ff0000ff00, full]):
                src += f"    check({n}, {full}, {mask})\n"
                values, state = [], full
                for _ in range(n):
                    state = (state * 6364136223846793005 + 1442695040888963407) & full
                    values.append(state & mask)
                for value, byte in zip(sorted(values), sorted(v & 255 for v in values)):
                    expected.extend((value, byte))
                expected.append(3)
        exe = self.build(src + "}")
        self.assertEqual(list(map(int, self.run_cmd(exe).stdout.split())), expected)

    def test_string_order_and_cloning(self):
        rng = random.Random(499)
        items = ["", "Å", "Å", "🌋", "abc", "ab", "Azores"] + [
            "".join(rng.choices("éabc😀x", k=rng.randrange(64))) for _ in range(300)]
        calls = "\n".join(f'push(mut v, "{s}")' for s in items)
        exe = self.build("""
fn order(mut v: stringVector) { sort(mut v) }
fn main() {
    v = stringVector()
    order(mut v)
    print(joinText(v, ","))
    IMPORT
    copy = stringVector(v)
    order(mut copy)
    print(joinText(copy, "|"))
    clear(mut copy)
    print(joinText(v, "|"))
    print("a" < "ab")
    print("ç" >= "x")
    print("b" <= "b")
    print("b" > "b")
}
""".replace("IMPORT", calls))
        self.assertEqual(self.run_cmd(exe).stdout.splitlines(),
                         ["", "|".join(sorted(items)), "|".join(items), "true", "true", "true", "false"])

    def test_prefix_order_boundaries(self):
        # Exercise the merge threshold, shorter prefixes, byte positions
        # inside UTF-8 characters, and long equal-prefix fallback ranges.
        exe = self.build("""
fn main() {
    items = stringVector()
    i = 1
    while arg(i) != "STOP" {
        push(mut items, arg(i))
        i = i + 1
    }
    sort(mut items)
    print(joinText(items, "|"))
}
""")
        rng = random.Random(305)
        for size in (1, 16, 17, 63, 64, 65, 256, 511):
            for prefix in ("", "a" * 5, "a" * 7, "a" * 8, "🟦ç", "long prefix 🌊 "):
                values = [prefix + rng.choice(["", "a", "ab", "Ö", "🟡", "🟢", str(rng.randrange(10000))])
                          for _ in range(size)]
                got = self.run_cmd(exe, *values, "STOP").stdout
                self.assertEqual(got, "|".join(sorted(values)) + "\n", (size, prefix))

    def test_string_lifetimes(self):
        # Protect released pages, including vector storage that moved during growth.
        src = """
fn take(mut names: stringVector) -> string {
    clear(mut names)
    return "!"
}
fn build(n: u64) -> Result {
    names = stringVector(1)
    for i in 0..n { push(mut names, "name" + text(i)) }
    push(mut names, names[0])
    names[0] = pop(mut names)
    names[0] = names[0]
    copy = stringVector(names)
    clear(mut names)
    picked = copy[0] + take(mut copy)
    push(mut names, picked)
    one = joinText(names, "|")
    taken = pop(mut names)
    push(mut names, one)
    for s in names {
        if s != taken { return failure("wrong slot") }
        return success(s)
    }
    return failure("missing")
}
fn trial(n: u64) {
    value = build(n)
    print(value.value)
}
"""
        (self.base / "trial.vel").write_text(src)
        asm = self.run_cmd(VELA, "asm", "trial.vel").stdout
        for name in ("malloc", "calloc", "free", "realloc"):
            asm = re.sub(rf"\b_{name}\b", "_track_" + name, asm)
        (self.base / "trial.s").write_text(asm)
        (self.base / "guard.c").write_text(HARNESS + """
void *track_realloc(void *ptr, size_t n) {
    void *next = track_malloc(n);
    if (!ptr) return next;
    for (int i = 0; i < count; ++i) {
        if (blocks[i].ptr != ptr) continue;
        memcpy(next, ptr, n < blocks[i].size ? n : blocks[i].size);
        track_free(ptr);
        return next;
    }
    fail("unknown storage");
    return NULL;
}
""")
        self.run_cmd("clang", "guard.c", "trial.s", "-o", "trial")
        self.assertEqual(self.run_cmd("./trial", "160", "0").stdout, "name0!\n")

    def test_text_chains_and_append(self):
        exe = self.build("""
fn maybe(bad: bool) -> Result {
    if bad { return failure("early") }
    return success("d")
}
fn pack(bad: bool) -> Result {
    line = "a" + "b" + "c" + maybe(bad)? + "e" + "f" + "g" + "h" + "i"
    return success(line)
}
fn main() {
    failed = pack(true)
    print(failed.error)
    print(pack(false)?)
    buf = byteVector()
    push(mut buf, "x")
    for i in 0..257 { push(mut buf, "abcdefgh") }
    push(mut buf, arg(1))
    push(mut buf, "")
    for b in buf { print(b) }
    clear(mut buf)
    print(buf.len)
}
""")
        self.assertIn("bl _vx_concat_many", self.run_cmd(VELA, "asm", "example.vel").stdout)
        lines = self.run_cmd(exe, "São").stdout.splitlines()
        self.assertEqual(lines[:2], ["early", "abcdefghi"])
        self.assertEqual(bytes(map(int, lines[2:])), ("x" + "abcdefgh"*257 + "São").encode() + b"\0")

    def test_literal_runs_observe_checked_boundaries(self):
        # Exercise the bulk stores, the exact threshold and remainder, an
        # unaligned initial byte and a bound changed inside the observer.
        programs, expected = [], []
        for width in (1, 2, 3, 5, 8, 9, 15, 16, 17, 47):
            token = ("é" + "k"*(width-2)) if width > 1 else "k"
            for steps in (0, 3, 23):
                limit = width * 5 + 1
                suffix = len(programs)
                programs.append(f"""
fn sample{suffix}(mut v: byteVector, start: u64, stop: u64) {{
    bound = stop
    push(mut v, "!")
    for i in start..bound {{
        push(mut v, "{token}")
        if v.len == {limit} {{
            print(i)
            bound = 0
            clear(mut v)
            push(mut v, "!")
        }}
    }}
    for b in v {{ print(b) }}
    clear(mut v)
}}
""")
                expected.extend(range(11, 7+steps, 5))
                expected.extend(("!" + token*(steps % 5)).encode())
        calls = "\n".join(f"sample{i}(mut v, 7, {7 + (0, 3, 23)[i%3]})"
                            for i in range(len(programs)))
        exe = self.build("\n".join(programs) + f"""
fn main() {{
    v = byteVector(11)
    {calls}
    for i in 0..15 {{
        push(mut v, "xyz")
        if v.len == 11 {{ fail("unaligned threshold") }}
    }}
    for b in v {{ print(b) }}
}}
""")
        expected.extend(b"xyz"*15)
        asm = self.run_cmd(VELA, "asm", "example.vel").stdout
        self.assertIn("bl _vx_vector_repeat", asm)
        self.assertEqual(list(map(int, self.run_cmd(exe).stdout.splitlines())), expected)

    def test_literal_fallback(self):
        exe = self.build("""
fn main() {
    v = byteVector()
    for i in 0..8 {
        push(mut v, "abcdefgh")
        if v.len == 24 { clear(mut v) } else { print(i) }
    }
    for i in 0..3 {
        push(mut v, "a")
        print(v.len)
    }
}
""")
        asm = self.run_cmd(VELA, "asm", "example.vel").stdout
        self.assertNotIn("bl _vx_vector_repeat", asm)
        self.assertEqual(self.run_cmd(exe).stdout.splitlines(), list("013467") + ["17", "18", "19"])

    def test_scoped_join_and_owned_fallback(self):
        src = """
fn escape(parts: stringVector) -> string {
    value = joinText(parts, "|")
    return value
}
fn show(mut parts: stringVector) {
    value = joinText(parts, "|")
    clear(mut parts)
    print(value)
    print(value.len)
}
fn main() {
    parts = stringVector()
    show(mut parts)
    push(mut parts, "one" + arg(1))
    show(mut parts)
    for i in 1..13 {
        for j in 0..i { push(mut parts, "1234567890") }
        show(mut parts)
    }
    push(mut parts, "é")
    push(mut parts, "🌊")
    result = escape(parts)
    clear(mut parts)
    print(result)
}
"""
        exe = self.build(src)
        asm = self.run_cmd(VELA, "asm", "example.vel").stdout
        self.assertIn("bl _vx_strings_join_into", asm.split("_show:", 1)[1].split("    ret", 1)[0])
        self.assertNotIn("bl _vx_strings_join_into", asm.split("_escape:", 1)[1].split("    ret", 1)[0])
        expected = ["", "0", "one!", "4"]
        for n in range(1, 13):
            data = "|".join(["1234567890"] * n)
            expected.extend([data, str(len(data))])
        self.assertEqual(self.run_cmd(exe, "!").stdout.splitlines(), expected + ["é|🌊"])

    def test_rejected_mutations(self):
        for body, code in [
            ("sort(v)", "borrow_mode"),
            ("for s in v { clear(mut v) }", "read_only"),
            ("for s in v { sort(mut v) }", "read_only"),
            ("for mut s in v { s = \"abc\" }", "read_only"),
            ("push(mut v, 4)", "type_mismatch"),
            ("v[0] = 4", "type_mismatch"),
            ("x = move v\nprint(v.len)", "use_after_move"),
            ("n = vector()\nprint(joinText(n, \"|\"))", "type_mismatch"),
            ("a = array(7)\nfor x in a { sort(mut a) }", "read_only"),
        ]:
            with self.subTest(body=body):
                (self.base / "bad.vel").write_text("fn main() {\nv = stringVector()\n" + body + "\n}")
                diag = self.run_cmd(VELA, "check", "bad.vel", "--json", status=1)
                self.assertEqual(json.loads(diag.stdout)["code"], code)
        for body in ("print(v[1])", "v[0] = pop(mut v)", "clear(mut v)\npop(mut v)"):
            exe = self.build('fn main() {\nv = stringVector()\npush(mut v, "a")\n' + body + "\n}")
            self.assertIn("vector", self.run_cmd(exe, status=70).stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
