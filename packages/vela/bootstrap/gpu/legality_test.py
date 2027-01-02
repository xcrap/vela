"""Loops that tempt the planner into a mistake, compared with the ordinary build.

    python3 -B packages/vela/bootstrap/gpu/legality_test.py
    python3 -B packages/vela/bootstrap/gpu/legality_test.py Hard.test_ranges

Each entry is a valid Vela loop that looks like one the device may run, or one
that it may run only for some arguments. Most come from a bug planted in the
planner or in the shader that no other test noticed.

Two iterations that store to one element often leave the same value on the
device as on the CPU, because the threads of a SIMD group store in order. So a
loop that must be refused here updates the element from its old value.
"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

from metal import environment, needs_device

ROOT = Path(__file__).resolve().parents[4]
RUNTIME = re.compile(r"^vela-gpu: .*\n?", re.M)
HUGE = 2**64
SIZE = 400  # elements of every array

TOP = """
const limit = 7

struct Gain { times: u32
    plus: f32
    shift: u64 }

fn halved(x: u64) -> u64 {
    t = x
    while t > 9 {
        t = t / 2
        if t % 5 == 0 { return t + 1 }
    }
    for j in 0..3 {
        if j == 1 { continue }
        t = t * 3 + j
    }
    return t
}

fn found(start: u64, count: u64, at: u64) -> u64 {
    t = start
    for j in 0..count {
        if j == at { return t * 3 + j }
        t = t * 31 + j
    }
    return t
}

fn low(x: u32) -> u64 { return u64(x & u32(255)) }

fn scaled(x: u32) -> u64 {
    t = u64(x >> 9 & u32(4095))
    return t * 1000 + 3
}

fn scattered(x: u64) -> u64 { return (x + 1) * 11400714819323198485 }

fn oneOfTwo(x: u64) -> u64 {
    if x & 1 == 0 { return x & 255 }
    return x * 11400714819323198485
}

fn quotient(x: u32, d: u64) -> u32 { return u32(u64(x) / d) }

fn signed(x: i64) -> u64 {
    if x < 0 { return u64(-x) * 2 }
    return u64(x >> 1)
}

fn either(first: bool, x: f32, y: f32) -> f32 {
    if first { return x }
    return y
}

fn raise(x: f32) -> f32 {
    y = x
    for j in 0..2 { y = y * x }
    return y
}

fn scale(mut a: u32[], k: u32) { for i in 0..a.len { a[i] = a[i] * k + u32(1) } }

fn add(a: u32[], mut c: u32[]) {
    if a.len != c.len { fail("lengths differ") }
    for i in 0..a.len { c[i] = c[i] + a[i] * u32(3) }
}

fn spread(mut a: u32[], k: u64) { for i in 0..90 { a[i * k] = a[i * k] * u32(3) + u32(i) } }

fn leave(mut a: u32[], step: u64) {
    if step % 3 == 1 { return }
    for i in 0..a.len { a[i] = a[i] * u32(3) + u32(step) }
    if step > 5 { return }
    for i in 1..a.len { a[i] = a[i] ^ u32(7) }
}

fn announce(mut a: u32[], step: u64, at: u64) {
    for i in 0..a.len { a[i] = a[i] + u32(step) }
    if step == at {
        print("about to stop")
        fail("stopped")
    }
}

fn nested(mut a: u32[], mut c: u32[], step: u64) {
    if step % 2 == 0 { add(a, mut c) } else { add(c, mut a) }
    announce(mut a, step, 90)
}

fn table(mut a: u32[], b: u32[], rows: u64, columns: u64, k: u32) {
    for y in 0..rows {
        t = b[y * 100] + k
        for x in 0..columns { a[y * columns + x] = a[y * columns + x] + t * k }
    }
}

fn divided(mut a: u32[], d: u32[]) { for i in 0..d.len { a[i] = a[i] / d[i] + u32(70000) } }
"""
PARAMETERS = ("n: u64, k: u64, s: i64, q: u32, x: f32, on: bool, r: Gain, a: u32[], w: u64[], "
              "mut out: u32[], mut big: u64[], mut b: u8[], mut f: f32[]")


class Run:
    """Arguments of one call. `device` says that a kernel of the loop has to run."""

    def __init__(self, n=300, k=7, s=-3, q=5, x="1.5", on=True, device=False):
        self.device = device
        self.text = f"n={n} k={k} s={s} q={q} x={x} on={on}"
        self.arguments = (f"{n}, {k % HUGE}, i64({s}), u32({q}), f32({x}), {'true' if on else 'false'}, "
                          f"Gain(u32({q}), f32({x}), {k % HUGE})")


def runs(*ks, device=True, **options):
    return [Run(k=k, device=device, **options) for k in ks]


def device(**options):
    return [Run(device=True, **options)]


CPU = [Run()]

# Two iterations use one element, or an iteration reads what another stores.
INDICES = {
    "index of a changed local": ("""
for i in 0..n {
    at = i
    if a[i] & u32(1) == u32(1) { at = i + 1 }
    out[at] = out[at] * u32(3) + a[i]
}""", CPU),
    "index halved before the second store": ("""
for i in 0..n {
    at = i
    out[at] = out[at] + a[i]
    at = at / 2
    out[at] = out[at] * u32(3) + a[i]
}""", CPU),
    "changed local seems to cancel": ("""
for i in 1..n {
    t = 0
    old = t
    t = t + 1
    out[i] = out[i] + a[i]
    out[i + old - t] = out[i + old - t] * u32(3) + a[i]
}""", CPU),
    "two loads seem to cancel": ("""
for i in 1..n {
    t = big[i]
    big[i] = t + 1
    u = big[i]
    big[i + t - u] = big[i + t - u] * 3 + w[i]
}""", CPU),
    "element as an offset": ("""
for i in 0..n {
    at = i + w[i] % 7
    if at < out.len { out[at] = out[at] * u32(3) + a[i] }
}""", CPU),
    "element as a stride": ("for i in 0..n { at = i * w[i]\n if at < 400 { out[at] = out[at] * u32(3) + a[i] } }", CPU),
    "a load as an offset": ("""
for i in 0..n {
    at = i + w[0] % 3
    out[at] = out[at] * u32(3) + a[i]
    w0 = w[0]
    out[i] = out[i] + u32(w0)
}""", CPU),
    "offset read from the stored array": ("for i in 0..n { at = i + big[3] % 64\n big[at] = big[at] * 3 + w[i] }", CPU),
    "inner counter as an offset": ("for i in 0..n { for j in 0..3 { out[i + j] = out[i + j] * u32(3) + a[i] } }", CPU),
    "elements behind the first store": ("""
for i in 1..n {
    out[i] = out[i] + a[i]
    out[i - 1] = out[i - 1] * u32(3) + a[i]
}""", CPU),
    "offsets on both sides": ("for i in 100..n { out[i + k] = out[i - k] * u32(3) + a[i] }", CPU + runs(0, device=False)),
    # Elements at a distance that only the running program knows.
    "two halves": ("for i in 0..n { out[i] = out[i] * u32(3) + a[i]\n out[k + i] = out[k + i] * u32(5) + a[i] }",
                   runs(200, n=200) + runs(200, n=199) + runs(199, 1, 0, 7, n=200, device=False)),
    "halves the other way round": ("for i in 0..n { out[200 + i] = out[200 + i] * u32(3) + a[i]\n out[200 + i - k] = out[200 + i - k] * u32(5) + a[i] }",
                                   runs(100, 101, 200, HUGE - 100, n=100) + runs(99, 1, 0, HUGE - 1, HUGE - 99, n=100, device=False)),
    "half read for the other": ("for i in 0..n { out[i] = out[i + k] * u32(3) + a[i] }", runs(200, n=200) + runs(199, 1, n=200, device=False)),
    "three planes": ("""
for i in 0..n {
    x1 = w[i]
    out[i] = out[i] * u32(3) + u32(x1)
    out[n + i] = out[n + i] * u32(5) + u32(x1 >> 1)
    out[2 * n + i] = out[2 * n + i] * u32(7) + u32(x1 >> 2)
}""", runs(0, n=133) + runs(0, n=1) + [Run(n=0)]),
    "planes that may overlap": ("""
