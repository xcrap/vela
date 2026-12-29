// After the ordinary compiler has rejected a program, find the remaining
// independent errors. The parser and checker stay the only judges of what is
// valid. Recovery gives them the same source with one bad statement blanked
// or one exact edit applied, and never turns a rejected program into a success.
pub mod file;
pub mod habits;
pub mod spelling;
pub mod words;

use crate::ast::{Error, Pos};
use crate::lower::recover::{Found, Notes};
use crate::project::{bundled, Project};
use file::File;
use habits::{Habit, Reader};
use spelling::{regions, Names, Region};
use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};
use std::rc::Rc;
use words::{continues, Item, Statement, Words};

// Parsing one file again is cheap, at least until the parser has read this
// many bytes. Loading and checking the whole program again is not, once it
// imports a large package.
const PARSES: usize = 60;
const PARSED: usize = 24 << 20;
const LOADS: usize = 40;

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Edit {
    pub pos: Pos,
    pub remove: usize,
    pub insert: String,
}

pub struct Diagnostic {
    // An index into Outcome::files and offsets into the original text.
    pub file: usize,
    pub error: Error,
    pub hint: Option<String>,
    pub fix: Option<Edit>,
}

#[derive(Default)]
pub struct Outcome {
    pub diagnostics: Vec<Diagnostic>,
    pub files: Vec<File>,
}

#[derive(Clone, Copy)]
pub struct Options {
    pub executable: bool,
    pub trusted: bool,
}

// None if the first error has no place in an editable source file, such as a
// missing entry. The caller then reports that error alone.
pub fn run(entry: &str, options: Options) -> Option<Outcome> {
    let mut refused = HashSet::new();
    for attempt in 0.. {
        let mut session = Session::new(entry, options, refused.clone(), attempt == 3);
        session.search();
        let wrong = session.wrong_guesses();
        if wrong.is_empty() || attempt == 3 {
            return session.finish();
        }
        refused.extend(wrong);
    }
    None
}

// A misspelling corrected by its closest name. If the same statement still
// fails, the guess was not clearly right and keeps only its hint.
struct Guess {
    file: usize,
    pos: Pos,
    from: Pos,
    to: Pos,
}

struct Session<'a> {
    entry: &'a str,
    options: Options,
    files: Vec<File>,
    diagnostics: Vec<Diagnostic>,
    // Errors that need judgment, from the most recent complete check.
    open: Vec<Diagnostic>,
    // Declarations and modules hidden by an earlier error.
    lost: HashSet<String>,
    // From the original text of every file.
    names: Rc<Names>,
    guesses: Vec<Guess>,
    refused: HashSet<(usize, Pos)>,
    no_guesses: bool,
    loads: usize,
}

impl<'a> Session<'a> {
    fn new(entry: &'a str, options: Options, refused: HashSet<(usize, Pos)>, no_guesses: bool) -> Self {
        Self {
            entry,
            options,
            files: Vec::new(),
            diagnostics: Vec::new(),
            open: Vec::new(),
            lost: HashSet::new(),
            names: Rc::default(),
            guesses: Vec::new(),
            refused,
            no_guesses,
            loads: 0,
        }
    }

    fn wrong_guesses(&self) -> Vec<(usize, Pos)> {
        let place = |d: &Diagnostic| (d.file, d.error.pos);
        let open: BTreeSet<_> = self.open.iter().map(place).collect();
        let failed = self
            .guesses
            .iter()
            .filter(|g| open.range((g.file, g.from)..(g.file, g.to)).next().is_some())
            .map(|g| (g.file, g.pos));
        // An edit that leaves an error at the same place did not correct it.
        // A missing import is the exception, since it hides a second mistake.
        let last: HashMap<_, _> = self.diagnostics.iter().enumerate().map(|(i, d)| (place(d), i)).collect();
        let kept = self.diagnostics.iter().enumerate().filter(|(i, d)| {
            d.fix.is_some() && d.error.code != "unknown_module" && (last[&place(d)] > *i || open.contains(&place(d)))
        });
        failed.chain(kept.map(|(_, d)| place(d))).collect()
    }

    fn finish(mut self) -> Option<Outcome> {
        self.diagnostics.append(&mut self.open);
        if self.diagnostics.is_empty() {
            return None;
        }
        if self.diagnostics.iter().all(|d| d.fix.is_some()) {
            self.confirm();
        }
        self.diagnostics.sort_by_key(|d| (d.file, d.error.pos));
        self.diagnostics.dedup_by(|b, a| {
            let same = a.file == b.file && a.error.pos == b.error.pos && a.error.code == b.error.code;
            same && a.fix.is_some() == b.fix.is_some()
        });
        Some(Outcome { diagnostics: self.diagnostics, files: self.files })
    }

