"""Call every function served by a native kernel with arguments no careful caller
would pass, and compare the result with the same program built without kernels.

A user program can call any function of an imported module, so a kernel must
check its arguments and leave bad ones to the Vela body. The oracle is that
body. Output, trap message, exit status and the final contents of every buffer
must match. hooks() reads the `// hook` lines and plan() writes one Vela program
per function from its signature. Functions it cannot call are reported."""
import random
import re
import subprocess
from pathlib import Path

WORD = 1 << 64
# Managed functions reached through a builtin instead of a module member.
BUILTINS = {"thawBlob": "thaw({0})", "sortWords": "sort({0})", "sortBytes": "sort({0})"}
# Kernels that answer something the portable body cannot know. Their results are
# not compared. They only have to survive any argument.
BY_DESIGN = {
    "user_9600_batch_hostCores": "the body reads a Linux file",
    "user_9600_batch_window": "only the kernel can share memory",
    "user_9600_fs_walkSettled": "only the kernel can recognize the file system",
    "user_9600_fs_streamClone": "only the kernel can clone a file",
    "user_9600_flate_inflateFast": "a changed decoder state gives unspecified output, but the call has to end",
}
# A statement before each call, for functions that need an open resource.
PRELUDE = {"user_9600_batch_window": "opened = batch.windowOpen(65536)"}
# Parts of a workspace whose owner documents that kernels may leave anything
# there: constants of the module that hold the start, the end and the least
# length of a workspace. Everything else has to match the body, word for word.
SCRATCH = {
    "user_9600_flate_packLengths": (("packTree", "packRows", "packWords"), ("packScratch", "packWords", "packWords")),
    "user_9600_flate_pack": (("packScratch", "packWords", "packWords"),),
}
# Output buffers that count only up to the position in the first word of another
# argument. A kernel may store whole words, so bytes behind that can differ.
ENDS = {"user_9600_flate_packWrite": ("out", "work")}
# Output buffers that count only up to the low half of the returned value, which
# is 0 after a failure. The value itself and all other buffers have to match.
RETURNED = {"user_9600_flate_inflateWhole": "out"}
# Kernels that may stop anywhere and leave the rest to Vela code. Both builds
# finish the work first, and only then are the results compared. Bits that were
# read ahead are counted back, because either side may hold more of them.
FINISH = {"user_9600_flate_inflateFast": """status = flate.inflateRun(mut {s}, {data}, mut {out})
print(status)
if status < 4 {{  // After an error the position and the output mean nothing.
    print({s}[4] * 8 - {s}[3])
    print(hostileSumUpTo({out}, {s}[5]))
}}"""}
# Tables in a workspace that a kernel keeps its own copy of, so that damage to
# them changes only the answer of the body. Most recorded calls get these words
# back and are compared in full. Differences in the others are counted and
# reported apart from the failures, and a crash or a hang still is a failure.
# For inflateFast, which is judged for those alone, the entry makes the kernel
# build its table from the damaged ones instead of leaving it as recorded.
# Each entry names the argument, the constants around the words to restore and
# the constants of words to clear, which makes a kernel build its copy again.
COPIES = {
    "user_9600_flate_inflateFast": ("s", (), ("inflateJoined",)),
    "user_9600_flate_pack": ("work", (("packLengthSlot", "packSizes"),), ()),
}
LARGEST = 200_000  # elements in one generated buffer


def special(table, symbol):
    return next((v for k, v in table.items() if symbol.startswith(k)), None)


# Runtime routines that a hook may replace, with the built-in that calls them.
ROUTINES = {"vc_contains": ("", "contains", "contains", ["s: string", "part: string"], "bool")}
SLOTS = 5  # Program arguments per parameter: size, mode, seed, view start, view length.


class Uncovered(Exception):
    pass


def hooks(root):
    """(file, symbol) for each hook line in a checkout."""
    found = []
    for path in sorted(Path(root, "tools/darwin/native").glob("*.s")):
        found += [(path.name, m) for m in re.findall(r"^// hook (\S+) \S+$", path.read_text(), re.M)]
    return found


def label(root, symbol):
    """The entry of a hooked function's kernel, and the text of its file."""
    for path in sorted(Path(root, "tools/darwin/native").glob("*.s")):
        text = path.read_text()
        found = re.search(rf"^// hook {symbol} (\S+)$", text, re.M)
        if found:
            return found[1], text
    return None, ""


