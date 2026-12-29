// Fixed buffers use the same (address, length) pair for loans and returns.
// Only a heap owner may give up its cleanup on a particular return edge.
use super::*;

#[cfg(vela_bootstrap)]
#[path = "buffer_stage.rs"]
mod stage;

// Verdicts: 0 accept, 1 rebind, 2 not an unborrowed owner, 3 no heap cleanup,
// 4 not a fresh allocation. The Rust seed and the Vela rule must agree.
#[cfg(vela_bootstrap)]
fn verdict(facts: &[u8]) -> usize {
    stage::verdict(facts)
}

#[cfg(not(vela_bootstrap))]
fn verdict(facts: &[u8]) -> usize {
    match facts {
        [b'B', n] => usize::from(*n),
        [b'F', p] => if *p == 1 { 0 } else { 4 },
        [b'M', s, _] if *s != 2 => 2,
        [b'M', _, d] => if *d == 0 { 3 } else { 0 },
        _ => unreachable!("invalid buffer request"),
    }
}

impl Ctx<'_> {
    // An immutable binary snapshot can lend its bytes throughout a call.
    // The local or field owns the reference. No mutation can invalidate it.
    pub(super) fn blob_loan(&mut self, e: Expr, write: bool, words: &mut Vec<Val>) -> Res<bool> {
        let base = match e.node() {
            E::Var(name) => match self.lookup(e.pos(), name)? {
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
            return err(e.pos(), "read_only", "a Blob is immutable, use thaw to make a writable copy");
        }
        let len = self.reg();
        self.code.push(Length(len, base));
        words.extend([base, Reg(len)]);
        Ok(true)
    }

    pub(super) fn produces_buffer(&self, name: &str) -> bool {
        if let Some(local) = name.strip_prefix(&self.prefix) {
            if let Some(Binding::Scalar(Ty::Callback(_, ret) | Ty::Scoped(_, ret), ..)) = self.vars.get(local) {
                return matches!(**ret, Ty::Bytes | Ty::Words | Ty::Floats);
            }
        }
        matches!(name, "heap" | "array" | "floats" | "thaw" | "scan.lineLengths")
            || self
                .sigs
                .get(name)
                .is_some_and(|f| matches!(f.ret, Ty::Bytes | Ty::Words | Ty::Floats))
    }

    fn new_buffer(&mut self, p: Pos, name: &str, args: Args) -> Res<(Ty, Val, Val)> {
        if matches!(name, "heap" | "array" | "floats") {
            // calloc zeroes every word, and the all-zero bits are +0.0.
            let (ty, stride) = match name {
                "array" => (Ty::Words, 8),
                "floats" => (Ty::Floats, 8),
                _ => (Ty::Bytes, 1),
            };
            let Some([(false, length)]) = args.exact() else {
                return err(p, "arity", format!("{name} requires an element count"));
            };
            let n = self.value(length, Ty::U64)?;
            self.guard(
                length.pos(),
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
        let Some((ty @ (Ty::Bytes | Ty::Words | Ty::Floats), Reg(r))) = self.call(p, name, args)? else {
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
        e: Expr,
        name: &str,
        args: Args,
    ) -> Res<()> {
        if verdict(&[b'B', u8::from(self.vars.contains_key(dst))]) == 1 {
            return err(p, "buffer_rebind", "use a fresh name for a new buffer");
        }
        let (ty, base, len) = self.new_buffer(e.pos(), name, args)?;
        if matches!(name, "heap" | "array" | "floats") {
            self.note_allocation(p, dst, "buffer", base, len);
        }
        self.vars
            .insert(dst.into(), Binding::Buffer(ty, base, len, true));
        self.owners.insert(dst.into());
        self.drops.push(DropAction::Free(base));
        Ok(())
    }

    pub(super) fn return_buffer(
        &mut self,
        p: Pos,
        e: Option<Expr>,
        moved: Option<&str>,
    ) -> Res<()> {
        let (ty, base, len) = if let Some(name) = moved {
            let (ty, base, len, state) = match self.lookup(p, name)? {
                Binding::Buffer(ty, base, len, owned) => (ty, base, len, 1 + u8::from(owned)),
                _ => (Ty::Bytes, Imm(0), Imm(0), 0),
            };
            let freed = self
                .drops
                .iter()
                .any(|d| matches!(d, DropAction::Free(ptr) if *ptr == base));
            match verdict(&[b'M', state, u8::from(freed)]) {
                0 => {}
                2 => {
                    return err(
                        p,
                        "buffer_escape",
                        "return move requires an unborrowed heap buffer",
                    )
                }
                _ => {
                    return err(
                        p,
                        "buffer_escape",
                        "only owned heap storage can leave a function",
                    )
                }
            }
            (ty, base, len)
        } else {
            let fresh = match e.map(|e| (e.pos(), e.node())) {
                Some((pos, E::Call(name, args))) if self.produces_buffer(name) => {
                    Some((pos, name, args))
                }
                _ => None,
            };
            if verdict(&[b'F', u8::from(fresh.is_some())]) != 0 {
                return err(
                    p,
                    "buffer_escape",
                    "return a fresh allocation or use 'return move name' on a heap owner",
                );
            }
            let (pos, name, args) = fresh.unwrap();
            self.new_buffer(pos, name, args)?
        };
        expect(p, self.ret.clone(), ty)?;
        self.finish(0);
        self.cleanup_except(0, Some(base));
        self.code.push(Yield(vec![base, len]));
        Ok(())
    }
}
