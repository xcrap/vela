"""Compare expression types from the flat tree with the seed compiler.

Every case is a program for the seed and a tree for Vela. The generator knows
the structure of what it prints, so it writes the tree itself and no parser is
shared by the two sides.
"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import random
import re
import struct
import subprocess
import sys

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "src"
BASE = 173  # A file's offset in the import graph. Tree positions include it.

# The real bridge, tree and Val, with the few items it takes from lower.rs.
PROBE = r"""
#![allow(dead_code)]
#[path = "SRC/ast.rs"]
mod ast;
#[path = "SRC/ir.rs"]
mod ir;
#[path = "SRC/lower/expr_stage.rs"]
mod expr_stage;
use ast::*;
use expr_stage::Outcome;
use ir::{Val::{self, *}, R};
use std::{collections::HashMap, fmt, io::{self, Read}};

struct RecordInfo<'a> {
    fields: &'a [Param],
}
type Records<'a> = HashMap<&'a str, RecordInfo<'a>>;
// This fixture declares no records with built-in names.
fn is_builtin(_: &str) -> bool { false }

enum Binding {
    Scalar(Ty, R, bool),
    Buffer(Ty, Val, Val, bool),
    Dict(Val, bool),
    Socket(Val, bool),
    Reactor(Val, bool),
    WordMap(Val, bool),
    Vector(Ty, Val, bool),
    Rows(Ty, Val, bool),
    Element(Ty, Val, Val, bool),
    Loaned,
    Moved,
    Unknown,
}

const TYPES: [(&str, Ty); 6] = [("u64", Ty::U64), ("i64", Ty::I64), ("f64", Ty::F64),
    ("bool", Ty::Bool), ("string", Ty::Str), ("Blob", Ty::Blob)];

impl fmt::Display for Ty {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Ty::Result => f.write_str("Result"),
            Ty::Checked(value) => write!(f, "Result<{value}>"),
            Ty::Struct(name) | Ty::Enum(name) => f.write_str(name),
            _ => f.write_str(TYPES.iter().find(|(_, ty)| ty == self).unwrap().0),
        }
    }
}

fn ty(text: &str) -> Ty {
    if text == "Result" { return Ty::Result; }
    if let Some(value) = text.strip_prefix("Result<") {
        return Ty::result(0, ty(value.strip_suffix('>').unwrap())).unwrap();
    }
    let declared = if matches!(text, "Color" | "Shade") { Ty::Enum } else { Ty::Struct };
    TYPES.into_iter().find(|(name, _)| *name == text)
        .map_or_else(|| declared(text.into()), |(_, ty)| ty)
}

fn handler(text: &str) -> Ty {
    match text {
        "fn" => Ty::Callback(vec![(false, Ty::U64)], Box::new(Ty::U64)),
        "scoped" => Ty::Scoped(vec![(false, Ty::U64)], Box::new(Ty::U64)),
        "mapped" => Ty::Scoped(vec![(false, Ty::I64), (false, ty("Item"))], Box::new(ty("Result<Item>"))),
        "notify" => Ty::Callback(vec![], Box::new(Ty::Void)),
        "borrowed" => Ty::Callback(vec![(true, Ty::Bytes)], Box::new(Ty::U64)),
        _ => unreachable!(),
    }
}

fn binding(text: &str) -> Binding {
    let r = Reg(0);
    match text {
        "moved" => Binding::Moved,
        "loaned" => Binding::Loaned,
        "unknown" => Binding::Unknown,
        "element" => Binding::Element(Ty::Bytes, r, r, true),
        "buffer" => Binding::Buffer(Ty::Words, r, r, true),
        "dict" => Binding::Dict(r, false),
        "mutDict" => Binding::Dict(r, true),
        "sharedWords" => Binding::Buffer(Ty::Words, r, r, false),
        "floats" => Binding::Buffer(Ty::Floats, r, r, true),
        "wordMap" => Binding::WordMap(r, true),
        "vector" => Binding::Vector(Ty::Vector, r, false),
        "byteVector" => Binding::Vector(Ty::ByteVector, r, false),
        "stringVector" => Binding::Vector(Ty::StringVector, r, false),
        "mutVector" => Binding::Vector(Ty::Vector, r, true),
        "mutBytes" => Binding::Vector(Ty::ByteVector, r, true),
        "mutStrings" => Binding::Vector(Ty::StringVector, r, true),
        "vectors" => Binding::Rows(Ty::Vectors, r, true),
        "Socket" => Binding::Socket(r, true),
        "Reactor" => Binding::Reactor(r, true),
        "fn" | "scoped" | "mapped" | "notify" | "borrowed" => Binding::Scalar(handler(text), 0, false),
        _ => match text.strip_prefix('#') {
            Some(n) => Binding::Buffer(Ty::Bytes, r, Imm(n.parse().unwrap()), true),
            None => Binding::Scalar(ty(text), 0, false),
        },
    }
}