def stub(root, symbol):
    """Whether a hook leads straight back to the Vela body, as a placeholder does."""
    entry, text = label(root, symbol)
    return bool(entry and re.search(rf"^{re.escape(entry)}:[^\n]*\n\s*b\s+{re.escape(entry)}_body\b", text, re.M))


def strip(text):
    return re.sub(r"//[^\n]*", "", text)


def enclosed(text, start):
    """Comma-separated items up to the closing parenthesis, and where it ends."""
    items, depth, last = [], 0, start
    for i in range(start, len(text)):
        if text[i] in "([<":
            depth += 1
        elif text[i] in ")]" and depth or text[i] == ">" and text[i - 1] != "-":
            depth -= 1
        elif text[i] == ")" or text[i] == "," and not depth:
            items.append(" ".join(text[last:i].split()))
            last = i + 1
            if text[i] == ")":
                return [x for x in items if x], last
    raise ValueError("unbalanced parentheses")


class Library:
    """Signatures and records of the bundled runtime modules."""
    def __init__(self, root):
        runtime = Path(root, "packages/vela/src/runtime")
        loader = Path(root, "packages/vela/bootstrap/core/bundle.vel").read_text()
        groups = {m: f.split() for m, f in re.findall(
            r'module == "(\w+)" \{\s*filenames\(runtime, "([^"]+)"', loader)}
        alias = dict(re.findall(r'if key == "(\w+)" \{ return "((?:scan|hex)\.\w+)" \}', loader))
        standard = loader.split("fn standard(", 1)[1].split("\n}", 1)[0]
        for name in re.findall(r'name == "(\w+)"', standard):
            groups.setdefault(name, [name])
        self.functions, self.records, self.enums = dict(ROUTINES), {}, {}
        self.home, self.constants, self.named = {}, {}, {}
        for module, files in groups.items():
            for file in files:
                self.read(module, runtime / (file + ".vel"), lambda name: (f"user_9600_{module}_{name}", f"{module}.{name}"))

        def managed(name):
            if name in alias:
                return "user_9600_" + alias[name].replace(".", "_"), alias[name]
            prefix = "" if name in ("sortWords", "sortBytes") else "private_"
            return f"user_9600_scan_{prefix}{name}", BUILTINS.get(name)
        self.read("scan", runtime / "managed.vel", managed)

    def read(self, module, path, naming):
        if not path.exists():
            return
        text = strip(path.read_text())
        # Sizes, limits and masks that the code compares with make good arguments.
        found = {int(n.replace("_", ""), 0) for n in re.findall(r"\b(0x[0-9a-f_]+|\d[\d_]*)\b", text)}
        self.constants.setdefault(module, set()).update(n for n in found if n > 2)
        for name, value in re.findall(r"^const (\w+) = ([\d_]+)\s*$", text, re.M):
            self.named[module, name] = int(value.replace("_", ""))
        for name, body in re.findall(r"^struct (\w+)\s*\{(.*?)\}", text, re.M | re.S):
            self.records[module, name] = re.findall(r"(\w+)\s*:\s*([\w.]+(?:<[\w.\[\]]+>)?(?:\[\])?)", body)
        for name, body in re.findall(r"^enum (\w+)\s*\{(.*?)\}", text, re.M | re.S):
            self.enums[module, name] = len(re.findall(r"\w+", body))
        for m in re.finditer(r"^fn (\w+)\(", text, re.M):
            params, after = enclosed(text, m.end())
            kind = re.match(r"\s*(?:->\s*([^\n{]+?))?\s*\{", text[after:])
            symbol, call = naming(m[1])
            self.functions[symbol] = (module, m[1], call, params, (kind and kind[1] or "").strip())
            self.home[symbol] = (path, m[1])

    def record(self, module, kind):
        if "." in kind:
            module, kind = kind.split(".")
        return (module, kind) if (module, kind) in self.records else None

    def choices(self, module, kind):
        if "." in kind:
            module, kind = kind.split(".")
        return (module, kind, self.enums.get((module, kind)))


