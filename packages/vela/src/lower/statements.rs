use super::*;

#[cfg(vela_bootstrap)]
#[path = "flow_stage.rs"]
mod flow_stage;

// Seed fallback with the same classification as bootstrap/flow.vel.
#[cfg(not(vela_bootstrap))]
mod flow_stage {
    use super::*;

    pub(super) fn target(s: Stmt<'_>, vars: &Scope) -> u8 {
        use Binding::*;
        match s.node() {
            S::Move(target, source) => {
                if vars.contains_key(target) { b'r' }
                else if !vars.can_move(source) { b'o' }
                else { b'M' }
            }
            S::Assign(name, _) => match vars.get(name) {
                None => b'N',
                Some(Scalar(Ty::Checked(_), _, true)) => b'C',
                Some(Scalar(_, _, true)) => b'S',
                Some(Element(Ty::Words, _, _, true)) => b'W',
                Some(Element(Ty::Floats, _, _, true)) => b'F',
                Some(Element(_, _, _, true)) => b'B',
                Some(Moved) => b'M',
                Some(Loaned) => b'L',
                Some(_) => b'R',
            },
            S::SetIndex(name, ..) => match vars.get(name).expect("indexed target") {
                Buffer(.., false) => b'b',
                Buffer(Ty::Words, ..) => b'W',
                Buffer(Ty::Floats, ..) => b'F',
                Buffer(..) => b'B',
                Vector(.., false) => b'v',
                Vector(Ty::StringVector, ..) => b'S',
                Vector(Ty::ByteVector, ..) => b'U',
                Vector(..) => b'V',
                Dict(_, false) | WordMap(_, false) => b'd',
                Dict(..) => b'D',
                WordMap(..) => b'H',
                Scalar(Ty::Blob, ..) => b'i',
                _ => b'x',
            },
            _ => unreachable!("invalid statement target"),
        }
    }

    pub(super) fn flow(mode: u8, a: u64, b: u64) -> u8 {
        match (mode, a, b) {
            (b'E', 0, _) => b'b',
            (b'E', 1, 0) => b'c',
            (b'E', 1, _) => b'r',
            (b'E', 2, _) => b'q',
            (b'E', _, _) => b'u',
            (b'R', _, 1..) => b'M',
            (b'R', 1.., _) => b'B',
            _ => b'V',
        }
    }
}
use flow_stage as stage;

