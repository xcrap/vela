// The Vela stage selects the words, branches and ownership operations.
// The host supplies register numbers, scoped cleanups and IR storage.
use super::*;

extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_result_plan")]
    fn vela_result_plan(mode: u64, words: usize, managed: u64, out: *mut u8, len: usize) -> usize;
}

impl Ctx<'_> {
    pub(super) fn emit_success(&mut self, ty: &Ty, value: Val) -> Val {
        self.emit_result(b'S', layout::of(ty, self.records), value)
    }

    pub(in crate::lower) fn failure(&mut self, payload: &Ty, error: Val) -> Val {
        self.emit_result(b'F', layout::of(payload, self.records), error)
    }

    pub(super) fn emit_propagation(&mut self, error: Val) {
        let target = self.ret.payload().unwrap_or(&Ty::Void);
        self.emit_result(b'?', layout::of(target, self.records), error);
    }

    fn emit_result(&mut self, mode: u8, shape: layout::Layout, input: Val) -> Val {
        // Four cleanup actions, up to eight payload words, error, yield, mark.
        let mut plan = [0; 15];
        // SAFETY: the single mutable slice stays exclusive for the entire call.
        let count = unsafe {
            vela_result_plan(mode.into(), shape.words, shape.managed, plan.as_mut_ptr(), plan.len())
        };
        assert!((1..=plan.len()).contains(&count));
        let mut first = self.regs;
        let mut payload = shape.parts(input);
        let mut success = None;
        for &op in &plan[..count] {
            match op {
                b'B' => {
                    let label = self.label();
                    let n = self.reg();
                    self.code.push(Length(n, input));
                    self.code.push(Branch(Eq, Reg(n), Imm(0), label));
                    success = Some(label);
                }
                b'+' => self.code.push(Call(None, "vx_retain".into(), vec![input])),
                b'-' => {
                    // The success path still owns this list.
                    for i in (0..self.temps.len()).rev() {
                        self.release(self.temps[i]);
                    }
                }
                b'C' => {
                    self.cleanup(0);
                    first = self.regs;
                }
                b'P' | b'T' | b'0' | b'E' => {
                    let r = self.reg();
                    self.code.push(match op {
                        b'P' => Copy(r, payload.next().unwrap()),
                        b'T' => Literal(r, String::new()),
                        b'0' => Copy(r, Imm(0)),
                        _ => Copy(r, input),
                    });
                }
                b'Y' => {
                    debug_assert_eq!(self.regs - first, shape.words + 1);
                    self.code.push(Yield((first..self.regs).map(Reg).collect()));
                }
                b'X' => self.code.push(Call(None, "vx_fail_owned".into(), vec![input])),
                b'M' => self.code.push(Mark(success.unwrap())),
                _ => unreachable!("invalid Vela Result plan"),
            }
        }
        Reg(first)
    }
}