for i in 0..n {
    out[i] = out[i] * u32(3) + a[i]
    out[k + i] = out[k + i] * u32(5) + a[i]
    out[2 * k + i] = out[2 * k + i] * u32(7) + a[i]
    out[300 - i] = a[i] & u32(0) + out[300 - i]
}""", CPU),
    "planes at a distance": ("""
for i in 0..n {
    out[i] = out[i] * u32(3) + a[i]
    out[k + i] = out[k + i] * u32(5) + a[i]
    out[3 * k + i] = out[3 * k + i] * u32(7) + a[i]
}""", runs(100, n=100) + runs(100, n=99) + runs(99, 50, 34, 1, n=100, device=False)),
    "planes next to each other": ("""
for i in 0..n {
    out[i] = out[i] * u32(3) + a[i]
    out[200 + i] = out[200 + i] * u32(5) + a[i]
    out[k + i] = out[k + i] * u32(7) + a[i]
}""", runs(100, 300, n=100) + runs(200, 201, 250, 299, 101, 199, n=100, device=False)),
    # The distance itself is large enough here.
    "neighbors at a distance": ("for i in 0..n { out[i] = out[i] * u32(3) + a[i]\n out[k + i] = out[k + i + 1] * u32(5) + a[i] }", runs(200, n=199, device=False)),
    "neighbors of two halves": ("for i in 0..n { out[i] = out[i] * u32(3) + a[i]\n out[k + i] = out[k + i] * u32(5) + a[i]\n out[k + i + 1] = out[k + i + 1] ^ a[i] }", runs(200, n=199, device=False)),
    "distance that changes": ("for i in 0..n { x1 = w[i] & 127\n out[i] = out[i] * u32(3) + a[i]\n out[i + 128 + x1] = out[i + 128 + x1] * u32(5) + a[i] }", CPU),
    "pairs in two halves": ("for i in 0..n { out[i * 2] = out[i * 2] * u32(3) + a[i]\n out[i * 2 + 1] = a[i]\n out[i * 2 + k] = out[i * 2 + k] * u32(5) }",
                            runs(200, 201, n=100) + runs(198, 203, n=99) + runs(199, 197, 1, 3, n=100, device=False)),
    "rows in two halves": ("for i in 0..n { for j in 0..20 { out[i * 20 + j] = out[i * 20 + j] * u32(3) + a[j]\n"
                           " out[180 + i * 20 + j] = out[180 + i * 20 + j] * u32(5) + a[i] } }",
                           runs(0, n=9) + runs(0, n=8) + [Run(n=10), Run(n=11)]),
    "columns in two halves": ("for i in 0..n { for j in 0..10 { out[j * n + i] = out[j * n + i] * u32(3) + a[j]\n"
                              " out[k + j * n + i] = out[k + j * n + i] * u32(5) + a[i] } }",
                              runs(200, 190, n=19) + runs(189, 19, 1, 0, n=19, device=False)),
    "index and its mirror image": ("for i in 0..n { out[300 + i - 200] = out[300 - i] * u32(3) + a[i] }", [Run(), Run(n=100)]),
    "shifted index and its half": ("for i in 0..n { out[i << 2] = out[i * 2] * u32(3) + a[i] }", [Run(n=100)]),
    "shifted index and its equal": ("for i in 0..n { out[i << 2] = out[i * 4] * u32(3) + a[i] }", device(n=100)),
    "element at twice the index": ("for i in 0..n { out[i] = out[i * 2] * u32(3) + a[i] }", [Run(n=200)]),
    "blocks reach backwards": ("""
for i in 1..100 {
    out[i * 3] = out[i * 3] + a[i]
    out[i * 3 - 3] = out[i * 3 - 3] * u32(3) + a[i]
    out[i * 3 - 1] = a[i]
}""", CPU),
    "blocks of three": ("""
for i in 1..n {
    out[i * 3] = out[i * 3] * q + a[i]
    out[i * 3 - 2] = out[i * 3] + u32(1)
    out[i * 3 - 1] = out[i * 3 - 2] * a[i]
}""", device(n=134)),
    "blocks as wide as the stride": ("""
for i in 0..n {
    out[i * k] = out[i * k] * u32(3) + a[i]
    out[i * k + 2] = out[i * k + 2] * u32(5) + a[i]
}""", [Run(n=70, k=k) for k in (0, 1, 2)] + [Run(n=70, k=k, device=True) for k in (3, 4)]),
    "stride from an argument": ("""
for i in 0..n {
    at = i * k
    if at < out.len { out[at] = out[at] * u32(3) + a[i] }
}""", runs(1, 2, HUGE // 300)
        + runs(0, 2**63, 2**63 + 1, 2**62, HUGE // 3 + 1, HUGE // 299, HUGE // 300 + 1, -1, 2**56, device=False)),
    "negative stride": ("""
for i in 0..n {
    at = k - i * 2
    if at < out.len { out[at] = out[at] * u32(3) + a[i] }
}""", runs(300, 7)),
    "stride that is a product": ("""
for i in 0..n {
    at = i * (k * 4)
    if at < out.len { out[at] = out[at] * u32(3) + a[i] }
}""", runs(1, 3) + runs(0, 2**62, 2**63, 2**62 + 1, device=False)),
    "row stride from an argument": ("""
for y in 0..n {
    for z in 0..9 {
        at = y * k + z
        if at < out.len { out[at] = out[at] * u32(3) + u32(y * 1000 + z) }
    }
}""", runs(9, 10, HUGE // 70, n=70)
        + runs(0, 1, 8, 2**63, 2**63 + 9, HUGE // 70 + 1, HUGE // 69, -9, -8, 2**58, n=70, device=False)),
    "row stride from a number": ("""
for y in 0..n {
    for z in 0..k {
        at = y * u64(q) + z
        if at < out.len { out[at] = out[at] * u32(3) + u32(y * 1000 + z) }
    }
}""", [Run(n=70, k=5, q=q) for q in (0, 1, 4)] + [Run(n=70, k=5, q=q, device=True) for q in (5, 6)]),
    "both strides larger than one": ("""
for y in 0..n {
    for z in 0..k {
        at = y * 6 + z * 3
        out[at] = out[at] * u32(3) + u32(y * 1000 + z)
        out[at + 2] = out[at + 2] * u32(5) + a[y]
    }
}""", [Run(n=40, k=2, device=True), Run(n=40, k=3), Run(n=40, k=1, device=True)]),
    "equal strides": ("""
for y in 0..n {
    for z in 0..k {
        at = y * 3 + z * 3
        out[at] = out[at] * u32(3) + a[y]
    }
}""", [Run(n=40)]),
    "column stride from an argument": ("""
for y in 0..n {
    for z in 0..9 {
        at = y * 20 + z * k
        if at < out.len { out[at] = out[at] * u32(3) + u32(y * 1000 + z) }
    }
}""", runs(1, 2, n=20) + runs(0, 3, 20, 2**63, device=False, n=20)),
    "rows by themselves": ("for y in 0..n { for z in 0..k { out[y] = out[y] * u32(3) + u32(z) } }", device(n=90)),
    "columns by themselves": ("for y in 0..n { for z in 0..70 { out[z] = out[z] * u32(3) + u32(y) } }", device(n=20)),
    "start of the row": ("for y in 0..n { for z in 0..k { out[y * k + z] = out[y * k] * u32(3) + u32(z) } }", [Run(n=40)]),
    "local of the row": ("""
for y in 0..n {
    sum = u32(y)
    for z in 0..k {
        sum = sum * u32(3) + a[z]
        out[y * k + z] = sum
    }
}""", [Run(n=40)]),
    "start of the row in two steps": ("""
for y in 0..n {
    at = y * k
    at = at + 1
    for z in 0..k - 1 { out[at + z] = out[at + z] * u32(3) + u32(z) }
}""", [Run(n=40)]),
    "position kept from one column to the next": ("""
for y in 0..n {
    at = y * k
    for z in 0..k {
        out[at] = out[at] * u32(3) + u32(z)
        at = at + 1
    }
}""", [Run(n=40)]),
    "statements after the columns": ("""
