// The Vela writers receive exactly the same homes as scalar memory emission.
// Little-endian tags describe the operands without reserving any literal bits.
use super::*;

extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_arm_arithmetic")]
    fn vela_arm_arithmetic(
        op: u64,
        kinds: u64,
        a: u64,
        b: u64,
        c: u64,
        dest: u64,
        out: *mut u8,
        len: usize,
    ) -> usize;
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_arm_select")]
    fn vela_arm_select(
        tags: u64,
        a: u64,
        b: u64,
        t: u64,
        f: u64,
        dest: u64,
        out: *mut u8,
        len: usize,
    ) -> usize;
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_arm_branch")]
    fn vela_arm_branch(
        tags: u64,
        a: u64,
        b: u64,
        label: *const u8,
        size: usize,
        out: *mut u8,
        len: usize,
    ) -> usize;
}

impl Asm<'_> {
    pub(super) fn scalar(&mut self, inst: &Inst) {
        let (op, r, a, b, c) = match *inst {
            Copy(r, v) => (b'C' as u64, r, v, Imm(0), Imm(0)),
            Madd(r, a, b, c) => (b'M' as u64, r, a, b, c),
            Bin(r, op, a, b) if op.comparison() => {
                return self.select(b'B', op, r, [a, b, Imm(0), Imm(0)]);
            }
            Bin(r, op, a, b) => (op.bootstrap_tag(), r, a, b, Imm(0)),
            Select(r, op, a, b, t, f) => return self.select(b'S', op, r, [a, b, t, f]),
            SelectInc(r, op, a, b, t, f) => return self.select(b'I', op, r, [a, b, t, f]),
            _ => unreachable!(),
        };
        let [(ka, a), (kb, b), (kc, c), (kd, d)] = [a, b, c, Reg(r)].map(|v| self.operand(v));
        let kinds = u32::from_le_bytes([ka, kb, kc, kd]);
        let mut out = [0; 512];
        // SAFETY: the writer borrows this bounded scratch slice for the call.
        let n = unsafe {
            vela_arm_arithmetic(op, kinds.into(), a, b, c, d, out.as_mut_ptr(), out.len())
        };
        self.append_scalar(&out, n)
    }

    pub(super) fn select(&mut self, mode: u8, op: Op, r: R, args: [Val; 4]) {
        let [(ka, a), (kb, b), (kt, t), (kf, f)] = args.map(|v| self.operand(v));
        let (kd, d) = self.operand(Reg(r));
        let tags = u64::from_le_bytes([ka, kb, kt, kf, kd, op.bootstrap_tag() as u8, mode, 0]);
        let mut out = [0; 576];
        // SAFETY: the writer borrows this bounded scratch slice for the call.
        let n = unsafe { vela_arm_select(tags, a, b, t, f, d, out.as_mut_ptr(), out.len()) };
        self.append_scalar(&out, n)
    }

    pub(super) fn branch(&mut self, op: Op, a: Val, b: Val, label: &str, far: bool) {
        let [(ka, a), (kb, b)] = [a, b].map(|v| self.operand(v));
        let tags = u32::from_le_bytes([ka, kb, op.bootstrap_tag() as u8, far as u8]);
        let mut out = [0; 256];
        // SAFETY: the label and output slices are disjoint and live through the call.
        let n = unsafe {
            vela_arm_branch(
                tags.into(),
                a,
                b,
                label.as_ptr(),
                label.len(),
                out.as_mut_ptr(),
                out.len(),
            )
        };
        self.append_scalar(&out, n)
    }

    fn append_scalar(&mut self, out: &[u8], n: usize) {
        // A self-copy or constant false branch can emit zero bytes.
        assert!(n <= out.len(), "invalid ARM64 scalar emitter result");
        self.out
            .push_str(std::str::from_utf8(&out[..n]).expect("ASCII scalar code"));
    }
}
