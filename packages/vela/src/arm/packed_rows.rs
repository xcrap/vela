use super::*;
use std::collections::BTreeSet;

// Plan two rows at once using v0..v3 for fields, v4 for a predicate,
// v5 as scratch and v6..v7 for loop-invariant splats. Reject anything
// beyond our scratch budget and use the original scalar loop instead.
#[derive(Default)]
struct Plan {
    lanes: BTreeMap<R, u64>,
    splats: BTreeMap<u64, u64>,
    instructions: String,
    quiet: Quiet,
}

impl Plan {
    fn source(&mut self, value: Val) -> Option<u64> {
        match value {
            Reg(r) => self.lanes.get(&r).copied(),
            Imm(n) => {
                if n <= 0xffff {
                    // Reserve hoisted splats for larger constants.
                    writeln!(self.instructions, "    mov x0, #{n}\n    dup v5.2d, x0").ok()?;
                    return Some(5);
                }
                let slot = 6 + self.splats.len() as u64;
                let reg = *self.splats.entry(n).or_insert(slot);
                (reg < 8).then_some(reg)
            }
        }
    }

    fn plan(&mut self, cursor: R, fields: u64, body: &[Inst]) -> Option<()> {
        let mut loaded = BTreeSet::new();
        let mut stored = BTreeSet::new();
        let mut mask = None;
        for inst in body {
            if !stored.is_empty() && !matches!(inst, StoreWord(..)) {
                return None;
            }
            match *inst {
                LoadWord(r, Reg(p), Imm(k)) if p == cursor && k < fields && mask.is_none() => {
                    if !loaded.insert(k) || self.lanes.insert(r, k).is_some() {
                        return None;
                    }
                }
                StoreWord(Reg(p), Imm(k), Reg(r)) if p == cursor && mask.is_none() => {
                    if self.lanes.get(&r) != Some(&k) || !stored.insert(k) {
                        return None;
                    }
                }
                Branch(c, Reg(r), Imm(k), l) if mask.is_none() => {
                    let x = self.lanes.get(&r)?;
                    self.quiet.record(self.instructions.len(), *x, c, k);
                    let compare = match (c, k) {
                        (SGe, 0) => format!("cmlt v4.2d, v{x}.2d, #0"),
                        (SLt, 0) => format!("cmge v4.2d, v{x}.2d, #0"),
                        (Lt | Le, _) => {
                            let op = if c == Lt { "cmhs" } else { "cmhi" };
                            let x = *x;
                            let y = self.source(Imm(k))?;
                            format!("{op} v4.2d, v{x}.2d, v{y}.2d")
                        }
                        _ => return None,
                    };
                    writeln!(self.instructions, "    {compare}").ok()?;
                    mask = Some((l, c, r, k));
                }
                Mark(l) if mask?.0 == l => mask = None,
                Bin(d, op @ (Add | Sub), a, b) => {
                    if mask.is_none() && self.quiet.start.is_some() {
                        self.quiet.invalid = true;
                    }
                    let old = match (a, b) {
                        (Reg(r), _) => r,
                        (Imm(_), Reg(r)) => r,
                        _ => return None,
                    };
                    let lane = *self.lanes.get(&old)?;
                    if d != old && (mask.is_some() || self.lanes.contains_key(&d)) {
                        return None;
                    }
                    let out = if mask.is_some() { 5 } else { lane };
                    if op == Sub && a == Imm(0) {
                        if matches!(mask,Some((_,SGe,r,0)) if r == old) {
                            writeln!(self.instructions, "    abs v{lane}.2d, v{lane}.2d").ok()?;
                            // Do not reuse the original sign for a second abs.
                            mask.as_mut()?.1 = Ne;
                            continue;
                        }
                        writeln!(self.instructions, "    neg v{out}.2d, v{lane}.2d").ok()?;
                    } else {
                        let lhs = self.source(a)?;
                        let rhs = self.source(b)?;
                        let mnemonic = if op == Add { "add" } else { "sub" };
                        writeln!(
                            self.instructions,
                            "    {mnemonic} v{out}.2d, v{lhs}.2d, v{rhs}.2d"
                        )
                        .ok()?;
                    }
                    if let Some(pred) = &mut mask {
                        if pred.2 == d {
                            pred.1 = Ne;
                        }
                        writeln!(self.instructions, "    bit v{lane}.16b, v5.16b, v4.16b").ok()?;
                    }
                    self.lanes.remove(&old);
                    self.lanes.insert(d, lane);
                }
                _ => return None,
            }
        }
        (mask.is_none() && stored.len() == fields as usize && stored == loaded).then_some(())
    }
}

