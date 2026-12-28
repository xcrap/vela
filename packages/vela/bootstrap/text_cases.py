"""Compare stack slots, heap fallbacks and release calls on both compilers."""
import subprocess


def programs():
    # A three-byte prefix makes the string slot exactly 40 bytes. Straddle
    # its budget and vary the prefix by one UTF-8 byte in both directions.
    for capacity in (1, 7, 8, 16256, 16257, 16336, 16343, 16344, 16345, 16384):
        for index, prefix in enumerate(("", "á", "á.", "á..", "🌋.")):
            yield f"""fn bounded{capacity}_{index}(n: u64, parts: stringVector) {{
    room = bytes({capacity})
    room[0] = 9
    local = "{prefix}" + text(n)
    print(local)
    print(local.len)
    plain = text(n)
    print(plain)
    joined = joinText(parts, "|")
    print(joined)
    print(room[0])
}}"""
    yield 'fn joinLocal(v: stringVector) { a = joinText(v, ".")\nprint(a) }'
    yield 'fn joinEscape(v: stringVector) -> string { a = joinText(v, ".")\nreturn a }'
    yield 'fn alias(n: u64) { a = text(n)\nb = a\nprint(b) }'
    yield 'fn ret(n: u64) -> string { a = "x" + text(n)\nreturn a }'
    yield 'fn dynamic(s: string, n: u64) { a = s + text(n)\nprint(a) }'
    yield 'fn nested(n: u64) { a = text(n)\nb = a + text(n)\nprint(b) }'
    yield 'fn assign(n: u64) { a = text(n)\na = text(n+1)\nprint(a) }'


def check(folder, seed, rebuilt):
    path = folder / "slots.vel"
    cases = list(programs())
    path.write_text("\n".join(cases) + "\n")

    def assembly(driver):
        out = path.with_suffix(".s")
        subprocess.run([driver, "asm", path, "-o", out], check=True)
        return out.read_bytes()

    expected = assembly(seed)
    if expected != assembly(rebuilt):
        raise ValueError("local string storage changed the emitted assembly")
    for name in (b"vx_format_into", b"vx_append_num", b"vx_strings_join_into", b"vx_release"):
        if name not in expected:
            raise ValueError(f"missing storage case for {name!r}")
    print(f"Text storage matched assembly for {len(cases)} functions")
