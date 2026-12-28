// Fixed buffers use the same (address, length) pair for loans and returns.
// Only a heap owner may give up its cleanup on a particular return edge.
use super::*;

impl Ctx<'_> {
    // An immutable binary snapshot can lend its bytes throughout a call.
    // The local or field owns the reference. No mutation can invalidate it.
    pub(super) fn blob_loan(&mut self, e: &Expr, write: bool, words: &mut Vec<Val>) -> Res<bool> {
        let base = match &e.1 {
            E::Var(name) => match self.lookup(e.0, name)? {
                Binding::Scalar(Ty::Blob, r, _) => Reg(r),
                _ => return Ok(false),
            },
            E::Field(_, _) => {
                let (ty, base) = self.expr(e)?;
                if ty != Ty::Blob { return Ok(false); }
                base
            }
            _ => return Ok(false),
        };
        if write {
            return err(e.0, "read_only", "a Blob is immutable, use thaw to make a writable copy");
        }
        let len = self.reg();
        self.code.push(Length(len, base));
        words.extend([base, Reg(len)]);
        Ok(true)
    }

    pub(super) fn produces_buffer(&self, name: &str) -> bool {
        if let Some(local) = name.strip_prefix(&self.prefix) {
            if let Some(Binding::Scalar(Ty::Callback(_, ret) | Ty::Scoped(_, ret), ..)) = self.vars.get(local) {
                return matches!(**ret, Ty::Bytes | Ty::Words);
            }
        }
        matches!(name, "heap" | "array" | "thaw" | "scan.lineLengths")
            || self
                .sigs
                .get(name)
                .is_some_and(|f| matches!(f.ret, Ty::Bytes | Ty::Words))
    }

    fn new_buffer(&mut self, p: Pos, name: &str, args: &[(bool, Expr)]) -> Res<(Ty, Val, Val)> {
        if matches!(name, "heap" | "array") {
            let (ty, stride) = if name == "array" {
                (Ty::Words, 8)
            } else {
                (Ty::Bytes, 1)
            };
            let [(false, length)] = args else {
                return err(p, "arity", format!("{name} requires an element count"));
            };
            let n = self.value(length, Ty::U64)?;
            self.guard(
                length.0,
                Gt,
                n,
                Imm(isize::MAX as u64 / stride),
                "buffer is too large",
            )?;
            let len = self.reg();
            self.code.push(Copy(len, n));
            let size = self.reg();
            self.code.push(Select(size, Eq, n, Imm(0), Imm(1), n));
            let base = self.native("calloc", vec![Reg(size), Imm(stride)]);
            self.guard(p, Eq, base, Imm(0), "allocation failed")?;
            if let (Imm(count), Reg(ptr)) = (n, base) {
                self.static_lengths.insert(len, (ptr, count));
            }
            return Ok((ty, base, Reg(len)));
        }
        let Some((ty @ (Ty::Bytes | Ty::Words), Reg(r))) = self.call(p, name, args)? else {
            return err(p, "buffer_type", "expected an owned buffer");
        };
        let (base, len) = (Reg(r), Reg(r + 1));
        if self.sigs.get(name).is_some_and(|f| f.external) {
            self.guard(p, Eq, base, Imm(0), "native buffer allocation failed")?;
            self.guard(
                p,
                Gt,
                len,
                Imm(isize::MAX as u64),
                "native buffer is too large",
            )?;
        }
        Ok((ty, base, len))
    }

    pub(super) fn bind_buffer(
        &mut self,
        p: Pos,
        dst: &str,
        e: &Expr,
        name: &str,
        args: &[(bool, Expr)],
    ) -> Res<()> {
        if self.vars.contains_key(dst) {
            return err(p, "buffer_rebind", "use a fresh name for a new buffer");
        }
        let (ty, base, len) = self.new_buffer(e.0, name, args)?;
        self.vars
            .insert(dst.into(), Binding::Buffer(ty, base, len, true));
        self.owners.insert(dst.into());
        self.drops.push(DropAction::Free(base));
        Ok(())
    }

    pub(super) fn return_buffer(
        &mut self,
        p: Pos,
        e: Option<&Expr>,
        moved: Option<&str>,
    ) -> Res<()> {
        let (ty, base, len) = if let Some(name) = moved {
            let Binding::Buffer(ty, base, len, true) = self.lookup(p, name)? else {
                return err(
                    p,
                    "buffer_escape",
                    "return move requires an unborrowed heap buffer",
                );
            };
            if !self
                .drops
                .iter()
                .any(|d| matches!(d, DropAction::Free(ptr) if *ptr == base))
            {
                return err(
                    p,
                    "buffer_escape",
                    "only owned heap storage can leave a function",
                );
            }
            (ty, base, len)
        } else {
            match e {
                Some(Expr(pos, E::Call(name, args))) if self.produces_buffer(name) => {
                    self.new_buffer(*pos, name, args)?
                }
                _ => {
                    return err(
                        p,
                        "buffer_escape",
                        "return a fresh allocation or use 'return move name' on a heap owner",
                    )
                }
            }
        };
        expect(p, self.ret.clone(), ty)?;
        self.finish(0);
        self.cleanup_except(0, Some(base));
        self.code.push(Yield(vec![base, len]));
        Ok(())
    }
}
