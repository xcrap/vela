use super::*;

impl Ty {
    pub(super) fn collection(&self) -> bool {
        matches!(
            self,
            Ty::Reactor | Ty::Socket | Ty::Bytes | Ty::Words | Ty::Dict | Ty::WordMap | Ty::Vector | Ty::ByteVector | Ty::StringVector
                | Ty::Vectors | Ty::ByteVectors
        )
    }
}

impl Ctx<'_> {
    // Only the payload can move when growing. The header's address remains
    // stable through transfers, borrowed calls, and all cleanup paths.
    pub(super) fn new_vector(
        &mut self,
        p: Pos,
        name: &str,
        f: &str,
        args: &[(bool, Expr)],
    ) -> Res<()> {
        if self.vars.contains_key(name) {
            return err(p, "buffer_rebind", "use a fresh name for a vector");
        }
        let (ty, stride) = match f {
            "vector" => (Ty::Vector, 8),
            "stringVector" => (Ty::StringVector, 8),
            _ => (Ty::ByteVector, 1),
        };
        let mut clone = None;
        let capacity = match args {
            [] => Imm(0),
            [(false, Expr(_, E::Var(id)))]
                if ty == Ty::StringVector
                    && matches!(
                        self.vars.get(id),
                        Some(Binding::Vector(Ty::StringVector, ..))
                    ) =>
            {
                let Binding::Vector(_, src, _) = self.lookup(p, id)? else {
                    unreachable!()
                };
                clone = Some(src);
                Imm(0)
            }
            [(false, count)] => {
                let n = self.value(count, Ty::U64)?;
                self.guard(
                    count.0,
                    Gt,
                    n,
                    Imm(isize::MAX as u64 / stride),
                    "vector is too large",
                )?;
                n
            }
            _ => {
                return err(
                    p,
                    "arity",
                    format!("{f} accepts an optional initial capacity"),
                )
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
        self.vars
            .insert(name.to_owned(), Binding::Vector(ty, ptr, true));
        self.owners.insert(name.to_owned());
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
        args: &[(bool, Expr)],
    ) -> Res<Option<(Ty, Val)>> {
        let Some((marker, Expr(pos, E::Var(id)))) = args.first() else {
            return err(p, "buffer_argument", format!("{name} needs a named vector"));
        };
        if name == "joinText" {
            return self.join_text(p, args).map(Some);
        }
        if !marker {
            return err(
                *pos,
                "borrow_mode",
                format!("add mut before '{id}' for {name}"),
            );
        }
        if name == "sort" {
            self.sort_list(p, id, args)?;
            return Ok(None);
        }
        let Binding::Vector(ty, ptr, write) = self.lookup(*pos, id)? else {
            return err(*pos, "type_mismatch", format!("{name} expects a vector"));
        };
        if !write {
            return err(*pos, "read_only", "vector mutation requires mut");
        }
        let stride = if ty == Ty::ByteVector { 1 } else { 8 };
        match (name, args) {
            ("clear", [_]) => {
                if ty == Ty::StringVector {
                    self.code
                        .push(Call(None, "vx_strings_clear".into(), vec![ptr]));
                } else {
                    self.code.push(StoreWord(ptr, Imm(1), Imm(0)));
                }
                Ok(None)
            }
            ("push", [_, (false, item)]) => {
                let (kind, value) = self.expr(item)?;
                if ty == Ty::ByteVector && kind == Ty::Str {
                    self.append_bytes(ptr, item, value);
                    return Ok(None);
                }
                if ty == Ty::StringVector {
                    expect(item.0, Ty::Str, kind)?;
                    self.keep(value);
                } else {
                    expect(item.0, Ty::U64, kind)?;
                }
                if stride == 1 {
                    self.guard(item.0, Gt, value, Imm(255), "byte exceeds 255")?;
                }
                self.code.push(Push(ptr, value, stride));
                Ok(None)
            }
            ("pop", [_]) => {
                let r = self.reg();
                self.code.push(Pop(r, ptr, stride));
                if ty == Ty::StringVector {
                    self.temps.push(Reg(r));
                    return Ok(Some((Ty::Str, Reg(r))));
                }
                Ok(Some((Ty::U64, Reg(r))))
            }
            _ => err(
                p,
                "arity",
                if name == "push" {
                    "use push(mut items, value)"
                } else if name == "pop" {
                    "use pop(mut items)"
                } else {
                    "use clear(mut items)"
                },
            ),
        }
    }
}
