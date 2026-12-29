"""Random programs from the grammar, each with a few damaged copies."""
import random

BINARY = "|| && == != < > <= >= | ^ & << >> + - * / %".split()
LEAVES = ('0', '18446744073709551615', '0xF_f', '1.5e-3', '2.0', 'true', 'false', 'x', 'item', '_a9',
          "'z'", "'\\n'", "'\\xfe'", '""', '"São"', '"a\\tb"', '"\\"\\\\"', 'x.len', 'item.name', '[]', 'f()',
          'lib.make()')
GAPS = (" ",) * 12 + ("  ", "\t", " // é ⚓\n", "\n", "\r\n")
TYPES = ("u64", "u64[]", "i64", "f64", "bool", "u8[]", "Blob", "dict", "Result", "string", "vector", "Socket",
         "Row", "lib . Row", "Result < lib . Row >", "Result < u64 >", "fn ( mut u8 [ ] , Row ) -> bool",
         "scoped fn ( ) -> void")


class Writer:
    def __init__(self, seed):
        self.rng = random.Random(seed)
        self.closure = False

    def pick(self, items):
        return self.rng.choice(items)

    def many(self, item, most=3, mark=""):
        parts = [(mark if mark and self.rng.random() < .3 else "") + item() for _ in range(self.rng.randrange(most + 1))]
        return " , ".join(parts) + (" ," if parts and self.rng.random() < .2 else "")

    def expr(self, depth):
        kind = self.rng.randrange(12) if depth else 0
        sub = lambda: self.expr(depth - 1)
        if kind < 2:
            return self.pick(LEAVES)
        if kind < 5:
            return f"{sub()} {self.pick(BINARY)} {sub()}"
        if kind == 5:
            return f"{self.pick('!~-')} {sub()}"
        if kind == 6:
            return f"( {sub()} )" + self.pick(("", " ?"))
        if kind == 7:
            return f"a [ {sub()} ]"
        if kind == 8:
            return f"[ {self.many(sub)} ]"
        if kind == 9 and not self.closure:
            self.closure = True
            body = self.block(1)
            self.closure = False
            return f"fn [ {self.many(lambda: 'c')} ] ( {self.many(lambda: 'p', mark='mut ')} ) {body}"
        name = self.pick(("f", "lib . f", "u64", "dict", "Row"))
        return f"{name} ( {self.many(sub, mark='mut ')} )"

    def block(self, depth):
        # The separator is a real newline. Gaps are only added inside a line.
        return "{ " + "".join(self.statement(depth) + " \n " for _ in range(self.rng.randrange(4))) + "}"

    def statement(self, depth):
        value = lambda: self.expr(self.rng.randrange(4))
        body = lambda: self.block(depth - 1) if depth else "{ }"
        return self.pick((
            value, lambda: f"x = {value()}", lambda: f"x . y = {value()}", lambda: f"x [ {value()} ] = {value()}",
            lambda: "x = move y", lambda: "return", lambda: "return move x", lambda: f"return {value()}",
            lambda: f"while {value()} {body()}", lambda: f"for i in {value()} .. {value()} {body()}",
            lambda: f"for {self.pick(('', 'mut '))}v in items {body()}", lambda: f"if {value()} {body()}",
            lambda: f"if {value()} {body()} else {body()}",
            lambda: f"if {value()} {body()} else if {value()} {body()} else {body()}"))()

    def program(self):
        field = lambda: f"n : {self.pick(TYPES[:14])}"
        parameter = lambda: f"n : {self.pick(TYPES)}"
        result = lambda: self.pick(("", "-> void", "-> " + self.pick(TYPES[:16])))
        parts = ["import lib"] * self.rng.randrange(2)
        for _ in range(self.rng.randrange(1, 5)):
            parts.append(self.pick((
                lambda: f"struct Row {{ {self.many(field)} }}",
                lambda: f"extern fn load ( {self.many(parameter, mark='mut ')} ) {result()}",
                *[lambda: f"fn main ( {self.many(parameter, mark='mut ')} ) {result()} {self.block(3)}"] * 4))())
        return " \n ".join(parts).split(" ")


def sources():
    for seed in range(700):
        writer = Writer(seed)
        words = [word for word in writer.program() if word]
        yield " ".join(words)
        # Line breaks are allowed inside delimiters and end a statement
        # elsewhere. Both parsers must draw the same line.
        yield "".join(word + writer.pick(GAPS) for word in words)
        for _ in range(2):
            copy = list(words)
            for _ in range(writer.rng.randrange(1, 4)):
                at = writer.rng.randrange(len(copy))
                copy[at:at + writer.rng.randrange(2)] = [writer.pick(words)] * writer.rng.randrange(2)
                copy = copy or ["\n"]
            yield " ".join(copy)
