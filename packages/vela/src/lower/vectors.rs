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

#[cfg(not(vela_bootstrap))]
fn vector_update(vars: &Scope, name: &str, id: &str, args: Args) -> u8 {
    if !args.first().unwrap().0 {
        return b'M';
    }
    if name == "sort" && args.len() != 1 {
        return b'A';
    }
    match (name, vars.get(id)) {
        (_, None | Some(Binding::Moved | Binding::Loaned | Binding::Unknown)) => b'?',
        (_, Some(Binding::Vector(_, _, false))) |
        ("sort", Some(Binding::Buffer(_, _, _, false))) => b'R',
        ("sort", Some(Binding::Buffer(Ty::Floats, ..))) => b'F',
        ("sort", Some(Binding::Buffer(Ty::Bytes, ..) | Binding::Vector(Ty::ByteVector, ..))) => b'b',
        ("sort", Some(Binding::Vector(Ty::StringVector, ..))) => b's',
        ("sort", Some(Binding::Buffer(..) | Binding::Vector(..))) => b'w',
        ("clear", Some(Binding::Vector(..))) if args.len() != 1 => b'A',
        ("clear", Some(Binding::Vector(Ty::StringVector, ..))) => b'C',
        ("clear", Some(Binding::Vector(..))) => b'Z',
        ("push", Some(Binding::Vector(..))) if !matches!(args.exact(), Some([_, (false, _)])) => b'A',
        ("push", Some(Binding::Vector(Ty::StringVector, ..))) => b'S',
        ("push", Some(Binding::Vector(Ty::ByteVector, ..))) => b'B',
        ("push", Some(Binding::Vector(..))) => b'W',
        _ => b'T',
    }
}

#[cfg(vela_bootstrap)]
fn vector_update(vars: &Scope, name: &str, id: &str, args: Args) -> u8 {
    extern "C" {
        #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_vector_update")]
        fn vela_vector_update(
            nodes: *const u64, nodes_len: usize,
            receiver: *const u8, receiver_len: usize,
            names: *const u8, names_len: usize,
            scope: *const u64, scope_len: usize,
            first: u64, count: usize, op: u64,
        ) -> u64;
    }
    let (_, first) = args.first().unwrap();
    let nodes = &first.tree.words;
    let (names, scope) = vars.names.words();
    // SAFETY: all four slices are live and immutable during this call.
    let action = unsafe {
        vela_vector_update(
            nodes.as_ptr(), nodes.len(), id.as_ptr(), id.len(),
            names.as_ptr(), names.len(), scope.as_ptr(), scope.len(),
            first.id.into(), args.len(), name.as_bytes()[0].into(),
        )
    };
    u8::try_from(action).expect("invalid vector update action")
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
        let read = join || name == "pop";
        let update = if read { 0 } else { vector_update(&self.vars, name, id, args) };
        if (name == "pop" && !marker) || update == b'M' {
            return err(
                pos,
                "borrow_mode",
                format!("add mut before '{id}' for {name}"),
            );
        }
        if update == b'A' {
            let usage = match name {
                "sort" => "use sort(mut items)",
                "clear" => "use clear(mut items)",
                _ => "use push(mut items, value)",
            };
            return err(p, "arity", usage);
        }
        let binding = self.lookup(if name == "sort" { p } else { pos }, id)?;
        if read {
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
        match (update, binding) {
            (b'T', _) if name == "sort" => return err(p, "type_mismatch", "sort expects a vector or buffer"),
            (b'T', _) => return err(pos, "type_mismatch", format!("{name} expects a vector")),
            (b'R', _) if name == "sort" => return err(p, "read_only", "sorting requires a mutable borrow"),
            (b'R', _) => return err(pos, "read_only", "vector mutation requires mut"),
            (b'F', _) => return err(p, "type_mismatch", "sort orders unsigned words and bytes, an f64[] needs its own loop"),
            (b's', b) => self.sort_list(b, "vx_sort_strings"),
            (b'b', b) => self.sort_list(b, "vx_sort_bytes"),
            (b'w', b) => self.sort_list(b, "vx_sort_words"),
            (b'C', Binding::Vector(_, ptr, _)) => {
                self.code.push(Call(None, "vx_strings_clear".into(), vec![ptr]));
            }
            (b'Z', Binding::Vector(_, ptr, _)) => self.code.push(StoreWord(ptr, Imm(1), Imm(0))),
            (b'S' | b'B' | b'W', Binding::Vector(_, ptr, _)) => {
                let (_, item) = args.iter().nth(1).unwrap();
                let (kind, value) = self.expr(item)?;
                if update == b'B' && kind == Ty::Str {
                    self.append_bytes(ptr, item, value);
                    return Ok(None);
                }
                if update == b'S' {
                    expect(item.pos(), Ty::Str, kind)?;
                    self.keep(value);
                } else {
                    expect(item.pos(), Ty::U64, kind)?;
                }
                let stride = if update == b'B' { 1 } else { 8 };
                if stride == 1 {
                    self.guard(item.pos(), Gt, value, Imm(255), "byte exceeds 255")?;
                }
                self.code.push(Push(ptr, value, stride));
            }
            _ => unreachable!("invalid vector update action"),
        }
        Ok(None)
    }
}