impl Asm<'_> {
    pub(super) fn packed_rows(
        &mut self,
        cursor: R,
        count: R,
        fields: u64,
        body: &[Inst],
        end: Label,
    ) {
        let (Home::Cpu(ptr), Home::Cpu(n)) = (self.frame.homes[cursor], self.frame.homes[count])
        else {
            return;
        };
        let mut plan = Plan::default();
        if self.long_branches || plan.plan(cursor, fields, body).is_none() {
            return;
        }
        let regs = (0..fields)
            .map(|k| format!("v{k}.2d"))
            .collect::<Vec<_>>()
            .join(", ");
        let id = self.id;
        line!(self, "    cmp x{n}, #2\n    b.lo 3f");
        for (constant, reg) in plan.splats {
            self.literal(0, constant);
            line!(self, "    dup v{reg}.2d, x0");
        }
        line!(self, "2:\n    ld{fields} {{ {regs} }}, [x{ptr}]");
        self.out.push_str(&plan.instructions);
        line!(
            self,
            "    st{fields} {{ {regs} }}, [x{ptr}], #{}",
            fields * 16
        );
        line!(
            self,
            "    sub x{n}, x{n}, #2\n    cmp x{n}, #2\n    b.hs 2b"
        );
        line!(self, "    cbz x{n}, L{id}_{end}\n3:");
    }
}

// A sequence of conditional updates can be skipped if every tested lane is
// initially in the intersection of its skip ranges. OR the high bits of all
// candidates. A nonzero result takes the original predicated path, including
// any later test of a modified field. No unconditional writes may be skipped.
#[derive(Default)]
struct Quiet {
    start: Option<usize>,
    lanes: BTreeSet<u64>,
    bits: Option<u32>,
    invalid: bool,
}

impl Quiet {
    fn record(&mut self, pos: usize, lane: u64, op: Op, k: u64) {
        self.start.get_or_insert(pos);
        self.lanes.insert(lane);
        let width = match (op, k) {
            (SGe, 0) => 63,
            (Lt, n) if n.is_power_of_two() => n.trailing_zeros(),
            (Le, n) if n.wrapping_add(1).is_power_of_two() => n.wrapping_add(1).trailing_zeros(),
            _ => {
                self.invalid = true;
                return;
            }
        };
        self.bits = Some(self.bits.unwrap_or(63).min(width));
    }

    fn emit(&self, out: &mut String, instructions: &str) {
        let start = self.start.unwrap_or(instructions.len());
        let bits = self.bits.unwrap_or(0);
        if self.invalid || bits == 0 || instructions[start..].lines().count() < 10 {
            out.push_str(instructions);
            return;
        }
        out.push_str(&instructions[..start]);
        let mut lanes = self.lanes.iter();
        let mut reg = *lanes.next().unwrap();
        for other in lanes {
            writeln!(out, "    orr v4.16b, v{reg}.16b, v{other}.16b").unwrap();
            reg = 4;
        }
        writeln!(out,"    ushr v4.2d, v{reg}.2d, #{bits}\n    umaxv s4, v4.4s\n    fmov w0, s4\n    cbz w0, 4f").unwrap();
        out.push_str(&instructions[start..]);
        out.push_str("4:\n");
    }
}

impl Asm<'_> {
    pub(super) fn sweep_rows(
        &mut self,
        base: Val,
        len: Val,
        rows: Val,
        steps: Val,
        fields: u64,
        cursor: R,
        body: &[Inst],
        end: Label,
    ) {
        let mut plan = Plan::default();
        if self.long_branches || plan.plan(cursor, fields, body).is_none() {
            return;
        }
        // x0..x5 and v0..v7 are volatile scratch, never allocated homes.
        // The outer loop's entry branch has already excluded zero steps.
        self.mov(2, rows);
        line!(self, "    cbz x2, L{}_{end}\n    tbnz x2, #0, 3f", self.id);
        self.mov(5, len);
        self.literal(0, fields);
        line!(self, "    udiv x5, x5, x0\n    cmp x2, x5\n    b.hi 3f");
        self.mov(1, base);
        self.mov(4, steps);
        for (constant, reg) in plan.splats {
            self.literal(0, constant);
            line!(self, "    dup v{reg}.2d, x0");
        }
        let regs = (0..fields)
            .map(|k| format!("v{k}.2d"))
            .collect::<Vec<_>>()
            .join(", ");
        line!(
            self,
            "2:\n    ld{fields} {{ {regs} }}, [x1]\n    mov x3, x4\n5:"
        );
        plan.quiet.emit(self.out, &plan.instructions);
        line!(self, "    subs x3, x3, #1\n    b.ne 5b");
        line!(self, "    st{fields} {{ {regs} }}, [x1], #{}", fields * 16);
        line!(
            self,
            "    subs x2, x2, #2\n    b.ne 2b\n    b L{}_{end}\n3:",
            self.id
        );
    }
}
