use super::*;

#[cfg(vela_bootstrap)]
#[path = "flow_stage.rs"]
mod flow_stage;

// Seed fallback with the same classification as bootstrap/flow.vel.
#[cfg(not(vela_bootstrap))]
mod flow_stage {
    pub(super) fn flow(mode: u8, a: u64, b: u64) -> u8 {
        match (mode, a, b) {
            (b'A', 0, _) => b'N',
            (b'A', 1, _) => b'S',
            (b'A', 2, _) => b'W',
            (b'A', 3, _) => b'B',
            (b'A', 4, _) => b'M',
            (b'A', 5, _) => b'L',
            (b'A', _, _) => b'R',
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
        self.owners.insert(name.to_string());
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
                if self.vars.contains_key(target) {
                    return err(p, "buffer_rebind", "use a fresh name for the new owner");
                }
                if !self.owners.remove(source) {
                    return err(
                        p,
                        "move_scope",
                        "move requires a buffer owned by this block",
                    );
                }
                self.vars.insert(source.to_string(), Moved);
                self.vars.insert(target.to_string(), owner);
                self.owners.insert(target.to_string());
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
                        self.owners.insert(name.to_string());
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
                        self.owners.insert(name.to_string());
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
                let (ty, v) = match self.vars.get(name).cloned() {
                    Some(Scalar(t @ Ty::Checked(_), _, true)) => {
                        let value = self.value(e, t.clone())?;
                        (t, value)
                    }
                    _ => self.expr(e)?,
                };
                let current = self.vars.get(name).cloned();
                let kind = match &current {
                    None => 0,
                    Some(Scalar(_, _, true)) => 1,
                    Some(Element(Ty::Words | Ty::Floats, _, _, true)) => 2,
                    Some(Element(_, _, _, true)) => 3,
                    Some(Moved) => 4,
                    Some(Loaned) => 5,
                    Some(_) => 6,
                };
                match (stage::flow(b'A', kind, 0), current) {
                    (b'S', Some(Scalar(t, r, _))) => {
                        expect(p, t.clone(), ty)?;
                        self.note_text(p, name, r, v);
                        self.bind_value(&t, r, v, false, fresh)
                    }
                    (b'W', Some(Element(element, base, i, _))) => {
                        expect(p, if element == Ty::Floats { Ty::F64 } else { Ty::U64 }, ty)?;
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
                match self.lookup(p, name)? {
                    Vector(ty, ptr, write) => {
                        if !write {
                            return err(p, "read_only", "vector mutation requires mut");
                        }
                        let i = self.value(index, Ty::U64)?;
                        if ty == Ty::StringVector {
                            let value = self.value(e, Ty::Str)?;
                            let base = self.vector_data(index.pos(), ptr, i)?;
                            self.keep(value);
                            let old = self.reg();
                            self.code.push(LoadWord(old, base, i));
                            self.code.push(StoreWord(base, i, value));
                            self.release(Reg(old));
                            return Ok(false);
                        }
                        let v = self.value(e, Ty::U64)?;
                        // Evaluating either expression can resize this vector.
                        let base = self.vector_data(index.pos(), ptr, i)?;
                        if ty == Ty::ByteVector {
                            self.guard(e.pos(), Gt, v, Imm(255), "byte exceeds 255")?;
                            self.code.push(Store(base, i, v));
                        } else {
                            self.code.push(StoreWord(base, i, v));
                        }
                        return Ok(false);
                    }
                    WordMap(ptr, true) => {
                        let key = self.value(index, Ty::U64)?;
                        let v = self.value(e, Ty::U64)?;
                        self.code
                            .push(Call(None, "vx_word_set".into(), vec![ptr, key, v]));
                        return Ok(false);
                    }
                    Dict(ptr, true) => {
                        let key = self.value(index, Ty::Str)?;
                        let v = self.value(e, Ty::U64)?;
                        self.code
                            .push(Call(None, "vx_dict_set".into(), vec![ptr, key, v]));
                        return Ok(false);
                    }
                    WordMap(_, false) | Dict(_, false) => {
                        return err(p, "read_only", "dictionary mutation requires mut")
                    }
                    Buffer(ty @ (Ty::Words | Ty::Floats), base, len, true) => {
                        let i = self.value(index, Ty::U64)?;
                        self.guard(index.pos(), Ge, i, len, "array index out of bounds")?;
                        let v = self.value(e, if ty == Ty::Floats { Ty::F64 } else { Ty::U64 })?;
                        self.code.push(StoreWord(base, i, v));
                        return Ok(false);
                    }
                    _ => {}
                }
                let (base, len) = self.buffer(p, name, true)?;
                let i = self.value(index, Ty::U64)?;
                self.guard(index.pos(), Ge, i, len, "byte index out of bounds")?;
                let v = self.value(e, Ty::U64)?;
                self.guard(e.pos(), Gt, v, Imm(255), "byte exceeds 255")?;
                self.code.push(Store(base, i, v));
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
            S::Each(name, write, source, body) => {
                let original = self.lookup(p, source)?;
                if let Vector(ty, ptr, writable) = original {
                    if write && !writable {
                        return err(p, "read_only", "vector mutation requires mut");
                    }
                    // No resizing through the original name while an element is live.
                    let loan = if write {
                        Loaned
                    } else {
                        Vector(ty.clone(), ptr, false)
                    };
                    let old = self.vars.insert(source.to_string(), loan).unwrap();
                    let kind = if ty == Ty::StringVector {
                        if write {
                            return err(p, "read_only", "replace a string by index outside iteration");
                        }
                        Ty::Str
                    } else if ty == Ty::Vector {
                        Ty::Words
                    } else {
                        Ty::Bytes
                    };
                    let base = self.vector_slot(ptr, 0);
                    let len = self.vector_slot(ptr, 1);
                    self.loop_body(p, name, Imm(0), len, Some((kind, base, write)), body)?;
                    self.vars.insert(source.to_string(), old);
                    return Ok(false);
                }
                let immutable = matches!(original, Scalar(Ty::Str | Ty::Blob, ..));
                let kind = if let Buffer(ty @ (Ty::Words | Ty::Floats), ..) = &original {
                    ty.clone()
                } else {
                    Ty::Bytes
                };
                if immutable && write {
                    return err(p, "read_only", "strings and Blobs are immutable");
                }
                let (base, len) = self.read_bytes(p, source)?;
                if write {
                    self.buffer(p, source, true)?;
                }
                if immutable {
                    let old = self
                        .vars
                        .insert(
                            source.to_string(),
                            Scalar(
                                if matches!(original, Scalar(Ty::Blob, ..)) { Ty::Blob } else { Ty::Str },
                                match base {
                                    Reg(r) => r,
                                    _ => unreachable!(),
                                },
                                false,
                            ),
                        )
                        .unwrap();
                    self.loop_body(p, name, Imm(0), len, Some((Ty::Bytes, base, false)), body)?;
                    self.vars.insert(source.to_string(), old);
                    return Ok(false);
                }
                let old = self
                    .vars
                    .insert(
                        source.to_string(),
                        if write {
                            Loaned
                        } else {
                            Buffer(kind.clone(), base, len, false)
                        },
                    )
                    .unwrap();
                self.loop_body(p, name, Imm(0), len, Some((kind, base, write)), body)?;
                self.vars.insert(source.to_string(), old);
            }
        }
        Ok(false)
    }
}
