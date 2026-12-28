use super::*;

impl Ctx<'_> {
    pub(super) fn call(
        &mut self,
        p: Pos,
        name: &str,
        args: &[(bool, Expr)],
    ) -> Res<Option<(Ty, Val)>> {
        if matches!(name, "sqrt" | "popcount") {
            let [(false, arg)] = args else {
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
            let [(false, arg)] = args else {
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
        if let Some(result) = self.builtin(p, name, args)? {
            return Ok(result);
        }
        if name == "print" {
            let [(false, arg)] = args else {
                return err(p, "arity", "print takes one argument");
            };
            match &arg.1 {
                E::Str(s) => self.code.push(Text(s.clone())),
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
                        _ => self.code.push(Print(v, t == Ty::Bool)),
                    }
                }
            }
            return Ok(None);
        }
        if name == "text" {
            let [(false, arg)] = args else {
                return err(p, "arity", "text takes a number");
            };
            return self.number_text(arg, None).map(Some);
        }
        if name == "contains" {
            let [(false, a), (false, b)] = args else {
                return err(p, "arity", "contains takes two strings");
            };
            let haystack = self.value(a, Ty::Str)?;
            let needle = self.value(b, Ty::Str)?;
            return Ok(Some((
                Ty::Bool,
                self.native("vx_contains", vec![haystack, needle]),
            )));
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
            self.regs += rec.fields.len();
            for (i, ((marker, arg), field)) in args.iter().zip(rec.fields).enumerate() {
                if *marker {
                    return err(arg.0, "borrow_mode", "struct fields take values");
                }
                let fresh = self.regs;
                let value = self.value(arg, field.ty.clone())?;
                if rec.layout.tracked(i) {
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
        let Some(f) = indirect
            .as_ref()
            .map(|(_, f, _)| f)
            .or_else(|| self.sigs.get(name).copied())
        else {
            return err(
                p,
                "unknown_function",
                format!("undefined function '{name}'"),
            );
        };
        if args.len() != f.params.len() {
            return err(
                p,
                "arity",
                format!(
                    "'{name}' expects {} arguments, got {}",
                    f.params.len(),
                    args.len()
                ),
            );
        }
        let mut words = Vec::new();
        let mut loans = HashMap::new();
        for (param, (mutable, e)) in f.params.iter().zip(args) {
            if param.mutable != *mutable {
                return err(
                    e.0,
                    "borrow_mode",
                    format!(
                        "{} mut for parameter '{}'",
                        if param.mutable { "add" } else { "remove" },
                        param.name
                    ),
                );
            }
            if let Ty::Callback(inputs, output) = &param.ty {
                words.push(self.function_ref(e, inputs, output)?);
            } else if let Ty::Scoped(inputs, output) = &param.ty {
                words.extend(self.scoped_ref(e, inputs, output)?);
            } else if param.ty.collection() {
                if param.ty == Ty::Bytes && self.blob_loan(e, *mutable, &mut words)? {
                    continue;
                }
                let var = match &e.1 {
                    E::Var(var) => var,
                    E::Index(var, _) if matches!(param.ty, Ty::Vector | Ty::ByteVector) => var,
                    _ => return err(
                        e.0,
                        "buffer_argument",
                        format!("expected a named {} argument", param.ty),
                    ),
                };
                // A mutable row loan reserves its entire table for this call.
                if let Some(prior) = loans.insert(var, *mutable) {
                    if prior || *mutable {
                        return err(
                            e.0,
                            "borrow_conflict",
                            format!("'{var}' needs exclusive access for this call"),
                        );
                    }
                }
                if let E::Index(_, index) = &e.1 {
                    let (ty, row) = self.row(e.0, var, index, *mutable)?;
                    expect(e.0, param.ty.clone(), ty)?;
                    words.push(row);
                    continue;
                }
                match self.lookup(e.0, var)? {
                    Binding::Reactor(ptr, write) if param.ty == Ty::Reactor => {
                        if *mutable && !write {
                            return err(e.0, "read_only", "reactor mutation requires mut");
                        }
                        words.push(ptr);
                    }
                    Binding::Socket(ptr, write) if param.ty == Ty::Socket => {
                        if *mutable && !write {
                            return err(e.0, "read_only", "socket mutation requires mut");
                        }
                        words.push(ptr);
                    }
                    Binding::WordMap(ptr, write) if param.ty == Ty::WordMap => {
                        if *mutable && !write {
                            return err(e.0, "read_only", "word map mutation requires mut");
                        }
                        words.push(ptr);
                    }
                    Binding::Dict(ptr, write) if param.ty == Ty::Dict => {
                        if *mutable && !write {
                            return err(e.0, "read_only", "dictionary mutation requires mut");
                        }
                        words.push(ptr);
                    }
                    Binding::Rows(ty, ptr, write) => {
                        expect(e.0, param.ty.clone(), ty)?;
                        if *mutable && !write {
                            return err(e.0, "read_only", "row mutation requires mut");
                        }
                        words.push(ptr);
                    }
                    Binding::Vector(ty, ptr, write) => {
                        expect(e.0, param.ty.clone(), ty)?;
                        if *mutable && !write {
                            return err(e.0, "read_only", "vector mutation requires mut");
                        }
                        words.push(ptr);
                    }
                    Binding::Buffer(ty, ..) => {
                        expect(e.0, param.ty.clone(), ty)?;
                        let (base, len) = self.buffer(e.0, var, *mutable)?;
                        words.extend([base, len]);
                    }
                    _ => return err(e.0, "not_buffer", format!("expected {}", param.ty)),
                }
            } else {
                let v = self.value(e, param.ty.clone())?;
                words.extend(layout::of(&param.ty, self.records).parts(v));
            }
        }
        // A trusted adapter follows the same word and ownership rules as
        // a Vela callee, including both independently owned Result strings.
        if indirect.is_none() && !f.external {
            if let Some(v) = self.inline_leaf(f, &words)? {
                return Ok(Some((f.ret.clone(), v)));
            }
        }
        let shape = layout::of(&f.ret, self.records);
        let n = shape.words;
        let start = self.regs;
        self.regs += n;
        if let Some((target, _, environment)) = &indirect {
            words.extend(*environment);
            self.code
                .push(Indirect((start..start + n).collect(), *target, words));
        } else {
            let symbol = if f.external {
                format!("vx_ext_{}", name.rsplit('.').next().unwrap())
            } else {
                crate::runtime::symbol(name)
            };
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
        Ok((n != 0).then(|| (f.ret.clone(), Reg(start))))
    }
}
