// Build two-lane versions of independent scalar denominators, including
// square roots and pairwise sums. Each lane preserves the original operand
// order. Values pass between the two traversals by producer number.
use super::*;

struct Pack<'a> {
    src: &'a Plan,
    pipeline: bool,
    rematerialize: Vec<(usize, usize)>,
    out: Plan,
    id: BTreeMap<usize, usize>,
    high: BTreeSet<usize>,
    pairs: BTreeMap<(usize, usize), usize>,
}

impl Pack<'_> {
    // While two quotients are in flight, a free register is often more
    // useful than a cached field. Only a read-only slot can be loaded
    // again, since updated slots live in registers.
    fn reload(&self, action: Action) -> bool {
        self.pipeline && matches!(action, Action::Read(k) if !self.src.writes.contains(&k))
    }

    fn push(&mut self, action: Action, a: usize, b: usize, wide: bool) -> usize {
        let i = self.out.steps.len();
        if !matches!(action, Action::Read(_) | Action::Input) {
            self.out.last[a] = i;
            self.out.last[b] = i;
        }
        self.out.last.push(i);
        self.out.steps.push(Step { action, a, b, wide });
        i
    }

    // Replay an original step at its original width. A high lane is only
    // usable as a right-hand multiplier unless we explicitly extract it.
    fn scalar(&mut self, i: usize, depth: usize) -> Option<usize> {
        if self.high.contains(&i) {
            return None;
        }
        if let Some(&v) = self.id.get(&i) {
            return Some(v);
        }
        if depth == 0 {
            return None;
        }
        let s = self.src.steps[i];
        let id = match s.action {
            Action::Input | Action::Read(_) => {
                let v = self.push(s.action, 0, 0, s.wide);
                if let Some(&reg) = self.src.pinned.get(&i) {
                    self.out.pinned.insert(v, reg);
                }
                v
            }
            // Never pull a guarded operation forward across its check.
            Action::Check | Action::Arithmetic(Div) => return None,
            op => {
                let a = self.scalar(s.a, depth - 1)?;
                if self.high.contains(&s.b) {
                    if !matches!(op, Action::Scale(false) | Action::Arithmetic(Mul)) {
                        return None;
                    }
                    self.push(Action::ScaleHigh, a, self.id[&s.b], s.wide)
                } else {
                    let b = self.scalar(s.b, depth - 1)?;
                    self.push(op, a, b, s.wide)
                }
            }
        };
        if !self.reload(s.action) {
            self.id.insert(i, id);
        }
        Some(id)
    }

    // Match compatible producers recursively. Stop at differing operators
    // and join their scalar outputs. Memoize shared subexpressions.
    fn zip(&mut self, x: usize, y: usize, depth: usize) -> Option<usize> {
        if let Some(&v) = self.pairs.get(&(x, y)) {
            return Some(v);
        }
        if depth == 0 {
            return None;
        }
        let (l, r) = (self.src.steps[x], self.src.steps[y]);
        if l.wide || r.wide {
            return None;
        }
        let (op, a, b) = match (l.action, r.action) {
            (Action::Sum, Action::Sum) => {
                (Action::Sum, self.scalar(l.a, 16)?, self.scalar(r.a, 16)?)
            }
            (Action::Root, Action::Root) => {
                let a = self.zip(l.a, r.a, depth - 1)?;
                (Action::Root, a, a)
            }
            (Action::Arithmetic(op), Action::Arithmetic(q))
                if op == q && matches!(op, Add | Mul) =>
            {
                // Launch the independent scalar side of a sum of squares
                // while the vector squares are still in flight.
                if self.pipeline && op == Add {
                    let (u, v) = (self.src.steps[l.a], self.src.steps[r.a]);
                    let (a, b) = (self.src.steps[l.b], self.src.steps[r.b]);
                    if matches!((u.action, v.action), (Action::Sum, Action::Sum))
                        && matches!(
                            (a.action, b.action),
                            (Action::Arithmetic(Mul), Action::Arithmetic(Mul))
                        )
                        && a.a == a.b
                        && b.a == b.b
                    {
                        for i in [u.a, v.a, a.a, b.a] {
                            self.scalar(i, 16)?;
                        }
                    }
                }
                (
                    l.action,
                    self.zip(l.a, r.a, depth - 1)?,
                    self.zip(l.b, r.b, depth - 1)?,
                )
            }
            _ => (Action::Zip, self.scalar(x, 16)?, self.scalar(y, 16)?),
        };
        let v = self.push(op, a, b, true);
        // Rematerialize a cheap difference rather than keeping two
        // scalar temporaries live across several long-running quotients.
        if self.pipeline && matches!(op, Action::Zip) {
            self.rematerialize.push((x, y));
            for id in [x, y] {
                if matches!(self.src.steps[id].action, Action::Arithmetic(Sub)) {
                    self.id.remove(&id);
                }
            }
        }
        self.pairs.insert((x, y), v);
        Some(v)
    }
}

