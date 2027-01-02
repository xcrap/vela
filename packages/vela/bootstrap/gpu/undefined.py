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
- No index of 64 bits shows the address a subtraction. Metal's compiler gets
  (n - 1ul) - ulong(j) wrong there. It may hide behind ^ zero, or the helper
  cuts the index to 32 bits. This counts through variables and elements.
- A variable has a value from the start, and a function returns one on every way
  through it. Metal's compiler takes both for granted.

The quick version of a kernel does calculate with signed numbers of 32 bits,
after tests at its start that keep them small. So the reader follows the limits
from there through constants and conversions, and such an operation has to fit.
Where a variable changes, or a function gets or returns a value, only the planner
knows the limits. It also knows that a loop ends before such a divisor is zero.
The reader lists these operations as proofs, and sanitizer_test.py runs them.
Anything else without a limit is refused.

The bodies of the helpers, whose names start with vela_, are not read here.
undefined_test.py runs them. A form that the reader does not know is an error,
because skipping it could hide an operation.
"""
from collections import Counter
import re
from typing import NamedTuple, Optional

TOKEN = re.compile(r"\s+|//[^\n]*|(?P<number>0x[\da-f]+(?:p-?\d+f|[ul]*)|\d+\.\d+f|\d+[ul]*)|(?P<name>[A-Za-z_]\w*(?:::\w+)*)|"
                   r"(?P<sign>\+\+|<<|>>|<=|>=|==|!=|&&|\|\||\|=|[-+*/%&|^~!<>=?:;,.(){}\[\]])")
WIDTH = {"bool": 1, "uchar": 8, "int": 32, "uint": 32, "long": 64, "ulong": 64}
SIGNED = {"int", "long"}
TYPES = {*WIDTH, "float", "uint2", "atomic_uint", "void", "T"}
SPACES = {"const", "device", "thread", "constant", "static", "kernel"}
LEVEL = {"||": 1, "&&": 2, "|": 3, "^": 4, "&": 5, "==": 6, "!=": 6, "<": 7, ">": 7, "<=": 7, ">=": 7, "<<": 8, ">>": 8,
         "+": 9, "-": 9, "*": 10, "/": 10, "%": 10}
# What the functions of Metal itself return. None stands for the type of the argument.
# What a helper returns at most and at least. undefined_test.py checks it.
LIMITS = {"vela_near": (-2**16, 2**16)}
# The tests at the start of a quick version. Behind them a word is at most b,
# or x + a is, which leaves a signed number between -a and b - a. Others say
# what a word is at least.
START = re.compile(r"if \((args\[\d+\]|\w+)(?: \+ (?P<a>\d+)ul)? (?P<op>[<>]) (?P<b>\d+)ul\) return false;")
# A branch that only runs if an unsigned constant is above a number.
INSIDE = re.compile(r"if \((\w+) (?P<op>>|!=) (?P<n>\d+)ul?\) ")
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
    falls: bool = False    # whether 64 bits may come from a subtraction that an address would see
    name: str = ""         # of a variable, a constant or an array


class Function(NamedTuple):
    result: str
    inputs: tuple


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


def common(a, b):
    """The type in which Metal calculates with both."""
    a, b = promoted(a), promoted(b)
    if "float" in (a, b):
        return "float"
    if WIDTH[a] == WIDTH[b]:
        return a if a not in SIGNED else b
    return a if WIDTH[a] > WIDTH[b] else b


class Reader:
    def __init__(self, source, falling=()):
        self.source, self.tokens, self.at = source, tokens(source), 0
        # Variables and arrays by function that may pass on a subtraction. They
        # may do so above the line that shows it, so read starts over with them.
        self.falling = set(falling)
        self.functions, self.problems, self.proofs, self.name = {}, [], [], ""
        self.constants = {}  # outside of functions
        self.known = {}      # limits of arguments from the start of a quick version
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
        self.names, self.known, self.fixed = [self.constants, {}], {}, set()
        self.expect("(")
        inputs = []
        while not self.take(")"):
            inputs.append(self.type())
            name = self.next()
            self.names[1][name] = Value(inputs[-1], changes=True, name=name)
            if self.take("["):
                # An attribute, as in [[buffer(0)]].
                while not self.take("]"):
                    self.next()
                self.expect("]")
            self.take(",")
        self.functions.setdefault(self.name, []).append(Function(result, tuple(inputs)))
        self.expect("{")
        if self.name.startswith("vela_") and result != "void" or self.name.startswith(("vela_report", "vela_join_", "vela_change_")):
            depth = 1
            while depth:
                depth += {"{": 1, "}": -1}.get(self.next(), 0)
        elif not self.block() and result != "void":
            self.at -= 1
            self.complain("may end without a result")
            self.at += 1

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

    def learned(self, line, truth):
        """What a branch may take for granted about a constant in its condition."""
        found = INSIDE.match(line)
        value = found and next((names[found[1]] for names in reversed(self.names) if found[1] in names), None)
        if not self.quick or not value or not value.fixed or value.type not in ("uint", "ulong"):
            return {}
        low, high = value.range or (-1, 0)
        if low < 0:
            low, high = whole(value.type)
        n = int(found["n"])
        if found["op"] == "!=" and n != 0:
            return {}
        low, high = (max(low, n + 1), high) if truth else (low, min(high, n))
        # A branch that never runs says nothing.
        return {found[1]: value._replace(range=(low, high))} if low <= high else {}

    def branch(self, line, truth):
        self.names.append(self.learned(line, truth))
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
            self.value()
            self.expect(")")
            over = self.branch(line, True)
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
            return self.take("else") and self.branch(line, False) and over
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
                falls = value.falls and WIDTH.get(kind) == 64
                if falls and not fixed:
                    self.falling.add((self.name, name))
                self.names[-1][name] = (Value(kind, range=converted(value, kind), changes=value.changes, fixed=True, falls=falls, name=name)
                                        if fixed else Value(kind, changes=True, name=name))
                if fixed and len(self.names) == 3:
                    self.fixed.add(name)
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
            value = self.value()
            self.becomes(target.type, value)
            if value.falls and WIDTH.get(target.type) == 64:
                self.falling.add((self.name, target.name))

    def becomes(self, kind, value):
        if value.type == "float" and kind in WIDTH and kind != "bool":
            self.complain("turns a float into an integer")

    # Expressions

    def value(self, level=0):
        """An expression whose operators bind at least as tightly as level."""
        left = self.unary()
        while LEVEL.get(self.text, 0) > level:
            op = self.next()
            left = self.binary(op, left, self.value(LEVEL[op]))
        if level == 0 and self.take("?"):
            a = self.value()
            self.expect(":")
            b = self.value()
            kind = common(a.type, b.type)
            both = [converted(a, kind), converted(b, kind)]
            return Value(kind, range=None if None in both else (min(low for low, _ in both), max(high for _, high in both)), changes=a.changes or b.changes,
                         falls=WIDTH.get(kind) == 64 and (a.falls or b.falls))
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
        kind, changes = common(a.type, b.type), a.changes or b.changes
        if LEVEL[op] in (6, 7):
            return Value("bool")
        result = self.arithmetic(op, kind, changes, a, b)
        if op == "^" and b.name == "zero":
            return result
        return result._replace(falls=WIDTH.get(kind) == 64 and (op in "-/%^" or a.falls or b.falls))

    def arithmetic(self, op, kind, changes, a, b):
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
        if b.range is None or b.range[0] < 0 or b.range[1] >= WIDTH[kind]:
            self.complain(f"shifts {WIDTH[kind]} bits by a count that may be larger")
        self.note(f"{kind} {op} " + ("literal" if b.literal is not None else "count"))
        result = Value(kind, changes=a.changes or b.changes, falls=WIDTH[kind] == 64 and a.falls)
        if op == "<<" or b.literal is None:
            return result
        low, high = actual(a, kind)
        return result._replace(range=(low >> b.literal, high >> b.literal))

    def divide(self, op, kind, a, b):
        y = converted(b, kind)
        self.note(f"{kind} {op} " + ("literal" if b.literal is not None else "number"))
        result = Value(kind, changes=a.changes or b.changes)
        if y is None or y[0] < 1:
            what = "divides by what may be zero" + (" or -1" if kind in SIGNED else "")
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
            result = Value(kind, range=calculated("-", (0, 0), converted(a, kind)) if op == "-" else None, changes=a.changes, falls=WIDTH.get(kind) == 64)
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
        # A large number stands for a negative one.
        return Value(kind, word, (word, word), falls=WIDTH[kind] == 64 and not 0 <= word < 1 << 31)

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
                found = names[name]
                return found._replace(falls=found.falls or (self.name, name) in self.falling)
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
                a = Value(a.type[:-1], range=(0, 255) if a.type == "uchar*" else None, falls=a.falls, name=a.name)
            elif self.take("."):
                if a.type != "uint2" or self.next() not in "xy":
                    raise Unknown(f"{self.name}: unknown part: {self.line()}")
                a = Value("uint")
            else:
                return a

    def address(self, place):
        if place.falls and WIDTH[place.type] == 64:
            self.complain("shows an address a subtraction in 64 bits")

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
            # 32 bits end a subtraction, unless the result is negative.
            wide = WIDTH.get(inputs[0].type) == 64
            return Value(name, word if word is not None and name in WIDTH and 0 <= word < 1 << (WIDTH[name] - 1) else None,
                         converted(inputs[0], name), inputs[0].changes,
                         falls=WIDTH.get(name) == 64 and (inputs[0].falls if wide else inputs[0].type in SIGNED and word is None))
        if name in BUILTIN:
            kind = BUILTIN[name] or promoted(inputs[0].type)
            return Value(kind, falls=WIDTH.get(kind) == 64 and name != "popcount" and any(x.falls for x in inputs))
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
                result = kinds[0].rstrip("*") if function.result == "T" else function.result
                # vela_far cuts its index off. The rest of an address is the array.
                same = name in ("vela_load", "vela_far", "vela_apart")
                if name == "vela_load" or name.startswith("vela_change_"):
                    self.address(inputs[1])
                return Value(result, range=LIMITS.get(name), changes=changes, falls=WIDTH.get(result) == 64 and (inputs[0].falls if same else True))
        raise Unknown(f"{self.name}: unknown call of {name} with {', '.join(kinds)}: {self.line()}")


def body(source):
    """The part after the header, without what only the preprocessor needs."""
    lines = source.split("\n")
    kept = [line for line in lines if not line.startswith(("#", "using "))]
    return re.sub(r"template <typename T> ", "", "\n".join(kept))


def read(source):
    """A Reader for a Metal source, which is empty if no loop was selected."""
    text = body(source)
    reader, known = Reader(text), set()
    while reader.falling != known:
        known = reader.falling
        reader = Reader(text, known)
    if source and not reader.functions:
        raise Unknown("no function")
    return reader


def problems(source):
    return read(source).problems
