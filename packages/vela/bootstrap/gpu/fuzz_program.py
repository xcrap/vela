"""Generate random Vela programs made of array loops, with the same program in C.

A program is a tree of plain lists, so a failing one can be reduced by editing
the tree. vela(program) and c(program) print it. The C version evaluates every
operand in Vela's order and traps with the same message and status, which makes
it an oracle that shares no code with the compiler.

Expressions are [kind, type, ...]. Statements are [kind, ...]. The generator
stays near the loops that the GPU planner accepts, and some programs cross the
line on purpose: two iterations store to one element, an iteration reads what
another one wrote, or a local carries a value from one iteration to the next.
"""
import random
import re
import struct

TYPES = ("u64", "i64", "u32", "f32")
ELEMENT = {"u8": "u64", "u32": "u32", "f32": "f32", "u64": "u64"}
MASK = {"u64": 2**64 - 1, "i64": 2**64 - 1, "u32": 2**32 - 1}
SIZES = (0, 1, 2, 3, 7, 31, 32, 33, 63, 64, 65, 127, 129, 255, 256, 257, 1000, 1023, 1024, 1025, 4095, 4096, 4097, 9001)
LARGE = (16384, 40000, 65535, 65536, 65537)
HUGE = (262142, 262143, 262144, 262145, 300001)
# Loops that are worth a dispatch without VELA_GPU=force, and loops that are
# just long enough to be cut into pieces. Sizes and sides of a grid.
SCALES = {
    "large": ((1000003, 1500000, 2097152, 2500001),
              ((1024, 1024), (1000, 2000), (3000, 700), (100000, 13), (50, 40000), (2000, 0), (1000000, 0), (1000000, 1))),
    "medium": ((32768, 32769, 40000, 65537, 100003, 262144),
               ((200, 300), (1000, 70), (40000, 1), (3, 20000), (1, 50000), (7, 9001), (63, 700), (256, 256), (40000, 2), (300, 0), (0, 300), (50000, 0))),
}
HAZARDS = (0, 1, 1, 2, 2, 3, 5, 2**32, 2**63, 2**64 - 1)
# Where a kernel could stop counting with 32 bits. Modes 6 and up fill arrays
# with numbers just below these powers of two, and rarely with one above.
POWERS = (8, 16, 20, 24, 30, 31, 32)
# Zero, infinities, NaNs with payloads, subnormals and the limits of f32.
SPECIAL = (0, 0x80000000, 0x7F800000, 0xFF800000, 0x7FC00000, 0x7FA12345, 0xFFC00001, 1, 0x807FFFFF, 0x00800000, 0x7F7FFFFF, 0x80800001)

# Scalars that every kernel receives. n counts elements, w and m are small
# widths, p is a multiplier that can make indices collide, h and v are the
# sides of a grid.
SCALARS = (("n", "u64"), ("w", "u64"), ("m", "u64"), ("p", "u64"), ("h", "u64"), ("v", "u64"),
           ("q", "u32"), ("x", "f32"), ("y", "f32"), ("z", "i64"), ("b", "bool"), ("word", "string"))
# Only their lengths in bytes matter. The last one is longer than it looks.
WORDS = ("", "", "x", "P6", "abc", "seven b", "sixteen letters.", "gr\u00fc\u00dfe", "a longer name, 32 bytes in total", "\u65e5\u672c\u8a9e")
# The same kernels also receive a record. In C its fields are plain scalars.
FIELDS = (("r.gain", "f32"), ("r.bias", "u32"), ("r.step", "u64"))
# Array lengths in terms of the scalars.
LENGTHS = {"n": "n", "n+3": "n + 3", "2n+1": "n * 2 + 1", "nw": "n * w", "4n+9": "n * 4 + 9", "nw+9": "n * w + 9", "nw+m": "n * w + m", "hv": "h * v",
           "wide": "h * (v + 2) + 3", "5": "5", "7m+1": "m * 7 + 1"}


def const(t, value):
    return ["const", t, value]


def var(t, name):
    return ["var", t, name]


def binary(op, a, b):
    return ["bin", a[1], op, a, b]


class Whole(random.Random):
    """A choice between types or elements without f32."""

    def choice(self, options):
        return super().choice([o for o in options if o != "f32"] or ["u32"] if "f32" in options else options)