impl Plan {
    pub(super) fn packed(&self, pipeline: bool) -> Option<Self> {
        let guards: Vec<_> = self
            .steps
            .iter()
            .enumerate()
            .filter_map(|(i, s)| matches!(s.action, Action::Check).then_some(i))
            .collect();
        if guards.len() < 2 || guards.len() % 2 != 0 {
            return None;
        }
        if self
            .steps
            .iter()
            .filter(|s| matches!(s.action, Action::Arithmetic(Div)))
            .count()
            != guards.len()
        {
            return None;
        }
        let mut p = Pack {
            src: self,
            pipeline,
            rematerialize: Vec::new(),
            out: Plan {
                slots: self.slots.clone(),
                writes: self.writes.clone(),
                ..Plan::default()
            },
            id: BTreeMap::new(),
            high: BTreeSet::new(),
            pairs: BTreeMap::new(),
        };
        // Visit the original order, deferring only arithmetic producers.
        // Schedule their dependencies when a division or final store needs
        // them. A cyclic pack, unsupported use or deep tree declines the plan.
        let mut delayed = BTreeSet::new();
        for &g in &guards {
            delayed.insert(self.steps[g].a);
        }
        for (i, s) in self.steps.iter().enumerate().rev() {
            if delayed.contains(&i)
                && matches!(s.action, Action::Arithmetic(Add | Mul) | Action::Root)
            {
                delayed.insert(s.a);
                delayed.insert(s.b);
            }
        }
        let mut visited = 0;
        let mut next = 0;
        // Resume each released scalar near its original use, after
        // launching the independent work for that pair.
        let mut resume = vec![Vec::new(); guards.len()];
        for (i, s) in self.steps.iter().enumerate() {
            if matches!(s.action, Action::Check) {
                // Both checks must be consumed exclusively by adjacent
                // divisions. A dependency on the first quotient blocks zip.
                if self.last[i] != i {
                    return None;
                }
                visited += 1;
                // Start the next independent pair before using the current
                // one. Each division remains behind its exact guard. The
                // producer walk rejects a cycle or an unguarded quotient.
                let limit = visited + if pipeline { 3 } else { 0 };
                while next < guards.len() && next < limit {
                    let i = guards[next];
                    let j = guards[next + 1];
                    let (l, r) = (*self.steps.get(i + 1)?, *self.steps.get(j + 1)?);
                    for (g, d) in [(i, l), (j, r)] {
                        if !matches!(d.action, Action::Arithmetic(Div))
                            || d.wide
                            || self.steps[g].a != d.b
                        {
                            return None;
                        }
                    }
                    if l.a != r.a {
                        return None;
                    }
                    let a = p.scalar(l.a, 16)?;
                    let b = p.zip(l.b, r.b, 8)?;
                    p.push(Action::Check, b, b, true);
                    let v = p.push(Action::BroadcastDivide, a, b, true);
                    p.id.insert(i + 1, v);
                    p.id.insert(j + 1, v);
                    p.high.insert(j + 1);
                    for (left, right) in p.rematerialize.drain(..) {
                        resume[next].push(left);
                        resume[next + 1].push(right);
                    }
                    next += 2;
                }
                for &id in &resume[visited - 1] {
                    if matches!(self.steps[id].action, Action::Arithmetic(Sub)) && self.last[id] > i
                    {
                        p.scalar(id, 16)?;
                    }
                }
            } else if !matches!(s.action, Action::Arithmetic(Div))
                && !p.reload(s.action)
                && (!delayed.contains(&i) || self.last[i] == usize::MAX)
            {
                p.scalar(i, 24)?;
            }
        }
        for &slot in &self.writes {
            let v = p.scalar(self.values[&Field(slot)], 24)?;
            p.out.values.insert(Field(slot), v);
            p.out.last[v] = usize::MAX;
        }
        // Avoid paying for a vector shuffle on simple divisions alone.
        if !p
            .out
            .steps
            .iter()
            .any(|s| s.wide && matches!(s.action, Action::Root))
        {
            return None;
        }
        Some(p.out)
    }
}
