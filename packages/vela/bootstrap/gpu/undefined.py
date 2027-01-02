"""Read generated Metal and name every operation that Metal leaves undefined.

Vela defines what its integers do at every edge, and Metal does not. The shader
avoids the difference with a mask, a conversion or a helper function. A program
on one Mac cannot tell whether such a guard is there, because its compiler and
device often give the result that Vela wants anyway. So this reader works out
the type of every expression and looks for the guard itself:

- A shift count is a literal below the width of the shifted number, or ends in
  a mask that keeps it below.
- Nothing that can overflow is calculated with signed numbers. Metal's compiler
  assumes that it cannot happen and turns x + 1 > x into true.
- A division has a literal as its divisor or goes through a helper. The literal
  is not zero, and a signed one is not negative, because the lowest number
  divided by -1 overflows.
- No float becomes an integer directly, since it may be out of range.
- A literal fits its type.
- An address does not show how its index was calculated, because Metal's
  compiler gets some of them wrong. The index ends in ^ zero, whether it has 32
  or 64 bits. Only a literal, or a constant for one, may stand there by itself.
- The zero is the last word of args, and a function that needs it gets this word
  and no other. Otherwise Metal's compiler knows it, and it hides nothing.
- A variable has a value from the start, and a function returns one on every way
  through it. Metal's compiler takes both for granted.

The quick version of a kernel does calculate with signed numbers of 32 bits,
after tests at its start that keep them small. So the reader follows the limits
from there through constants and conversions, and such an operation has to fit.
Where a variable changes, or a function gets or returns a value, only the planner
knows the limits. It also knows that a loop ends before such a divisor is zero,
and which variable is small enough to be a shift count without a mask.
The reader lists these operations as proofs, and sanitizer_test.py runs them.
Anything else without a limit is refused.

Of the helpers, whose names start with vela_, only the addresses are read here.
undefined_test.py runs them, but a CPU finds every element. A form that the reader does not know is an error,
because skipping it could hide an operation.
"""
from collections import Counter
import itertools
import re
from typing import NamedTuple, Optional

TOKEN = re.compile(r"\s+|//[^\n]*|(?P<number>0x[\da-f]+(?:p-?\d+f|[ul]*)|\d+\.\d+f|\d+[ul]*)|(?P<name>[A-Za-z_]\w*(?:::\w+)*)|"
                   r"(?P<sign>\+\+|<<|>>|<=|>=|==|!=|&&|\|\||\|=|[-+*/%&|^~!<>=?:;,.(){}\[\]])")
WIDTH = {"bool": 1, "uchar": 8, "int": 32, "uint": 32, "long": 64, "ulong": 64}
SIGNED = {"int", "long"}
ZERO = re.compile(r"const uint zero = uint\(args\[\d+\]\);")
TYPES = {*WIDTH, "float", "uint2", "atomic_uint", "void", "T"}
SPACES = {"const", "device", "thread", "threadgroup", "constant", "static", "kernel"}
LEVEL = {"||": 1, "&&": 2, "|": 3, "^": 4, "&": 5, "==": 6, "!=": 6, "<": 7, ">": 7, "<=": 7, ">=": 7, "<<": 8, ">>": 8,
         "+": 9, "-": 9, "*": 10, "/": 10, "%": 10}
# What the functions of Metal itself return. None stands for the type of the argument.
# What a helper returns at most and at least. undefined_test.py checks it.
LIMITS = {"vela_near": (-2**16, 2**16)}
# These divide a signed number by a power of two.
SHIFTS = {"vela_shift_divide": "/", "vela_shift_remainder": "%"}
# These divide any numbers. They test the divisor only if they get a trap word.
DIVISIONS = {"vela_divide": "/", "vela_remainder": "%"}
# The tests at the start of a quick version. Behind them a word is at most b,
# or x + a is, which leaves a signed number between -a and b - a. Others say
# what a word is at least.
START = re.compile(r"if \((args\[\d+\]|\w+)(?: \+ (?P<a>\d+)ul)? (?P<op>[<>]) (?P<b>\d+)ul\) return false;")
# A condition for an unsigned constant that is above a number.
ABOVE = re.compile(r"(\w+) (?P<op>>|!=) (?P<n>\d+)ul?")
# A name for a word of the call, and the index of a range, which has its start
# in one word and its end in the next one. The bridge runs no thread behind it.
WORD = re.compile(r"const ulong \w+ = (args\[\d+\]);")
INDEX = re.compile(r"const uint \w+ = uint\(args\[(1|3)\]\) \+ at(\.[xy])?;")
# The length of an array or the end of a loop, as the quick version names them.
SIZE = re.compile(r"(len|end|from)_\w")
BUILTIN = {"popcount": None, "min": None, "max": None, "abs": None, "fabs": "float", "precise::sqrt": "float"}


