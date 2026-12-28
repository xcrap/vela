"""Check stage-1 numeric rules through the real lowering and diagnostic paths."""
import json
import subprocess


def programs():
    # Keep both operands dynamic to compare signed instructions, register
    # conversions and the actual guard sequences, including the f64 sign mask.
    comparisons = ("==", "!=", "<", "<=", ">", ">=")
    arithmetic = ("+", "-", "*", "/")
    integers = ("%", "<<", ">>", "&", "|", "^")
    for kind in ("i64", "f64"):
        operators = arithmetic + comparisons + (integers if kind == "i64" else ())
        for index, op in enumerate(operators):
            rhs = "u64" if op in ("<<", ">>") else kind
            result = "bool" if op in comparisons else kind
            yield f"fn op{kind}{index}(x: {kind}, y: {rhs}) -> {result} {{ return x {op} y }}"
    for kind, op in (("i64", "-"), ("f64", "-"), ("u64", "~"), ("i64", "~"), ("bool", "!")):
        yield f"fn unary{kind}{ord(op)}(x: {kind}) -> {kind} {{ return {op}x }}"
    for source in ("i64", "u64", "f64"):
        for target in ("i64", "u64", "f64"):
            yield f"fn cast{source}{target}(x: {source}) -> {target} {{ return {target}(x) }}"

    # Saturation, rounding, negative zero and NaN must match the seed at
    # compile time as well. Check both branches of the literal boundary.
    limits = ("-9223372036854775808", "18446744073709551615", "9007199254740993",
              "-9007199254740993", "-0.0", "1.5", "-3.75", "1.0e300", "-1.0e300",
              "fromBits(1)", "fromBits(0x7ff0000000000000)", "fromBits(0xfff8000000000034)")
    for index, value in enumerate(limits):
        for target in ("i64", "u64", "f64"):
            yield f"fn constant{index}{target}() -> {target} {{ return {target}({value}) }}"
    yield "fn maximum() -> i64 { return 9223372036854775807 }"
    yield "fn minimum() -> i64 { return -9223372036854775808 }"
    yield "fn overflow() -> i64 { return -9223372036854775808 / -1 }"


def errors():
    for expr in ("-9223372036854775809", "-1 + 9223372036854775808"):
        yield expr, "integer_overflow"
    for expr in ("-1 / 0", "-1 % 0", "-1.0 / 0.0", "1.0 / -0.0"):
        yield expr, "invalid_constant"
    for op in ("%", "<<", ">>", "&", "|", "^"):
        # The operator error has priority over the invalid RHS.
        yield f"1.0 {op} (1 / 0)", "operator"
    for expr in ("-1 + false", "-1 >> -1", "-1 << 1.0", "1.0 / 0", "~1.0",
                 "!1", "-false", 'i64("1")', "u64(true)", "f64(false)"):
        yield expr, "type_mismatch"
    yield "-u64(1)", "unsigned_negation"
    yield "i64(1 / 0, 0)", "arity"
    yield "f64()", "arity"


def check(folder, seed, rebuilt):
    path = folder / "numbers.vel"
    functions = list(programs())
    path.write_text("\n".join(functions) + "\n")

    def assembly(driver):
        out = path.with_suffix(".s")
        subprocess.run([driver, "asm", path, "-o", out], check=True)
        return out.read_bytes()

    if assembly(seed) != assembly(rebuilt):
        raise ValueError("numeric lowering changed generated assembly")
    for count, (expr, code) in enumerate(errors(), 1):
        path.write_text(f'fn main() {{\n    print("π" + text({expr}))\n}}\n')
        rows = [subprocess.run([driver, "check", path, "--json"], capture_output=True)
                for driver in (seed, rebuilt)]
        if (any(row.returncode != 1 for row in rows) or rows[0].stdout != rows[1].stdout
                or json.loads(rows[0].stdout)["code"] != code):
            raise ValueError(f"expected matching {code} for {expr}: {rows!r}")
    print(f"Numeric rules matched assembly for {len(functions)} functions and {count} diagnostics")
