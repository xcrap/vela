"""Deterministic inputs and the expected output of every transform.

Strings hold no control bytes, because libraries spell those differently.
Python's json module writes the records, so copying a field and decoding and
encoding it again give the same bytes.
"""
import json
import random

KEPT_AGE = 60
WORDS = "the quick brown fox jumps over lazy dog user name value path server error status".split()


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def strings(kind, rng):
    if kind == "ascii":
        return [" ".join(rng.choices(WORDS, k=rng.randrange(4, 40))) for _ in range(30000)]
    if kind == "escapes":
        # One byte in four needs an escape.
        return ["".join(rng.choices('abcdef"\\', k=rng.randrange(16, 200))) for _ in range(30000)]
    if kind == "unicode":
        return ["".join(rng.choices("αβγδεжзий漢字仮名🌊é ", k=rng.randrange(8, 90))) for _ in range(30000)]
    if kind == "short":
        return ["".join(rng.choices("abcdefghijklmnop", k=rng.randrange(17))) for _ in range(200000)]
    if kind == "mixed":
        out = []
        for _ in range(40000):
            words = rng.choices(WORDS, k=rng.randrange(1, 24))
            for _ in range(rng.choice([0, 0, 0, 1, 1, 2, 4])):
                i = rng.randrange(len(words))
                words[i] = rng.choice(['"%s"', "C:\\%s", "\\%s", "café %s"]) % words[i]
            out.append(" ".join(words))
        return out
    # One string without an escape in several megabytes.
    return ["lorem ipsum dolor " * 220000]


def records(rng, count=40000):
    rows = []
    for i in range(count):
        first, last = rng.choice(["Ana", "Zoë", "Luís", "O\"Neil", "Bob"]), rng.choice(WORDS)
        rows.append({"id": 100000 + i * 7, "name": f"{first} {last}", "email": f"{last}{i}@example.com",
                     "age": rng.randrange(100), "tags": rng.choices(WORDS, k=rng.randrange(4)),
                     "score": rng.randrange(1, 99999) * 2 / 100 + 0.01, "active": rng.random() < 0.5})
    for row in rows:
        row["score"] = float(f"{row['score']:.2f}")
        if row["score"].is_integer():
            row["score"] += 0.5
    return {"source": "generated", "rows": rows}


def quoted(text):
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


KINDS = ("ascii", "escapes", "unicode", "short", "mixed", "long")


def write(out, citm):
    """Write the inputs to a directory and return {case: (mode, file, expected bytes)}."""
    cases = {}
    for kind in KINDS:
        lines = strings(kind, random.Random(kind))
        path = out / f"strings-{kind}.txt"
        path.write_bytes(("\n".join(lines) + "\n").encode())
        cases[f"quote {kind}"] = ("quote", path, ("[" + ",".join(map(quoted, lines)) + "]\n").encode())
    doc = records(random.Random("records"))
    plain, pretty = out / "records.json", out / "records-pretty.json"
    plain.write_bytes(compact(doc).encode())
    pretty.write_bytes(json.dumps(doc, ensure_ascii=False, indent=2).encode())
    kept = [{k: row[k] for k in ("id", "name", "score")} for row in doc["rows"] if row["age"] >= KEPT_AGE]
    cases["filter records"] = ("filter", plain, compact(kept).encode() + b"\n")
    cases["minify records"] = ("minify", pretty, plain.read_bytes() + b"\n")
    text = citm.read_bytes()
    cases["minify citm_catalog"] = ("minify", citm, compact(json.loads(text)).encode() + b"\n")
    return cases
