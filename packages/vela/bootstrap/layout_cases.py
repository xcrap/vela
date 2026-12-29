"""Cross-check ownership masks and ABI eligibility through both compilers."""
import json
import subprocess


def records():
    # Visit every reference mask up to eight words. Both the inactive
    # payload and the extra ninth error word must receive correct cleanup.
    for width in range(1, 9):
        for mask in range(1 << width):
            tag = f"R{width}_{mask}"
            fields = []
            for i in range(width):
                choices = ("string", "Blob") if mask & (1 << i) else ("bool", "u64", "f64", "i64")
                fields.append(f"f{i}: {choices[(i + width + mask) % len(choices)]}")
            yield f"""struct {tag} {{ {', '.join(fields)} }}
fn pass{tag}(item: {tag}, other: Result<{tag}>) -> Result<{tag}> {{
    copy = item
    if !other.ok {{ return failure(other.error) }}
    copy = other.value
    return success(copy)
}}"""
    # A nested scalar struct shifts the ownership mask of later fields.
    yield """struct NestIn { a: i64, b: bool }
struct NestOut { s: string, inner: NestIn, t: Blob }
fn passNest(item: NestOut, other: Result<NestOut>) -> Result<NestOut> {
    copy = item
    copy.inner.a = copy.inner.a + 1
    if !other.ok { return failure(other.error) }
    copy = other.value
    copy.inner = NestIn(-1, true)
    return success(copy)
}"""
    # Two fields of a forward-declared record fill six slots. Owned words
    # either side must retain exactly slots zero and seven, including in
    # the inactive payload of a failed nine-word result.
    yield """struct Frame { label: string, a: Point, b: Point, data: Blob }
enum Side { Left, Right }
struct Point { x: f64, y: i64, side: Side }
fn passFrame(a: Frame, b: Result<Frame>) -> Result<Frame> {
    copy = a
    if !b.ok { return failure(b.error) }
    copy.a = a.b
    copy.b.side = Side.Left
    return success(copy)
}"""


def errors():
    yield "struct Bad { again: Bad }", "nested_record"
    yield "struct First { x: Second }\nstruct Second { y: First }", "nested_record"
    yield "struct In { data: Blob }\nstruct Bad { n: u8[], x: In }", "nested_record"
    yield "struct In { x: u64, y: bool }\nstruct Bad { a: In, bad: u8[], x: In }", "field_type"
    yield "struct In { x: u64, y: bool }\nstruct Bad { a: In, a: u8[] }", "duplicate_field"
    wide = "struct Wide { " + ", ".join(f"x{i}: u64" for i in range(8)) + " }\n"
    yield wide + "struct Bad { failFirst: u8[], wide: Wide }", "field_limit"
    yield wide + "struct Bad { a: Wide, b: Wide, x: Missing }", "field_type"
    yield wide + "struct Bad { a: Wide, b: Wide, x: Bad }", "nested_record"
    yield "struct In { s: string }\nstruct Bad { p: In }", "nested_record"
    yield "struct A { x: u64 }\nstruct B { a: A }\nstruct Bad { b: B }", "nested_record"
    yield "struct Bad { p: Missing }", "field_type"
    yield "struct A { " + ", ".join(f"x{i}: u64" for i in range(5)) + " }\nstruct Bad { a: A, b: A }", "field_limit"
    yield "struct Bad { n: u64, x: u8[] }", "field_type"
    yield "struct Bad { n: u64, n: u8[] }", "duplicate_field"
    yield "struct Bad { n: u8[], n: bool }", "field_type"
    yield "struct Bad { n: u64, x: f64[] }", "field_type"
    yield "struct Bad { len: Result }", "reserved_field"
    yield "struct Bad { " + ", ".join(f"x{i}: u64" for i in range(9)) + " }", "field_limit"
    yield "struct Bad { x: u64 }\nstruct Bad { y: u8[] }", "duplicate"
    yield "fn bad(mut n: string) {}", "parameter"
    for ty in ("Result", "Blob", "bool", "f64", "f64[]", "Result<u64>"):
        yield f"extern fn foreign(x: {ty})", "extern_type"
    for ty in ("Result<Blob>", "Result<i64>", "u64[]", "f64[]", "bool", "f64"):
        yield f"extern fn foreign() -> {ty}", "extern_type"


def check(folder, seed, rebuilt):
    path = folder / "layouts.vel"
    programs = list(records())
    path.write_text("\n".join(programs) + "\n")

    def assembly(driver):
        out = path.with_suffix(".s")
        subprocess.run([driver, "asm", path, "-o", out], check=True)
        return out.read_bytes()

    if assembly(seed) != assembly(rebuilt):
        raise ValueError("ownership masks or ABI widths changed generated assembly")
    for count, (source, code) in enumerate(errors(), 1):
        path.write_text(source + "\n")
        rows = [subprocess.run([driver, "check", path, "--json"], capture_output=True)
                for driver in (seed, rebuilt)]
        if (any(row.returncode != 1 for row in rows) or rows[0].stdout != rows[1].stdout
                or json.loads(rows[0].stdout)["code"] != code):
            raise ValueError(f"expected matching {code} for {source}: {rows!r}")
    print(f"Layouts matched assembly for {len(programs)} record masks and {count} diagnostics")
