use super::*;

#[cfg_attr(vela_bootstrap, path = "call_stage.rs")]
#[cfg_attr(not(vela_bootstrap), path = "call_seed.rs")]
mod arguments;

impl Ctx<'_> {
    pub(super) fn call(&mut self, p: Pos, name: &str, args: Args) -> Res<Option<(Ty, Val)>> {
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
                            return err(
                                p,
                                "print_type",
                                "print u64(value) or a string chosen with match",
                            )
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
        let mut words = self.call_words(p, name, params, args)?;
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
            self.code.push(Indirect(
                (start..start + n).collect(),
                *target,
                words,
                environment.is_some(),
            ));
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

    fn call_words(&mut self, p: Pos, name: &str, params: &[Param], args: Args) -> Res<Vec<Val>> {
        // One instruction per parameter plus two words of temporary loan space.
        // Keep ordinary calls on the stack, including calls with stack arguments.
        let mut local = [0; 3 * 16];
        let mut spill;
        let size = 3 * params.len();
        let plan = if size <= local.len() {
            &mut local[..size]
        } else {
            spill = vec![0; size];
            spill.as_mut_slice()
        };
        let Some(count) = arguments::plan(self, params, args, plan) else {
            return err(
                p,
                "arity",
                format!(
                    "'{name}' expects {} arguments, got {}",
                    params.len(),
                    args.len()
                ),
            );
        };
        assert!(count <= MAX_ARG_WORDS, "invalid argument width");
        let mut words = Vec::with_capacity(count);
        for ((param, (write, e)), &code) in params.iter().zip(args.iter()).zip(plan.iter()) {
            let code = u8::try_from(code).expect("invalid argument plan");
            let named = || {
                err(
                    e.pos(),
                    "buffer_argument",
                    format!("expected a named {} argument", param.ty),
                )
            };
            let conflict = |var: &str| {
                err(
                    e.pos(),
                    "borrow_conflict",
                    format!("'{var}' needs exclusive access for this call"),
                )
            };
            match code {
                b'+' | b'-' => {
                    let how = if code == b'+' { "add" } else { "remove" };
                    return err(
                        e.pos(),
                        "borrow_mode",
                        format!("{how} mut for parameter '{}'", param.name),
                    );
                }
                b'C' => {
                    let Ty::Callback(inputs, output) = &param.ty else {
                        unreachable!()
                    };
                    words.push(self.function_ref(e, inputs, output)?);
                }
                b'c' => {
                    let Ty::Scoped(inputs, output) = &param.ty else {
                        unreachable!()
                    };
                    words.extend(self.scoped_ref(e, inputs, output)?);
                }
                b'V' => {
                    let value = self.value(e, param.ty.clone())?;
                    words.extend(layout::of(&param.ty, self.records).parts(value));
                }
                b'L' => {
                    if !self.blob_loan(e, write, &mut words)? {
                        return named();
                    }
                }
                b'W' | b'w' => match self.byte_view(e, write, &mut words)? {
                    Some(Some(var)) if code == b'w' => return conflict(var),
                    Some(_) => (),
                    None => return named(),
                },
                b's' => return named(),
                b'x' => {
                    let (E::Var(var) | E::Index(var, _)) = e.node() else {
                        unreachable!()
                    };
                    return conflict(var);
                }
                b'R' => {
                    let E::Index(var, index) = e.node() else {
                        unreachable!()
                    };
                    let (ty, row) = self.row(e.pos(), var, index, write)?;
                    expect(e.pos(), param.ty.clone(), ty)?;
                    words.push(row);
                }
                _ => self.named_argument(code, e, &param.ty, &mut words)?,
            }
        }
        assert_eq!(words.len(), count, "argument plan disagrees with ABI");
        Ok(words)
    }

    fn named_argument(&self, code: u8, e: Expr, want: &Ty, words: &mut Vec<Val>) -> Res<()> {
        let E::Var(var) = e.node() else {
            unreachable!()
        };
        // Resolve at the point of use for the exact move or loop-loan diagnostic.
        let binding = self.lookup(e.pos(), var)?;
        use Binding::*;
        match (code, binding) {
            (b'B', Buffer(_, base, len, _)) => words.extend([base, len]),
            (
                b'H',
                Reactor(ptr, _)
                | Socket(ptr, _)
                | WordMap(ptr, _)
                | Dict(ptr, _)
                | Rows(_, ptr, _)
                | Vector(_, ptr, _),
            ) => words.push(ptr),
            (b't', Buffer(ty, ..) | Vector(ty, ..) | Rows(ty, ..)) => {
                return err(
                    e.pos(),
                    "type_mismatch",
                    format!("expected {want}, found {ty}"),
                );
            }
            (b'n', _) => return err(e.pos(), "not_buffer", format!("expected {want}")),
            (b'r', Buffer(..)) => {
                return err(
                    e.pos(),
                    "read_only",
                    format!("'{var}' is read-only here, a write requires mut"),
                );
            }
            (b'r', other) => {
                let noun = match other {
                    Reactor(..) => "reactor",
                    Socket(..) => "socket",
                    WordMap(..) => "word map",
                    Dict(..) => "dictionary",
                    Rows(..) => "row",
                    Vector(..) => "vector",
                    _ => unreachable!(),
                };
                return err(
                    e.pos(),
                    "read_only",
                    format!("{noun} mutation requires mut"),
                );
            }
            _ => unreachable!("invalid argument action {code}"),
        }
        Ok(())
    }
}