for y in 0..n {
    row = y * k
    for z in 0..k { out[row + z] = out[row + z] * u32(3) + u32(z) }
    out[row] = out[row] * u32(5) + u32(y)
}""", [Run(n=40)]),
    "elements and index together": ("""
for mut e in out {
    e = e * u32(3) + a[5]
    out2 = e
    if out2 > q { e = out2 / q }
}""", device()),
    "every element of the stored array": ("""
for i in 0..n {
    t = u32(0)
    for e in out { t = t * u32(3) + e }
    out[i] = t
}""", CPU),
}

# Ranges that are empty, start late or end beyond 2^64.
ENDS = {
    "late start": ("for i in k..k + 400 { out[i - k] = out[i - k] * q + u32(i & 1023) }",
                   runs(0, 2**32 - 6) + runs(2**63, 2**64 - 401, 2**64 - 400, 2**64 - 399, device=False)),
    "start after the end": ("for i in n..k { out[i] = out[i] * q }", runs(301, 400) + runs(7, 300, device=False)),
    "stride from a late start": ("""
for i in k..k + 30 {
    at = i * u64(q)
    if at < 400 { out[at] = out[at] * u32(3) + u32(i & 255) }
}""", [Run(k=5, device=True), Run(k=5, q=2**31, device=True)] + runs(2**63, 2**64 - 30, device=False)),
    "rows from a late start": ("""
for y in k..k + 30 {
    for z in 0..9 {
        at = y * 9 + z
        if at < 400 { out[at] = out[at] * q + u32(y & 255) }
    }
}""", runs(0, 5) + runs(2**63, 2**64 - 30, device=False)),
    "columns from a late start": ("""
for y in 0..3 {
    for z in k..k + 90 {
        at = y * 100 + z
        out[at] = out[at] * q + u32(y)
    }
}""", runs(0, 9) + runs(99, 2**64 - 90, 2**64 - 89, device=False)),
    "columns without end": ("""
for y in 0..3 {
    for z in 0..k {
        if z == 100 { break }
        at = y * 100 + z
        out[at] = out[at] * q + u32(y)
    }
}""", runs(0, 1, 100, 2**63, 2**64 - 1, device=False)),
    "ends at an element": ("for i in 0..n { if w[i] > 390 { break }\n out[i] = out[i] * u32(3) }", CPU),
    "columns that depend on the row": ("""
for y in 0..30 {
    for z in 0..y {
        at = y * 10 + z
        if at < 400 { out[at] = out[at] * q + u32(z) }
    }
}""", CPU),
}

# A check has to stay unless the value is proved to fit.
RANGES = {
    "largest byte": ("for i in 0..n { b[i] = (w[i] & 15) + 240 }", device()),
    "one above the largest byte": ("for i in 0..n { b[i] = (w[i] & 15) + 241 }", [Run(n=2, device=True), Run()]),
    "byte from a bitwise or": ("for i in 0..n { b[i] = (i & 5) | 250 }", device()),
    "or of two small numbers": ("for i in 0..n { b[i] = ((i & 170) | (i & 85)) + 1 }", [Run(n=255, device=True), Run()]),
    "byte from a remainder": ("for i in 0..n { b[i] = i % 257 }", [Run(n=256, device=True), Run(n=257)]),
    "byte from a range": ("""
for i in 0..n {
    for j in i..k {
        b[i] = j
        if j >= i { break }
    }
}""", [Run(k=300, n=256, device=True), Run(k=300, n=257)]),
    "byte from a literal range": ("""
for i in 0..n { for j in 0..257 { if j == i + w[0] * 0 { b[i] = j } } }""", [Run(n=256, device=True), Run(n=257)]),
    "byte from a wrapped u32": ("for i in 0..n { b[i] = u64((a[i] & u32(1)) + u32(4294967295)) }", CPU),
    "byte from a product": ("for i in 0..n { b[i] = (i & 15) * 17 + 1 }", [Run(n=15, device=True), Run()]),
    "byte elements": ("for mut e in b { e = e / 2 + k }", runs(128) + runs(129, 400, device=False)),
    "byte elements from a remainder": ("for mut e in b { e = (e * 7 + k) % 257 }", CPU + [Run(k=6)]),
    "largest u32": ("for i in 0..n { out[i] = u32((w[i] & 255) + 0xffffff00) }", device()),
    "u32 of two to the 32": ("for i in 0..n { out[i] = u32((i & 255) + 0xffffff01) }", [Run(n=255, device=True), Run()]),
    "u32 from a remainder": ("""
for i in 0..n { out[i] = u32((0xffffff00 + i) % 0x100000001) }""", [Run(n=256, device=True), Run(n=257)]),
    "u32 from a difference": ("for i in 0..n { out[i] = u32(k - i) }", [Run(k=299, device=True), Run(k=298)]),
    "u32 from a shift": ("""
for i in 0..n { out[i] = u32((big[i] >> 32) + (big[i] & 0xffffffff) / 2 * 0) ^ u32(big[i] >> 33) }""", device()),
    "f32 from a wide u64": ("for i in 0..n { f[i] = f32(f64((i + 1 << 60) + (1 << 36) + w[i])) * x }", device()),
    "f32 above two to the 53": ("""
for i in 0..n { f[i] = f32(f64((big[i] >> 9 | 1 << 54 | 1 << 30) & 0x7ffffffe0000001)) * x }""", device()),
    "u64 rounded by f64": ("for i in 0..n { big[i] = u64(f64(big[i] >> 1)) + 1 }", CPU),
    "i64 rounded by f64": ("for i in 0..n { big[i] = u64(i64(f64(i64(big[i] >> 1)))) + 1 }", CPU),
    "length of another array": ("""
for i in 0..n {
    for j in 0..w.len {
        t = b[i]
        if j == 399 { out[i] = out[j] + u32(t) }
    }
}""", CPU),
    "shorter array under a longer range": ("""
c = u32s(390)
scale(mut c, q)
for i in 0..a.len { out[i] = a[i] * c[i] }""", CPU),
    "sum of an unchecked index": ("""
for i in 0..n {
    at = w[i] + k
    out[i] = a[at] * q
}""", runs(0) + runs(1, 2**64 - 400, device=False)),
}

# A trap ends the program, in the order of the CPU and with its message.
TRAPS = {
    "divisor is the number zero": ("""
for i in 0..n {
    if i == k { big[i] = i / 0 }
    big[i] = big[i] * 3
}""", [Run(k=900, device=True), Run()]),
    "remainder of the number zero": ("""
for i in 0..n {
    if i >= k { out[i] = a[i] % u32(0) }
    out[i] = out[i] * q
}""", [Run(k=900, device=True), Run()]),
    "bound that divides": ("for i in 0..n / (k - 7) { out[i] = out[i] * q }", runs(8, device=False) + [Run()]),
    "bound that divides after a store": ("""
out[0] = q
print(1)
for i in 0..300 { for j in 0..n / (k - 7) { out[i] = out[i] * q + u32(j & 1) } }""", runs(200) + [Run()]),
    "stride that does not convert": ("""
for i in 0..n {
    if on {
        at = i * u64(u32(k))
        if at < 400 { out[at] = out[at] * u32(3) + a[i] }
    }
}""", runs(1, 2**32, device=False) + runs(2**32, device=False, on=False)),
    "stride that divides by zero": ("""
for i in 0..n {
    if on {
        at = i * (1000 / k)
        if at < 400 { out[at] = out[at] * u32(3) + a[i] }
    }
}""", runs(0, 999, device=False) + runs(0, device=False, on=False)),
    "bound that does not convert": ("""
if on { print(1) }
for i in 0..u64(u32(k)) { out[i] = out[i] * u32(3) }""", runs(300, 2**32, device=False)),
    "store before the trap": ("""
for i in 0..n {
    out[i] = out[i] * u32(3)
    big[i] = 1000 / (290 - i)
}""", [Run(n=290, device=True), Run()]),
    "index before the value": ("""
