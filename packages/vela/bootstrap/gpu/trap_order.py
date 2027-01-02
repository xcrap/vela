"""Read generated Metal and name every place where a thread could store or
finish although it has not looked at what it found.

A kernel notes an index past the end, a division by zero or a number that the
device cannot handle in the variable trap, goes on with a harmless value and
tests trap before the next store and at its end. This reader follows every
branch and loop of the text and knows nothing of how shader.vel decides. So it
finds a test that is missing or stands too early in any program, and needs no
device. A line that it does not know is an error, because skipping it could
hide one.

Every while loop also has to pay for each turn, see budget.vel, because Metal's
compiler assumes that loops end. The line behind a loop that pays has to note in
trap that the budget ran out, and nothing may fill it up again. The reader calls
such a trap spent. A loop that pays for each turn needs no other guard against
it, because nothing is left for its next turn.

It cannot see a check that was never written, such as an index that nobody
compares with a length, or a value that is wrong without a trap.
"""
import re

SET = {"trap": re.compile(r"\btrap \|= "), "low": re.compile(r"\blow = min\(")}
PASSED = re.compile(r"[(,] ?((?:trap|low)(?:, low)?)\)")
TESTS = {"trap != 0": {"trap", "spent"}, "low < vela_enough": {"low"}}
GUARDS = {"trap == 0": {"trap", "spent"}, "low >= vela_enough": {"low"}}
TURN = re.compile(r"vela_turn\([1-9]\d*, left\)")
SPAN = re.compile(r" = vela_span\(.*, [1-9]\d*, left\)")
SPENT = "if (left == 0) trap |= 16u;"
FUNCTION = re.compile(r"^(kernel void|static \w+) (vela_k\d+|quick_k\d+|held_k\d+|q?\d*f?_\w+)\(([^{]*?)\)\n\{\n(.*?)^\}", re.M | re.S)
DECLARED = re.compile(r"(const )?(ulong|long|uint|int|float|bool|uchar) \w+ = .*;")
ASSIGNED = re.compile(r"\w+ (\|)?= .*;")
# The value of a reduction goes into its slot, see combine.vel, and an update
# to an element that threads may share, see scatter.vel and tables.vel. All of
# them are stores.
STORED = re.compile(r"v_\w+\[.*\] = .*;|vela_join_(add|or|xor|and|min|max)\(v_\w+ \+ \d+, (v_\w+|ulong\(v_\w+\))\);|vela_change_(add|or|xor|and)\(v_\w+, at\d+, value\d+\);"
                    r"|vela_hold_(add|or|xor|and)(_wide)?\(t_\w+, held\.last\d+, held\.change\d+, uint\(at\d+\), value\d+\);")
# A version with tables runs the body of its loop from a function, which the
# reader takes for a kernel. Nothing around that may leave before a barrier,
# and every index there ends in ^ zero, see semantics.md.
TABLES = re.compile(r"^kernel void vela_(k\d+)_table\(\n(.*?)\)\n\{\n(.*?)^\}", re.M | re.S)
AROUND = re.compile(r"""(    const uint group = whole\.x \* whole\.y;
)?    const uint zero = uint\(args\[\d+\]\);
(    for \(uint k = own; .*; k \+= group\) atomic_store_explicit\(t_\w+ \+ \(k \^ zero\), .*\);
)+    threadgroup_barrier\(mem_flags::mem_threadgroup\);
    vela_held\d+ held;
    const ulong share = args\[\d+\];
    for \(ulong i = .*; i < end; i\+\+\) held_(k\d+)\(.*\);
(    if \(held\.last\d+ != ~0u\) vela_table_.*\);
)+    threadgroup_barrier\(mem_flags::mem_threadgroup\);
(    for \(uint k = own; .*; k \+= group\) \{
(        const uint all = LOAD\(k \^ zero\), memory_order_relaxed\);
        if \(all != ~?\w+\) atomic_fetch_\w+_explicit\(\(device atomic_uint \*\)v_\w+ \+ \(k \^ zero\), all, memory_order_relaxed\);
|        const uint low = LOAD\(2 \* k \^ zero\), memory_order_relaxed\), high = LOAD\(2 \* k \+ 1 \^ zero\), memory_order_relaxed\);
        vela_change_halves\(\(device atomic_uint \*\)\(v_\w+ \+ \(k \^ zero\)\), ulong\(low\) \| \(ulong\(high\) << 32\)\);
)    \}
)+""".replace("LOAD", r"atomic_load_explicit\(t_\w+ \+ "))


class Unknown(Exception):
    pass