HELPERS = """
// Each line of the job file holds the decimal arguments of one call.
fn hostileLine(s: string, start: u64, mut w: u64[]) -> u64 {
    at = start
    k = 1
    w[1] = 0
    while at < s.len && s[at] != 10 {
        if s[at] == ' ' {
            k = k + 1
            w[k] = 0
        } else { w[k] = w[k] * 10 + (s[at] - '0') }
        at = at + 1
    }
    return at + 1
}
// Modes: 0 zeros, 1 random, 2 all ones, 3 short lines, 4 small values,
// 5 ascending, 6 small values with flags, 7 lines of equal length, 8 one small
// value everywhere, 99 from a file, 1000 + n values up to slightly more than n.
fn hostileValue(mode: u64, seed: u64, x: u64, i: u64, top: u64) -> u64 {
    if mode == 7 {
        if (i + 1) % (8 << seed % 5) == 0 { return 10 }
        return 97 + (x >> 33) % 4
    }
    if mode == 8 { return seed % 70 }
    if mode >= 1000 { return (x >> 30) % (mode - 998) & top }
    if mode == 1 { return (x >> 7) & top }
    if mode == 2 { return top }
    if mode == 3 {
        if (x >> 40) % 13 == 0 { return 10 }
        return 97 + (x >> 33) % 4
    }
    if mode == 4 { return (x >> 30) % 20 }
    if mode == 5 { return i & top }
    if mode == 6 {  // mostly small, sometimes with flags at the top of 32 bits
        if (x >> 50) % 9 == 0 { return ((x >> 30) % 20 | (x >> 53 & 7) << 29) & top }
        return (x >> 30) % 20
    }
    return 0
}
fn hostileNext(x: u64) -> u64 { return x * 6364136223846793005 + 1442695040888963407 }
fn hostileFile(n: u64) -> Blob {
    r = readBlob("recorded" + text(n))
    if !r.ok { fail(r.error) }
    return r.value
}
fn hostileBytes(w: u64[], k: u64) -> u8[] {
    data = heap(w[k])
    if w[k + 1] == 99 {
        raw = hostileFile(w[k + 2])
        for i in 0..data.len { data[i] = raw[i] }
        return move data
    }
    x = hostileNext(w[k + 2])
    mode = w[k + 1]
    for i in 0..data.len {
        data[i] = hostileValue(mode, w[k + 2], x, i, 255)
        x = hostileNext(x)
    }
    return move data
}
fn hostileWords(w: u64[], k: u64) -> u64[] {
    data = array(w[k])
    if w[k + 1] == 99 {
        raw = hostileFile(w[k + 2])
        for i in 0..raw.len { data[i >> 3] = data[i >> 3] | (raw[i] << ((i & 7) * 8)) }
        return move data
    }
    x = hostileNext(w[k + 2])
    mode = w[k + 1]
    for i in 0..data.len {
        data[i] = hostileValue(mode, w[k + 2], x, i, 0xffffffffffffffff)
        x = hostileNext(x)
    }
    return move data
}
fn hostileHalves(w: u64[], k: u64) -> u32[] {
    data = u32s(w[k])
    if w[k + 1] == 99 {
        raw = hostileFile(w[k + 2])
        for i in 0..data.len {
            j = i * 4
            data[i] = u32(raw[j] | (raw[j + 1] << 8) | (raw[j + 2] << 16) | (raw[j + 3] << 24))
        }
        return move data
    }
    x = hostileNext(w[k + 2])
    mode = w[k + 1]
    for i in 0..data.len {
        data[i] = u32(hostileValue(mode, w[k + 2], x, i, 0xffffffff))
        x = hostileNext(x)
    }
    return move data
}
fn hostileText(w: u64[], k: u64) -> string {
    if w[k + 1] == 99 {
        r = readFile("recorded" + text(w[k + 2]))
        if !r.ok { fail(r.error) }
        return r.value
    }
    out = ""
    x = hostileNext(w[k + 2])
    // Mode 3 keeps to the letters of the short lines. Others add pattern syntax.
    letters = "abcdefgh.[]*()|+?^$-"
    range = letters.len
    if w[k + 1] == 3 { range = 4 }
    for i in 0..w[k] {
        at = (x >> 33) % range
        letter = slice(letters, at, at + 1)
        out = out + letter.value
        x = hostileNext(x)
    }
    return out
}
fn hostileVector(w: u64[], k: u64, mut out: byteVector) {
    x = hostileNext(w[k + 2])
    for i in 0..w[k] {
        push(mut out, hostileValue(w[k + 1], w[k + 2], x, i, 255))
        x = hostileNext(x)
    }
}
fn hostileSum(data: u8[]) -> u64 {
    h = 14695981039346656037 + data.len
    for c in data { h = (h ^ c) * 1099511628211 }
    return h
}
fn hostileSumVector(data: byteVector) -> u64 {
    h = 14695981039346656037 + data.len
    for c in data { h = (h ^ c) * 1099511628211 }
    return h
}
fn hostileSumWords(data: u64[]) -> u64 {
    h = 14695981039346656037 + data.len
    for c in data { h = (h ^ c) * 1099511628211 }
    return h
}
fn hostileSumUpTo(data: u8[], position: u64) -> u64 {
    end = data.len
    if position < end { end = position }
    return hostileSum(view(data, 0, end)) + position
}
fn hostileSumTo(data: u8[], words: u64[]) -> u64 {
    if words.len == 0 { return hostileSum(data) }
    return hostileSumUpTo(data, words[0])
}
// The same without two ranges, if the array is long enough to hold them.
fn hostileSumBut(data: u64[], length: u64, a: u64, b: u64, c: u64, d: u64) -> u64 {
    if data.len < length { return hostileSumWords(data) }
    h = 14695981039346656037 + data.len
    for i in 0..data.len {
        if (i < a || i >= b) && (i < c || i >= d) { h = (h ^ data[i]) * 1099511628211 }
    }
    return h
}
fn hostileSumHalves(data: u32[]) -> u64 {
    h = 14695981039346656037 + data.len
    for c in data { h = (h ^ u64(c)) * 1099511628211 }
    return h
}
"""
MAKERS = {"u8[]": "hostileBytes", "u64[]": "hostileWords", "u32[]": "hostileHalves"}
SUMS = {"u8[]": "hostileSum", "u64[]": "hostileSumWords", "u32[]": "hostileSumHalves", "Blob": "hostileSum",
        "byteVector": "hostileSumVector"}