    // Every reported error has an exact edit. The ordinary checker has the
    // last word on the corrected program, also when the search hit a limit.
    fn confirm(&mut self) {
        let mut project = Project::new();
        project.overlay = self.files.iter().map(|f| (f.path.clone(), f.fixed.clone())).collect();
        let Options { executable, trusted } = self.options;
        let result = project
            .load(self.entry)
            .and_then(|_| crate::lower::lower(&project.funcs, &project.records, &project.names, executable, trusted, false));
        let Err(error) = result else { return };
        self.adopt(&project);
        let (file, pos) = self.place(&project, error.pos).unwrap_or((0, 0));
        // Offsets in the corrected text, which has the same length as the
        // working text.
        let error = Error { pos: self.files[file].origin(pos), ..error };
        self.diagnostics.push(Diagnostic { file, error, hint: None, fix: None });
    }

    // Alternate between loading a parsable program and checking its bodies
    // until a check finds nothing that an exact edit can correct.
    fn search(&mut self) {
        while let Some(project) = self.load() {
            let notes = self.notes(&project);
            match crate::lower::recover::survey(
                &project.funcs,
                &project.records,
                &project.names,
                self.options.executable,
                self.options.trusted,
                notes,
            ) {
                Err(e) => {
                    if !self.declaration(&project, e) {
                        return;
                    }
                }
                Ok(found) => {
                    self.open.clear();
                    if !self.bodies(&project, found) {
                        return;
                    }
                }
            }
        }
    }

    fn load(&mut self) -> Option<Project> {
        while self.loads < LOADS {
            self.loads += 1;
            let mut project = Project::new();
            project.overlay = self.files.iter().map(|f| (f.path.clone(), f.work.clone())).collect();
            let result = project.load(self.entry);
            self.adopt(&project);
            let Err(e) = result else { return Some(project) };
            let (id, pos) = self.place(&project, e.pos)?;
            let parsed = crate::parse::unit(&self.files[id].work.as_str().into(), 0).is_ok();
            let progress = if parsed { self.reference(&project, id, Error { pos, ..e }) } else { self.settle(id) };
            if !progress {
                return None;
            }
        }
        None
    }

    fn adopt(&mut self, project: &Project) {
        for (path, shown, source) in project.sources() {
            if !self.files.iter().any(|f| f.path == path) {
                Rc::make_mut(&mut self.names).read(source);
                self.files.push(File::new(path, shown.into(), source.into()));
            }
        }
    }

    fn place(&self, project: &Project, pos: Pos) -> Option<(usize, Pos)> {
        let (path, local) = project.place(pos)?;
        Some((self.files.iter().position(|f| f.path == path)?, local))
    }

    // Returns the edit to apply, if it is exact.
    fn record(&mut self, id: usize, error: Error, hint: Option<String>, edit: Option<Edit>) -> Option<Edit> {
        let file = &self.files[id];
        let edit = edit.and_then(|e| file.accept(e));
        let fix = edit.as_ref().and_then(|e| file.original_edit(e));
        let error = Error { pos: file.origin(error.pos), ..error };
        let hint = hint.filter(|_| fix.is_none());
        let edit = edit.filter(|_| fix.is_some());
        self.diagnostics.push(Diagnostic { file: id, error, hint, fix });
        edit
    }

    // Apply an exact edit, or only report the error. Returns true if the
    // source changed.
    fn correct(&mut self, id: usize, code: &'static str, habit: Habit) -> bool {
        let error = Error { pos: habit.pos, code, message: habit.message };
        let refused = self.refused.contains(&(id, self.files[id].origin(habit.pos)));
        let edit = self.record(id, error, None, habit.edit.filter(|_| !refused));
        self.edit(id, edit)
    }

    fn edit(&mut self, id: usize, edit: Option<Edit>) -> bool {
        let exact = edit.is_some();
        self.files[id].apply(edit.into_iter().collect());
        exact
    }

    // Make one file parse, one edit or blanked statement at a time.
    fn settle(&mut self, id: usize) -> bool {
        self.comments(id);
        let mut left = PARSES.max(PARSED / (self.files[id].work.len() + 1));
        while left > 0 {
            left -= 1;
            let source: Rc<str> = self.files[id].work.as_str().into();
            let progress = match Words::read(&source, 0) {
                Err(_) => self.lexical(id, &source),
                Ok(words) => match crate::parse::unit(&source, 0) {
                    Ok(_) => return true,
                    Err(e) => self.syntax(id, &source, &words, e),
                },
            };
            if !progress {
                return false;
            }
        }
        false
    }

    // The text of /* a comment; it's not code */ comes before everything else.
    fn comments(&mut self, id: usize) {
        let source = self.files[id].work.clone();
        let mut edits = Vec::new();
        for (_, from, to) in regions(&source).filter(|(kind, ..)| *kind == Region::Block) {
            let text = &source[from..to];
            // Only code before a comment on the same line can stay as it is.
            let whole = !text.contains('\n') && source[to..self.files[id].line(to).1].trim().is_empty();
            let insert = format!("//{}", text[2..text.len() - 2].trim_end());
            let edit = whole.then(|| Edit { pos: from, remove: text.len(), insert });
            let error = Error { pos: from, code: "syntax_error", message: habits::COMMENT.into() };
            match self.record(id, error, None, edit) {
                Some(edit) => edits.push(edit),
                None => {
                    self.files[id].erase(from, to, "");
                }
            }
        }
        self.files[id].apply(edits);
    }

