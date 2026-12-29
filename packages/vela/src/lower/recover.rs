// Continue checking after a statement fails. The ordinary checker still
// decides every error. This module only restores its state, marks a binding
// whose type is unknown and works out which exact edit an error calls for.
use super::*;
use crate::recover::spelling::Names as Used;
use crate::recover::words::{case, closest, quoted, Close, Words};
use crate::recover::{habits, Edit};
use crate::inspect::public::natives;
use std::cell::RefCell;
use std::ops::Range;
use std::rc::Rc;

pub struct Found {
    pub error: Error,
    pub hint: Option<String>,
    pub edit: Option<Edit>,
    // The statement around a corrected spelling, checked again afterwards.
    pub guess: Option<(Pos, Pos)>,
    // The edit changes a parameter, and so what every caller must write.
    pub signature: bool,
}

impl Found {
    fn plain(error: Error) -> Self {
        Self { error, hint: None, edit: None, guess: None, signature: false }
    }
}

#[derive(Default)]
pub struct Notes {
    // Editable files only, at their offsets in the import graph.
    pub words: Words,
    // Names of functions with a statement that no longer takes part.
    pub quiet: HashSet<Pos>,
    pub lost: HashSet<String>,
    // Where a blanked statement of a function may have declared each name.
    pub locals: HashMap<String, Vec<Range<Pos>>>,
    pub names: Rc<Used>,
    pub refused: HashSet<Pos>,
    pub no_guesses: bool,
}

pub(super) struct Recovery {
    notes: Notes,
    params: Vec<(String, Pos, bool)>,
    // The function being checked, by its name, and the blocks whose last
    // statement ends it.
    function: Pos,
    end: usize,
    tails: HashSet<(*const Tree, Id)>,
    seen: HashSet<(Pos, String, String)>,
    found: Vec<Found>,
    places: HashSet<Pos>,
    // Where each name is written, by its index in the words.
    index: HashMap<String, Vec<usize>>,
    // Names that may still be compared with a misspelled one.
    effort: usize,
    calls: Calls,
    visited: HashSet<(*const Tree, Id)>,
}

pub(super) type Shared = Option<Rc<RefCell<Recovery>>>;

// A use of a binding whose type an earlier error hides. Never shown.
pub(super) const SILENT: &str = "";

// Comparing every unknown name with every known one would take the square of
// their number. A program with this many mistakes needs no more suggestions.
const EFFORT: usize = 400_000;

const BUILTINS: &[&str] = &[
    "print", "text", "heap", "array", "floats", "bytes", "dict", "wordMap", "vector", "byteVector", "stringVector",
    "vectors", "byteVectors", "swapRow", "sort", "clear", "joinText", "push", "pop", "hasKey", "keyAt",
    "valueAt", "contains", "slice", "success", "failure", "fail", "readFile", "writeFile",
    "readBlob", "writeBlob", "files", "home",
    "arg", "freeze", "thaw", "snapshot", "view", "internKey", "copyBytes", "sqrt", "popcount", "floatBits",
    "fromBits", "escapeHtml", "jsonQuote",
];

pub fn survey(
    program: &[Func],
    declarations: &[Record],
    names: &Names,
    executable: bool,
    trusted: bool,
    notes: Notes,
) -> Res<Vec<Found>> {
    let (sigs, records) = signatures(program, declarations, names, executable, trusted)?;
    let mut index: HashMap<String, Vec<usize>> = HashMap::new();
    for (i, word) in notes.words.0.iter().enumerate().filter(|(_, w)| w.is_name()) {
        index.entry(word.text.clone()).or_default().push(i);
    }
    let shared = Rc::new(RefCell::new(Recovery {
        notes,
        index,
        effort: EFFORT,
        calls: Calls::read(program),
        places: HashSet::new(),
        params: Vec::new(),
        function: 0,
        end: 0,
        tails: HashSet::new(),
        seen: HashSet::new(),
        found: Vec::new(),
        visited: HashSet::new(),
    }));
    for f in program.iter().filter(|f| !f.external) {
        {
            let mut state = shared.borrow_mut();
            let Some(start) = state.notes.words.exact(f.pos) else { continue }; // A built-in module.
            let words = &state.notes.words;
            let open = (start..words.0.len()).find(|&i| words.text(i) == "{");
            state.end = open.and_then(|i| words.close(i)).unwrap_or(start);
            state.function = f.pos;
            if f.ret != Ty::Void {
                state.tails.insert(f.body().key());
            }
            state.params = f.params.iter().map(|p| (p.name.clone(), p.pos, p.mutable)).collect();
        }
        let mut ctx = Ctx::new(&sigs, &records, names, f.ret.clone(), f.name == "main", false);
        ctx.recovery = Some(shared.clone());
        if let Err(e) = ctx.function(f, &mut Vec::new()) {
            let mut state = shared.borrow_mut();
            if e.code != SILENT && !state.notes.quiet.contains(&f.pos) {
                let last = f.body().iter().last().map(Stmt::node);
                let stops = matches!(last, Some(S::Eval(e)) if matches!(e.node(), E::Call("fail", _)));
                let hint = (e.code == "missing_return" && stops)
                    .then(|| "fail stops the program, but the compiler still needs a return after it".into());
                state.found.push(Found { hint, ..Found::plain(e) });
            }
        }
    }
    let found = std::mem::take(&mut shared.borrow_mut().found);
    Ok(found)
}

// The statement after a failed one and the last statement of the block.
type Rest<'t> = Option<(Stmt<'t>, Stmt<'t>)>;

