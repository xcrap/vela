// Direct AArch64 emitter. x0..x7 are arguments and instruction scratch,
// x16/x17 are reserved for spills, x18 belongs to the platform.
use crate::ir::{Inst::*, Op::*, Val::*, *};
use std::collections::BTreeMap;
use std::fmt::Write;

#[derive(Clone, Copy, Debug)]
enum Home {
    Cpu(u8),
    Fpu(u8),
    Stack(usize),
}

struct Frame {
    homes: Vec<Home>,
    saved: Vec<u8>,
    bytes: usize,
    base: usize,
    calls: bool,
}

mod registers;
use registers::allocate;

#[derive(Clone, Copy, PartialEq, Eq)]
enum Target {
    Darwin,
    Linux,
    Freestanding,
}

impl Target {
    fn symbol(self, name: &str) -> &str {
        if self != Self::Freestanding {
            return name;
        }
        // The hosted Linux driver protects every user name from libc, Darwin
        // only those that collide. The static ABI must be independent of the
        // host for definitions, direct calls and callback addresses.
        match name.strip_prefix("vx_user.").unwrap_or(name) {
            "start" => "vx_user.start", // _start belongs to the kernel entry.
            user => user,
        }
    }

    fn address(self, out: &mut String, d: u8, symbol: impl std::fmt::Display) {
        // Hosted Linux translates the runtime and program together in linux.rs.
        // Freestanding output goes straight to the ELF assembler on both hosts.
        if self == Self::Freestanding {
            writeln!(out, "    adrp x{d}, {symbol}\n    add x{d}, x{d}, :lo12:{symbol}").unwrap();
        } else {
            writeln!(out, "    adrp x{d}, {symbol}@PAGE\n    add x{d}, x{d}, {symbol}@PAGEOFF").unwrap();
        }
    }
}

struct Asm<'a> {
    out: &'a mut String,
    frame: Frame,
    id: usize,
    long_branches: bool,
    target: Target,
    data: &'a mut Vec<String>,
    traps: &'a mut BTreeMap<&'static str, usize>,
}
macro_rules! line { ($self:expr,$($arg:tt)*) => {writeln!($self.out,$($arg)*).unwrap()}; }
mod arguments;
mod guards;
mod arithmetic;
mod scaled_add;
mod rounded;
mod store_pair;
mod packed_rows;
mod repeat;
mod bytes;
mod vectors;