class Generator:
    lengths = 0.25  # how many kernels measure a string
    reductions = 0.3  # how many loops combine values into outer integers
    reading = 0  # how many kernels read the bytes of a string
    updates = 0  # how many kernels combine values with elements that iterations share
    turning = 0  # how many loops and functions run inner loops whose length only the data decides
    wrapping = 0  # how many blocks compare a sum, difference or product that may have wrapped
    limits = 0  # how many values meet a constant near a power of two, on one side of any operator
    whole = False  # only integers, many of them close to what 32 bits can hold
    reads = False

    def __init__(self, seed, scale=None):
        self.random = (Whole if self.whole else random.Random)(seed)
        self.big = scale and SCALES[scale]
        self.count = 0
        # Most programs cannot trap. The rest take a risk now and then.
        self.danger = self.random.choice((0, 0, 0, 0.02, 0.1))
        # How often a program leaves the domain of independent iterations.
        self.conflict = self.random.choice((0, 0, 0, 0.3, 0.6))
        # Half of the programs calculate mostly with f32, which needs the most checks.
        self.types = self.random.choice((TYPES, ("f32", "f32", "f32", "u64")))
        self.elements = ("u8", "u32", "f32", "f32", "u64") if self.types is TYPES else ("f32", "f32", "f32", "f32", "u8", "u32", "u64")
        if self.whole:
            self.types, self.elements = ("u64", "u64", "u32", "i64"), ("u8", "u32", "u32", "u64")
        # A third of them have short bodies, where a wrong value reaches an array.
        self.simple = self.chance(0.34)
        # Calm programs run their time steps to the end, which large loops
        # have to do before they can show anything about batches.
        self.calm = bool(scale) and self.chance(0.75)
        if self.calm:
            self.danger = self.conflict = 0
        self.helpers = []
        self.writes = []
        self.scope = []
        self.arrays = []
        self.loops = []
        self.totals = []
        self.budget = 0

    def chance(self, p):
        return self.random.random() < p

    def name(self, prefix):
        self.count += 1
        if self.count in (8, 32, 64):
            self.count += 1  # i64 is a type, not a name.
        return f"{prefix}{self.count}"

    def program(self):
        r = self.random
        for _ in range(r.choice((0, 1, 1, 2))):
            self.helpers.append(self.helper())
        kernels = [self.kernel(k) for k in range(5 if self.simple else r.choice((1, 2, 2, 3)))]
        nested = any(k["cost"] > 1 for k in kernels)
        sizes = r.sample(SIZES, 20) + [r.choice(LARGE)] + ([] if nested else [r.choice(HUGE)])
        if self.big:
            sizes = [*r.sample(self.big[0], 3), r.choice(SIZES)]
        cases = []
        for n in sizes:
            sides = r.choice(((1, 1), (3, 5), (16, 16), (17, 31), (64, 65), (1, 300), (300, 1), (130, 127),
                              (0, 5), (5, 0), (17, 0), (300, 0), (0, 0)))
            if self.big:
                sides = r.choice(self.big[1])
            cases.append([n, r.choice((0, 1, 2, 3) if self.big else (0, 1, 2, 3, 5, 8)), r.choice((0, 1, 2, 3, 4, 9)), r.choice(HAZARDS), *sides,
                          r.choice((0, 1, 7, 255, 2**31, 2**32 - 1, r.getrandbits(32))), self.float_bits(0.15), self.float_bits(0.08),
                          r.choice((0, 1, -1, 5, -7, -2**63, r.getrandbits(40) - 2**39)), r.random() < 0.5, r.choice(WORDS),
                          self.float_bits(0.03), r.getrandbits(32), r.choice((0, 1, 3, 4, 2**32 + 1)), r.getrandbits(32), r.choice((0, 1, 1, 2, 3, 4, 5, 5))])
            if self.whole:
                self.narrow(cases[-1])
        return {"helpers": self.helpers, "kernels": kernels, "cases": cases}

    def narrow(self, case):
        """Move some scalars and the contents of the arrays close to a limit of 32 bits."""
        r = self.random
        for name, signs in (("p", (1,)), ("z", (1, -1)), ("r.step", (1,))):
            if self.chance(0.5):
                at = [n for n, _ in SCALARS + FIELDS].index(name)
                case[at] = r.choice(signs) * (2**r.choice(POWERS) + r.choice((-2, -1, -1, 0, 1)))
        case[-1] = r.choice((0, 0, 1, *range(6, 6 + len(POWERS))))

    def float_bits(self, special):
        r = self.random
        if self.chance(special):
            return r.choice(SPECIAL)
        return r.getrandbits(1) << 31 | r.randint(118, 136) << 23 | r.choice((0, 0x400000, r.getrandbits(23)))

    # Expressions.

    def constant(self, t):
        r = self.random
        if t == "bool":
            return const(t, r.random() < 0.5)
        if t == "f32":
            return const(t, self.float_bits(0.02))
        value = r.choice((0, 1, 2, 3, 7, 8, 31, 32, 255, 1000, 65535, 2**31, 2**32 - 1, r.getrandbits(8), r.getrandbits(32)))
        if t == "u64":
            value = r.choice((value, value, value, 2**63, 2**64 - 1, r.getrandbits(64)))
        if t == "i64":
            value = r.choice((value, -value, -1, r.getrandbits(62), -2**63))
        return const(t, value)

    def byte(self, t):
        """A byte of the string. Most indices stay inside, if it has any."""
        r = self.random
        i, size = self.loops[-1] if self.chance(0.7) else self.value("u64", 1), ["size", "u64", "word"]
        inside = binary("%", i, size)
        index = r.choice((inside, inside, inside, binary("-", binary("-", size, const("u64", 1)), inside), const("u64", 0)))
        if self.chance(self.danger):
            index = r.choice((i, binary("&", i, const("u64", 7)), size, binary("+", inside, const("u64", 2**32))))
        found = ["byte", "u64", "word", index]
        return found if t == "u64" else ["cast", t, found]

    def leaf(self, t):
        if self.reads and self.loops and t in ("u64", "u32") and self.chance(0.3):
            return self.byte(t)
        found = [var(t, name) for name, kind, _ in self.scope if kind == t]
        if found and self.chance(0.35 if self.simple else 0.75):
            # Recent names are more often part of the loop.
            return self.random.choice(found[-4:] if self.chance(0.6) else found)
        loads = [a for a in self.arrays if ELEMENT[a["element"]] == t]
        if loads and self.loops and self.chance(0.9 if self.simple else 0.7):
            return self.load(self.random.choice(loads))
        return self.constant(t)

    def expr(self, t, depth):
        r = self.random
        if depth <= 0 or self.budget <= 0 or self.chance(0.12):
            return self.leaf(t)
        self.budget -= 1
        sub = lambda kind: self.expr(kind, depth - 1)
        if t == "bool":
            pick = r.random()
            if pick < 0.7:
                kind = r.choice(self.types)
                return ["cmp", "bool", r.choice(("<", "<=", ">", ">=", "==", "!=")), sub(kind), sub(kind)]
            if pick < 0.9:
                return [r.choice(("and", "or")), "bool", sub("bool"), sub("bool")]
            return ["not", "bool", sub("bool")]
        helpers = [h for h in self.helpers if h["result"] == t]
        if helpers and self.loops and self.chance(0.15):
            h = r.choice(helpers)
            return ["call", t, h["name"], *[sub(kind) for _, kind in h["params"]]]
        if t == "f32":
            pick = r.random()
            if pick < 0.12:
                # A product and a sum invite the device to round only once.
                product = binary("*", sub(t), sub(t))
                return binary(r.choice("+-"), *r.choice(((product, sub(t)), (sub(t), product))))
            if pick < 0.62:
                return binary(r.choice("++--***"), sub(t), sub(t))
            if pick < 0.74:
                right = sub(t) if self.chance(self.danger + 0.1) else const(t, r.choice((0x40400000, 0x437F0000, 0x3F000000, 0xC0A00000)))
                return binary("/", sub(t), right)
            if pick < 0.80:
                x, y = sub(t), sub(t)
                positive = binary("+", binary("*", x, x), binary("*", y, y))
                return ["sqrt", t, r.choice((x, binary("*", x, x), positive, positive, binary("+", positive, const(t, 0x3F8CCCCD))))]
            if pick < 0.84:
                return ["neg", t, sub(t)]
            if pick < 0.86:
                return ["frombits", t, binary("|", binary("&", sub("u32"), const("u32", 0x007FFFFF)), const("u32", 0x3F800000))]
            if pick < 0.90:
                return ["widened", t, r.choice("+-*/"), sub(t), const(t, r.choice((0x40400000, 0x437F0000, 0x3F000000)))]
            return ["cast", t, sub(r.choice(("u64", "u64", "i64", "f32")))]
        # Integers.
        pick = r.random()
        if pick < 0.14:
            if t == "u64":
                return ["cast", t, sub(r.choice(("u32", "u32", "i64", "f32")))]
            if t == "i64":
                return ["cast", t, sub(r.choice(("u64", "u64", "f32")))]
            if self.chance(0.3) and not self.whole:
                return ["bits", t, sub("f32")]
            inner = sub("u64")
            # The compiler refuses a constant that does not fit.
            risky = inner[0] != "const" and self.chance(self.danger)
            return ["cast", t, inner if risky else binary("&", inner, const("u64", 2**32 - 1))]
        if pick < 0.26:
            count = const("u64", r.choice((0, 1, 5, 8, 16, 24, 31, 32, 33, 63, 64, 65))) if self.chance(0.7) else sub("u64")
            return ["bin", t, r.choice(("<<", ">>")), sub(t), count]
        if pick < 0.27 and t == "u64" and self.loops:
            # Nothing is left of the value, but it may still trap.
            bytes_ = [a for a in self.arrays if a["element"] == "u8" and not a["store"]]
            small = ["load", t, *(lambda a: (a["name"], self.index(a)))(r.choice(bytes_))] if bytes_ and self.chance(0.6) else self.risky(t)
            return ["bin", t, r.choice(("<<", ">>")), small, const(t, r.choice((32, 40, 56, 60, 63)))]
        if pick < 0.36:
            right = sub(t)
            if not self.chance(self.danger):
                # An odd number is never zero, and -1 stays possible.
                right = binary("|", right, const(t, 1))
            return binary(r.choice("/%"), sub(t), right)
        if pick < 0.39:
            return ["popcount", t, sub(t)] if t == "u64" and self.chance(0.3) else ["inv", t, sub(t)]
        if pick < 0.41 and t == "i64":
            return ["neg", t, sub(t)]
        return binary(r.choice("+++--**&|^"), sub(t), sub(t))

    # An index that stays inside the array, unless this program takes risks.
    def safe_index(self, array):
        length = ["len", "u64", array["name"]]
        inner = self.expr("u64", 1)
        return binary("%", inner, length)

    def index(self, array):
        r = self.random
        i = self.loops[0]
        size = array["length"]
        options = []
        if self.grid:
            if size in ("hv", "wide"):
                j = self.loops[1] if len(self.loops) > 1 else None
                if j:
                    cell = binary("+", binary("*", i, var("u64", "v")), j)
                    options += [cell] * 6
        elif size in ("n", "n+3", "2n+1"):
            options += [i] * 6
            if size == "n+3":
                options += [binary("+", i, const("u64", r.randint(1, 3)))] * 3
            if size == "2n+1":
                options += [binary("+", binary("*", i, const("u64", 2)), const("u64", r.randint(0, 2)))] * 3
        if options and (self.simple or self.chance(0.7)):
            return r.choice(options)
        if self.chance(self.danger):
            return self.expr("u64", 2)
        return self.safe_index(array)

    def own(self, array, offset=None):
        """An element that this iteration owns. It may own several neighbors."""
        offset = self.random.choice(array.get("offsets") or [0]) if offset is None else offset
        if offset < 0:
            return binary("-", array["store"], const("u64", -offset))
        return binary("+", array["store"], const("u64", offset)) if offset else array["store"]

    def load(self, array):
        if array["store"]:
            # A loop may load only an element it owns. Anything else makes
            # the result depend on the order of the iterations.
            if not self.chance(self.conflict):
                return ["load", ELEMENT[array["element"]], array["name"], self.own(array)]
            i = self.loops[0]
            other = self.random.choice((binary("+", i, const("u64", 1)), binary("-", i, const("u64", 1)),
                                        binary("-", binary("-", ["len", "u64", array["name"]], const("u64", 1)), i), self.expr("u64", 1)))
            return ["load", ELEMENT[array["element"]], array["name"], binary("%", other, ["len", "u64", array["name"]])]
        return ["load", ELEMENT[array["element"]], array["name"], self.index(array)]

    # Statements.

    def insert(self, body, statement):
        """Put it at a random place after every name that it uses."""
        first = 0
        for k, other in enumerate(body):
            if other[0] == "let" and mentions(statement, other[1]):
                first = k + 1
        body.insert(self.random.randint(first, len(body)), statement)

    def value(self, t, depth=3):
        if self.limits and self.loops and self.chance(self.limits):
            return self.crossing(t)
        # A short expression hides nothing that goes wrong in it.
        self.budget = self.random.choice((1, 1, 2, 3) if self.simple else (1, 2, 14, 14))
        return self.expr(t, depth)

    def near(self, t):
        """A constant where a type or a conversion to f32 reaches its limit.
        Metal's optimizer sees it, unlike the same number in an array."""
        r = self.random
        if t == "f32":
            return const(t, r.choice((0, 0x80000000)) | r.choice((0x4B7FFFFF, 0x4B800000, 0x4EFFFFFF, 0x4F000000, 0x4F7FFFFF, 0x4F800000, 0x5A000000, 0x5F000000, 0x3DCCCCCD, 0x3EAAAAAB)))
        powers = [k for k in (24, 31, 32, 32, 32, 53, 63, 64) if k <= {"u32": 32, "i64": 63}.get(t, 64)]
        value = 2**r.choice(powers) + r.choice((-1, -1, -2, -3, -r.randint(4, 300), -r.randint(4, 300), -2**r.randint(8, 22), 0, 1, r.randint(2, 300)))
        value = min(value, 2**{"u32": 32, "i64": 63}.get(t, 64) - 1)
        return const(t, -value if t == "i64" and self.chance(0.4) else value)

    def moving(self, t):
        """Something else in every thread, often of a size that the compiler
        knows. Most of it needs no check, so nothing keeps the compiler from
        calculating with the constant beside it."""
        r = self.random
        u = lambda n: const("u64", n)
        i = r.choice(self.loops)
        value = r.choice((i, i, binary("&", i, u(255)), binary("&", i, u(255)), binary("+", binary("&", i, u(r.choice((15, 255, 4095)))), u(1)),
                          binary("%", i, u(r.choice((3, 10, 1000)))), binary(">>", i, u(r.randint(1, 9))), binary("*", i, u(r.choice((3, 65537, 2654435761))))))
        if self.chance(0.2):
            value = self.leaf("u64")
        if t == "u64":
            return ["inv", t, value] if self.chance(0.1) else value
        if t == "u32":
            value = ["cast", t, binary("&", value, u(2**32 - 1))]
            return ["inv", t, value] if self.chance(0.2) else value
        if t == "i64":
            value = ["cast", t, binary("&", value, u(2**63 - 1))]
            return binary("-", value, const(t, r.choice((3, 128, 30000)))) if self.chance(0.4) else value
        return binary("+", ["cast", t, value], const(t, r.choice((0x3F800000, 0x3F000000))))

    def crossing(self, t):
        """A constant at a limit on one side of an operator and a moving value
        on the other, sometimes with a second one around it."""
        r = self.random
        if t == "bool":
            kind = r.choice(self.types)
            sides = [self.crossing(kind) if self.chance(0.3) else self.moving(kind), self.near(kind)]
            return ["cmp", t, r.choice(("<", "<=", ">", ">=", "==", "!=")), *r.sample(sides, 2)]
        if t == "f32":
            pick, x = r.random(), self.moving(t)
            if pick < 0.3:
                # The constant meets the integer, and then comes the rounding.
                kind = r.choice(("u64", "u32", "i64"))
                made = self.crossing(kind)
                return ["cast", t, ["cast", "u64", made] if kind == "u32" else made]
            return binary(r.choice("+-*/"), *r.sample((x, self.near(t)), 2))
        if t == "u64" and self.chance(0.3):
            return ["cast", t, self.crossing("u32")]
        x, c, op = self.moving(t), self.near(t), r.choice(("/", "/", "/", "%", "%", "%", "+", "-", "*", "&", "|", "^", "<<", ">>"))
        if self.chance(0.2):
            x = binary(r.choice("+-*&|^"), x, self.near(t))
        elif self.chance(0.15):
            # Close to the limit without being a constant.
            c = binary(r.choice("-^"), c, self.moving(t))
        if op in ("<<", ">>"):
            made = ["bin", t, op, *r.choice(((c, binary("&", r.choice(self.loops), const("u64", 127))), (x, const("u64", r.choice((1, 8, 24, 31, 32, 33, 53, 63))))))]
        else:
            left, right = (c, x) if self.chance(0.6) else (x, c)
            if op in "/%" and self.danger and self.chance(0.3):
                # The divisor is a quotient or a rest itself. Nobody makes
                # sure that either of them is not zero.
                return binary(op, left, binary(r.choice("/%"), r.choice((left, right)), self.moving(t)))
            made = binary(op, left, binary("|", right, const(t, 1)) if op in "/%" else right)
        if self.chance(0.25):
            other = self.near(t)
            made = binary(r.choice("+-*&|^/%"), made, binary("|", other, const(t, 1)))
        return made

    def folded(self, array, name, t, alone=False):
        """Store an integer, or combine it with what the element already holds."""
        kind, value = ELEMENT[array["element"]], var(t, name)
        index = self.own(array, (array.get("offsets") or [0])[0])
        if t != "u64":
            value = ["cast", "u64", value]
        if array["element"] != "u64":
            value = binary("&", value, const("u64", {"u8": 255, "f32": 2**23 - 1}.get(array["element"], 2**32 - 1)))
        if array["element"] in ("u32", "f32"):
            value = ["cast", kind, value]
        if not alone and array["element"] != "f32":
            value = binary("^", ["load", kind, array["name"], index], value)
        return ["store", array["name"], index, value]

    def told(self):
        """Calculate where a condition has just told the compiler the value of
        a length, a number from outside the loop or the loop variable."""
        r = self.random
        t, total, test = r.choice(("u64", "u64", "u32", "u32", "i64")), self.name("g"), None
        full = [a for a in self.arrays if a["length"] in ("n", None) and a["element"] != "string"]
        for _ in range(r.choice((1, 1, 2, 3))):
            pick, known = r.random(), const("u64", r.choice(SIZES[6:] + LARGE))
            if pick < 0.5 and full:
                side = ["len", "u64", r.choice(full)["name"]]
            elif pick < 0.7:
                side = var("u64", "n")
            elif pick < 0.85:
                side, known = var("u64", r.choice(("m", "w"))), const("u64", r.randint(0, 5))
            else:
                side, known = r.choice(self.loops), const("u64", r.choice((0, 1, 5, 64, 255, 300)))
            one = ["cmp", "bool", "==", *r.sample((side, known), 2)]
            if self.chance(0.2):
                one = ["and", "bool", ["cmp", "bool", "<=", side, known], ["cmp", "bool", ">=", side, known]]
            test = ["and", "bool", test, one] if test else one
        if self.chance(0.5):
            # Every length at once, because the shader may rely on any of them.
            test, size = None, const("u64", r.choice(SIZES[6:] + LARGE))
            for array in self.arrays:
                if array["length"] in ("n", "5", None):
                    one = ["cmp", "bool", "==", ["len", "u64", array["name"]], const("u64", 5) if array["length"] == "5" else size]
                    test = ["and", "bool", test, one] if test else one
            test = test or ["cmp", "bool", "==", var("u64", "n"), size]
        def value():
            if self.chance(0.4):
                return self.crossing(t)
            # What the shader hides from the compiler, see semantics.md.
            return binary(r.choice("/%"), const(t, 2**32 - r.randint(1, 24)), binary("|", self.moving(t), const(t, 1)))
        made = ["if", test, [["set", total, value()]], [["set", total, value()]] if self.chance(0.3) else []]
        return ["let", total, self.constant(t)], [made], total, t

    def stored(self, array, depth=3):
        value = self.value(ELEMENT[array["element"]], depth)
        if array["element"] == "u8" and self.loops and self.chance(self.danger / 2):
            # These reach 256, one more than a byte holds.
            i = self.loops[-1]
            bits = binary("|", binary("&", i, const("u64", 170)), binary("&", i, const("u64", 85)))
            return self.random.choice((binary("%", i, const("u64", 257)), binary("+", bits, const("u64", 1))))
        if array["element"] == "u8" and not self.chance(self.danger):
            value = binary("&", value, const("u64", 255))
        return value

    def block(self, depth, writes, inner=True):
        """Some statements with their own scope. writes lists arrays to store."""
        r = self.random
        self.writes = writes
        mark = len(self.scope)
        body = []
        if self.limits and self.loops and writes and self.chance(0.4):
            # Nothing else, because a second calculation of the same kind can
            # keep the compiler from using what it knows about the first.
            start, made, total, t = self.told()
            return [start, *made, *(self.folded(array, total, t, True) for array in writes)]
        for _ in range(r.randint(0, 0 if self.simple else 2)):
            body.append(self.local())
        if inner and depth < 2 and self.chance(0.05 if self.simple else 0.3):
            body += self.inner_loop(depth)
        if self.wrapping and self.loops and self.chance(self.wrapping):
            found = self.wrapped()
            if found:
                start, made, total, t = found
                body += [start, *made]
                self.scope.append((total, t, "local"))
        shown = []
        for _ in range(3 if self.limits and self.loops and writes else 0):
            if self.chance(self.limits):
                start, made, total, t = self.told()
                body += [start, *made]
                self.scope.append((total, t, "local"))
                shown.append((total, t))
        if self.whole and self.loops and self.chance(0.6):
            found = self.guarded()
            if found:
                start, made, total, t = found
                body += [start, *made]
                self.scope.append((total, t, "local"))
        elif writes and not self.whole and self.chance(0.25 if self.simple else 0.12):
            body += self.late_copy(r.choice(writes))
        if writes and self.chance(0.15):
            body += self.skipped_store(r.choice(writes))
        if writes and self.chance(0.1):
            body += self.risky_index(r.choice(writes))
        if depth < 2 and self.chance(0.15):
            body += self.counter_sum(r.choice(writes) if writes else None)
        own = [(name, t) for name, t, level in self.scope[mark:] if level == "local"]
        if own and self.chance(0.4):
            name, t = r.choice(own)
            body.append(["if", self.value("bool", 2), [["set", name, self.value(t, 2)]], [["set", name, self.value(t, 2)]] if self.chance(0.4) else []])
        for array in writes:
            offsets = array.get("offsets") or [0]
            for offset in offsets[1:]:
                # The order matters, because later values may load earlier ones.
                store = ["store", array["name"], self.own(array, offset), self.stored(array, 2)]
                body.append(["if", self.value("bool", 2), [store], []] if self.chance(0.2) else store)
                if self.chance(0.3):
                    body.append(self.local())
            store = ["store", array["name"], self.own(array, offsets[0]), self.stored(array)]
            if array["element"] != "f32" and self.chance(0.25):
                # If two iterations share an element, their order shows.
                value = binary("+", binary("*", ["load", ELEMENT[array["element"]], array["name"], store[2]], const(store[3][1], 3)), store[3])
                store[3] = binary("&", value, const("u64", 255)) if array["element"] == "u8" else value
            if self.chance(self.conflict / 3):
                body += self.moved_index(array, store)
                continue
            pick = r.random()
            if pick < 0.2:
                store = ["if", self.value("bool", 2), [store], []]
            elif pick < 0.3:
                store = ["if", self.value("bool", 2), [store], [["store", array["name"], self.own(array), self.stored(array, 1)]]]
            body.append(store)
            if self.chance(0.1):
                body.append(["store", array["name"], self.own(array), self.stored(array, 2)])
        # Without this, hardly any of them would reach an array.
        body += [self.folded(r.choice(writes), total, t) for total, t in shown]
        if self.chance(0.08):
            self.insert(body, ["if", self.value("bool", 2), [["continue"]], []])
        del self.scope[mark:]
        return body

    def local(self):
        t = self.random.choice((*self.types, "f32", "bool"))
        name = self.name("t")
        made = ["let", name, self.value(t)]
        self.scope.append((name, t, "local"))
        return made

    def inner_loop(self, depth):
        """A bounded loop that folds into a local of the current iteration."""
        r = self.random
        self.cost = max(self.cost, 8)
        t = r.choice(("u64", "u32", "f32", "f32"))
        total = self.name("s")
        start = ["let", total, self.constant(t)]
        self.scope.append((total, t, "local"))
        mark = len(self.scope)
        if self.chance(0.75):
            j = self.name("j")
            self.scope.append((j, "u64", "index"))
            self.loops.append(var("u64", j))
            body = [["set", total, binary(r.choice("++-*"), var(t, total), self.value(t, 2))]]
            if self.chance(0.3):
                body.insert(0, self.local())
                body[1][2][4] = self.value(t, 2)
            if self.chance(0.25):
                self.insert(body, ["if", self.value("bool", 2), [[r.choice(("break", "continue"))]], []])
            if self.writes and self.chance(0.15):
                array = r.choice(self.writes)
                self.insert(body, ["store", array["name"], self.own(array), self.stored(array, 1)])
            self.loops.pop()
            loop = ["for", j, const("u64", r.choice((0, 0, 1))), r.choice((var("u64", "w"), var("u64", "m"), const("u64", r.randint(1, 9)))), body]
            made = [start, loop]
        else:
            k = self.name("k")
            self.scope.append((k, "u64", "index"))
            counter = var("u64", k)
            condition = ["and", "bool", ["cmp", "bool", "<", counter, const("u64", r.randint(1, 12))], self.value("bool", 2)]
            body = [["set", k, binary("+", counter, const("u64", 1))],
                    ["set", total, binary(r.choice("+-*"), var(t, total), self.value(t, 2))]]
            made = [start, ["let", k, const("u64", 0)], ["while", condition, body]]
        del self.scope[mark:]
        short = [a for a in self.arrays if a["length"] == "5" and not a["mutable"]]
        if short and self.chance(0.3):
            array, x = r.choice(short), self.name("e")
            self.scope.append((x, ELEMENT[array["element"]], "index"))
            made.append(["each", x, array["name"], False, [["set", total, binary(r.choice("+-*"), var(t, total), self.value(t, 2))]]])
            self.scope.pop()
        return made

    def turning_loop(self, t, depth=0, result=None, outputs=()):
        """Inner loops that run from no turn to a few hundred, depending on
        the iteration, and that leave or skip turns. In a function with a
        result they can return, in a loop they can store. Returns the
        statements and the name of their result."""
        r = self.random
        self.cost = max(self.cost, 64)
        total, k, end = self.name("s"), self.name("k"), self.name("end")
        mask = r.choice((7, 15) if depth else (7, 7, 15, 31, 63, 255))
        # The shader repeats the body of a loop that can leave early, but only
        # a cheap one. So most of these leave at a turn known before the loop.
        cheap, at = self.chance(0.7), self.name("at")
        short = [a for a in self.arrays if a["length"] == "5" and not a["mutable"]]
        made = [["let", total, self.constant(t)], ["let", end, self.varied(mask)]]
        made.append(["let", at, self.varied(r.choice((7, mask)))])
        start = const("u64", r.choice((0, 0, 1))) if self.chance(0.6) else binary("&", self.value("u64", 1), const("u64", 3))
        mark = len(self.scope)
        self.scope += [(total, t, "local"), (k, "u64", "index")]
        extra = self.value("bool", 2)
        body = [self.local()] if self.chance(0.1 if cheap else 0.3) else []
        if cheap:
            # The result shows how many turns ran, which ones and their order.
            turn = var("u64", k) if t == "u64" else ["cast", t, binary("&", var("u64", k), const("u64", 255))]
            before = var(t, total) if t == "f32" or self.chance(0.5) else binary("*", var(t, total), const(t, 3))
            body.append(["set", total, binary("+", before, self.simple_value(t, turn))])
        else:
            body.append(["set", total, binary(r.choice("++-*"), var(t, total), self.value(t, 2))])
        if depth == 0 and self.chance(0.15 if cheap else 0.35):
            inner, found = self.turning_loop(t, 1, result, outputs)
            body += inner + [["set", total, binary(r.choice("+-"), var(t, total), var(t, found))]]
        for leave, share in (("continue", 0.35), ("break", 0.3)):
            if self.chance(share):
                test = ["cmp", "bool", r.choice(("==", "==", ">")), var("u64", k), var("u64", at)] if cheap or self.chance(0.5) else self.value("bool", 1)
                body.insert(r.choice((int(body[0][0] == "let"), len(body))), ["if", test, [[leave]], []])
        if result and self.chance(0.4):
            test = ["cmp", "bool", "==", var("u64", k), var("u64", at)] if cheap else self.value("bool", 1)
            body.append(["if", test, [["return", self.value(result, 1)]], []])
        if outputs and self.chance(0.3):
            array = r.choice(outputs)
            store = ["store", array["name"], self.own(array), self.stored(array, 1)]
            body.append(["if", self.value("bool", 1), [store], []] if self.chance(0.5) else store)
        if self.whole and self.chance(0.6):
            found = self.guarded(var("u64", k))
            if found:
                declared, more, sum_, kind = found
                made.append(declared)
                body += more
                if kind == t:
                    body.append(["set", total, binary("+", var(t, total), var(t, sum_))])
        below = ["cmp", "bool", "<", var("u64", k), var("u64", end)]
        if self.chance(0.4):
            made.append(["let", k, const("u64", 0)])
            body.insert(0, ["set", k, binary("+", var("u64", k), const("u64", r.choice((1, 1, 2, 3))))])
            made.append(["while", r.choice((below, below, ["and", "bool", below, extra], ["and", "bool", extra, below])), body])
        elif short and self.chance(0.3):
            # Over the elements of an array, with a counter of its own.
            made.append(["let", k, const("u64", 0)])
            body.insert(0, ["set", k, binary("+", var("u64", k), const("u64", 1))])
            made.append(["each", self.name("e"), r.choice(short)["name"], False, body])
        else:
            made.append(["for", k, start, var("u64", end), body])
        del self.scope[mark:]
        return made, total

    def varied(self, mask):
        """A small number that usually differs from one iteration to the next."""
        value = self.value("u64", 1)
        if self.loops and self.chance(0.7):
            value = binary("+", binary("*", self.loops[-1], const("u64", self.random.choice((1, 1, 3, 5, 11)))), value)
        return binary("&", value, const("u64", mask))

    def simple_value(self, t, turn):
        """Something that costs little and differs between the turns of a loop."""
        r = self.random
        known = [var(t, name) for name, kind, level in self.scope[:-2] if kind == t and level == "local"]
        other = r.choice(known) if known and self.chance(0.5) else self.constant(t)
        return r.choice((turn, turn, binary("+", turn, other)))

    def guarded(self, turns=None):
        """Load where a test allows it, with an index as people write them.
        In an inner loop it can grow with each turn."""
        r = self.random
        arrays = [a for a in self.arrays if not a["store"]]
        if not arrays:
            return []
        array = r.choice(arrays)
        t, size, i = ELEMENT[array["element"]], ["len", "u64", array["name"]], r.choice(self.loops)
        other = r.choice(([turns] * 4 if turns else []) + [const("u64", r.randint(0, 3)), self.value("u64", 1)]
                         + [var("u64", n) for n, _, _ in self.scope if n in ("m", "p", "r.step")])
        base = r.choice((i, i, binary("-", binary("-", size, const("u64", 1)), i), binary(">>", i, const("u64", r.randint(1, 3))), binary("*", i, var("u64", "w")),
                         binary("/", i, const("u64", 3)), binary("*", i, const("u64", r.choice((2, 3, 2**16 + 1)))), self.value("u64", 1)))
        index = r.choice((base, other, *[binary(r.choice("+++-*&"), *r.choice(((base, other), (other, base))))] * 5))
        total, made = self.name("g"), []
        start = ["let", total, self.constant(t)]
        if self.chance(0.6):
            at = self.name("at")
            made.append(["let", at, index])
            index = var("u64", at)
        test = ["cmp", "bool", "<", index, size]
        if self.chance(0.3):
            test = ["and", "bool", *r.choice(((test, self.value("bool", 1)), (self.value("bool", 1), test)))]
        take = ["set", total, binary(r.choice("+++-*^"), var(t, total), ["load", t, array["name"], index])]
        if turns and self.chance(0.4):
            made += [["if", ["not", "bool", test], [[r.choice(("continue", "break"))]], []], take]
        else:
            made.append(["if", test, [take], [["set", total, self.value(t, 1)]] if self.chance(0.2) else []])
        return start, made, total, t

    def wrapped(self):
        """Test a sum, difference or product that may have wrapped, and then
        load with it or with one of its parts. That a sum is small says
        nothing about its parts. Many of these trap, which must not be missed."""
        r = self.random
        arrays = [a for a in self.arrays if not a["store"]]
        if not arrays:
            return []
        array, other = r.choice(arrays), r.choice(arrays)
        # Lengths that differ by a little make a wrong bound look right.
        for short, long in (("n", "n+3"), ("hv", "wide"), ("nw", "nw+m"), ("nw", "nw+9")):
            pairs = [(a, b) for a in arrays for b in arrays if a["length"] == short and b["length"] == long]
            if pairs and self.chance(0.7):
                array, other = r.choice(pairs)
        t, total, x = ELEMENT[array["element"]], self.name("g"), self.name("x")
        load = lambda index: ["set", total, binary("+", var(t, total), ["load", t, array["name"], index])]
        size = ["len", "u64", other["name"]]
        names = [n for n, _, _ in self.scope if n in ("m", "w", "p", "r.step")]
        part = var("u64", r.choice(names)) if names and self.chance(0.8) else const("u64", r.randint(1, 12))
        small = r.choice((binary("&", self.loops[-1], const("u64", r.choice((1, 3, 7)))), binary("%", self.loops[-1], const("u64", r.randint(2, 12))), self.loops[-1]))
        made = []
        if self.chance(0.5):
            # Settles that size - part is a place in the array.
            made.append(load(binary("-", size, part)))
        if self.chance(0.2):
            # A product that loses its upper bits.
            shift = r.choice((1, 4, 32))
            part = const("u64", 1 << shift)
            made.append(["let", x, binary("+", small, const("u64", r.choice((1, 3)) << 64 - shift & MASK["u64"]))])
            whole = binary("*", var("u64", x), part)
        elif self.chance(0.15):
            made.append(["let", x, small])
            whole = binary("-", *r.choice(((size, part), (var("u64", x), part), (part, var("u64", x)))))
        else:
            made.append(["let", x, binary("-", small, part) if self.chance(0.8) else self.value("u64", 1)])
            whole = binary("+", *r.choice(((var("u64", x), part), (part, var("u64", x)))))
        if self.chance(0.3):
            name = self.name("x")
            made.append(["let", name, whole])
            whole = var("u64", name)
        one = const("u64", 1)
        index = r.choice((var("u64", x), whole, binary("-", size, whole), binary("-", size, whole), binary("-", binary("-", size, one), whole),
                          binary("+", var("u64", x), one), binary("+", var("u64", x), part), binary("/", whole, const("u64", 2)), binary("-", whole, one)))
        test = r.choice((["cmp", "bool", "<", whole, size], ["cmp", "bool", "<", whole, size], ["cmp", "bool", "<=", whole, size], ["cmp", "bool", ">", size, whole],
                         ["not", "bool", ["cmp", "bool", ">=", whole, size]], ["cmp", "bool", "<", var("u64", x), whole]))
        if self.chance(0.2):
            j = self.name("j")
            first = r.choice((const("u64", 0), var("u64", x)))
            take = ["for", j, first, whole, [load(var("u64", j))]]
        else:
            take = load(index)
        made.append(["if", test, [take], []])
        return ["let", total, self.constant(t)], made, total, t

    def late_copy(self, array):
        """Copy an f32 in one turn of a loop that stores in its other turns.

        The loop itself calculates nothing with f32, so only the comparison
        after it can tell that the copied value was a special one."""
        r = self.random
        raw, y, j, turns = self.name("raw"), self.name("y"), self.name("j"), r.randint(1, 4)
        # Prefer what needs no check before the loop: an element with a proven
        # index or a scalar.
        floats = [a for a in self.arrays if a["element"] == "f32"]
        sources = [["load", "f32", a["name"], a["store"]] for a in floats if a["store"]] * 3 + [var("f32", "x")] * 2
        source = r.choice(sources + [self.load(a) for a in floats])
        store = lambda: ["store", array["name"], self.own(array), self.constant_for(array)]
        copy = [["set", y, var("f32", raw)]]
        if self.chance(0.7):
            copy.append([r.choice(("continue", "break"))])
        copy = ["if", ["cmp", "bool", "==", var("u64", j), const("u64", r.choice((0, turns - 1, turns - 1)))], copy, []]
        filler = store()
        if self.chance(0.4):
            filler = ["if", ["cmp", "bool", r.choice(("==", "!=")), ["bits", "u32", var("f32", y)], const("u32", r.choice((0, 0, 1, 0x80000000)))], [filler], []]
        made = [["let", raw, source], ["let", y, self.constant("f32")],
                ["for", j, const("u64", 0), const("u64", turns), r.choice(([copy, filler], [copy, filler], [filler, copy]))]]
        test = ["cmp", "bool", r.choice(("<", ">", "==", "!=", "<=", ">=")), var("f32", y), const("f32", r.choice((0, 0, 0, 0x80000000, 0x3F800000)))]
        made.append(["if", test, [store()], [store()] if self.chance(0.7) else []])
        self.scope.append((y, "f32", "local"))
        return made

    def risky(self, t):
        """An expression that traps or becomes tiny in some iterations."""
        r = self.random
        found = [a for a in self.arrays if ELEMENT[a["element"]] == t and not a["store"]]
        some, pick = var("u64", r.choice(("w", "m"))), r.random()
        if found and pick < 0.45:
            a = r.choice(found)
            value = ["load", t, a["name"], binary("+", self.index(a), some)]
            return binary("*", value, const(t, 0x3F000000)) if t == "f32" else value
        if t == "f32":
            return binary(r.choice("*/"), self.leaf(t), const(t, r.choice((0x3F000000, 0x3F400000))))
        if pick < 0.75:
            return binary(r.choice("/%"), self.leaf(t), some)
        return ["cast", t, ["cast", "u32", binary("*", self.loops[0], var("u64", "p"))]]

    def alone(self, array):
        """One store in which a single expression may trap or become tiny."""
        t, pick = ELEMENT[array["element"]], self.random.random()
        if pick < 0.35:
            return self.skipped_store(array)
        if pick < 0.5:
            return self.risky_index(array)
        if pick < 0.8:
            return self.before_or_after(array)
        value = self.risky("f32" if t == "f32" else "u64")
        if t != "f32":
            value = ["bin", "u64", self.random.choice(("<<", ">>", ">>")), value, const("u64", self.random.choice((32, 40, 56, 60, 63)))]
            value = value if t == "u64" else ["cast", t, value] if t == "i64" else binary("&", value, const("u64", 255))
            value = ["cast", t, value] if t == "u32" else value
        return [["store", array["name"], self.own(array), value]]

    def before_or_after(self, array):
        """A trap and a store with something harmless between them, or the
        trap in one branch, in a function, at a limit or after the store."""
        r, t = self.random, self.random.choice(("u64", "u64", "f32"))
        name, pick, element = self.name("t"), r.random(), ELEMENT[array["element"]]
        store = lambda value: ["store", array["name"], self.own(array), value]
        plain = lambda: store(self.constant_for(array))
        trap = ["let", name, self.risky(t)]
        if pick < 0.25:
            total, j = self.name("s"), self.name("j")
            loop = ["for", j, const("u64", 0), r.choice((var("u64", "w"), const("u64", 3))), [["set", total, binary("+", var("u32", total), const("u32", 3))]]]
            kept = ["store", array["name"], self.own(array), var("u32", total)] if element == "u32" else plain()
            return [["let", total, const("u32", 1)], trap, loop, kept]
        if pick < 0.5:
            branches = [["let", name, self.constant(t)], ["if", self.value("bool", 1), [["set", name, trap[2]]], []]]
            if self.chance(0.4):
                branches[1][2], branches[1][3] = [["let", self.name("t"), self.constant(t)]], branches[1][2]
            return branches + [plain()]
        if pick < 0.65:
            return [plain(), trap]
        if pick < 0.85 and element in ("u64", "u32", "u8"):
            divide = {"name": self.name("help"), "params": [("g1", "u64"), ("g2", "u64")], "result": "u64",
                      "body": [["return", binary(r.choice("/%"), var("u64", "g1"), var("u64", "g2"))]]}
            self.helpers.append(divide)
            value = ["call", "u64", divide["name"], self.leaf("u64"), var("u64", r.choice(("w", "m")))]
            value = value if element == "u64" else binary("&", value, const("u64", 255))
            return [store(["cast", "u32", value] if element == "u32" else value)]
        # Values that end one past what fits, near 2^32, 2^53 and 256.
        i = self.loops[-1]
        if element == "u32":
            return [store(["cast", "u32", binary("%", binary("+", i, const("u64", 2**32 - r.choice((1, 20, 256)))), const("u64", 2**32 + 1))])]
        if element == "f32":
            return [store(["cast", "f32", binary("+", binary("*", i, const("u64", r.choice((1, 3)))), const("u64", r.choice((2**24, 2**25, 2**53 - 5, 2**53, 2**54 + 2**30 + 1))))])]
        if array["element"] == "u8":
            return [store(binary("%", i, const("u64", 257)))]
        return [trap, plain()]

    def ended(self, outputs, mark, i, between, body, column):
        """Close a loop around a body that is complete."""
        if self.grid:
            body = [*between, ["for", column, const("u64", 0), var("u64", "v"), body]]
        for array in outputs:
            array["store"] = None
        self.loops = []
        del self.scope[mark:]
        return [["for", i, const("u64", 0), var("u64", "h" if self.grid else "n"), body]]

    def skipped_store(self, array):
        """Something that may trap or become tiny, and then a store that often
        does not happen. Whoever tests only there forgets the first part."""
        r = self.random
        made, t, shape = [], r.choice(("u64", "f32")), r.random()
        store = ["store", array["name"], self.own(array), self.stored(array, 1)]
        if shape < 0.5:
            # The condition of the store is what goes wrong.
            limit = const(t, r.choice((0, 0, 0x3F800000)) if t == "f32" else r.choice((0, 3, 1 << 40)))
            test = ["cmp", "bool", r.choice(("==", "==", "<", ">", "!=")), self.risky(t), limit]
            if self.chance(0.3):
                test = [r.choice(("and", "or")), "bool", self.value("bool", 1), test]
            other = ["store", array["name"], store[2], self.stored(array, 1)]
            return [["if", test, [store], [other] if self.chance(0.25) else []]]
        name = self.name("t")
        made.append(["let", name, self.risky(t)])
        if self.chance(0.5):
            self.scope.append((name, t, "local"))
        if shape < 0.8:
            made.append(["for", self.name("j"), const("u64", r.choice((0, 0, 1, 3))), var("u64", r.choice(("w", "m"))), [store]])
        else:
            made.append(["if", ["cmp", "bool", "==", var("u64", r.choice(("w", "m"))), const("u64", r.choice((2, 3, 5)))], [store], []])
        return made

    def risky_index(self, array):
        """A store whose index may trap. It stays among the elements that this
        iteration owns, or the loop would not reach the device."""
        r = self.random
        offsets = array.get("offsets") or [0]
        low, room = min(offsets), max(offsets) - min(offsets) + 1
        store = ["store", array["name"], binary("+", self.own(array, low), binary("%", self.risky("u64"), const("u64", room))), self.stored(array, 1)]
        pick = r.random()
        if pick < 0.3:
            return [store]
        if pick < 0.65:
            return [["if", self.value("bool", 1), [store], []]]
        return [["for", self.name("j"), const("u64", r.choice((0, 1))), r.choice((var("u64", "w"), const("u64", 2))), [store]]]

    def counter_sum(self, array):
        """Add up a loop counter or what follows it. Metal's compiler knows
        the closed form of some of these sums and has crashed on them."""
        r = self.random
        self.cost = max(self.cost, 8)
        t = r.choice(("u64", "u64", "i64"))
        total, j, op = self.name("s"), self.name("j"), r.choice("++-")
        step = ["cast", t, var("u64", j)] if t == "i64" else var(t, j)
        body, made = [], [["let", total, const(t, 0) if self.chance(0.6) else self.constant(t)]]
        pick = r.random()
        if pick < 0.3:
            # A factor that stays the same in this loop.
            step = binary("*", step, self.leaf(t))
        elif pick < 0.5:
            other = self.name("x")
            body.append(["let", other, binary(r.choice("*+"), step, const(t, r.choice((2, 3, 7))))])
            step = var(t, other)
        elif pick < 0.7:
            other = self.name("c")
            made.append(["let", other, const(t, 0)])
            body.append(["set", other, binary("+", var(t, other), const(t, r.choice((1, 1, 2))))])
            step = var(t, other)
        end = r.choice((var("u64", "w"), const("u64", 9), binary("+", var("u64", "m"), binary("&", self.loops[-1], const("u64", 7)))))
        if array and array["element"] == "u64" and t == "u64" and self.chance(0.4):
            own = self.own(array)
            body.append(["store", array["name"], own, binary(op, ["load", t, array["name"], own], step)])
        else:
            body.append(["set", total, binary(op, var(t, total), step)])
        self.scope.append((total, t, "local"))
        return made + [["for", j, const("u64", r.choice((0, 0, 1))), end, body]]

    def moved_index(self, array, store):
        """Move the index of a store in some iterations, so that two of them
        may meet. The planner has to notice."""
        r = self.random
        at = self.name("at")
        move = binary("+", var("u64", at), const("u64", 1))
        if self.chance(0.5):
            made = [["let", at, store[2]], ["if", self.value("bool", 1), [["set", at, move]], []]]
        else:
            made = [["let", at, binary("+", store[2], binary("%", self.value("u64", 1), const("u64", r.choice((2, 7)))))]]
        store = ["store", array["name"], var("u64", at), exchange(store[3], store[2], var("u64", at))]
        return made + [["if", ["cmp", "bool", "<", var("u64", at), ["len", "u64", array["name"]]], [store], []]]

    def constant_for(self, array):
        t = ELEMENT[array["element"]]
        return const("u64", self.random.randrange(256)) if array["element"] == "u8" else self.constant(t)

    def block_index(self, i):
        """An index and the constants that an iteration adds to it."""
        r = self.random
        u = lambda n: const("u64", n)
        back = binary("-", binary("-", var("u64", "n"), u(1)), i)
        size, index, room = r.choice((("4n+9", binary("*", i, u(3)), 3), ("4n+9", binary("*", i, u(4)), 4), ("4n+9", binary("<<", i, u(2)), 4),
                                      ("4n+9", binary("+", binary("*", back, u(3)), u(4)), 3), ("nw+9", binary("*", i, var("u64", "w")), 3),
                                      ("nw+9", binary("*", var("u64", "w"), i), 2), ("4n+9", binary("*", binary("+", i, u(1)), u(3)), 3)))
        # Now and then the blocks of two iterations touch.
        room += self.chance(0.1) or self.chance(self.conflict)
        offsets = r.sample(range(room), r.randint(2, room))
        if index[2] == "*" and index[3][0] == "bin" and self.chance(0.5):
            offsets = [o - room for o in offsets]
        return size, index, offsets

    def store_index(self, i, j):
        r = self.random
        u = lambda n: const("u64", n)
        name = lambda n: var("u64", n)
        if j:
            if self.chance(self.conflict):
                return r.choice((("hv", binary("+", binary("*", i, name("h")), j)), ("hv", binary("+", i, j)), ("hv", j), ("hv", i),
                                 ("wide", binary("+", binary("*", i, name("w")), j)), ("wide", binary("+", binary("*", j, name("m")), i)),
                                 ("wide", binary("%", binary("+", binary("*", i, name("p")), j), ["len", "u64", None]))))
            row = binary("*", i, name("v"))
            return r.choice((("hv", binary("+", row, j)), ("hv", binary("+", row, j)), ("hv", binary("+", j, binary("*", name("v"), i))),
                             ("hv", binary("+", binary("*", j, name("h")), i)), ("wide", binary("+", binary("+", row, j), u(3))),
                             ("hv", binary("+", binary("*", binary("-", binary("-", name("h"), u(1)), i), name("v")), j)),
                             ("wide", binary("+", binary("*", i, binary("+", name("v"), u(2))), j))))
        if self.chance(self.conflict):
            return r.choice((("n", binary("/", i, u(2))), ("n", binary("%", i, u(5))), ("n", binary("&", i, u(6))), ("5", u(0)),
                             ("n", binary("%", binary("*", i, name("p")), ["len", "u64", None])), ("2n+1", binary("*", i, name("m"))),
                             ("nw+m", binary("*", i, name("w"))), ("n", binary("%", binary("+", i, name("z64")), ["len", "u64", None]))))
        return r.choice((("n", i), ("n", i), ("n", i), ("n", i), ("n+3", i), ("2n+1", i), ("n", binary("-", binary("-", name("n"), u(1)), i)),
                         ("n+3", binary("+", i, u(r.randint(1, 3)))), ("2n+1", binary("*", i, u(2))),
                         ("2n+1", binary("+", binary("*", i, u(2)), u(1)))))

    def update(self, body, array):
        """Combine values with elements that several iterations may mean, like
        a histogram. Some loops break the rules that make the order harmless."""
        r = self.random
        t, size = ELEMENT[array["element"]], ["len", "u64", array["name"]]
        kinds = (("+", "-"), ("&",), ("|",), ("^",)) if t == "u32" or self.chance(0.1) else (("&",), ("|",), ("^",))
        kind = r.choice((kinds[0], r.choice(kinds)))
        i = self.loops[-1]
        for _ in range(r.choice((1, 1, 2, 3))):
            index = binary("%", r.choice((self.value("u64", 2), self.value("u64", 1), binary("/", i, const("u64", r.choice((3, 40)))),
                                          binary("*", i, const("u64", 2654435761)), i, const("u64", r.choice((0, 3))))), size)
            if self.chance(self.danger):
                index = r.choice((binary("&", i, const("u64", 7)), binary("+", index, binary("&", i, const("u64", 1)))))
            made = []
            if self.chance(0.5):
                at = self.name("at")
                made, index = [["let", at, index]], var("u64", at)
            old, op, value = ["load", t, array["name"], index], r.choice(kind), self.value(t, 2)
            if self.chance(self.conflict / 4):
                # Another operation, another element or one more use.
                pick = r.random()
                if pick < 0.3:
                    op = r.choice("+-&|^*")
                elif pick < 0.6:
                    old = ["load", t, array["name"], binary("%", binary("+", index, const("u64", 1)), size)]
                else:
                    value = ["load", t, array["name"], binary("%", i, size)]
            new = binary(op, value, old) if op != "-" and self.chance(0.3) else binary(op, old, value)
            if self.chance(0.25):
                new = binary(r.choice(kind), new, self.value(t, 1))
            made.append(["store", array["name"], index, new])
            pick = r.random()
            if pick < 0.25:
                made = [["if", self.value("bool", 2), made, []]]
            elif pick < 0.4:
                made = [["for", self.name("k"), const("u64", 0), r.choice((const("u64", 3), var("u64", "w"))), made]]
            for statement in made:
                if statement is made[0]:
                    self.insert(body, statement)
                else:
                    body.insert(r.randint(body.index(made[0]) + 1, len(body)), statement)

    def reduction(self, body, before, after, given=None):
        """Combine values, or the given one, into an integer from outside the loop.

        Most of them follow the forms that a planner can split between
        threads. The rest use the variable once more and must be refused."""
        r = self.random
        kept = [k for k in self.kept if k[1] in ("u64", "i64", "u32") and given is None]
        if kept and self.chance(0.4):
            total, t, kind = r.choice(kept)
        else:
            t, kind = r.choice((("u64", "sum"), ("u64", "sum"), ("i64", "sum"), ("u32", "sum"), ("u32", "most"), ("u64", "most")))
            if given:
                t, kind = given[0], r.choice(("sum", "sum", "most")) if given[0] != "i64" else "sum"
            total = self.name("total")
            start = r.choice((0, 0, 1, 7, 300, 2**31, 2**32 - 1, 2**32 - 300, 2**32, 2**33 + 5, 2**63, 2**64 - 1, 2**64 - 300))
            start = start & MASK[t] if t != "i64" else r.choice((0, -1, -2**63, 2**63 - 1, 5))
            before.append(["let", total, const(t, start) if self.chance(0.8) else self.scalar(t)])
            self.kept.append((total, t, kind))
        if kind == "sum":
            op = r.choice("++++--|^&")
            value = given[1] if given else self.value(t, 2)
            if t != "u32" and self.chance(0.2):
                value = binary("|", value, const(t, 0xFFFFFF00))  # The lower half wraps at every step.
            value = binary(op, var(t, total), value)
            if self.chance(0.25):
                value = binary("+" if op == "-" else "-" if op == "+" else op, value, self.value(t, 1))
            update = [["set", total, value]]
        else:
            value = given[1] if given else self.value(t, 2)
            if t == "u64" and self.chance(0.85):
                value = binary("&", value, const(t, r.choice((2**32 - 1, 2**32 - 1, 255))))
                if self.chance(0.15):
                    value = binary("&", binary("|", value, const(t, 2**32 - 1)), const(t, 2**32 - 1))
            x = value
            update = []
            if self.chance(0.6):
                name = self.name("x")
                update, x = [["let", name, value]], var(t, name)
            sides = r.choice(((x, var(t, total)), (var(t, total), x)))
            update.append(["if", ["cmp", "bool", r.choice(("<", "<=", ">", ">=")), *sides], [["set", total, x]], []])
        if self.chance(0.1):
            # Now the order of the iterations matters.
            value = self.value(t, 1)
            update.append(r.choice((["set", total, binary("-", value, var(t, total))], ["set", total, binary("*", var(t, total), value)],
                                    ["set", total, binary("+", var(t, total), binary("&", var(t, total), value))],
                                    ["if", ["cmp", "bool", "==", binary("&", var(t, total), const(t, 1)), const(t, 1)], [["set", total, value]], []])))
        if self.chance(0.25):
            update = [["if", self.value("bool", 2), update, []]]
        elif self.chance(0.1):
            # One iteration offers a value, or none does.
            update = [["if", ["cmp", "bool", "==", self.loops[-1], const("u64", r.choice((0, 2, 40, 2**40)))], update, []]]
        if self.chance(0.15):
            turn = self.name("j")
            update = [["for", turn, const("u64", 0), const("u64", r.randint(0, 5)), update]]
        place = r.randint(0, len(body))
        body[place:place] = update
        if self.chance(0.2):
            # A fault that the iteration leaves behind before its next store.
            name = self.name("t")
            body.insert(0, ["let", name, self.risky(r.choice(("u64", "f32")))])
            if self.chance(0.7):
                body.insert(r.randint(1, len(body)), ["if", ["cmp", "bool", "==", binary("%", self.loops[-1], const("u64", r.choice((1, 2, 7)))), const("u64", 0)], [["continue"]], []])
        self.totals.append((total, t, "scalar"))
        after.append(["report", ["cast", "u64", var(t, total)] if t == "i64" else var(t, total)])

    def scalar(self, t):
        return var(t, self.random.choice([n for n, kind in SCALARS if kind == t]))

    def loop(self, outputs):
        """One outer loop with a store for each output."""
        r = self.random
        if not self.grid and self.chance(0.12):
            return self.element_loop(r.choice(outputs))
        whole = [a for a in outputs if a["length"] in (None, "n")]
        if not self.grid and whole and self.chance(0.25):
            return self.lonely_loop(r.choice(whole))
        mark = len(self.scope)
        i = self.name("i")
        self.scope.append((i, "u64", "index"))
        self.loops = [var("u64", i)]
        before, after, between = [], [], []
        fields = self.name("j") if self.grid else None
        if self.grid:
            self.scope.append((fields, "u64", "index"))
            self.loops.append(var("u64", fields))
        for array in outputs:
            size, index = self.store_index(self.loops[0], self.loops[1] if self.grid else None)
            array["offsets"] = None
            if not self.grid and array["length"] in (None, "4n+9", "nw+9") and self.chance(0.3):
                found, other, offsets = self.block_index(self.loops[0])
                if array["length"] in (None, found):
                    size, index, array["offsets"] = found, other, offsets
            if array["length"] not in (None, size):
                # Another loop has fixed the length of this array.
                size, index = array["length"], self.loops[0] if not self.grid else binary("+", binary("*", self.loops[0], var("u64", "v")), self.loops[1])
            array["length"] = size
            array["store"] = fix_length(index, array["name"])
        if self.grid and self.chance(0.6):
            between = self.between()
        carried = None
        named = [a for a in outputs if a["offsets"]]
        if self.chance(self.conflict / 2):
            # A reduction or another dependence through a local.
            t = r.choice(("u64", "f32", "u32"))
            carried = self.name("c")
            before.append(["let", carried, self.constant(t)])
            self.scope.insert(mark, (carried, t, "index"))
        if not carried and self.chance(0.3):
            # Nothing else may trap in this loop, or the other trap would
            # report what this one should have.
            return self.ended(outputs, mark, i, between, self.alone(r.choice(outputs)), fields)
        body = self.block(0, outputs)
        if carried:
            body.append(["set", carried, binary(r.choice("+*-"), var(t, carried), self.value(t, 2))])
            bits = ["bits", "u32", var(t, carried)] if t == "f32" else var(t, carried)
            after.append(["report", bits])
        if self.chance(self.reductions):
            if self.chance(0.4):
                body = self.block(0, [])  # nothing but the sums
            for _ in range(r.choice((1, 1, 2, 3))):
                self.reduction(body, before, after)
        for array in self.shared:
            if self.chance(0.8):
                self.update(body, array)
        if self.turning and self.chance(self.turning):
            for _ in range(r.choice((1, 1, 2, 3))):
                array = r.choice(outputs)
                t = ELEMENT[array["element"]]
                made, total = self.turning_loop(t, outputs=outputs)
                value = binary("&", var(t, total), const(t, 255)) if array["element"] == "u8" else var(t, total)
                body += made
                if self.chance(0.7):
                    body.append(["store", array["name"], self.own(array), value])
                if self.chance(self.reductions):
                    result, updates = var(t, total), []
                    self.reduction(updates, before, after, ("u32", ["bits", "u32", result]) if t == "f32" else (t, result))
                    body += updates
        if self.conflict and self.chance(0.1):
            self.insert(body, ["if", self.value("bool", 2), [["break"]], []])
        if self.grid:
            low, high = self.start(), var("u64", "v")
            if self.chance(0.15):
                low, high = r.choice(((low, self.loops[0]), (self.loops[0], high)))
            body = [*between, ["for", fields, low, high, body]]
            if self.chance(0.4):
                # Name the start of the row, as people write it.
                row, start = self.name("row"), binary("*", self.loops[0], var("u64", "v"))
                body = [["let", row, start], *exchange(body, start, var("u64", row))]
            outer = ["for", i, self.start(), var("u64", "h"), body]
        else:
            if named and self.chance(0.5):
                # Name the start of the block, as people write it.
                at = self.name("at")
                body = [["let", at, named[0]["store"]], *exchange(body, named[0]["store"], var("u64", at))]
            low, high = self.start(), var("u64", "n")
            if outputs[0]["length"] == "n" and self.chance(0.9 if self.simple else 0.5):
                high = ["len", "u64", outputs[0]["name"]]
            outer = ["for", i, low, high, body]
        for array in outputs:
            array["store"] = None
        self.loops = []
        del self.scope[mark:]
        # A later loop may read what this one has combined.
        self.scope += [total for total in dict.fromkeys(self.totals) if total not in self.scope and self.chance(0.4)]
        self.totals = []
        return before + [outer] + after

    def start(self):
        """Where a range begins. Some ranges turn out to be empty, in some time
        steps or in all, which nobody can see in the text."""
        r = self.random
        options = [const("u64", r.choice((0, 0, 0, 1, 2)))] * 7 + [var("u64", "w"), var("u64", "m")]
        if self.turn:
            turn = var("u64", self.turn)
            options += [turn, binary("*", turn, const("u64", r.choice((2, 5, 40)))), binary("*", turn, var("u64", "w"))]
        return r.choice(options)

    def between(self):
        """Names between the headers of two loops. They are evaluated once for
        each row, also if the row has no columns, and may trap there."""
        r, i, made = self.random, self.loops[0], []
        column, self.loops = self.scope.pop(), self.loops[:1]
        arrays, self.arrays = self.arrays, [a for a in self.arrays if not a["store"]]
        for _ in range(r.choice((1, 1, 2))):
            t = r.choice(self.types)
            pick = r.random()
            if self.arrays and pick < 0.6:
                array = r.choice(self.arrays)
                t = ELEMENT[array["element"]]
                near = [i, i, binary("+", i, const("u64", r.randint(1, 3))), binary("*", i, var("u64", "v"))]
                if self.turn:
                    # A later step may trap where the first ones did not.
                    near += [binary("+", i, var("u64", self.turn))] * 2
                index = r.choice(near)
                value = ["load", t, array["name"], index if self.chance(0.5) else self.safe_index(array)]
            elif t != "f32" and pick < 0.8:
                divisor = r.choice((var("u64", "v"), var("u64", "m"), binary("-", i, const("u64", r.randint(0, 20)))))
                value = binary(r.choice("/%"), i, divisor)
                t = "u64"
            elif pick < 0.9:
                value = ["cast", "u32", binary("*", i, r.choice((var("u64", "p"), const("u64", 2**25))))]
                t = "u32"
            else:
                value = self.constant(t)
            name = self.name("t")
            made.append(["let", name, value])
            self.scope.append((name, t, "index"))
        self.arrays = arrays
        self.scope.append(column)
        self.loops.append(var("u64", column[0]))
        return made

    def lonely_loop(self, array):
        """A late copy or a steered store and nothing else, as any other check
        would hide a lost one."""
        i, mark = self.name("i"), len(self.scope)
        array.update(length="n", store=var("u64", i), offsets=None)
        self.loops = [array["store"]]
        body = self.late_copy(array) if self.chance(0.6) and not self.whole else self.steered(array)
        array["store"], self.loops = None, []
        del self.scope[mark:]
        return [["for", i, const("u64", self.random.choice((0, 0, 1))), ["len", "u64", array["name"]], body]]

    def steered(self, array):
        """Store or not, depending on a value that the device may flush.

        Nothing loads the array, so only an untouched element shows that the
        device kept its hands off after a check failed."""
        r = self.random
        if self.whole:
            return [["if", self.value("bool", 2), [["store", array["name"], array["store"], self.constant_for(array)]], []]]
        floats = [a for a in self.arrays if a["element"] == "f32" and a is not array]
        x = self.load(r.choice(floats)) if floats and self.chance(0.8) else var("f32", "x")
        if self.chance(0.6):
            x = binary(r.choice("**+-/"), x, const("f32", r.choice((0x3F800000, 0x3F000000, 0xBF800000, 0x3FC00000))))
        test = ["cmp", "bool", r.choice(("<", ">", "==", "!=", "<=", ">=")), x, const("f32", 0)]
        return [["if", test, [["store", array["name"], array["store"], self.constant_for(array)]], []]]

    def element_loop(self, array):
        """Change every element of an array through the loop variable."""
        array["length"] = array["length"] or "n"
        mark = len(self.scope)
        x, t = self.name("e"), ELEMENT[array["element"]]
        self.scope.append((x, t, "index"))
        self.loops = [const("u64", 0)]
        arrays, self.arrays = self.arrays, [a for a in self.arrays if not a["mutable"]]
        body = self.block(0, [])
        for _ in range(self.random.choice((1, 1, 2))):
            change = ["set", x, self.stored(array)]
            body.append(["if", self.value("bool", 2), [change], []] if self.chance(0.2) else change)
        self.arrays, self.loops = arrays, []
        del self.scope[mark:]
        return [["each", x, array["name"], True, body]]

    def steps(self, outputs):
        """Loops inside a loop over time steps, as in a simulation.

        A later loop may read at any index what an earlier one has written."""
        r = self.random
        self.cost = max(self.cost, 4)
        mark = len(self.scope)
        turn = self.turn = self.name("turn")
        self.scope.append((turn, "u64", "scalar"))
        body = []
        kept, self.kept = self.kept, []  # what a step declares ends with it
        if self.chance(0.3):
            phase = self.name("phase")
            body.append(["let", phase, binary(r.choice("+*"), var("u64", turn), const("u64", r.randint(1, 9)))])
            self.scope.append((phase, "u64", "scalar"))
        for _ in range(r.choice((1, 1, 2, 2, 3))):
            chosen = r.sample(outputs, r.randint(1, len(outputs)))
            body += self.function(chosen) if self.chance(0.4) else self.loop(chosen)
        when = ["cmp", "bool", "==", var("u64", turn), const("u64", r.randint(0, 5))]
        if self.chance(0 if self.calm else 0.12):
            self.insert(body, ["if", when, [["fail", "stopped"]], []])
        if self.chance(0.02 if self.calm else 0.12):
            seen = r.choice(outputs)
            read = ["load", ELEMENT[seen["element"]], seen["name"], const("u64", r.randint(0, 2))]
            self.insert(body, ["report", ["bits", "u32", read] if seen["element"] == "f32" else read])
        if self.chance(0.08):
            self.insert(body, ["if", when, [["break"]], []])
        del self.scope[mark:]
        self.turn = None
        self.kept = kept
        return [["for", turn, const("u64", r.choice((0, 0, 1))), const("u64", r.choice((3, 6, 10, 20) if self.big else (0, 1, 2, 3, 4, 6))), body]]

    def function(self, outputs, depth=0):
        """The loops of a step in a function of their own, or two deep."""
        r = self.random
        outer, kept = self.scope, self.kept
        scalars = [(n, t) for n, t, level in outer if level == "scalar" and "." not in n and n != "z64"] + [("z64", "u64")]
        self.scope, self.kept = [(n, t, "scalar") for n, t in scalars], []
        body = []
        for _ in range(r.choice((1, 1, 2))):
            body += self.function(outputs, 1) if depth == 0 and self.chance(0.25) else self.loop(outputs)
        unlikely = ["cmp", "bool", "==", binary("&", var("u64", "m"), const("u64", 3)), const("u64", r.randint(0, 3))]
        if self.chance(0.25):
            self.insert(body, ["if", unlikely, [["return"]], []])
        if self.chance(0.15):
            self.insert(body, ["if", unlikely, [["fail", "stopped { in a function"]], []])
        self.scope, self.kept = outer, kept
        arrays = []
        for a in self.arrays + self.shared:
            stored = a["mutable"] and stores(body, a["name"])
            if stored or mentions_array(body, a["name"]) or self.chance(0.2):
                # Some functions ask for more than they need.
                arrays.append({"name": a["name"], "element": a["element"], "mut": stored or a["mutable"] and self.chance(0.3)})
        given = []
        for n, t in scalars:
            value = var(t, n)
            if t in ("u32", "f32") and self.chance(0.15):
                value = binary("*" if t == "f32" else "^", value, const(t, 0x3F400000 if t == "f32" else 5))
            given.append(value)
        return [["do", self.name("part"), arrays, [{"name": n, "type": t} for n, t in scalars], given, body]]

    def kernel(self, number):
        r = self.random
        self.cost = 1
        self.turn = None
        self.kept = []
        self.reads = self.reading > 0 and self.chance(self.reading)
        self.grid = self.chance(0.3)
        self.arrays = []
        for k in range(r.randint(1, 3)):
            self.arrays.append({"name": f"a{k}", "element": r.choice(self.elements), "mutable": False, "store": None,
                                "length": r.choice(("hv", "hv", "5")) if self.grid else r.choice(("n", "n", "n+3", "2n+1", "5")), "view": self.chance(0.3)})
        outputs = []
        for k in range(r.choice((1, 1, 2, 2, 3))):
            outputs.append({"name": f"o{k}", "element": r.choice(self.elements), "mutable": True, "store": None, "length": None, "view": False})
        self.arrays += outputs
        self.shared = []
        if self.updates and self.chance(self.updates):
            for k in range(r.choice((1, 1, 2))):
                self.shared.append({"name": f"bins{k}", "element": r.choice(("u32", "u32", "u32", "u64")), "mutable": True, "store": None,
                                    "length": r.choice(("7m+1", "7m+1", "7m+1", "5", "n", "4n+9")), "view": False})
        # z64 is the signed scalar as u64, so it is usually enormous.
        self.scope = [(name, t, "scalar") for name, t in SCALARS + FIELDS]
        body = [["let", "z64", ["cast", "u64", var("i64", "z")]]]
        for _ in range(r.choice((1, 1, 2))):
            body += self.steps(outputs) if self.chance(0.85 if self.calm else 0.5 if self.grid else 0.25) else self.loop(outputs)
        for array in outputs:
            array["length"] = array["length"] or "n"  # no loop stored to it
        self.arrays += self.shared
        inputs = [a for a in self.arrays if not a["mutable"]]
        same = [(a, b) for a in inputs for b in inputs if a["name"] < b["name"] and a["element"] == b["element"] and a["length"] == b["length"]]
        if same and self.chance(0.5):
            a, b = r.choice(same)
            b["alias"] = a["name"]
        if self.chance(self.lengths):
            body = self.measured(body)
        if self.reads:
            body = [["if", ["cmp", "bool", "!=", ["size", "u64", "word"], const("u64", 0)], body, []]]
        return {"name": f"kernel{number}", "arrays": self.arrays, "body": body, "cost": self.cost * (2 if self.grid else 1)}

    def measured(self, body):
        """Let the length of a string take the place of another scalar: in
        values, offsets, strides, the limits of loops and the sides of a grid."""
        r = self.random
        old = r.choice(("v", "v", "w") if self.grid else ("w", "w", "m"))
        for array in self.arrays:
            array["measured"] = old
        calls = any(part[0] == "do" for part in every_statement(body))
        pick = 0 if calls else r.random()
        if pick < 0.4:
            # Functions receive the string and measure it themselves.
            return exchange(body, var("u64", old), ["size", "u64", "word"])
        if pick < 0.65:
            size = self.name("size")
            return [["let", size, ["size", "u64", "word"]], *exchange(body, var("u64", old), var("u64", size))]
        # A local string that changes between two loops or two steps.
        label = self.name("label")
        body = exchange(body, var("u64", old), ["size", "u64", label])
        lists = [body] + [part[4] for part in body if part[0] == "for" and part[1].startswith("turn")]
        for _ in range(r.randint(1, 2)):
            change = ["set", label, r.choice((["text", "string", r.choice(WORDS)], var("string", "word")))]
            into = r.choice(lists)
            turns = [part[1] for part in body if part[0] == "for" and part[4] is into]
            if turns and self.chance(0.5):
                change = ["if", ["cmp", "bool", "==", var("u64", turns[0]), const("u64", r.randint(0, 3))], [change], []]
            into.insert(r.randint(0, len(into)), change)
        if self.chance(0.15):
            # The planner refuses a loop that changes, makes or reads a string.
            loops = [part for part in body if part[0] == "for"]
            if loops:
                index = var("u64", loops[0][1])
                loops[0][4].insert(0, r.choice((
                    ["set", label, ["text", "string", r.choice(WORDS)]],
                    ["let", self.name("part"), ["text", "string", r.choice(WORDS)]],
                    ["let", self.name("t"), ["byte", "u64", "word", binary("&", index, const("u64", 1))]])))
        return [["let", label, var("string", "word")], *body]

    def helper(self):
        r = self.random
        self.loops = []
        self.arrays = []
        self.cost = 1
        params = [(self.name("g"), r.choice(TYPES)) for _ in range(r.randint(1, 3))]
        result = r.choice(TYPES)
        self.scope = [(name, t, "scalar") for name, t in params]
        known = self.helpers
        body = []
        for _ in range(r.randint(0, 2)):
            body.append(self.local())
        if self.chance(0.5):
            body.append(["if", self.value("bool", 2), [["return", self.value(result, 2)]], []])
        if self.chance(0.2):
            body += self.inner_loop_without_scalars()
        if self.turning and self.chance(self.turning):
            made, total = self.turning_loop(result, result=result)
            body += made
            self.scope.append((total, result, "local"))
            if self.chance(0.7):
                body.append(["return", var(result, total)])
                self.helpers = known
                return {"name": self.name("help"), "params": params, "result": result, "body": body}
        body.append(["return", self.value(result)])
        self.helpers = known
        return {"name": self.name("help"), "params": params, "result": result, "body": body}

    def inner_loop_without_scalars(self):
        if self.whole:
            return []
        total, j = self.name("s"), self.name("j")
        self.scope.append((total, "f32", "local"))
        made = [["let", total, self.constant("f32")],
                ["for", j, const("u64", 0), const("u64", self.random.randint(1, 6)),
                 [["set", total, binary("+", binary("*", var("f32", total), const("f32", 0x3F400000)), self.value("f32", 1))]]]]
        return made