for i in 0..n { out[i + 200] = u32(1000 / (190 - i)) * q }""", [Run(n=190, device=True), Run(n=191), Run(n=201)]),
    "unused value": ("for i in 0..n { t = big[i + 200]\n out[i] = out[i] * u32(3) }", [Run(n=200, device=True), Run(n=201)]),
    "trap in the preamble": ("""
for y in 0..n {
    t = a[y * 100]
    for z in 0..k { out[y * k + z] = t * q + u32(z) }
}""", [Run(n=4, k=100, device=True), Run(n=5, k=10), Run(n=5, k=0), Run(n=4, k=0)]),
    "empty columns": ("""
for y in 0..n {
    t = a[y * 100] + q
    for z in 3..k { out[y * 9 + z] = t * q }
}""", [Run(n=5, k=3), Run(n=5, k=2), Run(n=4, k=9)]),
    "trap after an ignored branch": ("""
for i in 0..n { if i + 100 < a.len || a[i + 100] > q { out[i] = out[i] * u32(3) } }""", [Run(device=True), Run(n=301)]),
    "trap ends the loop": ("""
for i in 0..n {
    at = i
    while w[at] != 5 && at < 1000 { at = at + 1 }
    out[i] = u32(at) * q
}""", CPU),
    "made-up value in a later loop": ("""
for i in 0..n {
    m = w[i + 101] & 3
    t = u32(1)
    for j in 0..m { t = t * q }
    out[i] = out[i] + t
}""", [Run(n=299, device=True), Run()]),
    "trap before a loop without checks": ("""
for i in 0..out.len {
    t = a[i + k]
    sum = u32(1)
    for j in 0..3 { sum = sum * q + t }
    out[i] = sum
}""", runs(0) + runs(1, device=False)),
    "trap before a loop over elements": ("""
for mut e in out {
    t = e / (e / u32(65536) + u32(1)) + a[k + 400 * u64(e & u32(k & 1))]
    for j in 0..3 { t = t * q + u32(j) }
    e = t
}""", runs(0) + runs(1, 400, device=False)),
    "trap within a loop before the store": ("""
for i in 0..out.len {
    sum = u32(1)
    for j in 0..3 { sum = sum * q + a[i + k * j] }
    out[i] = sum
}""", runs(0) + runs(1, 300, device=False)),
    "trap in the first branch before the store": ("""
for i in 0..out.len {
    t = q
    if i % 400 == 399 { t = a[i + k] } else { t = t * u32(3) }
    out[i] = t
}""", runs(0) + runs(1, device=False)),
    "trap in the last branch before the store": ("""
for i in 0..out.len {
    t = q
    if i % 400 != 399 { t = t * u32(3) } else { t = a[i + k] }
    out[i] = t
}""", runs(0) + runs(1, device=False)),
    "trap before continue": ("""
for i in 0..n {
    t = a[i + 101]
    if i == 299 { continue }
    out[i] = t * q
}""", [Run(n=299, device=True), Run()]),
    "trap in the last turn": ("""
for i in 0..n {
    t = u32(0)
    for j in 0..3 {
        if j == 2 { t = a[i + 101] }
        else { out[i] = out[i] * u32(3) }
    }
    if t == u32(0) { out[i] = q }
}""", [Run(n=299, device=True), Run()]),
    "trap in one branch": ("""
for i in 0..n {
    t = q
    if i == 299 { t = a[i + 101] } else { t = t * u32(3) }
    out[i] = out[i] + t
}""", [Run(n=299, device=True), Run()]),
    "trap in a function": ("for i in 0..n { out[i] = quotient(a[i], 299 - i) * q }", [Run(n=299, device=True), Run()]),
    "trap in a function before the store": ("for i in 0..out.len { out[i] = quotient(q, i + k) }",
                                            runs(1) + runs(0, 2**64 - 399, device=False)),
    "trap in an argument": ("for i in 0..n { big[i] = halved(w[i + 101]) + 1 }", [Run(n=299, device=True), Run()]),
    "trap in an unused call": ("""
for i in 0..n {
    t = quotient(q, 299 - i)
    out[i] = out[i] * u32(3)
}""", [Run(n=299, device=True), Run()]),
    "neighbors of the array": ("""
c = u32s(64)
d = u32s(64)
for i in 0..n { c[i] = a[i] * q }
add(c, mut d)
for e in d { print(u64(e)) }""", [Run(n=64, device=True), Run(n=65)]),
    "byte element out of range": ("for mut e in b { e = e * 2 + k }\n print(b[0])", CPU),
}

# The language has rules that Metal does not share.
MEANING = {
    "numbers in signed arguments": ("for i in 0..n { big[i] = signed(5) + signed(s) * i + signed(i64(i) - 9) }", device()),
    "signed division": ("""
for i in 0..n {
    v = i64(w[i]) - 200
    big[i] = u64(v / s) ^ u64(v % s) ^ u64(-v * s) ^ u64(~v >> 2)
}""", [Run(s=s, device=True) for s in (-3, -1, -2**63)] + [Run(s=0)]),
    "signed division by a number": ("""
for i in 0..n {
    v = i64(1) << (63 - i % 2)
    d = -1
    big[i] = u64(v / d) ^ u64(v % d) ^ u64(v / -3)
}""", device()),
    "signed division by minus one": ("""
for i in 0..n {
    v = i64(1) << (63 - i % 2)
    big[i] = u64(v / -1) * 3 + u64(v % -1)
}""", device()),
    # Metal's compiler leaves out the store if it can work out such a result.
    "lowest number divided by minus one": ("""
for i in 0..n {
    v = i64(1) << 63
    big[i] = big[i] * 3 + u64(v / -1) + u64(v % -1)
}""", device()),
    # It also takes for granted that signed numbers do not overflow.
    "signed sums that wrap": ("""
for i in 0..n {
    if s + 1 > s { out[i] = out[i] * q }
    if -s < 0 { out[i] = out[i] + u32(1) }
    if s * 2 / 2 == s { out[i] = out[i] + u32(2) }
    if s - i64(w[i]) < s { out[i] = out[i] ^ q }
}""", [Run(s=s, device=True) for s in (2**63 - 1, -2**63, 1 - 2**63, 2**62, 5)]),
    "shift counts": ("""
for i in 0..n {
    big[i] = (big[i] << i) ^ (big[i] >> (i * k))
    big[i] = big[i] ^ u64(a[i] << i) ^ u64(a[i] >> (i + 20)) ^ u64(a[i] << 33)
}""", device()),
    "local named like a constant": ("for i in 0..n { limit = i * 3\n out[i] = u32(limit & 255) * q }", device()),
    "constant and then a local": ("for i in 0..n { t = limit + i\n limit = t * 2\n out[i] = u32(limit & 255) * q }", device()),
    "names of sibling blocks": ("""
for i in 0..n {
    if i % 2 == 0 {
        t = i * 2
        out[i] = u32(t) * q
    } else {
        t = f[i] * x
        f[i] = t
        if t > x { out[i] = q }
    }
    t = on
    if t { big[i] = big[i] * 3 }
}""", device()),
    "names of earlier loops": ("""
for i in 0..n {
    t = 0
    for j in 0..3 { t = t * 5 + j }
    for j in 0..4 { t = t * 3 + j }
    j = t + 1
    out[i] = u32(j & 65535) * q
}""", device()),
    "end of a range is read once": ("""
for i in 0..n {
    m = i & 7
    t = 0
    for j in m..m + 3 {
        m = 100
        t = t * 3 + j
    }
    out[i] = u32(t + m)
}""", device()),
    "continue and break in depth": ("""
for i in 0..n {
    t = 0
    for j in 0..9 {
        if (i + j) % 3 == 0 { continue }
        for m in 0..4 {
            if m == j { continue }
            if m > 2 { break }
            t = t * 7 + m
        }
        t = t + 1
    }
    if t % 2 == 1 { continue }
    out[i] = out[i] + u32(t & 65535)
}""", device()),
    "flags": ("""
