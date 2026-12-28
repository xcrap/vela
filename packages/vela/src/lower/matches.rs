// Enums are one word, holding only the numbers of declared cases. Every
// number converted from outside passes a check, so the last arm of a
// complete match needs no test of its own.
use super::*;
use std::cell::OnceCell;

impl Ctx<'_> {
    pub(super) fn convert_enum(&mut self, p: Pos, name: &str, args: &[(bool, Expr)]) -> Res<(Ty, Val)> {
        let [(false, arg)] = args else {
            return err(p, "arity", format!("{name} takes one number"));
        };
        let value = self.value(arg, Ty::U64)?;
        let count = self.names.enums[name].cases.len() as u64;
        self.guard(arg.0, Ge, value, Imm(count), "number is not a case of this enum")?;
        Ok((Ty::Enum(name.into()), value))
    }

    pub(super) fn match_enum(
        &mut self,
        p: Pos,
        subject: &Expr,
        arms: &[Arm],
        matched: &OnceCell<String>,
    ) -> Res<bool> {
        let (ty, value) = self.expr(subject)?;
        self.finish(0);
        let Ty::Enum(name) = ty else {
            let hint = match ty {
                Ty::Bool => ". Use if for a bool",
                Ty::U64 => ". Convert a number with the enum's name, as in Color(n)",
                Ty::Result | Ty::Checked(_) => ". Propagate the Result with ? or match its value field",
                _ => "",
            };
            return err(subject.0, "match_type", format!("match needs an enum, found {ty}{hint}"));
        };
        let numbers = self.coverage(p, &name, arms)?;
        matched.get_or_init(|| name);
        self.arms(value, arms, &numbers)
    }

    // The numbers of each arm, in source order. An else arm has none.
    fn coverage(&self, p: Pos, name: &str, arms: &[Arm]) -> Res<Vec<Vec<u64>>> {
        let cases = &self.names.enums[name].cases;
        let mut covered = vec![false; cases.len()];
        let mut numbers = Vec::with_capacity(arms.len());
        for arm in arms {
            let mut own = Vec::with_capacity(arm.cases.len());
            for (pos, case) in &arm.cases {
                let n = self.names.case(*pos, name, case)?;
                if std::mem::replace(&mut covered[n as usize], true) {
                    return err(*pos, "duplicate_case", format!("duplicate case '{case}'"));
                }
                own.push(n);
            }
            numbers.push(own);
        }
        let missing: Vec<_> = cases.iter().zip(&covered)
            .filter(|(_, covered)| !**covered)
            .map(|((_, case), _)| case.as_str())
            .collect();
        match arms.last() {
            Some(last) if last.cases.is_empty() => {
                if missing.is_empty() {
                    return err(last.pos, "unreachable", "else never runs because every case has an arm");
                }
            }
            _ if missing.is_empty() => {}
            _ => {
                let missing = crate::names::list(&missing);
                return err(p, "missing_case", format!("match on {name} must also handle {missing}"));
            }
        }
        Ok(numbers)
    }

    // The same branches and reductions as an else-if chain that compares the
    // numbers, so naming the cases costs nothing. Keep in step with S::If.
    fn arms(&mut self, value: Val, arms: &[Arm], numbers: &[Vec<u64>]) -> Res<bool> {
        let (arm, rest) = arms.split_first().expect("a complete match has an arm");
        if rest.is_empty() {
            return self.block(&arm.body);
        }
        let alt = self.label();
        let end = self.label();
        let (last, others) = numbers[0].split_last().expect("else is the last arm");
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
        let a = self.block(&arm.body)?;
        let bare = matches!(rest, [only] if only.body.is_empty());
        if !a && !bare {
            self.code.push(Jump(end))
        }
        let split = self.code.len();
        self.code.push(Mark(alt));
        let b = self.arms(value, rest, &numbers[1..])?;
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
