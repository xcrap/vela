"""Show which registers of an Apple Silicon kernel are still needed at a label.

    cd packages/vela-json/tests
    python3 live_registers.py ../src/arm64/value.s .Njson_value_refill --exit .Njson_value_bad

For a function inside a kernel this lists, after each call of it, the registers
that may be read before they are written. The function itself writes those under
"changed", so each of them must be set on purpose or saved and restored. For
any other label it lists what is needed there. --exit names a label from which
the kernel only returns to its caller. Without it a few more registers appear.

It reads the machine code and follows every branch, also where a condition
rules that out. So it can name a register too many: look at the code that reads
it. It does not follow memory, so check the slots of the frame by hand. A call
into another file counts as reading x0 to x7.
"""
import argparse
from pathlib import Path
import re
import subprocess
import tempfile

SETS = set("""add sub and bic orr orn eor eon mov movz movn lsl lsr asr ror lslv lsrv asrv rorv ubfm sbfm extr madd msub umulh smulh
umaddl umsubl smaddl udiv sdiv clz cls rbit rev rev16 rev32 adr adrp ldr ldrb ldrh ldrsb ldrsh ldrsw ldur ldurb ldurh ldp cnt
fmov dup umov smov movi mvni not neg abs cmeq cmhi cmhs cmgt cmge cmlt cmle cmtst shl ushr sshr ushl sshl shrn rshrn xtn uqxtn sqxtn sqxtun
uxtl ushll sshll uaddl uaddw usubl umull smull pmull pmull2 mul addp addv uaddlv uaddlp saddlp umaxv uminv smaxv sminv umax umin smax smin
umaxp uminp uzp1 uzp2 zip1 zip2 trn1 trn2 ext tbl rev64 ld1 ld1r ld2 ld3 ld4 scvtf ucvtf fcvtzu fcvtzs fadd fsub fmul fdiv fneg fabs
uhadd ubfx ubfiz sbfx sbfiz fmadd fmsub fnmadd fnmsub facge facgt fcmeq fcmge fcmgt umull2 smull2 uaddl2 uaddw2 usubl2 ushll2 sshll2 uxtl2""".split())
FLAGS = {"adds", "subs", "ands", "bics"}                       # also set the flags
CHOOSE = {"csel", "csinc", "csinv", "csneg", "fcsel", "adc", "sbc"}  # also read them
KEEPS = set("""movk bfm bfi bfxil ins sri sli bsl bit bif tbx mla mls umlal umlal2 smlal smlal2 uadalp sadalp usra ssra fmla fmls udot sdot
xtn2 shrn2 rshrn2 uqxtn2 sqxtn2 sqxtun2""".split())            # read their target
SAVED = {f"x{k}" for k in range(19, 30)} | {f"v{k}" for k in range(8, 16)} | {"sp"}


