use super::*;

#[cfg(not(vela_bootstrap))]
fn vector_read(join: bool, binding: &Binding, count: usize) -> u8 {
    match (join, binding) {
        (true, Binding::Vector(Ty::StringVector, ..)) => b'j',
        (true, _) => b'S',
        (_, Binding::Vector(_, _, false)) => b'R',
        (_, Binding::Vector(..)) if count != 1 => b'P',
        (_, Binding::Vector(Ty::StringVector, ..)) => b's',
        (_, Binding::Vector(Ty::ByteVector, ..)) => b'b',
        (_, Binding::Vector(..)) => b'u',
        _ => b'V',
    }
}

#[cfg(vela_bootstrap)]
fn vector_read(join: bool, binding: &Binding, count: usize) -> u8 {
    extern "C" {
        #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_vector_read")]
        fn vela_vector_read(join: u64, place: u64, count: usize) -> u64;
    }
    // SAFETY: the planner consumes and returns only words.
    let action = unsafe { vela_vector_read(join.into(), expr_stage::place(binding, 0), count) };
    u8::try_from(action).expect("invalid vector action")
}

impl Ctx<'_> {
    // Only the payload can move when growing. The header's address remains
    // stable through transfers, borrowed calls, and all cleanup paths.
    pub(super) fn new_vector(
        &mut self,
        p: Pos,
        name: &str,
        plan: u8,
        args: Args,
    ) -> Res<()> {
        debug_assert!(args.is_empty() || matches!(args.exact(), Some([(false, _)])));
        let (ty, stride) = match plan {
            b'V' => (Ty::Vector, 8),
            b'S' | b'C' => (Ty::StringVector, 8),
            b'U' => (Ty::ByteVector, 1),
            _ => unreachable!(),
        };
        let mut clone = None;
        let capacity = match args.first() {
            None => Imm(0),
            Some((_, arg)) if plan == b'C' => {
                let E::Var(id) = arg.node() else { unreachable!() };
                let Binding::Vector(_, src, _) = self.lookup(p, id)? else { unreachable!() };
                clone = Some(src);
                Imm(0)
            }
            Some((_, count)) => {
                let n = self.value(count, Ty::U64)?;
                self.guard(
                    count.pos(),
                    Gt,
                    n,
                    Imm(isize::MAX as u64 / stride),
                    "vector is too large",
                )?;
                n
            }
        };
        let start = self.storage.next_multiple_of(8);
        if start + 24 > 16384 {
            return err(
                p,
                "buffer_limit",
                "local storage exceeds 16384 bytes per function",
            );
        }
        self.storage = start + 24;
        let r = self.reg();
        let ptr = Reg(r);
        self.code.push(Address(r, start));
        self.code.push(Zero(ptr, 24));
        if let Some(src) = clone {
            self.code
                .push(Call(None, "vx_strings_clone".into(), vec![ptr, src]));
        } else if capacity != Imm(0) {
            self.code.push(Call(
                None,
                "vx_vector_reserve".into(),
                vec![ptr, Imm(stride), capacity],
            ));
        }
        let drop = if ty == Ty::StringVector {
            DropAction::Strings(ptr)
        } else {
            DropAction::Vector(ptr, stride)
        };
        if clone.is_none() {
            self.note_allocation(p, name, "vector", ptr, Imm(0));
        }
        self.vars
            .insert(name.to_owned(), Binding::Vector(ty, ptr, true));
        self.drops.push(drop);
        Ok(())
    }

    pub(super) fn vector_slot(&mut self, ptr: Val, slot: u64) -> Val {
        let r = self.reg();
        self.code.push(LoadWord(r, ptr, Imm(slot)));
        Reg(r)
    }

    pub(super) fn vector_data(&mut self, p: Pos, ptr: Val, i: Val) -> Res<Val> {
        let len = self.vector_slot(ptr, 1);
        self.guard(p, Ge, i, len, "vector index out of bounds")?;
        Ok(self.vector_slot(ptr, 0))
    }

    pub(super) fn vector_op(
        &mut self,
        p: Pos,
        name: &str,
        args: Args,
    ) -> Res<Option<(Ty, Val)>> {
        let first = args.first().map(|(marker, e)| (marker, e.pos(), e.node()));
        let Some((marker, pos, E::Var(id))) = first else {
            return err(p, "buffer_argument", format!("{name} needs a named vector"));
        };
        let join = name == "joinText";
        if join && !matches!(args.exact(), Some([(false, _), (false, _)])) {
            return err(p, "arity", "use joinText(strings, separator)");
        }
        if !join && !marker {
            return err(
                pos,
                "borrow_mode",
                format!("add mut before '{id}' for {name}"),
            );
        }
        if name == "sort" {
            self.sort_list(p, id, args)?;
            return Ok(None);
        }
        let binding = self.lookup(pos, id)?;
        if join || name == "pop" {
            let action = vector_read(join, &binding, args.len());
            let ptr = match (action, binding) {
                (b'S', _) => return err(pos, "type_mismatch", "joinText expects a stringVector"),
                (b'V', _) => return err(pos, "type_mismatch", "pop expects a vector"),
                (b'R', _) => return err(pos, "read_only", "vector mutation requires mut"),
                (b'P', _) => return err(p, "arity", "use pop(mut items)"),
                (b'j' | b's' | b'b' | b'u', Binding::Vector(_, ptr, _)) => ptr,
                _ => unreachable!("invalid vector read action"),
            };
            if action == b'j' {
                let sep = self.value(args.iter().nth(1).unwrap().1, Ty::Str)?;
                return Ok(Some(self.new_text("vx_strings_join", vec![ptr, sep])));
            }
            let r = self.reg();
            let stride = if action == b'b' { 1 } else { 8 };
            self.code.push(Pop(r, ptr, stride, Fault::new("pop from empty vector", p)));
            if action == b's' {
                self.temps.push(Reg(r));
                return Ok(Some((Ty::Str, Reg(r))));
            }
            return Ok(Some((Ty::U64, Reg(r))));
        }
        let Binding::Vector(ty, ptr, write) = binding else {
            return err(pos, "type_mismatch", format!("{name} expects a vector"));
        };
        if !write {
            return err(pos, "read_only", "vector mutation requires mut");
        }
        let stride = if ty == Ty::ByteVector { 1 } else { 8 };
        match (name, args.len(), args.iter().nth(1)) {
            ("clear", 1, _) => {
                if ty == Ty::StringVector {
                    self.code
                        .push(Call(None, "vx_strings_clear".into(), vec![ptr]));
                } else {
                    self.code.push(StoreWord(ptr, Imm(1), Imm(0)));
                }
                Ok(None)
            }
            ("push", 2, Some((false, item))) => {
                let (kind, value) = self.expr(item)?;
                if ty == Ty::ByteVector && kind == Ty::Str {
                    self.append_bytes(ptr, item, value);
                    return Ok(None);
                }
                if ty == Ty::StringVector {
                    expect(item.pos(), Ty::Str, kind)?;
                    self.keep(value);
                } else {
                    expect(item.pos(), Ty::U64, kind)?;
                }
                if stride == 1 {
                    self.guard(item.pos(), Gt, value, Imm(255), "byte exceeds 255")?;
                }
                self.code.push(Push(ptr, value, stride));
                Ok(None)
            }
            _ => err(
                p,
                "arity",
                if name == "push" {
                    "use push(mut items, value)"
                } else {
                    "use clear(mut items)"
                },
            ),
        }
    }
}
