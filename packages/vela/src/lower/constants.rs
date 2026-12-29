// Names that denote no local: compile-time constants and imported members.
use super::*;

// Lower a constant expression in an empty function. None means that its
// value needs code. Folding applies the ordinary type and overflow rules.
pub fn constant(e: Expr) -> Res<Option<(Ty, u64)>> {
    let (sigs, records, names) = (Sigs::new(), Records::new(), Names::default());
    let mut ctx = Ctx::new(&sigs, &records, &names, Ty::Void, false, false);
    Ok(match ctx.expr(e)? {
        (ty, Imm(bits)) => Some((ty, bits)),
        _ => None,
    })
}

impl Ctx<'_> {
    // Name resolution has already replaced constants and enum cases. What
    // remains is a field of a local, a function name or a mistake.
    pub(super) fn base(&self, p: Pos, base: &str, member: &str) -> Res<Binding> {
        let (outer, nested) = match base.split_once('.') {
            Some((outer, nested)) => (outer, Some(nested)),
            None => (base, None),
        };
        if self.vars.contains_key(outer) {
            if let Some(inner) = nested {
                // A struct field of a struct local: `box.point.x`.
                if let Binding::Scalar(Ty::Struct(_), ..) = self.lookup(p, outer)? {
                    if !inner.contains('.') {
                        let (ty, r, write) = self.field(p, outer, inner)?;
                        if let Ty::Struct(_) = ty {
                            return Ok(Binding::Scalar(ty, r, write));
                        }
                    }
                }
                return err(p, "nested_field", format!("assign '{base}' to a local before using its '{member}'"));
            }
            return self.lookup(p, base);
        }
        let imported = self.imports.iter().any(|name| name == outer);
        if let Some(nested) = nested {
            return if imported {
                err(p, "unknown_name", format!("module '{outer}' has no enum '{nested}'"))
            } else {
                err(p, "unknown_name", format!("undefined name '{outer}'"))
            };
        }
        if imported {
            let name = format!("{base}.{member}");
            return if self.sigs.contains_key(name.as_str()) {
                err(p, "callback_value", format!("call '{name}' or pass it to a callback parameter"))
            } else {
                err(p, "unknown_name", format!("module '{base}' has no constant '{member}'"))
            };
        }
        self.lookup(p, base)
    }
}
