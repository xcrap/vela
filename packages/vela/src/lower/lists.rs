use super::*;

impl Ctx<'_> {
    // A freshly produced left side has no other users. Keep its input
    // references alive through the right side, including any early ? exit.
    pub(super) fn concat_text(&mut self, x: Val, right: Expr) -> Res<(Ty, Val)> {
        if let Some(Call(Some(r), symbol, args)) = self.code.last() {
            if x == Reg(*r)
                && self.temps.last() == Some(&x)
                && (symbol == "vx_concat"
                    || (symbol == "vx_concat_many" && args.last() == Some(&Imm(0))))
            {
                let mut parts = args.clone();
                parts.retain(|v| *v != Imm(0));
                self.temps.pop();
                self.code.pop();
                parts.push(self.value(right, Ty::Str)?);
                parts.resize(8, Imm(0));
                return Ok(self.new_text("vx_concat_many", parts));
            }
        }
        let y = self.value(right, Ty::Str)?;
        Ok(self.new_text("vx_concat", vec![x, y]))
    }

    pub(super) fn sort_list(&mut self, p: Pos, id: &str, args: Args) -> Res<()> {
        if args.len() != 1 {
            return err(p, "arity", "use sort(mut items)");
        }
        let (ty, base, len) = match self.lookup(p, id)? {
            Binding::Vector(ty, ptr, true) => {
                (ty, self.vector_slot(ptr, 0), self.vector_slot(ptr, 1))
            }
            Binding::Buffer(ty, base, len, true) => (ty, base, len),
            Binding::Buffer(..) | Binding::Vector(..) => {
                return err(p, "read_only", "sorting requires a mutable borrow")
            }
            _ => return err(p, "type_mismatch", "sort expects a vector or buffer"),
        };
        let symbol = match ty {
            Ty::Floats => {
                return err(p, "type_mismatch", "sort orders unsigned words and bytes, an f64[] needs its own loop")
            }
            Ty::StringVector => "vx_sort_strings",
            Ty::Vector | Ty::Words => "vx_sort_words",
            Ty::ByteVector | Ty::Bytes => "vx_sort_bytes",
            _ => unreachable!(),
        };
        self.code.push(Call(None, symbol.into(), vec![base, len]));
        Ok(())
    }

    pub(super) fn join_text(&mut self, p: Pos, args: Args) -> Res<(Ty, Val)> {
        let usage = || err(p, "arity", "use joinText(strings, separator)");
        let Some([(false, strings), (false, sep)]) = args.exact() else {
            return usage();
        };
        let E::Var(id) = strings.node() else {
            return usage();
        };
        let pos = strings.pos();
        let Binding::Vector(Ty::StringVector, ptr, _) = self.lookup(pos, id)? else {
            return err(pos, "type_mismatch", "joinText expects a stringVector");
        };
        let sep = self.value(sep, Ty::Str)?;
        Ok(self.new_text("vx_strings_join", vec![ptr, sep]))
    }

    // Capacity and length form a checked extent. A full literal machine word
    // can go straight into an unaligned ARM64 store after a single growth test.
    pub(super) fn append_bytes(&mut self, ptr: Val, item: Expr, value: Val) {
        if let E::Str(s) = item.node() {
            if matches!(s.len(), 0 | 1 | 8..=16)
                && matches!(self.code.last(), Some(Literal(r, _)) if Reg(*r) == value)
            {
                self.code.pop();
            }
            if s.is_empty() {
                return;
            }
            if s.len() == 1 {
                self.code.push(Push(ptr, Imm(s.as_bytes()[0] as u64), 1));
                return;
            }
            if (8..=16).contains(&s.len()) {
                let size = Imm(s.len() as u64);
                let len = self.vector_slot(ptr, 1);
                let cap = self.vector_slot(ptr, 2);
                let new_len = self.binary(Add, len, size);
                let ready = self.label();
                self.code.push(Branch(Le, new_len, cap, ready));
                self.code.push(Call(
                    None,
                    "vx_vector_reserve".into(),
                    vec![ptr, Imm(1), size],
                ));
                self.code.push(Mark(ready));
                let base = self.vector_slot(ptr, 0);
                let dst = self.binary(Add, base, len);
                // Overlap the two words for partial tails, never writing past the literal.
                for offset in [0, s.len() - 8] {
                    let bytes = s.as_bytes()[offset..offset + 8].try_into().unwrap();
                    let at = if offset == 0 {
                        dst
                    } else {
                        self.binary(Add, dst, Imm(offset as u64))
                    };
                    self.code
                        .push(StoreWord(at, Imm(0), Imm(u64::from_le_bytes(bytes))));
                    if s.len() == 8 {
                        break;
                    }
                }
                self.code.push(StoreWord(ptr, Imm(1), new_len));
                return;
            }
        }
        self.code
            .push(Call(None, "vx_append_bytes".into(), vec![ptr, value]));
    }
}