fn cond(op: Op) -> &'static str {
    match op {
        Eq => "eq",
        Ne => "ne",
        Gt => "hi",
        Ge => "hs",
        Lt => "lo",
        Le => "ls",
        SGt => "gt",
        SGe => "ge",
        SLt => "lt",
        SLe => "le",
        _ => unreachable!(),
    }
}
impl Asm<'_> {
    #[cfg(vela_bootstrap)]
    fn literal(&mut self, d: u8, n: u64) {
        extern "C" {
            #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_arm_literal")]
            fn vela_arm_literal(reg: u64, value: u64, out: *mut u8, capacity: usize) -> usize;
        }
        // At most four 30-byte lines, including the terminating newlines.
        let mut bytes = [0u8; 120];
        // SAFETY: the checked Vela emitter borrows this buffer only for the call.
        let used = unsafe { vela_arm_literal(d.into(), n, bytes.as_mut_ptr(), bytes.len()) };
        assert!((1..=bytes.len()).contains(&used));
        self.out.push_str(std::str::from_utf8(&bytes[..used]).expect("ASCII immediate"));
    }

    #[cfg(not(vela_bootstrap))]
    fn literal(&mut self, d: u8, n: u64) {
        if n <= 0xffff {
            line!(self, "    mov x{d}, #{n}");
            return;
        }
        if !n <= 0xffff {
            line!(self, "    movn x{d}, #{}", !n);
            return;
        }
        let mut op = "movz";
        for shift in [0, 16, 32, 48] {
            let part = (n >> shift) & 0xffff;
            if part != 0 {
                line!(self, "    {op} x{d}, #{part}, lsl #{shift}");
                op = "movk"
            }
        }
    }
    fn read(&mut self, v: Val, scratch: u8) -> u8 {
        match v {
            Imm(n) => {
                self.literal(scratch, n);
                scratch
            }
            Reg(r) => match self.frame.homes[r] {
                Home::Cpu(x) => x,
                Home::Fpu(x) => {
                    line!(self, "    fmov x{scratch}, d{x}");
                    scratch
                }
                Home::Stack(n) => {
                    line!(self, "    ldr x{scratch}, [sp, #{n}]");
                    scratch
                }
            },
        }
    }
    fn mov(&mut self, d: u8, v: Val) {
        let s = self.read(v, d);
        if d != s {
            line!(self, "    mov x{d}, x{s}")
        }
    }
    fn dst(&self, r: R) -> u8 {
        match self.frame.homes[r] {
            Home::Cpu(x) => x,
            Home::Fpu(_) | Home::Stack(_) => 16,
        }
    }
    fn write(&mut self, r: R, d: u8) {
        match self.frame.homes[r] {
            Home::Cpu(x) if x != d => line!(self, "    mov x{x}, x{d}"),
            Home::Fpu(x) => line!(self, "    fmov d{x}, x{d}"),
            Home::Stack(n) => line!(self, "    str x{d}, [sp, #{n}]"),
            _ => {}
        }
    }
    fn compare(&mut self, mut op: Op, mut a: Val, mut b: Val) -> &'static str {
        if matches!(a, Imm(_)) && matches!(b, Reg(_)) {
            op = op.reverse();
            std::mem::swap(&mut a, &mut b)
        }
        let x = self.read(a, 0);
        match b {
            Imm(n @ 0..=4095) => line!(self, "    cmp x{x}, #{n}"),
            Imm(n) if n < 1 << 24 && n & 4095 == 0 => {
                line!(self, "    cmp x{x}, #{}, lsl #12", n >> 12)
            }
            _ => {
                let y = self.read(b, 1);
                line!(self, "    cmp x{x}, x{y}")
            }
        }
        cond(op)
    }
    fn branch(&mut self, op: Op, a: Val, b: Val, label: &str, far: bool) {
        if far {
            self.branch_near(op.invert(), a, b, "1f");
            line!(self, "    b {label}\n1:");
        } else {
            self.branch_near(op, a, b, label)
        }
    }
    fn branch_near(&mut self, op: Op, a: Val, b: Val, label: &str) {
        if let (Imm(x), Imm(y)) = (a, b) {
            if op.fold(x, y) != 0 {
                line!(self, "    b {label}")
            }
        } else if b == Imm(0) && matches!(op, Eq | Ne) {
            let r = self.read(a, 0);
            let name = if op == Eq { "cbz" } else { "cbnz" };
            line!(self, "    {name} x{r}, {label}");
        } else {
            let cc = self.compare(op, a, b);
            line!(self, "    b.{cc} {label}");
        }
    }
    fn data(&mut self, d: u8, s: &str) {
        let id = self.data.len();
        self.data.push(s.into());
        self.target.address(self.out, d, format_args!("Lstr{id}"));
    }
    fn emit(&mut self, inst: &Inst, last: bool) {
        let id = self.id;
        match *inst {
            Arg(r, i) => self.incoming(r, i),
            Literal(r, ref s) => {
                let d = self.dst(r);
                self.data(d, s);
                self.write(r, d)
            }
            Length(r, a) => {
                let x = self.read(a, 0);
                let d = self.dst(r);
                line!(self, "    ldur x{d}, [x{x}, #-8]");
                self.write(r, d)
            }
            FunctionAddress(r, ref name) => {
                let d = self.dst(r);
                let symbol = crate::runtime::symbol(name);
                self.target.address(self.out, d, format_args!("_{}", self.target.symbol(&symbol)));
                self.write(r, d);
            }
            Invoke(ref dest, _, ref args) | Indirect(ref dest, _, ref args) => {
                self.arguments(args);
                match inst {
                    Invoke(_, name, _) => line!(self, "    bl _{}", self.target.symbol(name)),
                    Indirect(_, target, _) => {
                        let x = self.read(*target, 16);
                        line!(self, "    blr x{x}");
                    }
                    _ => unreachable!(),
                }
                // Invoke endpoints use nonvolatile homes, so collecting
                // x0..x7 cannot overwrite a ninth result word in x8.
                debug_assert!(dest.len() <= 9);
                for (i, &r) in dest.iter().enumerate() {
                    debug_assert!(!matches!(self.frame.homes[r], Home::Cpu(8)));
                    self.write(r, i as u8)
                }
            }
            Yield(ref values) => {
                // x0..x7 are never homes. Write x8 last, after reading any
                // payload register that the allocator may have put there.
                debug_assert!(values.len() <= 9);
                for (i, v) in values.iter().enumerate() {
                    self.mov(i as u8, *v)
                }
                if !last {
                    line!(self, "    b Lret{id}")
                }
            }
            Copy(r, v) => {
                let d = self.dst(r);
                self.mov(d, v);
                self.write(r, d)
            }
            Bin(r, op, a, b) => self.alu(r, op, a, b),
            FloatPair(op) => self.float_pair(op),
            FloatBin(r, op, a, b) => self.float_alu(r, op, a, b),
            Sqrt(r, value) => self.sqrt(r, value),
            Popcount(r, value) => self.popcount(r, value),
            FloatRepeat { local, steps, len, words, ref body, end, .. } => {
                self.float_repeat(local, steps, len, words, body, end);
            }
            SweepRows { base, len, rows, steps, fields, cursor, ref body, end } => {
                self.sweep_rows(base, len, rows, steps, fields, cursor, body, end)
            }
            PackedRows(cursor, count, fields, ref body, end) => {
                self.packed_rows(cursor, count, fields, body, end)
            }
            CountBytes(r, base, len, mask, target, equal) => {
                self.count_bytes(r, base, len, mask, target, equal)
            }
            Convert(r, op, a) => self.convert(r, op, a),
            // An index scaled by 2^k needs no multiply or materialized scale.
            Madd(r, a @ Reg(_), Imm(scale), c) | Madd(r, Imm(scale), a @ Reg(_), c)
                if scale.is_power_of_two() =>
            {
                let d = self.dst(r);
                let x = self.read(a, 0);
                let shift = scale.trailing_zeros();
                if let Imm(offset @ 0..=4095) = c {
                    line!(self, "    lsl x{d}, x{x}, #{shift}");
                    if offset != 0 {
                        line!(self, "    add x{d}, x{d}, #{offset}");
                    }
                } else {
                    let z = self.read(c, 2);
                    line!(self, "    add x{d}, x{z}, x{x}, lsl #{shift}");
                }
                self.write(r, d)
            }
            Madd(r, a, b, c) => {
                let d = self.dst(r);
                let x = self.read(a, 0);
                let y = self.read(b, 1);
                let z = self.read(c, 2);
                line!(self, "    madd x{d}, x{x}, x{y}, x{z}");
                self.write(r, d)
            }
            Select(r, op, a, b, t, f) | SelectInc(r, op, a, b, t, f) => {
                let d = self.dst(r);
                let cc = self.compare(op, a, b);
                let yes = self.read(t, 2);
                let no = self.read(f, 3);
                let opcode = if matches!(inst, SelectInc(..)) {
                    "csinc"
                } else {
                    "csel"
                };
                line!(self, "    {opcode} x{d}, x{yes}, x{no}, {cc}");
                self.write(r, d)
            }
            Mark(l) => line!(self, "L{id}_{l}:"),
            Jump(l) => line!(self, "    b L{id}_{l}"),
            Branch(op, a, b, l) => self.branch(op, a, b, &format!("L{id}_{l}"), self.long_branches),
            Guard(op, a, b, msg) => {
                let next = self.traps.len();
                let l = *self.traps.entry(msg).or_insert(next);
                self.branch(op, a, b, &format!("Ltrap{l}"), self.far_traps());
            }
            Push(ptr, value, stride) => self.vector_push(ptr, value, stride),
            Pop(r, ptr, stride) => self.vector_pop(r, ptr, stride),
            Address(r, n) => {
                let d = self.dst(r);
                let offset = self.frame.base + n;
                if offset <= 4095 {
                    line!(self, "    add x{d}, sp, #{offset}")
                } else {
                    self.literal(0, offset as u64);
                    line!(self, "    add x{d}, sp, x0")
                }
                self.write(r, d)
            }
            Load(r, base, i) | LoadWord(r, base, i) => {
                let d = self.dst(r);
                let x = self.read(base, 0);
                if let (LoadWord(..), Imm(k @ 0..=4095)) = (inst, i) {
                    if let Home::Fpu(fp) = self.frame.homes[r] {
                        line!(self, "    ldr d{fp}, [x{x}, #{}]", k * 8);
                    } else {
                        line!(self, "    ldr x{d}, [x{x}, #{}]", k * 8);
                        self.write(r, d);
                    }
                    return;
                }
                let y = self.read(i, 1);
                if matches!(inst, LoadWord(..)) {
                    if let Home::Fpu(fp) = self.frame.homes[r] {
                        line!(self, "    ldr d{fp}, [x{x}, x{y}, lsl #3]");
                        return;
                    }
                    line!(self, "    ldr x{d}, [x{x}, x{y}, lsl #3]");
                } else {
                    line!(self, "    ldrb w{d}, [x{x}, x{y}]");
                }
                self.write(r, d)
            }
            Store(base, i, v) | StoreWord(base, i, v) => {
                let x = self.read(base, 0);
                if let (StoreWord(..), Imm(k @ 0..=4095)) = (inst, i) {
                    if let Reg(r) = v {
                        if let Home::Fpu(fp) = self.frame.homes[r] {
                            line!(self, "    str d{fp}, [x{x}, #{}]", k * 8);
                            return;
                        }
                    }
                    let z = self.read(v, 2);
                    line!(self, "    str x{z}, [x{x}, #{}]", k * 8);
                    return;
                }
                let y = self.read(i, 1);
                if let StoreWord(_, _, Reg(r)) = *inst {
                    if let Home::Fpu(fp) = self.frame.homes[r] {
                        line!(self, "    str d{fp}, [x{x}, x{y}, lsl #3]");
                        return;
                    }
                }
                let z = self.read(v, 2);
                if matches!(inst, StoreWord(..)) {
                    line!(self, "    str x{z}, [x{x}, x{y}, lsl #3]")
                } else {
                    line!(self, "    strb w{z}, [x{x}, x{y}]")
                }
            }
            Zero(base, n) if n <= 64 && n % 8 == 0 => {
                let x = self.read(base, 0);
                for i in 0..n / 16 {
                    line!(self, "    stp xzr, xzr, [x{x}, #{}]", i * 16);
                }
                if n % 16 != 0 {
                    line!(self, "    str xzr, [x{x}, #{}]", n - 8);
                }
            }
            Zero(base, n) => {
                self.mov(0, base);
                self.literal(1, n as u64);
                line!(self, "    bl _bzero")
            }
            Call(dst, ref name, ref args) => {
                self.arguments(args);
                line!(self, "    bl _{}", self.target.symbol(name));
                if let Some(r) = dst {
                    self.write(r, 0)
                }
            }
            Text(ref s) => {
                self.data(0, s);
                line!(self, "    bl _puts")
            }
            Print(v, true) => {
                self.data(0, "true");
                self.data(1, "false");
                let r = self.read(v, 2);
                line!(self, "    cmp x{r}, #0");
                line!(self, "    csel x0, x0, x1, ne");
                line!(self, "    bl _puts")
            }
            Print(v, false) | PrintNumber(v, _) => {
                let x = self.read(v, 0);
                if self.target != Target::Darwin {
                    // AAPCS64 variadics consume GP and FP argument registers.
                    if matches!(inst, PrintNumber(_, "%.17g\n")) {
                        line!(self, "    fmov d0, x{x}")
                    } else {
                        line!(self, "    mov x1, x{x}")
                    }
                } else {
                    line!(self, "    str x{x}, [sp]");
                }
                self.data(
                    0,
                    if let PrintNumber(_, fmt) = inst {
                        fmt
                    } else {
                        "%llu\n"
                    },
                );
                line!(self, "    bl _printf")
            }
            Return(v) => {
                self.mov(0, v.unwrap_or(Imm(0)));
                if !last {
                    line!(self, "    b Lret{id}")
                }
            }
        }
    }
    fn function(&mut self, f: &Function, export: bool) {
        let id = self.id;
        let name = self.target.symbol(&f.name);
        if self.target == Target::Freestanding {
            line!(self, ".section .text._{name},\"ax\",@progbits");
        }
        if export { line!(self, "\n.globl _{name}"); }
        line!(self, "\n.p2align 4\n_{name}:");
        if self.frame.calls {
            line!(self, "    stp x29, x30, [sp, #-16]!\n    mov x29, sp")
        }
        for pair in self.frame.saved.chunks(2) {
            let x = pair[0];
            let y = pair.get(1).map(|r| format!("x{r}")).unwrap_or("xzr".into());
            line!(self, "    stp x{x}, {y}, [sp, #-16]!");
        }
        let mut size = self.frame.bytes;
        while size >= 4096 {
            line!(self, "    sub sp, sp, #1, lsl #12\n    str xzr, [sp]");
            size -= 4096;
        }
        if size != 0 {
            line!(self, "    sub sp, sp, #{size}")
        }
        let mut refs = vec![0; f.regs];
        for op in &f.code {
            op.visit(|r| refs[r] += 1);
        }
        let mut i = 0;
        while i < f.code.len() {
            if self.masked_guard(&f.code[i..], &refs) || self.shifted_alu(&f.code[i..], &refs) {
                i += 2;
                continue;
            }
            if self.store_pair(&f.code[i..])
                || self.add_quotient(&f.code[i..])
                || self.scaled_add(&f.code[i..], &refs)
            {
                i += 2;
                continue;
            }
            // The first select leaves flags untouched. When its destination
            // cannot change the comparison, both can consume the same flags.
            if let [SelectInc(r, _, Reg(x), Reg(y), ..), Select(dst, op, Reg(a), Reg(b), t, fallback), ..] = &f.code[i..] {
                if r != x && r != y && x == a && y == b {
                    self.emit(&f.code[i], false);
                    let d = self.dst(*dst);
                    let yes = self.read(*t, 2);
                    let no = self.read(*fallback, 3);
                    line!(self, "    csel x{d}, x{yes}, x{no}, {}", cond(*op));
                    self.write(*dst, d);
                    i += 2;
                    continue;
                }
            }
            if !self.far_traps() && self.adjacent_words(&f.code[i..]).is_some() {
                i += 6;
                continue;
            }
            if let [Bin(r, Sub, Reg(src), Imm(1)), Branch(Ne, Reg(test), Imm(0), to), ..] =
                &f.code[i..]
            {
                if r == src && r == test && !self.long_branches {
                    let x = self.read(Reg(*src), 0);
                    let d = self.dst(*r);
                    line!(self, "    subs x{d}, x{x}, #1");
                    self.write(*r, d);
                    line!(self, "    b.ne L{id}_{to}");
                    i += 2;
                    continue;
                }
            }
            self.emit(&f.code[i], i + 1 == f.code.len());
            i += 1;
        }
        line!(self, "Lret{id}:");
        if size != 0 {
            line!(self, "    add sp, sp, #{size}")
        }
        if self.frame.bytes >= 4096 {
            line!(
                self,
                "    add sp, sp, #{}, lsl #12",
                self.frame.bytes / 4096
            )
        }
        for pair in self.frame.saved.chunks(2).rev() {
            let x = pair[0];
            let y = pair.get(1).map(|r| format!("x{r}")).unwrap_or("xzr".into());
            line!(self, "    ldp x{x}, {y}, [sp], #16")
        }
        if self.frame.calls {
            line!(self, "    ldp x29, x30, [sp], #16")
        }
        line!(self, "    ret")
    }
}

