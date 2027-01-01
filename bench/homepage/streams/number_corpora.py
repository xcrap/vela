"""Four generated documents that hold almost nothing but numbers.

The homepage streams spell most numbers as short decimals. These cover the
other forms: doubles as Python and JavaScript print them, exponents over
nearly the whole range, records as scientific programs export them, and plain
integers. Everything comes from one 64-bit LCG and exact arithmetic, so the
files are the same on every machine. Only this generator is checked in. A
change that alters a file fails the hash check.
"""
import hashlib
import sys
from pathlib import Path

# File name, SHA-256 and passes per process, for roughly 40 MB of input.
NUMERIC = {
    "doubles.json": ("c667d6d52653a3728e6979b26b5f85293d074d4a4f607b04190e6ccd8d32fa20", 20),
    "exponents.json": ("0adb0f3b4956407e1a583f3b0d4f6987b51705a6692cb487388dbd89a909a2e4", 20),
    "science.json": ("85b212b0a498f37d3d371ecc2ab5f2af517b20553e53c3e4846c3592da5a80ab", 20),
    "integers.json": ("75ed9a1d7bc9686860ed07b6d111f9381deae732459d5773d34b78c467a8cd3e", 20),
}
SIZE = 2_000_000


class Source:
    """A 64-bit LCG. Only its high bits are used."""

    def __init__(self, seed):
        self.state = seed

    def bits(self, n):
        self.state = (self.state * 6364136223846793005 + 1442695040888963407) % (1 << 64)
        return self.state >> (64 - n)

    def below(self, n):
        return self.bits(32) * n >> 32

    def unit(self):
        """A multiple of 2^-53 in [0, 1), like random() in both languages."""
        return (self.bits(32) << 21 | self.bits(21)) / (1 << 53)


def javascript(value):
    """Spell a finite double as JavaScript does. Both languages choose the
    same shortest digits, but change to an exponent at different sizes."""
    if value == 0:
        return "0"
    sign = "-" if value < 0 else ""
    mantissa, _, power = f"{abs(value)!r}".partition("e")
    whole, _, fraction = mantissa.partition(".")
    digits = whole + fraction
    point = len(whole) + int(power or 0)
    point -= len(digits) - len(digits.lstrip("0"))
    digits = digits.strip("0")
    n = len(digits)
    if n <= point <= 21:
        return sign + digits + "0" * (point - n)
    if 0 < point <= 21:
        return sign + digits[:point] + "." + digits[point:]
    if -6 < point <= 0:
        return sign + "0." + "0" * -point + digits
    tail = "." + digits[1:] if n > 1 else ""
    return f"{sign}{digits[0]}{tail}e{'+' if point > 0 else '-'}{abs(point - 1)}"


def double(source):
    """Mostly fractions and measurements, sometimes products of the two."""
    kind = source.below(10)
    value = source.unit()
    if kind >= 4:
        value *= (360, 1000, 100000, 1e7, 1e-3, 1e12)[source.below(6)]
    if kind == 9:
        value *= source.unit() * source.unit()
    return -value if source.below(3) == 0 else value


def doubles(source):
    """Rows of eight, first as json.dumps writes them, then JSON.stringify."""
    def rows(spell, gap, limit):
        size, out = 0, []
        while size < limit:
            out.append("[" + gap.join(spell(double(source)) for _ in range(8)) + "]")
            size += len(out[-1]) + len(gap)
        return gap.join(out)

    return f'{{"python": [{rows(repr, ", ", SIZE // 2)}], "javascript":[{rows(javascript, ",", SIZE // 2)}]}}'


def exponents(source):
    """Shortest doubles with a uniform decimal exponent from -300 to 300."""
    size, out = 0, []
    while size < SIZE:
        digits = 10 ** 16 + source.bits(56) % (9 * 10 ** 16)
        value = float(f"{digits}e{source.below(601) - 300 - 16}")
        text = repr(-value if source.below(2) else value)
        if "e" not in text:
            text = f"{value:.16e}"
        out.append(text)
        size += len(text) + 1
    return "[" + ",".join(out) + "]"


def science(source):
    """Records with the formats of common exporters side by side."""
    size, out = 0, []
    while size < SIZE:
        s = source
        flux = (s.unit() + 0.1) * float(f"1e{s.below(40) - 30}")
        record = (f'{{"id":{len(out)},"time":{s.below(10 ** 9) / 1000:.3f},"ra":{s.unit() * 360!r},"dec":{s.unit() * 180 - 90!r},'
                  f'"flux":{flux:.6e},"error":{flux * s.unit():.3e},"mass":{(s.unit() + 0.1) * 1e30:.5g},'
                  f'"rate":{s.unit() * 1e-5!r},"counts":{s.below(10 ** (1 + s.below(9)))},"charge":{s.below(5) - 2},'
                  f'"position":[{s.unit() - 0.5:.8f},{s.unit() - 0.5:.8f},{s.unit() - 0.5:.8f}],'
                  f'"covariance":[{(s.unit() - 0.5) * 1e-8:.12E},{(s.unit() - 0.5) * 1e-12:.12E}]}}')
        out.append(record)
        size += len(record) + 2
    return "[" + ",\n".join(out) + "]\n"


def integers(source):
    """Every length from 1 to 19 digits equally often, a quarter negative."""
    size, out = 0, []
    while size < SIZE:
        low = 10 ** source.below(19)
        value = low + source.bits(64) % (9 * low)
        if low == 1 and source.below(10) == 0:
            value = 0
        out.append(str(-value if value and source.below(4) == 0 else value))
        size += len(out[-1]) + 1
    return "[" + ",".join(out) + "]"


def numeric(out):
    """Create or check the four documents. Return {name: passes}."""
    for seed, name in enumerate(NUMERIC):
        pin = NUMERIC[name][0]
        path = Path(out) / name
        if not path.exists():
            data = globals()[name.removesuffix(".json")](Source(20270101 + seed)).encode("ascii")
            found = hashlib.sha256(data).hexdigest()
            if found != pin:
                raise ValueError(f"generated {name} has SHA-256 {found}")
            with path.open("xb") as f:
                f.write(data)
        if hashlib.sha256(path.read_bytes()).hexdigest() != pin:
            raise ValueError(f"incorrect {name}, remove it and generate it again")
    return {name: passes for name, (_, passes) in NUMERIC.items()}


if __name__ == "__main__":
    print(numeric(sys.argv[1]))
