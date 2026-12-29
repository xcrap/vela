// A register holds one machine word. Buffers lower to two words, a base and length.
pub type R = usize;
pub type Label = usize;
// x0..x7, then eight-byte slots at the caller's SP. Each stacked
// argument may also need a spill slot in that frame. Keep the two
// areas together within the scaled 12-bit load/store addressing range.
pub const ARG_REGS: usize = 8;
pub const MAX_ARG_WORDS: usize = (1 << 12) / 2;
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Val {
    Reg(R),
    Imm(u64),
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Op {
    Add,
    Sub,
    Mul,
    Div,
    Rem,
    SDiv,
    SRem,
    Shl,
    Shr,
    AShr,
    And,
    Or,
    Xor,
    Eq,
    Ne,
    Lt,
    Le,
    Gt,
    Ge,
    SLt,
    SLe,
    SGt,
    SGe,
}
use Op::*;
#[cfg(not(vela_bootstrap))]
impl Op {
    pub fn comparison(self) -> bool {
        matches!(self, Eq | Ne | Lt | Le | Gt | Ge | SLt | SLe | SGt | SGe)
    }
    pub fn invert(self) -> Self {
        match self {
            Eq => Ne,
            Ne => Eq,
            Lt => Ge,
            Le => Gt,
            Gt => Le,
            Ge => Lt,
            SLt => SGe,
            SLe => SGt,
            SGt => SLe,
            SGe => SLt,
            _ => unreachable!(),
        }
    }
    pub fn reverse(self) -> Self {
        match self {
            Lt => Gt,
            Le => Ge,
            Gt => Lt,
            Ge => Le,
            SLt => SGt,
            SLe => SGe,
            SGt => SLt,
            SGe => SLe,
            _ => self,
        }
    }
    pub fn fold(self, a: u64, b: u64) -> u64 {
        match self {
            Add => a.wrapping_add(b),
            Sub => a.wrapping_sub(b),
            Mul => a.wrapping_mul(b),
            Div => a / b,
            Rem => a % b,
            SDiv => (a as i64).wrapping_div(b as i64) as u64,
            SRem => (a as i64).wrapping_rem(b as i64) as u64,
            Shl => a.wrapping_shl(b as u32),
            Shr => a.wrapping_shr(b as u32),
            AShr => (a as i64).wrapping_shr(b as u32) as u64,
            And => a & b,
            Or => a | b,
            Xor => a ^ b,
            Eq => (a == b) as u64,
            Ne => (a != b) as u64,
            Lt => (a < b) as u64,
            Le => (a <= b) as u64,
            Gt => (a > b) as u64,
            Ge => (a >= b) as u64,
            SLt => ((a as i64) < b as i64) as u64,
            SLe => ((a as i64) <= b as i64) as u64,
            SGt => ((a as i64) > b as i64) as u64,
            SGe => ((a as i64) >= b as i64) as u64,
        }
    }
}

#[cfg(vela_bootstrap)]
extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_op_comparison")]
    fn vela_op_comparison(op: u64) -> u64;
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_op_invert")]
    fn vela_op_invert(op: u64) -> u64;
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_fold_integer")]
    fn vela_fold_integer(op: u64, a: u64, b: u64) -> u64;
}

#[cfg(vela_bootstrap)]
impl Op {
    // Shared by bootstrap/integers.vel and bootstrap/numbers.vel. Keep the
    // ABI independent of Rust's enum representation and new variants explicit.
    pub(crate) fn bootstrap_tag(self) -> u64 {
        match self {
            Add => 0,
            Sub => 1,
            Mul => 2,
            Div => 3,
            Rem => 4,
            SDiv => 5,
            SRem => 6,
            Shl => 7,
            Shr => 8,
            AShr => 9,
            And => 10,
            Or => 11,
            Xor => 12,
            Eq => 13,
            Ne => 14,
            Lt => 15,
            Le => 16,
            Gt => 17,
            Ge => 18,
            SLt => 19,
            SLe => 20,
            SGt => 21,
            SGe => 22,
        }
    }