for i in 0..n {
    c = i % 3 == 0
    d = c == on
    if !(c && d) == (i % 2 == 0) || d { out[i] = out[i] * q }
}""", [Run(device=True), Run(on=False, device=True)]),
    "record fields": ("for i in 0..n { out[i] = a[i] * r.times + u32(r.shift)\n f[i] = f[i] * r.plus }", device()),
    "u32 wraps": ("for i in 0..n { out[i] = (a[i] * a[i] - ~q / (a[i] | u32(1))) % u32(77) + a[i] - u32(9) }", device()),
    "copied bits of an f32": ("""
for i in 0..n {
    f[i] = f32FromBits(a[i] | u32(0x7f800001))
    out[i] = f32Bits(f[i]) ^ u32(1)
}""", device()),
    "f32 either copied or calculated": ("""
for i in 0..n {
    y = either(i % 2 == 0, x, f[i])
    f[i] = y
    out[i] = a[i] * q
}""", device()),
    "f32 operand known later": ("""
for i in 0..n {
    y = f32FromBits(a[i] >> 9)
    z = y
    for j in 0..2 {
        if j == 1 { out[i] = u32(7) * q }
        else { z = y }
    }
    if z == f32(0.0) { out[i] = q }
}""", CPU),
    "f32 chain through functions": ("for i in 0..n { y = raise(f[i])\n if y < x { f[i] = -y + raise(x) } }", CPU),
    "root of a negative number in place": ("for mut e in f { e = sqrt(e) }", CPU),
    "product too small in place": ("""
f[390] = f32FromBits(u32(0x10000000))
for mut e in f { e = e * e }""", CPU),
    "only one check in place": ("""
f[390] = f32FromBits(u32(1))
for mut e in f { if e < f32(10.0) { e = -e } }""", CPU),
    "sign of zero": ("for i in 0..n { y = f[i] * f32(0.0)\n f[i] = -y\n big[i] = u64(f32Bits(y)) + 1 }", device()),
}

STEP = "for i in 0..out.len { out[i] = out[i] * q + u32(step) }"
# Steps that wait for the device only once. STEP stands for the loop above.
STEPS = {
    "leaves in the middle": ("""
for step in 0..n {
    STEP
    if step == 3 { break }
    scale(mut out, q)
}""", [Run(n=3, device=True), Run(n=6, device=True)]),
    "skips the rest": ("""
for step in 0..n {
    STEP
    if step % 2 == 1 { continue }
    scale(mut out, q)
}""", [Run(n=6, device=True)]),
    "fails in the middle": ("""
for step in 0..n {
    STEP
    if step == k {
        print("bad step")
        fail("stopped")
    }
    scale(mut out, q)
}""", [Run(n=6, k=k) for k in (0, 3, 5)] + [Run(n=6, device=True)]),
    "check that may continue": ("""
for step in 0..n {
    STEP
    if step == 2 {
        if on { continue }
        fail("stopped")
    }
    scale(mut out, q)
}""", [Run(n=6), Run(n=6, on=False)]),
    "fails in a call": ("for step in 0..n { announce(mut out, step, k) }", [Run(n=6, k=3), Run(n=6, device=True)]),
    "returns early from a call": ("for step in 0..n { leave(mut out, step) }", [Run(n=9, device=True)]),
    "calls in calls": ("""
c = u32s(400)
for step in 0..n { nested(mut out, mut c, step) }
add(c, mut out)""", [Run(n=5, device=True)]),
    "guard that fails in a later step": ("for step in 0..n { spread(mut out, 4 - step) }", [Run(n=4, device=True), Run(n=5)]),
    "guard that fails in every step": ("""
for step in 0..k {
    for i in 0..n { out[i * u64(q)] = out[i * u64(q)] * u32(3) + u32(i) }
}""", [Run(n=90, q=0), Run(n=90, q=4, device=True), Run(n=0, q=0)]),
    "guard that fails in the first step": ("for step in 0..n { spread(mut out, step) }", [Run(n=5)]),
    "reads an element between its loops": ("""
for step in 0..n {
    t = out[step] & u32(255)
    for i in 0..out.len { out[i] = out[i] * q + t }
}""", [Run(n=5)]),
    "decides by an element": ("for step in 0..n { STEP\n if out[0] > u32(99999) { scale(mut out, q) } }", [Run(n=5)]),
    "passes an element": ("for step in 0..n { scale(mut out, out[step] & u32(7)) }", [Run(n=5)]),
    "stores between its loops": ("for step in 0..n { STEP\n out[step] = q\n scale(mut out, q) }", [Run(n=5)]),
    "loop on the CPU between others": ("""
for step in 0..n {
    STEP
    for i in 1..out.len { out[i] = out[i] + out[i - 1] }
    scale(mut out, q)
}""", [Run(n=5)]),
    "counts its steps": ("done = 0\n for step in 0..n { STEP\n done = done + step }\n print(done)", [Run(n=5)]),
    "prints between its loops": ("for step in 0..n { STEP\n print(step)\n scale(mut out, q) }", [Run(n=5)]),
    "divides between its loops": ("""
for step in 0..n {
    t = 100 / (3 - step)
    for i in 0..out.len { out[i] = out[i] * q + u32(t) }
}""", [Run(n=3), Run(n=5)]),
    "converts between its loops": ("""
for step in 0..n {
    t = u32(step << 31)
    for i in 0..out.len { out[i] = out[i] * q + t }
}""", [Run(n=2), Run(n=5)]),
    "trap before a division between loops": ("""
for step in 0..n {
    t = 100 / (3 - step)
    for i in 0..out.len { out[i] = out[i] * q + a[i + step] + u32(t) }
}""", [Run(n=1), Run(n=5)]),
    "trap before a conversion between loops": ("""
for step in 0..n {
    t = u32(step << 31)
    for i in 0..out.len { out[i] = out[i] / (u32(1) - u32(step)) + t }
}""", [Run(n=1), Run(n=5)]),
    "passes a view": ("""
c = u32s(100)
for step in 0..n { add(view(out, step * k, 100), mut c) }
for e in c { print(u64(e)) }""", [Run(n=5), Run(n=5, k=100)]),
    "trap before a bad view": ("""
c = u32s(64)
for i in 0..64 { c[i] = u32(2) }
for step in 0..n {
    for i in 0..64 { c[i] = c[i] - u32(1) }
    divided(mut out, view(c, step * 32, 32))
}""", [Run(n=5), Run(n=2)]),
    "trap and then a break": ("""
for step in 0..n {
    for i in 0..out.len { out[i] = out[i] / (q - u32(step)) }
    if step == 4 { break }
}""", [Run(n=6, device=True), Run(n=6, q=4)]),
    "trap and then a failure": ("""
for step in 0..n {
    if step == 5 { fail("late") }
    for i in 0..out.len { out[i] = out[i] / (q - u32(step)) }
}""", [Run(n=6, q=q) for q in (4, 5, 6)]),
    "ranges that depend on the step": ("""
for step in 0..n {
    for i in step * 64..out.len { out[i] = out[i] * q + u32(step) }
    for i in 0..step * 64 { out[i] = out[i] * u32(3) + u32(i) }
}""", [Run(n=6, device=True), Run(n=8)]),
    "local of the step": ("""
for step in 0..n {
    t = step * 2
    t = t + 1
    if t > 5 { t = t - 5 }
    for i in 0..out.len { out[i] = out[i] * q + u32(t) }
}""", [Run(n=6, device=True)]),
    "roles of a parameter": ("""
c = u32s(400)
for step in 0..n {
    add(out, mut c)
    scale(mut out, q)
    add(c, mut out)
}
add(c, mut out)""", [Run(n=4, device=True)]),
    "steps within steps": ("""
for round in 0..3 {
    for step in 0..n {
        STEP
        if step == round { break }
        scale(mut out, q)
    }
    out[round] = q
}""", [Run(n=5, device=True)]),
}

# The statements between two headers run once for each row, also if the row has
# no columns. A batch once took such a loop for empty and lost the trap in it.
HEADERS = {
    "no columns": ("""
for step in 0..n {
    STEP
    for y in 0..5 {
        t = a[y * 100] + q
        for z in 0..k { out[y * 9 + z] = out[y * 9 + z] + t * q }
    }
}""", runs(0, 1, 9, n=3, device=False)),
    "no columns and no trap": ("""
