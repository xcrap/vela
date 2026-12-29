use super::*;

impl Ctx<'_> {
    pub(super) fn lower_loop(
        &mut self,
        p: Pos,
        name: &str,
        start: Val,
        stop: Val,
        element: Option<(Ty, Val, bool)>,
        body: Block<'_>,
    ) -> Res<()> {
        if self.vars.contains_key(name) {
            return err(
                p,
                "shadow",
                format!("loop variable '{name}' already exists"),
            );
        }
        let is_range = element.is_none();
        let index = self.reg();
        let word_iter = match &element {
            Some((Ty::Words, base, false)) => Some(*base),
            _ => None,
        };
        let writable_bytes = match &element {
            Some((Ty::Bytes, base, true)) => Some(*base),
            _ => None,
        };
        let read_only_bytes = match &element {
            Some((Ty::Bytes, base, false)) => Some(*base),
            _ => None,
        };
        let before = self.code.len();
        let first_local = self.regs;
        // A shared loop borrow is immutable throughout the body. Load the
        // element once, even if several comparisons inspect the same byte.
        let bind = match element {
            Some((Ty::Str, base, false)) => {
                let r = self.reg();
                self.code.push(LoadWord(r, base, Reg(index)));
                Binding::Scalar(Ty::Str, r, false)
            }
            Some((ty, base, false)) => {
                let r = self.reg();
                self.code.push(if matches!(ty, Ty::Words | Ty::Floats) {
                    LoadWord(r, base, Reg(index))
                } else {
                    Load(r, base, Reg(index))
                });
                Binding::Scalar(if ty == Ty::Floats { Ty::F64 } else { Ty::U64 }, r, false)
            }
            Some((ty, base, write)) => Binding::Element(ty, base, Reg(index), write),
            None => Binding::Scalar(Ty::U64, index, false),
        };
        self.vars.insert(name.to_string(), bind);
        self.enter_exit(None);
        let exits = self.block(body);
        let exit = self.leave_exit();
        let exits = exits?;
        self.vars.remove(name);
        let mut ops = self.code.split_off(before);
        let seen = self.notes.is_some().then(|| ops.clone());
        if exit.used() {
            return self.plain_loop(p, name, ops, seen, index, start, stop, exit);
        }
        if !exits {
            if let Some(op) = crate::opt::index_range(&ops, index, start, stop) {
                self.code.push(op);
                return Ok(());
            }
            if let Some(op) = crate::opt::word_sum(&ops, index, start, stop) {
                self.code.push(op);
                return Ok(());
            }
            if let Some(op) = crate::opt::vector_range(&ops, index, start, stop) {
                self.code.push(op);
                return Ok(());
            }
        }
        if start == Imm(0) && !exits {
            if let Some(sum) =
                crate::opt::buffer_sum(&ops, index, stop, word_iter.or(read_only_bytes))
            {
                self.code.push(sum);
                return Ok(());
            }
            if let Some(base) = writable_bytes {
                if let Some(op) = crate::opt::progression(&ops, index, base, stop) {
                    self.code.push(op);
                    return Ok(());
                }
            }
            if let Some(base) = read_only_bytes {
                if let Some(count) = crate::opt::byte_count(&ops, index, base, stop) {
                    self.code.push(count);
                    return Ok(());
                }
            }
        }
        let top = self.label();
        let end = self.label();
        self.code.push(Branch(Ge, start, stop, end));
        if is_range && !exits {
            if let Some((repeat, bound, skip)) = self.repeat_push(body, &ops, index, stop) {
                self.code.push(Copy(index, start));
                self.code.push(Mark(top));
                self.code.push(repeat);
                self.code.extend(ops.into_iter().skip(skip));
                self.code.push(Bin(index, Add, Reg(index), Imm(1)));
                self.code.push(Branch(Lt, Reg(index), bound, top));
                self.code.push(Mark(end));
                return Ok(());
            }
        }
        if start == Imm(0) && !exits {
            if let Some(path) = crate::opt::word_zip(&ops, index, stop, self.labels, end) {
                self.labels += 1;
                self.code.extend(path);
            }
        }
        if !exits {
            if let Some(path) = crate::opt::fixed_rows(
                &ops,
                index,
                start,
                stop,
                end,
                &mut self.regs,
                &mut self.labels,
            ) {
                self.code.extend(path);
            } else if let Some(path) = crate::opt::rows(
                &ops,
                index,
                start,
                stop,
                end,
                &mut self.regs,
                &mut self.labels,
            ) {
                self.code.extend(path);
            }
            if let Some((base, len, acc, why)) = crate::opt::byte_span(&ops, index, start, stop) {
                // Even a statically invalid bound is harmless when the range is empty.
                self.code.push(Guard(Gt, stop, len, why));
                let first = self.binary(Add, base, start);
                let count = self.binary(Sub, stop, start);
                self.code.push(Call(
                    Some(acc),
                    "vx_sum_bytes".into(),
                    vec![first, count, Reg(acc)],
                ));
                self.code.push(Mark(end));
                return Ok(());
            }
        }
        if start == Imm(0) && !exits {
            crate::opt::reserve_append(&mut self.code, &mut ops, index, stop, &mut self.regs);
        }
        let flush = crate::opt::cache_append(&mut self.code, &mut ops, index, &mut self.regs);
        let mut uses_index = false;
        for op in &ops {
            op.visit(|r| uses_index |= r == index)
        }
        if !uses_index && !exits {
            if start == Imm(0) {
                if flush.is_none() {
                    if let Some(path) = crate::opt::repeat_fixed(&ops, first_local, stop, end) {
                        self.code.push(path);
                    }
                }
                if let Some(sweep) = crate::opt::sweep(&ops, index, stop, end) {
                    self.code.push(sweep);
                }
            }
            let count = index;
            if start == Imm(0) {
                self.code.push(Copy(count, stop))
            } else {
                self.code.push(Bin(count, Sub, stop, start))
            }
            crate::opt::batch_affine(
                &mut self.code,
                &ops,
                first_local,
                count,
                &mut self.regs,
                &mut self.labels,
                end,
            );
            crate::opt::unroll_induction(
                &mut self.code,
                &ops,
                count,
                None,
                first_local,
                &mut self.regs,
                &mut self.labels,
                end,
            );
            self.code.push(Mark(top));
            self.code.extend(ops);
            self.code.push(Bin(count, Sub, Reg(count), Imm(1)));
            self.code.push(Branch(Ne, Reg(count), Imm(0), top));
        } else {
            // Snapshot both bounds even when the body reassigns the original variables.
            let bound = if let Reg(_) = stop {
                let r = self.reg();
                self.code.push(Copy(r, stop));
                Reg(r)
            } else {
                stop
            };
            if start == Imm(0)
                && !exits
                && crate::opt::sum_cycles(
                    &mut self.code,
                    &ops,
                    index,
                    bound,
                    &mut self.regs,
                    &mut self.labels,
                    end,
                )
            {
                self.code.push(Mark(end));
                return Ok(());
            }
            if let Some(period) = crate::opt::overwrite_period(&ops, index, &self.static_lengths) {
                let count = self.binary(Sub, bound, start);
                let last = self.binary(Sub, bound, Imm(period));
                self.code
                    .push(Select(index, Gt, count, Imm(period), last, start));
            } else {
                self.code.push(Copy(index, start));
                if !exits && flush.is_none() {
                    crate::opt::unroll_induction(
                        &mut self.code,
                        &ops,
                        index,
                        Some(bound),
                        first_local,
                        &mut self.regs,
                        &mut self.labels,
                        end,
                    );
                }
            }
            self.code.push(Mark(top));
            self.code.extend(ops);
            if !exits {
                self.code.push(Bin(index, Add, Reg(index), Imm(1)));
                self.code.push(Branch(Lt, Reg(index), bound, top));
            }
        }
        if let Some(inst) = flush {
            self.code.push(inst);
        }
        self.code.push(Mark(end));
        if let Some(seen) = seen {
            self.explain_loop(p, name, seen, before, index, start, stop, exits);
        }
        Ok(())
    }
    // A body with break or continue keeps every step in order: no rewrite
    // may duplicate, reorder or summarize jumps that leave the body.
    #[allow(clippy::too_many_arguments)]
    fn plain_loop(
        &mut self,
        p: Pos,
        name: &str,
        ops: Vec<Inst>,
        seen: Option<Vec<Inst>>,
        index: R,
        start: Val,
        stop: Val,
        exit: super::jumps::Exit,
    ) -> Res<()> {
        let top = self.label();
        let end = exit.out.unwrap_or_else(|| self.label());
        let from = self.code.len();
        self.code.push(Branch(Ge, start, stop, end));
        // Snapshot the bound even when the body reassigns the original variable.
        let bound = if let Reg(_) = stop {
            let r = self.reg();
            self.code.push(Copy(r, stop));
            Reg(r)
        } else {
            stop
        };
        self.code.push(Copy(index, start));
        self.code.push(Mark(top));
        self.code.extend(ops);
        if let Some(next) = exit.next {
            self.code.push(Mark(next));
        }
        self.code.push(Bin(index, Add, Reg(index), Imm(1)));
        self.code.push(Branch(Lt, Reg(index), bound, top));
        self.code.push(Mark(end));
        if let Some(seen) = seen {
            // Counted-loop advice assumes every step runs to its end.
            self.explain_loop(p, name, seen, from, index, start, stop, true);
        }
        Ok(())
    }
    pub(super) fn branch_false(&mut self, e: Expr<'_>, target: Label) -> Res<()> {
        let fresh = self.regs;
        let cond = self.value(e, Ty::Bool)?;
        self.finish(0);
        if let Some(&Bin(r, op, x, y)) = self.code.last() {
            if op.comparison() && cond == Reg(r) && r >= fresh {
                self.code.pop();
                self.code.push(Branch(op.invert(), x, y, target));
                return Ok(());
            }
        }
        self.code.push(Branch(Eq, cond, Imm(0), target));
        Ok(())
    }
}
