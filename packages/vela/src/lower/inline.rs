use super::*;
use crate::explain::Stays;

#[cfg(vela_bootstrap)]
#[path = "inline_stage.rs"]
mod stage;
#[cfg(vela_bootstrap)]
use stage::{leaf, plain};

// Inline arithmetic leaves across module boundaries. Only speculate pure,
// non-trapping operations. The rule is identical for local and imported calls.
#[cfg(not(vela_bootstrap))]
fn plain(e: Expr) -> bool {
    match e.node() {
        E::Num(_) | E::Float(_) | E::Bool(_) | E::Var(_) | E::Case(..) => true,
        E::Unary(_, a) => plain(a),
        E::Binary(op, a, b) => {
            !matches!(op.as_str(), "&&" | "||")
                && (!matches!(op.as_str(), "/" | "%") || matches!(b.node(), E::Num(1..)))
                && plain(a)
                && plain(b)
        }
        _ => false,
    }
}

// Match "return yes", or "if test { return yes }" followed by "return no".
// Otherwise say what keeps it from being a leaf. An operator is the reason
// only if nothing else is.
#[cfg(not(vela_bootstrap))]
fn leaf(body: Block<'_>, reused: bool) -> Result<(Expr<'_>, Option<(Expr<'_>, Expr<'_>)>), Stays> {
    if let Some([only]) = body.exact() {
        let S::Return(value) = only.node() else { return Err(Stays::Shape) };
        let value = value.ok_or(Stays::Expression)?;
        if plain(value) {
            return Ok((value, None));
        }
        return Err(match value.node() {
            E::Binary(op, a, b) if !reused && plain(a) && plain(b) => match op.as_str() {
                "&&" => Stays::And,
                "||" => Stays::Or,
                _ => Stays::Expression,
            },
            _ => Stays::Expression,
        });
    }
    let [check, last] = body.exact().ok_or(Stays::Shape)?;
    let (S::If(test, yes, rest), S::Return(Some(no))) = (check.node(), last.node()) else {
        return Err(Stays::Shape);
    };
    if !rest.is_empty() || !plain(test) || !plain(no) {
        return Err(Stays::Shape);
    }
    let [only] = yes.exact().ok_or(Stays::Shape)?;
    match only.node() {
        S::Return(Some(yes)) if plain(yes) => Ok((yes, Some((test, no)))),
        S::Return(Some(_)) => Err(Stays::Expression),
        _ => Err(Stays::Shape),
    }
}

// This eligibility gate is also used when exposing a call signature to the
// stage-1 walk. Inlining can reveal a constant or an error inside a callee.
fn scalar_signature(f: &Func) -> bool {
    let scalar = |ty: &Ty| matches!(ty, Ty::Bool | Ty::U64 | Ty::F64 | Ty::Enum(_));
    scalar(&f.ret) && f.params.iter().all(|p| scalar(&p.ty))
}

#[cfg(vela_bootstrap)]
pub(super) fn may_inline(f: &Func) -> bool {
    if !scalar_signature(f) || f.external { return false; }
    let mut body = f.body();
    while let Some((stmt, rest)) = body.split_first() {
        if !matches!(stmt.node(), S::Assign(..)) { break; }
        body = rest;
    }
    leaf(body, false).is_ok()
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
        // An f64 crosses the call boundary as one word. Emit the original
        // float operations in order, and keep variable divisors in the callee.
        if !scalar_signature(f) {
            return Ok(None);
        }
        // Pure local bindings can stay in virtual registers. Require fresh
        // names so mutating a parameter never writes through a caller alias.
        let mut body = f.body();
        let mut locals = Vec::new();
        let mut reused = false;
        while let Some((stmt, rest)) = body.split_first() {
            let S::Assign(name, expr) = stmt.node() else {
                break;
            };
            if locals.len() >= 3 {
                return self.stays(Stays::Long);
            }
            if !plain(expr) {
                return self.stays(Stays::Expression);
            }
            reused |= f.params.iter().any(|p| p.name == name)
                || locals.iter().any(|&(local, _)| local == name);
            locals.push((name, expr));
            body = rest;
        }
        let (yes, branch) = match leaf(body, reused) {
            Ok(leaf) => leaf,
            Err(why) => return self.stays(why),
        };
        if reused {
            return self.stays(Stays::Reused);
        }
        let outer = std::mem::take(&mut self.vars);
        #[cfg(vela_bootstrap)]
        let caller = {
            self.vars.names.catalog = outer.names.catalog.clone();
            std::mem::take(&mut self.walk)
        };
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
                .insert(name.to_string(), Binding::Scalar(ty, r, false));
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
        #[cfg(vela_bootstrap)]
        { self.walk = caller; }
        Ok(Some(v))
    }
}