class Plan:
    """One generated program. kinds lists the type behind each group of arguments."""
    def __init__(self, library, symbol):
        if symbol not in library.functions:
            raise Uncovered("no such function in the runtime modules")
        self.symbol, self.library = symbol, library
        self.module, self.name, self.call, text, self.result = library.functions[symbol]
        if not self.call:
            raise Uncovered("no user call reaches it by name")
        self.kinds, self.setup, self.marks, self.handlers = [], [], [], []
        self.params, self.named, self.items = [], {}, text
        for item in text:
            name, kind = (x.strip() for x in item.split(":", 1))
            changed = name.startswith("mut ")
            self.params.append((self.make(kind), kind, changed))
            self.named[name.removeprefix("mut ").strip()] = self.params[-1][0]
        known = sorted(n for n in library.constants.get(self.module, ()) if n <= LARGEST)
        self.constants = known or [64]
        self.seeds = []  # argument lists that the kernel accepted
        self.recorded = []  # real arguments, from recorded.py
        self.shared = [n for n, k, m in self.params if k == "u8[]" and not m]
        self.forms = ["owned"] + (["view", "blob"] if self.shared else []) + (["alias"] if len(self.shared) > 1 else [])

    def make(self, kind):
        """Add the statements that build one value and return its name."""
        name = f"p{len(self.setup)}x"
        slot = 2 + SLOTS * len(self.kinds)
        if kind.startswith(("fn(", "scoped fn(")):
            return self.handler(kind)
        if kind == "byteVector":
            self.kinds.append("u8[]")
            self.setup += [f"{name} = byteVector()", f"hostileVector(w, {slot}, mut {name})"]
            self.marks.append((name, kind))
            return name
        if kind in MAKERS:
            value = f"{MAKERS[kind]}(w, {slot})"
            self.marks.append((name, kind))
        elif kind == "u64":
            value = f"w[{slot}]"
        elif kind == "i64":
            value = f"i64(w[{slot}])"
        elif kind == "u32":
            value = f"u32(w[{slot}] & 0xffffffff)"
        elif kind == "bool":
            value = f"w[{slot}] % 2 == 1"
        elif kind == "string":
            value = f"hostileText(w, {slot})"
        elif kind == "Blob":
            self.kinds.append("u8[]")
            self.setup.append(f"{name}b = hostileBytes(w, {slot})")
            self.setup.append(f"{name} = freeze({name}b)")
            self.marks.append((name, kind))
            return name
        else:
            owner, enum, count = self.library.choices(self.module, kind)
            if count:
                self.kinds.append("u64")
                self.setup.append(f"{name} = {owner}.{enum}(w[{slot}] % {count})")
                return name
            found = self.library.record(self.module, kind)
            if not found:
                raise Uncovered(f"cannot build a {kind}")
            fields = [self.make(k) for _, k in self.library.records[found]]
            name = f"p{len(self.setup)}x"
            self.setup.append(f"{name} = {found[0]}.{found[1]}({', '.join(fields)})")
            return name
        self.kinds.append(kind)
        self.setup.append(f"{name} = {value}")
        return name

    def handler(self, kind):
        """Write a function of the given type that depends on what it receives.
        It folds bytes into the state and sometimes stops or fails."""
        name = f"hostileHandler{len(self.handlers)}"
        params, after = enclosed(kind, kind.index("(") + 1)
        result = kind[after:].replace("->", "").strip()
        lines, given, states = ["h = 7"], [], []
        for i, param in enumerate(params):
            kind = param.removeprefix("mut ").strip()
            if "." not in kind and (self.library.record(self.module, kind) or self.library.choices(self.module, kind)[2]):
                kind = f"{self.module}.{kind}"
            given.append(f"{'mut ' if param.startswith('mut ') else ''}a{i}: {kind}")
            if kind == "u64":
                lines.append(f"h = h * 31 + a{i}")
            elif kind in SUMS:
                lines.append(f"h = h * 31 + {SUMS[kind]}(a{i})")
            if param == "mut u64[]":
                states.append(f"if a{i}.len != 0 {{ a{i}[h % a{i}.len] = h }}")
            elif param == "mut byteVector":
                states.append(f"push(mut a{i}, h & 255)")
        lines += states
        if result == "Result<bool>":
            lines += ['if h % 67 == 1 { return failure("handler refused") }', "return success(h % 61 != 1)"]
        elif result == "Result<Blob>":
            lines += ['if h % 5 == 1 { return failure("handler refused") }', "return success(freeze(heap(h % 70)))"]
        elif result in ("Result", "Result<string>"):
            lines += ['if h % 5 == 1 { return failure("handler refused") }', "return success(text(h))"]
        elif result == "u64":
            lines.append("return h")
        elif result:
            raise Uncovered(f"cannot write a handler that returns {result}")
        self.handlers.append(f"fn {name}({', '.join(given)}) {'-> ' + result if result else ''} {{\n" + "\n".join(lines) + "\n}\n")
        return name

    def show(self, name, kind, depth=0):
        """Statements that print one value of a known type."""
        if kind in ("u64", "i64", "bool", "string", "f64"):
            return [f"print({name})"]
        if kind == "u32":
            return [f"print(u64({name}))"]
        if kind in SUMS:
            return [f"print({SUMS[kind]}({name}))"]
        if kind == "Result" or kind.startswith("Result<"):
            inner = kind[7:-1] if kind != "Result" else "string"
            return [f"print({name}.ok)", f"if {name}.ok {{", f"v{depth}x = {name}.value",
                    *self.show(f"v{depth}x", inner, depth + 1), "} else { " + f"print({name}.error)" + " }"]
        found = self.library.record(self.module, kind)
        if not found:
            raise Uncovered(f"cannot print a {kind}")
        lines = []
        for field, k in self.library.records[found]:
            local = f"f{depth}{field}"
            lines += [f"{local} = {name}.{field}", *self.show(local, k, depth + 1)]
        return lines

    def invoke(self, form):
        given = []
        for name, kind, changed in self.params:
            value = ("mut " if changed else "") + name
            if name in self.shared:
                slot = 2 + SLOTS * self.slots[name]
                value = {"owned": name, "blob": name + "z", "alias": self.shared[0],
                         "view": f"view({name}, w[{slot + 3}], w[{slot + 4}])"}[form]
            given.append(value)
        call = self.call.format(*given) if "{" in self.call else f"{self.call}({', '.join(given)})"
        if not self.result:
            return [call]
        keep = ["returned = r & 0xffffffff"] if self.symbol in RETURNED else []
        return [f"r = {call}", *keep, *self.show("r", self.result)]

    def total(self, name, kind):
        """An expression for everything in an array except its scratch areas."""
        buffer, words = (self.named.get(n) for n in ENDS.get(self.symbol, ("", "")))
        if name == buffer:
            return f"hostileSumTo({name}, {words})"
        if self.symbol in RETURNED and name == self.named[RETURNED[self.symbol]]:
            return f"hostileSumUpTo({name}, returned)"
        ranges = special(SCRATCH, self.symbol) if kind == "u64[]" else None
        if not ranges:
            return f"{SUMS[kind]}({name})"
        known = [[self.library.named[self.module, c] for c in r] for r in ranges]
        known = (known + [[0, 0, 0]])[:2]
        return f"hostileSumBut({name}, {known[0][2]}, {known[0][0]}, {known[0][1]}, {known[1][0]}, {known[1][1]})"

    def source(self):
        self.slots = {}
        for line in self.setup:
            m = re.match(r"(\w+) = \w+\(w, (\d+)\)$", line)
            if m:
                self.slots[m[1]] = (int(m[2]) - 2) // SLOTS
        modules = {self.module} if "{" not in self.call else set()
        if "." in self.call:
            modules = {self.module, self.call.split(".")[0]}
        lines = [f"import {m}" for m in sorted(modules - {""})] + [HELPERS, *self.handlers, "fn hostileCall(w: u64[]) {", "form = w[1]",
                 *filter(None, [special(PRELUDE, self.symbol)]), "before = heap(64)", *self.setup, "after = heap(64)"]
        if self.symbol in RETURNED:
            lines.append("returned = 0")
        for i, form in enumerate(self.forms):
            lines.append(f"if form == {i} {{")
            if form == "blob":
                lines += [f"{n}z = freeze({n})" for n in self.shared]
            lines += [*self.invoke(form), "}"]
        # A stray write shows up in another buffer, now or after more allocation.
        lines += ["for i in 0..4 {", "churn = heap(70000 + i)", "churn[i] = 1", "}"]
        finish = special(FINISH, self.symbol)
        marks = [] if finish else self.marks
        if finish:
            lines += ['print("finishing")', finish.format(**self.named)]
        lines += [f"print({self.total(n, k)})" for n, k in [("before", "u8[]"), ("after", "u8[]"), *marks]]
        lines += ["}", "fn main() {", "jobs = readFile(arg(1))?", "at = 0", "done = 0", "while at < jobs.len {",
                  f"w = array({2 + SLOTS * len(self.kinds)})", "at = hostileLine(jobs, at, mut w)",
                  'print("call " + text(done))', "hostileCall(w)", "done = done + 1", "}"]
        return "\n".join(lines + ["}"]) + "\n"

    def arguments(self, rng):
        """Sizes and offsets around the real lengths, plus values that wrap. Half
        of them change a field or two of a call that the kernel accepted, since a
        random call rarely gets past the checks at its entry."""
        fresh = self.invent(rng)
        if not self.seeds or rng.random() < .5:
            return fresh
        found = list(rng.choice(self.seeds))
        for _ in range(rng.choice((1, 1, 2, 3))):
            i = rng.randrange(len(found))
            step = int(found[i]) + rng.choice((-8, -1, 1, 7, 8, 16))
            found[i] = str(step) if rng.random() < .4 and 0 <= step < WORD and i else fresh[i]
        return found

    def invent(self, rng):
        sizes = []
        for kind in self.kinds:
            pick = rng.random()
            if pick < .15 and kind != "string":  # Wide loops need long input.
                sizes.append(rng.choice((2048, 4095, 65536, 65537, 70_000, 131_072)))
            elif pick < .3:
                sizes.append(min(LARGEST, rng.choice(self.constants) + rng.choice((-1, 0, 0, 1))))
            elif pick < .45 and kind == "u64[]":  # a workspace is often the largest thing in a module
                sizes.append(self.constants[-1])
            elif pick < .7:
                sizes.append(rng.choice((0, 1, 2, 7, 8, 15, 16, 17, 31, 64, 65, 127, 256, 257, 300, 1024, 4096, 5000, 40000)))
            else:
                sizes.append(rng.randrange(200))
        longest = [s for s, k in zip(sizes, self.kinds) if k.endswith("]")] or [64]
        values = [rng.randrange(len(self.forms))]
        for size, kind in zip(sizes, self.kinds):
            near = rng.choice(longest)
            if kind.endswith("]") or kind == "string":
                if kind == "string":
                    size = rng.choice((0, 1, 1, 2, 3, 5, 8, 17, 33, 70))
                start = rng.choice((0, 1, rng.randrange(size + 1), size))
                count = size - min(start, size)
                if rng.random() < .1:
                    count = rng.choice((count + 1, WORD - 1, WORD - start, 1 << 63))
                elif rng.random() < .5:
                    count = rng.randrange(count + 1)
                if kind in ("u32[]", "u64[]"):  # Entries are often positions in another array.
                    mode = rng.choice((0, 1, 2, 4, 5, 6, 6, 8, 8, 1000 + near, 1000 + near))
                else:
                    mode = rng.choice((0, 1, 1, 2, 3, 3, 3, 4, 5, 6, 7, 7, 7))
                values += [size, mode, rng.randrange(1 << 32), start, count]
            else:
                pick = rng.random()
                if pick < .4:
                    value = rng.randrange(near + 1)
                elif pick < .5:
                    value = rng.choice(self.constants)
                elif pick < .75:
                    value = rng.choice((0, 1, 2, 3, 4, 6, 8, 9, 16, 32, 255, 256, max(near, 1) - 1, near, near + 1, near + 16))
                else:
                    value = rng.choice((WORD - 1, WORD - 8, WORD - 16, WORD - 64, WORD - max(near, 1), 1 << 63,
                                        (1 << 63) - 1, (1 << 63) + near, 1 << 61, 1 << 60, 1 << 32, (1 << 32) - 1, 1 << 31,
                                        rng.randrange(WORD)))
                values += [value, 0, 0, 0, 0]
        return [str(v) for v in values]


