"""Compare two saved worker directories. Requires GNU readelf."""
import argparse
from hashlib import sha256
from pathlib import Path
import re
import subprocess


def function(folder, symbol):
    listing = (folder / "program.s").read_text()
    body = listing.split("user_9600_" + symbol + ":\n", 1)[1]
    body = body.split("\n.text\nuser_", 1)[0].split("\nuser_", 1)[0]
    # The compiler numbers local labels as it walks the whole program.
    labels = {}

    def local(match):
        return match[1] + str(labels.setdefault(match[0], len(labels)))

    return re.sub(r"(\.L\w*?)(\d+)", local, body)


def code(folder):
    obj = folder / "program.o"
    table = subprocess.check_output(["readelf", "-SW", obj], text=True)
    match = re.search(r"\.vela_code\s+PROGBITS\s+\w+\s+(\w+)", table)
    if not match:
        raise ValueError(f"{obj}: missing code section")
    return obj.read_bytes()[int(match[1], 16):]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("selected", type=Path)
    args = parser.parse_args()
    for symbol in ("compute_particles", "common_lcg", "words_vela_vec_sum_i64",
                   "vectors_run", "common_mix"):
        source = function(args.baseline, symbol)
        if function(args.selected, symbol) != source:
            raise ValueError(f"{symbol}: listing changed")
        print(f"{symbol} matches in {len(source.splitlines())} lines")
    before, after = code(args.baseline), code(args.selected)
    # Offsets are relative to .vela_code in the two measured objects.
    ranges = [
        ("particle loop", 0x13b8f, 0x13b59, 247,
         "2629f8da73ba563fa0e9af2dcbb37b23fb1793a3aa54d3d35906dc566b0d69d8"),
        ("word reduction", 0x6e52, 0x6e3e, 446,
         "cadc7cdbe0a00f6c5e2b1c9a3ed848c016b68903bfcb09761a4a080a036c13ea"),
    ]
    for name, old, new, size, expected in ranges:
        a, b = before[old:old + size], after[new:new + size]
        if a != b or sha256(a).hexdigest() != expected:
            raise ValueError(f"{name}: code differs from the measured objects")
        print(f"{name} matches in {size} bytes")


if __name__ == "__main__":
    main()