def every_statement(body):
    for part in body:
        yield part
        for inner in part:
            if isinstance(inner, list) and inner and isinstance(inner[0], list):
                yield from every_statement(inner)


def length_of(array, size):
    """The length of an array as an expression of the source or of C."""
    text = LENGTHS[array["length"]]
    return re.sub(rf"\b{array['measured']}\b", size, text) if array.get("measured") else text


def fix_length(tree, name):
    """Point a length without an array at the array being stored."""
    if not isinstance(tree, list):
        return tree
    if tree[0] == "len" and tree[2] is None:
        return ["len", "u64", name]
    return [fix_length(part, name) for part in tree]


def mentions(tree, name):
    if not isinstance(tree, list):
        return False
    return tree[:1] == ["var"] and tree[2] == name or any(mentions(part, name) for part in tree)


def mentions_array(tree, name):
    if not isinstance(tree, list):
        return isinstance(tree, dict) and tree.get("name") == name and "element" in tree
    return tree[:1] in (["load"], ["len"], ["each"]) and tree[2] == name or any(mentions_array(part, name) for part in tree)


def stores(tree, name):
    """Whether these statements change the array."""
    if not isinstance(tree, list):
        return isinstance(tree, dict) and tree.get("name") == name and bool(tree.get("mut"))
    return tree[:2] == ["store", name] or tree[:1] == ["each"] and tree[2] == name and tree[3] or any(stores(part, name) for part in tree)