def mark(folder, library, symbols):
    """Make the Vela body of each hooked function say that it ran, in a private
    copy, so that a test knows which calls the kernel answered by itself."""
    for symbol in symbols:
        if symbol not in library.home:
            continue
        path, name = library.home[symbol]
        path = Path(folder, "packages/vela/src/runtime", path.name)
        text = path.read_text()
        start = re.search(rf"^fn {name}\(", text, re.M).end()
        # Comments can sit between parameters, so blank them without moving anything.
        plain = re.sub(r"//[^\n]*", lambda m: " " * len(m[0]), text)
        at = plain.index("{", enclosed(plain, start)[1]) + 1
        path.write_text(text[:at] + f'\n    print("declined {symbol}")\n' + text[at:])


# Arguments the checker must refuse, because a kernel has no way to detect them.
REFUSED = {
    "a writable view": "fn put(mut d: u8[]) { d[0] = 1 }\nfn main() { a = heap(4)\n put(mut view(a, 0, 2)) }\n",
    "a writable Blob": "fn put(mut d: u8[]) { d[0] = 1 }\nfn main() { a = heap(4)\n b = freeze(a)\n put(mut b) }\n",
    "one buffer read and written": "fn put(mut d: u8[], s: u8[]) { d[0] = s[1] }\nfn main() { a = heap(4)\n put(mut a, a) }\n",
    "a view of the buffer being written":
        "fn put(mut d: u8[], s: u8[]) { d[0] = s[1] }\nfn main() { a = heap(4)\n put(mut a, view(a, 0, 2)) }\n",
    "one buffer written twice":
        "fn put(mut d: u8[], mut s: u8[]) { d[0] = s[1] }\nfn main() { a = heap(4)\n put(mut a, mut a) }\n",
}


def copy(root, folder, kernels):
    """A private copy of a checkout and its built compiler, so that testing a
    teammate's work never writes to it. Without kernels every hook is gone."""
    root, folder = Path(root), Path(folder)
    for name in ("vela", "tools", "packages/vela", "packages/vela-json", ".build/darwin-arm64"):
        if (root / name).exists():
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(["/bin/cp", "-cR", root / name, folder / name], check=True)
    if not kernels:
        for path in (folder / "tools/darwin/native").glob("*.s"):
            path.unlink()
    return folder