    // No word crosses a line, so read each line alone and only once.
    fn lexical(&mut self, id: usize, source: &str) -> bool {
        let mut edits = Vec::new();
        let mut changed = false;
        let mut start = 0;
        for whole in source.split_inclusive('\n') {
            let mut line = Line { start, from: 0, text: whole.trim_end_matches(['\r', '\n']).to_owned() };
            while let Err(e) = crate::parse::tokens(&line.text) {
                self.character(id, source, &mut line, e, &mut edits);
                changed = true;
            }
            start += whole.len();
        }
        self.files[id].apply(edits);
        changed
    }

    // One bad character. Its place in the line becomes blank in any case.
    fn character(&mut self, id: usize, source: &str, line: &mut Line, e: Error, edits: &mut Vec<Edit>) {
        let (at, pos) = (e.pos, line.start + e.pos);
        let (from, end) = (line.start + line.from, line.start + line.text.len());
        let head = line.text[line.from..at].to_owned();
        let rest = line.text[at..].to_owned();
        let quiet = self.files[id].quiet(from, end.max(from + 1));
        if e.code == "unexpected_semicolon" {
            let marks = rest.bytes().take_while(|&b| b == b';').count();
            line.blank(at, at + marks);
            let after = rest[marks..].trim_start();
            let ends = after.is_empty() || after.starts_with("//") || after.starts_with('}');
            if separates(&head, &source[..from], after) {
                let indent: String = line.text.chars().take_while(|c| c.is_whitespace()).collect();
                let remove = if ends { marks } else { rest.len() - after.len() };
                let insert = if ends { String::new() } else { format!("\n{indent}") };
                let edit = Edit { pos, remove, insert };
                let error = Error { pos, ..e };
                if let Some(edit) = self.record(id, error, None, Some(edit)) {
                    line.from = at + remove;
                    edits.push(edit);
                    return;
                }
            } else if !quiet {
                let counts = head.trim_start().starts_with("for");
                let message = if counts { "Vela counts with a range: for i in 0..n { }".into() } else { e.message };
                self.record(id, Error { pos, code: e.code, message }, None, None);
            }
            self.files[id].hush(from, end);
            self.files[id].blank(pos, pos + marks, "");
            return;
        }
        if rest.starts_with('#') && head.trim().is_empty() {
            let words = rest.trim_start_matches('#');
            let edit = Edit { pos, remove: 1, insert: "//".into() };
            let error = Error { pos, code: e.code, message: "Vela comments start with '//'".into() };
            line.blank(at, line.text.len());
            match self.record(id, error, None, Some(edit).filter(|_| prose(words))) {
                Some(edit) => edits.push(edit),
                None => {
                    self.files[id].blank(pos, end, "");
                }
            }
            return;
        }
        // A string left open usually disturbs the quotes on the next lines too.
        let open = matches!(e.code, "unterminated_string" | "unterminated_byte");
        let before = line.start.checked_sub(1).map(|p| self.files[id].line(p));
        let follows = open && before.is_some_and(|(a, b)| self.files[id].quiet(a, b));
        if !follows && !quiet {
            self.record(id, Error { pos, ..e }, None, None);
        }
        let (mut a, mut b, mut instead) = (at, at + rest.chars().next().map_or(1, char::len_utf8), "");
        if open {
            // Without its closing quote the rest of the line has no meaning.
            // Drop the whole line unless it also opens or closes a block.
            b = line.text.len();
            let braces = |c| head.matches(c).count();
            let closers = rest.bytes().rev().take_while(|b| matches!(b, b'}' | b' ' | b'\t')).filter(|&b| b == b'}').count();
            let words = Words::read(&head, 0).unwrap_or_default();
            let header = (0..words.0.len()).rfind(|&i| matches!(words.text(i), "if" | "while" | "for"));
            if closers > 0 && braces('{') > braces('}') {
                let keep = closers.min(braces('{') - braces('}'));
                b = at + rest.rmatch_indices('}').nth(keep - 1).map_or(rest.len(), |(i, _)| i);
            } else if let Some(i) = header.filter(|_| rest.trim_end().ends_with('{')) {
                a = line.from + words.pos(i);
                b = at + rest.trim_end().len() - 1;
                instead = "if true";
            } else if !head.contains(['{', '}']) {
                a = line.from;
            }
            self.files[id].lose(&words.0);
        }
        line.blank(a, b);
        self.files[id].blank(line.start + a, line.start + b, instead);
        self.files[id].hush(from, end);
    }