pub fn generate(functions: &[Function], linux: bool) -> Result<String, String> {
    generate_for(functions, if linux { Target::Linux } else { Target::Darwin })
}

pub fn generate_freestanding(functions: &[Function]) -> Result<String, String> {
    generate_for(functions, Target::Freestanding)
}

fn generate_for(functions: &[Function], target: Target) -> Result<String, String> {
    // A large source module can still produce short jumps. Size the actual
    // text before adding constant data and the runtime, which are outside
    // the span of every conditional branch emitted by the compiler.
    generate_with_branches(functions, target, functions.iter().any(|f| f.code.len() > 4096))
}

fn generate_with_branches(functions: &[Function], target: Target, long_branches: bool) -> Result<String, String> {
    let bare = target == Target::Freestanding;
    let instructions = functions.iter().map(|f| f.code.len()).sum::<usize>();
    let mut out = String::with_capacity(instructions.saturating_mul(48).min(1 << 24));
    out.push_str(".text\n");
    let mut data = Vec::new();
    let mut traps = BTreeMap::new();
    #[cfg(not(target_os = "linux"))]
    let transport = target == Target::Darwin && crate::runtime::needs_transport(functions);
    #[cfg(target_os = "linux")]
    let transport = false;
    for (id, f) in functions.iter().enumerate() {
        Asm {
            out: &mut out,
            frame: allocate(f)?,
            id,
            long_branches,
            target,
            data: &mut data,
            traps: &mut traps,
        }
        .function(f, !transport || f.name == "main");
    }
    for (message, id) in traps {
        let s = data.len();
        let text = format!("runtime error: {message}\n");
        if bare {
            writeln!(out, ".section .text.Ltrap{id},\"ax\",@progbits\n.p2align 2").unwrap();
        }
        writeln!(out, "Ltrap{id}:\n    mov x0, #2").unwrap();
        target.address(&mut out, 1, format_args!("Lstr{s}"));
        writeln!(out, "    mov x2, #{}\n    bl _write\n    mov x0, #70\n    bl _exit\n    brk #0", text.len()).unwrap();
        data.push(text);
    }
    // Each line emits at most one word, except .p2align 4 before each
    // function, which pads by up to three words. Signed imm19 spans ±1 MiB.
    // Byte length is a cheap upper bound on lines for small programs.
    if !long_branches && out.len() + 2 * functions.len() >= (1 << 18)
        && out.lines().count() + 2 * functions.len() >= (1 << 18) {
        return generate_with_branches(functions, target, true);
    }
    if !bare && (target == Target::Linux || functions.iter().any(|f| {
        f.code.iter().any(|i| {
            matches!(i, Push(..))
                || matches!(i,Call(_,name,_) | Invoke(_,name,_) if name.starts_with("vx_"))
        })
    })) {
        out.push_str(include_str!("runtime.s"));
        out.push_str(include_str!("decimal.s"));
        if functions.iter().flat_map(|f| &f.code).any(|i| {
            matches!(i,Call(_, name, _) if matches!(name.as_str(), "vx_i64_text" | "vx_f64_text"))
        }) {
            out.push_str(include_str!("numbers.s"));
        }
    }
    if !data.is_empty() {
        if !bare {
            out.push_str("\n.section __TEXT,__const\n");
        }
        for (i, s) in data.iter().enumerate() {
            if bare {
                writeln!(out, ".section .rodata.Lstr{i},\"a\",@progbits").unwrap();
            }
            writeln!(out, ".p2align 3\n    .quad 0, {}\nLstr{i}:", s.len()).unwrap();
            for chunk in s.as_bytes().chunks(24) {
                out.push_str("    .byte ");
                for b in chunk {
                    write!(out, "{b},").unwrap()
                }
                out.pop();
                out.push('\n');
            }
            out.push_str("    .byte 0\n");
        }
    }
    if bare {
        out.push_str(".section .note.GNU-stack,\"\",@progbits\n");
    }
    Ok(out)
}
