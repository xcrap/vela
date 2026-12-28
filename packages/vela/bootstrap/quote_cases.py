"""Check the compiler's JSON quoting bytes, output bounds and actual CLI responses."""
import ctypes as c
import json
import subprocess
import sys
import unicodedata


def cases():
    yield ""
    for n in range(256):
        yield chr(n)
    yield '"\\/\0\t\r\n🌊São\u007f\u0080\u009f\u00a0'
    yield "Å\u0100\u0301\u2028\u2029\U0010ffff"
    yield 'à🌊\x80\0\\"\x7f' * 2048


def check(folder, assembly, seed, rebuilt=None):
    linux = sys.platform == "linux"
    lib = folder / "quote.dylib"
    flags = ["-shared", "-Wl,-z,noexecstack"] if linux else ["-dynamiclib"]
    subprocess.run(["cc", *flags, assembly, "-o", lib], check=True)
    name = "vx_user.vela_quote_json" if linux else "vela_quote_json"
    quote = getattr(c.CDLL(str(lib)), name)
    quote.argtypes = c.c_char_p, c.c_size_t, c.c_void_p, c.c_size_t
    quote.restype = c.c_size_t
    count = 0
    for text in cases():
        raw = text.encode()
        # The seed uses lowercase Unicode escapes for every control character.
        escaped = "".join(f"\\u{ord(ch):04x}" if unicodedata.category(ch) == "Cc"
                          else json.dumps(ch, ensure_ascii=False)[1:-1] for ch in text)
        expected = ('"' + escaped + '"').encode()
        size = len(expected)
        for capacity in sorted({0, 1, 2, size - 1, size, size + 8}):
            guard = b"\xfd" * 8
            out = c.create_string_buffer(guard + b"\x00" * capacity + guard)
            length = quote(raw + b"extra", len(raw), c.byref(out, 8), capacity)
            if out.raw[:8] != guard or out.raw[8 + capacity:16 + capacity] != guard:
                raise ValueError(f"JSON quote overran {capacity} bytes")
            if capacity < size:
                if length:
                    raise ValueError("JSON quote accepted a short output")
            elif length != size or out.raw[8:8 + length] != expected:
                raise ValueError(f"JSON quote mismatch for {text[:50]!r}")
            count += 1
    print(f"JSON quoting passed {count:,} comparisons")

    if rebuilt is None:
        return
    path = folder / 'Pico"\\\t\u007f\u0085\u009f🌊.vel'
    for mode, source in [("map", "fn wave() {}"), ("check", "fn wave() { @ }")]:
        path.write_text(source)
        rows = [subprocess.run([driver, mode, path, "--json"], capture_output=True)
                for driver in (seed, rebuilt)]
        if (rows[0].returncode != rows[1].returncode or rows[0].stdout != rows[1].stdout
                or json.loads(rows[0].stdout)["ok"] != (mode == "map")):
            raise ValueError(f"JSON output mismatch for {mode}")