    fn syntax(&mut self, id: usize, source: &str, words: &Words, e: Error) -> bool {
        let (t, e_pos) = (words.at(e.pos), e.pos);
        let wants_brace = e.message.starts_with("Expected '{'");
        let reader = Reader { words, source, lost: self.files[id].lost.clone(), names: self.names.clone() };
        let items = words.items(source);
        // A missing brace only shows once the next declaration begins.
        if let Some(k) = items.iter().position(|i| i.missing > 0) {
            let next = items.get(k + 1).map_or(words.0.len() - 1, |i| i.start);
            if t >= next && t <= next + 2 {
                return self.unclosed(id, words, &items[k], next, e);
            }
        }
        let Some(item) = items.iter().find(|i| (i.start..i.end).contains(&t) || i.end == t && i.missing > 0) else {
            return self.outside(id, &reader, &items, t, e);
        };
        // An external declaration left open is read into the one after it.
        let item = match items.iter().rfind(|i| i.end == t && i.open.is_none()) {
            Some(before) if t == item.start => before,
            _ => item,
        };
        // A constant cut short continues with the next declaration.
        if let Some(cut) = items.iter().rfind(|i| i.end == item.start && t <= item.name + 1) {
            if words.text(cut.start) == "const" && continues(words.text(cut.end - 1)) {
                self.record(id, e, None, None);
                return self.blank_item(id, words, cut);
            }
        }
        if words.text(item.start) == "enum" {
            self.record(id, e, None, None);
            return self.blank_item(id, words, item);
        }
        if words.text(t) == "{" && item.missing > 0 {
            // One brace too many. Without it the function closes again.
            self.record(id, e, None, None);
            return self.files[id].blank(e_pos, e_pos + 1, "");
        }
        if let Some(s) = words.statement(item, t) {
            let end = s.header.map_or(s.end, |(_, brace)| brace);
            let quiet = self.files[id].quiet(words.pos(s.start), words.pos(end));
            // A message about damaged text would not describe the file.
            let habit = reader.statement(&s, t);
            let habit = habit.map(|h| Habit { edit: h.edit.and_then(|e| self.files[id].accept(e)), ..h });
            match habit {
                Some(habit) if habit.edit.is_some() || !quiet => {
                    if self.correct(id, e.code, habit) {
                        return true;
                    }
                }
                None if !quiet => {
                    self.record(id, e, None, None);
                }
                _ => {}
            }
            // Without its opening brace the block would close the function.
            let next = items.iter().map(|i| i.start).find(|&i| i >= item.end).unwrap_or(words.0.len() - 1);
            if wants_brace && s.header.is_none() && item.end < next && self.open_block(id, words, item, t) {
                return true;
            }
            if words.text(item.start) == "struct" {
                let name = self.qualified(id, words.text(item.name));
                self.lost.insert(format!("{name}("));
            }
            let s = words.closure(item, t).and_then(|open| words.statement(item, open)).unwrap_or(s);
            return self.blank_statement(id, words, item, &s) || self.blank_item(id, words, item);
        }
        // A body without its opening brace ends at the first inner block.
        let next = items.iter().map(|i| i.start).find(|&i| i >= item.end).unwrap_or(words.0.len() - 1);
        if wants_brace && words.text(t) != "{" && item.end < next && self.files[id].open(&words.0[t]) {
            self.record(id, e, None, None);
            return true;
        }
        if let Some(habit) = reader.signature(item, t) {
            if self.correct(id, e.code, habit) {
                return true;
            }
        } else if !self.files[id].quiet(words.pos(item.start), words.pos(item.name)) {
            self.record(id, e, None, None);
        }
        self.blank_item(id, words, item)
    }

    // Put a header with a brace in the space of one that lacks it.
    fn open_block(&mut self, id: usize, words: &Words, item: &Item, t: usize) -> bool {
        let head = (item.start..t)
            .rev()
            .take_while(|&i| !matches!(words.text(i), "{" | "}"))
            .find(|&i| matches!(words.text(i), "if" | "while" | "for" | "else"));
        let Some(head) = head else { return false };
        let instead = if words.text(head) == "else" { "else{" } else { "if true {" };
        let (from, to) = (words.pos(head), words.pos(t));
        let file = &mut self.files[id];
        if to - from < instead.len() || file.work[from..from + instead.len()].contains('\n') {
            return false;
        }
        file.lose(&words.0[head..t]);
        file.blank(from, to, instead)
    }

    fn unclosed(&mut self, id: usize, words: &Words, item: &Item, next: usize, e: Error) -> bool {
        let name = words.text(item.name);
        let error = if words.text(next).is_empty() {
            e
        } else {
            let message = format!("Expected '}}' to close '{name}' before '{}'", words.text(next));
            Error { pos: words.pos(next), code: e.code, message }
        };
        let hint = Some(format!("Check that every '{{' in '{name}' has a matching '}}'"));
        self.record(id, error, hint, None);
        let name = &words.0[item.name];
        self.files[id].hush(name.pos, name.end());
        // The new end moves later statements out of the blocks they were in.
        self.files[id].lose(&words.0[item.start..item.end]);
        self.files[id].close(&words.0[next - 1], item.missing) || self.blank_item(id, words, item)
    }