def exchange(tree, old, new):
    if tree == old:
        return new
    return [exchange(part, old, new) for part in tree] if isinstance(tree, list) else tree


# Vela source.

def vela_const(t, value):
    if t == "string":
        return f'"{value}"'
    if t == "bool":
        return "true" if value else "false"
    if t == "f32":
        # Usually as people write it. The planner knows such a value, but has
        # to check one made from bits.
        number = repr(abs(struct.unpack("<f", struct.pack("<I", value))[0]))
        if value % 7 == 3 or value == 0x80000000 or not number.replace(".", "").isdigit():
            return f"f32FromBits(u32({value}))"
        return f"(-f32({number}))" if value >> 31 else f"f32({number})"
    if t == "u32":
        return f"u32({value})"
    if t == "i64":
        return "(i64(1) << 63)" if value == -2**63 else f"(-{-value})" if value < 0 else f"i64({value})"
    return str(value)


def vela_expr(e):
    kind, t = e[0], e[1]
    if kind == "const":
        return vela_const(t, e[2])
    if kind == "var":
        return e[2]
    if kind in ("bin", "cmp"):
        return f"({vela_expr(e[3])} {e[2]} {vela_expr(e[4])})"
    if kind in ("and", "or"):
        return f"({vela_expr(e[2])} {'&&' if kind == 'and' else '||'} {vela_expr(e[3])})"
    if kind in ("not", "neg", "inv"):
        return f"({dict(neg='-', inv='~')[kind] if kind != 'not' else '!'}{vela_expr(e[2])})"
    if kind == "load":
        return f"{e[2]}[{vela_expr(e[3])}]"
    if kind in ("len", "size"):
        return f"{e[2]}.len"
    if kind == "text":
        return vela_const("string", e[2])
    if kind == "byte":
        return f"u64({e[2]}[{vela_expr(e[3])}])"
    if kind == "call":
        return f"{e[2]}({', '.join(map(vela_expr, e[3:]))})"
    if kind in ("sqrt", "popcount"):
        return f"{kind}({vela_expr(e[2])})"
    if kind == "bits":
        return f"f32Bits({vela_expr(e[2])})"
    if kind == "frombits":
        return f"f32FromBits({vela_expr(e[2])})"
    if kind == "widened":
        return f"f32(f64({vela_expr(e[3])}) {e[2]} f64({vela_expr(e[4])}))"
    if kind == "cast":
        inner = vela_expr(e[2])
        if t == "f32" or e[2][1] == "f32":
            inner = f"f64({inner})"
        return f"{t}({inner})"
    raise ValueError(kind)


