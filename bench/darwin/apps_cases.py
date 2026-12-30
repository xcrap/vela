"""Independent Ledger oracle and extra inputs for the application checks.

The oracle follows the grammar in apps/README.md. It splits whole records with
Python bytes and unbounded integers, unlike the byte cursors of the programs.
"""
import random
import re
import subprocess

TEXT = "expected NUL-free UTF-8 text"
USAGE = "usage: ledger PATH"
RECORD = re.compile(rb"[+-]?[0-9]{1,18}")
MIN, MAX = -(2**63), 2**63 - 1
NINES = 10**18 - 1
# The hosted runtime reads into a fixed buffer of this size.
INPUT_LIMIT = 16 * 1024 * 1024


def report(entries, credits, debits, net):
    return f"entries {entries}\ncredits {credits}\ndebits {debits}\nnet_cents {net}\n".encode()


def ledger(data):
    """Return (stdout, None) for a valid ledger or (None, diagnostic)."""
    try:
        if "\0" in data.decode("utf-8"):
            return None, TEXT
    except UnicodeDecodeError:
        return None, TEXT
    records = data.split(b"\n")
    # The piece after the last LF is a record only when it has bytes.
    unterminated = records.pop()
    records = [r[:-1] if r.endswith(b"\r") else r for r in records]
    if unterminated:
        records.append(unterminated)
    net = credits = debits = 0
    for line, record in enumerate(records, 1):
        if not RECORD.fullmatch(record):
            return None, f"invalid amount on line {line}"
        value = int(record)
        credits += value > 0
        debits += value < 0
        net += value
        if not MIN <= net <= MAX:
            return None, f"balance overflow on line {line}"
    return report(len(records), credits, debits, net), None


def lines(*values, end="\n"):
    return "".join(f"{v}{end}" for v in values).encode()