    // Text between declarations. Report it once, up to the next one.
    fn outside(&mut self, id: usize, reader: &Reader, items: &[Item], t: usize, e: Error) -> bool {
        let words = reader.words;
        if let Some(habit) = reader.top_level(t) {
            if self.correct(id, e.code, habit) {
                return true;
            }
        } else {
            self.record(id, e, None, None);
        }
        // The rest of an unreadable import would only look like a module that
        // does not exist.
        let first = (0..=t).rev().find(|&i| words.0[i].new_line).unwrap_or(0);
        if words.text(first) == "import" {
            let last = (t + 1..words.0.len()).find(|&i| words.0[i].new_line).unwrap_or(words.0.len() - 1);
            self.lost.extend((first + 1..last).map(|i| format!("{}.", words.text(i))));
            return self.files[id].blank(words.pos(first), words.0[last.max(first + 1) - 1].end(), "");
        }
        let import = |i: &usize| words.0[*i].new_line && words.text(*i) == "import";
        let following = items.iter().find(|i| i.start > t);
        let next = match following {
            // A bad word before a declaration without a body, as in extern.
            Some(i) if i.open.is_none() && !words.0[i.start].new_line => i.end,
            Some(i) => i.start,
            None => words.0.len() - 1,
        };
        let next = (t + 1..next).find(import).unwrap_or(next);
        let before = items.iter().rfind(|i| i.end <= t);
        let from = first.max(before.map_or(0, |i| i.end)).min(t);
        if let Some(item) = before {
            // One closing brace too many ends a body early.
            let name = &words.0[item.name];
            self.files[id].hush(name.pos, name.end());
            self.files[id].lose(&words.0[item.start..item.end]);
        }
        self.files[id].lose(&words.0[from..next]);
        for i in from..next.min(t + 3) {
            self.lose_item(id, words.text(i));
            self.lost.insert(format!("{}.", words.text(i)));
        }
        self.files[id].blank(words.pos(from), words.pos(next), "")
    }

    fn blank_statement(&mut self, id: usize, words: &Words, item: &Item, s: &Statement) -> bool {
        let file = &mut self.files[id];
        let name = &words.0[item.name];
        file.hush(name.pos, name.end());
        if let Some((head, brace)) = s.header {
            let (from, to) = (words.pos(head), words.pos(brace));
            file.lose(&words.0[head..brace]);
            // Keep the block. Only its header is unreadable.
            if to - from >= 7 {
                return file.blank(from, to, "if true");
            }
        }
        if s.end <= s.start {
            return false;
        }
        file.lose(&words.0[s.start..s.end]);
        file.blank(words.pos(s.start), words.0[s.end - 1].end(), "")
    }

    fn qualified(&self, id: usize, name: &str) -> String {
        let module = self.files[id].path.file_stem().and_then(|s| s.to_str()).unwrap_or("");
        if id == 0 { name.to_owned() } else { format!("{module}.{name}") }
    }

    fn lose_item(&mut self, id: usize, name: &str) {
        self.lost.insert(self.qualified(id, name));
    }

    fn blank_item(&mut self, id: usize, words: &Words, item: &Item) -> bool {
        self.lose_item(id, words.text(item.name));
        // A repeated keyword starts its own item.
        let doubled = item.start > 0 && matches!(words.text(item.start - 1), "fn" | "struct" | "extern" | "enum" | "const");
        let start = item.start - usize::from(doubled);
        self.files[id].blank(words.pos(start), words.0[item.end - 1].end(), "")
    }

    // Errors about imports and qualified names, found while linking modules.
    fn reference(&mut self, project: &Project, id: usize, e: Error) -> bool {
        let pos = e.pos;
        let source = self.files[id].work.clone();
        let Ok(words) = Words::read(&source, 0) else { return false };
        let t = words.at(pos);
        let items = words.items(&source);
        let (start, end) = self.files[id].line(pos);
        let Some(item) = items.iter().find(|i| (i.start..i.end).contains(&t)) else {
            // An import line. A repeated one is only redundant.
            if t == 0 || words.text(t - 1) != "import" {
                return false;
            }
            if e.code == "duplicate_import" {
                let from = words.pos(t - 1);
                // Take the whole line unless something else is on it.
                let to = words.0[t].end();
                let alone = source[start..from].trim().is_empty() && source[to..end].trim().is_empty();
                let to = if alone { (end + 1).min(source.len()) } else { to };
                let edit = Some(Edit { pos: from, remove: to - from, insert: String::new() });
                return self.correct(id, e.code, Habit { pos, message: e.message, edit });
            }
            let mut hint = None;
            if e.code == "missing_module" {
                let near = self.importable(project, id, pos, words.text(t));
                if let Some(insert) = self.names.certain(words.text(t), &near, bundled) {
                    let edit = Some(Edit { pos, remove: words.text(t).len(), insert });
                    return self.correct(id, e.code, Habit { pos, message: e.message, edit });
                }
                self.lost.extend(near.names().iter().map(|name| format!("{name}.")));
                hint = near.hint();
            }
            self.lost.insert(format!("{}.", words.text(t)));
            self.record(id, e, hint, None);
            return self.files[id].blank(start, end, "");
        };
        if !matches!(e.code, "unknown_module" | "duplicate" | "duplicate_import") {
            if let Some(progress) = self.named_value(id, &words, item, t, &e) {
                return progress;
            }
        }
        if e.code != "unknown_module" {
            self.record(id, e, None, None);
            return self.files[id].blank(words.pos(item.start), words.0[item.end - 1].end(), "");
        }
        let name = words::quoted(&e.message).and_then(|s| s.strip_prefix("import ")).unwrap_or("").to_owned();
        let statement = words.statement(item, t);
        if self.lost.contains(&format!("{name}.")) {
        } else if self.is_local(&words, item, &name) {
            if self.correct(id, e.code, method_call(&words, &self.names, t, &name)) {
                return true;
            }
        } else if matches!((&*name, words.text(t + 2)), ("console", "log") | ("fmt", "Println")) && !project.can_import(&name) {
            let edit = Some(Edit { pos, remove: words.0[t + 2].end() - pos, insert: "print".into() });
            return self.correct(id, e.code, Habit { pos, message: "Vela writes a line with print(value)".into(), edit });
        } else {
            let edit = import_line(&words, &source, &name);
            let mut hint = None;
            if project.can_import(&name) {
                match self.loads_with(id, &edit) {
                    Ok(()) => return self.correct(id, e.code, Habit { pos, message: e.message, edit: Some(edit) }),
                    Err("import_cycle") => {
                        hint = Some("That import would be circular. Extract shared declarations into a separate module".into());
                    }
                    Err(_) => {}
                }
            }
            self.lost.insert(format!("{name}."));
            self.record(id, e, hint, None);
        }
        match statement {
            Some(s) => self.blank_statement(id, &words, item, &s) || self.blank_item(id, &words, item),
            None => self.blank_item(id, &words, item),
        }
    }

