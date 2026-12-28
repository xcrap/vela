// Cache scalar and paired fields across iterations of a fixed traversal.
// Each access must resolve to one checked base, one exact slot and the
// same width. Register pressure or an incompatible back edge declines the
// entire plan before emitting code. The normal checked loop follows.
use super::*;
#[path = "repeat_pack.rs"]
mod packed;
#[path = "repeat_schedule.rs"]
mod schedule;
use std::collections::BTreeSet;

#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
enum Value {
    Scalar(R),
    Vector(u8),
    Field(u64),
}
use Value::*;
#[derive(Clone, Copy)]
enum Action {
    Input,
    Read(u64),
    Arithmetic(Op),
    Scale(bool),
    Sum,
    Root,
    Check,
    Zip,
    ScaleHigh,
    BroadcastDivide,
}
#[derive(Clone, Copy)]
struct Step {
    action: Action,
    a: usize,
    b: usize,
    wide: bool,
}

#[derive(Default)]
struct Plan {
    values: BTreeMap<Value, usize>,
    slots: BTreeMap<u64, bool>,
    writes: BTreeSet<u64>,
    base: Option<R>,
    steps: Vec<Step>,
    last: Vec<usize>,
    pinned: BTreeMap<usize, usize>,
}

impl Plan {
    fn lookup(&mut self, a: Value) -> Option<usize> {
        let v = *self.values.get(&a)?;
        self.last[v] = self.steps.len();
        Some(v)
    }

    fn put(&mut self, dst: Value, action: Action, a: usize, b: usize) {
        self.values.insert(dst, self.steps.len());
        self.last.push(self.steps.len());
        self.steps.push(Step {
            action,
            a,
            b,
            wide: matches!(dst, Vector(_)),
        });
    }

    fn field(&mut self, base: R, off: u64, wide: bool, n: u64) -> Option<()> {
        if self.base.replace(base).is_some_and(|p| p != base)
            || off.checked_add(wide as u64)? >= n
            || off > 31 && wide && off % 2 != 0
            || self
                .slots
                .insert(off, wide)
                .is_some_and(|pair| pair != wide)
        {
            return None;
        }
        Some(())
    }

    // Decode the packed block into value numbers. Track the current
    // producer of each field as well as each scalar and reused vector
    // slot. Later reads alias the latest stored value, even across a
    // guard. Slots never written can stay as ordinary loads.
    fn parse(&mut self, body: &[Inst], local: R, n: u64, homes: &[Home]) -> Option<()> {
        for op in body {
            op.visit(|r| {
                if r < local {
                    if let Home::Fpu(q) = homes[r] {
                        if !self.values.contains_key(&Scalar(r)) {
                            let id = self.steps.len();
                            self.put(Scalar(r), Action::Input, 0, 0);
                            self.pinned.insert(id, q as usize);
                        }
                    }
                }
            });
            match *op {
                FloatPair(Pair::Store(base, off, _)) => {
                    self.field(base, off, true, n)?;
                    self.writes.insert(off);
                }
                StoreWord(Reg(base), Imm(off), Reg(_)) => {
                    self.field(base, off, false, n)?;
                    self.writes.insert(off);
                }
                _ => {}
            }
        }
        let mut guard = None;
        for op in body {
            if guard.is_some() && !matches!(op, Guard(..)) {
                return None;
            }
            let mem = match *op {
                FloatPair(Pair::Load(q, base, k)) => Some((Vector(q), base, k, true)),
                LoadWord(d, Reg(base), Imm(k)) if d >= local => Some((Scalar(d), base, k, false)),
                _ => None,
            };
            if let Some((dst, base, k, wide)) = mem {
                self.field(base, k, wide, n)?;
                if let Some(&v) = self.values.get(&Field(k)) {
                    self.values.insert(dst, v);
                } else {
                    self.put(dst, Action::Read(k), 0, 0);
                    if self.writes.contains(&k) {
                        self.values.insert(Field(k), self.steps.len() - 1);
                    }
                }
                continue;
            }
            let (dst, action, x, y) = match *op {
                FloatPair(Pair::Store(_, off, a)) => {
                    self.values
                        .insert(Field(off), *self.values.get(&Vector(a))?);
                    continue;
                }
                StoreWord(Reg(_), Imm(off), Reg(a)) => {
                    self.values
                        .insert(Field(off), *self.values.get(&Scalar(a))?);
                    continue;
                }
                FloatPair(Pair::Arithmetic(q, c, a, b)) => {
                    (Vector(q), Action::Arithmetic(c), Vector(a), Vector(b))
                }
                FloatPair(Pair::Scale(q, a, Reg(b), left)) => {
                    (Vector(q), Action::Scale(left), Vector(a), Scalar(b))
                }
                FloatPair(Pair::Sum(d, a)) if d >= local => {
                    (Scalar(d), Action::Sum, Vector(a), Vector(a))
                }
                FloatBin(d, c, Reg(a), Reg(b)) if d >= local => {
                    (Scalar(d), Action::Arithmetic(c), Scalar(a), Scalar(b))
                }
                Sqrt(d, Reg(a)) if d >= local => (Scalar(d), Action::Root, Scalar(a), Scalar(a)),
                Bin(d, And, Reg(a), Imm(mask))
                    if d >= local && mask == i64::MAX as u64 && guard.is_none() =>
                {
                    guard = Some((d, a));
                    continue;
                }
                Guard(Eq, Reg(t), Imm(0), _) => {
                    let (d, a) = guard.take()?;
                    if t != d || a == d {
                        return None;
                    }
                    (Scalar(d), Action::Check, Scalar(a), Scalar(a))
                }
                _ => return None,
            };
            let a = self.lookup(x)?;
            let b = self.lookup(y)?;
            self.put(dst, action, a, b);
        }
        for (&slot, &wide) in &self.slots {
            if wide && self.slots.contains_key(&(slot + 1)) {
                return None;
            }
        }
        for &slot in &self.writes {
            self.last[*self.values.get(&Field(slot))?] = usize::MAX;
        }
        if guard.is_some() || self.writes.is_empty() {
            return None;
        }
        Some(())
    }
}

