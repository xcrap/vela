// The seed stays independent of the Vela stage's Result instruction plan.
use super::*;

impl Ctx<'_> {
    pub(super) fn emit_success(&mut self, ty: &Ty, value: Val) -> Val {
        let first = self.regs;
        for word in layout::of(ty, self.records).parts(value) {
            let r = self.reg();
            self.code.push(Copy(r, word));
        }
        let error = self.reg();
        self.code.push(Literal(error, String::new()));
        Reg(first)
    }

    // Even the inactive fields of a failed result must be safe to read,
    // copy and release. A null pointer is never a valid Vela string.
    pub(in crate::lower) fn failure(&mut self, payload: &Ty, error: Val) -> Val {
        let first = self.regs;
        let shape = layout::of(payload, self.records);
        for i in 0..shape.words {
            let r = self.reg();
            if shape.tracked(i) {
                self.code.push(Literal(r, String::new()));
            } else {
                self.code.push(Copy(r, Imm(0)));
            }
        }
        let message = self.reg();
        self.code.push(Copy(message, error));
        Reg(first)
    }

    pub(super) fn emit_propagation(&mut self, error: Val) {
        let success = self.label();
        let n = self.reg();
        self.code.push(Length(n, error));
        self.code.push(Branch(Eq, Reg(n), Imm(0), success));

        // Preserve only the error across cleanup. Build a fresh failure of
        // the enclosing return type, which can have a different layout.
        // Leave the compiler's temporary list intact on the success edge.
        self.code.push(Call(None, "vx_retain".into(), vec![error]));
        for i in (0..self.temps.len()).rev() {
            self.release(self.temps[i]);
        }
        self.cleanup(0);
        if self.entry {
            self.code
                .push(Call(None, "vx_fail_owned".into(), vec![error]));
        } else {
            let target = self.ret.payload().unwrap().clone();
            let failure = self.failure(&target, error);
            self.code.push(Yield(layout::of(&self.ret, self.records).parts(failure).collect()));
        }
        self.code.push(Mark(success));
    }
}
