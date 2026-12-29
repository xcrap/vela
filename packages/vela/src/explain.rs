// Remarks for `vela explain`: an optimization that did not happen, why, and the
// source change that allows it. Lowering collects notes only while a report is
// wanted. Other commands see `None` and emit exactly the same code.
use crate::ast::{Pos, Ty};
use crate::ir::{Function, Inst, Inst::*, Op, Pair, Val, R};
use crate::inspect::text::{clean, PATH, SIGNATURE};
use crate::project::Project;
use crate::opt::{self, Refusal};
use crate::{position, quote, reachability, runtime};
use std::cell::RefCell;
use std::collections::btree_map::Entry;
use std::collections::{BTreeMap, BTreeSet};

mod edit;
pub use edit::Edit;
use edit::Source;

// Agents match on these names. Add new ones, but never rename them. The order
// breaks ties between remarks at the same loop depth: costly work comes first.
#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Debug)]
pub enum Code {
    TextGrowth,
    Allocation,
    VectorLoop,
    WhileLoop,
    ConstantVariable,
    PowerOfTwo,
    CallNotInlined,
    RepeatedRead,
    BoundsCheck,
}

impl Code {
    fn name(self) -> &'static str {
        match self {
            Self::TextGrowth => "text_growth",
            Self::Allocation => "allocation",
            Self::VectorLoop => "vector_loop",
            Self::WhileLoop => "while_loop",
            Self::ConstantVariable => "constant_variable",
            Self::PowerOfTwo => "power_of_two",
            Self::CallNotInlined => "call_not_inlined",
            Self::RepeatedRead => "repeated_read",
            Self::BoundsCheck => "bounds_check",
        }
    }
}

pub struct Remark {
    pub pos: Pos,
    pub code: Code,
    pub depth: usize,
    // The loop that the edit changes.
    pub head: Pos,
    pub reason: String,
    pub edit: Edit,
    // Valid only if the whole function writes these registers once. A number
    // also requires that this write is the constant.
    pub once: Vec<(R, Option<u64>)>,
}

// Why the arithmetic leaf rule in `lower/inline.rs` refused a helper.
#[derive(Clone, Copy)]
pub enum Stays {
    Long,
    Reused,
    And,
    Or,
    Expression,
    Shape,
}

struct Site {
    pos: Pos,
    callee: String,
    depth: usize,
    stays: Option<Stays>,
}

// An open loop. Remarks from inside a loop that a pass replaced are dropped.
struct Frame {
    pos: Pos,
    checks: usize,
    remarks: usize,
    allocations: usize,
    texts: usize,
    first: R,
    element: Option<Element>,
    kept: bool,
}

// The buffer a loop walks, and whether it may write the elements.
pub type Element = (Ty, Val, bool);

pub struct Allocation {
    pub pos: Pos,
    pub name: String,
    pub kind: &'static str,
    pub ptr: Val,
    pub size: Val,
}

pub struct Text {
    pub pos: Pos,
    pub name: String,
    pub target: R,
    pub value: Val,
}

#[derive(Default)]
pub struct Notes {
    remarks: Vec<Remark>,
    checks: Vec<(Op, Val, Val, Pos)>,
    sites: Vec<Site>,
    frames: Vec<Frame>,
    pub allocations: Vec<Allocation>,
    pub texts: Vec<Text>,
    // The leaf rule's answer for the call being lowered.
    pub stays: Option<Stays>,
}

impl Notes {
    // Registers from `first` upward belong to the new loop.
    pub fn enter(&mut self, pos: Pos, first: R, element: Option<Element>) {
        self.frames.push(Frame {
            pos,
            checks: self.checks.len(),
            first,
            element,
            remarks: self.remarks.len(),
            allocations: self.allocations.len(),
            texts: self.texts.len(),
            kept: false,
        });
    }

    // The ordinary form of the innermost open loop was emitted.
    pub fn keep(&mut self) {
        self.frames.last_mut().expect("open loop").kept = true;
    }