class Unknown(Exception):
    pass


class Value(NamedTuple):
    type: str
    literal: Optional[int] = None  # of an integer
    # The least and the greatest integer that it can be. For an unsigned type
    # this leaves out multiples of 2^32 or 2^64, so -1 stands for the largest.
    range: Optional[tuple] = None
    changes: bool = False  # whether it comes from a variable, a parameter or a function
    fixed: bool = False    # whether it is the value of a constant
    hidden: bool = False   # whether it ends in ^ zero, or is a constant for a literal
    zero: bool = False     # whether it is the zero itself


class Function(NamedTuple):
    result: str
    inputs: tuple
    names: tuple


def hides(name):
    """Whether the second number for a helper is the index of an element."""
    return name == "vela_load" or name.startswith(("vela_change_", "vela_table_")) and name != "vela_change_halves"


def tokens(source):
    at, found = 0, []
    while at < len(source):
        match = TOKEN.match(source, at)
        if not match:
            raise Unknown(f"unknown text: {source[at:at + 40]!r}")
        if match.lastgroup:
            found.append((match.lastgroup, match[0], at))
        at = match.end()
    return found + [("end", "", at)]


def promoted(kind):
    return "int" if kind in ("bool", "uchar") else kind


def whole(kind):
    """The limits of a type."""
    low = -(1 << WIDTH[kind] - 1) if kind in SIGNED else 0
    return low, low + (1 << WIDTH[kind]) - 1


def holds(kind, limits):
    """Whether a type has room for every number between the limits."""
    return whole(kind)[0] <= limits[0] and limits[1] <= whole(kind)[1]


def actual(value, kind):
    """The limits of a number in this type, without the other form of range."""
    known = converted(value, kind)
    return whole(kind) if known is None or not holds(kind, known) else known


def converted(value, kind):
    """What is known about a number after it became one of another type."""
    known = value.range
    if known is None or kind not in WIDTH or value.type not in WIDTH:
        return None
    if value.type not in SIGNED and WIDTH[kind] > WIDTH[value.type] and known[0] < 0:
        return None
    if kind in SIGNED or kind in ("bool", "uchar"):
        return known if holds(kind, known) else None
    return known if known[1] - known[0] < 1 << WIDTH[kind] else None


def calculated(op, a, b):
    """The limits of a sum, a difference or a product without regard to its type."""
    if a is None or b is None:
        return None
    ends = [x + y if op == "+" else x - y if op == "-" else x * y for x in a for y in b]
    return min(ends), max(ends)


def conditions(text):
    """The parts of a condition that all hold where it holds."""
    depth, start, parts, ends = 0, 0, [], []
    for match in re.finditer(r"[()?]|&&|\|\|", text):
        depth += {"(": 1, ")": -1}.get(match[0], 0)
        if depth == 0 and match[0] == ")":
            ends.append(match.end())
        elif depth == 0 and match[0] == "&&":
            parts.append(text[start:match.start()].strip())
            start = match.end()
        elif depth == 0:
            return [text]
    if parts:
        return [part for inner in (*parts, text[start:].strip()) for part in conditions(inner)]
    return conditions(text[1:-1]) if text.startswith("(") and ends == [len(text)] else [text]


def common(a, b):
    """The type in which Metal calculates with both."""
    a, b = promoted(a), promoted(b)
    if "float" in (a, b):
        return "float"
    if WIDTH[a] == WIDTH[b]:
        return a if a not in SIGNED else b
    return a if WIDTH[a] > WIDTH[b] else b