class Reader:
    """One function. kind is kernel, quick for the version that may start over,
    or function, whose caller sees the trap."""
    def __init__(self, name, kind, inputs, body, harmless):
        self.name, self.kind, self.harmless = name, kind, harmless
        self.quick = name.startswith("q")
        self.lines = [line.strip() for line in body.splitlines()]
        self.problems, self.stores, self.exits, self.tests = {}, set(), set(), set()
        self.doubtful = self.descendants(inputs)
        # An argument may have trapped before the function starts.
        filled = [i for i, line in enumerate(self.lines) if re.match(r"(const )?uint left\b|left\b", line)]
        if filled != [i for i in filled[:1] if kind != "function" and self.lines[i].startswith("uint ") and "{" not in "".join(self.lines[:i])]:
            raise Unknown(f"{name}: a budget that is filled up again")
        at, marks, left = self.block(0, frozenset({"trap"} if kind == "function" else ()))
        if at != len(self.lines) or left:
            raise Unknown(f"{name}: unbalanced text")
        if marks is not None:
            self.leave(at, marks)

    def descendants(self, inputs):
        """The names that may hold what a failed access gave, wherever they
        are set. A function may get such a value from its caller."""
        names = set(re.findall(r"(\w+)(?:,|$)", inputs)) if self.kind == "function" else set()
        before = None
        while names != before:
            before = set(names)
            for line in self.lines:
                for name, value in re.findall(r"(\w+) \|?= (.*?)(?:;|, (?=\w+ = )|$)", line.removeprefix("for (")):
                    if self.noted(value) or names & set(re.findall(r"\w+", value)):
                        names.add(name)
        return names

    def complain(self, at, what, marks):
        if marks:
            line = self.lines[at] if at < len(self.lines) else "the end"
            self.problems[at, what] = f"{self.name}: {what} with {' and '.join(sorted(marks))} untested: {line}"

    def leave(self, at, marks):
        self.exits.add(at)
        if self.kind != "function":
            self.complain(at, "finishes", marks - {"stored"})

    def noted(self, text):
        return noted(text, self.harmless)

    def guarded(self, line):
        """What is certainly fine when the body starts, the text that runs
        after this was checked, and whether the loop pays."""
        condition = line.split("; ")[1] if line.startswith("for (") else line[len("while ("):]
        fine, pays = set(), line.startswith("for (") and SPAN.search(line.split("; ")[0]) is not None
        while (part := condition.split(" && ")[0]) in GUARDS or TURN.fullmatch(part):
            fine |= GUARDS.get(part, {"spent"})
            pays = pays or part not in GUARDS
            condition = condition[len(part) + 4:]
        return fine, condition, pays

    def tested(self, condition):
        """What is certainly fine if the condition is false."""
        parts, depth, start = [], 0, 0
        for i, c in enumerate(condition):
            depth += (c == "(") - (c == ")")
            if depth == 0 and condition.startswith(" || ", i):
                parts, start = parts + [condition[start:i]], i + 4
        return frozenset().union(*(TESTS.get(part, ()) for part in parts + [condition[start:]]))

    def block(self, at, marks):
        """Follow the lines up to the end of the block. Return where it ends,
        what is open there, or None if the block always leaves, and what was
        open at each break and continue."""
        left = frozenset()
        while at < len(self.lines) and not self.lines[at].startswith("}"):
            if marks is None:
                raise Unknown(f"{self.name}: text after a jump: {self.lines[at]}")
            line = self.lines[at]
            noted = self.noted(line)
            if re.fullmatch(r"(for|while) \(.*\) \{", line):
                # A trap of an earlier iteration does not get past the guard.
                # The condition behind it may find another one.
                fine, condition, pays = self.guarded(line)
                if line.startswith("while (") and not pays:
                    self.problems[at, "pays"] = f"{self.name}: a turn that costs nothing: {line}"
                inside, before = marks | noted, None
                while inside != before:
                    before = inside
                    after, end, gone = self.block(at + 1, (inside - fine) | self.noted(condition))
                    inside = inside | gone | (end or frozenset())
                if (inside & {"trap", "spent"}) - fine:
                    self.loose(at, line)
                self.close(after)
                if pays:
                    after, inside = after + 1, inside | {"spent"}
                    if self.lines[after:after + 1] != [SPENT]:
                        self.problems[at, "spent"] = f"{self.name}: nothing notes that the budget ran out: {line}"
                        after -= 1
                # The body may not run at all.
                at, marks = after + 1, marks | noted | inside
            elif line == "do {":
                # The body of a kernel with reductions. It runs once, and what
                # was open at a break in it is open behind it.
                after, end, gone = self.block(at + 1, marks)
                if self.lines[after:after + 1] != ["} while (false);"]:
                    raise Unknown(f"{self.name}: a do loop without its end")
                at, marks = after + 1, gone | (end or frozenset())
            elif line == "{":
                # One copy of the body of a short loop, see budget.copies.
                after, marks, gone = self.block(at + 1, marks)
                self.close(after)
                at, left = after + 1, left | gone
            elif re.fullmatch(r"\w+\+\+;", line):
                at += 1
            elif found := re.fullmatch(r"if \((.*)\) \{", line):
                at, marks, gone = self.branch(at, found[1], marks)
                left = left | gone
            elif found := re.fullmatch(r"if \((.*)\) return false;", line):
                clean = self.tested(found[1])
                if clean:
                    self.tests.add(at)
                self.again(at, marks)
                at, marks = at + 1, (marks - clean) | noted
            elif re.fullmatch(r"if \(.*\) trap \|= \d+u;", line):
                at, marks = at + 1, marks | noted
            elif re.fullmatch(r"if \((quick_k\d+\(.*\)|\*\(const device uint \*\)fault != 0)\) return;", line) and not marks:
                at += 1
            elif re.fullmatch(r"vela_report\(fault, .*\);", line):
                at, marks = at + 1, marks - {"trap", "spent", "low"}
            elif line == "return false;" and self.kind == "quick":
                self.again(at, marks)
                at, marks = at + 1, None
            elif line == ("return true;" if self.kind == "quick" else "return;") or (self.kind == "function" and re.fullmatch(r"return .*;", line)):
                self.leave(at, marks)
                at, marks = at + 1, None
            elif line in ("break;", "continue;"):
                at, marks, left = at + 1, None, left | marks
            elif STORED.fullmatch(line) and self.kind != "function":
                self.stores.add(at)
                self.complain(at, "stores", (marks | noted) - {"stored"})
                at, marks = at + 1, marks | noted | {"stored"}
            elif DECLARED.fullmatch(line) or ASSIGNED.fullmatch(line):
                at, marks = at + 1, marks | noted
            else:
                raise Unknown(f"{self.name}: unknown line: {line}")
        return at, marks, left

    def branch(self, at, condition, marks):
        """An if with all that belongs to it. Return like block."""
        noted, clean = self.noted(condition), self.tested(condition)
        if clean:
            self.tests.add(at)
        after, end, left = self.block(at + 1, marks | noted)
        other = (marks - clean) | noted
        again = re.fullmatch(r"\} else if \((.*)\) \{", self.lines[after]) if after < len(self.lines) else None
        if again:
            after, other, gone = self.branch(after, again[1], other)
            left = left | gone
        else:
            if self.lines[after:after + 1] == ["} else {"]:
                after, other, gone = self.block(after + 1, other)
                left = left | gone
            self.close(after)
            after += 1
        return after, None if end is None and other is None else (end or frozenset()) | (other or frozenset()), left

    def close(self, at):
        if at >= len(self.lines) or self.lines[at] != "}":
            raise Unknown(f"{self.name}: unbalanced text")

    def loose(self, at, line):
        """A failed load gives zero, and a limit computed from it may be huge.
        The quick version leaves out the guard if nothing loaded is in it."""
        head = TURN.sub("", line.rsplit("; ", 1)[0])
        # A variable that starts here has nothing to do with others of its name.
        own = set(re.findall(r"(\w+) = ", head))
        if self.quick and not self.noted(head) and not self.doubtful & (set(re.findall(r"\w+", head)) - own):
            return
        self.problems[at, "loops"] = f"{self.name}: loops without looking at trap: {line}"

    def again(self, at, marks):
        if "stored" in marks:
            self.problems[at, "starts over"] = f"{self.name}: starts over after a store: {self.lines[at]}"


