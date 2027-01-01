"""Show which malformed documents each built stream reader accepts.

Run it on a directory from bench/homepage/streams/build.py that holds the
four programs. It prints the table in VALIDATION.md, then compares all of
them with Python's strict decoder on random UTF-8 and damaged UTF-8.
"""
import argparse
from pathlib import Path
import random
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "bench/homepage/streams"))
from run import DRIVERS  # noqa: E402

NAMES = {"vela": "Vela", "blood": "Blood", "rust": "serde_json", "simdjson": "simdjson"}
LONG = b'["' + b"x" * 100 + b'","'


def nested(depth):
    return b"[" * depth + b"]" * depth


# RFC 8259 leaves the verdict open for None: the grammar allows the document
# or an encoding rule is only a recommendation, and a reader may set limits.
CASES = (
    ("Stray continuation byte `80` in a string", b'["\x80"]', False),
    ("Truncated character `E4 BA`", b'["\xe4\xba"]', False),
    ("Truncated character after 100 ASCII bytes", LONG + b'\xc3"]', False),
    ("Overlong `C0 AF`", b'["\xc0\xaf"]', False),
    ("Encoded surrogate `ED A0 80`", b'["\xed\xa0\x80"]', False),
    ("Above U+10FFFF, `F4 90 80 80`", b'["\xf4\x90\x80\x80"]', False),
    ("Invalid UTF-8 in a key", b'{"\xff":1}', False),
    ("Invalid UTF-8 between values", b"[1,\xff2]", False),
    ("Invalid UTF-8 after the document", b"[1]\xff", False),
    ("Raw NUL in a string", b'["a\0b"]', False),
    ("Raw control byte `1F` in a string", b'["a\x1fb"]', False),
    ("Raw newline in a string", b'["a\nb"]', False),
    ("Raw DEL `7F` in a string", b'["a\x7fb"]', True),
    (r"Lone surrogate `\ud800`", rb'["\ud800"]', None),
    (r"Lone surrogate `\udc00`", rb'["\udc00"]', None),
    (r"Broken pair `\ud800\u0041`", rb'["\ud800\u0041"]', None),
    (r"Surrogate pair `\ud83d\ude00`", rb'["\ud83d\ude00"]', True),
    (r"Escaped NUL `\u0000`", rb'["\u0000"]', True),
    (r"Unknown escape `\x41`", rb'["\x41"]', False),
    (r"Bad hexadecimal `\u12g4`", rb'["\u12g4"]', False),
    ("`1e999`", b"[1e999]", None),
    ("`1e-999`", b"[1e-999]", True),
    ("`01`", b"[01]", False),
    ("`+1`", b"[+1]", False),
    ("`1.`", b"[1.]", False),
    ("`NaN`", b"[NaN]", False),
    ("Trailing comma in an array", b"[1,]", False),
    ("Trailing comma in an object", b'{"a":1,}', False),
    ("Missing comma", b"[1 2]", False),
    ("Missing colon", b'{"a" 1}', False),
    ("Literal with a suffix, `truex`", b"[truex]", False),
    ("Form feed as whitespace", b"[\x0c1]", False),
    ("Mismatched brackets", b"[1}", False),
    ("Second document after the first", b"[1] 2", False),
    ("NUL after the document", b"[1]\0", False),
    ("Empty file", b"", False),
    ("Byte order mark", b"\xef\xbb\xbf[1]", None),
    ("127 nested arrays", nested(127), None),
    ("128 nested arrays", nested(128), None),
    ("129 nested arrays", nested(129), None),
    ("2,000 nested arrays", nested(2000), None),
    ("200,000 nested arrays", nested(200000), None),
)


def verdict(out, name, path):
    program, *mode = DRIVERS[name]
    run = subprocess.run([out / program, *mode, path, "1"], capture_output=True, timeout=60)
    if run.returncode < 0:
        return "crash"
    return "reject" if run.returncode else "accept"


def damaged(rng):
    pieces = ("plain text ", "é", "ação ", "京都", "🚢", "a" * 70, "~\x7f")
    data = bytearray("".join(rng.choices(pieces, k=rng.randrange(1, 30))).encode())
    for _ in range(rng.randrange(3)):
        at = rng.randrange(len(data))
        if rng.random() < 0.5:
            data[at] = rng.randrange(0x80, 0x100)
        elif len(data) > 1:
            del data[at]
    return bytes(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--random", type=int, default=300, metavar="N")
    args = parser.parse_args()
    out = args.out.resolve()
    failures = []
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "document.json"
        print("| Document | RFC 8259 |", " | ".join(NAMES.values()), "|")
        print("| --- |" + " --- |" * (len(NAMES) + 1))
        for label, data, valid in CASES:
            path.write_bytes(data)
            row = {name: verdict(out, name, path) for name in NAMES}
            rule = "open" if valid is None else "valid" if valid else "invalid"
            print(f"| {label} | {rule} |", " | ".join(row.values()), "|")
            # Everybody must reject what the grammar forbids.
            failures += [(label, name) for name, got in row.items() if valid is False and got != "reject"]
        rng = random.Random(8259)
        rejected = 0
        for _ in range(args.random):
            data = damaged(rng)
            try:
                data.decode("utf-8")
                want = "accept"
            except UnicodeDecodeError:
                want = "reject"
                rejected += 1
            path.write_bytes(b'["' + data + b'",{"' + data + b'":0}]')
            failures += [(data, name) for name in NAMES if verdict(out, name, path) != want]
    print(f"\n{args.random} random strings, {rejected} invalid, compared with Python")
    if failures:
        sys.exit("\n".join(f"unexpected verdict: {item}" for item in failures))


if __name__ == "__main__":
    main()