fn main() {
    let mut input = Vec::new();
    io::stdin().read_to_end(&mut input).unwrap();
    let mut rest = input.as_slice();
    let mut frame = || {
        if rest.is_empty() { return None; }
        let (size, tail) = rest.split_at(4);
        let (text, tail) = tail.split_at(u32::from_le_bytes(size.try_into().unwrap()) as usize);
        rest = tail;
        Some(std::str::from_utf8(text).unwrap())
    };
    let param = |name: &str, ty| Param { name: name.into(), ty, pos: 0, mutable: false };
    let item = [param("name", Ty::Str), param("n", Ty::U64)];
    let other = [param("n", Ty::U64)];
    let outer = [param("inner", ty("Other")), param("label", Ty::U64)];
    let details = [
        param("n", Ty::U64), param("delta", Ty::I64), param("cost", Ty::F64), param("ready", Ty::Bool),
        param("name", Ty::Str), param("data", Ty::Blob), param("next", Ty::U64), param("tint", Ty::Enum("Tint".into())),
    ];
    let records = Records::from([
        ("Item", RecordInfo { fields: &item }),
        ("Other", RecordInfo { fields: &other }),
        ("Details", RecordInfo { fields: &details }),
        ("Outer", RecordInfo { fields: &outer }),
    ]);
    let enums = ["Color".to_string(), "Shade".to_string(), "Tint".to_string()];
    let counts = enums.iter().zip([2, 1, 1]);
    let mut catalog = expr_stage::Catalog::new(&records, counts, 9);
    catalog.builtin("failure", &[Ty::Str], &Ty::Result);
    catalog.builtin("readBlob", &[Ty::Str], &ty("Result<Blob>"));
    catalog.builtin("slice", &[Ty::Str, Ty::U64, Ty::U64], &Ty::Result);
    catalog.builtin("arg", &[Ty::U64], &Ty::Str);
    catalog.builtin("home", &[], &Ty::Str);
    catalog.builtin("fail", &[Ty::Str], &Ty::Void);
    catalog.builtin("internKey", &[Ty::Dict, Ty::Str], &Ty::U64);
    catalog.builtin("jsonFields", &[Ty::Str, Ty::U64, Ty::Bool, Ty::Bool, Ty::Dict], &Ty::U64);
    catalog.builtin("jsonEvents", &[Ty::Str, Ty::Words], &Ty::U64);
    catalog.builtin("jsonRows", &[Ty::Str, Ty::Str, Ty::Dict, Ty::Words], &Ty::U64);
    catalog.builtin("jsonNumericRows", &[Ty::Str, Ty::Str, Ty::U64, Ty::Dict, Ty::Words], &Ty::U64);
    for (name, output) in [("text1", "Result"), ("word1", "Result<u64>"), ("item1", "Result<Item>")] {
        catalog.function(name, &[], &ty(output), false);
    }
    catalog.function("combine", &[param("a", Ty::I64), param("b", ty("Item")), param("c", Ty::Bool)], &Ty::I64, false);
    catalog.function("emitOne", &[param("n", Ty::U64)], &Ty::Void, false);
    catalog.function("echoItem", &[param("item", ty("Item"))], &ty("Result<Item>"), false);
    catalog.function("lib.take", &[param("x", Ty::I64)], &Ty::I64, false);
    catalog.function("lib.call", &[], &Ty::Str, false);
    // Shadowed by a local callback in the full scope.
    catalog.function("call", &[], &Ty::Str, false);
    catalog.function("borrowed", &[], &Ty::Str, false);
    let handlers = ["fn", "scoped", "mapped", "notify", "borrowed"].map(|kind| param(kind, handler(kind)));
    catalog.function("probe", &handlers, &Ty::Result, false);
    let catalog = std::rc::Rc::new(catalog);
    while let Some(head) = frame() {
        let rows: Vec<Vec<&str>> = head.lines().map(|row| row.split(' ').collect()).collect();
        let [setup, words, scope] = rows.as_slice() else { panic!("bad case") };
        let mut tree = Tree::new(frame().unwrap().into());
        tree.text = frame().unwrap().into();
        tree.words = words.iter().map(|word| word.parse().unwrap()).collect();
        let mut names = expr_stage::Names::default();
        names.catalog = catalog.clone();
        if let Some(prefix) = setup.get(3) { names.handler_prefix(prefix); }
        for pair in scope {
            let (name, bound) = pair.split_once(':').unwrap();
            names.bind(name, &binding(bound), 1);
        }
        // Leaving a block must uncover the bindings it hid, and a loan ends.
        let count = names.len();
        for pair in scope { names.bind(pair.split_once(':').unwrap().0, &Binding::Loaned, 2); }
        names.truncate(count);
        if let Some((name, bound)) = scope.last().and_then(|pair| pair.split_once(':')) {
            names.rebind(name, &Binding::Loaned);
            names.rebind(name, &binding(bound));
        }
        let want = (setup[1] != "-").then(|| ty(setup[1]));
        let root = tree.expr(setup[2].parse().unwrap());
        match expr_stage::check(root, want.as_ref(), setup[0] == "1", &names) {
            Outcome::Open(id) => println!("open {id}"),
            Outcome::Constant(ty, bits) => println!("ok {ty} {bits}"),
            Outcome::Type(ty) => println!("ok {ty} -"),
            Outcome::Failed(e) => println!("err {} {} {}", e.pos, e.code, e.message),
        }
    }
}
"""

HEAD = """struct Item { name: string, n: u64 }
struct Other { n: u64 }
struct Outer { inner: Other, label: u64 }
enum Color { Red, Green }
enum Shade { Dark }
enum Tint { Blue }
struct Details { n: u64, delta: i64, cost: f64, ready: bool, name: string, data: Blob, next: u64, tint: Tint }
fn call() -> string { return "global" }
fn borrowed() -> string { return "global" }
fn text1() -> Result { return success("a") }
fn word1() -> Result<u64> { return success(0) }
fn item1() -> Result<Item> { return success(Item("a", 1)) }
fn combine(a: i64, b: Item, c: bool) -> i64 { return a }
fn emitOne(n: u64) { print(n) }
fn echoItem(item: Item) -> Result<Item> { return success(item) }
"""
PARAMS = """u: u64, i: i64, x: f64, b: bool, s: string, raw: Blob, item: Item, other: Other, color: Color, shade: Shade,
    resColor: Result<Color>,
    res: Result, resU: Result<u64>, resI: Result<i64>, resF: Result<f64>, resB: Result<bool>,
    resRaw: Result<Blob>, resItem: Result<Item>, resOther: Result<Other>, call: fn(u64) -> u64, lentCall: scoped fn(u64) -> u64,
    view: u8[], words: u64[], list: vector, small: byteVector, strings: stringVector,
    rows: vectors, byteRows: byteVectors, counts: dict, ids: wordMap, sock: Socket, loop1: Reactor, details: Details, outer: Outer"""
LOCALS = """    three = [1, 2, 3]
    none = []
    empty = bytes(0)
    kept = move empty
    page = bytes(16)
    heap1 = heap(4)
    lent = heap(4)
    gone = heap(4)
    owner = move gone
    zero = 0
    k = 1
    for mut e in lent { for c in three { for n in 0..2 {
"""
SCALARS = {"u": "u64", "i": "i64", "x": "f64", "b": "bool", "s": "string", "item": "Item",
           "res": "Result", "resU": "Result<u64>", "resItem": "Result<Item>"}
FULL = [*SCALARS.items(), ("color", "Color"), ("shade", "Shade"), ("resColor", "Result<Color>"),
        ("raw", "Blob"), ("other", "Other"), ("resI", "Result<i64>"),
        ("resF", "Result<f64>"), ("resB", "Result<bool>"), ("resRaw", "Result<Blob>"),
        ("resOther", "Result<Other>"), ("call", "fn"), ("lentCall", "scoped"), ("view", "buffer"), ("words", "buffer"),
        ("list", "vector"), ("small", "byteVector"), ("strings", "stringVector"), ("rows", "vectors"),
        ("byteRows", "vectors"), ("counts", "dict"), ("ids", "wordMap"), ("sock", "Socket"),
        ("loop1", "Reactor"), ("three", "#3"), ("none", "#0"), ("empty", "#0"), ("kept", "#0"),
        ("empty", "moved"), ("page", "#16"), ("heap1", "buffer"), ("lent", "buffer"),
        ("gone", "buffer"), ("owner", "buffer"), ("gone", "moved"), ("zero", "u64"), ("k", "u64"),
        ("lent", "loaned"), ("e", "element"), ("c", "u64"), ("n", "u64"),
        ("details", "Details"), ("hidden", "unknown")]
TYPES = ("u64", "i64", "f64", "bool", "string", "Blob", "Item", "Other", "Color", "Shade", "Result",
         "Result<u64>", "Result<Color>", "Result<i64>", "Result<f64>", "Result<bool>", "Result<Blob>", "Result<Item>",
         "Result<Other>", "Details", "Tint", "Outer")
# A parameter of each type ends a function whose other returns are nested.
RETURNS = {bound: label for label, bound in reversed(FULL) if bound in TYPES}
# A local initialized with a constant is still a variable, so 1 / u is legal.
ENTRY = """fn main() {
    u = 0
    i = i64(0)
    x = 0.0
    b = true
    s = "São ⚓"
    item = Item("a", 1)
    res = text1()
    resU = word1()
    resItem = item1()
"""
OPS = {"||": 1, "&&": 2, "==": 3, "!=": 3, "<": 4, ">": 4, "<=": 4, ">=": 4, "|": 5, "^": 6,
       "&": 7, "<<": 8, ">>": 8, "+": 9, "-": 9, "*": 10, "/": 10, "%": 10}
ORDER = ("==", "!=", "<", "<=", ">", ">=")
NUMERIC = ("u64", "i64", "f64", "floatBits", "fromBits", "sqrt", "popcount")
NUM, FLOAT, BOOL, STR, VAR, ARRAY, CLOSURE, INDEX, LEN, FIELD, CALL, UNARY, BINARY, CASE = (
    1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 15)


SQLITE = ("sqlite.exec", "sqlite.query", "sqlite.batch", "sqlite.scan")
OUTPUTS = ("internKey", "jsonEvents", "jsonFields", "jsonRows", "jsonNumericRows")
MAP_READS = ("hasKey", "keyAt", "valueAt")
DIRECT = {"combine", "text1", "item1", "word1", "emitOne", "echoItem", "Item", "Other", "Details",
          "call", "lentCall", "mapped", "notify",
          "Outer", "Color", "Shade", "Tint", "success", "failure", "text", "contains",
          "readBlob", "slice", "arg", "home", "fail", "files", *SQLITE, *MAP_READS, *OUTPUTS, "pop", "joinText"}


class Node:
    def __init__(self, kind, text="", value=0, children=()):
        self.kind, self.text, self.value, self.children = kind, text, value, children

    def every(self):
        yield self
        for child in self.children:
            yield from child.every()

    def unread(self):
        """The first node in evaluation order that Vela leaves to the host."""
        # An earlier error can hide the type of a name.
        if self.kind == CALL and self.text not in NUMERIC and self.text not in DIRECT:
            return self
        if self.text.split(".")[0] == "hidden":
            return self
        if self.kind == FIELD and self.text.startswith("missing."):
            return self
        return next(filter(None, (child.unread() for child in self.children)), None)

    def height(self):
        return 1 + max((child.height() for child in self.children), default=0)


def num(text, value=None):
    return Node(NUM, text, int(text, 0) if value is None else value)


def real(text):
    return Node(FLOAT, text, struct.unpack("<Q", struct.pack("<d", float(text)))[0])


def name(text):
    return Node(LEN if text.endswith(".len") else VAR, text)


def call(label, *args, mutable=False):
    # One-based argument positions marked mut.
    positions = mutable if isinstance(mutable, tuple) else (int(mutable),) if mutable else ()
    return Node(CALL, label, positions, args)


def index(label, key):
    return Node(INDEX, label, children=(key,))


def field(label, member):
    return Node(FIELD, label + "." + member)


def unary(op, x):
    return Node(UNARY, op, children=(x,))


def binary(op, x, y):
    return Node(BINARY, op, children=(x, y))


NUMBERS = [num(t) for t in ("0", "1", "2", "7", "63", "64", "0xff", "9223372036854775807",
                            "9223372036854775808", "9223372036854775809", "18446744073709551615")]
NUMBERS.append(num("'a'", 97))
REALS = [real(t) for t in ("0.0", "1.5", "2.0", "0.1", "1.0e300", "5.0e-324")]
BOOLS = [Node(BOOL, "true", 1), Node(BOOL, "false", 0)]
TEXTS = [Node(STR, t) for t in ('"a"', '""', '"São ⚓"')]
# Mix reads with calls, enum literals and invalid array contexts.
READS = [call("word1"), call("u64", num("1")), call("text", num("7")),
         field("item", "n"), field("res", "ok"), Node(CASE, "Color.Red"), index("s", num("0")),
         binary("+", num("1"), Node(ARRAY, "[1]"))]


class Writer:
    """Print an expression into a program and record each node's position."""

    def __init__(self, before, rng=None):
        self.text, self.size, self.rng = [before], len(before.encode()), rng
        self.side = ""

    def reference(self, start, word):
        if "." not in word:
            return start | len(word) << 32
        offset = len(self.side)
        self.side += word
        return offset | len(word) << 32 | 1 << 63

    def put(self, text):
        self.text.append(text)
        self.size += len(text.encode())

    def maybe(self, chance):
        return self.rng is not None and self.rng.random() < chance

    def child(self, node, group):
        # Redundant parentheses leave no node. Inside them a line may end.
        extra = self.maybe(0.1)
        if group or extra:
            self.put("(")
            if self.maybe(0.1):
                self.put("\n // ⚓\n ")
        self.node(node)
        if group or extra:
            self.put(")")

    def node(self, node):
        if node.kind == BINARY:
            left, right = node.children
            level = OPS[node.text]
            self.child(left, left.kind == BINARY and OPS[left.text] < level)
            self.put(" ")
            node.pos = self.size
            self.put(node.text + " ")
            self.child(right, right.kind == BINARY and OPS[right.text] <= level)
        elif node.kind == CALL:
            node.pos = self.size
            self.put(node.text + "(")
            for i, arg in enumerate(node.children):
                if i:
                    self.put(", ")
                if i + 1 in node.value:
                    self.put("mut ")
                self.node(arg)
            self.put(")")
        elif node.kind == INDEX:
            node.pos = self.size
            self.put(node.text + "[")
            self.node(node.children[0])
            self.put("]")
        elif node.kind == UNARY and node.text == "?":
            self.child(node.children[0], node.children[0].kind in (UNARY, BINARY))
            node.pos = self.size
            self.put("?")
        else:
            node.pos = self.size
            self.put(node.text)
            if node.kind == UNARY:
                self.child(node.children[0], node.children[0].kind == BINARY)

    def words(self, root):
        """Number the nodes in postorder, or shuffled, as links are explicit."""
        nodes = list(root.every())
        if self.maybe(0.5):
            self.rng.shuffle(nodes)
        ids = {id(node): i for i, node in enumerate(nodes, 1)}
        self.open = ids.get(id(root.unread()))
        marked, links = set(), {}
        for node in nodes:
            if node.kind == CALL:
                for pos in node.value:
                    marked.add(node.children[pos - 1])
                for a, b in zip(node.children, node.children[1:]):
                    links[a] = ids[id(b)]
        out = [0] * 5
        for node in nodes:
            op = int.from_bytes(node.text.encode(), "little") if node.kind in (UNARY, BINARY) else 0
            a, b = node.value, 0
            if node.kind in (VAR, LEN):
                a = node.pos | len(node.text.removesuffix(".len")) << 32
            elif node.kind == CASE:
                enum, _ = node.text.rsplit(".", 1)
                a, b = self.reference(node.pos, enum), node.value
            elif node.kind == FIELD:
                base, member = node.text.rsplit(".", 1)
                a = self.reference(node.pos, base)
                b = (node.pos + len(base) + 1) | len(member) << 32
            elif node.kind == CALL:
                a = self.reference(node.pos, node.text)
                b = ids[id(node.children[0])] if node.children else 0
            elif node.kind == INDEX:
                a = node.pos | len(node.text) << 32
                b = ids[id(node.children[0])]
            elif node.children:
                a = ids[id(node.children[0])] if node.kind == BINARY else 0
                b = ids[id(node.children[-1])]
            # The root can be an argument. Its marker and sibling mean nothing here.
            mark, after = (1 << 24, 1) if node is root and self.maybe(0.3) else (0, 0)
            if node in marked:
                mark = 1 << 24
            count = len(node.children) if node.kind == CALL else 0
            out += [node.kind | op << 8 | mark | count << 32, node.pos + BASE, a, b, links.get(node, after)]
        return ids[id(root)], out


class Case:
    """One expression in one of the contexts that can hold it."""

    def __init__(self, root, context="Result", want=None, rng=None, prefix=""):
        self.prefix = prefix
        # Leaves are shared constants. Positions belong to this printing only.
        self.root = root = clone(root)
        self.context, self.want, self.scope = context, want, [*FULL, ("outer", "Outer")]
        self.propagates = context == "main" or (want or context).startswith("Result")
        if context == "main":
            self.head, self.tail = HEAD + ENTRY, "}\n"
            self.scope = list(SCALARS.items())
        else:
            params = PARAMS
            if any(node.text in ("mapped", "notify", "borrowed") for node in root.every()):
                params += ", mapped: scoped fn(i64, Item) -> Result<Item>, notify: fn(), borrowed: fn(mut u8[]) -> u64"
                self.scope += [(kind, kind) for kind in ("mapped", "notify", "borrowed")]
            self.head = f"{HEAD}fn probe({params}) -> {want or context} {{\n{LOCALS}"
            self.tail = f"    }}}}}}\n    return {RETURNS[want or context]}\n}}\n"
        if any(node.kind == CALL and node.text in ("pop", "joinText") for node in root.every()):
            self.head += "    v = vector()\n    bv = byteVector()\n    sv = stringVector()\n"
            self.scope += [("v", "mutVector"), ("bv", "mutBytes"), ("sv", "mutStrings")]
        if any(node.kind == CALL and node.text in OUTPUTS for node in root.every()):
            self.head += "    outMap = dict()\n    offsets = array(10)\n    costs = floats(3)\n"
            self.scope += [("outMap", "mutDict"), ("offsets", "buffer"), ("costs", "floats"),
                           ("words", "sharedWords")]
        if any(node.kind == CALL and node.text in SQLITE for node in root.every()):
            self.head = "import sqlite\n" + self.head
        writer = Writer(self.head + ("    return " if want else "    y = "), rng)
        begin = len(writer.text)
        writer.node(root)
        self.id, self.words = writer.words(root)
        self.open, self.side = writer.open, writer.side
        self.expr = "".join(writer.text[begin:])
        writer.put("\n" + self.tail)
        self.program = "".join(writer.text)

    def frames(self):
        head = "\n".join((f"{self.propagates:d} {self.want or '-'} {self.id} {self.prefix}".rstrip(),
                          " ".join(map(str, self.words)),
                          " ".join(f"{name}:{bound}" for name, bound in self.scope)))
        for text in (head, self.program, self.side):
            data = text.encode()
            yield len(data).to_bytes(4, "little") + data

    def place(self, pos):
        before = self.program.encode()[:pos].decode()
        return before.count("\n") + 1, len(before) - before.rfind("\n")

    def found(self, row):
        """Where and why the probe rejects this expression."""
        _, pos, code, message = row.split(" ", 3)
        return *self.place(int(pos) - BASE), code, message

    def group(self, row):
        """Programs whose diagnostic the seed must repeat once it was seen for one.

        An error in the left operand, or in the operator itself, is final before
        the right operand is read.
        """
        if self.root.kind == BINARY and int(row.split(" ")[1]) - BASE <= self.root.pos:
            return self.program.encode()[:self.root.pos + 2], row
        return self.program


def clone(node):
    return Node(node.kind, node.text, node.value, tuple(map(clone, node.children)))


class Generator:
    """Mostly well-typed trees. A share of wrong operands reaches every rule."""

    def __init__(self, rng, scope, noise, foreign):
        self.rng, self.noise, self.foreign = rng, noise, foreign
        self.names = {}
        for label, bound in dict(scope).items():
            self.names.setdefault(bound, []).append(name(label))
            if bound not in ("moved", "loaned", "fn", "scoped", "Socket", "Reactor", "u64", "Item"):
                self.names.setdefault("length", []).append(name(label + ".len"))
        self.any = [name(label) for label, _ in scope] + [name("missing"), name("missing.len")]
        self.any += [name(label + ".len") for label, _ in scope]

    def leaf(self, ty, right):
        pick = self.rng.choice
        names = list(self.names.get(ty, ()))
        constants = {"u64": NUMBERS, "f64": REALS, "bool": BOOLS, "string": TEXTS}.get(ty, [])
        if ty == "u64" and self.rng.random() < 0.3:
            names = self.names.get("length", names)
        if ty == "i64":
            # A plain literal is an i64 only where one is expected.
            constants = NUMBERS if right else [unary("-", n) for n in NUMBERS]
        return pick(constants if constants and (not names or self.rng.random() < 0.6) else names)

    def tree(self, ty, depth, right=False):
        rng = self.rng
        roll = rng.random()
        if roll < self.noise:
            return rng.choice(self.any + NUMBERS + REALS + BOOLS + TEXTS)
        if roll < self.noise + self.foreign:
            return rng.choice(READS)
        if depth == 0 or rng.random() < 0.15 or ty.startswith("Result"):
            return self.leaf(ty, right)
        down = depth - 1
        result = "Result" if ty == "string" else f"Result<{ty}>"
        if result in self.names and rng.random() < 0.15:
            return unary("?", self.tree(result, down))
        if ty == "bool":
            form = rng.randrange(5)
            if form == 0:
                return unary("!", self.tree(ty, down))
            if form < 3:
                return binary(rng.choice(("&&", "||")), self.tree(ty, down), self.tree(ty, down))
            side = rng.choice(("u64", "i64", "f64", "string", "bool", "Blob", "Color"))
            if side not in self.names:
                side = "u64"
            op = rng.choice(ORDER[:2] if side in ("bool", "Blob", "Color") else ORDER)
            return binary(op, self.tree(side, down), self.tree(side, down, True))
        if ty in ("u64", "i64", "f64"):
            if rng.random() < 0.2:
                op = {"u64": "~", "i64": rng.choice("~-"), "f64": "-"}[ty]
                return unary(op, self.tree(ty, down))
            op = rng.choice("+-*/" if ty == "f64" else ("+", "-", "*", "/", "%", "<<", ">>", "&", "|", "^"))
            side = "u64" if op in ("<<", ">>") else ty
            return binary(op, self.tree(ty, down), self.tree(side, down, True))
        if ty == "string":
            return binary("+", self.tree(ty, down), self.tree(ty, down))
        return self.leaf(ty, right)


def matrix():
    """Every operator on every pair of operand types, then the name rules."""
    values = [name(label) for label, _ in FULL[:19]] + [
        num("0"), num("5"), num("9223372036854775808"), real("0.0"), real("1.5"), BOOLS[0], TEXTS[0],
        unary("-", num("0")), unary("-", real("0.0")), name("none.len"), name("page.len"), name("view.len")]
    broken = [name(label) for label in ("gone", "lent", "call", "view", "sock", "hidden", "missing")]
    # One operator per rule meets every operand, the rest one operand per type.
    few = [name(label) for label in ("u", "i", "x", "b", "s", "item", "color", "res", "none.len", "missing")]
    few += [num("0"), num("5"), num("9223372036854775808"), real("0.0"), unary("-", num("0"))]
    for op in OPS:
        for left in values + broken:
            for right in values + broken if op in ("&&", "==", "<<", "+", "/") else few:
                yield Case(binary(op, left, right))
        for left in READS:
            yield Case(binary(op, left, name("missing")))
    # Only an overflow makes a constant that is not a number. It is unequal to
    # everything and neither below nor above it.
    huge = binary("*", real("1.0e300"), real("1.0e300"))
    nan = binary("-", huge, huge)
    for op in ORDER:
        for left, right in ((nan, real("1.5")), (real("1.5"), nan), (nan, nan), (huge, huge)):
            yield Case(binary(op, left, right))
    for op in ("-", "!", "~", "?"):
        for value in values + broken + NUMBERS + REALS:
            for context in ("Result", "u64", "main", "Result<Item>"):
                if context != "main" or value.kind != VAR or value.text in SCALARS:
                    yield Case(unary(op, value), context)
    for label in [*dict(FULL), "missing"]:
        for suffix in ("", ".len"):
            yield Case(name(label + suffix))
            yield Case(binary("/", num("1"), name(label + suffix)))
    for want in ("u64", "i64", "f64", "bool", "string", "Blob", "Item", "Other", "Color", "Result",
                 "Result<Color>", "Result<u64>", "Result<Item>", "Result<Other>"):
        for value in values + broken + NUMBERS:
            yield Case(value, want=want)
    # Both parsers stop at a height of 64.
    for op, leaf in (("+", num("1")), ("-", name("u")), ("*", real("1.5")), ("&&", name("b"))):
        for last in (leaf, name("missing")):
            tree = last
            for _ in range(62):
                tree = binary(op, tree, leaf)
            yield Case(tree)
    for op, leaf in (("!", name("b")), ("-", num("1")), ("~", name("s"))):
        tree = leaf
        for _ in range(60):
            tree = unary(op, tree)
        yield Case(tree)


def accesses():
    """Exercise reads in evaluation order, including their surrounding expressions."""
    for label in [*dict(FULL), "missing"]:
        for key in (num("0"), name("s"), name("missing"), call("word1")):
            yield Case(index(label, key))
        for member in ("value", "name", "ok", "error", "other"):
            yield Case(field(label, member))
    # The eighth field introduces an enum not previously seen in this scope.
    for member in ("n", "delta", "cost", "ready", "name", "data", "next", "tint", "time"):
        yield Case(field("details", member))
    yield Case(binary("==", field("details", "tint"), name("color")))
    for path in ("outer.inner", "outer.missing", "outer.label"):
        yield Case(field(path, "n"))
    yield Case(field("outer.inner", "missing"))
    yield Case(binary("+", field("outer.inner", "n"), field("outer.inner", "n")))
    for label in ("three", "kept", "page", "none", "view", "heap1", "raw", "words"):
        for key in (num("2"), num("3"), num("18446744073709551615"), name("three.len"),
                    binary("-", name("page.len"), num("1")), binary("+", num("18446744073709551615"), num("1")),
                    binary("/", num("1"), name("none.len")), field("item", "n")):
            yield Case(index(label, key))
    for expr in (field("item", "n"), field("other", "n"), field("resColor", "value"),
                 index("strings", index("counts", field("item", "name"))),
                 index("three", index("words", field("resU", "value"))),
                 index("counts", binary("+", field("res", "error"), index("strings", num("1")))),
                 binary("==", field("resItem", "value"), field("resOther", "value")),
                 binary("+", index("three", num("3")), name("missing")),
                 binary("+", index("three", call("word1")), name("missing")),
                 binary("+", index("strings", name("lent")), field("other", "missing")),
                 binary("&&", field("resU", "ok"), field("resItem", "ok")),
                 binary("+", Node(ARRAY, "[1]"), name("missing")),
                 index("strings", Node(CLOSURE, "fn[](){}"))):
        yield Case(expr)
        yield Case(expr, want="string")
    nested = name("k")
    for _ in range(60):
        nested = index("three", nested)
    yield Case(nested)


def constructors():
    item = call("Item", name("s"), num("1"))
    yield Case(item)
    yield Case(call("Outer", call("Other", name("u")), num("2")))
    yield Case(call("Outer", item, name("missing")))
    yield Case(call("Item", name("missing")))
    yield Case(call("Item", name("missing"), num("2"), mutable=True))
    yield Case(call("Item", name("s"), name("i")))
    fields = [num("0"), num("1"), name("x"), name("b"), name("s"), name("raw"), num("2")]
    yield Case(call("Details", *fields, Node(CASE, "Tint.Blue")))
    yield Case(call("Details", *fields, name("color")))
    fields[1] = num("9223372036854775808")
    yield Case(call("Details", *fields, name("missing")))
    yield Case(call("Color", name("u")))
    yield Case(call("Color", num("1")))
    yield Case(call("Color", num("2")))
    yield Case(call("Color", name("missing"), mutable=True))
    yield Case(call("Color", name("i")))
    yield Case(binary("/", num("1"), call("u64", Node(CASE, "Color.Red"))))
    yield Case(call("u64", Node(CASE, "Color.Green", 1)))
    yield Case(binary("==", call("Color", num("1")), name("shade")))
    yield Case(binary("==", call("Color", num("1")), Node(CASE, "Color.Green", 1)))
    yield Case(call("success", name("s")))
    yield Case(call("success", num("1")), want="Result<i64>")
    yield Case(call("success", num("9223372036854775808")), want="Result<i64>")
    yield Case(call("success", num("1")), want="Result")
    yield Case(call("success", item), want="Result<Item>")
    yield Case(call("success", item), want="Result<Other>")
    yield Case(call("success", name("raw")), want="Result<Blob>")
    yield Case(call("success", call("Color", num("1"))), want="Result<Color>")
    yield Case(call("success", call("success", name("u"))))
    yield Case(call("success", name("missing"), mutable=True))
    yield Case(call("failure", name("s")), want="Result<Item>")
    yield Case(call("failure", name("s")), want="Result")
    yield Case(call("failure", name("u")), want="Result<u64>")
    yield Case(call("failure", name("missing"), mutable=True))
    yield Case(call("failure"))
    yield Case(call("readBlob", call("home")), want="Result<Blob>")
    yield Case(unary("?", call("slice", call("arg", num("0")), num("0"), num("1"))))
    yield Case(call("slice", name("s"), num("0"), name("i")))
    yield Case(call("fail", name("s")))
    yield Case(call("text", name("b")))
    yield Case(call("text"))
    yield Case(call("contains", name("s"), call("text", name("i"))))
    yield Case(call("contains", name("s"), name("b")))
    yield Case(call("contains", name("missing"), name("missing"), mutable=True))


def vector_reads():
    """Shape and marker order differ for pop and joinText."""
    for label in ("pop", "joinText"):
        yield Case(call(label))
        yield Case(call(label, num("0"), name("missing")))
    for base in ("missing", "gone", "lent", "s", "words", "counts", "ids", "list",
                 "small", "strings", "v", "bv", "sv"):
        yield Case(call("pop", name(base)))
        yield Case(call("pop", name(base), mutable=True))
        yield Case(call("pop", name(base), name("missing"), mutable=True))
        yield Case(call("joinText", name(base), name("missing")))
        yield Case(call("joinText", name(base), name("s")))
    for marker in (1, 2):
        yield Case(call("joinText", name("missing"), name("missing"), mutable=marker))
    yield Case(call("joinText", name("strings")))
    yield Case(call("joinText", name("strings"), name("u")))
    yield Case(call("joinText", name("sv"), call("pop", name("sv"), mutable=True)))
    yield Case(call("joinText", name("strings"), unary("?", call("text1"))), want="string")
    yield Case(call("joinText", name("strings"), call("call", name("u"))))
    yield Case(binary("+", call("pop", name("bv"), mutable=True), name("u")))
    yield Case(binary("+", call("pop", name("v"), mutable=True), name("s")))
    yield Case(binary("+", call("pop", name("sv"), mutable=True), name("s")))


def dictionary_reads():
    """Shape, binding, then key. A wordMap is not an ordinary numeric buffer."""
    for label in MAP_READS:
        yield Case(call(label))
        yield Case(call(label, name("missing")))
        yield Case(call(label, name("missing"), name("u"), name("s")))
        yield Case(call(label, num("0"), name("missing")))
        for marker in (1, 2):
            yield Case(call(label, name("missing"), name("missing"), mutable=marker))
        for base in ("missing", "gone", "lent", "s", "view", "words", "list", "strings", "sock"):
            yield Case(call(label, name(base), name("missing")))
        for base in ("counts", "ids"):
            for key in (name("s"), name("u"), name("i"), name("missing"), call("call", name("u"))):
                yield Case(call(label, name(base), key))
    key = call("keyAt", name("counts"), num("0"))
    value = call("valueAt", name("counts"), unary("?", call("word1")))
    yield Case(call("hasKey", name("counts"), key), want="bool")
    yield Case(call("hasKey", name("ids"), value))
    yield Case(binary("+", key, name("s")))
    yield Case(binary("+", value, name("u")))
    yield Case(call("hasKey", name("counts"), name("s")), want="u64")


def native_outputs():
    """Mut markers, names, storage and write access follow evaluation order."""
    for target in ("outMap", "counts", "ids", "missing", "gone", "lent", "u", "offsets"):
        yield Case(call("internKey", name(target), name("s"), mutable=1))
        yield Case(call("internKey", name(target), name("missing")))
        yield Case(call("jsonFields", name("s"), name("u"), name("b"), name("b"), name(target), mutable=5))
    for target in ("offsets", "words", "costs", "three", "outMap", "missing", "gone", "lent", "u"):
        yield Case(call("jsonEvents", name("s"), name(target), mutable=2))
        yield Case(call("jsonRows", name("s"), name("s"), name("outMap"), name(target), mutable=(3, 4)))
    for marker in (0, 4, 5, (4, 5)):
        yield Case(call("jsonNumericRows", name("s"), name("s"), name("u"), name("outMap"), name("offsets"),
                        mutable=marker))
    yield Case(call("internKey", num("0"), name("missing"), mutable=1))
    yield Case(call("internKey", name("outMap"), name("missing"), mutable=(1, 2)))
    yield Case(call("internKey", name("outMap"), name("s"), mutable=1), want="bool")
    yield Case(call("jsonEvents", name("s"), num("1"), mutable=2))
    yield Case(call("jsonEvents", name("missing"), name("offsets")))
    yield Case(call("jsonFields", name("missing")))
    yield Case(call("jsonRows", name("s"), name("s"), name("counts"), name("missing"), mutable=3))


def text_calls():
    """Arity precedes every argument. Each marker precedes only its own value."""
    for label in ("files", *SQLITE):
        low, high = (1, 2) if label == "files" else (2, 6)
        for count in range(high + 2):
            args = [name("s")] * count
            yield Case(call(label, *args))
            if count > 0:
                yield Case(call(label, *args[:-1], name("missing"), mutable=count))
            if low <= count <= high:
                yield Case(call(label, *args[:-1], name("u")))
                yield Case(unary("?", call(label, *args)))
                yield Case(call(label, *args), want="Result<u64>")
        yield Case(call(label, name("u"), name("missing"), mutable=2))
        yield Case(call(label, name("missing"), *([name("s")] * high)))
        yield Case(call(label, name("s"), call("call", name("u"))))
    yield Case(call("sqlite.scan", unary("?", call("files", call("home"))), TEXTS[2]), want="Result")
    yield Case(unary("?", call("files", name("s"), name("s"))), context="u64")
    yield Case(call("sqlite.other", name("missing")))


def handler_calls():
    """Local signatures hide global functions and preserve argument order."""
    yield Case(call("call"), context="main")
    yield Case(call("call", name("u")), context="main")
    for label in ("call", "lentCall"):
        yield Case(call(label, num("3")))
        yield Case(call(label))
        yield Case(call(label, name("missing"), name("u")))
        yield Case(call(label, name("missing"), mutable=True))
        yield Case(call(label, name("i")))
        yield Case(call(label, name("gone")))
        yield Case(call(label, name("hidden")))
        yield Case(call(label, binary("/", name("u"), num("0"))))
        yield Case(binary("+", call(label, name("u")), name("missing")))
    yield Case(call("lentCall", call("call", name("u"))), want="u64")
    yield Case(call("notify"))
    yield Case(call("notify", name("missing")))
    yield Case(call("mapped", num("2"), name("item")), want="Result<Item>")
    yield Case(unary("?", call("mapped", name("i"), name("item"))))
    yield Case(call("mapped", name("i"), name("other")))
    yield Case(call("mapped", name("i"), name("missing"), mutable=2))
    yield Case(call("mapped", name("u"), name("missing"), mutable=2))
    # Collection loans are still checked by the host, before reading any argument.
    yield Case(call("borrowed", name("missing")))


def ordinary_calls():
    """Probe the real Vela walk, not just the host's fallback diagnostics."""
    first = call("combine", num("7"), name("item"), name("b"))
    yield Case(first)
    yield Case(binary("+", first, num("3")))
    yield Case(call("combine", first, unary("?", call("item1")), name("b")))
    yield Case(call("combine", name("missing")))
    yield Case(call("combine", name("missing"), name("item"), name("b"), mutable=True))
    yield Case(call("combine", num("1"), name("other"), name("missing")))
    yield Case(call("combine", num("9223372036854775808"), name("missing"), name("b")))
    yield Case(call("combine", name("i"), name("item"), name("u")))
    yield Case(call("echoItem", name("item")), want="Result<Item>")
    yield Case(call("echoItem", name("item")), want="Result<Other>")
    yield Case(unary("?", call("echoItem", name("item"))))
    yield Case(call("emitOne", num("1")))
    yield Case(call("emitOne", name("b")))
    yield Case(call("call", name("u")))
    yield Case(call("combine", call("text", name("u")), name("item"), name("b")))


def conversions():
    """Check arity and markers before walking arguments, then exact type and bits."""
    values = [name(label) for label, _ in FULL[:19]] + NUMBERS + REALS + [
        name("missing"), name("gone"), name("lent"), name("view"), name("hidden"), call("word1"),
        field("details", "tint"), field("resColor", "value"), index("strings", num("0")),
        unary("-", num("9223372036854775808")), unary("-", real("0.0")),
        call("fromBits", num("0x7ff8000000000001")), call("fromBits", num("0xfff0000000000000"))]
    for label in NUMERIC:
        yield Case(call(label))
        yield Case(call(label, name("missing"), name("gone")))
        yield Case(call(label, name("missing"), mutable=True))
        for value in values:
            yield Case(call(label, value))
    for value in (num("18446744073709551615"), num("0x7ff8000000000042"), num("0x8000000000000000")):
        yield Case(call("floatBits", call("fromBits", value)))
        yield Case(call("u64", call("f64", call("i64", value))))
    yield Case(binary("/", num("1"), call("u64", real("0.1"))))
    yield Case(index("three", call("u64", unary("-", num("1")))))
    yield Case(binary("/", num("1"), call("popcount", num("0"))))
    yield Case(binary("/", real("1.5"), call("sqrt", real("0.0"))))


def mixtures(count):
    rng = random.Random(8080)
    types = ("u64", "i64", "f64", "bool", "string", "bool", "u64", "i64", "Blob", "Item")
    for _ in range(count):
        context = rng.choice(("Result", "Result", "main", "Result<Item>", "u64"))
        scope = list(SCALARS.items()) if context == "main" else FULL
        noise, foreign = rng.choice(((0, 0), (0.01, 0), (0.04, 0), (0.15, 0), (0.02, 0.06)))
        ty = rng.choice(types)
        want = rng.choice((ty, ty, "Result")) if context != "main" and rng.random() < 0.3 else None
        if ty == "Blob" and context == "main":
            ty = "string"
        tree = Generator(rng, scope, noise, foreign).tree(ty, rng.randrange(1, 6), want == "i64")
        yield Case(tree, context, want, rng)


def probe(folder, objects):
    source, target = folder / "exprtypes_probe.rs", folder / "exprtypes-probe"
    source.write_text(PROBE.replace("SRC", str(SRC)))
    links = [arg for obj in objects for arg in ("-C", f"link-arg={obj}")]
    subprocess.run(["rustc", "--edition=2021", "--cfg", "vela_bootstrap", source, "-o", target, *links],
                   check=True)

    def run(cases):
        data = b"".join(frame for case in cases for frame in case.frames())
        rows = subprocess.check_output([target], input=data).decode().splitlines()
        if len(rows) != len(cases):
            raise ValueError("incomplete expression probe")
        return rows

    return run


def diagnostics(folder, seed, programs):
    """The first error of each program, or none. Two compilers run at a time."""
    def run(worker):
        source = folder / f"exprtypes_{worker}.vel"
        rows = []
        for program in programs[worker::2]:
            source.write_text(program)
            row = json.loads(subprocess.run([seed, "check", source, "--json"], capture_output=True).stdout)
            rows.append(None if row["ok"] else (row["line"], row["column"], row["code"], row["message"]))
        return rows

    out = [None] * len(programs)
    with ThreadPoolExecutor(max_workers=2) as pool:
        for worker, rows in enumerate(pool.map(run, range(2))):
            out[worker::2] = rows
    return out


def accepted(folder, seed, cases):
    """Prove the exact types of (case, expression, type), one program per context.

    A parameter takes a variable only if the types are equal, while a literal
    could still adapt. The expression therefore goes through a fresh local.
    """
    groups = {}
    for case, expr, ty in cases:
        groups.setdefault((case.head, case.want), []).append((case, expr, ty))
    sink = lambda ty: "take" + re.sub(r"\W", "", ty)
    sinks = "".join(f"fn {sink(ty)}(value: {ty}) {{ }}\n" for ty in TYPES)
    programs = []
    for rows in groups.values():
        lines = [f"    if b {{ return {expr} }}\n" if case.want else
                 f"    y{i} = {expr}\n    {sink(ty)}(y{i})\n" for i, (case, expr, ty) in enumerate(rows)]
        case = rows[0][0]
        programs.append(case.head + "".join(lines) + case.tail + sinks)
    for program, error in zip(programs, diagnostics(folder, seed, programs)):
        if error:
            line = program.splitlines()[error[0] - 1]
            raise ValueError(f"the seed rejects an accepted expression in {line!r}: {error!r}")


def constants(folder, seed, cases):
    """Prove folded values. The seed rejects a divisor only if it is a constant zero."""
    fixed, dynamic, closed = {}, [], {}
    for case, ty, bits in cases:
        bare = f"({case.expr})"
        word = {"u64": bare, "i64": "u64" + bare, "f64": "floatBits" + bare}.get(ty)
        # Two more levels around a tree near the height limit would not parse.
        if case.want or case.root.height() > 60:
            continue
        if ty == "bool" and bits != "-":
            # Booleans never reach a divisor. Compare the code of closed expressions.
            if all(node.kind not in (VAR, LEN) for node in case.root.every()):
                closed[case.expr] = ("false", "true")[int(bits)]
        elif word and bits == "-":
            dynamic.append((case, f"1 / ({word} ^ {word})", "u64"))
        elif word:
            fixed[f"{case.head}    y = 1 / ({word} ^ {bits})\n{case.tail}"] = word
    accepted(folder, seed, dynamic)
    programs = random.Random(64).sample(list(fixed), min(len(fixed), 800))
    for program, error in zip(programs, diagnostics(folder, seed, programs)):
        if not error or error[2:] != ("invalid_constant", "division by zero"):
            raise ValueError(f"wrong constant for {fixed[program]}: {error!r}")
    outputs = []
    for side in (closed.keys(), closed.values()):
        source = folder / "exprtypes_bool.vel"
        source.write_text("enum Color { Red, Green }\n" + "\n".join(f"fn same{i}() -> bool {{ return {text} }}" for i, text in enumerate(side)))
        subprocess.run([seed, "asm", source, "-o", source.with_suffix(".s")], check=True)
        outputs.append(source.with_suffix(".s").read_bytes())
    if not closed or outputs[0] != outputs[1]:
        raise ValueError("wrong boolean constant")
    return len(programs) + len(closed), len(dynamic)


def check(folder, objects, seed):
    cases = [*constructors(), *ordinary_calls(), *handler_calls(), *text_calls(), *dictionary_reads(), *vector_reads(), *native_outputs(),
             *conversions(), *accesses(), *matrix(), *mixtures(4000)]
    typed, rejected, undecided = [], [], 0
    run = probe(folder, objects)
    # Only a local callback hides the qualified function. Include an import
    # with a prefix of exactly the same length and an embedded module name.
    borrowed = Case(call("lib.borrowed", name("missing")), prefix="lib.")
    qualified = run([
        Case(call("lib.take", num("2"))),
        Case(call("lib.call")),
        Case(call("lib.call"), prefix="app."),
        Case(call("lib.call", name("u")), prefix="lib."),
        Case(call("http.lib.lentCall", name("u")), prefix="http.lib."),
        Case(call("lib.call", call("lib.lentCall", name("u"))), prefix="lib."),
        borrowed,
    ])
    if qualified != ["ok i64 -", "ok string -", "ok string -", "ok u64 -", "ok u64 -", "ok u64 -",
                     f"open {borrowed.id}"]:
        raise ValueError(f"qualified calls: {qualified}")
    # The emitter looks up a dictionary by name, without evaluating it
    # as a scalar. An unresolved binding gives the entire call back.
    unknown = Case(call("hasKey", name("hidden"), name("missing")))
    if run([unknown]) != [f"open {unknown.id}"]:
        raise ValueError("the walk advanced past an unresolved dictionary")
    for unknown in [Case(call("internKey", name("hidden"), name("missing"), mutable=1)),
                    Case(call("jsonEvents", name("s"), name("hidden"), mutable=2))]:
        if run([unknown]) != [f"open {unknown.id}"]:
            raise ValueError("the walk advanced past an unresolved output")
    for unknown in [Case(call("pop", name("hidden"), mutable=True)),
                    Case(call("joinText", name("hidden"), name("missing")))]:
        if run([unknown]) != [f"open {unknown.id}"]:
            raise ValueError("the walk advanced past an unresolved vector")
    for case, row in zip(cases, run(cases)):
        # The host resumes at the node named here, so it must be the first one.
        if row.startswith("err "):
            rejected.append((case, row))
        elif row.startswith("open ") or case.open is not None:
            if row != f"open {case.open}":
                raise ValueError(f"expression decided wrongly as {row!r}: {case.expr!r}")
            undecided += 1
        else:
            typed.append((case, *row.split(" ")[1:]))
    accepted(folder, seed, [(case, case.expr, ty) for case, ty, _ in typed])

    groups = {}
    for case, row in rejected:
        groups.setdefault(case.group(row), (case, case.found(row)))
    kinds = set()
    errors = diagnostics(folder, seed, [case.program for case, _ in groups.values()])
    for (case, actual), expected in zip(groups.values(), errors):
        if expected != actual:
            raise ValueError(f"expression diagnostics differ in {case.expr!r}: "
                             f"seed {expected!r}, stage {actual!r}")
        kinds.add((actual[2], re.sub(r"'.*?'|(expected|found|convert|to) \S+", "", actual[3])))
    if len(kinds) != 68 + len(NUMERIC):
        raise ValueError(f"lost expression diagnostics: {sorted(kinds)}")
    fixed, dynamic = constants(folder, seed, typed)
    print(f"Expression types matched {len(typed):,} accepted and {len(rejected):,} rejected trees "
          f"in {len(groups):,} distinct errors, {undecided:,} left to the host")
    print(f"Expression constants matched {fixed:,} folded values and {dynamic:,} variables")


if __name__ == "__main__":
    # Build only what the probe links, so other stages can be mid-change.
    import tempfile
    with tempfile.TemporaryDirectory() as work:
        work = Path(work)
        built = []
        for stem in ("exprtypes", "integers", "typecheck"):
            out = work / (stem + ".s")
            subprocess.run([sys.argv[1], "asm", HERE / (stem + ".vel"), "-o", out], check=True)
            subprocess.run(["cc", "-c", out, "-o", out.with_suffix(".o")], check=True)
            built.append(out.with_suffix(".o"))
        check(work, built, sys.argv[1])