fn mentions(stmt: Stmt, name: &str) -> bool {
    fn block(stmts: Block, name: &str) -> bool {
        stmts.iter().any(|stmt| mentions(stmt, name))
    }
    fn expr(e: Expr, name: &str) -> bool {
        match e.node() {
            E::Var(n) | E::Len(n) | E::Field(n, _) => n == name,
            E::Index(n, i) => n == name || expr(i, name),
            E::Array(items) | E::Call(_, items) => items.iter().any(|(_, e)| expr(e, name)),
            E::Unary(_, a) => expr(a, name),
            E::Binary(_, a, b) => expr(a, name) || expr(b, name),
            E::Closure(c) => c.captures().any(|(_, n)| n == name) || block(c.body(), name),
            E::Num(_) | E::Float(_) | E::Bool(_) | E::Str(_) | E::Case(..) => false,
        }
    }
    match stmt.node() {
        S::Assign(n, e) => n == name || expr(e, name),
        S::Move(a, b) => a == name || b == name,
        S::SetIndex(n, i, e) => n == name || expr(i, name) || expr(e, name),
        S::SetField(n, _, e) => n == name || expr(e, name),
        S::Eval(e) | S::Return(Some(e)) => expr(e, name),
        S::Return(None) | S::Constant(..) | S::Break | S::Continue => false,
        S::ReturnMove(n) => n == name,
        S::Match(e, arms) => expr(e, name) || arms.iter().any(|arm| block(arm.body(), name)),
        S::If(e, a, b) => expr(e, name) || block(a, name) || block(b, name),
        S::While(e, body) => expr(e, name) || block(body, name),
        S::Range(_, a, b, body) => expr(a, name) || expr(b, name) || block(body, name),
        S::Each(_, _, n, body) => n == name || block(body, name),
    }
}

impl Recovery {
    // The words of the program with this text, in order.
    fn uses(&self, name: &str) -> &[usize] {
        self.index.get(name).map_or(&[], |all| all)
    }

    // Whether later statements of a block use a name. Only the ends of a long
    // list need the tree.
    fn mentions(&self, rest: Rest, name: &str) -> bool {
        let Some((first, last)) = rest else { return false };
        let words = &self.notes.words;
        let uses = self.uses(name);
        let between = &uses[uses.partition_point(|&i| words.pos(i) < first.pos())..];
        between.first().is_some_and(|&i| words.pos(i) < last.pos()) || mentions(first, name) || mentions(last, name)
    }

    fn compare<'a>(&mut self, name: &str, known: impl Iterator<Item = &'a str>) -> Close {
        let mut near = Vec::new();
        for other in known {
            if self.effort == 0 {
                return Close::None;
            }
            self.effort -= 1;
            if other.len().abs_diff(name.len()) <= 2 {
                near.push(other);
            }
        }
        closest(name, near.into_iter().map(String::from))
    }
}

// How the program lends the parameters of its functions.
#[derive(Default)]
struct Calls {
    // For each function by its position, the parameters that every call lends
    // with mut.
    lent: HashSet<(Pos, String)>,
    // Parameters written without mut in the declaration, by function name.
    written: HashSet<(String, String)>,
}

impl Calls {
    fn read(program: &[Func]) -> Self {
        let by_name: HashMap<&str, &Func> = program.iter().map(|f| (f.name.as_str(), f)).collect();
        let mut calls = Self::default();
        let mut shared: HashSet<(Pos, String)> = HashSet::new();
        for f in program {
            let prefix = f.name.rfind('.').map_or("", |i| &f.name[..=i]);
            let find = |name: &str| by_name.get(name).or_else(|| by_name.get(format!("{prefix}{name}").as_str())).copied();
            let mut written = HashSet::new();
            walk(f.body(), &mut |node| match node {
                Node::Write(name) => {
                    written.insert(name.to_owned());
                }
                Node::Call(name, args) => {
                    for (mutable, e) in args.iter() {
                        if let (true, E::Var(name)) = (mutable, e.node()) {
                            written.insert(name.to_owned());
                        }
                    }
                    let Some(to) = find(name) else { return };
                    for (param, (mutable, _)) in to.params.iter().zip(args.iter()) {
                        let set = if mutable { &mut calls.lent } else { &mut shared };
                        set.insert((to.pos, param.name.clone()));
                    }
                }
                // As a callback its type matters, so nothing may change it.
                Node::Name(name) => {
                    if let Some(to) = find(name) {
                        shared.extend(to.params.iter().map(|p| (to.pos, p.name.clone())));
                    }
                }
            });
            let short = &f.name[prefix.len()..];
            let undeclared = f.params.iter().filter(|p| !p.mutable && written.contains(&p.name));
            calls.written.extend(undeclared.map(|p| (short.to_owned(), p.name.clone())));
        }
        calls.lent.retain(|key| !shared.contains(key));
        calls
    }

    fn lent(&self, function: Pos, param: &str) -> bool {
        self.lent.contains(&(function, param.to_owned()))
    }

    // Whether the function called around word t writes to this parameter.
    fn writes(&self, words: &Words, t: usize, param: &str) -> bool {
        let mut depth = 0usize;
        let open = (0..t).rev().find(|&i| {
            match words.text(i) {
                ")" | "]" => depth += 1,
                "(" | "[" if depth > 0 => depth -= 1,
                "(" => return true,
                _ => {}
            }
            false
        });
        open.is_some_and(|i| i > 0 && self.written.contains(&(words.text(i - 1).to_owned(), param.to_owned())))
    }
}