    pub fn leave(&mut self) {
        let frame = self.frames.pop().expect("open loop");
        if !frame.kept {
            self.remarks.truncate(frame.remarks);
        }
        self.allocations.truncate(frame.allocations);
        self.texts.truncate(frame.texts);
    }

    pub fn first(&self) -> R {
        self.frames.last().expect("open loop").first
    }

    pub fn head(&self) -> Pos {
        self.frames.last().expect("open loop").pos
    }

    pub fn element(&self) -> Option<Element> {
        self.frames.last().expect("open loop").element.clone()
    }

    pub fn depth(&self) -> usize {
        self.frames.len()
    }

    pub fn allocated_here(&self) -> &[Allocation] {
        &self.allocations[self.frames.last().map_or(0, |f| f.allocations)..]
    }

    pub fn grown_here(&self) -> &[Text] {
        &self.texts[self.frames.last().map_or(0, |f| f.texts)..]
    }

    pub fn check(&mut self, pos: Pos, op: Op, a: Val, b: Val) {
        self.checks.push((op, a, b, pos));
    }

    // The same check can also stand before the loop.
    pub fn checked_at(&self, op: Op, a: Val, b: Val) -> Option<Pos> {
        let key = |c: &&(Op, Val, Val, Pos)| (c.0, c.1, c.2) == (op, a, b);
        self.checks[self.frames.last().map_or(0, |f| f.checks)..].iter().find(key).map(|c| c.3)
    }

    pub fn call(&mut self, pos: Pos, callee: &str) {
        let stays = self.stays.take();
        self.sites.push(Site { pos, callee: callee.into(), depth: self.depth(), stays });
    }

    // One expression gets one remark. The innermost loop reports it first.
    pub fn remark(&mut self, remark: Remark) {
        if !self.remarks.iter().any(|r| r.pos == remark.pos) {
            self.remarks.push(remark);
        }
    }
}

struct Lowered {
    // The body as the inliner first saw it, before any call was replaced.
    body: Function,
    notes: Notes,
}

thread_local! {
    static REPORT: RefCell<Option<Vec<Lowered>>> = const { RefCell::new(None) };
}

pub fn start() {
    REPORT.with(|r| *r.borrow_mut() = Some(Vec::new()));
}

pub fn notes() -> Option<Box<Notes>> {
    REPORT.with(|r| r.borrow().is_some().then(Box::default))
}

fn copy(f: &Function) -> Function {
    Function { name: f.name.clone(), code: f.code.clone(), regs: f.regs, storage: f.storage }
}

pub fn collect(mut notes: Notes, f: &Function) {
    let mut writes = BTreeMap::<R, (usize, Option<u64>)>::new();
    for op in &f.code {
        written(op, |r| {
            let entry = writes.entry(r).or_default();
            entry.0 += 1;
            entry.1 = if let Copy(_, Val::Imm(n)) = op { Some(*n) } else { None };
        });
    }
    notes.remarks.retain(|remark| {
        remark.once.iter().all(|(r, n)| {
            writes.get(r).is_some_and(|(count, value)| *count == 1 && (n.is_none() || n == value))
        })
    });
    let body = copy(f);
    REPORT.with(|r| {
        if let Some(entries) = &mut *r.borrow_mut() {
            entries.push(Lowered { body, notes });
        }
    });
}