def vela_block(body, depth, functions):
    """Lines for these statements. Functions that they call go to functions."""
    pad = "    " * depth
    out = []
    for s in body:
        kind = s[0]
        if kind in ("let", "set"):
            out.append(f"{pad}{s[1]} = {vela_expr(s[2])}")
        elif kind == "store":
            out.append(f"{pad}{s[1]}[{vela_expr(s[2])}] = {vela_expr(s[3])}")
        elif kind == "if":
            out.append(f"{pad}if {vela_expr(s[1])} {{")
            out += vela_block(s[2], depth + 1, functions)
            if s[3]:
                out.append(f"{pad}}} else {{")
                out += vela_block(s[3], depth + 1, functions)
            out.append(f"{pad}}}")
        elif kind == "for":
            out.append(f"{pad}for {s[1]} in {vela_expr(s[2])}..{vela_expr(s[3])} {{")
            out += vela_block(s[4], depth + 1, functions) + [f"{pad}}}"]
        elif kind == "each":
            out.append(f"{pad}for {'mut ' if s[3] else ''}{s[1]} in {s[2]} {{")
            out += vela_block(s[4], depth + 1, functions) + [f"{pad}}}"]
        elif kind == "while":
            out.append(f"{pad}while {vela_expr(s[1])} {{")
            out += vela_block(s[2], depth + 1, functions) + [f"{pad}}}"]
        elif kind == "return":
            out.append(f"{pad}return {vela_expr(s[1])}" if len(s) > 1 else f"{pad}return")
        elif kind == "do":
            given = [f"{'mut ' if a['mut'] else ''}{a['name']}" for a in s[2]] + [vela_expr(e) for e in s[4]]
            out.append(f"{pad}{s[1]}({', '.join(given)})")
            taken = [f"{'mut ' if a['mut'] else ''}{a['name']}: {a['element']}[]" for a in s[2]] + [f"{n['name']}: {n['type']}" for n in s[3]]
            functions.append("\n".join([f"fn {s[1]}({', '.join(taken)}) {{", *vela_block(s[5], 1, functions), "}"]))
        elif kind == "report":
            value = vela_expr(s[1])
            out.append(f"{pad}print({'u64(' + value + ')' if s[1][1] == 'u32' else value})")
        elif kind == "fail":
            out.append(f'{pad}fail("{s[1]}")')
        else:
            out.append(pad + kind)
    return out


