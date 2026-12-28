use super::*;
use crate::explain::Stays;

// Inline arithmetic leaves across module boundaries. Only speculate pure,
// non-trapping operations. The rule is identical for local and imported calls.
fn plain(e: &Expr) -> bool {
    match &e.1 {
        E::Num(_) | E::Bool(_) | E::Var(_) | E::Case(..) => true,
        E::Unary(_, a) => plain(a),
        E::Binary(op, a, b) => {
            !matches!(op.as_str(), "&&" | "||")
                && (!matches!(op.as_str(), "/" | "%") || matches!(b.1, E::Num(1..)))
                && plain(a)
                && plain(b)
        }
        _ => false,
    }
}
impl Ctx<'_> {
    // Refuse a leaf. Only `vela explain` keeps the reason.
    fn stays(&mut self, why: Stays) -> Res<Option<Val>> {
        if let Some(notes) = &mut self.notes {
            notes.stays = Some(why);
        }
        Ok(None)
    }

    pub(super) fn inline_leaf(&mut self, f: &Func, args: &[Val]) -> Res<Option<Val>> {
        if !matches!(f.ret, Ty::Bool | Ty::U64 | Ty::Enum(_))
            || f.params.iter().any(|a| !matches!(a.ty, Ty::U64 | Ty::Bool | Ty::Enum(_)))
        {
            return Ok(None);
        }
        // Pure local bindings can stay in virtual registers. Require fresh
        // names so mutating a parameter never writes through a caller alias.
        let mut body = f.body.as_slice();
        let mut locals = Vec::new();
        let mut reused = false;
        while let [Stmt(_, S::Assign(name, expr)), rest @ ..] = body {
            if locals.len() >= 3 {
                return self.stays(Stays::Long);
            }
            if !plain(expr) {
                return self.stays(Stays::Expression);
            }
            reused |= f.params.iter().any(|p| p.name == *name)
                || locals.iter().any(|(local, _)| local == &name);
            locals.push((name, expr));
            body = rest;
        }
        let (yes, branch) = match body {
            [Stmt(_, S::Return(Some(a)))] if plain(a) => (a, None),
            [Stmt(_, S::If(test, yes, no)), Stmt(_, S::Return(Some(b)))]
                if no.is_empty() && plain(test) && plain(b) =>
            {
                let [Stmt(_, S::Return(Some(a)))] = yes.as_slice() else {
                    return self.stays(Stays::Shape);
                };
                if !plain(a) {
                    return self.stays(Stays::Expression);
                }
                (a, Some((test, b)))
            }
            [Stmt(_, S::Return(Some(Expr(_, E::Binary(op, a, b)))))] if !reused && plain(a) && plain(b) => {
                return self.stays(match op.as_str() {
                    "&&" => Stays::And,
                    "||" => Stays::Or,
                    _ => Stays::Expression,
                });
            }
            [Stmt(_, S::Return(_))] => return self.stays(Stays::Expression),
            _ => return self.stays(Stays::Shape),
        };
        if reused {
            return self.stays(Stays::Reused);
        }
        let outer = std::mem::take(&mut self.vars);
        for (p, &a) in f.params.iter().zip(args) {
            let r = match a {
                Reg(r) => r,
                Imm(_) => {
                    let r = self.reg();
                    self.code.push(Copy(r, a));
                    r
                }
            };
            self.vars
                .insert(p.name.clone(), Binding::Scalar(p.ty.clone(), r, false));
        }
        for (name, expr) in locals {
            let (ty, value) = self.expr(expr)?;
            let r = match value {
                Reg(r) => r,
                Imm(_) => {
                    let r = self.reg();
                    self.code.push(Copy(r, value));
                    r
                }
            };
            self.vars
                .insert(name.clone(), Binding::Scalar(ty, r, false));
        }
        let v = if let Some((test, no)) = branch {
            let c = self.value(test, Ty::Bool)?;
            let a = self.value(yes, f.ret.clone())?;
            let b = self.value(no, f.ret.clone())?;
            let r = self.reg();
            self.code.push(Select(r, Ne, c, Imm(0), a, b));
            Reg(r)
        } else {
            self.value(yes, f.ret.clone())?
        };
        self.vars = outer;
        Ok(Some(v))
    }
}