// Every register an instruction may write. List each variant, so that a new
// instruction cannot be mistaken for a read.
pub fn written(op: &Inst, mut f: impl FnMut(R)) {
    match op {
        Arg(r, _) | Literal(r, _) | Length(r, _) | FunctionAddress(r, _) | Copy(r, _)
        | Bin(r, ..) | FloatBin(r, ..) | Sqrt(r, _) | Popcount(r, _) | Convert(r, ..)
        | Madd(r, ..) | Select(r, ..) | SelectInc(r, ..) | Address(r, _) | Pop(r, ..)
        | Load(r, ..) | LoadWord(r, ..) | CountBytes(r, ..) | Call(Some(r), ..)
        | FloatPair(Pair::Sum(r, _)) => f(*r),
        Indirect(dest, ..) | Invoke(dest, ..) => dest.iter().copied().for_each(f),
        PackedRows(cursor, count, ..) => {
            f(*cursor);
            f(*count)
        }
        SweepRows { cursor, .. } => f(*cursor),
        FloatPair(Pair::Load(..) | Pair::Store(..) | Pair::Arithmetic(..) | Pair::Scale(..))
        | FloatRepeat { .. } | Yield(_) | Mark(_) | Jump(_) | Branch(..) | Push(..) | Store(..)
        | StoreWord(..) | Guard(..) | Call(None, ..) | Return(_) | Print(..) | PrintNumber(..)
        | Text(_) | Zero(..) => {}
    }
}

fn loops(code: &[Inst]) -> bool {
    let mut seen = BTreeSet::new();
    code.iter().any(|op| match op {
        Mark(l) => {
            seen.insert(*l);
            false
        }
        Jump(l) | Branch(_, _, _, l) => seen.contains(l),
        _ => false,
    })
}

fn calls_itself(f: &Function) -> bool {
    f.code.iter().any(|op| matches!(op, Call(_, n, _) | Invoke(_, n, _) if *n == f.name))
}

// Calls in loops that survived the inliner.
fn surviving<'a>(entry: &'a Lowered, emitted: &Function) -> Vec<&'a Site> {
    let mut left = BTreeMap::<&str, usize>::new();
    for op in &emitted.code {
        if let Call(_, name, _) | Invoke(_, name, _) = op {
            *left.entry(name).or_default() += 1;
        }
    }
    // The budget only shrinks, so the inliner always refuses the last sites.
    let mut sites = Vec::new();
    for site in entry.notes.sites.iter().rev() {
        let Some(n) = left.get_mut(site.callee.as_str()).filter(|n| **n != 0) else { continue };
        *n -= 1;
        if site.depth != 0 {
            sites.push(site);
        }
    }
    sites
}

// The reason a small helper stays a call, the edit that lifts it, and whether
// that edit keeps every result as written. A rewrite by hand makes no such claim.
fn refused(body: &Function, stays: Option<Stays>, at: Pos, source: &mut Source, address: bool) -> Option<(String, String, bool)> {
    // A recursive helper keeps a call at some depth whatever its caller does.
    if loops(&body.code) || calls_itself(body) {
        return None;
    }
    let name = body.name.strip_prefix("vx_user.").unwrap_or(&body.name);
    let here = format!("rewrite this call by hand as the body of {name}, with new names for its parameters and locals");
    let mut exact = None;
    let (why, edit) = match (opt::refusal(body)?, stays) {
        (Refusal::Budget, _) => (
            "the inliner has already added its limit of instructions to this function".into(),
            "move this loop by hand into a function of its own. Each function has its own limit".into(),
        ),
        (Refusal::Operations(found), _) => {
            let why = format!("the inliner does not take a helper that {}", found.join(" or "));
            // A callback type names the return value.
            if found[..] == ["returns nothing"] && !address {
                exact = source.valued(at);
            }
            (why, here)
        }
        (Refusal::Arithmetic, Some(why)) => {
            exact = match why {
                Stays::Reused => source.renamed(at),
                Stays::And => source.logic(at, "&&", false),
                Stays::Or => source.logic(at, "||", true),
                _ => None,
            };
            let why = match why {
                Stays::Reused => "it assigns to the same name twice, which the inliner does not follow",
                Stays::And => "the inliner does not take a helper with &&",
                Stays::Or => "the inliner does not take a helper with ||",
                Stays::Long => "it has more than three assignments",
                Stays::Expression => "it needs more than plain arithmetic and comparisons",
                Stays::Shape => "it is more than assignments, one `if … { return … }` and a final return",
            };
            (why.into(), here)
        }
        (Refusal::Arithmetic, None) => (
            "the inliner takes a helper with values other than u64 and bool only if it reads or writes bytes".into(),
            here,
        ),
    };
    let why = format!("{name} is small but stays a call: {why}");
    Some(match exact {
        Some(edit) => (why, edit, true),
        None => (why, edit, false),
    })
}