def ledger_inputs():
    """Yield named inputs. The oracle decides which ones are valid."""
    signs = ("", "+", "-")
    for name, end in (("LF", "\n"), ("CRLF", "\r\n")):
        widths = [sign + "9" * n for n in range(1, 19) for sign in signs]
        yield f"all widths {name}", lines(*widths, end=end)
        yield f"leading zeros {name}", lines(*(s + "0" * n + "7" for n in range(18) for s in signs), end=end)
    for sign in signs:
        for digits in ("1" * 18, "0" * 18, "0" * 17 + "1"):
            yield "18 digits", (sign + digits).encode()
        # Include values around i64 and u64 limits, where a wrapped parser
        # could otherwise return a plausible amount.
        for digits in ("1" * 19, "0" * 19, "0" * 18 + "1", str(MAX), str(MAX + 1), str(2**64 - 1),
                       str(2**64), str(2**64 + 5), "9" * 19, "9" * 20, "1" + "0" * 40, "0" * 64 + "1"):
            for end in ("", "\n", "\r\n"):
                yield "too many digits", f"3\n{sign}{digits}{end}".encode()
    for text in ("", "\n", "\r", "\r\n", "\n\n", "\n1", "1\n\n", "1\n\n2\n", "1\r\n\r\n2", "1\n2\n\n",
                 "\r1", "\r1\n", "1\r", "1\r2\n", "1\r\r\n", "1\n\r2\n", "1\n2\r", "1\r\n2\r", "1\n\r",
                 "1\r\n2\n3\r\n4", "1\n2\r\n3", "-0", "+0\r\n-0\n0", "1", "-1", "+1\n", "1\r\n",
                 "+", "-", "+\n", "-\r\n", "+-1", "-+1", "--1", "++1", "1-", "1+2", "1 ", " 1", "1\t",
                 "1.5", "1,000", "0x10", "1e3", "NaN", "/", ":", "1/", "1:", "\u0661\n", "1\n\u20ac\n",
                 "\ufeff1\n", "1\u00a0\n", "1\u2028", "\U0001f30a"):
        yield "record grammar", text.encode()
    for name, sign, edge in (("positive", 1, MAX), ("negative", -1, -MIN)):
        nines = [sign * NINES] * 9
        rest = sign * (edge - 9 * NINES)
        yield f"{name} boundary", lines(*nines, rest)
        yield f"{name} boundary then zero", lines(*nines, rest, 0, "-0", end="\r\n")
        yield f"{name} boundary and back", lines(*nines, rest, -sign, sign)
        yield f"{name} overflow by one", lines(*nines, rest, sign)
        yield f"{name} overflow by one, unterminated", lines(*nines, rest, sign)[:-1]
        yield f"{name} overflow then recovery", lines(*nines, rest, sign, -sign)
        yield f"{name} overflow by a full amount", lines(*nines, sign * NINES, 1)
        # Whichever error comes first in the file has to win.
        yield f"{name} overflow before a bad line", lines(*nines, sign * NINES, "x")
        yield f"{name} bad line before overflow", lines(*nines, "x", sign * NINES)
    yield "limit to limit", lines(*[NINES] * 9, MAX - 9 * NINES, *[-NINES] * 18, MIN - (MAX - 18 * NINES))
    # The programs format line numbers themselves. Cross each width.
    for count in (8, 9, 10, 98, 99, 100, 999, 9999, 12345):
        yield "late bad line", b"1\n" * count + b"oops\n"
        yield "late blank line", b"-1\r\n" * count + b"\r\n"
    # One foreign byte at each offset covers all lanes of a vector validator
    # and its scalar tail. Every one of these inputs is invalid.
    base = b"12345678\n" * 9
    for at in range(len(base) + 1):
        for bad in (b"\0", b"\xff", b"\x80", b"\xc3", b"\xed\xa0\x80", b"\xf0\x9f\x8c", b"\xf4\x90\x80\x80"):
            yield "broken text", base[:at] + bad + base[at:]
        yield "multibyte text", base[:at] + "\u00e7".encode() + base[at:]
    for value in range(256):
        byte = bytes([value])
        yield "single byte record", b"5\n" + byte + b"\n6\n"
        yield "byte after a digit", b"5\n4" + byte + b"6\n"
    rng = random.Random(1906)
    atoms = [b"0", b"9", b"123", b"+", b"-", b"\r", b"\n", b"\r\n", b"\n", b"\n", b"\r\n", b"987654321",
             b"999999999999999999", b" ", b"\0", b"\xe2\x82\xac", b"\xe2\x82"]
    weights = [6, 6, 8, 4, 4, 1, 12, 12, 12, 12, 12, 6, 8, .3, .1, .1, .1]
    for _ in range(60):
        yield "random pieces", b"".join(rng.choices(atoms, weights, k=rng.randrange(1, 24)))

    def amount():
        digits = "".join(rng.choices("0123456789", k=rng.choice((1, 2, 5, 9, 17, 18))))
        return (rng.choice(signs) + digits + rng.choice(("\n", "\n", "\r\n"))).encode()
    for i in range(150):
        # At most eight 18-digit amounts, so a valid file cannot overflow.
        data = b"".join(amount() for _ in range(rng.randrange(1, 9)))
        yield "random valid", data if i % 3 else data.rstrip(b"\r\n")
        at = rng.randrange(len(data))
        yield "random damage", data[:at] + bytes([rng.randrange(256)]) + data[at + 1:]
    for _ in range(50):
        # Mostly large amounts with one sign, so overflow is common.
        sign = rng.choice((1, -1))
        amounts = [sign * rng.randrange(10**17, 10**18) for _ in range(rng.randrange(8, 40))]
        yield "random overflow", b"".join(lines(v, end=rng.choice(("\n", "\r\n"))) for v in amounts)


def large_inputs():
    """Yield (name, data, expected stdout). Expected totals are arithmetic."""
    block = lines(-999, "+1000", 0, -1, end="\r\n") + lines(77, -999999999999999999, 999999999999999999)
    for repeats in (40_000, 120_000):
        # The second size makes the runtime collect its arena.
        yield (f"{repeats * 7} mixed lines", block * repeats,
               report(repeats * 7, repeats * 3, repeats * 3, repeats * 77))
    # Large values move out of the arena at 1 MiB.
    for size in (2**20 - 1, 2**20, 2**20 + 1):
        count = (size + 1) // 2
        yield f"{size} bytes", (b"1\n" * count)[:size], report(count, count, 0, count)
    count = INPUT_LIMIT // 2
    yield "16 MiB", b"3\n" * count, report(count, count, 0, 3 * count)


def run(exe, *args, stdin=None):
    return subprocess.run([exe, *args], input=stdin, capture_output=True, timeout=60)


def expect(language, result, stdout, message, label):
    """Check one process. Vela's diagnostics are compared byte for byte."""
    def wrong(why):
        # Paths and whole inputs stay out of the message.
        raise ValueError(f"ledger/{language} {label}: {why}, exit {result.returncode}, "
                         f"stdout {result.stdout[:200]!r}, stderr {result.stderr[-200:]!r}")
    if stdout is not None:
        if result.returncode or result.stderr or result.stdout != stdout:
            wrong(f"expected {stdout!r}")
        return
    if result.returncode <= 0 or result.stdout:
        wrong("expected a clean rejection")
    error = result.stderr.decode("utf-8", "replace")
    if message == TEXT and language != "vela":
        # The rivals use their own words for text errors.
        if not error.strip():
            wrong("expected a diagnostic")
    elif error != message + "\n":
        wrong(f"expected {message!r}")


