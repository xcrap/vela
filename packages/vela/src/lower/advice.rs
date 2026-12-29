// Explain an ordinary loop. Apply the change a source edit would make to its
// instructions, then ask the same loop passes again. Suggest the edit only when
// a pass accepts it or the repeated work is provably gone. Nothing here changes
// the emitted code, and nothing runs unless `vela explain` collects notes.
use super::*;
use crate::explain::{written, Allocation, Code, Edit, Element, Remark, Text, INDEX, PASS};
use crate::opt;

// A loop that counts one index up by one. Registers below `index` are outer.
struct Counted {
    pos: Pos,
    name: String,
    ops: Vec<Inst>,
    index: R,
    start: Val,
    stop: Val,
    // The bound as a reader would write it, and the buffer it measures.
    bound: String,
    measures: Option<String>,
    once: Vec<(R, Option<u64>)>,
    element: Option<Element>,
}

struct Source {
    name: String,
    ty: Ty,
    root: Val,
    len: Option<Val>,
    write: bool,
}

impl Source {
    fn vector(&self) -> bool {
        matches!(self.ty, Ty::Vector | Ty::ByteVector | Ty::StringVector)
    }
}

// A bound that is an expression without a name.
const UNNAMED: &str = "the end of the range";

fn touches(op: &Inst, v: Val) -> bool {
    let mut found = false;
    op.visit(|r| found |= v == Reg(r));
    found
}

fn writes(ops: &[Inst], r: R) -> usize {
    let mut count = 0;
    for op in ops {
        written(op, |d| count += usize::from(d == r));
    }
    count
}

fn all_writes(ops: &[Inst]) -> HashMap<R, usize> {
    let mut count = HashMap::new();
    for op in ops {
        written(op, |d| *count.entry(d).or_default() += 1);
    }
    count
}

fn used(ops: &[Inst]) -> std::collections::BTreeSet<R> {
    let mut found = std::collections::BTreeSet::new();
    for op in ops {
        op.visit(|r| { found.insert(r); });
    }
    found
}

fn index_check(op: &Inst) -> Option<(Val, Val)> {
    match *op {
        Guard(Ge, i, len, why) if why.why.ends_with("index out of bounds") => Some((i, len)),
        _ => None,
    }
}

// Rename registers in the instructions that loop passes understand.
fn rename(op: &Inst, map: &dyn Fn(R) -> Val) -> Option<Inst> {
    let v = |v| if let Reg(r) = v { map(r) } else { v };
    let d = |r| if let Reg(r) = map(r) { Some(r) } else { None };
    let all = |values: &[Val]| values.iter().map(|&x| v(x)).collect::<Vec<_>>();
    Some(match op {
        Literal(r, s) => Literal(d(*r)?, s.clone()),
        Length(r, a) => Length(d(*r)?, v(*a)),
        Copy(r, a) => Copy(d(*r)?, v(*a)),
        Bin(r, o, a, b) => Bin(d(*r)?, *o, v(*a), v(*b)),
        FloatBin(r, o, a, b) => FloatBin(d(*r)?, *o, v(*a), v(*b)),
        Sqrt(r, a) => Sqrt(d(*r)?, v(*a)),
        Popcount(r, a) => Popcount(d(*r)?, v(*a)),
        Madd(r, a, b, c) => Madd(d(*r)?, v(*a), v(*b), v(*c)),
        Select(r, o, a, b, x, y) => Select(d(*r)?, *o, v(*a), v(*b), v(*x), v(*y)),
        Mark(l) => Mark(*l),
        Jump(l) => Jump(*l),
        Branch(o, a, b, l) => Branch(*o, v(*a), v(*b), *l),
        Push(p, x, stride) => Push(v(*p), v(*x), *stride),
        Pop(r, p, stride, fault) => Pop(d(*r)?, v(*p), *stride, *fault),
        Load(r, a, b) => Load(d(*r)?, v(*a), v(*b)),
        LoadWord(r, a, b) => LoadWord(d(*r)?, v(*a), v(*b)),
        Store(a, b, c) => Store(v(*a), v(*b), v(*c)),
        StoreWord(a, b, c) => StoreWord(v(*a), v(*b), v(*c)),
        Guard(o, a, b, why) => Guard(*o, v(*a), v(*b), *why),
        Call(Some(r), name, args) => Call(Some(d(*r)?), name.clone(), all(args)),
        Call(None, name, args) => Call(None, name.clone(), all(args)),
        _ => return None,
    })
}