for step in 0..n {
    STEP
    for y in 0..4 {
        t = a[y * 100] + q
        for z in 0..k { out[y * 9 + z] = out[y * 9 + z] + t * q }
    }
}""", runs(0, 9, n=3)),
    "no columns and later more rows": ("""
for step in 0..n {
    STEP
    for y in 0..3 + step {
        t = a[y * 100] + q
        for z in 0..k { out[y * 9 + z] = out[y * 9 + z] + t * q }
    }
}""", runs(0, 2, n=2) + runs(0, 2, n=3, device=False)),
    "no columns from some step on": ("""
for step in 0..n {
    STEP
    columns = 2 - step
    for y in 0..3 + step {
        t = a[y * 100] + q
        for z in 0..columns { out[y * 9 + z] = out[y * 9 + z] + t * q }
    }
}""", [Run(n=2, device=True), Run(n=3)]),
    "some rows only": ("""
for step in 0..n {
    STEP
    for y in k..5 {
        t = a[y * 100] + q
        for z in k..0 { out[y * 9 + z] = out[y * 9 + z] + t * q }
    }
}""", runs(0, 4, n=3, device=False) + runs(5, 2**64 - 1, n=3)),
    "columns start after their end": ("""
for step in 0..n {
    STEP
    for y in 0..5 {
        t = a[y * 100] + q
        for z in 5..k { out[y * 9 + z] = out[y * 9 + z] + t * q }
    }
}""", runs(0, 4, 5, 7, n=3, device=False)),
    "columns start late": ("""
for step in 0..n {
    STEP
    for y in 0..5 {
        t = a[y * 100] + q
        for z in k..3 { out[y * 9 + z] = out[y * 9 + z] + t * q }
    }
}""", runs(2, 3, 4, 2**64 - 1, n=3, device=False)),
    "end that traps": ("""
for step in 0..n {
    STEP
    for y in k..4 {
        t = a[y * 100] + q
        for z in 0..9 / (2 - step) { out[y * 9 + z] = out[y * 9 + z] + t * q }
    }
}""", runs(0, 4, n=2, device=False) + runs(0, 4, n=3, device=False)),
    "end that loads": ("""
for step in 0..n {
    STEP
    for y in 0..4 {
        t = a[y * 100] + q
        for z in 400..w[k] { out[y * 9 + z] = out[y * 9 + z] + t * q }
    }
}""", runs(0, 400, n=3, device=False)),
    "division between headers": ("""
for step in 0..n {
    STEP
    for y in 0..5 {
        t = u32(100 / (4 - y)) + q
        for z in 0..k { out[y * 9 + z] = out[y * 9 + z] + t * q }
    }
}""", runs(0, 3, n=3, device=False)),
    "conversion between headers": ("""
for step in 0..n {
    STEP
    for y in 0..5 {
        t = u32(y << 30) + q
        for z in 0..k { out[y * 9 + z] = out[y * 9 + z] + t * q }
    }
}""", runs(0, 3, n=3, device=False)),
    "function between headers": ("""
for step in 0..n {
    STEP
    for y in 0..5 {
        t = quotient(q, 4 - y)
        for z in 0..k { out[y * 9 + z] = out[y * 9 + z] + t * q }
    }
}""", runs(0, 3, n=3, device=False)),
    "unused value between headers": ("""
for step in 0..n {
    STEP
    for y in 0..5 {
        t = a[y * 100]
        for z in 0..k { out[y * 9 + z] = out[y * 9 + z] * q }
    }
}""", runs(0, 3, n=3, device=False)),
    "loop under both headers": ("""
for step in 0..n {
    STEP
    for y in 0..5 {
        t = a[y * 100] + q
        for z in 0..k {
            for j in 0..2 { out[y * 9 + z] = out[y * 9 + z] + t * u32(j) }
        }
    }
}""", runs(0, 3, n=3, device=False)),
    "empty array under a header": ("""
c = u32s(k)
for step in 0..n {
    STEP
    for y in 0..5 {
        t = a[y * 100]
        for z in 0..c.len { out[y * 9 + z] = t + c[z] }
    }
}""", runs(0, 3, n=3, device=False)),
    "no columns in a call": ("for step in 0..n { STEP\n table(mut out, a, 3 + step, k, q) }",
                             runs(0, 3, n=2) + runs(0, 3, n=3, device=False)),
    "only calls": ("""
for step in 0..n {
    table(mut out, a, 4, 9, q)
    table(mut out, a, 5, k, q)
}""", runs(0, 3, n=3, device=False)),
    "no columns after a break": ("""
for step in 0..n {
    STEP
    if step == 2 { break }
    for y in 0..3 + step {
        t = a[y * 100] + q
        for z in 0..k { out[y * 9 + z] = out[y * 9 + z] + t * q }
    }
}""", runs(0, 3, n=4)),
    "two traps": ("""
for step in 0..n {
    STEP
    for i in 0..n * 100 { big[i] = big[i] / (2 - step) }
    for y in 0..3 + step {
        t = a[y * 100] + q
        for z in 0..k { out[y * 9 + z] = out[y * 9 + z] + t * q }
    }
}""", runs(0, 3, n=3, device=False)),
}

# Values that leave the loop. Only an operation that gives one result in any
# order of the iterations may run on the device.
LAST = "\n print(t)"
TOTALS = {
    "sums": ("""
t = k
u = q
v = s
for i in 0..n {
    t = t + big[i]
    u = a[i] + u
    v = v - i64(w[i])
}
print(t)
print(u64(u))
print(u64(v))""", [Run(device=True), Run(n=0), Run(n=1, device=True)]),
    "bits": ("""
t = k
u = k
v = ~k
for i in 0..n {
    t = t ^ big[i]
    u = u | w[i] << i % 9
    v = v & (big[i] | 1 << i % 50)
}
print(t)
print(u)
print(v)""", [Run(device=True), Run(n=0)]),
    "smallest and largest": ("""
t = a[0]
u = a[0]
for i in 0..n {
    if a[i] < t { t = a[i] }
    if a[i] >= u { u = a[i] }
}
print(u64(t))
print(u64(u))""", [Run(device=True), Run(n=0)]),
    "largest of wide numbers": ("""
t = k
u = ~0
for i in 0..n {
    x1 = big[i]
    if x1 > t { t = x1 }
    if x1 < u { u = x1 }
}
print(t)
print(u)""", [Run(), Run(n=0)]),
    "smallest result of a function": ("t = 300\n u = 2\n for i in 0..n { x1 = low(a[i])\n if x1 < t { t = x1 }\n if x1 > u { u = x1 } }\n print(t)\n print(u)", [Run(device=True), Run(n=0)]),
    "smallest named result": ("t = k\n for i in 0..n { x1 = scaled(a[i])\n if x1 < t { t = x1 } }\n print(t)", [Run(device=True), Run(k=10**12, device=True)]),
    "smallest wide result": ("t = ~0\n for i in 0..n { x1 = scattered(w[i])\n if x1 < t { t = x1 } }\n print(t)", CPU),
    "largest of two results": ("t = k\n for i in 0..n { x1 = oneOfTwo(w[i])\n if x1 > t { t = x1 } }\n print(t)", CPU),
    "signed smallest": ("t = s\n for i in 0..n { x1 = i64(w[i]) - 200\n if x1 < t { t = x1 } }\n print(u64(t))", CPU),
    "after a skipped iteration": ("""
t = k
for i in 0..n {
    if i % 3 == 1 { continue }
    t = t + big[i]
    if w[i] > 200 { continue }
    t = t + 1
}
print(t)""", [Run(device=True)]),
    "sum from columns": ("t = k\n for i in 0..n { for j in 0..i & 7 { t = t + w[i] * j } }" + LAST, [Run(device=True)]),
    "fault after the sum": ("""
t = k
for i in 0..n {
    t = t + w[i]
    out[i] = u32(1000 / (290 - i))
}
print(t)""", [Run(n=290, device=True), Run()]),
    # The smaller factor makes the product subnormal in two iterations.
    "fault after totals and an array": ("""