VELA_RUNTIME = """
fn next(s: u64) -> u64 { return s * 6364136223846793005 + 1442695040888963407 }

fn word(s: u64, mode: u64) -> u64 {
    r = s >> 24
    if mode == 0 || mode == 3 { return r % 300 }
    if mode == 1 { return r ^ (s << 30) }
    if mode >= 6 {
        near = (1 << (9041413368188936 >> ((mode - 6) * 8) & 255)) - 1 - (r & 7)
        if (r >> 3) & 1023 == 0 { return near + 9 }
        return near
    }
    k = r & 7
    if k == 0 { return 0 }
    if k == 1 { return 0 - 1 }
    if k == 2 { return 1 << 63 }
    if k == 3 { return (r >> 3) & 1 }
    // Rounding to f64 first changes the f32 that such a number becomes.
    if k == 4 { return (((r >> 3) | 0x800000) << 40) | (1 << 39) | 1 }
    return r >> ((r >> 5) & 31)
}

fn real(s: u64, mode: u64) -> u32 {
    r = s >> 24
    if mode == 0 || mode == 3 { return f32Bits((f32(f64(r & 255)) - f32(96.0)) / f32(8.0)) }
    e = 119 + (s >> 60)
    if mode == 4 {
        // Magnitudes around 2^-51, 2^-103 and the smallest normal number.
        k = s >> 62
        e = 74 + ((s >> 57) & 7)
        if k == 1 { e = 22 + ((s >> 57) & 7) }
        if k == 2 { e = 1 + ((s >> 57) & 7) }
    }
    return u32((r & 0x807fffff) | (e << 23))
}

// One value in an array that the device alone would get wrong.
fn special(s: u64, mode: u64) -> u32 {
    table = u32s(16)
    table[0] = u32(1)
    table[1] = u32(0x807fffff)
    table[2] = u32(0x7fa12345)
    table[3] = u32(0xffc00001)
    table[4] = u32(0x7f800000)
    table[5] = u32(0x80000000)
    table[6] = u32(0x00800000)
    table[7] = u32(0x80ffffff)
    table[8] = u32(0x5f000000)
    table[9] = u32(0xdf000001)
    table[10] = u32(0x5f7fffff)
    table[11] = u32(0x0c000001)
    table[12] = u32(0x26000000)
    table[13] = u32(0x7f7fffff)
    table[14] = u32(0x00400000)
    table[15] = u32(0x7fc00000)
    if mode == 5 { return table[(s >> 30) & 1] }
    return table[(s >> 30) & 15]
}

fn fill_u8(mut a: u8[], seed: u64, mode: u64) {
    s = seed
    for i in 0..a.len {
        s = next(s)
        a[i] = word(s, mode) & 255
    }
}
fn fill_u64(mut a: u64[], seed: u64, mode: u64) {
    s = seed
    for i in 0..a.len {
        s = next(s)
        a[i] = word(s, mode)
    }
}
fn fill_u32(mut a: u32[], seed: u64, mode: u64) {
    s = seed
    for i in 0..a.len {
        s = next(s)
        a[i] = u32(word(s, mode) & 0xffffffff)
    }
}
fn fill_f32(mut a: f32[], seed: u64, mode: u64) {
    s = seed
    for i in 0..a.len {
        s = next(s)
        a[i] = f32FromBits(real(s, mode))
    }
    if mode > 1 && a.len > 0 { a[(s >> 20) % a.len] = f32FromBits(special(s, mode)) }
}
fn sum_u8(a: u8[]) -> u64 {
    h = a.len
    for i in 0..a.len { h = (h ^ a[i]) * 0x100000001b3 }
    return h
}
fn sum_u64(a: u64[]) -> u64 {
    h = a.len
    for i in 0..a.len { h = ((h ^ a[i]) * 0x100000001b3) ^ (h >> 29) }
    return h
}
fn sum_u32(a: u32[]) -> u64 {
    h = a.len
    for i in 0..a.len { h = (h ^ u64(a[i])) * 0x100000001b3 }
    return h
}
fn sum_f32(a: f32[]) -> u64 {
    h = a.len
    for i in 0..a.len { h = (h ^ u64(f32Bits(a[i]))) * 0x100000001b3 }
    return h
}
"""
MAKE = {"u8": "heap", "u32": "u32s", "f32": "f32s", "u64": "array"}