    // Constants and enum cases are resolved before the checker runs, one error
    // at a time. A bad declaration hides its name. In a function only the
    // statement goes, so that its callers can still be checked.
    fn named_value(&mut self, id: usize, words: &Words, item: &Item, t: usize, e: &Error) -> Option<bool> {
        let error = Error { pos: e.pos, code: e.code, message: e.message.clone() };
        if matches!(words.text(item.start), "const" | "enum") {
            // A value made from a lost constant is only a consequence.
            let hidden = (item.name + 1..item.end).any(|i| {
                let name = words.text(i);
                self.lost.contains(&self.qualified(id, name)) || self.lost.contains(&format!("{name}.{}", words.text(i + 2)))
            });
            if !hidden {
                self.record(id, error, None, None);
            }
            return Some(self.blank_item(id, words, item));
        }
        let statement = words.statement(item, t)?;
        let (hint, edit) = if e.code == "unknown_case" { words::case(words, &self.names, t, &e.message) } else { (None, None) };
        let refused = self.refused.contains(&(id, self.files[id].origin(e.pos)));
        let edit = self.record(id, error, hint, edit.filter(|_| !refused));
        if self.edit(id, edit) {
            return Some(true);
        }
        Some(self.blank_statement(id, words, item, &statement) || self.blank_item(id, words, item))
    }

