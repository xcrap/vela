// Fixed buffers use the same (address, length) pair for loans and returns.
// Only a heap owner may give up its cleanup on a particular return edge.
use super::*;

#[cfg(vela_bootstrap)]
#[path = "buffer_stage.rs"]
mod stage;

// Verdicts: 0 accept, 1 rebind, 2 not an unborrowed owner, 3 no heap cleanup.
// The Rust seed and the Vela rule must agree.
#[cfg(vela_bootstrap)]
fn verdict(facts: &[u8]) -> usize {
    stage::verdict(facts)
}

#[cfg(not(vela_bootstrap))]
fn verdict(facts: &[u8]) -> usize {
    match facts {
        [b'B', n] => usize::from(*n),
        [b'M', s, _] if *s != 2 => 2,
        [b'M', _, d] => if *d == 0 { 3 } else { 0 },
        _ => unreachable!("invalid buffer request"),
    }
}

#[repr(C)]
#[derive(Clone, Copy)]
struct Origin {
    action: u64,
    limit: u64,
}

impl Origin {
    fn kind(self) -> u8 { self.action as u8 }
    fn stride(self) -> u64 { self.action >> 8 }
}

// Independent seed policy for allocations and calls returning owned storage.
#[cfg(not(vela_bootstrap))]
fn origin(name: &str, callback: Option<&Ty>, direct: Option<&Func>, args: Option<Args>) -> Origin {
    let owned = |ty: &Ty| matches!(ty, Ty::Bytes | Ty::Words | Ty::Floats);
    let absent = Origin { action: 0, limit: 0 };
    if let Some(ret) = callback {
        if !owned(ret) { return absent }
    } else if matches!(name, "heap" | "array" | "floats") {
        if args.is_some_and(|args| !matches!(args.exact(), Some([(false, _)]))) {
            return Origin { action: b'!' as u64, limit: 0 };
        }
        let (tag, stride) = match name {
            "array" => (b'w', 8),
            "floats" => (b'F', 8),
            _ => (b'a', 1),
        };
        return Origin { action: u64::from(tag) | stride << 8, limit: isize::MAX as u64 / stride };
    } else if !matches!(name, "thaw" | "scan.lineLengths") && !direct.is_some_and(|f| owned(&f.ret)) {
        return absent;
    }
    if direct.is_some_and(|f| f.external) {
        Origin { action: b'X' as u64, limit: isize::MAX as u64 }
    } else {
        Origin { action: b'C' as u64, limit: 0 }
    }
}

#[cfg(vela_bootstrap)]
use stage::origin;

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

    fn buffer_origin(&self, name: &str, args: Option<Args>) -> Origin {
        let local = name.strip_prefix(&self.prefix).and_then(|id| self.vars.get(id));
        let callback = match local {
            Some(Binding::Scalar(Ty::Callback(_, ret) | Ty::Scoped(_, ret), ..)) => Some(ret.as_ref()),
            _ => None,
        };
        origin(name, callback, self.sigs.get(name).copied(), args)
    }

    pub(super) fn produces_buffer(&self, name: &str) -> bool {
        self.buffer_origin(name, None).kind() != 0
    }

    fn new_buffer(&mut self, p: Pos, name: &str, args: Args, plan: Origin) -> Res<(Ty, Val, Val)> {
        if plan.kind() == b'!' {
            return err(p, "arity", format!("{name} requires an element count"));
        }
        let stride = plan.stride();
        if stride != 0 {
            // calloc zeroes every word, and the all-zero bits are +0.0.
            let ty = match plan.kind() {
                b'w' => Ty::Words,
                b'F' => Ty::Floats,
                b'a' => Ty::Bytes,
                _ => unreachable!("invalid allocator plan"),
            };
            let (_, length) = args.first().expect("checked element count");
            let n = self.value(length, Ty::U64)?;
            self.guard(
                length.pos(),
                Gt,
                n,
                Imm(plan.limit),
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
        if plan.kind() == b'X' {
            self.guard(p, Eq, base, Imm(0), "native buffer allocation failed")?;
            self.guard(
                p,
                Gt,
                len,
                Imm(plan.limit),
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
        let plan = self.buffer_origin(name, Some(args));
        let (ty, base, len) = self.new_buffer(e.pos(), name, args, plan)?;
        if plan.stride() != 0 {
            self.note_allocation(p, dst, "buffer", base, len);
        }
        self.vars
            .insert(dst.into(), Binding::Buffer(ty, base, len, true));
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
                Some((pos, E::Call(name, args))) => {
                    let plan = self.buffer_origin(name, Some(args));
                    (plan.kind() != 0).then_some((pos, name, args, plan))
                }
                _ => None,
            };
            let Some((pos, name, args, plan)) = fresh else {
                return err(
                    p,
                    "buffer_escape",
                    "return a fresh allocation or use 'return move name' on a heap owner",
                );
            };
            self.new_buffer(pos, name, args, plan)?
        };
        expect(p, self.ret.clone(), ty)?;
        self.finish(0);
        self.cleanup_except(0, Some(base));
        self.code.push(Yield(vec![base, len]));
        Ok(())
    }
}
