// Enums are one word, holding only the numbers of declared cases. Every
// number converted from outside passes a check, so the last arm of a
// complete match needs no test of its own.
use super::*;

#[cfg(vela_bootstrap)]
#[path = "match_stage.rs"]
mod stage;

impl Ctx<'_> {
    pub(super) fn convert_enum(&mut self, p: Pos, name: &str, args: Args<'_>) -> Res<(Ty, Val)> {
        let Some([(false, arg)]) = args.exact() else {
            return err(p, "arity", format!("{name} takes one number"));
        };
        let value = self.value(arg, Ty::U64)?;
        let count = self.names.enums[name].cases.len() as u64;
        self.guard(arg.pos(), Ge, value, Imm(count), "number is not a case of this enum")?;
        Ok((Ty::Enum(name.into()), value))
    }

    pub(super) fn match_enum(&mut self, p: Pos, subject: Expr, arms: Arms<'_>) -> Res<bool> {
        let (ty, value) = self.expr(subject)?;
        self.finish(0);
        let Ty::Enum(name) = ty else {
            let hint = match ty {
                Ty::Bool => ". Use if for a bool",
                Ty::U64 => ". Convert a number with the enum's name, as in Color(n)",
                Ty::Result | Ty::Checked(_) => ". Propagate the Result with ? or match its value field",
                _ => "",
            };
            return err(subject.pos(), "match_type", format!("match needs an enum, found {ty}{hint}"));
        };
        #[cfg(not(vela_bootstrap))]
        let plan = self.coverage(p, &name, arms)?;
        #[cfg(vela_bootstrap)]
        let plan = stage::coverage(self.names, p, &name, subject)?;

        arms.note_enum(&name);
        self.arms(value, arms, &plan)
    }

    // Independent seed version of control.vel. Write one dispatch per
    // tested arm, then a zero for the final unconditional body.
    #[cfg(not(vela_bootstrap))]
    fn coverage(&self, p: Pos, name: &str, arms: Arms<'_>) -> Res<Vec<u64>> {
        let cases = &self.names.enums[name].cases;
        let mut covered = vec![false; cases.len()];
        let mut plan = Vec::new();
        let mut left = arms;
        while let Some((arm, rest)) = left.split_first() {
            let at = plan.len();
            plan.push(0);
            for (pos, case) in arm.cases() {
                let n = self.names.case(pos, name, case)?;
                if std::mem::replace(&mut covered[n as usize], true) {
                    return err(pos, "duplicate_case", format!("duplicate case '{case}'"));
                }
                if rest.len() != 0 {
                    plan.push(n);
                    plan[at] += 1;
                }
            }
            if matches!(rest.split_first(), Some((only, last))
                if last.len() == 0 && only.body().is_empty())
            {
                plan[at] |= 1 << 32;
            }
            left = rest;
        }
        let missing: Vec<_> = cases.iter().zip(&covered)
            .filter(|(_, covered)| !**covered)
            .map(|((_, case), _)| case.as_str())
            .collect();
        match arms.iter().last() {
            Some(last) if last.is_else() => {
                if missing.is_empty() {
                    return err(last.pos(), "unreachable", "else never runs because every case has an arm");
                }
            }
            _ if missing.is_empty() => {}
            _ => {
                let missing = crate::names::list(&missing);
                return err(p, "missing_case", format!("match on {name} must also handle {missing}"));
            }
        }
        Ok(plan)
    }

    // The same branches and reductions as an else-if chain that compares the
    // numbers, so naming the cases costs nothing. Keep in step with S::If.
    fn arms(&mut self, value: Val, arms: Arms<'_>, plan: &[u64]) -> Res<bool> {
        let (arm, rest) = arms.split_first().expect("a complete match has an arm");
        debug_assert_eq!(rest.len() == 0, plan[0] == 0);
        debug_assert!(!arm.is_else() || plan[0] == 0);
        if plan[0] == 0 {
            return self.block(arm.body());
        }
        let alt = self.label();
        let end = self.label();
        let bare = plan[0] >> 32 != 0;
        let (numbers, tail) = plan[1..].split_at(plan[0] as u32 as usize);
        let (last, others) = numbers.split_last().expect("else is the last arm");
        if !others.is_empty() {
            let body = self.label();
            for n in others {
                self.code.push(Branch(Eq, value, Imm(*n), body));
            }
            self.branch_unless_case(value, *last, alt);
            self.code.push(Mark(body));
        } else {
            self.branch_unless_case(value, *last, alt);
        }
        let branch = self.code.len() - 1;
        let limit = self.regs;
        let a = self.block(arm.body())?;
        if !a && !bare {
            self.code.push(Jump(end))
        }
        let split = self.code.len();
        self.code.push(Mark(alt));
        let b = self.arms(value, rest, tail)?;
        let simple = others.is_empty();
        if !a && bare {
            if simple {
                crate::opt::masked_fold(&mut self.code, branch, limit, &mut self.regs);
            }
        } else if !a
            && (b
                || !simple
                || !crate::opt::select_diamond(&mut self.code, branch, split, limit, &mut self.regs))
        {
            self.code.push(Mark(end));
        }
        Ok(a && b)
    }

    fn branch_unless_case(&mut self, value: Val, n: u64, target: Label) {
        match self.binary(Eq, value, Imm(n)) {
            Reg(_) => {
                self.code.pop();
                self.code.push(Branch(Ne, value, Imm(n), target));
            }
            known => self.code.push(Branch(Eq, known, Imm(0), target)),
        }
    }
}