    pub(crate) fn from_bootstrap_tag(tag: u64) -> Self {
        const OPS: [Op; 23] = [
            Add, Sub, Mul, Div, Rem, SDiv, SRem, Shl, Shr, AShr, And, Or, Xor, Eq, Ne, Lt, Le, Gt,
            Ge, SLt, SLe, SGt, SGe,
        ];
        let op = OPS[tag as usize];
        debug_assert_eq!(op.bootstrap_tag(), tag);
        op
    }

    pub fn comparison(self) -> bool {
        // SAFETY: the linked Vela helper only accepts and returns a word.
        unsafe { vela_op_comparison(self.bootstrap_tag()) != 0 }
    }

    pub fn invert(self) -> Self {
        // SAFETY: the linked Vela helper only accepts and returns a word.
        let tag = unsafe { vela_op_invert(self.bootstrap_tag()) };
        if tag == u64::MAX {
            unreachable!()
        }
        Self::from_bootstrap_tag(tag)
    }

    // The integer probe checks this ABI directly. The rebuilt compiler
    // calls integers.vela_op_reverse from conditions.vel.
    #[allow(dead_code)]
    pub fn reverse(self) -> Self {
        extern "C" {
            #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_op_reverse")]
            fn vela_op_reverse(op: u64) -> u64;
        }
        // SAFETY: the linked Vela helper only accepts and returns a word.
        Self::from_bootstrap_tag(unsafe { vela_op_reverse(self.bootstrap_tag()) })
    }

    pub fn fold(self, a: u64, b: u64) -> u64 {
        // SAFETY: the linked Vela helper only accepts and returns words.
        unsafe { vela_fold_integer(self.bootstrap_tag(), a, b) }
    }
}

#[derive(Clone, Copy, Debug)]
pub enum Conversion {
    SignedToFloat,
    UnsignedToFloat,
    FloatToSigned,
    FloatToUnsigned,
}

// Temporary vector slots are private to a straight-line arithmetic block.
// Only the scalar base, multiplier and sum enter ordinary register allocation.
#[derive(Clone, Copy, Debug)]
pub enum Pair {
    Load(u8, R, u64),
    Store(R, u64, u8),
    Arithmetic(u8, Op, u8, u8),
    Scale(u8, u8, Val, bool),
    Sum(R, u8),
}

// Why a check stops the program, and the source offset of the checked
// expression. Only the cold path reads it. No pass may choose a rewrite by
// comparing offsets.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub struct Fault {
    pub why: &'static str,
    pub pos: usize,
}

impl Fault {
    pub const NOWHERE: usize = usize::MAX;
    pub fn new(why: &'static str, pos: usize) -> Self {
        Self { why, pos }
    }
}

impl From<&'static str> for Fault {
    fn from(why: &'static str) -> Self {
        Self::new(why, Self::NOWHERE)
    }
}