class Reader:
    def __init__(self, source):
        self.source, self.tokens, self.at = source, tokens(source), 0
        self.functions, self.problems, self.proofs, self.name = {}, [], [], ""
        self.constants = {}  # outside of functions
        self.known = {}      # limits of arguments from the start of a quick version
        self.words = {}      # the argument that a constant stands for
        self.fixed = set()   # the constants that a function declares outside of its blocks
        self.seen = {}  # a Counter of the operations in each function
        self.names = [self.constants]
        while self.kind != "end":
            self.item()

    # Tokens

    @property
    def kind(self):
        return self.tokens[self.at][0]

    @property
    def text(self):
        return self.tokens[self.at][1]

    def next(self):
        self.at += 1
        return self.tokens[self.at - 1][1]

    def take(self, text):
        if self.text == text and self.kind != "end":
            self.at += 1
            return True
        return False

    def expect(self, *texts):
        for text in texts:
            if not self.take(text):
                raise Unknown(f"{self.name}: expected {text} in: {self.line()}")

    def line(self):
        place = self.tokens[self.at][2]
        return self.source[self.source.rfind("\n", 0, place) + 1:].split("\n", 1)[0].strip()

    def complain(self, what):
        self.problems.append(f"{self.name}: {what}: {self.line()}")

    def note(self, what):
        self.seen[self.name][what] += 1

    # Functions

    def item(self):
        if self.take("#") or self.text in ("using", "template"):
            raise Unknown(f"unexpected {self.line()}")
        template = False
        result = self.type()
        self.name = self.next()
        if self.take("="):
            value = self.value()
            self.becomes(result, value)
            self.constants[self.name] = Value(result, range=converted(value, result))
            self.expect(";")
            return
        self.seen.setdefault(self.name, Counter())
        self.names, self.known, self.words, self.fixed = [self.constants, {}], {}, {}, set()
        self.expect("(")
        inputs, names = [], []
        while not self.take(")"):
            inputs.append(self.type())
            names.append(self.next())
            self.names[1][names[-1]] = Value(inputs[-1], changes=True, zero=names[-1] == "zero")
            if self.take("["):
                # An attribute, as in [[buffer(0)]].
                while not self.take("]"):
                    self.next()
                self.expect("]")
            self.take(",")
        self.functions.setdefault(self.name, []).append(Function(result, tuple(inputs), tuple(names)))
        self.expect("{")
        if self.name.startswith("vela_") and result != "void" or self.name.startswith(("vela_report", "vela_join_", "vela_change_", "vela_table_", "vela_hold_")):
            self.helper({name for name, kind in zip(names, inputs) if "*" in kind}, names[1] if hides(self.name) else None)
        elif not self.block() and result != "void":
            self.at -= 1
            self.complain("may end without a result")
            self.at += 1

    def helper(self, pointers, guarded):
        """Read a helper up to its end, but only what becomes an address. That
        is a literal or the index whose calculation every call hides. A table
        has two words for each number of 64 bits, and those stay within it."""
        depth, form = 1, rf"\d+[ul]*|(2\*)?{guarded}(\+1)?" if self.name.startswith("vela_table_") else rf"\d+[ul]*|{guarded}"
        while depth:
            before, name = self.tokens[self.at - 1][1], self.next()
            depth += {"{": 1, "}": -1}.get(name, 0)
            if before == "*" and self.text == "=":
                pointers.add(name)
            elif name in pointers and (before in ("+", "-", "*") or self.text not in (",", ")", ";")):
                place = "".join(token[1] for token in itertools.takewhile(lambda token: token[1] not in ("]", ")", ","), self.tokens[self.at + 1:]))
                if before in ("+", "-", "*") or self.text not in ("[", "+") or not re.fullmatch(form, place):
                    self.complain("shows an address how its index was calculated")
            elif name in pointers and hides(self.tokens[self.at - 3][1]) and self.tokens[self.at + 2][1] != ",":
                self.complain("shows an address how its index was calculated")

    def type(self):
        while self.text in SPACES:
            self.next()
        kind = self.next()
        if kind not in TYPES:
            raise Unknown(f"{self.name}: unknown type {kind} in: {self.line()}")
        if self.take("*"):
            return kind + "*"
        self.take("&")
        return kind

    @property
    def quick(self):
        """The quick version and the functions written for it."""
        return self.name.startswith("q")

    # Statements

    def block(self):
        """Read the statements up to the closing brace. Like statement, return
        whether a return ends every way through them."""
        self.names.append({})
        over = False
        while not self.take("}"):
            over = self.statement() or over
        self.names.pop()
        return over

    def learned(self, condition, truth):
        """What may be taken for granted about constants after a condition."""
        parts, known = conditions(condition), {}
        for found in map(ABOVE.fullmatch, parts if truth or len(parts) == 1 else []):
            value = found and next((names[found[1]] for names in (known, *reversed(self.names)) if found[1] in names), None)
            if not self.quick or not value or not value.fixed or value.type not in ("uint", "ulong"):
                continue
            low, high = value.range or (-1, 0)
            if low < 0:
                low, high = whole(value.type)
            n = int(found["n"])
            if found["op"] == "!=" and n != 0:
                continue
            low, high = (max(low, n + 1), high) if truth else (low, min(high, n))
            # A branch that never runs says nothing.
            if low <= high:
                known[found[1]] = value._replace(range=(low, high))
        return known

    def since(self, start):
        """The text from a token up to the current one."""
        return self.source[self.tokens[start][2]:self.tokens[self.at][2]].strip()

    def branch(self, condition, truth):
        self.names.append(self.learned(condition, truth))
        over = self.statement()
        self.names.pop()
        return over

    def statement(self):
        if self.take("{"):
            return self.block()
        if self.take("return"):
            if not self.take(";"):
                self.becomes(self.functions[self.name][-1].result, self.value())
                self.expect(";")
            return True
        line, outer = self.line(), len(self.names) == 3
        if self.take("if"):
            self.expect("(")
            first = self.at
            self.value()
            condition = self.since(first)
            self.expect(")")
            over = self.branch(condition, True)
            start = START.fullmatch(line)
            if start and outer and self.quick:
                word, below = start[1], int(start["a"] or 0)
                limits = (-below, int(start["b"]) - below)
                before = self.known.get(word) if word.startswith("args[") else self.names[2][word].range if word in self.fixed else None
                if start["op"] == "<":
                    low, high = whole("ulong") if before is None or before[0] < 0 else before
                    limits = (max(low, int(start["b"])), high) if below == 0 else before
                elif before is not None and 0 <= before[0] <= limits[1] and below == 0:
                    limits = (before[0], min(before[1], limits[1]))
                if word.startswith("args["):
                    self.known[word] = limits
                elif word in self.fixed:
                    self.names[2][word] = self.names[2][word]._replace(range=limits)
                    if word in self.words:
                        self.known[self.words[word]] = limits
            return self.take("else") and self.branch(condition, False) and over
        if self.take("while"):
            self.expect("(")
            self.value()
            self.expect(")")
            self.statement()
        elif self.take("do"):
            self.statement()
            self.expect("while", "(")
            self.value()
            self.expect(")", ";")
        elif self.take("for"):
            self.expect("(")
            self.names.append({})
            self.simple()
            self.value()
            self.expect(";")
            self.change()
            self.expect(")")
            self.statement()
            self.names.pop()
        elif self.text in ("break", "continue"):
            self.next()
            self.expect(";")
        else:
            self.simple()
        return False

    def simple(self):
        """A declaration or an expression with its semicolon."""
        if self.text == "const" or (self.text in TYPES and self.tokens[self.at + 1][0] == "name"):
            fixed = self.text == "const"
            kind = self.type()
            while True:
                name = self.next()
                self.expect("=")
                value = self.value()
                self.becomes(kind, value)
                index = INDEX.fullmatch(self.line())
                if index and self.quick and index[2] in (None, ".y" if index[1] == "1" else ".x"):
                    end = self.known.get(f"args[{int(index[1]) + 1}]")
                    if end and 0 <= end[0] and 0 < end[1] <= 1 << 32:
                        value = value._replace(range=(0, end[1] - 1))
                self.names[-1][name] = Value(kind, range=converted(value, kind), changes=value.changes, fixed=True, hidden=value.hidden or value.literal is not None, zero=name == "zero") if fixed else Value(kind, changes=True)
                if name == "zero" and not ZERO.fullmatch(self.line()):
                    self.complain("lets Metal know the zero")
                if fixed and len(self.names) == 3:
                    self.fixed.add(name)
                    if word := WORD.fullmatch(self.line()):
                        self.words[name] = word[1]
                if not self.take(","):
                    break
        else:
            self.change()
        self.expect(";")

    def change(self):
        """An assignment, a store, a step of a loop or a call."""
        target = self.unary()
        if self.take("++"):
            if target.type in SIGNED:
                self.signed("counts with a signed number", target)
        elif self.take("=") or self.take("|="):
            self.becomes(target.type, self.value())

    def becomes(self, kind, value):
        if value.type == "float" and kind in WIDTH and kind != "bool":
            self.complain("turns a float into an integer")

    # Expressions

    def value(self, level=0):
        """An expression whose operators bind at least as tightly as level."""
        first = self.at
        left = self.unary()
        while LEVEL.get(self.text, 0) > level:
            # The right side of && only runs if the left one holds.
            self.names.append(self.learned(self.since(first), True) if self.text == "&&" else {})
            op = self.next()
            right = self.value(LEVEL[op])
            self.names.pop()
            left = self.binary(op, left, right)
        if level == 0 and self.take("?"):
            a = self.value()
            self.expect(":")
            b = self.value()
            kind = common(a.type, b.type)
            both = [converted(a, kind), converted(b, kind)]
            return Value(kind, range=None if None in both else (min(low for low, _ in both), max(high for _, high in both)), changes=a.changes or b.changes)
        return left

    def binary(self, op, a, b):
        if op in ("&&", "||"):
            return Value("bool")
        if "*" in a.type + b.type:
            # The address of an element.
            if op != "+" or "*" in b.type:
                raise Unknown(f"{self.name}: calculates with addresses: {self.line()}")
            return Value(a.type)
        if op in ("<<", ">>"):
            return self.shift(op, a, b)
        if op == "^" and [token[1] for token in self.tokens[self.at - 2:self.at]] == ["^", "zero"]:
            return Value(common(a.type, b.type), changes=a.changes, hidden=True)
        kind, changes = common(a.type, b.type), a.changes or b.changes
        if LEVEL[op] in (6, 7):
            return Value("bool")
        if op == "&":
            most = min((x for x in (a.literal, b.literal) if x is not None and x >= 0), default=None)
            return Value(kind, range=None if most is None else (0, most), changes=changes)
        if op in "|^" or kind == "float":
            return Value(kind, changes=changes)
        if op in "/%":
            return self.divide(op, kind, a, b)
        result = Value(kind, range=calculated(op, converted(a, kind), converted(b, kind)), changes=changes)
        if kind in SIGNED:
            self.signed(f"calculates {op} with signed numbers", result)
        self.note(f"{kind} {op}")
        return result._replace(range=converted(result, kind))

    def signed(self, what, result):
        """An operation that must not overflow, and what it gives."""
        if self.quick and result.range is None and result.changes:
            self.proofs.append(f"{self.name}: {what}: {self.line()}")
        elif not self.quick or result.range is None or not holds(result.type, result.range):
            self.complain(what)

    def shift(self, op, a, b):
        kind = promoted(a.type)
        if kind not in WIDTH or b.type not in WIDTH:
            raise Unknown(f"{self.name}: shifts {a.type} by {b.type}: {self.line()}")
        if kind in SIGNED and op == "<<":
            self.complain("shifts a signed number left")
        what = f"shifts {WIDTH[kind]} bits by a count that may be larger"
        # A guard is a mask of 31 or 63. A larger one is part of the program.
        if self.quick and b.changes and (b.range is None or b.range[1] > 127):
            self.proofs.append(f"{self.name}: {what}: {self.line()}")
        elif b.range is None or b.range[0] < 0 or b.range[1] >= WIDTH[kind]:
            self.complain(what)
        self.note(f"{kind} {op} " + ("literal" if b.literal is not None else "count"))
        result = Value(kind, changes=a.changes or b.changes)
        if op == "<<" or b.literal is None:
            return result
        low, high = actual(a, kind)
        return result._replace(range=(low >> b.literal, high >> b.literal))

    def divide(self, op, kind, a, b, helped=False):
        """A division, or a helper for one that handles -1 but not zero."""
        y = converted(b, kind)
        if not helped:
            self.note(f"{kind} {op} " + ("literal" if b.literal is not None else "number"))
        result = Value(kind, changes=a.changes or b.changes)
        if helped and y is not None and y[1] < 0:
            return result
        if y is None or y[0] < 1:
            what = "divides by what may be zero" + (" or -1" if kind in SIGNED and not helped else "")
            if self.quick and y is None and b.changes:
                self.proofs.append(f"{self.name}: {what}: {self.line()}")
            else:
                self.complain(what)
            return result
        # Both round toward zero, and a remainder has the sign of the first number.
        low, high = actual(a, kind)
        if op == "%":
            return result._replace(range=(max(low, 1 - y[1]) if low < 0 else 0, min(high, y[1] - 1) if high > 0 else 0))
        return result._replace(range=(-(-low // y[0]) if low < 0 else low // y[1], high // y[0] if high > 0 else -(-high // y[1])))

    def unary(self):
        if self.kind == "sign" and self.text in "-~!*":
            op = self.next()
            negative = op == "-" and self.kind == "number"
            a = self.postfix(self.number(negative)) if negative else self.unary()
            if negative:
                return a
            if op == "!":
                return Value("bool")
            if op == "*":
                if "*" not in a.type:
                    raise Unknown(f"{self.name}: no address: {self.line()}")
                return Value(a.type[:-1])
            kind = promoted(a.type)
            result = Value(kind, range=calculated("-", (0, 0), converted(a, kind)) if op == "-" else None, changes=a.changes)
            if op == "-" and kind in SIGNED:
                self.signed("negates a signed number", result)
            if kind != "float":
                self.note(f"{kind} {op}")
            return result._replace(range=converted(result, kind))
        return self.postfix(self.primary())

    def number(self, negative=False):
        text = self.next()
        if text.endswith("f") and ("." in text or "p" in text):
            return Value("float")
        digits = text.rstrip("ul")
        kind = {"": "int", "u": "uint", "l": "long", "ul": "ulong"}[text[len(digits):]]
        word = int(digits, 0)
        if word >> (WIDTH[kind] - (kind in SIGNED)):
            self.complain(f"has a literal that does not fit {kind}")
        if negative and kind not in SIGNED:
            raise Unknown(f"{self.name}: a negative literal without a sign: {self.line()}")
        word = -word if negative else word
        return Value(kind, word, (word, word))

    def primary(self):
        if self.kind == "number":
            return self.number()
        if self.take("("):
            if self.text in SPACES:
                # Another view of an address.
                kind = self.type()
                self.expect(")")
                self.unary()
                return Value(kind)
            inside = self.value()
            self.expect(")")
            return inside
        if self.kind != "name":
            raise Unknown(f"{self.name}: unknown expression at {self.text!r}: {self.line()}")
        name = self.next()
        if name in ("true", "false"):
            return Value("bool")
        if name == "as_type":
            self.expect("<")
            kind = self.type()
            self.expect(">")
            return self.reinterpreted(kind, self.arguments())
        if self.text == "(":
            return self.call(name, self.arguments())
        if name == "args" and self.take("["):
            place = self.value()
            self.expect("]")
            return Value("ulong", range=self.known.get(f"args[{place.literal}]"))
        for names in reversed(self.names):
            if name in names:
                return names[name]
        raise Unknown(f"{self.name}: unknown name {name}: {self.line()}")

    def arguments(self):
        self.expect("(")
        found = []
        while not self.take(")"):
            found.append(self.value())
            self.take(",")
        return found

    def postfix(self, a):
        while True:
            if self.take("["):
                place = self.value()
                self.expect("]")
                if "*" not in a.type or place.type not in WIDTH:
                    raise Unknown(f"{self.name}: no element: {self.line()}")
                self.address(place)
                a = Value(a.type[:-1], range=(0, 255) if a.type == "uchar*" else None)
            elif self.take("."):
                if a.type != "uint2" or self.next() not in "xy":
                    raise Unknown(f"{self.name}: unknown part: {self.line()}")
                a = Value("uint")
            else:
                return a

    def address(self, place):
        if not place.hidden and place.literal is None:
            self.complain("shows an address how its index was calculated")

    def reinterpreted(self, kind, inputs):
        if len(inputs) != 1 or {kind, inputs[0].type} - {"uint", "float", "int"}:
            raise Unknown(f"{self.name}: unknown as_type: {self.line()}")
        return Value(kind)

    def call(self, name, inputs):
        if name in TYPES:
            size = self.tokens[self.at - 1][1] == ")" and SIZE.match(self.tokens[self.at - 2][1]) and self.tokens[self.at - 3][1] == "("
            if len(inputs) != 1:
                raise Unknown(f"{self.name}: unknown conversion: {self.line()}")
            self.becomes(name, inputs[0])
            if self.quick and name == "int" and WIDTH.get(inputs[0].type) == 64:
                # Metal defines this, but the number would be another one.
                self.signed("cuts a number off", Value(name, range=inputs[0].range, changes=inputs[0].changes))
            if self.quick and name == "uint" and size and (inputs[0].range is None or not holds("uint", inputs[0].range)):
                # No array on a Mac for tests is long enough to show this.
                self.complain("cuts a size off")
            # The literal inside ulong(5u), if the type holds it as well.
            word = inputs[0].literal
            if name == "long" and inputs[0].type == "ulong" and word is not None and word >> 63:
                # The lowest numbers are written like this.
                return Value(name, range=(word - (1 << 64), word - (1 << 64)))
            return Value(name, word if word is not None and name in WIDTH and 0 <= word < 1 << (WIDTH[name] - 1) else None,
                         converted(inputs[0], name), inputs[0].changes)
        if name in BUILTIN:
            return Value(BUILTIN[name] or promoted(inputs[0].type), range=(0, 64) if name == "popcount" else None)
        kinds = tuple(value.type for value in inputs)
        for function in self.functions.get(name, []):
            filled = function.inputs
            if len(filled) != len(kinds):
                continue
            if function.inputs[:1] in (("T",), ("T*",)):
                own = kinds[0].rstrip("*")
                filled = tuple(own + kind[1:] if kind[0] == "T" else kind for kind in filled)
            # A template and a function for long may both fit. They return the same.
            # A template takes a literal like 3 for an unsigned parameter.
            plain = "T" not in function.inputs
            if all(a == b or (a in WIDTH and b in WIDTH and plain) or (a in ("uint", "ulong") and (-1 if value.literal is None else value.literal) >= 0)
                   for a, b, value in zip(filled, kinds, inputs)):
                self.note(f"{name} {kinds[0]}" if kinds else name)
                changes = not name.startswith("vela_") or any(x.changes for x in inputs)
                if hides(name):
                    self.address(inputs[1])
                if any(wanted == "zero" and not value.zero for wanted, value in zip(function.names, inputs)):
                    self.complain("gives a function another word than the zero")
                if name in DIVISIONS and "trap" not in function.names:
                    return self.divide(DIVISIONS[name], kinds[0], *inputs[:2], helped=True)
                if name in SHIFTS:
                    if not 1 <= (inputs[1].literal or 0) <= 62:
                        self.complain("shifts by a count that does not divide")
                    elif inputs[0].type not in SIGNED:
                        self.complain("divides a number without a sign as a signed one")
                    else:
                        by = 1 << inputs[1].literal
                        return self.divide(SHIFTS[name], "long", inputs[0], Value("long", by, (by, by)))
                return Value(kinds[0].rstrip("*") if function.result == "T" else function.result, range=LIMITS.get(name), changes=changes)
        raise Unknown(f"{self.name}: unknown call of {name} with {', '.join(kinds)}: {self.line()}")


def held(source):
    """Leave out what tables.vel puts around the body of a loop, which takes
    nothing from the program but the lengths of its arrays. trap_order.py knows
    its form. In the body, an update that waits counts as one that happens, and
    its index is cut to 32 bits only after it was hidden."""
    source = re.sub(r"^struct vela_held\d+ \{\n.*?^\};\n|^// \w+, with tables\nkernel void vela_k\d+_table\(.*?^\}\n", "", source, flags=re.M | re.S)
    source = re.sub(r"thread vela_held\d+ &held, ", "", source)
    return re.sub(r"vela_hold_(\w+)\((t_\w+), held\.last\d+, held\.change\d+, uint\((at\d+)\), ", r"vela_table_\1(\2, \3, ", source)


def body(source):
    """The part after the header, without what only the preprocessor needs."""
    lines = source.split("\n")
    kept = [line for line in lines if not line.startswith(("#", "using "))]
    return re.sub(r"template <typename T> ", "", "\n".join(kept))


def read(source):
    """A Reader for a Metal source, which is empty if no loop was selected."""
    reader = Reader(body(held(source)))
    if source and not reader.functions:
        raise Unknown("no function")
    return reader


def problems(source):
    return read(source).problems
