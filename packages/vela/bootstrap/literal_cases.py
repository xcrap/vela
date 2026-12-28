"""Feed the same literal spellings to the seed and stage 1 parser hosts."""


def spellings():
    for value in (0, 9, 15, 16, 2**63, 2**64 - 1, 2**64, 2**64 + 1):
        yield str(value)
        yield f"{value:_}"
        yield f"0X{value:_X}"
        yield f"0x{value:x}"
    # Overflow must still win when a *later* integer digit is invalid.
    # A decimal point or exponent switches the entire token to floating point.
    yield from (
        "0x", "0x_", "0x_1", "0x1_", "0xe_E", "0XG", "0xF__F", "1__2",
        "1_", "1z", "18_446_744_073_709_551_616z", "0x10000000000000000_",
        "18446744073709551616.0", "18446744073709551616e-21", "1_e2", "1e_1",
        "1.0_e1", "1.0e+_1", "1_2.3_4E-5_6", "5e-324", "1e309", "1e1_2_",
        "0" * 2048 + "1", "0x" + "0" * 2048 + "E",
    )
    for n in range(256):
        yield f"'\\x{n:02x}'"
        yield f"'\\x{n:02X}'"
    for payload in ("", " ", "~", "\t", "ab", "ç", "🌊", r"\x", r"\x1",
                    r"\x010", r"\xG1", r"\0", r"\n", r"\r", r"\t", r"\\",
                    r"\'", r'\"', r"\?", r"\ç"):
        yield "'" + payload + "'"
    for payload in ("", "São 🌊", r'\\\"\r\n\t', r'ç\n🌊\q', r"\0", r"\'",
                    r"\x00", r"\é", r"\nç🌊" * 512, r"\t\\" * 128 + r"\?"):
        yield '"' + payload + '"'


def sources():
    for spelling in spellings():
        yield 'fn f() { label = "São"\n return ' + spelling + " }"