#[derive(Clone, Debug)]
pub enum Inst {
    Arg(R, usize),
    Literal(R, String),
    Length(R, Val),
    // A record takes up to eight words. Internal Result<Record> returns
    // append an error string in a ninth word. This is independent of stack arguments.
    FunctionAddress(R, String),
    // Scoped calls carry a trailing environment. Zero denotes a
    // plain function or an empty closure with no hidden parameter.
    Indirect(Vec<R>, Val, Vec<Val>, bool),
    Invoke(Vec<R>, String, Vec<Val>),
    Yield(Vec<Val>),
    Copy(R, Val),
    Bin(R, Op, Val, Val),
    // Keep IEEE operations distinct from wrapping integer arithmetic. In
    // particular, !(x < y) cannot be replaced with x >= y for a NaN.
    FloatBin(R, Op, Val, Val),
    FloatPair(Pair),
    Sqrt(R, Val),
    Popcount(R, Val),
    Convert(R, Conversion, Val),
    Madd(R, Val, Val, Val),
    Select(R, Op, Val, Val, Val, Val),
    SelectInc(R, Op, Val, Val, Val, Val),
    Mark(Label),
    Jump(Label),
    Branch(Op, Val, Val, Label),
    Address(R, usize),
    // Stable stack header, element and width in bytes. Push can grow storage.
    Push(Val, Val, u64),
    Pop(R, Val, u64, Fault),
    Load(R, Val, Val),
    LoadWord(R, Val, Val),
    // A private row body with no loop-carried values except cursor and count.
    // The target may consume an even prefix before the ordinary scalar path.
    PackedRows(R, R, u64, Vec<Inst>, Label),
    // Optional register-resident traversal of one fixed, checked buffer.
    // Only the external values need homes in the enclosing frame.
    FloatRepeat { inputs: Vec<R>, local: R, steps: Val, len: R, words: u64,
                  body: Vec<Inst>, end: Label },
    // Optional tiled traversal of independent, repeated row updates.
    // The ordinary nested loop immediately follows as a checked fallback.
    SweepRows { base: Val, len: Val, rows: Val, steps: Val, fields: u64,
                cursor: R, body: Vec<Inst>, end: Label },
    // Accumulate bytes matching (byte & mask) == target or its complement.
    CountBytes(R, Val, Val, u8, u8, bool),
    Store(Val, Val, Val),
    StoreWord(Val, Val, Val),
    Guard(Op, Val, Val, Fault),
    Call(Option<R>, String, Vec<Val>),
    Return(Option<Val>),
    Print(Val, bool),
    PrintNumber(Val, &'static str),
    Text(String),
    Zero(Val, usize),
}
use Inst::*;

// A positive power-of-two product can feed a single addition without
// a second rounding when the input and scaled result are normal.
#[derive(Debug)]
pub struct ScaledAdd {
    pub x: R,
    pub addend: R,
    pub dst: R,
    pub bits: u64,
    pub low: u64,
    pub width: u64,
    pub integer_difference: bool,
}

impl ScaledAdd {
    pub fn from_pair(ops: &[Inst], refs: &[usize]) -> Option<Self> {
        use Val::*;
        let [FloatBin(tmp, Mul, a, b), FloatBin(dst, Add, Reg(left), Reg(right)), ..] = *ops else {
            return None;
        };
        let (x, bits) = match (a, b) {
            (Reg(x), Imm(bits)) | (Imm(bits), Reg(x)) => (x, bits),
            _ => return None,
        };
        let (addend, low, width, integer_difference) =
            Self::plan(bits, refs[tmp], tmp, left, right)?;
        Some(Self { x, addend, dst, bits, low, width, integer_difference })
    }

    #[cfg(not(vela_bootstrap))]
    fn plan(bits: u64, mentions: usize, tmp: R, left: R, right: R) -> Option<(R, u64, u64, bool)> {
        let exponent = bits >> 52;
        if mentions != 2 || !(1..2047).contains(&exponent) || bits != exponent << 52 {
            return None;
        }
        let addend = match (left == tmp, right == tmp) {
            (true, false) => right,
            (false, true) => left,
            _ => return None,
        };
        // Intersect [1,2046] with the same range shifted by the scale.
        let low = 1 + 1023u64.saturating_sub(exponent);
        let width = 2046 - exponent.abs_diff(1023);
        Some((addend, low, width, (54..1023).contains(&exponent)))
    }