struct Row<'a> {
    depth: usize,
    code: Code,
    pos: Pos,
    function: &'a str,
    reason: String,
    suggestion: String,
    same: bool,
}

// Loops around the call sites of a function, following the deepest chain. A
// recursive edge adds nothing, and each function is visited once.
fn around<'a>(
    name: &'a str,
    callers: &BTreeMap<&'a str, Vec<(&'a str, usize)>>,
    known: &mut BTreeMap<&'a str, usize>,
) -> usize {
    if let Some(&depth) = known.get(name) {
        return depth;
    }
    known.insert(name, 0);
    let mut deepest = 0;
    for &(caller, depth) in callers.get(name).into_iter().flatten() {
        deepest = deepest.max(depth + around(caller, callers, known));
    }
    known.insert(name, deepest);
    deepest
}

// Stand for source text and for "every pass" until the report can read the loop.
pub const INDEX: &str = "\u{1}";
pub const PASS: &str = "\u{2}";
const LIMIT: usize = 12;
const NOTICE: &str = "Static information from the optimizer, not a profile. Measure before and after a change.";

pub fn report(project: &Project, functions: &[Function], file: &str, json: bool) {
    let entries = REPORT.with(|r| r.borrow_mut().take()).unwrap_or_default();
    // A program is what `main` reaches before inlining. An inlined function has
    // no calls left, yet its loops still run inside its callers.
    let mut used: Vec<_> = entries.iter().map(|e| copy(&e.body)).collect();
    if used.iter().any(|f| f.name == runtime::symbol("main")) {
        reachability::retain_used(&mut used, reachability::Roots::Main);
    }
    let used: BTreeSet<_> = used.into_iter().map(|f| f.name).collect();
    let bodies: BTreeMap<_, _> = entries.iter().map(|e| (e.body.name.as_str(), &e.body)).collect();
    // Bundled packages are part of the compiler, so their callers cannot edit them.
    let bundled: BTreeSet<_> = project.funcs.iter()
        .filter(|f| project.location(f.pos).0.starts_with("@std/"))
        .map(|f| runtime::symbol(&f.name)).collect();
    let own = |pos| project.location(pos).0.starts_with("@std/");
    let mut callers = BTreeMap::<&str, Vec<(&str, usize)>>::new();
    for e in entries.iter().filter(|e| used.contains(&e.body.name)) {
        for site in &e.notes.sites {
            callers.entry(&site.callee).or_default().push((&e.body.name, site.depth));
        }
    }
    let addressed: BTreeSet<_> = entries.iter().flat_map(|e| &e.body.code)
        .filter_map(|op| if let FunctionAddress(_, name) = op { Some(name) } else { None }).collect();
    // One view of each file, so that suggested names stay distinct.
    let mut sources = BTreeMap::<&str, Option<Source>>::new();
    let mut found = Vec::new();
    let mut known = BTreeMap::new();
    // A helper called from many loops is one remark, at its deepest call.
    let mut calls = BTreeMap::<(&str, String), (Row, usize)>::new();
    for e in entries.iter().filter(|e| used.contains(&e.body.name)) {
        let Some(emitted) = functions.iter().find(|f| f.name == e.body.name) else { continue };
        let outer = around(&e.body.name, &callers, &mut known);
        let function = project.funcs.iter().find(|f| runtime::symbol(&f.name) == e.body.name)
            .map_or("closure", |f| f.name.as_str());
        for site in surviving(e, emitted) {
            if bundled.contains(&site.callee) || own(site.pos) {
                continue;
            }
            let Some(body) = bodies.get(site.callee.as_str()) else { continue };
            // The inliner exposes one frame of a recursive caller instead.
            if calls_itself(&e.body) {
                continue;
            }
            let Some(helper) = project.funcs.iter().find(|f| runtime::symbol(&f.name) == site.callee) else { continue };
            let (path, text, at) = project.location(helper.pos);
            let Some(source) = sources.entry(path).or_insert_with(|| Source::new(text)) else { continue };
            let Some((reason, suggestion, same)) = refused(body, site.stays, at, source, addressed.contains(&site.callee)) else { continue };
            let (depth, code) = (site.depth + outer, Code::CallNotInlined);
            let row = Row { depth, code, pos: site.pos, function, reason: reason.clone(), suggestion, same };
            match calls.entry((&site.callee, reason)) {
                Entry::Vacant(slot) => {
                    slot.insert((row, 0));
                }
                Entry::Occupied(mut slot) => {
                    let (best, others) = slot.get_mut();
                    *others += 1;
                    if (row.depth, best.pos) > (best.depth, row.pos) {
                        *best = row;
                    }
                }
            }
        }
        for r in e.notes.remarks.iter().filter(|r| !own(r.pos)) {
            let (path, text, at) = project.location(r.pos);
            let (place, _, head) = project.location(r.head);
            let Some(source) = sources.entry(path).or_insert_with(|| Source::new(text)) else { continue };
            // An inlined helper can bring in a check from another function.
            let Some((suggestion, same)) = source.suggest(&r.edit, at, head).filter(|_| path == place) else { continue };
            let pass = if source.always(at, head) { "every pass" } else { "every pass that gets here" };
            let index = source.index(at).unwrap_or_default();
            found.push(Row {
                depth: r.depth + outer,
                code: r.code,
                pos: r.pos,
                function,
                reason: r.reason.replace(INDEX, index).replace(PASS, pass),
                suggestion,
                same,
            });
        }
    }
    for (mut row, others) in calls.into_values() {
        match others {
            0 => {}
            1 => row.reason.push_str(". One more call in a loop stays too"),
            _ => row.reason.push_str(&format!(". {others} more calls in loops stay too")),
        }
        found.push(row);
    }
    found.sort_by(|a, b| b.depth.cmp(&a.depth).then(a.code.cmp(&b.code)).then(a.pos.cmp(&b.pos)));
    let omitted = found.len().saturating_sub(LIMIT);
    found.truncate(LIMIT);
    if json {
        let rows: Vec<_> = found.iter().map(|row| {
            let Row { depth, code, pos, function, reason, suggestion, same } = row;
            let (path, source, at) = project.location(*pos);
            let (line, column) = position::diagnostic(source, at);
            format!(
                "{{\"code\":{},\"file\":{},\"line\":{line},\"column\":{column},\"function\":{},\"loop_depth\":{depth},\
                 \"reason\":{},\"suggestion\":{},\"same_results\":{same}}}",
                quote(code.name()), quote(path), quote(function), quote(reason), quote(suggestion),
            )
        }).collect();
        println!(
            "{{\"ok\":true,\"file\":{},\"static\":true,\"notice\":{},\"remarks\":[{}],\"omitted\":{omitted}}}",
            quote(file), quote(NOTICE), rows.join(","),
        );
        return;
    }
    if found.is_empty() {
        println!("No remarks for {}.\n{NOTICE}", clean(file, PATH));
        return;
    }
    for Row { depth, code, pos, reason, suggestion, .. } in &found {
        let (path, source, at) = project.location(*pos);
        let (line, column) = position::diagnostic(source, at);
        let place = format!("{}:{line}:{column}", clean(path, PATH));
        println!("{place}  [{}] {} (loop depth {depth})", code.name(), clean(reason, SIGNATURE));
        println!("{}  try: {}", " ".repeat(place.chars().count()), clean(suggestion, SIGNATURE));
    }
    if omitted != 0 {
        println!("{omitted} more at the same or a lower loop depth.");
    }
    println!("{NOTICE}");
}