// Runtime calls that copy their first text and add to it.
fn appends(symbol: &str) -> bool {
    matches!(symbol, "vx_concat" | "vx_concat_many" | "vx_append_num")
}

fn number(n: u64) -> String {
    if n < 1 << 20 { n.to_string() } else { format!("{n:#x}") }
}

impl Ctx<'_> {
    pub(super) fn loop_body(
        &mut self,
        p: Pos,
        name: &str,
        start: Val,
        stop: Val,
        element: Option<(Ty, Val, bool)>,
        body: Block<'_>,
    ) -> Res<()> {
        self.enter_loop(p, element.clone());
        self.lower_loop(p, name, start, stop, element, body)?;
        self.leave_loop();
        Ok(())
    }

    pub(super) fn enter_loop(&mut self, p: Pos, element: Option<Element>) {
        if let Some(notes) = &mut self.notes {
            notes.enter(p, self.regs, element);
        }
    }

    pub(super) fn leave_loop(&mut self) {
        if let Some(notes) = &mut self.notes {
            notes.leave();
        }
    }

    pub(super) fn note_allocation(&mut self, pos: Pos, name: &str, kind: &'static str, ptr: Val, size: Val) {
        if let Some(notes) = &mut self.notes {
            notes.allocations.push(Allocation { pos, name: name.into(), kind, ptr, size });
        }
    }

    // `name = name + piece` copies all of `name` into a new string.
    pub(super) fn note_text(&mut self, pos: Pos, name: &str, target: R, value: Val) {
        let Some(notes) = &mut self.notes else { return };
        // Each piece may add to the text that an earlier piece produced.
        let mut whole = value;
        for op in self.code.iter().rev().take(64) {
            match op {
                Call(Some(r), f, args) if whole == Reg(*r) && appends(f) => whole = args[0],
                _ => {}
            }
        }
        if whole == Reg(target) && whole != value {
            notes.texts.push(Text { pos, name: name.into(), target, value });
        }
    }

    fn remark(&mut self, pos: Pos, code: Code, reason: String, edit: Edit, once: Vec<(R, Option<u64>)>) {
        if let Some(notes) = &mut self.notes {
            let (depth, head) = (notes.depth(), notes.head());
            notes.remark(Remark { pos, code, depth, head, reason, edit, once });
        }
    }

    fn sources(&self) -> Vec<Source> {
        let mut found: Vec<_> = self.vars.bindings().filter_map(|(name, binding)| {
            let (ty, root, len, write) = match binding {
                Binding::Buffer(ty, base, len, write) => (ty.clone(), *base, Some(*len), *write),
                Binding::Vector(ty, ptr, write) => (ty.clone(), *ptr, None, *write && *ty != Ty::StringVector),
                Binding::Scalar(ty @ (Ty::Str | Ty::Blob), r, _) => (ty.clone(), Reg(*r), None, false),
                _ => return None,
            };
            Some(Source { name: name.into(), ty, root, len, write })
        }).collect();
        found.sort_by(|a, b| a.name.cmp(&b.name));
        found
    }

    fn scalar_name(&self, v: Val) -> Option<String> {
        self.vars.bindings().filter(|(_, b)| matches!(b, Binding::Scalar(_, r, _) if v == Reg(*r)))
            .map(|(name, _)| name.to_owned()).min()
    }

    // The buffer whose length `v` holds. A temporary was read at loop entry. A
    // variable only counts when it copies the fixed length of a buffer.
    fn measured(&self, v: Val, code: &[Inst]) -> Option<(String, Vec<(R, Option<u64>)>)> {
        let sources = self.sources();
        if let Some(s) = sources.iter().find(|s| s.len == Some(v)) {
            return Some((s.name.clone(), vec![]));
        }
        let Reg(r) = v else { return None };
        let last = code.iter().rev().find(|op| {
            let mut hit = false;
            written(op, |d| hit |= d == r);
            hit
        })?;
        match *last {
            Copy(_, len) if self.scalar_name(v).is_some() => {
                let s = sources.iter().find(|s| s.len == Some(len) && matches!(len, Reg(_)))?;
                Some((s.name.clone(), vec![(r, None)]))
            }
            LoadWord(_, ptr, Imm(1)) if self.scalar_name(v).is_none() => {
                let s = sources.iter().find(|s| s.vector() && s.root == ptr)?;
                Some((s.name.clone(), vec![]))
            }
            Length(_, text) if self.scalar_name(v).is_none() => {
                let s = sources.iter().find(|s| s.root == text)?;
                Some((s.name.clone(), vec![]))
            }
            _ => None,
        }
    }

    // Offer a body to the passes in the order `lower_loop` tries them.
    fn form(&self, ops: &[Inst], index: R, start: Val, stop: Val, element: Option<&Element>) -> Option<&'static str> {
        let (mut regs, mut labels) = (self.regs + index + 1, self.labels);
        let end = labels;
        labels += 1;
        let iter = element.filter(|(ty, _, write)| !write && *ty != Ty::Str).map(|(_, base, _)| *base);
        if opt::index_range(ops, index, start, stop).is_some() {
            return Some("one bulk dictionary update");
        }
        if opt::word_sum(ops, index, start, stop).is_some() {
            return Some("one bulk map sum");
        }
        if opt::vector_range(ops, index, start, stop).is_some() {
            return Some("one bulk vector update");
        }
        if start == Imm(0) {
            if opt::buffer_sum(ops, index, stop, iter).is_some() {
                return Some("one vector sum");
            }
            if let Some(&(Ty::Bytes, base, write)) = element {
                if write && opt::progression(ops, index, base, stop).is_some() {
                    return Some("one vector fill");
                }
                if !write && opt::byte_count(ops, index, base, stop).is_some() {
                    return Some("one vector count");
                }
            }
            if opt::word_zip(ops, index, stop, labels, end).is_some() {
                return Some("one vector operation over whole arrays");
            }
        }
        if opt::fixed_rows(ops, index, start, stop, end, &mut regs, &mut labels).is_some()
            || opt::rows(ops, index, start, stop, end, &mut regs, &mut labels).is_some()
        {
            return Some("rows with one length test before the loop");
        }
        if opt::byte_span(ops, index, start, stop).is_some() {
            return Some("one length test and a vector sum");
        }
        let mut code = Vec::new();
        if start == Imm(0) {
            opt::reserve_append(&mut code, &mut ops.to_vec(), index, stop, &mut regs);
            if !code.is_empty() {
                return Some("appends after a single reservation");
            }
        }
        if !ops.iter().any(|op| touches(op, Reg(index))) {
            if start == Imm(0) && opt::repeat_fixed(ops, index + 1, stop, end).is_some() {
                return Some("f64 steps that stay in registers");
            }
            if start == Imm(0) && opt::sweep(ops, index, stop, end).is_some() {
                return Some("repeated steps on pairs of rows");
            }
            opt::batch_affine(&mut code, ops, index + 1, index, &mut regs, &mut labels, end);
            if !code.is_empty() {
                return Some("batches of 64 steps");
            }
        } else if start == Imm(0) && opt::sum_cycles(&mut code, ops, index, stop, &mut regs, &mut labels, end) {
            return Some("one period of the repeating pattern and a multiplication");
        } else if opt::overwrite_period(ops, index, &self.static_lengths).is_some() {
            return Some("only the writes that survive");
        }
        None
    }

    pub(super) fn explain_loop(
        &mut self,
        pos: Pos,
        name: &str,
        ops: Vec<Inst>,
        from: usize,
        index: R,
        start: Val,
        stop: Val,
        exits: bool,
    ) {
        // The unchanged body may already have a faster form. Then the ordinary
        // loop is only its fallback, and remarks from inside it are void.
        let element = self.notes.as_ref().and_then(|notes| notes.element());
        if !exits && self.form(&ops, index, start, stop, element.as_ref()).is_some() {
            return;
        }
        self.notes.as_mut().expect("notes").keep();
        if exits {
            return;
        }
        let (measures, once) = self.measured(stop, &self.code[..from]).unzip();
        let bound = match (stop, self.scalar_name(stop), &measures) {
            (Imm(n), ..) => n.to_string(),
            (_, Some(name), _) => name,
            (_, _, Some(name)) => format!("{name}.len"),
            _ => UNNAMED.into(),
        };
        let counted = Counted {
            pos,
            name: name.into(),
            ops,
            index,
            start,
            stop,
            bound,
            measures,
            once: once.unwrap_or_default(),
            element,
        };
        // An element loop has no index of its own to replace.
        if counted.element.is_none() {
            self.explain_index(&counted);
        }
        self.explain_constants(&counted);
        self.explain_body(&counted.ops, Some(&counted));
    }

    pub(super) fn explain_while(&mut self, pos: Pos, from: usize) {
        let Some(notes) = &mut self.notes else { return };
        notes.keep();
        let first = notes.first();
        let region = self.code[from..].to_vec();
        if let Some(counted) = self.counted(pos, from, &region, first) {
            let form = self.form(&counted.ops, counted.index, counted.start, counted.stop, None);
            if !self.explain_index(&counted) {
                if let Some(form) = form {
                    self.remark(
                        pos,
                        Code::WhileLoop,
                        format!("the loop passes never look at a while loop. As a for loop it would become {form}"),
                        Edit::Count { index: counted.name.clone() },
                        vec![],
                    );
                }
            }
        }
        self.explain_body(&region, None);
    }

    // `while i < n { …; i = i + 1 }` with i = 0 before it and a fixed bound.
    // Renumber it as lower_loop would: bound, index, then the locals.
    fn counted(&self, pos: Pos, from: usize, region: &[Inst], first: R) -> Option<Counted> {
        let [Mark(_), rest @ ..] = region else { return None };
        let test = rest.iter().position(|op| matches!(op, Branch(..)))?;
        let (head, tail) = rest.split_at(test);
        let [Branch(Ge, Reg(i), stop, _), body @ .., Bin(next, Add, Reg(old), Imm(1)), Jump(_), Mark(_)] = tail else {
            return None;
        };
        if next != i || old != i || *i >= first || writes(region, *i) != 1 || *stop == Reg(*i) {
            return None;
        }
        // The last write before the loop must reach it on every path.
        let entry = self.code[..from].iter().rev().take_while(|op| !matches!(op, Mark(_)))
            .find(|op| { let mut hit = false; written(op, |d| hit |= d == *i); hit })?;
        if !matches!(entry, Copy(_, Imm(0))) {
            return None;
        }
        let measured = match head {
            [] => {
                if matches!(stop, Reg(r) if writes(region, *r) != 0) {
                    return None;
                }
                self.measured(*stop, &self.code[..from])
            }
            // A length read in the condition is fixed while nothing can resize it.
            [op @ (LoadWord(r, root, Imm(1)) | Length(r, root))] if Reg(*r) == *stop => {
                let quiet = |op: &Inst| {
                    !touches(op, *root) || matches!(op, LoadWord(d, ..) | Length(d, _) if Reg(*d) != *root)
                };
                if !body.iter().all(quiet) {
                    return None;
                }
                self.measured(*stop, std::slice::from_ref(op))
            }
            _ => return None,
        };
        let index = first + 1;
        let map = |r: R| {
            if r == *i {
                Reg(index)
            } else if Reg(r) == *stop && r >= first {
                Reg(first)
            } else if r >= first {
                Reg(r + 2)
            } else {
                Reg(r)
            }
        };
        let ops = body.iter().map(|op| rename(op, &map)).collect::<Option<Vec<_>>>()?;
        let bound = match (*stop, self.scalar_name(*stop), &measured) {
            (Imm(n), ..) => n.to_string(),
            (_, Some(name), _) => name,
            (_, _, Some((name, _))) => format!("{name}.len"),
            _ => return None,
        };
        let (measures, once) = measured.unzip();
        Some(Counted {
            pos,
            name: self.scalar_name(Reg(*i))?,
            ops,
            index,
            start: Imm(0),
            stop: if let Reg(r) = stop { map(*r) } else { *stop },
            bound,
            measures,
            once: once.unwrap_or_default(),
            element: None,
        })
    }

    // Rewrite an index loop as a walk over the one buffer it indexes. Return the
    // body with a single element load and no check, and whether it writes.
    fn walk(&self, c: &Counted, source: &Source) -> Option<(Vec<Inst>, bool)> {
        let mut heads = HashMap::new();
        let mut alias = HashMap::new();
        let mut element = None;
        let (mut write, mut others) = (false, false);
        let mut out = Vec::new();
        let i = Reg(c.index);
        for op in &c.ops {
            let holds = |v: Val, slot: u64| match v {
                Reg(r) if heads.get(&r) == Some(&slot) => true,
                _ if slot == 0 => !source.vector() && v == source.root,
                _ => source.len == Some(v),
            };
            match *op {
                LoadWord(r, p, Imm(k @ 0..=1)) if source.vector() && p == source.root => {
                    heads.insert(r, k);
                }
                Length(r, p) if p == source.root => {
                    heads.insert(r, 1);
                }
                Guard(Ge, x, len, _) if x == i && holds(len, 1) => {}
                Load(r, base, x) | LoadWord(r, base, x) if x == i && holds(base, 0) => {
                    if write {
                        others = true;
                    }
                    if let Some(e) = element {
                        alias.insert(r, Reg(e));
                    } else {
                        element = Some(r);
                        out.push(if matches!(op, Load(..)) { Load(r, source.root, i) } else { LoadWord(r, source.root, i) });
                    }
                }
                Store(base, x, v) | StoreWord(base, x, v) if x == i && v != i && holds(base, 0) => {
                    write = true;
                    let v = if let Reg(r) = v { alias.get(&r).copied().unwrap_or(v) } else { v };
                    out.push(if matches!(op, Store(..)) { Store(source.root, i, v) } else { StoreWord(source.root, i, v) });
                }
                _ => {
                    if touches(op, i) {
                        return None;
                    }
                    let mut near = touches(op, source.root);
                    op.visit(|r| near |= heads.contains_key(&r));
                    if near {
                        // Other reads through a shared borrow stay legal.
                        if !matches!(op, Load(..) | LoadWord(..) | Guard(..)) || touches_target(op, source.root) {
                            return None;
                        }
                        others = true;
                    }
                    let map = |r: R| alias.get(&r).copied().unwrap_or(Reg(r));
                    match rename(op, &map) {
                        Some(op) => out.push(op),
                        None => others = true,
                    }
                }
            }
        }
        if element.is_none() && !write || write && (others || !source.write) {
            return None;
        }
        // With other accesses the simplified body is incomplete, so no pass may
        // judge it. The element check still goes away.
        if others {
            out.clear();
        }
        Some((out, write))
    }

    fn explain_index(&mut self, c: &Counted) -> bool {
        if c.start != Imm(0) {
            return false;
        }
        let Some((source, body, write)) = self.sources().into_iter().find_map(|s| {
            self.walk(c, &s).map(|(body, write)| (s, body, write))
        }) else {
            return false;
        };
        let same = c.measures.as_ref() == Some(&source.name);
        // A constant bound over a buffer of another length reads a real prefix.
        if !same && matches!(c.stop, Imm(_)) {
            return false;
        }
        let kind = match source.ty {
            Ty::Vector | Ty::Words => Ty::Words,
            Ty::Floats => Ty::Floats,
            Ty::StringVector => Ty::Str,
            _ => Ty::Bytes,
        };
        let form = self.form(&body, c.index, Imm(0), c.stop, Some(&(kind, source.root, write)));
        let (name, index, bound) = (&source.name, &c.name, &c.bound);
        let place = c.ops.iter().find_map(|op| match index_check(op) {
            Some((i, len)) if i == Reg(c.index) => Some((i, len)),
            _ => None,
        });
        let mut reason = if same {
            format!("{name}[{index}] is checked on {PASS}, although {index} always stays below {name}.len")
        } else {
            format!("{name}[{index}] is checked on {PASS}, because {bound} may exceed {name}.len")
        };
        let edit = Edit::Walk {
            buffer: name.clone(),
            index: index.clone(),
            write,
            whole: same,
        };
        let (code, pos) = if let Some(form) = form {
            reason.push_str(&format!(", which also hides {form}"));
            (Code::VectorLoop, c.pos)
        } else {
            // A renumbered while loop keeps its position in the original body.
            let at = place.and_then(|(i, len)| self.notes.as_ref()?.checked_at(Ge, i, len));
            (Code::BoundsCheck, at.or_else(|| self.first_check(&source, c)).unwrap_or(c.pos))
        };
        self.remark(pos, code, reason, edit, if same { c.once.clone() } else { vec![] });
        true
    }

    fn first_check(&self, source: &Source, c: &Counted) -> Option<Pos> {
        let notes = self.notes.as_ref()?;
        let i = self.vars.bindings().find_map(|(name, b)| match b {
            Binding::Scalar(_, r, _) if *name == c.name => Some(Reg(*r)),
            _ => None,
        })?;
        self.code[..].iter().rev().find_map(|op| match index_check(op) {
            Some((x, len)) if x == i && source.len.is_none_or(|n| n == len) => notes.checked_at(Ge, x, len),
            _ => None,
        })
    }

    // Names stand for registers. Only a literal in the loop reaches the passes.
    fn explain_constants(&mut self, c: &Counted) {
        let known: Vec<_> = self.constants(&c.ops).into_iter().filter(|(r, _)| *r < c.index).collect();
        let ask = |ctx: &Self, picks: &[(R, u64)]| {
            let map = |r: R| picks.iter().find(|(k, _)| *k == r).map_or(Reg(r), |(_, n)| Imm(*n));
            let ops = c.ops.iter().map(|op| rename(op, &map)).collect::<Option<Vec<_>>>()?;
            ctx.form(&ops, c.index, c.start, c.stop, c.element.as_ref())
        };
        let single = known.iter().find_map(|&pick| Some((vec![pick], ask(self, &[pick])?)));
        let found = single.or_else(|| (known.len() > 1).then(|| ask(self, &known).map(|form| (known.clone(), form)))?);
        if let Some((picks, form)) = found {
            let values: Vec<_> = picks.iter().filter_map(|&(r, n)| self.literal(r, n)).collect();
            if values.len() == picks.len() {
                let names: Vec<_> = values.iter().map(|(name, _)| name.as_str()).collect();
                self.remark(
                    c.pos,
                    Code::ConstantVariable,
                    format!("{} never changes, but the loop passes only accept literals here, which hides {form}", names.join(" and ")),
                    Edit::Literals(values),
                    picks.iter().map(|&(r, n)| (r, Some(n))).collect(),
                );
                return;
            }
        }
        let (mut divisor, mut count) = (None, 0);
        let ops: Vec<_> = c.ops.iter().map(|op| match *op {
            Bin(r, Rem, x, Imm(n)) if n.is_power_of_two() => {
                divisor = Some(n);
                count += 1;
                Bin(r, And, x, Imm(n - 1))
            }
            _ => op.clone(),
        }).collect();
        if let (Some(n), Some(form)) = (divisor, self.form(&ops, c.index, c.start, c.stop, c.element.as_ref())) {
            self.remark(
                c.pos,
                Code::PowerOfTwo,
                format!("the loop passes do not read `% {n}` as a repeating pattern, which hides {form}"),
                Edit::Masks(count),
                vec![],
            );
        }
    }

    // A name and the literal of its own type that it always holds.
    fn literal(&self, r: R, n: u64) -> Option<(String, String)> {
        let name = self.scalar_name(Reg(r))?;
        let value = match self.vars.get(&name)? {
            Binding::Scalar(Ty::U64, ..) => number(n),
            Binding::Scalar(Ty::I64, ..) => format!("i64({})", n as i64),
            Binding::Scalar(Ty::Bool, ..) => (n != 0).to_string(),
            _ => return None,
        };
        Some((name, value))
    }

    // Outer variables that have only ever held one number so far. Notes check
    // again at the end of the function that no later statement changes them.
    fn constants(&self, ops: &[Inst]) -> Vec<(R, u64)> {
        let count = all_writes(&self.code);
        let values: HashMap<_, _> = self.code.iter().filter_map(|op| match op {
            Copy(r, Imm(n)) if count[r] == 1 => Some((*r, *n)),
            _ => None,
        }).collect();
        used(ops).into_iter().filter(|r| self.scalar_name(Reg(*r)).is_some())
            .filter_map(|r| Some((r, *values.get(&r)?))).collect()
    }

    fn explain_body(&mut self, ops: &[Inst], range: Option<&Counted>) {
        self.explain_text(ops);
        self.explain_allocations(ops);
        self.explain_divisors(ops);
        self.explain_reads(ops, range);
    }

    fn explain_text(&mut self, ops: &[Inst]) {
        let Some(notes) = &self.notes else { return };
        let first = notes.first();
        let noted = |r: R, v: Val| notes.grown_here().iter().any(|t| t.target == r && t.value == v);
        // One edit serves every place where the loop adds to the same text.
        let mut found = Vec::<(Pos, String, R, usize)>::new();
        for t in notes.grown_here().iter().filter(|t| {
            let own = Reg(t.target);
            // Any other use would observe the text before the loop ends.
            t.target < first && ops.iter().all(|op| !touches(op, own) || match op {
                // A reset starts another text.
                Copy(d, v) => *d == t.target && noted(*d, *v),
                Call(None, f, _) => f == "vx_release",
                Call(Some(_), f, args) => appends(f) && args[0] == own && !args[1..].contains(&own),
                _ => false,
            })
        }) {
            match found.iter_mut().find(|f| f.2 == t.target) {
                Some(first) => first.3 += 1,
                None => found.push((t.pos, t.name.clone(), t.target, 1)),
            }
        }
        for (pos, name, _, places) in found {
            let places = if places == 1 { String::new() } else { format!(", in {places} places") };
            self.remark(
                pos,
                Code::TextGrowth,
                format!("{PASS} copies all of {name} into a new string{places}"),
                Edit::Parts { text: name },
                vec![],
            );
        }
    }

    // Values that every pass computes again. A register qualifies when its only
    // write in the loop is pure and all its inputs qualify.
    fn invariant(&self, ops: &[Inst], first: R) -> HashSet<R> {
        let count = all_writes(ops);
        let stable: Vec<_> = self.sources().into_iter()
            .filter(|s| s.vector() && self.stable(ops, s)).map(|s| s.root).collect();
        let mut fixed: HashSet<_> = used(ops).into_iter().filter(|r| *r < first && !count.contains_key(r)).collect();
        for op in ops {
            let pure = match op {
                Copy(..) | Length(..) | Madd(..) => true,
                Bin(_, o, ..) => !matches!(o, Div | Rem | SDiv | SRem),
                LoadWord(_, ptr, Imm(0 | 1)) => stable.contains(ptr),
                _ => false,
            };
            if !pure {
                continue;
            }
            let mut target = None;
            written(op, |r| target = Some(r));
            let Some(r) = target else { continue };
            let mut ok = r >= first && count[&r] == 1;
            op.visit(|x| ok &= x == r || fixed.contains(&x));
            if ok {
                fixed.insert(r);
            }
        }
        fixed
    }

    // No instruction in the loop can write this storage or replace it.
    fn stable(&self, ops: &[Inst], source: &Source) -> bool {
        let mut data = vec![source.root];
        for op in ops {
            if let LoadWord(r, ptr, Imm(0)) = op {
                if source.vector() && *ptr == source.root {
                    data.push(Reg(*r));
                }
            }
        }
        ops.iter().all(|op| match op {
            Store(base, ..) | StoreWord(base, ..) => !data.contains(base),
            Push(ptr, ..) | Pop(_, ptr, ..) => !data.contains(ptr),
            Call(_, _, args) | Invoke(_, _, args) | Indirect(_, _, args, ..) => {
                matches!(source.ty, Ty::Str | Ty::Blob) || !args.iter().any(|a| data.contains(a))
            }
            PackedRows(..) | SweepRows { .. } | FloatRepeat { .. } | FloatPair(_) => false,
            _ => true,
        } && !matches!(source.root, Reg(r) if writes(std::slice::from_ref(op), r) != 0))
    }

    fn explain_allocations(&mut self, ops: &[Inst]) {
        let Some(notes) = &self.notes else { return };
        let fixed = self.invariant(ops, notes.first());
        let found: Vec<_> = notes.allocated_here().iter().filter(|a| {
            let freed = ops.iter().any(|op| matches!(op, Call(None, f, args)
                if args.first() == Some(&a.ptr) && matches!(f.as_str(), "free" | "vx_vector_drop" | "vx_strings_free")));
            let leaves = ops.iter().any(|op| matches!(op, Yield(words) if words.contains(&a.ptr)));
            freed && !leaves && !matches!(a.size, Reg(r) if !fixed.contains(&r))
        }).map(|a| (a.pos, a.name.clone(), a.kind)).collect();
        for (pos, name, kind) in found {
            self.remark(
                pos,
                Code::Allocation,
                format!("{PASS} allocates and frees {name}, and the compiler never moves an allocation out of a loop"),
                Edit::Hoist { name, vector: kind == "vector" },
                vec![],
            );
        }
    }

    fn explain_divisors(&mut self, ops: &[Inst]) {
        let known = self.constants(ops);
        for op in ops {
            let Bin(_, o @ (Div | Rem | SDiv | SRem), _, Reg(m)) = *op else { continue };
            let Some(&(_, n)) = known.iter().find(|(r, _)| *r == m) else { continue };
            let Some((name, value)) = self.literal(m, n).filter(|_| n != 0) else { continue };
            let Some(pos) = self.notes.as_ref().and_then(|notes| notes.checked_at(Eq, Reg(m), Imm(0))) else { continue };
            let cost = match o {
                Rem => "a zero check and a hardware division",
                _ if n.is_power_of_two() => "a zero check and a hardware division",
                _ => "a zero check",
            };
            self.remark(
                pos,
                Code::ConstantVariable,
                format!("{name} is always {value}, but only a literal divisor is known here, so {PASS} repeats {cost}"),
                Edit::Literals(vec![(name, value)]),
                vec![(m, Some(n))],
            );
        }
    }

    // The same checked element, read again on every pass.
    fn explain_reads(&mut self, ops: &[Inst], range: Option<&Counted>) {
        let Some(notes) = &self.notes else { return };
        let fixed = self.invariant(ops, notes.first());
        let same = |v: Val| !matches!(v, Reg(r) if !fixed.contains(&r));
        let mut found = Vec::new();
        let mut moved = HashMap::new();
        for source in self.sources() {
            if !self.stable(ops, &source) {
                continue;
            }
            for (at, op) in ops.iter().enumerate() {
                let Some((i, len)) = index_check(op).filter(|(i, len)| same(*i) && same(*len)) else { continue };
                let load = (at + 1..ops.len().min(at + 3)).find_map(|k| match ops[k] {
                    Load(r, base, x) | LoadWord(r, base, x) => (x == i && same(base) && (
                        base == source.root && !source.vector()
                        || source.vector() && ops.iter().any(|op| {
                            matches!(op, LoadWord(r, ptr, Imm(0)) if Reg(*r) == base && *ptr == source.root)
                        })
                    )).then_some((k, r)),
                    _ => None,
                });
                if let (Some((k, value)), Some(pos)) = (load, notes.checked_at(Ge, i, len)) {
                    found.push((pos, source.name.clone()));
                    moved.insert(at, None);
                    moved.insert(k, Some(value));
                }
            }
        }
        let form = range.and_then(|c| self.form_without(c, &moved, &fixed));
        let reads = found.len();
        for (pos, buffer) in found {
            let read = format!("{buffer}[{INDEX}]");
            let hides = match form {
                Some(form) if reads == 1 => format!(", which also hides {form}"),
                Some(form) => format!(". The {reads} such reads in this loop also hide {form}"),
                None => String::new(),
            };
            self.remark(
                pos,
                Code::RepeatedRead,
                format!("{PASS} checks and reads {read} again, although neither changes in the loop{hides}"),
                Edit::Read { buffer },
                vec![],
            );
        }
    }

    // Ask the passes about the loop with these checks and loads done before it.
    fn form_without(&self, c: &Counted, moved: &HashMap<usize, Option<R>>, fixed: &HashSet<R>) -> Option<&'static str> {
        if moved.is_empty() {
            return None;
        }
        let mut ops: Vec<_> = c.ops.iter().enumerate().filter(|(i, _)| !moved.contains_key(i))
            .map(|(_, op)| op.clone()).collect();
        // The arithmetic that only served those reads leaves with them.
        loop {
            // `visit` also reports the register an instruction writes.
            let mut reads = HashMap::<R, usize>::new();
            ops.iter().for_each(|op| op.visit(|r| *reads.entry(r).or_default() += 1));
            let writes = all_writes(&ops);
            let before = ops.len();
            ops.retain(|op| match op {
                Bin(r, ..) | Copy(r, _) => !fixed.contains(r) || reads[r] > writes[r],
                _ => true,
            });
            if ops.len() == before {
                break;
            }
        }
        // Give each value a register from outside the loop that nothing here uses.
        let busy = used(&c.ops);
        let outer = [Some(c.start), Some(c.stop), c.element.as_ref().map(|e| e.1)];
        let mut free = (0..c.index).filter(|r| !busy.contains(r) && !outer.contains(&Some(Reg(*r))));
        let mut names = HashMap::new();
        for r in moved.values().flatten() {
            names.insert(*r, free.next()?);
        }
        let map = |r: R| Reg(names.get(&r).copied().unwrap_or(r));
        let ops = ops.iter().map(|op| rename(op, &map)).collect::<Option<Vec<_>>>()?;
        self.form(&ops, c.index, c.start, c.stop, c.element.as_ref())
    }
}

fn touches_target(op: &Inst, root: Val) -> bool {
    matches!(root, Reg(r) if writes(std::slice::from_ref(op), r) != 0)
}
