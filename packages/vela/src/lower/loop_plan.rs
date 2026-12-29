// The first stage uses a Rust oracle. The rebuilt compiler obtains the
// complete ordered sequence, including optimizer eligibility, from control.vel.
use super::*;
use super::super::jumps::Exit;

#[cfg(not(vela_bootstrap))]
fn plan(zero: bool, dynamic: bool, indexed: bool, terminal: bool, flush: bool, jumps: bool) -> [u8; 10] {
    let mut result = [0; 10];
    let mut n = 0;
    let mut push = |ops: &[u8]| {
        result[n..n + ops.len()].copy_from_slice(ops);
        n += ops.len();
    };
    if jumps {
        if dynamic { push(b"S"); }
        push(b"ITBN+<");
    } else if !indexed && !terminal {
        if zero {
            if !flush { push(b"r"); }
            push(b"wC");
        } else {
            push(b"D");
        }
        push(b"auTB-!");
    } else {
        if dynamic { push(b"S"); }
        if zero && !terminal { push(b"y"); }
        push(b"pI");
        if !terminal && !flush { push(b"v"); }
        push(b"TB");
        if !terminal { push(b"+<"); }
    }
    result
}

#[cfg(vela_bootstrap)]
fn plan(zero: bool, dynamic: bool, indexed: bool, terminal: bool, flush: bool, jumps: bool) -> [u8; 10] {
    extern "C" {
        #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_loop_plan")]
        fn vela_loop_plan(zero: u64, dynamic: u64, indexed: u64, terminal: u64, flush: u64,
                          jumps: u64, out: *mut u8, len: usize) -> u64;
    }
    let mut actions = [0; 10];
    // SAFETY: the single mutable slice is exclusive for this call.
    let n = unsafe {
        vela_loop_plan(zero.into(), dynamic.into(), indexed.into(), terminal.into(), flush.into(),
                       jumps.into(), actions.as_mut_ptr(), actions.len())
    };
    assert!((1..10).contains(&n));
    actions
}

impl Ctx<'_> {
    // False means sum_cycles already emitted a complete replacement.
    #[allow(clippy::too_many_arguments)]
    pub(super) fn emit_loop(
        &mut self, mut ops: Vec<Inst>, first_local: R, index: R, start: Val, stop: Val,
        top: Label, end: Label, terminal: bool, flush: bool, jumps: Option<&Exit>,
    ) -> bool {
        let mut indexed = false;
        if jumps.is_none() && !terminal {
            for op in &ops {
                op.visit(|r| indexed |= r == index);
            }
        }
        let actions = plan(start == Imm(0), matches!(stop, Reg(_)), indexed, terminal, flush, jumps.is_some());
        let mut bound = stop;
        let mut periodic = false;
        for action in actions {
            match action {
                0 => break,
                b'S' => {
                    let r = self.reg();
                    self.code.push(Copy(r, stop));
                    bound = Reg(r);
                }
                b'C' => self.code.push(Copy(index, stop)),
                b'D' => self.code.push(Bin(index, Sub, stop, start)),
                b'I' => if !periodic { self.code.push(Copy(index, start)); },
                b'T' => self.code.push(Mark(top)),
                b'B' => self.code.append(&mut ops),
                b'N' => if let Some(next) = jumps.and_then(|exit| exit.next) { self.code.push(Mark(next)); },
                b'+' => self.code.push(Bin(index, Add, Reg(index), Imm(1))),
                b'<' => self.code.push(Branch(Lt, Reg(index), bound, top)),
                b'-' => self.code.push(Bin(index, Sub, Reg(index), Imm(1))),
                b'!' => self.code.push(Branch(Ne, Reg(index), Imm(0), top)),
                b'r' => if let Some(path) = crate::opt::repeat_fixed(&ops, first_local, stop, end) {
                    self.code.push(path);
                },
                b'w' => if let Some(sweep) = crate::opt::sweep(&ops, index, stop, end) {
                    self.code.push(sweep);
                },
                b'a' => crate::opt::batch_affine(
                    &mut self.code, &ops, first_local, index, &mut self.regs, &mut self.labels, end,
                ),
                b'u' | b'v' => if !periodic {
                    crate::opt::unroll_induction(
                        &mut self.code, &ops, index, (action == b'v').then_some(bound),
                        first_local, &mut self.regs, &mut self.labels, end,
                    );
                },
                b'y' => if crate::opt::sum_cycles(
                    &mut self.code, &ops, index, bound, &mut self.regs, &mut self.labels, end,
                ) {
                    return false;
                },
                b'p' => if let Some(period) = crate::opt::overwrite_period(&ops, index, &self.static_lengths) {
                    let count = self.binary(Sub, bound, start);
                    let last = self.binary(Sub, bound, Imm(period));
                    self.code.push(Select(index, Gt, count, Imm(period), last, start));
                    periodic = true;
                },
                _ => unreachable!("invalid Vela loop operation"),
            }
        }
        true
    }
}