def vela(program):
    functions = []
    out = ["struct Pack { gain: f32, bias: u32, step: u64 }", VELA_RUNTIME]
    for h in program["helpers"]:
        out.append(f"fn {h['name']}({', '.join(f'{n}: {t}' for n, t in h['params'])}) -> {h['result']} {{")
        out += vela_block(h["body"], 1, functions) + ["}"]
    scalars = ", ".join(f"{n}: {t}" for n, t in SCALARS)
    for k in program["kernels"]:
        arrays = ", ".join(f"{'mut ' if a['mutable'] else ''}{a['name']}: {a['element']}[]" for a in k["arrays"])
        out.append(f"fn {k['name']}({arrays}, {scalars}, r: Pack) {{")
        out += vela_block(k["body"], 1, functions) + ["}"]
        out.append(f"fn run_{k['name']}({scalars}, r: Pack, seed: u64, mode: u64) {{")
        actual = []
        for i, a in enumerate(k["arrays"]):
            if a.get("alias"):
                # The same array again, or an overlapping view of it.
                source = next(b for b in k["arrays"] if b["name"] == a["alias"])
                actual.append(actual[k["arrays"].index(source)])
                continue
            pad = " + 5" if a["view"] else ""
            out.append(f"    {a['name']} = {MAKE[a['element']]}({length_of(a, 'word.len')}{pad})")
            out.append(f"    fill_{a['element']}(mut {a['name']}, seed + {i}, mode)")
            actual.append(f"mut {a['name']}" if a["mutable"] else f"view({a['name']}, 2, {length_of(a, 'word.len')})" if a["view"] else a["name"])
        out.append(f"    {k['name']}({', '.join(actual)}, {', '.join(n for n, _ in SCALARS)}, r)")
        for a in k["arrays"]:
            if not a.get("alias"):
                out.append(f"    print(sum_{a['element']}({a['name']}))")
        out.append("}")
    out += functions
    out += ["fn main() {", "    skip = arg(1)", "    from = skip.len"]
    for c, case in enumerate(program["cases"]):
        values = ", ".join(vela_const(t, v) for (_, t), v in zip(SCALARS, case))
        pack = ", ".join(vela_const(t, v) for (_, t), v in zip(FIELDS, case[len(SCALARS):]))
        out.append(f"    if from <= {c} {{")
        out += [f"        run_{k['name']}({values}, Pack({pack}), {case[-2]}, {case[-1]})" for k in program["kernels"]]
        out += [f'        print("case {c}")', "    }"]
    return "\n".join(out + ["}"]) + "\n"


# C source. Each operation gets its own statement, which fixes the order.

