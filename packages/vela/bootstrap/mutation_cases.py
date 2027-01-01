"""Small changes to programs that compile, to reach the checks after parsing."""
from pathlib import Path
import random
import re

ROOT = Path(__file__).resolve().parents[3]
FOLDERS = ("examples", "apps", "packages/vela/bootstrap")
# These packages resolve anywhere. A program with other imports needs its
# siblings, so those stay with the project cases.
BUNDLED = {"fs", "flate", "regex", "batch", "net", "builder", "modelcheck", "taskgroup", "scan", "json", "hex", "sqlite", "ui"}
TOKEN = re.compile(r"""(?P<skip>//[^\r\n]*|\s+)|(?P<text>"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')"""
                   r"""|(?P<number>[0-9][\w.]*\w|[0-9])|(?P<type>\b(?:u64|i64|f64|bool|string|Blob|dict|Result|vector"""
                   r"""|byteVector|stringVector|u8)\b)|(?P<word>\w+)|(?P<symbol>->|\.\.|[=!<>]=|<<|>>|&&|\|\||\S)""")
KEYWORDS = "fn extern mut move struct import return if else for in while true false".split()
VALUES = ("0", "1", "-1", "300", "18446744073709551615", "1.5", "true", '"s"', '"\\t"', "[]", "[1, 2]", "x?",
          "text(1)", "heap(8)", "array(8)", "f()", "fn[](a) { return a }")
OPERATORS = "+ - * / % & | ^ << >> == != < <= > >= && ||".split()
TYPES = "u64 i64 f64 bool string Blob dict Result vector byteVector stringVector u8[] u64[] Missing Result<u64>".split()


def change(rng, source, tokens, words):
    """Replace, remove or repeat one token, or do the same to a whole line."""
    kind = rng.randrange(8)
    if kind < 5:
        token = rng.choice(tokens)
        while token[0] in "(){}[],.:?=" or token[0] in KEYWORDS and token[0] not in ("mut", "move"):
            token = rng.choice(tokens)
        group, text = token.lastgroup, token[0]
        if text in ("mut", "move"):
            new = ""
        elif group == "word" and text not in KEYWORDS:
            new = rng.choice((rng.choice(words), rng.choice(words), rng.choice(VALUES), "mut " + text, "move " + text,
                              text + ".len", text + "[0]", text + "?", text + "()"))
        elif group in ("text", "number"):
            new = rng.choice(VALUES + tuple(words[:4]))
        elif group == "type":
            new = rng.choice(TYPES)
        elif text in OPERATORS:
            new = rng.choice(OPERATORS)
        else:
            new = ""
        return source[:token.start()] + new + source[token.end():]
    # Moving a line with a brace would only unbalance the blocks.
    lines = source.split("\n")
    at = rng.choice([i for i, line in enumerate(lines) if line.strip() and not set(line) & set("{}")] or [0])
    if kind == 5:
        del lines[at]
    elif kind == 6:
        lines.insert(rng.randrange(max(0, at - 6), at + 1), lines[at])
    else:
        other = min(len(lines) - 1, at + 1)
        lines[at], lines[other] = lines[other], lines[at]
    return "\n".join(lines)


def mutants(rng, source, count):
    tokens = [match for match in TOKEN.finditer(source) if match.lastgroup != "skip"]
    words = sorted({match[0] for match in tokens if match.lastgroup == "word"} - set(KEYWORDS))
    for _ in range(count):
        yield change(rng, source, tokens, words)


def sources():
    for path in sorted(path for folder in FOLDERS for path in (ROOT / folder).rglob("*.vel")):
        source = path.read_text()
        # Large files repeat the same forms at a higher cost.
        if len(source) < 12000 and set(re.findall(r"^import (\w+)", source, re.M)) <= BUNDLED:
            # A seed per file keeps its cases stable when others change.
            yield from mutants(random.Random(path.name), source, 40)
