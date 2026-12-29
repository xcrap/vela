// Result<T> uses consecutive words for T followed by an owned error string.
// New values borrow their source words until a binding or return retains them.
use super::*;

impl Ctx<'_> {
    pub(super) fn success(
        &mut self,
        p: Pos,
        args: Args,
        expected: Option<&Ty>,
    ) -> Res<(Ty, Val)> {
        let Some([(false, arg)]) = args.exact() else {
            return err(p, "arity", "success takes one value");
        };
        let (ty, value) = match expected {
            Some(ty) => (ty.clone(), self.value(arg, ty.clone())?),
            None => self.expr(arg)?,
        };
        let result = Ty::result(arg.pos(), ty.clone())?;
        let first = self.regs;
        for word in layout::of(&ty, self.records).parts(value) {
            let r = self.reg();
            self.code.push(Copy(r, word));
        }
        let error = self.reg();
        self.code.push(Literal(error, String::new()));
        Ok((result, Reg(first)))
    }

    // Even the inactive fields of a failed result must be safe to read,
    // copy and release. A null pointer is never a valid Vela string.
    pub(super) fn failure(&mut self, payload: &Ty, error: Val) -> Val {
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

    pub(super) fn result_field(
        &mut self,
        p: Pos,
        payload: &Ty,
        first: R,
        field: &str,
    ) -> Res<(Ty, Val)> {
        let error = Reg(first + width(payload, self.records));
        match field {
            "ok" => {
                let n = self.reg();
                self.code.push(Length(n, error));
                Ok((Ty::Bool, self.binary(Eq, Reg(n), Imm(0))))
            }
            "value" => Ok((payload.clone(), Reg(first))),
            "error" => Ok((Ty::Str, error)),
            _ => err(
                p,
                "unknown_field",
                "a Result has ok, value and error fields",
            ),
        }
    }

    pub(super) fn propagate(&mut self, p: Pos, e: Expr) -> Res<(Ty, Val)> {
        if self.ret.payload().is_none() && !self.entry {
            return err(
                p,
                "propagation",
                "use ? in main or a function returning Result",
            );
        }
        let (ty, value) = self.expr(e)?;
        let Some(payload) = ty.payload() else {
            return err(e.pos(), "type_mismatch", format!("expected Result, found {ty}"));
        };
        let Reg(first) = value else { unreachable!() };
        let error = Reg(first + width(payload, self.records));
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
        Ok((payload.clone(), value))
    }
}
