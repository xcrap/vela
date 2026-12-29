// Result<T> uses consecutive words for T followed by an owned error string.
// New values borrow their source words until a binding or return retains them.
use super::*;

#[cfg_attr(vela_bootstrap, path = "result_stage.rs")]
#[cfg_attr(not(vela_bootstrap), path = "result_seed.rs")]
mod emit;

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
        Ok((result, self.emit_success(&ty, value)))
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
        self.emit_propagation(error);
        Ok((payload.clone(), value))
    }
}