t = k
u = q
for i in 0..n {
    t = t + w[i] + u64(out[i])
    if a[i] > u { u = a[i] }
    out[i] = out[i] * u32(3) + a[i]
    if i % 97 == 90 {
        v = f[i] * x
        t = t + u64(f32Bits(v) & u32(7))
    }
}
print(t)
print(u64(u))""", [Run(device=True), Run(x="0.00000000000000000000000000000000000001")]),
    "sum and a store": ("t = k\n for i in 0..n { t = t + w[i]\n out[i] = out[i] * u32(3) }" + LAST, [Run(device=True)]),
    "subtracted from": ("t = k\n for i in 0..n { t = big[i] - t }" + LAST, [Run(), Run(n=299)]),
    "multiplied and added": ("t = k\n for i in 0..n { t = t * 3 + w[i] }" + LAST, CPU),
    "two operations": ("t = k\n for i in 0..n { t = t + w[i]\n t = t ^ i }" + LAST, CPU),
    "sum below a limit": ("t = k\n for i in 0..n { if t < 9000 { t = t + w[i] } }" + LAST, CPU),
    "sum or something else": ("t = k\n for i in 0..n { if w[i] > t { t = w[i] } else { t = t - 1 } }" + LAST, CPU),
    "position of the largest": ("""
t = 0
at = 0
for i in 0..n {
    if w[i] >= t {
        t = w[i]
        at = i
    }
}
print(at)
print(t)""", CPU),
    "position by a load": ("t = 0\n for i in 0..n { if w[i] > w[t] { t = i } }" + LAST, CPU),
    "half of the larger value": ("t = q\n for i in 0..n { if a[i] > t { t = a[i] / u32(2) } }\n print(u64(t))", CPU),
    "another value than compared": ("t = 0\n for i in 0..n { if w[i] > t { t = w[i] / 2 } }" + LAST, CPU),
    "sums so far": ("t = k\n for i in 0..n { t = t + w[i]\n big[i] = t }" + LAST, CPU),
    "sum as an index": ("t = 0\n for i in 0..n { t = t + 1\n out[t] = out[t] * u32(3) + a[i] }" + LAST, CPU),
    "sum as a bound": ("t = 0\n for i in 0..n { for j in 0..t & 3 { out[i] = out[i] + u32(j) }\n t = t + w[i] }" + LAST, CPU),
    "last value": ("t = k\n for i in 0..n { if w[i] > 200 { t = w[i] } }" + LAST, CPU),
    "sum of f32": ("t = x\n for i in 0..n { t = t + f[i] }\n print(u64(f32Bits(t)))", CPU),
    "sum within steps": ("""
t = k
for step in 0..4 {
    for i in 0..n {
        t = t + w[i]
        out[i] = out[i] + u32(step)
    }
    scale(mut out, u32(t & 7))
}
print(t)""", [Run(device=True)]),
}

# The shader writes the body of a short loop four times if the loop can end
# early and nothing bounds its work, see copies in budget.vel. So every length
# up to 9 and an exit in every copy have to give the same values. The limits are
# loaded, which leaves the kernel without a bound.
COPIES = {
    "range with a break": ("""
for i in 0..n {
    t = i
    last = 99
    at = i % 11
    for j in 0..w[i] % 10 {
        if j == at { break }
        t = t * 31 + j
        last = j
    }
    big[i] = t * 128 + last
}""", device()),
    "range with a start and a break at the end": ("""
for i in 0..n {
    t = i
    for j in i % 5..w[i] % 10 {
        t = t * 31 + j
        if t & 7 == 3 { break }
    }
    big[i] = t
}""", device()),
    "range with a continue and a break": ("""
for i in 0..n {
    t = i
    at = i % 11
    for j in 0..w[i] % 10 {
        if (i + j) & 3 == 1 { continue }
        t = t * 31 + j
        if j == at { break }
        t = t ^ 5
    }
    big[i] = t
}""", device()),
    "array loop with a break": ("""
few = array(k)
for j in 0..few.len { few[j] = j * 77 + 5 }
for i in 0..n {
    t = i
    at = (i % 11) * 77 + 5
    for m in 0..w[i] % 3 { t = t * 3 + m }
    for e in few {
        if e == at { break }
        t = t * 31 + e
    }
    big[i] = t
}""", runs(*range(1, 10))),
    "return out of a range": ("for i in 0..n { big[i] = found(i, w[i] % 10, i % 11) }", device()),
    "range with a break in a while": ("""
for i in 0..n {
    t = i
    at = i % 11
    m = w[i] % 10
    while m > 0 {
        for j in 0..m {
            if j == at { break }
            t = t * 31 + j
        }
        m = m - 1
    }
    big[i] = t
}""", device()),
    "while": ("""
for i in 0..n {
    t = i
    m = 0
    at = i % 11
    count = w[i] % 10
    while m < count {
        if m == at { break }
        t = t * 31 + m
        m = m + 1
    }
    big[i] = t * 16 + m
}""", device()),
}

GROUPS = {"indices": INDICES, "ends": ENDS, "ranges": RANGES, "traps": TRAPS, "meaning": MEANING, "steps": STEPS,
          "headers": HEADERS, "totals": TOTALS, "copies": COPIES}


def program():
    """All loops as functions of one program. Its argument selects a call."""
    text = [TOP]
    calls = []
    for kernels in GROUPS.values():
        for name, (body, starts) in kernels.items():
            number = len(text)
            body = body.strip().replace("STEP", STEP)
            text.append(f"// {name}\nfn work{number}({PARAMETERS}) {{\n{body}\n}}\n")
            calls += [(name, number, start) for start in starts]
    text.append(f"""