    // Ask the loader itself whether it takes an import. A linked file, for
    // example, can lie outside the project. Its name must not appear then.
    fn loads_with(&mut self, id: usize, edit: &Edit) -> Result<(), &'static str> {
        if self.loads >= LOADS {
            return Err("limit");
        }
        self.loads += 1;
        let mut project = Project::new();
        project.overlay = self.files.iter().map(|f| (f.path.clone(), f.work.clone())).collect();
        let text = project.overlay.get_mut(&self.files[id].path).expect("the file was loaded");
        text.replace_range(edit.pos..edit.pos + edit.remove, &edit.insert);
        let Err(e) = project.load(self.entry) else { return Ok(()) };
        let here = self.place(&project, e.pos).is_some_and(|(file, pos)| {
            file == id && (edit.pos..edit.pos + edit.insert.len()).contains(&pos)
        });
        if here || matches!(e.code, "import_cycle" | "import_depth" | "module_alias") { Err(e.code) } else { Ok(()) }
    }

    // The modules a misspelled import may mean.
    fn importable(&mut self, project: &Project, id: usize, pos: Pos, name: &str) -> words::Close {
        let mut names = project.importable();
        loop {
            let near = words::closest(name, names.iter().cloned());
            let refused = near.names().iter().find(|to| {
                let edit = Edit { pos, remove: name.len(), insert: (*to).clone() };
                self.loads_with(id, &edit).is_err()
            });
            let Some(refused) = refused.cloned() else { return near };
            names.retain(|n| *n != refused);
        }
    }

    // A parameter, a loop variable or a name that the function assigns.
    fn is_local(&self, words: &Words, item: &Item, name: &str) -> bool {
        self.files.iter().any(|f| f.lost.contains(name))
            || (item.name + 1..item.end).any(|i| {
                words.text(i) == name
                    && (matches!(words.text(i + 1), "=" | ":" | "in")
                        || matches!(words.text(i - 1), "(" | "," | "mut") && words.text(i + 1) == ":")
            })
    }

    // An error in a declaration. The checker needs every signature before it
    // can look at any body, so correct or remove this one and start again.
    fn declaration(&mut self, project: &Project, e: Error) -> bool {
        if e.code == "entry" && e.pos == 0 {
            self.options.executable = false;
            if !self.lost.contains("main") {
                self.record(0, e, None, None);
            }
            return true;
        }
        let Some((id, pos)) = self.place(project, e.pos) else { return false };
        let source = self.files[id].work.clone();
        let Ok(words) = Words::read(&source, 0) else { return false };
        let t = words.at(pos);
        let items = words.items(&source);
        let Some(item) = items.iter().find(|i| (i.start..i.end).contains(&t)) else { return false };
        let name = words::quoted(&e.message).unwrap_or("").to_owned();
        if e.code == "unknown_type" && self.lost.contains(&name) || self.files[id].quiet(pos, pos + 1) {
            return self.blank_item(id, &words, item);
        }
        let mut hint = None;
        let mut edit = None;
        let repeated = e.code == "duplicate" && !e.message.starts_with("duplicate parameter");
        let mut message = e.message;
        let mut code = e.code;
        // mut on a parameter whose type does not exist. The type comes first.
        let ty = words.text(t + 2);
        let mut name = name;
        if code == "parameter" && words.text(t + 1) == ":" && words.is_name(t + 2) && words.text(t + 3) != "." {
            let known = matches!(ty, "fn" | "scoped")
                || habits::TYPES.contains(&ty)
                || project.records.iter().map(|r| &r.name).chain(project.names.enums.keys()).any(|name| name.rsplit('.').next() == Some(ty));
            if !known {
                (code, name, message) = ("unknown_type", ty.to_owned(), format!("unknown type '{ty}'"));
            }
        }
        if e.code == "field_type" && words.text(t + 1) == ":" {
            let (from, spelled) = (words.pos(t + 2), words.text(t + 2));
            if let Some((ty, exact)) = habits::type_name(spelled) {
                message = format!("Vela has no type '{spelled}' for a field. Use {ty}");
                edit = Some(Edit { pos: from, remove: spelled.len(), insert: ty.into() }).filter(|_| exact && !self.names.declares(spelled));
            }
        } else if code == "unknown_type" {
            let spelled = name.rsplit('.').next().unwrap_or("");
            let close = item.open.filter(|_| words.text(item.start) != "struct").unwrap_or(item.end);
            let at = (t..close).find(|&i| words.text(i) == spelled && i != item.name && i != t);
            let swap = |to: &str| at.map(|i| Edit { pos: words.pos(i), remove: spelled.len(), insert: to.into() });
            if let Some((ty, exact)) = habits::type_name(spelled) {
                message = format!("Vela has no type '{spelled}'. Use {ty}");
                edit = swap(ty).filter(|_| exact && !self.names.declares(spelled));
            } else {
                // Only names from the same module can stand here.
                let module = name.strip_suffix(spelled).unwrap_or("").to_owned();
                let here = |s: &String| s.strip_prefix(&module).filter(|s| !s.contains('.')).map(String::from);
                let known: Vec<_> = project.records.iter().map(|r| &r.name).chain(project.names.enums.keys()).filter_map(here).collect();
                let near = words::closest(spelled, known.into_iter().chain(habits::TYPES.iter().map(|s| s.to_string())));
                hint = near.hint();
                edit = self.names.certain(spelled, &near, |s| habits::TYPES.contains(&s)).and_then(|to| swap(&to));
            }
        } else if code == "parameter" && t > 0 && words.text(t - 1) == "mut" {
            let from = words.pos(t - 1);
            edit = Some(Edit { pos: from, remove: pos - from, insert: String::new() });
        }
        let edit = self.record(id, Error { pos, code, message }, hint, edit);
        if self.edit(id, edit) {
            return true;
        }
        if repeated {
            return self.files[id].blank(words.pos(item.start), words.0[item.end - 1].end(), "");
        }
        self.blank_item(id, &words, item)
    }

    fn notes(&self, project: &Project) -> Notes {
        let mut notes = Notes { lost: self.lost.clone(), names: self.names.clone(), ..Notes::default() };
        for (path, base, len) in project.spans() {
            let Some(id) = self.files.iter().position(|f| f.path == path) else { continue };
            let file = &self.files[id];
            if let Ok(mut words) = Words::read(&file.work, 0) {
                // Any blanked text in a function may have held its return.
                let hidden = words.items(&file.work).into_iter().filter(|i| file.quiet(words.pos(i.start), words.0[i.end - 1].end()));
                notes.quiet.extend(hidden.map(|item| base + words.pos(item.name)));
                words.0.iter_mut().for_each(|w| w.pos += base);
                notes.words.0.append(&mut words.0);
            }
            for name in &file.lost {
                notes.locals.entry(name.clone()).or_default().push(base..base + len + 1);
            }
            if self.refused.iter().any(|(at, _)| *at == id) {
                notes.refused.extend((0..=len).filter(|&i| self.refused.contains(&(id, file.origin(i)))).map(|i| base + i));
            }
        }
        notes.no_guesses = self.no_guesses;
        notes
    }

    // Returns true if an exact edit was applied, so the program needs
    // another check.
    fn bodies(&mut self, project: &Project, found: Vec<Found>) -> bool {
        // The edits by file and place. None of them overlap.
        let mut edits: BTreeMap<(usize, Pos), Edit> = BTreeMap::new();
        // Correct signatures first. The next check finds what remains at
        // their call sites.
        let signature = found.iter().any(|f| f.signature);
        for item in found.into_iter().filter(|f| f.signature || !signature) {
            let Some((id, pos)) = self.place(project, item.error.pos) else { continue };
            let base = item.error.pos - pos;
            let file = &self.files[id];
            let edit = item.edit.and_then(|e| {
                // A read-only parameter can be in another part of the file.
                file.accept(Edit { pos: e.pos.checked_sub(base)?, ..e }).filter(|e| file.original_edit(e).is_some())
            });
            let error = Error { pos, ..item.error };
            let Some(edit) = edit else {
                let error = Error { pos: file.origin(pos), ..error };
                self.open.push(Diagnostic { file: id, error, hint: item.hint, fix: None });
                continue;
            };
            // One missing mut on a parameter explains every write through it.
            let before = edits.range((id, 0)..=(id, edit.pos)).next_back();
            let after = edits.range((id, edit.pos)..(id, edit.pos + edit.remove)).next();
            let same = edits.get(&(id, edit.pos)).is_some_and(|e| *e == edit);
            if same || after.is_some_and(|(_, e)| e.pos + e.remove > edit.pos) || before.is_some_and(|(_, e)| e.pos + e.remove > edit.pos) {
                continue;
            }
            if let Some((from, to)) = item.guess {
                let (from, to) = (file.origin(from - base), file.origin(to - base));
                self.guesses.push(Guess { file: id, pos: file.origin(pos), from, to });
            }
            self.record(id, error, item.hint, Some(edit.clone()));
            edits.insert((id, edit.pos), edit);
        }
        let progress = !edits.is_empty();
        for id in 0..self.files.len() {
            let mine = edits.range((id, 0)..(id + 1, 0)).map(|(_, e)| e.clone()).collect();
            self.files[id].apply(mine);
        }
        progress
    }
}

