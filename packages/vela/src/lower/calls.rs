use super::*;

#[cfg(vela_bootstrap)]
#[path = "call_stage.rs"]
mod stage;
#[cfg(vela_bootstrap)]
use stage::verdict;

// Ordinary mirror of bootstrap/callcheck.vel for the seed compiler.
#[cfg(not(vela_bootstrap))]
fn verdict(stage: u64, a: u64, b: u64) -> u64 {
    match stage {
        1 => u64::from(a != b),
        2 if a == b => 0,
        2 => 2 + u64::from(a != 1),
        3 => 4 * u64::from(a > 1),
        _ => 5 * u64::from(a == 2 || (a == 1 && b == 1)),
    }
}

impl Ctx<'_> {
    pub(super) fn call(
        &mut self,
        p: Pos,
        name: &str,
        args: Args,
    ) -> Res<Option<(Ty, Val)>> {
        if matches!(name, "sqrt" | "popcount") {
            let Some([(false, arg)]) = args.exact() else {
                return err(p, "arity", format!("{name} expects one argument"));
            };
            let ty = if name == "sqrt" { Ty::F64 } else { Ty::U64 };
            let value = self.value(arg, ty.clone())?;
            let r = self.reg();
            self.code.push(if ty == Ty::F64 {
                Sqrt(r, value)
            } else {
                Popcount(r, value)
            });
            return Ok(Some((ty, Reg(r))));
        }
        if matches!(name, "floatBits" | "fromBits") {
            let Some([(false, arg)]) = args.exact() else {
                return err(p, "arity", format!("{name} expects one argument"));
            };
            let (src, dst) = if name == "floatBits" {
                (Ty::F64, Ty::U64)
            } else {
                (Ty::U64, Ty::F64)
            };
            return Ok(Some((dst, self.value(arg, src)?)));
        }
        if matches!(name, "i64" | "u64" | "f64") {
            return self.convert_number(p, name, args).map(Some);
        }
        if self.is_view(name) {
            return self.misplaced_view(p);
        }
        if let Some(result) = self.builtin(p, name, args)? {
            return Ok(result);
        }
        if name == "print" {
            let Some([(false, arg)]) = args.exact() else {
                return err(p, "arity", "print takes one argument");
            };
            match arg.node() {
                E::Str(s) => self.code.push(Text(s.into())),
                _ => {
                    let (t, v) = self.expr(arg)?;
                    match t {
                        Ty::Str => self.code.push(Call(None, "puts".into(), vec![v])),
                        Ty::Blob => return err(p, "print_type", "use hex.encode to print a Blob"),
                        Ty::I64 | Ty::F64 => self.print_number(t, v),
                        Ty::Result | Ty::Checked(_) => {
                            return err(p, "print_type", "print a Result field or use ?")
                        }
                        Ty::Struct(_) => {
                            return err(p, "print_type", "print a field of the struct")
                        }
                        Ty::Enum(_) => {
                            return err(p, "print_type", "print u64(value) or a string chosen with match")
                        }
                        _ => self.code.push(Print(v, t == Ty::Bool)),
                    }
                }
            }
            return Ok(None);
        }
        if name == "text" {
            let Some([(false, arg)]) = args.exact() else {
                return err(p, "arity", "text takes a number");
            };
            return self.number_text(arg, None).map(Some);
        }
        if name == "contains" {
            let Some([(false, a), (false, b)]) = args.exact() else {
                return err(p, "arity", "contains takes two strings");
            };
            let haystack = self.value(a, Ty::Str)?;
            let needle = self.value(b, Ty::Str)?;
            return Ok(Some((
                Ty::Bool,
                self.native("vx_contains", vec![haystack, needle]),
            )));
        }
        if self.names.enums.contains_key(name) {
            return self.convert_enum(p, name, args).map(Some);
        }
        if let Some(&rec) = self.records.get(name) {
            if args.len() != rec.fields.len() {
                return err(
                    p,
                    "arity",
                    format!("'{name}' needs {} fields", rec.fields.len()),
                );
            }
            let start = self.regs;
            self.regs += rec.layout.words;
            for (k, ((marker, arg), field)) in args.iter().zip(rec.fields).enumerate() {
                if marker {
                    return err(arg.pos(), "borrow_mode", "struct fields take values");
                }
                let fresh = self.regs;
                let value = self.value(arg, field.ty.clone())?;
                let i = nested::offset(rec.fields, k, self.records);
                if let Ty::Struct(_) = field.ty {
                    // A nested struct owns nothing, so copy its words.
                    for (w, word) in layout::of(&field.ty, self.records).parts(value).enumerate() {
                        self.code.push(Copy(start + i + w, word))
                    }
                } else if rec.layout.tracked(i) {
                    self.code.push(Copy(start + i, value))
                } else {
                    self.assign(start + i, value, fresh)
                }
            }
            return Ok(Some((Ty::Struct(name.into()), Reg(start))));
        }
        if name == "main" {
            return err(p, "entry", "main cannot be called directly");
        }
        let indirect = self.callback_signature(name, p);
        let direct = match indirect {
            Some(_) => None,
            None => self.sigs.get(name).copied(),
        };
        let (params, ret) = match (&indirect, direct) {
            (Some((_, params, ret, _)), _) => (params, ret),
            (None, Some(f)) => (&f.params, &f.ret),
            (None, None) => {
                return err(
                    p,
                    "unknown_function",
                    format!("undefined function '{name}'"),
                )
            }
        };
        if verdict(1, params.len() as u64, args.len() as u64) == 1 {
            return err(
                p,
                "arity",
                format!(
                    "'{name}' expects {} arguments, got {}",
                    params.len(),
                    args.len()
                ),
            );
        }
        let mut words = Vec::with_capacity(args.len());
        let mut loans = HashMap::new();
        for (param, (mutable, e)) in params.iter().zip(args.iter()) {
            let mode = verdict(2, param.mutable.into(), mutable.into());
            if mode != 0 {
                return err(
                    e.pos(),
                    "borrow_mode",
                    format!(
                        "{} mut for parameter '{}'",
                        if mode == 2 { "add" } else { "remove" },
                        param.name
                    ),
                );
            }
            if let Ty::Callback(inputs, output) = &param.ty {
                words.push(self.function_ref(e, inputs, output)?);
            } else if let Ty::Scoped(inputs, output) = &param.ty {
                words.extend(self.scoped_ref(e, inputs, output)?);
            } else if param.ty.collection() {
                if param.ty == Ty::Bytes && self.blob_loan(e, mutable, &mut words)? {
                    continue;
                }
                if param.ty == Ty::Bytes {
                    if let Some(source) = self.byte_view(e, mutable, &mut words)? {
                        // A view shares its source, so a mut loan of it conflicts.
                        if let Some(var) = source {
                            if loans.insert(var, false).is_some_and(|m| m) {
                                return err(
                                    e.pos(),
                                    "borrow_conflict",
                                    format!("'{var}' needs exclusive access for this call"),
                                );
                            }
                        }
                        continue;
                    }
                }
                let rows = matches!(param.ty, Ty::Vector | Ty::ByteVector);
                let node = e.node();
                let shape = match node {
                    E::Var(_) => 0,
                    E::Index(..) if rows => 1,
                    E::Index(..) => 2,
                    _ => 3,
                };
                let (E::Var(var) | E::Index(var, _)) = node else {
                    return err(
                        e.pos(),
                        "buffer_argument",
                        format!("expected a named {} argument", param.ty),
                    );
                };
                if verdict(3, shape, 0) == 4 {
                    return err(
                        e.pos(),
                        "buffer_argument",
                        format!("expected a named {} argument", param.ty),
                    );
                }
                // A mutable row loan reserves its entire table for this call.
                let prior = loans.insert(var, mutable).map_or(0, |m| 1 + u64::from(m));
                if verdict(4, prior, mutable.into()) == 5 {
                    return err(
                        e.pos(),
                        "borrow_conflict",
                        format!("'{var}' needs exclusive access for this call"),
                    );
                }
                if let E::Index(_, index) = node {
                    let (ty, row) = self.row(e.pos(), var, index, mutable)?;
                    expect(e.pos(), param.ty.clone(), ty)?;
                    words.push(row);
                    continue;
                }
                match self.lookup(e.pos(), var)? {
                    Binding::Reactor(ptr, write) if param.ty == Ty::Reactor => {
                        if mutable && !write {
                            return err(e.pos(), "read_only", "reactor mutation requires mut");
                        }
                        words.push(ptr);
                    }
                    Binding::Socket(ptr, write) if param.ty == Ty::Socket => {
                        if mutable && !write {
                            return err(e.pos(), "read_only", "socket mutation requires mut");
                        }
                        words.push(ptr);
                    }
                    Binding::WordMap(ptr, write) if param.ty == Ty::WordMap => {
                        if mutable && !write {
                            return err(e.pos(), "read_only", "word map mutation requires mut");
                        }
                        words.push(ptr);
                    }
                    Binding::Dict(ptr, write) if param.ty == Ty::Dict => {
                        if mutable && !write {
                            return err(e.pos(), "read_only", "dictionary mutation requires mut");
                        }
                        words.push(ptr);
                    }
                    Binding::Rows(ty, ptr, write) => {
                        expect(e.pos(), param.ty.clone(), ty)?;
                        if mutable && !write {
                            return err(e.pos(), "read_only", "row mutation requires mut");
                        }
                        words.push(ptr);
                    }
                    Binding::Vector(ty, ptr, write) => {
                        expect(e.pos(), param.ty.clone(), ty)?;
                        if mutable && !write {
                            return err(e.pos(), "read_only", "vector mutation requires mut");
                        }
                        words.push(ptr);
                    }
                    Binding::Buffer(ty, ..) => {
                        expect(e.pos(), param.ty.clone(), ty)?;
                        let (base, len) = self.buffer(e.pos(), var, mutable)?;
                        words.extend([base, len]);
                    }
                    _ => return err(e.pos(), "not_buffer", format!("expected {}", param.ty)),
                }
            } else {
                let v = self.value(e, param.ty.clone())?;
                words.extend(layout::of(&param.ty, self.records).parts(v));
            }
        }
        // A trusted adapter follows the same word and ownership rules as
        // a Vela callee, including both independently owned Result strings.
        if let Some(f) = direct.filter(|f| !f.external && self.recovery.is_none()) {
            if let Some(v) = self.inline_leaf(f, &words)? {
                return Ok(Some((ret.clone(), v)));
            }
        }
        let shape = layout::of(ret, self.records);
        let n = shape.words;
        let start = self.regs;
        self.regs += n;
        if let Some((target, _, _, environment)) = &indirect {
            words.extend(*environment);
            self.code
                .push(Indirect((start..start + n).collect(), *target, words));
        } else {
            let external = direct.is_some_and(|f| f.external);
            let symbol = if external && name.starts_with("http.linuxsys.") {
                format!("vx_host_{}", name.rsplit('.').next().unwrap())
            } else if external {
                format!("vx_ext_{}", name.rsplit('.').next().unwrap())
            } else {
                crate::runtime::symbol(name)
            };
            if let (Some(notes), false) = (&mut self.notes, external) {
                notes.call(p, &symbol);
            }
            if n > 1 {
                self.code
                    .push(Invoke((start..start + n).collect(), symbol, words));
            } else {
                self.code
                    .push(Call((n == 1).then_some(start), symbol, words));
            }
        }
        for i in 0..n {
            if shape.tracked(i) {
                self.temps.push(Reg(start + i))
            }
        }
        Ok((n != 0).then(|| (ret.clone(), Reg(start))))
    }
}
