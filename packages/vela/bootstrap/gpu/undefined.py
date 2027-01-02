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
- A variable has a value from the start, and a function returns one on every way
  through it. Metal's compiler takes both for granted.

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
BUILTIN = {"popcount": None, "min": None, "max": None, "subsat": None, "abs": None, "fabs": "float", "precise::sqrt": "float"}


class Unknown(Exception):
    pass


class Value(NamedTuple):
    type: str
    literal: Optional[int] = None  # of an integer
    most: Optional[int] = None     # a limit that the expression itself shows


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
        self.functions, self.problems, self.name = {}, [], ""
        self.seen = {}  # a Counter of the operations in each function
        self.names = [{}]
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
        self.seen.setdefault(self.name, Counter())
        self.names = [{}]
        self.expect("(")
        inputs = []
        while not self.take(")"):
            inputs.append(self.type())
            self.names[0][self.next()] = inputs[-1]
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

    def statement(self):
        if self.take("{"):
            return self.block()
        if self.take("return"):
            if not self.take(";"):
                self.becomes(self.functions[self.name][-1].result, self.value())
                self.expect(";")
            return True
        if self.take("if"):
            self.expect("(")
            self.value()
            self.expect(")")
            over = self.statement()
            return self.take("else") and self.statement() and over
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
            kind = self.type()
            while True:
                name = self.next()
                self.expect("=")
                self.becomes(kind, self.value())
                self.names[-1][name] = kind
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
                self.complain("counts with a signed number")
        elif self.take("=") or self.take("|="):
            self.becomes(target.type, self.value())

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
            return Value(common(a.type, b.type))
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
        kind = common(a.type, b.type)
        if LEVEL[op] in (6, 7):
            return Value("bool")
        if op == "&":
            return Value(kind, most=min((x for x in (a.literal, b.literal) if x is not None), default=None))
        if op in "|^" or kind == "float":
            return Value(kind)
        if op in "/%":
            return self.divide(op, kind, b)
        if kind in SIGNED:
            self.complain(f"calculates {op} with signed numbers")
        self.note(f"{kind} {op}")
        return Value(kind)

    def shift(self, op, a, b):
        kind = promoted(a.type)
        if kind not in WIDTH or b.type not in WIDTH:
            raise Unknown(f"{self.name}: shifts {a.type} by {b.type}: {self.line()}")
        if kind in SIGNED and op == "<<":
            self.complain("shifts a signed number left")
        most = b.literal if b.literal is not None else b.most
        if most is None or not 0 <= most < WIDTH[kind]:
            self.complain(f"shifts {WIDTH[kind]} bits by a count that may be larger")
        self.note(f"{kind} {op} " + ("literal" if b.literal is not None else "count"))
        return Value(kind)

    def divide(self, op, kind, b):
        if not b.literal or (kind in SIGNED and b.literal < 0):
            self.complain("divides by what may be zero" + (" or -1" if kind in SIGNED else ""))
        self.note(f"{kind} {op} literal")
        return Value(kind)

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
            if op == "-" and kind in SIGNED:
                self.complain("negates a signed number")
            if kind != "float":
                self.note(f"{kind} {op}")
            return Value(kind)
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
        return Value(kind, literal=-word if negative else word)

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
        for names in reversed(self.names):
            if name in names:
                return Value(names[name])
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
                a = Value(a.type[:-1])
            elif self.take("."):
                if a.type != "uint2" or self.next() not in "xy":
                    raise Unknown(f"{self.name}: unknown part: {self.line()}")
                a = Value("uint")
            else:
                return a

    def reinterpreted(self, kind, inputs):
        if len(inputs) != 1 or {kind, inputs[0].type} - {"uint", "float", "int"}:
            raise Unknown(f"{self.name}: unknown as_type: {self.line()}")
        return Value(kind)

    def call(self, name, inputs):
        if name in TYPES:
            if len(inputs) != 1:
                raise Unknown(f"{self.name}: unknown conversion: {self.line()}")
            self.becomes(name, inputs[0])
            # The literal inside ulong(5u), if the type holds it as well.
            word = inputs[0].literal
            return Value(name, literal=word if word is not None and name in WIDTH and 0 <= word < 1 << (WIDTH[name] - 1) else None)
        if name in BUILTIN:
            return Value(BUILTIN[name] or promoted(inputs[0].type))
        kinds = tuple(value.type for value in inputs)
        for function in self.functions.get(name, []):
            filled = function.inputs
            if len(filled) != len(kinds):
                continue
            if function.inputs[:1] in (("T",), ("T*",)):
                own = kinds[0].rstrip("*")
                filled = tuple(own + kind[1:] if kind[0] == "T" else kind for kind in filled)
            # A template and a function for long may both fit. They return the same.
            if all(a == b or (a in WIDTH and b in WIDTH and "T" not in function.inputs) for a, b in zip(filled, kinds)):
                self.note(f"{name} {kinds[0]}" if kinds else name)
                return Value(kinds[0].rstrip("*") if function.result == "T" else function.result)
        raise Unknown(f"{self.name}: unknown call of {name} with {', '.join(kinds)}: {self.line()}")


def body(source):
    """The part after the header, without what only the preprocessor needs."""
    lines = source.split("\n")
    kept = [line for line in lines if not line.startswith(("#", "using "))]
    return re.sub(r"template <typename T> ", "", "\n".join(kept))


def read(source):
    """A Reader for a Metal source, which is empty if no loop was selected."""
    reader = Reader(body(source))
    if source and not reader.functions:
        raise Unknown("no function")
    return reader


def problems(source):
    return read(source).problems
