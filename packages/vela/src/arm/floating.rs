// Encode the allocated operands for floating.vel. Paired registers use
// their physical vector slot directly, unlike ordinary virtual registers.
use super::*;

extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_arm_floating")]
    fn vela_arm_floating(
        op: u64,
        kinds: u64,
        a: u64,
        b: u64,
        d: u64,
        out: *mut u8,
        len: usize,
    ) -> usize;
}

impl Asm<'_> {
    pub(super) fn floating(&mut self, inst: &Inst) {
        use Conversion::*;
        let home = |r| self.operand(Reg(r));
        let vector = |q: u8| (b'v', u64::from(q));
        let none = (b'#', 0);
        let (op, (ka, a), (kb, b), (kd, d)) = match *inst {
            FloatBin(d, op, a, b) => (
                op.bootstrap_tag() as u8,
                self.operand(a),
                self.operand(b),
                home(d),
            ),
            Sqrt(d, a) => (b'Q', self.operand(a), none, home(d)),
            Popcount(d, a) => (b'P', self.operand(a), none, home(d)),
            Convert(d, conversion, a) => {
                let tag = match conversion {
                    SignedToFloat => b'S',
                    UnsignedToFloat => b'U',
                    FloatToSigned => b's',
                    FloatToUnsigned => b'u',
                };
                (tag, self.operand(a), none, home(d))
            }
            FloatPair(pair) => match pair {
                Pair::Load(q, base, slot) => (b'L', home(base), (b'#', slot), vector(q)),
                Pair::Store(base, slot, q) => (b'W', home(base), (b'#', slot), vector(q)),
                Pair::Arithmetic(d, op, a, b) => {
                    (op.bootstrap_tag() as u8, vector(a), vector(b), vector(d))
                }
                Pair::Scale(d, a, k, left) => (
                    if left { b'l' } else { b'r' },
                    vector(a),
                    self.operand(k),
                    vector(d),
                ),
                Pair::Sum(d, a) => (b'H', vector(a), none, home(d)),
            },
            _ => unreachable!(),
        };
        let kinds = u32::from_le_bytes([ka, kb, kd, 0]);
        let mut out = [0; 400];
        // SAFETY: the writer borrows this bounded scratch slice for the call.
        let n = unsafe {
            vela_arm_floating(
                op.into(),
                kinds.into(),
                a,
                b,
                d,
                out.as_mut_ptr(),
                out.len(),
            )
        };
        assert!(n <= out.len(), "invalid ARM64 floating emitter result");
        self.out
            .push_str(std::str::from_utf8(&out[..n]).expect("ASCII floating code"));
    }
}
