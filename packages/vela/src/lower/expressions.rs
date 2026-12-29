use super::*;

impl Ctx<'_> {
    pub(super) fn value(&mut self, e: Expr, want: Ty) -> Res<Val> {
        #[cfg(vela_bootstrap)]
        return Ok(self.typed(e, Some(want))?.1);
        #[cfg(not(vela_bootstrap))]
        self.lower_value(e, want)
    }
    pub(super) fn expr(&mut self, e: Expr) -> Res<(Ty, Val)> {
        #[cfg(vela_bootstrap)]
        return self.typed(e, None);
        #[cfg(not(vela_bootstrap))]
        self.lower_expr(e)
    }
    pub(super) fn lower_value(&mut self, e: Expr, want: Ty) -> Res<Val> {
        if let Ty::Checked(payload) = &want {
            match e.node() {
                E::Call("success", args) => {
                    return Ok(self.success(e.pos(), args, Some(payload))?.1);
                }
                E::Call("failure", _) => {
                    // Use the text ABI to validate and normalize the message.
                    let Reg(pair) = self.value(e, Ty::Result)? else { unreachable!() };
                    return Ok(self.failure(payload, Reg(pair + 1)));
                }
                _ => {}
            }
        }
        if want == Ty::I64 {
            if let E::Num(n) = e.node() {
                return numbers::signed_literal(e.pos(), n);
            }
        }
        let (ty, v) = self.lower_expr(e)?;
        expect(e.pos(), want, ty)?;
        Ok(v)
    }
    pub(super) fn lower_expr(&mut self, e: Expr) -> Res<(Ty, Val)> {
        let p = e.pos();
        match e.node() {
            E::Closure(_) => err(p, "closure_context", "pass the closure directly to a scoped fn parameter"),
            E::Num(n) => Ok((Ty::U64, Imm(n))),
            E::Float(x) => Ok((Ty::F64, Imm(x.to_bits()))),
            E::Bool(b) => Ok((Ty::Bool, Imm(b as u64))),
            E::Case(name, n) => Ok((Ty::Enum(name.into()), Imm(n))),
            E::Var(name) => match self.lookup(p, name)? {
                Binding::Scalar(Ty::Callback(..) | Ty::Scoped(..), ..) => err(
                    p, "callback_value", "call the handler or forward it as a callback argument",
                ),
                Binding::Scalar(t, r, _) => Ok((t, Reg(r))),
                Binding::Element(ty, base, i, _) => {
                    let r = self.reg();
                    self.code.push(if matches!(ty, Ty::Words | Ty::Floats) {
                        LoadWord(r, base, i)
                    } else {
                        Load(r, base, i)
                    });
                    Ok((if ty == Ty::Floats { Ty::F64 } else { Ty::U64 }, Reg(r)))
                }
                _ => err(
                    p,
                    "buffer_copy",
                    "buffers cannot be copied, pass a loan or move an owner",
                ),
            },
            E::Field(name, field) => {
                if let Binding::Scalar(ty, r, _) = self.base(p, name, field)? {
                    if let Some(payload) = ty.payload() {
                        return self.result_field(p, payload, r, field);
                    }
                }
                let (ty, reg, _) = self.field(p, name, field)?;
                Ok((ty, Reg(reg)))
            }
            E::Len(name) => match self.lookup(p, name)? {
                Binding::WordMap(ptr, _) => Ok((Ty::U64, self.native("vx_word_len", vec![ptr]))),
                Binding::Dict(ptr, _) => Ok((Ty::U64, self.native("vx_dict_len", vec![ptr]))),
                Binding::Rows(_, ptr, _) => Ok((Ty::U64, self.vector_slot(ptr, 0))),
                Binding::Vector(_, ptr, _) => Ok((Ty::U64, self.vector_slot(ptr, 1))),
                _ => Ok((Ty::U64, self.read_bytes(p, name)?.1)),
            },
            E::Index(name, idx) => {
                match self.lookup(p, name)? {
                    Binding::Rows(..) => {
                        return err(p, "buffer_copy", "pass the row to a vector parameter or use swapRow")
                    }
                    Binding::Vector(ty, ptr, _) => {
                        let i = self.value(idx, Ty::U64)?;
                        let base = self.vector_data(idx.pos(), ptr, i)?;
                        let r = self.reg();
                        if ty == Ty::StringVector {
                            // A later argument may replace or clear this slot.
                            self.code.push(LoadWord(r, base, i));
                            self.code.push(Call(None, "vx_retain".into(), vec![Reg(r)]));
                            self.temps.push(Reg(r));
                            return Ok((Ty::Str, Reg(r)));
                        }
                        self.code.push(if ty == Ty::Vector {
                            LoadWord(r, base, i)
                        } else {
                            Load(r, base, i)
                        });
                        return Ok((Ty::U64, Reg(r)));
                    }
                    Binding::WordMap(ptr, _) => {
                        let key = self.value(idx, Ty::U64)?;
                        return Ok((Ty::U64, self.native("vx_word_get", vec![ptr, key])));
                    }
                    Binding::Dict(ptr, _) => {
                        let key = self.value(idx, Ty::Str)?;
                        return Ok((Ty::U64, self.native("vx_dict_get", vec![ptr, key])));
                    }
                    Binding::Buffer(ty @ (Ty::Words | Ty::Floats), base, len, _) => {
                        let i = self.value(idx, Ty::U64)?;
                        self.guard(idx.pos(), Ge, i, len, "array index out of bounds")?;
                        let r = self.reg();
                        self.code.push(LoadWord(r, base, i));
                        return Ok((if ty == Ty::Floats { Ty::F64 } else { Ty::U64 }, Reg(r)));
                    }
                    _ => {}
                }
                let (base, len) = self.read_bytes(p, name)?;
                let i = self.value(idx, Ty::U64)?;
                self.guard(idx.pos(), Ge, i, len, "byte index out of bounds")?;
                let r = self.reg();
                self.code.push(Load(r, base, i));
                Ok((Ty::U64, Reg(r)))
            }
            E::Call(name, _) if self.produces_buffer(name) => {
                return err(p, "buffer_context", "assign the returned buffer to a fresh local name")
            }
            E::Call(name, args) => self.call(p, name, args)?.ok_or_else(|| Error {
                pos: p,
                code: "void_value",
                message: "a void function has no value".into(),
            }),
            E::Str(s) => {
                let r = self.reg();
                self.code.push(Literal(r, s.to_string()));
                Ok((Ty::Str, Reg(r)))
            }
            E::Array(_) => err(
                p,
                "array_context",
                "assign the buffer to a local name first",
            ),
            E::Unary(op, e) if op.as_str() == "?" => self.propagate(p, e),
            E::Unary(op, e) => self.unary(p, op.as_str(), e),
            E::Binary(op, a, b) if matches!(op.as_str(), "&&" | "||") => {
                let and = op.as_str() == "&&";
                let x = self.value(a, Ty::Bool)?;
                let r = self.reg();
                self.code.push(Copy(r, x));
                let end = self.label();
                self.code.push(Branch(
                    if and { Eq } else { Ne },
                    Reg(r),
                    Imm(0),
                    end,
                ));
                let mark = self.temps.len();
                let rhs = self.code.len();
                let y = self.value(b, Ty::Bool)?;
                self.finish(mark);
                // Only speculate short, side-effect-free, nontrapping integer
                // operations. Preserve short-circuiting for memory and calls.
                if self.code.len() - rhs <= 6
                    && self.code[rhs..]
                        .iter()
                        .all(|i| matches!(i,Bin(_,o,_,_) if !matches!(o,Div|Rem|SDiv|SRem)))
                {
                    self.code.drain(rhs - 2..rhs);
                    self.code
                        .push(Bin(r, if and { And } else { Or }, x, y));
                    return Ok((Ty::Bool, Reg(r)));
                }
                self.code.push(Copy(r, y));
                self.code.push(Mark(end));
                Ok((Ty::Bool, Reg(r)))
            }
            E::Binary(op, a, b) => {
                let op = match op.as_str() {
                    "+" => Add,
                    "-" => Sub,
                    "*" => Mul,
                    "/" => Div,
                    "%" => Rem,
                    "<<" => Shl,
                    ">>" => Shr,
                    "&" => And,
                    "|" => Or,
                    "^" => Xor,
                    "==" => Eq,
                    "!=" => Ne,
                    "<" => Lt,
                    "<=" => Le,
                    ">" => Gt,
                    ">=" => Ge,
                    _ => return err(p, "operator", format!("unknown operator '{}'", op.as_str())),
                };
                let (ty, x) = self.expr(a)?;
                if matches!(ty, Ty::I64 | Ty::F64) {
                    return self.number_op(p, ty, x, op, b);
                }
                if ty == Ty::Blob && matches!(op, Eq | Ne) {
                    let y = self.value(b, Ty::Blob)?;
                    let eq = self.native("vx_equal", vec![x, y]);
                    return Ok((Ty::Bool, if op == Eq { eq } else { self.binary(Xor, eq, Imm(1)) }));
                }
                if ty == Ty::Str {
                    if op == Add {
                        if let E::Call("text", args) = b.node() {
                            if let Some([(false, num)]) = args.exact() {
                                return self.number_text(num, Some(x));
                            }
                        }
                        return self.concat_text(x, b);
                    }
                    if matches!(op, Lt | Le | Gt | Ge) {
                        let y = self.value(b, Ty::Str)?;
                        let args = if matches!(op, Gt | Le) { vec![y, x] } else { vec![x, y] };
                        let less = self.native("vx_text_less", args);
                        return Ok((Ty::Bool, if matches!(op, Ge | Le) {
                            self.binary(Xor, less, Imm(1))
                        } else { less }));
                    }
                    if matches!(op, Eq | Ne) {
                        let y = self.value(b, Ty::Str)?;
                        let eq = self.native("vx_equal", vec![x, y]);
                        return Ok((
                            Ty::Bool,
                            if op == Eq {
                                eq
                            } else {
                                self.binary(Xor, eq, Imm(1))
                            },
                        ));
                    }
                }
                if !matches!(op, Eq | Ne) || matches!(ty, Ty::Struct(_) | Ty::Result | Ty::Checked(_)) {
                    expect(a.pos(), Ty::U64, ty.clone())?
                }
                let y = self.value(b, ty)?;
                if matches!(op, Div | Rem) {
                    self.guard(b.pos(), Eq, y, Imm(0), "division by zero")?
                }
                Ok((
                    if op.comparison() { Ty::Bool } else { Ty::U64 },
                    self.binary(op, x, y),
                ))
            }
        }
    }
}