enum Node<'a> {
    Write(&'a str),
    Name(&'a str),
    Call(&'a str, Args<'a>),
}

fn walk(stmts: Block, see: &mut dyn FnMut(Node)) {
    fn expr(e: Expr, see: &mut dyn FnMut(Node)) {
        match e.node() {
            E::Var(name) | E::Field(name, _) => see(Node::Name(name)),
            E::Index(_, i) => expr(i, see),
            E::Array(items) => items.iter().for_each(|(_, e)| expr(e, see)),
            E::Call(name, args) => {
                see(Node::Call(name, args));
                args.iter().for_each(|(_, e)| expr(e, see));
            }
            E::Unary(_, a) => expr(a, see),
            E::Binary(_, a, b) => {
                expr(a, see);
                expr(b, see);
            }
            E::Closure(c) => walk(c.body(), see),
            E::Len(_) | E::Num(_) | E::Float(_) | E::Bool(_) | E::Str(_) | E::Case(..) => {}
        }
    }
    for stmt in stmts.iter() {
        match stmt.node() {
            S::Assign(_, e) | S::Eval(e) | S::Return(Some(e)) => expr(e, see),
            S::SetIndex(name, i, e) => {
                see(Node::Write(name));
                expr(i, see);
                expr(e, see);
            }
            S::SetField(name, _, e) => {
                see(Node::Write(name));
                expr(e, see);
            }
            S::Move(..) | S::Return(None) | S::ReturnMove(_) | S::Constant(..) | S::Break | S::Continue => {}
            S::Match(e, arms) => {
                expr(e, see);
                arms.iter().for_each(|arm| walk(arm.body(), see));
            }
            S::If(e, yes, no) => {
                expr(e, see);
                walk(yes, see);
                walk(no, see);
            }
            S::While(e, body) => {
                expr(e, see);
                walk(body, see);
            }
            S::Range(_, a, b, body) => {
                expr(a, see);
                expr(b, see);
                walk(body, see);
            }
            S::Each(_, mutable, name, body) => {
                if mutable {
                    see(Node::Write(name));
                }
                walk(body, see);
            }
        }
    }
}

impl Ctx<'_> {
    // Check every statement of a block. Errors are recorded, never returned.
    pub(super) fn salvage(&mut self, stmts: Block) -> bool {
        let Some(shared) = self.recovery.clone() else { return false };
        shared.borrow_mut().visited.insert(stmts.key());
        let mut done = false;
        let mut reported = false;
        let mut exit = "return";
        let tail = shared.borrow().tails.contains(&stmts.key());
        let end = stmts.iter().last();
        let mut remaining = stmts;
        while let Some((stmt, after)) = remaining.split_first() {
            remaining = after;
            let (p, s) = (stmt.pos(), stmt.node());
            let last = tail && after.is_empty();
            if let (true, S::If(_, yes, no)) = (last, s) {
                shared.borrow_mut().tails.extend([yes.key(), no.key()]);
            }
            if let (true, S::Match(_, arms)) = (last, s) {
                shared.borrow_mut().tails.extend(arms.iter().map(|arm| arm.body().key()));
            }
            if done && !reported {
                reported = true;
                let function = shared.borrow().function;
                if shared.borrow().notes.quiet.contains(&function) {
                    continue; // A misplaced brace can move a return.
                }
                let message = format!("unreachable statement after {exit}");
                let error = Error { pos: p, code: "unreachable", message };
                shared.borrow_mut().found.push(Found::plain(error));
            }
            if !done {
                exit = match s {
                    S::Break => "break",
                    S::Continue => "continue",
                    _ => "return",
                };
            }
            if let S::Assign(name, e) = s {
                if matches!(self.vars.get(name), Some(Binding::Unknown)) {
                    self.sweep(e);
                    continue;
                }
            }
            let (vars, owners) = (self.vars.mark(), self.owners.mark());
            let (code, drops) = (self.code.len(), self.drops.len());
            match self.stmt(stmt) {
                Ok(returns) => {
                    done |= returns;
                    self.finish(0);
                }
                Err(e) => {
                    let more = self.other_cases(&e, s);
                    let rest = after.split_first().map(|(next, _)| next).zip(end);
                    self.vars.undo(vars);
                    self.owners.undo(owners);
                    self.code.truncate(code);
                    self.drops.truncate(drops);
                    self.temps.clear();
                    let returns = last && self.returned(&e, s);
                    if !returns {
                        self.report(e, s, rest);
                    }
                    more.into_iter().for_each(|e| self.report(e, s, None));
                    done |= self.resume(s) || returns;
                }
            }
        }
        done
    }

    // A match stops at its first wrong case. Find the others as well.
    fn other_cases(&mut self, e: &Error, s: S) -> Vec<Error> {
        let S::Match(subject, arms) = s else { return Vec::new() };
        if e.code != "unknown_case" {
            return Vec::new();
        }
        let Ok((Ty::Enum(name), _)) = self.expr(subject) else { return Vec::new() };
        let cases = arms.iter().flat_map(Arm::cases).filter(|(pos, _)| *pos > e.pos);
        cases.filter_map(|(pos, case)| self.names.case(pos, &name, case).err()).collect()
    }

    // Look at the parts of a failed statement that do not depend on the
    // error. Returns whether the statement leaves the function.
    fn resume(&mut self, s: S) -> bool {
        match s {
            S::Assign(name, e) => {
                self.sweep(e);
                if !self.vars.contains_key(name) {
                    self.vars.insert(name.to_owned(), Binding::Unknown);
                }
            }
            S::Move(name, _) => {
                if !self.vars.contains_key(name) {
                    self.vars.insert(name.to_owned(), Binding::Unknown);
                }
            }
            S::SetIndex(_, i, e) => {
                self.sweep(i);
                self.sweep(e);
            }
            S::SetField(_, _, e) | S::Eval(e) => self.sweep(e),
            S::Return(e) => {
                if let Some(e) = e {
                    self.sweep(e);
                }
                return true;
            }
            S::ReturnMove(_) | S::Break | S::Continue => return true,
            S::If(e, yes, no) => {
                self.sweep(e);
                let a = self.unvisited(yes, None);
                let b = self.unvisited(no, None);
                return a && b;
            }
            S::Match(e, arms) => {
                self.sweep(e);
                // Look into every arm, also after one that does not return.
                return arms.iter().fold(true, |all, arm| self.unvisited(arm.body(), None) && all);
            }
            S::Constant(..) => {}
            S::While(e, body) => {
                self.sweep(e);
                self.unvisited_loop(body, None);
            }
            S::Range(name, a, b, body) => {
                self.sweep(a);
                self.sweep(b);
                self.unvisited_loop(body, Some(name));
            }
            S::Each(name, _, _, body) => {
                self.unvisited_loop(body, Some(name));
            }
        }
        false
    }

    // A loop body may still break or continue.
    fn unvisited_loop(&mut self, body: Block, variable: Option<&str>) {
        self.enter_exit(None);
        self.unvisited(body, variable);
        self.leave_exit();
    }

    fn unvisited(&mut self, body: Block, variable: Option<&str>) -> bool {
        let seen = self.recovery.as_ref().is_some_and(|r| r.borrow().visited.contains(&body.key()));
        if body.is_empty() || seen {
            return false;
        }
        let fresh = variable.filter(|name| !self.vars.contains_key(name));
        if let Some(name) = fresh {
            self.vars.insert(name.to_owned(), Binding::Unknown);
        }
        // A block records its own errors while recovering.
        let done = self.block(body).unwrap_or(false);
        if let Some(name) = fresh {
            self.vars.remove(name);
        }
        done
    }

    // Names and call shapes are independent of the types around them, so a
    // statement can report several at once.
    fn sweep(&mut self, e: Expr) {
        let (p, node) = (e.pos(), e.node());
        match node {
            E::Var(name) | E::Len(name) | E::Field(name, _) | E::Index(name, _) => {
                let function = matches!(node, E::Var(_)) && self.sigs.contains_key(format!("{}{name}", self.prefix).as_str());
                // The base of module.Enum.Case holds both names.
                let name = name.split('.').next().unwrap();
                let module = matches!(node, E::Field(..) | E::Len(_)) && self.imports.iter().any(|m| m == name);
                if !self.vars.contains_key(name) && !function && !module {
                    let missing = Error { pos: p, code: "unknown_name", message: format!("undefined name '{name}'") };
                    self.report(missing, S::Return(None), None);
                }
                if let E::Index(_, i) = node {
                    self.sweep(i);
                }
            }
            E::Call(name, args) => {
                let local = name.strip_prefix(&self.prefix).is_some_and(|n| self.vars.contains_key(n));
                let known = self.sigs.get(name).copied();
                // Enum(number) converts, and the compiler implements some
                // operations of its own modules.
                let builtin = is_builtin(name) || self.records.contains_key(name) || self.names.enums.contains_key(name)
                    || name.split_once('.').is_some_and(|(module, _)| natives(module).any(|n| n.name == name));
                if known.is_none() && !builtin && !local {
                    let missing = Error { pos: p, code: "unknown_function", message: format!("undefined function '{name}'") };
                    self.report(missing, S::Return(None), None);
                }
                if let Some(f) = known.filter(|f| f.params.len() == args.len()) {
                    for (param, (mutable, e)) in f.params.iter().zip(args.iter()) {
                        if param.mutable != mutable {
                            let action = if param.mutable { "add" } else { "remove" };
                            let message = format!("{action} mut for parameter '{}'", param.name);
                            self.report(Error { pos: e.pos(), code: "borrow_mode", message }, S::Return(None), None);
                        }
                    }
                }
                for (_, e) in args.iter() {
                    self.sweep(e);
                }
            }
            E::Array(items) => items.iter().for_each(|(_, e)| self.sweep(e)),
            E::Unary(_, a) => self.sweep(a),
            E::Binary(_, a, b) => {
                self.sweep(a);
                self.sweep(b);
            }
            E::Closure(_) | E::Num(_) | E::Float(_) | E::Bool(_) | E::Str(_) | E::Case(..) => {}
        }
    }

    fn propagates(&self) -> bool {
        self.entry || self.ret.payload().is_some()
    }

    fn report(&self, mut e: Error, s: S, rest: Rest) {
        let Some(shared) = &self.recovery else { return };
        let mut state = shared.borrow_mut();
        let state = &mut *state;
        if e.code == SILENT || state.places.contains(&e.pos) {
            return;
        }
        let name = quoted(&e.message).unwrap_or("").to_owned();
        let local = name.strip_prefix(&self.prefix).unwrap_or(&name);
        let hidden = |name: &str| state.notes.locals.get(name).is_some_and(|spans| spans.iter().any(|s| s.contains(&e.pos)));
        let words = &state.notes.words;
        let t = words.at(e.pos);
        let lost = match e.code {
            "unknown_name" => hidden(&name) || state.notes.lost.contains(&format!("{}{name}", self.prefix)),
            // The compiler generates some package calls from a known literal.
            "unknown_function" if name.split_once('.').is_some_and(|(m, _)| crate::project::bundled(m)) => {
                let (_, end) = words.line(t);
                words.0[t..].iter().take_while(|w| w.pos < end).any(|w| hidden(&w.text))
            }
            "unknown_function" => state.notes.lost.contains(&name) || hidden(local)
                || matches!(self.vars.get(local), Some(Binding::Unknown)),
            "unknown_module" => name.strip_prefix("import ").is_some_and(|m| state.notes.lost.contains(&format!("{m}."))),
            // A struct with a damaged field has another number of them.
            "arity" | "unknown_field" | "type_mismatch" | "duplicate" if state.notes.lost.iter().any(|s| s.ends_with('(')) => {
                let damaged = |record: &str| state.notes.lost.contains(&format!("{record}("));
                let (_, end) = words.line(t);
                let made = |w: &crate::recover::words::Word| damaged(&w.text) || damaged(&format!("{}{}", self.prefix, w.text))
                    || matches!(self.vars.get(&w.text), Some(Binding::Scalar(Ty::Struct(record), ..)) if damaged(record));
                damaged(&name) || words.0[t..].iter().take_while(|w| w.pos < end).any(made)
            }
            _ => false,
        };
        if lost {
            return;
        }
        let word = words.text(t).to_owned();
        let advice = self.advise(state, &mut e, &name, s, rest);
        let Advice { hint, edit, guess, signature } = advice;
        let refused = state.notes.refused.contains(&state.notes.words.pos(t));
        let edit = edit.filter(|_| !refused);
        // One bad binding should not repeat at each of its uses. With an edit
        // every use needs its own.
        let repeats = e.code.starts_with("unknown_") || e.code == "read_only" || e.code == "type_mismatch" && self.vars.contains_key(&word);
        if edit.is_none() && repeats && !state.seen.insert((state.function, word, e.message.clone())) {
            return;
        }
        state.places.insert(e.pos);
        state.found.push(Found { error: e, hint, edit, guess, signature });
    }

    // One exact edit where the intent is clear, otherwise at most a hint.
    fn advise(&self, state: &mut Recovery, e: &mut Error, name: &str, s: S, rest: Rest) -> Advice {
        let Some(t) = state.notes.words.exact(e.pos) else { return Advice::default() };
        if matches!(e.code, "unknown_name" | "unknown_function" | "unknown_field") {
            return self.unknown(state, e, name, t);
        }
        let words = &state.notes.words;
        let insert = |pos: Pos, text: &str| Advice::edit(pos, 0, text);
        // A Result used as the value inside it, whatever the check that failed.
        for name in [words.text(t), name] {
            if let Some(Binding::Scalar(ty, ..)) = self.vars.get(name) {
                // In a condition .ok may be meant instead.
                let tested = e.message.starts_with("expected bool");
                if ty.payload().is_some() && !tested {
                    if let Some(advice) = self.unwrap(state, name, t) {
                        return advice;
                    }
                }
            }
        }
        match e.code {
            "borrow_mode" if e.message.starts_with("add mut") || e.message.starts_with("use mut for") => {
                if words.is_name(t) && matches!(words.text(t + 1), "," | ")" | "[") {
                    return insert(e.pos, "mut ");
                }
            }
            "borrow_mode" if t > 0 && words.text(t - 1) == "mut" => {
                let from = words.pos(t - 1);
                if state.calls.writes(words, t, name) {
                    return Advice::hint(format!("The function writes to '{name}', so its declaration needs mut too"));
                }
                return Advice::edit(from, e.pos - from, "");
            }
            "read_only" => return self.writable(state, e, name, s, t),
            "buffer_copy" if t > 1 && words.text(t - 1) == "(" && words.is_name(t - 2) => {
                let maker = words.text(t - 2);
                if matches!(maker, "vector" | "byteVector" | "array" | "floats" | "bytes" | "heap") {
                    return Advice::hint(format!("{maker}(n) takes a length. Copy the elements in a loop"));
                }
            }
            "buffer_rebind" if state.params.iter().any(|(p, ..)| p == words.text(t)) => {
                let name = words.text(t);
                return Advice::hint(format!("The caller owns '{name}'. Write the new elements into it instead"));
            }
            "buffer_copy" => {
                let S::Assign(_, value) = s else { return Advice::default() };
                if let E::Var(source) = value.node() {
                    if value.pos() == e.pos && self.owners.contains(source) {
                        if !state.mentions(rest, source) {
                            return insert(e.pos, "move ");
                        }
                        return Advice::hint(format!(
                            "'{source}' is used again below. Pass it to a function as a loan, or move it after its last use"
                        ));
                    }
                }
            }
            "buffer_escape" => {
                let S::Return(Some(value)) = s else { return Advice::default() };
                if let E::Var(source) = value.node() {
                    let Some(Binding::Buffer(ty, base, _, true)) = self.vars.get(source) else { return Advice::default() };
                    let heap = self.drops.iter().any(|d| matches!(d, DropAction::Free(ptr) if ptr == base));
                    if heap && *ty == self.ret {
                        return insert(value.pos(), "move ");
                    }
                }
            }
            // The wildcard arm of other languages.
            "unknown_case" if words.text(t) == "_" && words.text(t + 1) == "{" => return Advice::edit(e.pos, 1, "else"),
            "unknown_case" => {
                let (hint, edit) = case(words, &state.notes.names, t, &e.message);
                return Advice { hint, edit, ..Advice::default() };
            }
            "not_struct" if matches!(words.text(t + 2), "length" | "size" | "count") && words.text(t + 1) == "." => {
                let at = words.pos(t + 2);
                e.message += ". Its length is .len";
                return Advice::edit(at, words.text(t + 2).len(), "len");
            }
            // Dropping a Result can mean to ignore a failure or to stop there,
            // so unused_result keeps its general advice.
            "print_type" if e.message.contains("use ?") => {
                let made = Some(words.text(t + 2)).filter(|n| self.vars.contains_key(*n) && words.text(t + 3) == ")");
                return made
                    .and_then(|name| self.unwrap(state, name, t + 2))
                    .unwrap_or_else(|| self.question(words, t + 2));
            }
            "type_mismatch" => return self.mismatch(state, e, s, t),
            "arity" => {
                if let Some(f) = self.sigs.get(name) {
                    let params: Vec<_> = f
                        .params
                        .iter()
                        .map(|p| format!("{}{}: {}", if p.mutable { "mut " } else { "" }, p.name, p.ty))
                        .collect();
                    return Advice::hint(format!("Declared as {name}({})", params.join(", ")));
                }
                if let Some(record) = self.records.get(name) {
                    let fields: Vec<_> = record.fields.iter().map(|f| format!("{}: {}", f.name, f.ty)).collect();
                    return Advice::hint(format!("Fields in order: {}", fields.join(", ")));
                }
            }
            "unused" => {
                if let Some(text) = habits::absent(words.text(t)) {
                    return Advice::hint(text.into());
                }
                // x-- also reads as a subtraction from the next line.
                if let Some(habit) = habits::step(words, t) {
                    e.pos = habit.pos;
                    e.message = habit.message;
                    return Advice { edit: habit.edit, ..Advice::default() };
                }
            }
            _ => {}
        }
        Advice::default()
    }

    // A write through a parameter or loop element that lacks mut.
    fn writable(&self, state: &Recovery, e: &Error, name: &str, s: S, t: usize) -> Advice {
        let words = &state.notes.words;
        if e.message.starts_with("cannot reassign") {
            let header = state.uses(name).iter().filter(|&&i| i > 0 && i <= t).rfind(|&&i| words.text(i - 1) == "for").map(|i| i - 1);
            let scalar = state.params.iter().any(|(p, ..)| p == name);
            return match header {
                // With mut the assignment would write into the collection,
                // while in most languages it changes only the variable.
                Some(i) if !scalar && words.text(i + 2) == "in" && words.text(i + 4) == "{" => {
                    let source = words.text(i + 3);
                    Advice::hint(format!("Assign to a new local, or write for mut {name} in {source} to change '{source}' itself"))
                }
                _ if scalar => Advice::hint(format!("Parameters are read-only. Copy '{name}' to a new local first")),
                _ => Advice::hint(format!("'{name}' is read-only here. Assign to a new local")),
            };
        }
        if !e.message.contains("requires mut") {
            return Advice::default();
        }
        let target = match s {
            S::SetIndex(name, ..) | S::Each(_, _, name, _) => name,
            _ => words.text(t),
        };
        match state.params.iter().find(|(p, _, mutable)| p == target && !mutable) {
            // Every caller already lends it for writing.
            Some((_, pos, _)) if state.calls.lent(state.function, target) => Advice { signature: true, ..Advice::edit(*pos, 0, "mut ") },
            Some(_) => Advice::hint(format!("To change the caller's '{target}', add mut to the parameter and to each call")),
            None => Advice::default(),
        }
    }

    // A name that is not declared where it is used.
    fn unknown(&self, state: &mut Recovery, e: &mut Error, name: &str, t: usize) -> Advice {
        let words = &state.notes.words;
        if e.code == "unknown_function" {
            return self.unknown_function(state, e, name, t);
        }
        if e.code == "unknown_name" {
            let span = words.0[t..].iter().take_while(|w| w.pos == e.pos || !w.new_line);
            let Some(at) = span.into_iter().find(|w| w.text == name).map(|w| w.pos) else { return Advice::default() };
            if let Some(text) = habits::absent(name) {
                return Advice::hint(text.into());
            }
            if matches!(name, "True" | "False") && !state.notes.names.declares(name) {
                return Advice::edit(at, name.len(), if name == "True" { "true" } else { "false" });
            }
            let near = state.compare(name, self.vars.names().map(String::as_str));
            let constants = self.names.consts.iter().filter_map(|c| c.name.strip_prefix(&self.prefix));
            let constants = state.compare(name, constants.filter(|name| !name.contains('.')));
            return self.spelled(state, at, name, near.join(name, constants), t);
        }
        if e.message.starts_with("a Result has") {
            return Advice::hint("Add ? where the Result is made, or read .value after checking .ok".into());
        }
        let fields: Vec<&str> = match (self.vars.get(words.text(t)), name.is_empty()) {
            (Some(Binding::Scalar(Ty::Struct(record), ..)), false) => {
                self.records[record.as_str()].fields.iter().map(|f| f.name.as_str()).collect()
            }
            _ => return Advice::default(),
        };
        if words.text(t + 1) != "." {
            return Advice::default();
        }
        let at = words.pos(t + 2);
        let wrong = words.text(t + 2).to_owned();
        let near = state.compare(&wrong, fields.iter().copied());
        let mut advice = self.spelled(state, at, &wrong, near, t);
        advice.hint.get_or_insert(format!("Fields: {}", fields.join(", ")));
        advice
    }

    fn unknown_function(&self, state: &mut Recovery, e: &mut Error, name: &str, t: usize) -> Advice {
        let words = &state.notes.words;
        let declared = |name: &str| state.notes.names.declares(name);
        let local = name.strip_prefix(&self.prefix).unwrap_or(name);
        if words.text(t) == "len" && words.text(t + 1) == "(" && words.is_name(t + 2) && words.text(t + 3) == ")" {
            let shown = format!("{}.len", words.text(t + 2));
            e.message = format!("undefined function 'len'. Write {shown}");
            return Advice::edit(e.pos, words.0[t + 3].end() - e.pos, &shown).only(!declared("len"));
        }
        if let Some(better) = habits::function(local) {
            e.message = format!("undefined function '{name}'. Vela calls this {better}");
            return Advice::edit(e.pos, local.len(), better).only(!declared(local) && !declared(better));
        }
        if local == "printf" {
            return Advice::hint("Use print(\"label \" + text(number))".into());
        }
        let qualified = words.text(t + 1) == ".";
        let at = if qualified { words.pos(t + 2) } else { e.pos };
        let split = |s: &'_ str| s.rfind('.').map_or(0, |i| i + 1);
        let (module, wrong) = name.split_at(split(name));
        let known = self.sigs.keys().chain(self.records.keys()).filter(|s| s.strip_prefix(module).is_some_and(|s| !s.contains('.')));
        let known = known.map(|s| &s[module.len()..]).filter(|s| *s != "main");
        let builtins = BUILTINS.iter().filter(|_| !qualified).copied();
        let near = state.compare(wrong, known.chain(builtins));
        let mut advice = self.spelled(state, at, wrong, near, t);
        if let Some(text) = habits::helper(local).filter(|_| advice.edit.is_none()) {
            advice.hint = Some(text.into());
        }
        advice
    }

    // A single close name becomes an edit, unless an earlier attempt showed
    // that the statement does not check with it.
    fn spelled(&self, state: &Recovery, at: Pos, wrong: &str, near: Close, t: usize) -> Advice {
        let words = &state.notes.words;
        let hint = near.hint();
        let open = !state.notes.no_guesses && !state.notes.refused.contains(&words.pos(t));
        let builtin = |name: &str| is_builtin(name) || BUILTINS.contains(&name);
        match state.notes.names.certain(wrong, &near, builtin).filter(|_| open) {
            Some(insert) => {
                let edit = Edit { pos: at, remove: wrong.len(), insert };
                Advice { hint, edit: Some(edit), guess: Some(words.line(t)), signature: false }
            }
            None => Advice { hint, ..Advice::default() },
        }
    }

    // The last expression of a function that must return a value, as in Rust.
    // The next check decides whether it has the declared type.
    fn returned(&self, e: &Error, s: S) -> bool {
        let Some(shared) = self.recovery.as_ref().filter(|_| matches!(s, S::Eval(_))) else { return false };
        let mut state = shared.borrow_mut();
        let state = &mut *state;
        let words = &state.notes.words;
        let Some(t) = words.exact(e.pos).filter(|_| matches!(e.code, "unused" | "unused_result")) else { return false };
        let t = (0..=t).rev().find(|&i| words.0[i].new_line || i > 0 && words.text(i - 1) == "{").unwrap_or(t);
        let pos = words.pos(t);
        let absent = habits::absent(words.text(t)).is_some() || habits::step(words, t).is_some();
        if absent || state.notes.no_guesses || state.notes.refused.contains(&pos) {
            return false;
        }
        let message = "Vela returns a value with 'return', also at the end of a function".into();
        let Advice { hint, edit, .. } = Advice::edit(pos, 0, "return ");
        let error = Error { pos, code: e.code, message };
        state.found.push(Found { error, hint, edit, guess: Some(words.line(t)), signature: false });
        true
    }

    // A local that holds a Result and is only ever read as the value inside.
    // The ? belongs on the call that made it, once.
    fn unwrap(&self, state: &Recovery, name: &str, t: usize) -> Option<Advice> {
        let words = &state.notes.words;
        if !self.propagates() || state.notes.no_guesses || state.notes.refused.contains(&words.pos(t)) {
            return None;
        }
        let start = words.at(state.function);
        let uses = state.uses(name);
        let uses = &uses[uses.partition_point(|&i| i < start)..uses.partition_point(|&i| i < state.end)];
        let made: Vec<usize> = uses.iter().copied().filter(|&i| words.text(i + 1) == "=").collect();
        let inspected = uses.iter().any(|&i| {
            words.text(i + 1) == "." && matches!(words.text(i + 2), "ok" | "value" | "error") || words.text(i + 1) == "?"
        });
        let [at] = made[..] else { return None };
        let last = words.atom_end(at + 2)?;
        if inspected || at > t || !words.is_name(at + 2) || words.text(last) != ")" || !words.ends_line(last) {
            return None;
        }
        Some(Advice { guess: Some(words.line(t)), ..Advice::edit(words.0[last].end(), 0, "?") })
    }

    // Add ? after the call or name at word t.
    fn question(&self, words: &Words, t: usize) -> Advice {
        if !self.propagates() {
            return Advice::hint("Bind the result and check .ok, or declare the function with -> Result and use ?".into());
        }
        match words.atom_end(t) {
            Some(end) if words.is_name(t) && !matches!(words.text(end + 1), "?" | "=") => Advice::edit(words.0[end].end(), 0, "?"),
            _ => Advice::default(),
        }
    }

    // A bare whole number beside an i64 or f64. The next check decides whether
    // the rest of the expression agrees with it.
    fn number(&self, state: &Recovery, want: &str, got: &str, t: usize) -> Option<Advice> {
        let words = &state.notes.words;
        let digits = |i: usize| !words.text(i).is_empty() && words.text(i).bytes().all(|b| b.is_ascii_digit());
        let operator = |i: usize| matches!(words.text(i), "+" | "-" | "*" | "/" | "%" | "<" | ">" | "<=" | ">=" | "==" | "!=");
        let (at, ty) = if got == "u64" {
            (t, want)
        } else {
            // The literal came first. The error is at the other operand, or at
            // the operator inside it.
            let mut first = if operator(t) { t.checked_sub(1)? } else { t };
            while first > 1 && words.text(first - 1) == "(" && operator(first - 2) {
                first -= 1;
            }
            (first.checked_sub(2).filter(|_| want == "u64" && operator(first - 1))?, got)
        };
        if !digits(at) || state.notes.no_guesses || state.notes.refused.contains(&words.pos(t)) {
            return None;
        }
        let text = words.text(at);
        // A longer number would be rounded, or does not fit.
        let digits = text.trim_start_matches('0').len();
        let advice = match ty {
            _ if digits > 15 => return None,
            "f64" => Advice::edit(words.0[at].end(), 0, ".0"),
            "i64" => Advice::edit(words.pos(at), text.len(), &format!("i64({text})")),
            _ => return None,
        };
        Some(Advice { guess: Some(words.line(t)), ..advice })
    }

    fn mismatch(&self, state: &Recovery, e: &Error, s: S, t: usize) -> Advice {
        let words = &state.notes.words;
        let text = matches!(self.vars.get(words.text(t)), Some(Binding::Scalar(Ty::Str, ..)));
        if e.message == "expected u8[]" && text && words.text(t + 1) != "." {
            let name = words.text(t);
            return Advice::hint(format!("'{name}' is a string. Read its bytes with bytes = scan.asBytes({name})?"));
        }
        let Some((want, got)) = e.message.strip_prefix("expected ").and_then(|m| m.split_once(", found ")) else {
            return Advice::default();
        };
        let payload = if got == "Result" { Some("string") } else { got.strip_prefix("Result<").and_then(|s| s.strip_suffix('>')) };
        if let Some(payload) = payload {
            if payload == want && want == "bool" {
                return Advice::hint("Add ? to use the value inside, or bind the Result and test its .ok field".into());
            }
            if payload == want && words.is_name(t) {
                // An assignment is reported at its target.
                let value = if words.text(t + 1) == "=" { t + 2 } else { t };
                return self.question(words, value);
            }
            if want == "bool" && self.vars.contains_key(words.text(t)) && matches!(words.text(t + 1), "{" | "&&" | "||" | ")") {
                return Advice::edit(words.0[t].end(), 0, ".ok");
            }
            if want == "bool" {
                return Advice::hint("Bind the result to a name and test its .ok field".into());
            }
            return Advice::default();
        }
        if let Some(advice) = self.number(state, want, got, t) {
            return advice;
        }
        // push(mut items, value) with the type of another vector.
        if let S::Eval(call) = s {
            if matches!(call.node(), E::Call("push", _)) && words.text(t - 1) == "," && words.text(t - 2) != ")" && want != "string" {
                match self.vars.get(words.text(t - 2)) {
                    Some(Binding::Vector(..)) if self.records.contains_key(got) => {
                        return Advice::hint("A vector holds numbers, bytes or strings. Keep one vector for each field".into());
                    }
                    Some(Binding::Vector(..)) if got == "string" => {
                        return Advice::hint("Create the vector with stringVector() to hold strings".into());
                    }
                    Some(Binding::Vector(..)) if got == "f64" => {
                        return Advice::hint("Store floatBits(x) and read it back with fromBits(n)".into());
                    }
                    _ => {}
                }
            }
        }
        let numeric = |ty: &str| matches!(ty, "u64" | "i64" | "f64");
        if numeric(want) && numeric(got) {
            return Advice::hint(format!("Vela never converts numbers by itself. Use {want}(...) or {got}(...) on one side"));
        }
        if want == "void" {
            return Advice::hint(format!("Declare the function with -> {got}, or return without a value"));
        }
        if words.text(t + 1) == "=" && self.vars.contains_key(words.text(t)) {
            return Advice::hint(format!("'{}' keeps the type of its first value. Use another name", words.text(t)));
        }
        let joined = t > 0 && words.text(t - 1) == "+";
        let line = (0..t).rev().take_while(|&i| !words.0[i + 1].new_line);
        let sum = joined || line.into_iter().any(|i| words.text(i) == "+");
        if want == "string" && sum && matches!(got, "u64" | "i64" | "f64") {
            // Text beside it shows that a join was meant, and not a sum.
            let (from, _) = words.line(t);
            let literal = (0..t).rev().take_while(|&i| words.pos(i) >= from).any(|i| words.text(i).starts_with('"'));
            // "n: " + a + 1 may mean the text of a sum.
            let alone = |end: usize| {
                let next = words.text(end + 2);
                let string = matches!(self.vars.get(next), Some(Binding::Scalar(Ty::Str, ..)));
                !matches!(words.text(end + 1), "+" | "-" | "*" | "/" | "%") || next.starts_with('"') || next == "text" || string
            };
            if let Some(end) = words.atom_end(t).filter(|&end| joined && literal && alone(end)) {
                let number = words.text(t).starts_with(|c: char| c.is_ascii_digit());
                if words.is_name(t) || number {
                    let from = words.pos(t);
                    let inside: String = words.0[t..=end].iter().map(|w| w.text.as_str()).collect::<Vec<_>>().join("");
                    // Spaces inside an index or call would change its text.
                    if inside.len() == words.0[end].end() - from {
                        return Advice::edit(from, inside.len(), &format!("text({inside})"));
                    }
                }
            }
            return Advice::hint("Format a number with text(n) before joining it".into());
        }
        Advice::default()
    }
}

#[derive(Default)]
struct Advice {
    hint: Option<String>,
    edit: Option<Edit>,
    guess: Option<(Pos, Pos)>,
    signature: bool,
}

impl Advice {
    fn edit(pos: Pos, remove: usize, insert: &str) -> Self {
        Self { edit: Some(Edit { pos, remove, insert: insert.into() }), ..Self::default() }
    }

    fn hint(text: String) -> Self {
        Self { hint: Some(text), ..Self::default() }
    }

    fn only(self, certain: bool) -> Self {
        Self { edit: self.edit.filter(|_| certain), ..self }
    }
}