def noted(text, harmless):
    """The words that a text may set, itself or in a function that it calls."""
    marks = {mark for mark, form in SET.items() if form.search(text)}
    for found in PASSED.finditer(text):
        # Go back to the parenthesis that this one closes, and to the name.
        depth, at = 1, found.end() - 1
        while depth:
            at -= 1
            depth += (text[at] == ")") - (text[at] == "(")
        if re.search(r"\w*$", text[:at])[0] not in harmless:
            marks.update(found[1].split(", "))
    return frozenset(marks)


def read(source):
    """A Reader for each kernel and function of a Metal source."""
    found, harmless = [], set()
    for head, name, inputs, body in FUNCTION.findall(source):
        # A copy would give each call a budget of its own.
        if re.search(r"(?<!thread )\buint (&?left|trap)\b", inputs):
            raise Unknown(f"{name}: what a function spends or finds is lost: {inputs}")
        kind = "kernel" if head.startswith("kernel") or name.startswith("held_k") else "quick" if name.startswith("quick_k") else "function"
        found.append(Reader(name, kind, inputs, body, harmless))
        # A function may take trap only to end its loops early. Every function
        # stands before its first use.
        if kind == "function" and not any(noted(line, harmless) for line in body.splitlines()):
            harmless.add(name)
    kernels = len(re.findall(r"^kernel void ", source, re.M))
    bodies = [reader.name for reader in found if reader.name.startswith("held_k")]
    around = [(name, AROUND.fullmatch(body)) for name, _, body in TABLES.findall(source)]
    if any(form is None or form[3] != name for name, form in around) or ["held_" + name for name, _ in around] != bodies:
        raise Unknown("a version with tables has an unknown form")
    if sum(reader.kind == "kernel" for reader in found) != kernels:
        raise Unknown("a kernel has an unknown form")
    return found


def problems(source):
    return [text for reader in read(source) for _, text in sorted(reader.problems.items())]