// One line of a file while its characters are read. Blanks replace each bad
// one, so every later place stays the same.
struct Line {
    start: Pos,
    // Where the statement after the last semicolon starts.
    from: usize,
    text: String,
}

impl Line {
    fn blank(&mut self, from: usize, to: usize) {
        self.text.replace_range(from..to, &" ".repeat(to - from));
    }
}

// Whether a semicolon only ends a statement. Between the parts of a loop, in
// a condition or after an operator, a new line would say something else.
fn separates(head: &str, earlier: &str, after: &str) -> bool {
    let nested = head.matches(['(', '[']).count() > head.matches([')', ']']).count();
    let first = head.trim_start().trim_start_matches(['}', ' ']);
    let word = |s: &str| s.bytes().take_while(|b| b.is_ascii_alphanumeric() || *b == b'_').count();
    let header = matches!(&first[..word(first)], "if" | "while" | "for" | "else" | "match") && !head.contains('{');
    let before = if head.trim().is_empty() { earlier } else { head }.trim_end();
    let name = before.len() - before.bytes().rev().take_while(|b| b.is_ascii_alphanumeric() || *b == b'_').count();
    let last = if name < before.len() { &before[name..] } else { &before[before.len().saturating_sub(usize::from(before.is_ascii()))..] };
    let sign = before.bytes().next_back().is_some_and(|b| b"=+-*/%&|^<>!~,.:([".contains(&b));
    !(nested || header || sign || continues(last) || last == "match" || after.starts_with('{'))
}

// The text after # reads as a comment, and not as a directive or attribute.
fn prose(text: &str) -> bool {
    let word = text.split_whitespace().next().unwrap_or("");
    let directive = ["if", "ifdef", "ifndef", "else", "elif", "endif", "define", "undef", "include", "pragma", "error"];
    (text.is_empty() || text.starts_with([' ', '\t'])) && !directive.contains(&word)
}

// data.push(5) on a local. Vela has free functions and no methods.
fn method_call(words: &Words, names: &Names, t: usize, name: &str) -> Habit {
    let pos = words.pos(t);
    let member = words.text(t + 2);
    let empty = words.text(t + 4) == ")";
    let open = &words.0[(t + 3).min(words.0.len() - 1)];
    let Some((before, after)) = habits::method(member, empty) else {
        let message = match habits::helper(member) {
            Some(text) => text.into(),
            None => format!("Vela has no methods. Call a function with '{name}' as an argument instead of {name}.{member}()"),
        };
        return Habit { pos, message, edit: None };
    };
    let end = if empty { words.0[t + 4].end() } else { open.end() };
    let insert = format!("{before}{name}{after}");
    let shown = if empty { insert.clone() } else { format!("{insert}...)") };
    let edit = Some(Edit { pos, remove: end - pos, insert }).filter(|_| !names.declares(before.trim_end_matches("mut ").trim_end_matches('(')));
    Habit { pos, message: format!("Vela has no methods. Write {shown}"), edit }
}

// After the last import, or before the first declaration.
fn import_line(words: &Words, source: &str, name: &str) -> Edit {
    let last = (0..words.0.len()).take_while(|&i| i % 2 == 1 || words.text(i) == "import").last();
    let pos = match last.filter(|_| words.text(0) == "import") {
        Some(i) => {
            let end = words.0[i].end();
            source[end..].find('\n').map_or(source.len(), |n| end + n + 1)
        }
        None => 0,
    };
    let gap = if pos == 0 && !source.starts_with("import") { "\n" } else { "" };
    Edit { pos, remove: 0, insert: format!("import {name}\n{gap}") }
}