class Kernel:
    def __init__(self, path, exits=()):
        macros = path.parent / "macros.s"
        text = (macros.read_text() if macros != path and macros.exists() else "") + "\n.text\n" + path.read_text()
        with tempfile.TemporaryDirectory() as work:
            source, output = Path(work) / "kernel.s", Path(work) / "kernel.o"
            source.write_text(text)
            subprocess.run(["clang", "-target", "aarch64-linux-gnu", "-march=armv8.2-a+crypto+crc+dotprod", "-c", source, "-o", output], check=True)
            listing = subprocess.check_output(["xcrun", "llvm-objdump", "-dr", "--no-show-raw-insn", "-M", "no-aliases",
                                               "-j", ".text", output], text=True)
        self.code, self.labels, outside = {}, {}, set()
        for line in listing.splitlines():
            if m := re.match(r"([0-9a-f]+) <(.+)>:$", line):
                self.labels[m[2]] = int(m[1], 16)
            elif m := re.match(r"\s*([0-9a-f]+):\s+R_AARCH64_(JUMP26|CALL26|CONDBR19|TSTBR14)", line):
                outside.add(int(m[1], 16))
            elif "R_AARCH64" not in line and ".word" not in line and (m := re.match(r"\s*([0-9a-f]+):\s+(\S+)\s*(.*)$", line)):
                self.code[int(m[1], 16)] = (m[2], re.sub(r"\s*(//|<).*", "", m[3]).strip())
        self.exits = {self.label(name) for name in exits}
        self.steps = {at: self.step(at, at in outside) for at in self.code}
        for at, step in self.steps.items():
            if missing := [to for to in step[2] if to not in self.code]:
                raise SystemExit(f"{self.place(at)} goes on at {missing[0]:#x}, which is no instruction")
        self.calls = {at: step[3] for at, step in self.steps.items() if self.code[at][0] == "bl"}
        self.solve()

    def label(self, name):
        if name not in self.labels:
            raise SystemExit(f"no label {name}. There are: {' '.join(sorted(self.labels))}")
        return self.labels[name]

    def step(self, at, outside):
        """Return what an instruction writes and reads, where it goes on and what it calls."""
        op, text = self.code[at]
        parts = re.split(r",\s*(?![^\[]*\])(?![^{]*\})", text) if text else []
        names = lambda t: {("v" if k in "vqdsbh" else "x") + n for k, n in re.findall(r"\b([xwvqdsbh])(\d+)\b", t)} | set(re.findall(r"\bsp\b", t))
        target = lambda t: None if outside else int(t, 16)
        after = [at + 4]
        if op == "hint":                   # nop and the like
            return set(), set(), after, None
        if op in ("ret", "brk", "udf"):
            return set(), set(), [], None
        if op == "bl":                     # the callee may read every argument
            return {"x30"}, {f"x{k}" for k in range(8)} if outside else set(), after, target(text)
        if op == "br":                     # to any label
            return set(), names(text), sorted(set(self.labels.values()) & set(self.code)), None
        if op == "b" or op.startswith("b."):
            to = target(text)              # a tail call passes its arguments and the saved registers on
            reads = ({"nzcv"} if op != "b" else set()) | ({f"x{k}" for k in range(8)} | SAVED | {"x30"} if outside else set())
            return set(), reads, ([] if outside else [to]) + (after if op != "b" else []), None
        if op in ("cbz", "cbnz", "tbz", "tbnz"):
            reads = {f"x{k}" for k in range(8)} | SAVED | {"x30"} if outside else set()
            return set(), names(parts[0]) | reads, ([] if outside else [int(parts[-1], 16)]) + after, None
        moved = names(re.search(r"\[(\w+)", text)[1]) if re.search(r"\]!|\],", text) else set()
        if op in ("str", "strb", "strh", "stp", "stur", "sturb", "sturh", "st1", "st2"):
            return moved, names(text), after, None
        if op in ("ccmp", "ccmn", "fcmp"):
            return {"nzcv"}, names(text) | ({"nzcv"} if op != "fcmp" else set()), after, None
        if op not in SETS | FLAGS | CHOOSE | KEEPS:
            raise SystemExit(f"{at:#x}: add {op} {text} to the instructions of live_registers.py")
        count = 2 if op == "ldp" else 1
        writes = set().union(*map(names, parts[:count])) | moved
        reads = set().union(set(), *map(names, parts[count:]))
        part = re.search(r"\.[bhsd]\[\d+\]", parts[0]) or op in ("orr", "bic") and parts[0][0] == "v" and parts[1][0] == "#"
        if op in KEEPS or part:
            reads |= names(parts[0])
        if op in FLAGS:
            writes.add("nzcv")
        if op in CHOOSE:
            reads.add("nzcv")
        return writes, reads, after, None

    def reach(self, start):
        """The instructions of a function inside the kernel."""
        seen, todo = set(), [start]
        while todo:
            at = todo.pop()
            if at not in seen and at in self.code and at not in self.exits:
                seen.add(at)
                todo += self.steps[at][2]
        return seen

    def solve(self):
        """Go backwards until the needed registers of each instruction stay the same."""
        back = {at: set() for at in self.code}   # a return inside the kernel goes on after each call
        for entry in set(self.calls.values()) - {None}:
            for at in self.reach(entry):
                if self.code[at][0] == "ret":
                    back[at] |= {call + 4 for call, to in self.calls.items() if to == entry}
        self.live = {at: set() for at in self.code}
        changed = True
        while changed:
            changed = False
            for at in sorted(self.code, reverse=True):
                writes, reads, after, callee = self.steps[at]
                need = set().union(set(), *(self.live.get(to, set()) for to in after))
                if self.code[at][0] == "ret":
                    need = set().union({"x30"}, *(self.live[to] for to in back[at])) if back[at] else {"x0", "x30"} | SAVED
                if callee is not None:
                    need |= self.live[callee]
                need = need - writes | reads
                if need != self.live[at]:
                    self.live[at], changed = need, True

    def place(self, at):
        name = max((n for n in self.labels if self.labels[n] <= at), key=self.labels.get)
        return f"{name}+{at - self.labels[name]}"


def show(registers):
    return " ".join(sorted(registers, key=lambda r: (r[0], int(r[1:]) if r[1:].isdigit() else 99))) or "none"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("file", type=Path)
    parser.add_argument("label")
    parser.add_argument("--exit", action="append", default=[], metavar="LABEL")
    args = parser.parse_args()
    kernel = Kernel(args.file.resolve(), args.exit)
    start = kernel.label(args.label)
    calls = [at for at, to in kernel.calls.items() if to == start]
    print("needed at", args.label + ":", show(kernel.live[start]))
    if calls:
        written = set().union(*(kernel.steps[at][0] for at in kernel.reach(start)))
        for at in calls:
            need = kernel.live[at + 4]
            print(f"after {kernel.place(at)}: changed {show(need & written)} | not written {show(need - written)}")
