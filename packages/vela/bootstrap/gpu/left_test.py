"""Check which kernels of a batch look for a fault before they start.

    python3 -B packages/vela/bootstrap/gpu/left_test.py

After a fault the later kernels of a batch still run and may find elements that
the failed one should have replaced. Their results are discarded, but an old
element that decides how long a loop runs could keep the GPU busy for minutes.
Such a kernel has to return at once. A kernel whose time no element can change
does not look, because even a plain read costs something in a small kernel.
Nothing here needs a GPU. batch_test.py runs the same forms on the device.
"""
import re
import unittest

from plan_test import Case

FUNCTIONS = """fn turns(limit: u64) -> u64 {
    t = 1
    for j in 0..limit { t = t * 3 + j }
    return t
}
fn early(limit: u64) -> u64 {
    t = 1
    for j in 0..1000000 {
        if j >= limit { return t }
        t = t * 3 + j
    }
    return t
}
fn through(limit: u64) -> u64 { return early(limit) + 1 }
fn plain(x: u64) -> u64 { return x * 3 }
fn halving(x: u64) -> u64 {
    k = x
    while k > 9 { k = k - 1 }
    return k
}
"""
# The body of a loop in a batch, where an earlier loop changes c.
LOOKS = {
    "limit": "for j in 0..c[i] { t = t * 3 + j }",
    "start": "for j in c[i]..1000000 { t = t * 3 + j }",
    "local limit": "k = c[i] + 1\n for j in 0..k { t = t * 3 + j }",
    "changed local": "k = 3\n if c[i] > 5 { k = 1000000 }\n for j in 0..k { t = t * 3 + j }",
    "while": "k = c[i]\n while k > 0 { k = k - 1\n t = t * 3 }",
    "break": "for j in 0..1000000 { if j >= c[i] { break }\n t = t * 3 + j }",
    "break in a while": "k = 0\n while k < 1000000 { if k > c[i] { break }\n k = k + 1\n t = t * 3 }",
    "break by a local": "k = c[i]\n for j in 0..1000000 { if j >= k { break }\n t = t * 3 + j }",
    "break by the result": "for j in 0..1000000 { if t > 1000 { break }\n t = t * 3 + c[i] }",
    "branch": "if c[i] > 5 { for j in 0..1000000 { t = t * 3 + j } }",
    "other branch": "if c[i] < 5 { t = 3 } else { for j in 0..1000000 { t = t * 3 + j } }",
    "branch in a branch": "if n > 3 { if c[i] > 5 { for j in 0..1000000 { t = t * 3 + j } } }",
    "else if": "if n > 3 { t = 3 } else if c[i] > 5 { for j in 0..1000000 { t = t * 3 + j } }",
    "continue before a loop": "if c[i] < 5 { continue }\n for j in 0..1000000 { t = t * 3 + j }",
    "continue in a loop": "for j in 0..1000 { if j >= c[i] { continue }\n for k in 0..1000 { t = t * 3 + k } }",
    "continue in a while": "k = 9\n while k > 0 { k = k - 1\n if k > c[i] { continue }\n t = t * 3 }",
    "limit in a function": "t = turns(c[i])",
    "early return": "t = early(c[i])",
    "function in a function": "t = through(c[i])",
    "return after a while": "t = halving(c[i])",
    "right side of and": "if c[i] > 5 && early(7) > 3 { t = 4 }",
    "function as limit": "for j in 0..plain(c[i]) { t = t * 3 + j }",
    "branch in an array loop": "for x in few { if x > c[i] { for j in 0..1000000 { t = t * 3 + j } } }",
}
DOES_NOT = {
    "no loop": "t = c[i] * 3",
    "branch without a loop": "if c[i] > 5 { t = 3 } else { t = c[i] }",
    "continue without a loop": "if c[i] < 5 { continue }\n t = 4",
    "fixed limit": "for j in 0..8 { t = t * 3 + c[i] }",
    "argument as limit": "for j in 0..n { t = t * 3 + c[i] }",
    "length as limit": "for j in 0..few.len { t = t * 3 + few[j] * c[i] }",
    "array loop": "for x in few { t = t * 3 + x * c[i] }",
    "function without a loop": "t = plain(c[i])",
    "branch on an argument": "if n > 5 { for j in 0..8 { t = t * 3 + c[i] } }",
}
LOOP = """fn work{k}(mut c: u64[], mut out: u64[], few: u64[], n: u64, steps: u64) {{
    for step in 0..steps {{
        for i in 0..c.len {{ c[i] = c[i] / (few[0] + 1) }}
        for i in 0..out.len {{
            t = out[i]
            {body}
            out[i] = t
        }}
    }}
}}
"""
KERNEL = re.compile(rb'"kernel void (.*?)"}', re.S)


class Left(Case):
    def test_kernels_that_an_old_element_could_keep_busy(self):
        forms = {**LOOKS, **DOES_NOT}
        source = FUNCTIONS + "".join(LOOP.format(k=k, body=body) for k, body in enumerate(forms.values()))
        plan = self.plan(source + "fn main() { print(1) }\n")
        kernels = [text for text in KERNEL.findall(plan.assembly) if b"v_out[" in text]
        self.assertEqual(len(kernels), len(forms))
        for name, text in zip(forms, kernels):
            with self.subTest(name):
                self.assertEqual(b"if (*(const device uint *)fault != 0) return;" in text, name in LOOKS)

    def test_a_loop_outside_a_batch(self):
        # The bridge clears the word before each kernel that runs alone. Only
        # one whose threads may use up their budget, see budget.vel, still
        # looks at it, so that the next threads do not do the same.
        for body, looks in {"if c[i] > 3 { for j in 0..3 { t = t * 3 + j } }": False, "for j in 0..c[i] { t = t * 3 + j }": True, "while t < c[i] { t = t * 3 }": True}.items():
            with self.subTest(body):
                plan = self.plan("fn work(c: u64[], mut out: u64[]) {\n    for i in 0..out.len {\n        t = 1\n        " + body +
                                 "\n        out[i] = t\n    }\n}\nfn main() { print(1) }\n")
                self.assertEqual(len(KERNEL.findall(plan.assembly)), 1)
                self.assertEqual(b"device uint *)fault" in plan.assembly, looks)

    def test_a_chain_of_names_takes_no_time(self):
        # Following each name to both of its parts would take 2^60 steps.
        chain = "v0 = i + few.len\n" + "".join(f"            v{k} = v{k-1} + v{k-1}\n" for k in range(1, 61))
        for body in ("for j in 0..v60 & 3 { t = t * 3 + j }", "for j in v60 & 3..4 { t = t * 3 + j }", "if v60 > 3 { for j in 0..3 { t = t * 3 + j } }"):
            with self.subTest(body):
                plan = self.plan(FUNCTIONS + LOOP.format(k=0, body=chain + "            " + body) + "fn main() { print(1) }\n")
                self.assertEqual(len(KERNEL.findall(plan.assembly)), 2)


if __name__ == "__main__":
    unittest.main()