C_TYPE = {"u64": "uint64_t", "i64": "int64_t", "u32": "uint32_t", "f32": "float", "bool": "int", "string": "const char *"}
C_ELEMENT = {"u8": "uint8_t", "u32": "uint32_t", "f32": "float", "u64": "uint64_t"}
C_RUNTIME = """
#include <inttypes.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
static void trap(const char *why) { fflush(stdout); fprintf(stderr, "%s\\n", why); _Exit(70); }
static void bad_index(uint64_t i, uint64_t n) { char why[64]; snprintf(why, sizeof why, "index %" PRIu64 ", length %" PRIu64, i, n); trap(why); }
static void check(uint64_t i, uint64_t n) { if (i >= n) bad_index(i, n); }
static uint32_t narrow(uint64_t x) { if (x >> 32) trap("u32 out of range"); return (uint32_t)x; }
static uint32_t bits(float x) { uint32_t u; memcpy(&u, &x, 4); return u; }
static float unbits(uint32_t u) { float x; memcpy(&x, &u, 4); return x; }
static uint64_t to_u64(float x) { return !(x > 0) ? 0 : x >= 0x1p64f ? UINT64_MAX : (uint64_t)x; }
static int64_t to_i64(float x) { return x != x ? 0 : x >= 0x1p63f ? INT64_MAX : x < -0x1p63f ? INT64_MIN : (int64_t)x; }
static int64_t divide(int64_t a, int64_t b) { return b == -1 ? (int64_t)(0 - (uint64_t)a) : a / b; }
static int64_t rest(int64_t a, int64_t b) { return b == -1 ? 0 : a % b; }
static uint64_t next(uint64_t s) { return s * 6364136223846793005u + 1442695040888963407u; }
static uint64_t word(uint64_t s, uint64_t mode) {
    uint64_t r = s >> 24;
    if (mode == 0 || mode == 3) return r % 300;
    if (mode == 1) return r ^ s << 30;
    if (mode >= 6) return (1ull << (9041413368188936ull >> (mode - 6) * 8 & 255)) - 1 - (r & 7) + ((r >> 3 & 1023) == 0 ? 9 : 0);
    switch (r & 7) {
    case 0: return 0;
    case 1: return UINT64_MAX;
    case 2: return 1ull << 63;
    case 3: return r >> 3 & 1;
    case 4: return (r >> 3 | 0x800000) << 40 | 1ull << 39 | 1;
    }
    return r >> (r >> 5 & 31);
}
static uint32_t real(uint64_t s, uint64_t mode) {
    uint64_t r = s >> 24, e = 119 + (s >> 60), k = s >> 62;
    if (mode == 0 || mode == 3) return bits(((float)(r & 255) - 96) / 8);
    if (mode == 4) e = (k == 1 ? 22 : k == 2 ? 1 : 74) + (s >> 57 & 7);
    return (uint32_t)((r & 0x807fffff) | e << 23);
}
static uint32_t special(uint64_t s, uint64_t mode) {
    static const uint32_t table[] = {1, 0x807fffff, 0x7fa12345, 0xffc00001, 0x7f800000, 0x80000000, 0x00800000, 0x80ffffff,
        0x5f000000, 0xdf000001, 0x5f7fffff, 0x0c000001, 0x26000000, 0x7f7fffff, 0x00400000, 0x7fc00000};
    return table[s >> 30 & (mode == 5 ? 1 : 15)];
}
#define FILL(name, type, value, last) static type *name(uint64_t n, uint64_t s, uint64_t mode) { \\
    type *a = calloc(n + 1, sizeof *a); for (uint64_t i = 0; i < n; i++) { s = next(s); a[i] = value; } last; return a; }
FILL(fill_u8, uint8_t, (uint8_t)word(s, mode), )
FILL(fill_u32, uint32_t, (uint32_t)word(s, mode), )
FILL(fill_u64, uint64_t, word(s, mode), )
FILL(fill_f32, float, unbits(real(s, mode)), if (mode > 1 && n) a[(s >> 20) % n] = unbits(special(s, mode)))
#define SUM(name, type, value, more) static void name(const type *a, uint64_t n) { uint64_t h = n; \\
    for (uint64_t i = 0; i < n; i++) h = ((h ^ (value)) * 0x100000001b3u) ^ (more); printf("%" PRIu64 "\\n", h); }
SUM(sum_u8, uint8_t, a[i], 0)
SUM(sum_u32, uint32_t, a[i], 0)
SUM(sum_u64, uint64_t, a[i], h >> 29)
SUM(sum_f32, float, bits(a[i]), 0)
"""


class C:
    def __init__(self):
        self.out = []
        self.functions = []
        self.temps = 0
        self.elements = {}  # a loop variable that stands for an array element

    def line(self, text):
        self.out.append(text)

    def temp(self, t, value):
        self.temps += 1
        name = f"_{self.temps}"
        self.line(f"{C_TYPE[t]} {name} = {value};")
        return name

    def const(self, t, value):
        if t == "f32":
            return f"unbits({value}u)"
        if t == "i64":
            return f"(int64_t){value % 2**64}u"
        if t == "string":
            return f'"{value}"'
        return str(int(value)) + ("u" if t != "bool" else "")

    def expr(self, e):
        kind, t = e[0], e[1]
        if kind == "const":
            return self.temp(t, self.const(t, e[2]))
        if kind == "var":
            # A temporary, because Vela reads the variable now.
            return self.temp(t, e[2].replace(".", "_"))
        if kind == "bin":
            op, a, b = e[2], self.expr(e[3]), self.expr(e[4])
            if op in ("/", "%"):
                self.line(f"if ({b} == 0) trap(\"division by zero\");")
                if t == "i64":
                    return self.temp(t, f"{'divide' if op == '/' else 'rest'}({a}, {b})")
            if op in ("<<", ">>"):
                mask = 31 if t == "u32" else 63
                if t == "i64" and op == "<<":
                    return self.temp(t, f"(int64_t)((uint64_t){a} << ({b} & {mask}))")
                return self.temp(t, f"{a} {op} ({b} & {mask})")
            if t == "i64" and op in "+-*":
                return self.temp(t, f"(int64_t)((uint64_t){a} {op} (uint64_t){b})")
            return self.temp(t, f"{a} {op} {b}")
        if kind == "cmp":
            a, b = self.expr(e[3]), self.expr(e[4])
            return self.temp(t, f"{a} {e[2]} {b}")
        if kind in ("and", "or"):
            left = self.temp("bool", self.expr(e[2]))
            self.line(f"if ({'' if kind == 'and' else '!'}{left}) {{")
            self.line(f"{left} = {self.expr(e[3])}; }}")
            return left
        if kind == "not":
            return self.temp(t, f"!{self.expr(e[2])}")
        if kind == "neg":
            a = self.expr(e[2])
            return self.temp(t, f"unbits(bits({a}) ^ 0x80000000u)" if t == "f32" else f"(int64_t)(0 - (uint64_t){a})")
        if kind == "inv":
            return self.temp(t, f"~{self.expr(e[2])}")
        if kind == "load":
            i = self.expr(e[3])
            self.line(f"check({i}, {e[2]}_n);")
            return self.temp(t, f"{e[2]}[{i}]")
        if kind == "len":
            return self.temp(t, f"{e[2]}_n")
        if kind == "size":
            return self.temp(t, f"strlen({e[2]})")
        if kind == "text":
            return self.temp(t, f'"{e[2]}"')
        if kind == "byte":
            i = self.expr(e[3])
            self.line(f"check({i}, strlen({e[2]}));")
            return self.temp(t, f"(uint8_t){e[2]}[{i}]")
        if kind == "call":
            return self.temp(t, f"{e[2]}({', '.join([self.expr(a) for a in e[3:]])})")
        if kind == "sqrt":
            return self.temp(t, f"sqrtf({self.expr(e[2])})")
        if kind == "popcount":
            return self.temp(t, f"__builtin_popcountll({self.expr(e[2])})")
        if kind == "bits":
            return self.temp(t, f"bits({self.expr(e[2])})")
        if kind == "frombits":
            return self.temp(t, f"unbits({self.expr(e[2])})")
        if kind == "widened":
            a, b = self.expr(e[3]), self.expr(e[4])
            if e[2] == "/":
                self.line(f"if ({b} == 0) trap(\"division by zero\");")
            return self.temp(t, f"(float)((double){a} {e[2]} (double){b})")
        if kind == "cast":
            a, source = self.expr(e[2]), e[2][1]
            if t == "f32":
                return self.temp(t, f"(float)(double){a}")
            if source == "f32":
                return self.temp(t, f"to_{t}({a})")
            return self.temp(t, f"narrow({a})" if t == "u32" else f"({C_TYPE[t]}){a}")
        raise ValueError(kind)

    # Variables live in the C block that matches their Vela block.
    def block(self, body, elements):
        for s in body:
            kind = s[0]
            if kind == "let":
                value = self.expr(s[2])
                self.line(f"{C_TYPE[s[2][1]]} {s[1]} = {value};")
            elif kind == "set":
                self.line(f"{s[1]} = {self.expr(s[2])};")
                if s[1] in self.elements:
                    place, element = self.elements[s[1]]
                    if element == "u8":
                        self.line(f"if ({s[1]} > 255) trap(\"byte exceeds 255\");")
                    self.line(f"{place} = {s[1]};")
            elif kind == "each":
                element, at = elements[s[2]], f"at_{s[1]}"
                self.line(f"for (uint64_t {at} = 0; {at} < {s[2]}_n; {at}++) {{")
                self.line(f"{C_TYPE[ELEMENT[element]]} {s[1]} = {s[2]}[{at}];")
                if s[3]:
                    self.elements[s[1]] = f"{s[2]}[{at}]", element
                self.block(s[4], elements)
                self.line("}")
            elif kind == "store":
                i = self.expr(s[2])
                self.line(f"check({i}, {s[1]}_n);")
                value = self.expr(s[3])
                if elements[s[1]] == "u8":
                    self.line(f"if ({value} > 255) trap(\"byte exceeds 255\");")
                self.line(f"{s[1]}[{i}] = {value};")
            elif kind == "if":
                self.line(f"if ({self.expr(s[1])}) {{")
                self.block(s[2], elements)
                self.line("} else {")
                self.block(s[3], elements)
                self.line("}")
            elif kind == "for":
                low, high = self.expr(s[2]), self.expr(s[3])
                self.line(f"for (uint64_t {s[1]} = {low}; {s[1]} < {high}; {s[1]}++) {{")
                self.block(s[4], elements)
                self.line("}")
            elif kind == "while":
                self.line("for (;;) {")
                self.line(f"if (!{self.expr(s[1])}) break;")
                self.block(s[2], elements)
                self.line("}")
            elif kind == "return":
                self.line(f"return {self.expr(s[1])};" if len(s) > 1 else "return;")
            elif kind == "do":
                given = [f"{a['name']}, {a['name']}_n" for a in s[2]] + [self.expr(e) for e in s[4]]
                self.line(f"{s[1]}({', '.join(given)});")
                caller, self.out = self.out, []
                taken = [f"{C_ELEMENT[a['element']]} *{a['name']}, uint64_t {a['name']}_n" for a in s[2]] + [f"{C_TYPE[n['type']]} {n['name']}" for n in s[3]]
                self.line(f"static void {s[1]}({', '.join(taken)}) {{")
                self.block(s[5], elements)
                self.line("}")
                self.functions += self.out
                self.out = caller
            elif kind == "report":
                self.line(f'printf("%" PRIu64 "\\n", (uint64_t){self.expr(s[1])});')
            elif kind == "fail":
                self.line(f'fflush(stdout); fputs("{s[1]}\\n", stderr); _Exit(1);')
            else:
                self.line(kind + ";")


def c(program):
    made = C()
    made.line(C_RUNTIME)
    for h in program["helpers"]:
        params = ", ".join(f"{C_TYPE[t]} {n}" for n, t in h["params"])
        made.line(f"static {C_TYPE[h['result']]} {h['name']}({params}) {{")
        made.block(h["body"], {})
        made.line("}")
    everything = [(n.replace(".", "_"), t) for n, t in SCALARS + FIELDS]
    scalars = ", ".join(f"{C_TYPE[t]} {n}" for n, t in everything)
    names = ", ".join(n for n, _ in everything)
    for k in program["kernels"]:
        arrays = ", ".join(f"{C_ELEMENT[a['element']]} *{a['name']}, uint64_t {a['name']}_n" for a in k["arrays"])
        start, made.functions = len(made.out), []
        made.line(f"static void {k['name']}({arrays}, {scalars}) {{")
        made.block(k["body"], {a["name"]: a["element"] for a in k["arrays"]})
        made.out[start:start] = made.functions
        made.line("}")
        made.line(f"static void run_{k['name']}({scalars}, uint64_t seed, uint64_t mode) {{")
        actual, sums = {}, []
        for i, a in enumerate(k["arrays"]):
            if a.get("alias"):
                actual[a["name"]] = actual[a["alias"]]
                continue
            length, pad = length_of(a, "strlen(word)"), 5 if a["view"] else 0
            made.line(f"uint64_t {a['name']}_n = {length}; {C_ELEMENT[a['element']]} *{a['name']} = fill_{a['element']}({a['name']}_n + {pad}, seed + {i}, mode);")
            actual[a["name"]] = f"{a['name']} + {2 if a['view'] else 0}, {a['name']}_n"
            sums.append(f"sum_{a['element']}({a['name']}, {a['name']}_n + {pad}); free({a['name']});")
        made.line(f"{k['name']}({', '.join(actual[a['name']] for a in k['arrays'])}, {names});")
        made.out += sums + ["}"]
    made.line("int main(int argc, char **argv) { uint64_t from = argc > 1 ? strlen(argv[1]) : 0;")
    for number, case in enumerate(program["cases"]):
        values = ", ".join(made.const(t, v) for (_, t), v in zip(everything, case))
        made.line(f"if (from <= {number}) {{")
        made.out += [f"run_{k['name']}({values}, {case[-2]}u, {case[-1]}u);" for k in program["kernels"]]
        made.line(f'puts("case {number}"); }}')
    made.line("}")
    return "\n".join(made.out) + "\n"


def generate(seed, scale=None):
    return Generator(seed, scale).program()
