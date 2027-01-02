"""Pinned documents beyond the three homepage streams, and one large stream.

All files come from the simdjson-data commit named in build.py. They cover
escaped and non-ASCII text, short records, long integers, float tables, heavy
indentation and minified output, so a change that only helps the homepage files
shows up as a loss here.

`mixed.json` is a deterministic array of about 120 MB. It holds the raw text of
records from the pinned documents, in five different shuffles. Number
spelling, escapes and whitespace stay as their authors wrote them. On Linux,
Vela's readFile accepts at most 16 MiB, so `mixed-16m.json` holds the longest
run of the same records that still fits.
"""
import hashlib
import json

from build import CORPUS, PINS, digest, fetch_pins

# File name, SHA-256 and passes per process. Passes bring each process to
# roughly 50 MB of input, so startup stays a small part of every sample.
EXTENDED = {
    "twitter.json": ("30721e496a8d73cfc50658923c34eb2c0fbe15ee6835005e43ee624d8dedf200", 80),
    "twitterescaped.json": ("2a288b5af4691c55b6f40fa534225b3e08b8d8b7f7ca4ed29bc5c7c81566ed4a", 90),
    "github_events.json": ("c9eebb2cf2d46649059e9d48700919bacb3e8e0fb58452065a1a9de7778fd22e", 800),
    "update-center.json": ("e7b6a037bfdb5abdf122fa3445ddfacea78522a23df31c4799884c4ebf4c01fa", 100),
    "apache_builds.json": ("f8e3422ac7d3c3550674afcb37e979e4e9bbeccffdb66933423495d55b6f5c74", 400),
    "random.json": ("61a3544f2bc987b7378c66a9025b1f23eb5456d4f0443595c06d6fc20f3b0a68", 100),
    "instruments.json": ("f3069235d4e2695d36c0c7735a435a7abb279fc4d64bbcf4ed9f888b8da1fdb9", 230),
    "numbers.json": ("82e9ddfe00963110ed8a0704e7df4d1ad1af9c0f336d1b24431ebc63cf430a2b", 330),
    "mesh.json": ("45bc8bf429340a874a7af8ea7056d60497402f80f55dba1e6ecc4ca8f1e46aff", 70),
    "mesh.pretty.json": ("b08b8b1881b131f82f8a6b8f8b0226235488154d7363cc8302153e724776ae8e", 30),
    "marine_ik.json": ("61590a397542ae274ccd8a47ba9f64e7c9216a223a5e7e702dea5b2375411d62", 17),
    "semanticscholar-corpus.json": ("fd3a31c604da2529c51f0124fa74e186781185d3f4aeb49c0af2f740ffb63db3", 6),
}
# The number files of number_corpora.py hold about 2 MB each. Some readers need
# far longer for them than others. Ten passes keep one turn of four programs
# within the ten seconds that a program may hold the benchmark lock.
NUMBER_PASSES = 10
# Byte limit, SHA-256 and passes of each generated stream. A changed generator
# or input fails the hash check.
MIXED = {
    "mixed-16m.json": (16 << 20, "dc526a4fb123318f7c585656fce32d5b7eb3f3863c974fed702b76df52b9ff19", 4),
    "mixed.json": (None, "6df8698a1ae3a533433888835338d7873a3c71836fc9346de2a80baee3d27044", 1),
}
SHUFFLES = 5
# Where the records sit in each document. An empty path takes the whole value.
RECORDS = {
    "twitter.json": ["statuses"],
    "twitterescaped.json": ["statuses"],
    "github_events.json": [],
    "update-center.json": ["plugins"],
    "apache_builds.json": ["jobs"],
    "random.json": ["result"],
    "instruments.json": ["instruments"],
    "semanticscholar-corpus.json": [],
    "gsoc-2018.json": [],
    "citm_catalog.json": ["performances"],
    "canada.json": ["features", 0, "geometry", "coordinates"],
    "marine_ik.json": ["geometries", 0, "data"],
    "mesh.json": [],
    "mesh.pretty.json": [],
    "numbers.json": None,
}
SPACE = " \t\r\n"


def extended(out, fetch=False):
    """Check or download the extended documents. Return {name: passes}."""
    fetch_pins(out, {name: (CORPUS + name, pin) for name, (pin, _) in EXTENDED.items()}, fetch)
    return {name: passes for name, (_, passes) in EXTENDED.items()}


def numbers(out):
    """Create or check the generated number files. Return {name: passes}."""
    from number_corpora import numeric

    return dict.fromkeys(numeric(out), NUMBER_PASSES)


def members(text, at):
    """Yield (key, start, end) for each child of the container at an offset."""
    decode = json.JSONDecoder().raw_decode
    close = {"{": "}", "[": "]"}[text[at]]
    index = 0

    def skip(i):
        while text[i] in SPACE:
            i += 1
        return i

    at = skip(at + 1)
    while text[at] != close:
        key = index
        if close == "}":
            key, at = decode(text, at)
            at = skip(at)
            if text[at] != ":":
                raise ValueError("expected a colon")
            at = skip(at + 1)
        end = decode(text, at)[1]
        yield key, at, end
        index += 1
        at = skip(end)
        if text[at] == ",":
            at = skip(at + 1)
        elif text[at] != close:
            raise ValueError("expected a separator")


def records(text, path):
    """Return the raw text of every record below a path."""
    start = len(text) - len(text.lstrip(SPACE))
    if path is None:
        return [text.strip(SPACE)]
    for step in path:
        start = next(s for key, s, _ in members(text, start) if key == step)
    return [text[s:e] for _, s, e in members(text, start)]


def shuffled(items, state):
    """Fisher-Yates over a 64-bit LCG. It needs no library random generator."""
    items = list(items)
    for i in range(len(items) - 1, 0, -1):
        state = (state * 6364136223846793005 + 1442695040888963407) % (1 << 64)
        j = (state >> 33) % (i + 1)
        items[i], items[j] = items[j], items[i]
    return items, state


def generate(texts, limit=None, shuffles=SHUFFLES):
    """Build a large array from {document: text} in the order of RECORDS."""
    pool = [record.encode("utf-8") for name in RECORDS for record in records(texts[name], RECORDS[name])]
    state = 20180401
    parts = []
    size = 1  # the opening bracket, each record brings a separator or the closing pair
    for _ in range(shuffles):
        order, state = shuffled(pool, state)
        for record in order:
            size += len(record) + 2
            if limit and size > limit:
                return b"[" + b",\n".join(parts) + b"]\n"
            parts.append(record)
    return b"[" + b",\n".join(parts) + b"]\n"


def mixed(out):
    """Create or check the large streams. Return {name: passes}."""
    texts = {}
    for name, (limit, pin, _) in MIXED.items():
        path = out / name
        if not path.exists():
            for source in () if texts else RECORDS:
                if digest(out / source) != (PINS[source][1] if source in PINS else EXTENDED[source][0]):
                    raise ValueError(f"incorrect {source}")
                texts[source] = (out / source).read_bytes().decode("utf-8")
            data = generate(texts, limit)
            found = hashlib.sha256(data).hexdigest()
            if found != pin:
                raise ValueError(f"generated {name} has SHA-256 {found}")
            with path.open("xb") as f:
                f.write(data)
        if digest(path) != pin:
            raise ValueError(f"incorrect {name}, remove it and generate it again")
    return {name: passes for name, (_, _, passes) in MIXED.items()}