impl Ctx<'_> {
    pub(super) fn array(
        &mut self,
        p: Pos,
        name: &str,
        n: usize,
        values: Option<Args<'_>>,
    ) -> Res<()> {
        if self.vars.contains_key(name) {
            return err(p, "buffer_rebind", "use a fresh name for a new buffer");
        }
        if n > 16384 - self.storage {
            return err(
                p,
                "buffer_limit",
                "local byte storage exceeds 16384 bytes per function",
            );
        }
        let r = self.reg();
        let base = Reg(r);
        self.code.push(Address(r, self.storage));
        self.storage += n;
        if let Some(values) = values {
            for (i, (_, e)) in values.iter().enumerate() {
                let v = self.value(e, Ty::U64)?;
                self.guard(e.pos(), Gt, v, Imm(255), "byte exceeds 255")?;
                self.code.push(Store(base, Imm(i as u64), v));
            }
        } else if n > 0 {
            self.code.push(Zero(base, n))
        }
        self.vars.insert(
            name.to_string(),
            Binding::Buffer(Ty::Bytes, base, Imm(n as u64), true),
        );
        Ok(())
    }
    pub(super) fn stmt(&mut self, s: Stmt<'_>) -> Res<bool> {
        use Binding::*;
        let p = s.pos();
        match s.node() {
            S::SetField(name, field, e) => {
                let (ty, dst, write) = self.field(p, name, field)?;
                if !write {
                    return err(
                        p,
                        "read_only",
                        "struct parameters are read-only, assign a local copy first",
                    );
                }
                let fresh = self.regs;
                let v = self.value(e, ty.clone())?;
                self.bind_value(&ty, dst, v, false, fresh);
            }
            S::Move(target, source) => {
                let owner = self.lookup(p, source)?;
                match stage::target(s, &self.vars) {
                    b'M' => {}
                    b'r' => return err(p, "buffer_rebind", "use a fresh name for the new owner"),
                    b'o' => return err(p, "move_scope", "move requires a buffer owned by this block"),
                    _ => unreachable!("invalid Vela move plan"),
                }
                self.vars.insert(source.to_string(), Moved);
                self.vars.insert(target.to_string(), owner);
            }
            S::Assign(name, e) => {
                let node = e.node();
                if let E::Array(items) = node {
                    self.array(p, name, items.len(), Some(items))?;
                    return Ok(false);
                }
                if let E::Call(f, args) = node {
                    if matches!(f, "net.socket" | "net.reactor") {
                        if !args.is_empty() {
                            return err(e.pos(), "arity", format!("{f} takes no arguments"));
                        }
                        if self.vars.contains_key(name) {
                            return err(p, "buffer_rebind", format!("use a fresh name for {f}()"));
                        }
                        if f == "net.socket" {
                            let ptr = self.native("vx_net_new", vec![]);
                            self.vars.insert(name.to_string(), Socket(ptr, true));
                            self.drops.push(DropAction::Socket(ptr));
                        } else {
                            let ptr = self.native("vx_net_reactor", vec![]);
                            self.vars.insert(name.to_string(), Reactor(ptr, true));
                            self.drops.push(DropAction::Reactor(ptr));
                        }
                        return Ok(false);
                    }
                    if matches!(f, "vectors" | "byteVectors") {
                        self.new_rows(p, name, f, args)?;
                        return Ok(false);
                    }
                    if matches!(f, "vector" | "byteVector" | "stringVector") {
                        self.new_vector(p, name, f, args)?;
                        return Ok(false);
                    }
                    if matches!(f, "dict" | "wordMap") {
                        if self.vars.contains_key(name) {
                            return err(p, "buffer_rebind", "use a fresh name for a dictionary");
                        }
                        let capacity = if args.is_empty() {
                            Imm(0)
                        } else if let Some([(false, count)]) = args.exact() {
                            self.value(count, Ty::U64)?
                        } else {
                            return err(
                                e.pos(),
                                "arity",
                                format!("{f} accepts an optional initial capacity"),
                            );
                        };
                        if f == "wordMap" {
                            let ptr = self.native("vx_word_new", vec![capacity]);
                            self.vars.insert(name.to_string(), WordMap(ptr, true));
                            self.drops.push(DropAction::WordMap(ptr));
                        } else {
                            let ptr = if capacity == Imm(0) {
                                self.native("vx_dict_new", vec![])
                            } else {
                                self.native("vx_dict_reserved", vec![capacity])
                            };
                            self.vars.insert(name.to_string(), Dict(ptr, true));
                            self.drops.push(DropAction::Dict(ptr));
                        }
                        return Ok(false);
                    }
                    if self.produces_buffer(f) {
                        self.bind_buffer(p, name, e, f, args)?;
                        return Ok(false);
                    }
                    if f == "bytes" {
                        if let Some([(false, length)]) = args.exact() {
                            if let E::Num(n) = length.node() {
                                self.array(p, name, n as usize, None)?;
                                return Ok(false);
                            }
                        }
                        return err(
                            e.pos(),
                            "buffer_length",
                            "bytes requires one constant length, e.g. bytes(256)",
                        );
                    }
                }
                let fresh = self.regs;
                let plan = stage::target(s, &self.vars);
                let current = self.vars.get(name).cloned();
                // Even a forbidden reassignment checks its right side first.
                let (ty, v) = match (plan, &current) {
                    (b'C', Some(Scalar(t, ..))) => (t.clone(), self.value(e, t.clone())?),
                    _ => self.expr(e)?,
                };
                match (plan, current) {
                    (b'S' | b'C', Some(Scalar(t, r, _))) => {
                        expect(p, t.clone(), ty)?;
                        self.note_text(p, name, r, v);
                        self.bind_value(&t, r, v, false, fresh)
                    }
                    (b'W' | b'F', Some(Element(_, base, i, _))) => {
                        expect(p, if plan == b'F' { Ty::F64 } else { Ty::U64 }, ty)?;
                        self.code.push(StoreWord(base, i, v));
                    }
                    (b'B', Some(Element(_, base, i, _))) => {
                        expect(p, Ty::U64, ty)?;
                        self.guard(p, Gt, v, Imm(255), "byte exceeds 255")?;
                        self.code.push(Store(base, i, v));
                    }
                    (b'M', _) => {
                        return err(
                            p,
                            "use_after_move",
                            format!("ownership of '{name}' was already transferred"),
                        )
                    }
                    (b'L', _) => {
                        return err(p, "borrow_conflict", format!("'{name}' is borrowed"))
                    }
                    (b'R', _) => return err(p, "read_only", format!("cannot reassign '{name}'")),
                    (b'N', None) => {
                        let r = self.regs;
                        self.regs += width(&ty, self.records);
                        self.bind_value(&ty, r, v, true, fresh);
                        self.vars.insert(name.to_string(), Scalar(ty, r, true));
                    }
                    _ => unreachable!("invalid Vela flow code"),
                }
            }
            S::SetIndex(name, index, e) => {
                let binding = self.lookup(p, name)?;
                let plan = stage::target(s, &self.vars);
                match (plan, binding) {
                    (b'S' | b'U' | b'V', Vector(_, ptr, _)) => {
                        let i = self.value(index, Ty::U64)?;
                        let value = self.value(e, if plan == b'S' { Ty::Str } else { Ty::U64 })?;
                        // Evaluating either expression can resize this vector.
                        let base = self.vector_data(index.pos(), ptr, i)?;
                        if plan == b'S' {
                            self.keep(value);
                            let old = self.reg();
                            self.code.push(LoadWord(old, base, i));
                            self.code.push(StoreWord(base, i, value));
                            self.release(Reg(old));
                        } else if plan == b'U' {
                            self.guard(e.pos(), Gt, value, Imm(255), "byte exceeds 255")?;
                            self.code.push(Store(base, i, value));
                        } else {
                            self.code.push(StoreWord(base, i, value));
                        }
                    }
                    (b'H', WordMap(ptr, _)) | (b'D', Dict(ptr, _)) => {
                        let (key_type, call) = if plan == b'H' {
                            (Ty::U64, "vx_word_set")
                        } else {
                            (Ty::Str, "vx_dict_set")
                        };
                        let key = self.value(index, key_type)?;
                        let v = self.value(e, Ty::U64)?;
                        self.code.push(Call(None, call.into(), vec![ptr, key, v]));
                    }
                    (b'W' | b'F', Buffer(_, base, len, _)) => {
                        let i = self.value(index, Ty::U64)?;
                        self.guard(index.pos(), Ge, i, len, "array index out of bounds")?;
                        let v = self.value(e, if plan == b'F' { Ty::F64 } else { Ty::U64 })?;
                        self.code.push(StoreWord(base, i, v));
                    }
                    (b'B', Buffer(_, base, len, _)) => {
                        let i = self.value(index, Ty::U64)?;
                        self.guard(index.pos(), Ge, i, len, "byte index out of bounds")?;
                        let v = self.value(e, Ty::U64)?;
                        self.guard(e.pos(), Gt, v, Imm(255), "byte exceeds 255")?;
                        self.code.push(Store(base, i, v));
                    }
                    (b'd', _) => return err(p, "read_only", "dictionary mutation requires mut"),
                    (b'v', _) => return err(p, "read_only", "vector mutation requires mut"),
                    (b'b', _) => return err(
                        p, "read_only", format!("'{name}' is read-only here, a write requires mut"),
                    ),
                    (b'i', _) => return err(
                        p, "read_only", "a Blob is immutable, use thaw to make a writable copy",
                    ),
                    (b'x', _) => return err(p, "not_buffer", format!("'{name}' must be a u8[]")),
                    _ => unreachable!("invalid Vela indexed write"),
                }
            }
            S::Eval(e) => match e.node() {
                E::Call(name, _) if stage::flow(b'E', !self.produces_buffer(name) as u64, 0) == b'b' => {
                    return err(p, "buffer_context", "assign the returned buffer to a fresh local name")
                }
                E::Call(name, args) => {
                    let result = matches!(self.call(p, name, args)?, Some((Ty::Result | Ty::Checked(_), _)));
                    if stage::flow(b'E', 1, result as u64) == b'r' {
                        return err(
                            p,
                            "unused_result",
                            "handle the Result or propagate it with ?",
                        );
                    }
                }
                E::Unary(op, _) if stage::flow(b'E', if op.as_str() == "?" { 2 } else { 3 }, 0) == b'q' => {
                    self.expr(e)?;
                }
                _ => return err(p, "unused", "expected an assignment or function call"),
            },
            S::ReturnMove(name) => {
                self.return_buffer(p, None, Some(name))?;
                return Ok(true);
            }
            S::Return(e) if stage::flow(b'R', matches!(self.ret, Ty::Bytes | Ty::Words | Ty::Floats) as u64, 0) == b'B' => {
                self.return_buffer(p, e, None)?;
                return Ok(true);
            }
            S::Return(e) => {
                let mut words = vec![];
                if let Some(e) = e {
                    let v = self.value(e, self.ret.clone())?;
                    let shape = layout::of(&self.ret, self.records);
                    words = shape.parts(v).collect();
                    for (i, &word) in words.iter().enumerate() {
                        if shape.tracked(i) {
                            self.keep(word)
                        }
                    }
                } else {
                    expect(p, self.ret.clone(), Ty::Void)?
                }
                self.finish(0);
                self.cleanup(0);
                if words.len() > 1 {
                    self.code.push(Yield(words))
                } else {
                    self.code.push(Return(words.first().copied()))
                }
                return Ok(true);
            }
            S::If(e, yes, no) => {
                let alt = self.label();
                let end = self.label();
                self.branch_false(e, alt)?;
                let branch = self.code.len() - 1;
                let limit = self.regs;
                let a = self.block(yes)?;
                if !a && !no.is_empty() {
                    self.code.push(Jump(end))
                }
                let split = self.code.len();
                self.code.push(Mark(alt));
                let b = self.block(no)?;
                if !a && no.is_empty() {
                    crate::opt::masked_fold(&mut self.code, branch, limit, &mut self.regs);
                } else if !a
                    && (b
                        || !crate::opt::select_diamond(
                            &mut self.code,
                            branch,
                            split,
                            limit,
                            &mut self.regs,
                        ))
                {
                    self.code.push(Mark(end));
                }
                return Ok(a && b);
            }
            S::Match(subject, arms) => return self.match_enum(p, subject, arms),
            S::Break => return self.jump(p, true),
            S::Continue => return self.jump(p, false),
            S::Constant(name, text) => {
                let r = self.reg();
                self.code.push(Literal(r, text.to_string()));
                self.vars.insert(name.to_string(), Scalar(Ty::Str, r, false));
            }
            S::While(e, body) => {
                let top = self.label();
                let end = self.label();
                let from = self.code.len();
                self.enter_loop(p, None);
                self.code.push(Mark(top));
                self.branch_false(e, end)?;
                // continue tests the condition again.
                self.enter_exit(Some((end, top)));
                let exits = self.block(body);
                self.leave_exit();
                if !exits? {
                    self.code.push(Jump(top))
                }
                self.code.push(Mark(end));
                self.explain_while(p, from);
                self.leave_loop();
            }
            S::Range(name, from, to, body) => {
                let start = self.value(from, Ty::U64)?;
                let stop = self.value(to, Ty::U64)?;
                self.finish(0);
                self.loop_body(p, name, start, stop, None, body)?;
            }
            S::Each(name, write, source, body) => self.each(p, name, write, source, body)?,
        }
        Ok(false)
    }
}