def check_ledger(binaries, work):
    """Run every case through each program. Return the number of inputs."""
    path = work / "ledger input"
    count = 0
    for label, data in ledger_inputs():
        path.write_bytes(data)
        stdout, message = ledger(data)
        for language, exe in binaries.items():
            expect(language, run(exe, path), stdout, message, f"{label} {data[:60]!r}")
        count += 1
    for label, data, stdout in large_inputs():
        path.write_bytes(data)
        for language, exe in binaries.items():
            expect(language, run(exe, path), stdout, None, label)
        count += 1
    # One byte beyond the limit has to fail instead of truncating the file.
    # The rivals have no such limit, so this case is for Vela only.
    if "vela" in binaries:
        with path.open("ab") as stream:
            stream.write(b"3")
        expect("vela", run(binaries["vela"], path), None, f"{path}: File too large", "16 MiB and one byte")
        count += 1
    # A pipe has no size and returns short reads. The primer documents it.
    data = b"-125\r\n+25\n" * 30_000
    for language, exe in binaries.items():
        expect(language, run(exe, "/dev/stdin", stdin=data), *ledger(data), "standard input")
    count += 1
    path.write_bytes(b"1\n")
    missing = work / "no such ledger"
    for args in ((), (path, path), (path, path, path)):
        for language, exe in binaries.items():
            expect(language, run(exe, *args), None, USAGE, f"{len(args)} arguments")
        count += 1
    for label, target, detail in (("missing file", missing, "No such file or directory"),
                                  ("folder", work, "Is a directory")):
        for language, exe in binaries.items():
            result = run(exe, target)
            if result.returncode <= 0 or result.stdout or not result.stderr.strip():
                expect(language, result, None, detail, label)
            if language == "vela":
                expect(language, result, None, f"{target}: {detail}", label)
        count += 1
    return count


def text_inputs():
    """Text around vector widths. Textstat accepts all valid UTF-8."""
    pieces = ["a", " ", "\n", "\t\r\f\v", "\u00a0", "\u00e7", "\u07ff", "\u0800", "\u20ac", "\ud7ff",
              "\ue000", "\uffff", "\U00010000", "\U0010ffff", "\U0001f30a", "Faial Pico ", "x" * 15, "y" * 16]
    broken = [b"\0", b"\x80", b"\xbf", b"\xc0\x80", b"\xc1\xbf", b"\xc3", b"\xe0\x9f\xbf", b"\xe2\x82",
              b"\xed\xa0\x80", b"\xed\xbf\xbf", b"\xf0\x8f\xbf\xbf", b"\xf0\x9f\x8c", b"\xf4\x90\x80\x80",
              b"\xf5\x80\x80\x80", b"\xfe", b"\xff", b"\xe2\x28\xa1", b"\xc3\x28"]
    rng = random.Random(1450)
    for length in range(70):
        # A character that straddles each possible chunk boundary.
        for char in ("\u00e7", "\u20ac", "\U0001f30a"):
            yield b"z" * length + char.encode() + b" end"
        yield b"z" * length + rng.choice(broken) + b"z" * rng.randrange(70)
    for _ in range(100):
        data = "".join(rng.choices(pieces, k=rng.randrange(40))).encode()
        yield data
        # Truncation usually splits the final character.
        yield (data + "\U0010ffff".encode())[:-rng.randrange(1, 4)]


def check_text(binaries, work, reference):
    """Compare Textstat with Python's UTF-8 decoder and byte splitting."""
    path = work / "text input"
    count = 0
    for data in text_inputs():
        path.write_bytes(data)
        try:
            valid = "\0" not in data.decode("utf-8")
        except UnicodeDecodeError:
            valid = False
        for language, exe in binaries.items():
            result = run(exe, path)
            if valid:
                good = result.returncode == 0 and result.stdout == reference("textstat", data)
            else:
                good = result.returncode > 0 and not result.stdout and result.stderr.strip()
                if language == "vela":
                    good = good and result.stderr == (TEXT + "\n").encode()
            if not good:
                raise ValueError(f"textstat/{language} disagrees on {data!r}, exit {result.returncode}, "
                                 f"stdout {result.stdout[:200]!r}, stderr {result.stderr[-200:]!r}")
        count += 1
    return count


EXTRA = {"ledger": lambda binaries, work, reference: check_ledger(binaries, work), "textstat": check_text}