fn memory(load: bool, wide: bool, slot: u64, reg: usize) -> String {
    let op = if load { "ld" } else { "st" };
    let suffix = if wide && slot % 2 != 0 { "ur" } else { "r" };
    let kind = if wide { "q" } else { "d" };
    format!("    {op}{suffix} {kind}{reg}, [x3, #{}]\n", slot * 8)
}

impl Plan {
    fn emit(&self) -> Option<(String, String, String)> {
        let mut homes = vec![0; self.steps.len()];
        let mut ends = [0; 32];
        let mut init = String::new();
        let mut body = String::new();
        let mut done = String::new();
        let mut slot_homes = BTreeMap::new();
        for (&idx, &reg) in &self.pinned {
            homes[idx] = reg;
            ends[reg] = usize::MAX;
        }
        for (i, s) in self.steps.iter().enumerate() {
            if let Action::Read(k) = s.action {
                if self.writes.contains(&k) {
                    let reg = (1..32).find(|&r| ends[r] == 0)?;
                    slot_homes.insert(k, reg);
                    init.push_str(&memory(true, s.wide, k, reg));
                    homes[i] = reg;
                    ends[reg] = self.last[i].max(1);
                }
            }
        }
        // A pinned scalar keeps its low half throughout the loop. Vela
        // never allocates its upper half, so one splat can serve every use.
        let mut splats = BTreeSet::new();
        let mut first_temp = 0;
        for s in &self.steps {
            let input = match s.action {
                Action::Scale(true) => s.b,
                Action::BroadcastDivide => s.a,
                _ => continue,
            };
            if let Some(&reg) = self.pinned.get(&input) {
                if splats.insert(reg) {
                    writeln!(init, "    dup v{reg}.2d, v{reg}.d[0]").ok()?;
                }
            } else {
                // A varying broadcast still needs v0 as scratch.
                first_temp = 1;
            }
        }
        // A read-only slot may remain resident after its last scheduled use.
        // Reuse it until an actual register assignment displaces its value.
        let mut loaded = [None; 32];
        let mut schedule = schedule::Schedule::default();
        // Only packed plans have a BroadcastDivide. The packer puts
        // its exact guard immediately before it. If v0 is also used for
        // an implicit splat, preserve the original instruction order.
        let reorder = first_temp == 0
            && self
                .steps
                .iter()
                .any(|s| matches!(s.action, Action::BroadcastDivide));

        // An operand can be overwritten by its final consumer. Prefer the
        // left operand so updates to a field naturally reuse its home.
        for (i, s) in self.steps.iter().enumerate() {
            if homes[i] > 0 {
                continue;
            }
            let a = homes[s.a];
            let b = homes[s.b];
            if let Action::Check = s.action {
                // The masked temporary cannot have any other consumers.
                if self.last[i] != i {
                    return None;
                }
                if s.wide {
                    // Test each lane as integer bits. Both signs of zero
                    // fail, while subnormal values and NaNs still pass.
                    writeln!(body, "    fmov x0, d{a}\n    mov x2, v{a}.d[1]").ok()?;
                    for reg in [0, 2] {
                        writeln!(body, "    tst x{reg}, #9223372036854775807\n    b.eq 4f").ok()?;
                    }
                    continue;
                }
                writeln!(
                    body,
                    "    fmov x0, d{a}\n    tst x0, #9223372036854775807\n    b.eq 4f"
                )
                .ok()?;
                continue;
            }
            if let Action::Read(slot) = s.action {
                if let Some(r) = loaded.iter().position(|&k| k == Some(slot)) {
                    homes[i] = r;
                    ends[r] = ends[r].max(self.last[i]);
                    continue;
                }
            }
            let d = if !matches!(s.action, Action::Read(..)) && ends[a] <= i {
                a
            } else {
                (first_temp..32)
                    .rev()
                    .find(|&r| ends[r] <= i && loaded[r].is_none())
                    .or_else(|| (first_temp..32).rev().find(|&r| ends[r] <= i))?
            };
            homes[i] = d;
            ends[d] = self.last[i];
            loaded[d] = None;
            match s.action {
                Action::Read(slot) => {
                    body.push_str(&memory(true, s.wide, slot, d));
                    loaded[d] = Some(slot);
                }
                Action::Sum if s.wide => {
                    writeln!(body, "    faddp v{d}.2d, v{a}.2d, v{b}.2d").ok()?
                }
                Action::Root if s.wide => writeln!(body, "    fsqrt v{d}.2d, v{a}.2d").ok()?,
                Action::Zip => writeln!(body, "    zip1 v{d}.2d, v{a}.2d, v{b}.2d").ok()?,
                Action::ScaleHigh if s.wide => {
                    writeln!(body, "    fmul v{d}.2d, v{a}.2d, v{b}.d[1]").ok()?
                }
                Action::ScaleHigh => writeln!(body, "    fmul d{d}, d{a}, v{b}.d[1]").ok()?,
                Action::BroadcastDivide if splats.contains(&a) => {
                    writeln!(body, "    fdiv v{d}.2d, v{a}.2d, v{b}.2d").ok()?
                }
                Action::BroadcastDivide => writeln!(
                    body,
                    "    dup v0.2d, v{a}.d[0]\n    fdiv v{d}.2d, v0.2d, v{b}.2d"
                )
                .ok()?,
                Action::Sum => writeln!(body, "    faddp d{d}, v{a}.2d").ok()?,
                Action::Scale(true) if splats.contains(&b) => {
                    writeln!(body, "    fmul v{d}.2d, v{b}.2d, v{a}.2d").ok()?
                }
                Action::Scale(true) => writeln!(
                    body,
                    "    dup v0.2d, v{b}.d[0]\n    fmul v{d}.2d, v0.2d, v{a}.2d"
                )
                .ok()?,
                Action::Scale(false) => {
                    writeln!(body, "    fmul v{d}.2d, v{a}.2d, v{b}.d[0]").ok()?
                }
                Action::Root => writeln!(body, "    fsqrt d{d}, d{a}").ok()?,
                Action::Arithmetic(op) => {
                    let f = match op {
                        Add => "fadd",
                        Sub => "fsub",
                        Mul => "fmul",
                        Div => "fdiv",
                        _ => return None,
                    };
                    if s.wide {
                        writeln!(body, "    {f} v{d}.2d, v{a}.2d, v{b}.2d").ok()?;
                    } else {
                        writeln!(body, "    {f} d{d}, d{a}, d{b}").ok()?;
                    }
                }
                Action::Check | Action::Input => unreachable!(),
            }
            if reorder {
                schedule.record(body.len(), s.action, d, a, b);
            }
        }
        if reorder {
            if let Some(scheduled) = schedule.order(&body) {
                body = scheduled;
                init.push_str("    .p2align 6\n");
            }
        }
        // Every back edge must already have exactly the entry layout.
        for &slot in &self.writes {
            let r = homes[self.values[&Field(slot)]];
            if slot_homes.get(&slot) != Some(&r) {
                return None;
            }
            done.push_str(&memory(false, self.slots[&slot], slot, r));
        }
        Some((init, body, done))
    }
}