fn main() {{
    id = 0
    name = arg(1)
    for c in name {{ id = id * 10 + c - '0' }}
    a = u32s({SIZE})
    w = array({SIZE})
    out = u32s({SIZE})
    big = array({SIZE})
    b = heap({SIZE})
    f = f32s({SIZE})
    t = 12345
    at = 0
    while at < {SIZE} {{
        t = t * 6364136223846793005 + 1442695040888963407
        a[at] = u32(t >> 40)
        w[at] = (t >> 33) % {SIZE}
        out[at] = u32(t >> 35 & 65535)
        big[at] = t
        b[at] = t >> 50 & 255
        f[at] = f32(f64(t >> 48) * 0.25 - 999.0)
        at = at + 1
    }}
""" + "".join(
        f"    if id == {i} {{ work{number}({start.arguments}, a, w, mut out, mut big, mut b, mut f) }}\n"
        for i, (_, number, start) in enumerate(calls)) + """
    t = 0
    for e in out { t = t * 31 + u64(e) }
    print(t)
    for e in big { t = t * 31 + e }
    print(t)
    for e in b { t = t * 31 + e }
    print(t)
    for e in f { t = t * 31 + u64(f32Bits(e)) }
    print(t)
}
""")
    return "".join(text), calls

# In the default mode only long loops leave the CPU, and not before the kernels
# are compiled. So complete batches come first, and then the one with a trap.
DEFAULT = """
fn steps(mut out: u32[], a: u32[], rows: u64, columns: u64) {
    for step in 0..40 {
        for i in 0..out.len { out[i] = out[i] * u32(3) + u32(step) }
        for y in 0..rows {
            t = a[y] + u32(1)
            for x in 0..columns { out[y * columns + x] = t * u32(3) }
        }
    }
}
fn main() {
    rounds = 0
    name = arg(1)
    for c in name { rounds = rounds * 10 + c - '0' }
    a = u32s(4)
    out = u32s(8000000)
    for round in 0..rounds { steps(mut out, a, 4, 300) }
    print(u64(out[9]))
    steps(mut out, a, 5, u64(a[0]))
    print(u64(out[9]))
}
"""

# Argument 1 is the place of a fault or a trap in the second round. With short
# pieces, earlier ones have by then changed the totals and the array.
PIECES = """
fn line(mut out: u32[], a: u32[], w: u64[], f: f32[], d: u64, start: u64) -> u64 {
    t = start
    largest = u32(77)
    least = ~0
    signed = i64(0) - i64(start >> 9)
    for i in 3..a.len {
        t = t + w[i]
        signed = signed - i64(w[i] >> 3)
        if a[i] >= largest { largest = a[i] }
        if w[i] >> 33 < least { least = w[i] >> 33 }
        out[i] = out[i] * u32(3) + a[i] + u32(1000 / (d - i) & 255)
        t = t + u64(out[i] + (f32Bits(f[i] * f32(1.5)) & u32(7)))
    }
    return t ^ u64(signed) * 3 ^ u64(largest) * 5 ^ least * 7
}
fn grid(mut out: u32[], a: u32[], f: f32[], rows: u64, columns: u64, d: u64, start: u64) -> u64 {
    t = start
    largest = u32(0)
    for y in 0..rows {
        row = y * columns
        for x in 0..columns {
            at = row + x
            out[at] = out[at] + a[at] * u32(5)
            if out[at] > largest { largest = out[at] }
            t = t ^ (u64(out[at]) * (1000000 / (d - y)) + u64(f32Bits(f[at] * f32(0.75)) & u32(3)))
        }
    }
    return t ^ u64(largest) * 3
}
fn number(digits: string) -> u64 {
    n = 0
    for c in digits { n = n * 10 + c - '0' }
    return n
}
fn main() {
    n = 1000000
    at = number(arg(1))
    trap = number(arg(2)) == 1
    a = u32s(n)
    w = array(n)
    f = f32s(n)
    out = u32s(n)
    t = 99
    for i in 0..n {
        t = t * 6364136223846793005 + 1442695040888963407
        a[i] = u32(t >> 40)
        w[i] = t ^ t >> 29
        f[i] = f32(f64(t >> 44))
    }
    for round in 0..3 {
        good = f[at]
        d = n + 5
        if round == 1 {
            if trap { d = at } else { f[at] = f32FromBits(u32(9)) }
        }
        t = line(mut out, a, w, f, d, t)
        print(t)
        if d == at { d = at / 1000 }
        t = grid(mut out, a, f, 1000, 1000, d, t)
        for e in out { t = t * 1099511628211 + u64(e) }
        print(t)
        f[at] = good
    }
}
"""


@needs_device(but=("test_without_the_device",))
class Hard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        source = Path(directory.name) / "hard.vel"
        text, cls.calls = program()
        source.write_text(text)
        cls.cpu, cls.gpu = (Path(directory.name) / name for name in ("cpu", "gpu"))
        cls.build(source, cls.cpu, cls.gpu)

    @staticmethod
    def build(source, cpu, gpu, **variables):
        for output, options in ((cpu, ()), (gpu, ("--with-gpu",))):
            made = subprocess.run([ROOT / "vela", "build", source, *options, "-o", output], cwd=ROOT, capture_output=True, text=True,
                                  env=dict(environment(), **variables), timeout=240)
            if made.returncode:
                raise AssertionError(made.stdout + made.stderr)

    @staticmethod
    def start(program, call, **variables):
        return subprocess.run([program, str(call)], capture_output=True, text=True, timeout=120, env=dict(environment(), **variables))

    def compare(self, call, mode="force"):
        want = self.start(self.cpu, call)
        got = self.start(self.gpu, call, VELA_GPU=mode, VELA_GPU_TRACE="1")
        ordinary = RUNTIME.sub("", got.stderr)
        return (want.returncode, want.stdout, want.stderr), (got.returncode, got.stdout, ordinary), got.stderr

    def group(self, group):
        chosen = [(i, call) for i, call in enumerate(self.calls) if call[0] in GROUPS[group]]
        with ThreadPoolExecutor(3) as pool:
            results = list(pool.map(lambda entry: self.compare(entry[0]), chosen))
        for (_, (name, _, start)), (want, got, trace) in zip(chosen, results):
            with self.subTest(name, run=start.text):
                self.assertEqual(got, want, trace)
                # Otherwise a loop that is now refused would pass without a test.
                if start.device and "INTERRUPTED" not in trace:
                    self.assertRegex(trace, r"(?m)^vela-gpu: (dispatch|batch) ", "nothing ran on the device")

    def test_without_the_device(self):
        # The rewritten program has to keep its meaning when every offer is refused.
        with ThreadPoolExecutor(3) as pool:
            results = list(pool.map(lambda call: self.compare(call, "off"), range(len(self.calls))))
        for (name, _, start), (want, got, trace) in zip(self.calls, results):
            with self.subTest(name, run=start.text):
                self.assertEqual(got, want, trace)
                self.assertNotRegex(trace, r"(?m)^vela-gpu: (dispatch|batch) ")

    def test_indices(self):
        self.group("indices")

    def test_ends(self):
        self.group("ends")

    def test_ranges(self):
        self.group("ranges")

    def test_traps(self):
        self.group("traps")

    def test_meaning(self):
        self.group("meaning")

    def test_steps(self):
        self.group("steps")

    def test_headers(self):
        self.group("headers")

    def test_totals(self):
        self.group("totals")

    def test_copies(self):
        self.group("copies")
        # Without four bodies in the text the values above would prove nothing.
        # Each form multiplies by 31 once.
        program = self.gpu.read_bytes()
        text = program[program.index(b"#include <metal_stdlib>"):].split(b"\0")[0].decode()
        places = {name: number for name, number, _ in self.calls if name in COPIES}
        for name, number in places.items():
            head = "static ulong f_found" if name == "return out of a range" else f"// work{number}\nkernel void "
            bodies = [body.split("\n}\n")[0].count(" * 31ul") for body in text.split(head)[1:]]
            with self.subTest(name):
                self.assertEqual(max(bodies), 4, bodies)

    def test_fault_behind_changed_totals(self):
        source, cpu, gpu = (self.cpu.with_name(name) for name in ("pieces.vel", "pieces-cpu", "pieces-gpu"))
        source.write_text(PIECES)
        self.build(source, cpu, gpu, VELA_GPU_TEST="1")
        for at in (4, 500003, 999990):
            for trap in (0, 1):
                with self.subTest(at=at, trap=trap):
                    want = subprocess.run([cpu, str(at), str(trap)], capture_output=True, text=True, env=environment())
                    got = subprocess.run([gpu, str(at), str(trap)], capture_output=True, text=True,
                                         env=dict(environment(), VELA_GPU="force", VELA_GPU_TRACE="1", VELA_GPU_PIECE_NS="100000"))
                    self.assertEqual((got.returncode, got.stdout, RUNTIME.sub("", got.stderr)),
                                     (want.returncode, want.stdout, want.stderr), got.stderr)
                    self.assertEqual(want.returncode, 70 if trap else 0)
                    self.assertRegex(got.stderr, rf"fallback .* place=line reason=fault code={2 if trap else 4}")
                    for name in ("line",) if trap else ("line", "grid"):
                        self.assertRegex(got.stderr, rf"dispatch .* place={name} .* pieces=([3-9]|\d\d)")

    def test_lost_trap_in_the_default_mode(self):
        source, cpu, gpu = (self.cpu.with_name(name) for name in ("default.vel", "default-cpu", "default-gpu"))
        source.write_text(DEFAULT)
        self.build(source, cpu, gpu)
        for rounds in (4, 12, 36):
            want = self.start(cpu, rounds)
            got = self.start(gpu, rounds, VELA_GPU_TRACE="1")
            self.assertEqual((want.returncode, want.stderr), (70, "index 4, length 4\n"))
            ordinary = RUNTIME.sub("", got.stderr)
            self.assertEqual((got.returncode, got.stdout, ordinary), (70, want.stdout, want.stderr), got.stderr)
            # A busy Mac may need more rounds until the kernels are compiled.
            lines = [line for line in got.stderr.splitlines() if "fallback kernel=batch" in line or "vela-gpu: batch " in line]
            if len(lines) > 1 and "vela-gpu: batch " in lines[-2]:
                break
        # The batch before the trap was complete, and the one with it was given up.
        self.assertRegex(lines[-2], "vela-gpu: batch place=steps steps=40 dispatches=80 ")
        self.assertRegex(lines[-1], "fallback kernel=batch place=steps reason=(abandoned|fault) ")


if __name__ == "__main__":
    unittest.main()
