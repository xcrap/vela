// Checked read-only byte views. `view(data, start, count)` is accepted only
// as a shared `u8[]` argument. It passes the ordinary two-word buffer loan,
// offset into the source, so the callee borrows without copying. See
// docs/byte-views.md.
use super::*;

#[cfg(vela_bootstrap)]
#[path = "views_stage.rs"]
mod stage;

// Optional loan owner, address, length, start and count expressions.
type Loan<'e> = (Option<&'e str>, Val, Val, Expr<'e>, Expr<'e>);

const WHY: &str = "byte view out of bounds";

impl Ctx<'_> {
    // True when `name` names the byte view form rather than a user function.
    pub(super) fn is_view(&self, name: &str) -> bool {
        name.strip_prefix(&self.prefix) == Some("view")
            && !self.sigs.contains_key(name)
            && !self.records.contains_key(name)
            && !self.names.enums.contains_key(name)
            && !matches!(self.vars.get("view"), Some(Binding::Scalar(Ty::Callback(..) | Ty::Scoped(..), ..)))
    }

    // Returns the source variable when `e` is a view, after pushing its loan.
    pub(super) fn byte_view<'e>(
        &mut self,
        e: Expr<'e>,
        mutable: bool,
        words: &mut Vec<Val>,
    ) -> Res<Option<Option<&'e str>>> {
        let E::Call(name, args) = e.node() else { return Ok(None) };
        if !self.is_view(name) {
            return Ok(None);
        }
        let (var, base, len, start, count) = self.view_loan(e, args, mutable)?;
        let first = self.value(start, Ty::U64)?;
        let count_value = self.value(count, Ty::U64)?;
        // Check start before subtracting so neither bound can wrap.
        self.guard(start.pos(), Gt, first, len, WHY)?;
        let rest = self.binary(Sub, len, first);
        self.guard(count.pos(), Gt, count_value, rest, WHY)?;
        let address = self.binary(Add, base, first);
        words.extend([address, count_value]);
        Ok(Some(var))
    }

    #[cfg(not(vela_bootstrap))]
    fn view_loan<'e>(
        &mut self, e: Expr<'e>, args: Args<'e>, mutable: bool,
    ) -> Res<Loan<'e>> {
        if mutable {
            return err(e.pos(), "read_only", "a byte view is read-only, pass the whole buffer with mut");
        }
        let Some([(false, source), (false, start), (false, count)]) = args.exact() else {
            return err(e.pos(), "arity", "use view(data, start, count) with a named u8[] or Blob");
        };
        let mut loan = Vec::with_capacity(2);
        let var = match source.node() {
            E::Var(var) => Some(var),
            _ => None,
        };
        if !self.blob_loan(source, false, &mut loan)? {
            let Some(var) = var else {
                return err(source.pos(), "buffer_argument", "view needs a named u8[] or Blob");
            };
            let Binding::Buffer(ty, ..) = self.lookup(source.pos(), var)? else {
                return err(source.pos(), "not_buffer", "view needs a u8[] or Blob");
            };
            expect(source.pos(), Ty::Bytes, ty)?;
            let (base, len) = self.buffer(source.pos(), var, false)?;
            loan.extend([base, len]);
        }
        Ok((var, loan[0], loan[1], start, count))
    }

    pub(super) fn misplaced_view(&self, p: Pos) -> Res<Option<(Ty, Val)>> {
        err(
            p,
            "view_context",
            "view(data, start, count) is only valid as a shared u8[] argument, use snapshot to keep the bytes",
        )
    }
}