impl Asm<'_> {
    pub(super) fn float_repeat(
        &mut self,
        local: R,
        steps: Val,
        len: R,
        words: u64,
        body: &[Inst],
        end: Label,
    ) -> Option<()> {
        if self.long_branches {
            return None;
        }
        let mut p = Plan::default();
        p.parse(body, local, words, &self.frame.homes)?;
        let base = p.base?;
        if base >= local {
            return None;
        }
        let (init, body, done) = p
            .packed(true)
            .and_then(|q| q.emit())
            .or_else(|| p.packed(false).and_then(|q| q.emit()))
            .or_else(|| p.emit())?;
        self.mov(2, Reg(len));
        self.literal(0, words);
        line!(self, "    cmp x2, x0\n    b.lo 5f");
        // The enclosing range guard excludes zero steps before this path.
        self.mov(1, steps);
        self.mov(3, Reg(base));
        // Preserve both ABI callee-saved d8..15 and every scalar home
        // d16..31. Vela never allocates the upper halves across loops.
        // Count and all operands are materialized before displacing SP.
        for i in (8..32).step_by(2) {
            line!(self, "    stp d{i}, d{}, [sp, #-16]!", i + 1);
        }
        // Until all iterations succeed memory is untouched. On a guard
        // failure x1 is still nonzero. Restore registers and replay the
        // original loop to deliver the exact prefix of stores and trap.
        line!(
            self,
            "{init}3:\n{body}    subs x1, x1, #1\n    b.ne 3b\n{done}4:"
        );
        for i in (8..32).step_by(2).rev() {
            line!(self, "    ldp d{i}, d{}, [sp], #16", i + 1);
        }
        line!(self, "    cbz x1, L{}_{end}\n5:", self.id);
        Some(())
    }
}