    #[cfg(vela_bootstrap)]
    fn plan(bits: u64, mentions: usize, tmp: R, left: R, right: R) -> Option<(R, u64, u64, bool)> {
        extern "C" {
            #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_scaled_add")]
            fn vela_scaled_add(bits: u64, mentions: usize, tmp: R, left: R, right: R) -> u64;
        }
        // SAFETY: the planner accepts and returns only machine words.
        let plan = unsafe { vela_scaled_add(bits, mentions, tmp, left, right) };
        if plan == 0 { return None }
        let addend = if plan & (1 << 32) != 0 { right } else { left };
        Some((addend, plan & 0xffff, (plan >> 16) & 0xffff, plan & (1 << 33) != 0))
    }
}

impl Inst {
    pub fn visit(&self, mut f: impl FnMut(R)) {
        let v = |a: &Val, f: &mut dyn FnMut(R)| {
            if let Val::Reg(r) = a {
                f(*r)
            }
        };
        match self {
            Arg(r, _) | Address(r, _) | Literal(r, _) => f(*r),
            FunctionAddress(r, _) => f(*r),
            Invoke(dest, _, args) | Indirect(dest, _, args, ..) => {
                if let Indirect(_, target, _, ..) = self {
                    v(target, &mut f);
                }
                for &r in dest {
                    f(r)
                }
                for a in args {
                    v(a, &mut f)
                }
            }
            Yield(values) => {
                for a in values {
                    v(a, &mut f)
                }
            }
            FloatPair(op) => match op {
                Pair::Load(_, r, _) | Pair::Store(r, _, _) | Pair::Sum(r, _) => f(*r),
                Pair::Scale(_, _, val, _) => v(val, &mut f),
                Pair::Arithmetic(..) => {}
            },
            FloatRepeat { inputs, steps, len, .. } => {
                f(*len);
                v(steps, &mut f);
                for r in inputs {
                    f(*r);
                }
            }
            SweepRows { base, len, rows, steps, .. } => {
                for val in [base, len, rows, steps] {
                    v(val, &mut f);
                }
            }
            PackedRows(cursor, count, ..) => {
                f(*cursor);
                f(*count)
            }
            Push(ptr, x, _) => {
                v(ptr, &mut f);
                v(x, &mut f)
            }
            Sqrt(r, a) | Popcount(r, a) | Pop(r, a, ..) | Copy(r, a)
            | Length(r, a) | Convert(r, _, a) => {
                f(*r);
                v(a, &mut f)
            }
            Bin(r, _, a, b)
            | FloatBin(r, _, a, b)
            | Load(r, a, b)
            | LoadWord(r, a, b)
            | CountBytes(r, a, b, ..) => {
                f(*r);
                v(a, &mut f);
                v(b, &mut f)
            }
            Madd(r, a, b, c) => {
                f(*r);
                for x in [a, b, c] {
                    v(x, &mut f)
                }
            }
            Select(r, _, a, b, c, d) | SelectInc(r, _, a, b, c, d) => {
                f(*r);
                for x in [a, b, c, d] {
                    v(x, &mut f)
                }
            }
            Store(a, b, c) | StoreWord(a, b, c) => {
                for x in [a, b, c] {
                    v(x, &mut f)
                }
            }
            Branch(_, a, b, _) | Guard(_, a, b, _) => {
                v(a, &mut f);
                v(b, &mut f)
            }
            Print(a, _) | PrintNumber(a, _) | Zero(a, _) | Return(Some(a)) => v(a, &mut f),
            Call(r, _, args) => {
                if let Some(r) = r {
                    f(*r)
                }
                for a in args {
                    v(a, &mut f)
                }
            }
            Mark(_) | Jump(_) | Text(_) | Return(None) => {}
        }
    }
}
#[derive(Clone)]
pub struct Function {
    pub name: String,
    pub code: Vec<Inst>,
    pub regs: usize,
    pub storage: usize,
}

impl Function {
    pub fn reference_counts(&self) -> Vec<usize> {
        let mut refs = vec![0; self.regs];
        for op in &self.code {
            op.visit(|r| refs[r] += 1);
        }
        refs
    }

    // Offsets into embedded helper sources mean nothing in the user's files.
    pub fn forget_sources(&mut self) {
        for op in &mut self.code {
            if let Guard(.., fault) | Pop(.., fault) = op {
                fault.pos = Fault::NOWHERE;
            }
        }
    }
}
