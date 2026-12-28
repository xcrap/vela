// Diagnostics for the terminal, editors and agents. The error that stopped the
// ordinary check keeps the top-level JSON fields that single-error clients read.
use crate::ast::Error;
use crate::inspect::text::{clean, literal, PATH, SIGNATURE};
use crate::position::diagnostic;
use crate::project::Project;
use crate::quote;
use crate::recover::{self, Diagnostic, Edit, Options, Outcome};
use std::collections::HashSet;

const LIMIT: usize = 20;
// Characters of a long source line that are shown, and how many of them may
// come before the marked one.
const WIDTH: usize = 160;
const BEFORE: usize = 100;

struct Row<'a> {
    file: &'a str,
    source: &'a str,
    line: usize,
    column: usize,
    code: &'a str,
    message: &'a str,
    hint: Option<&'a str>,
    fix: Option<&'a Edit>,
}

// General advice for a code. A diagnostic can carry something more specific.
fn general(code: &str) -> Option<&'static str> {
    Some(match code {
        "unused_result" => "Propagate with ? or bind the result and inspect .ok, .error and .value.",
        "propagation" => "Use ? inside main or declare the enclosing function with -> Result.",
        "buffer_copy" => "Borrow the collection or transfer ownership with move in its declaring block.",
        "use_after_move" => "Use the new owner's name, or move the transfer after the last read.",
        "borrow_mode" => "Match the mut markers at the call site and in the function signature.",
        "borrow_conflict" => "Keep one exclusive borrow, or pass shared read-only borrows.",
        "buffer_escape" => "Keep the buffer in the caller and pass it to the function with mut.",
        "type_mismatch" => "Compare the inferred expression type with the declared parameter or result type.",
        "missing_return" => "Check both arms of each conditional and the path after a loop with zero iterations.",
        "unknown_function" => "Check spelling and imports. Use module.function(...) for imported functions.",
        "unknown_name" => "Check the declaration, spelling and enclosing block.",
        "missing_case" => "Add an arm for each named case. An else arm also compiles, but it hides cases added later.",
        "match_type" => "Match an enum value. Convert an outside number with the enum's name after comparing it with .len.",
        "constant_value" => "Use literals, constants declared above and operators, or compute the value inside a function.",
        "enum_value" => "Write the enum and a case, such as Loan.None. Use u64(value) for its number.",
        "import_cycle" => "Extract shared declarations into a separate module imported by both sides.",
        _ => return None,
    })
}

impl<'a> Row<'a> {
    fn new(file: &'a str, source: &'a str, error: &'a Error, hint: Option<&'a str>, fix: Option<&'a Edit>) -> Self {
        let (line, column) = diagnostic(source, error.pos);
        // An exact edit says more than general advice about its code.
        let hint = hint.or_else(|| general(error.code).filter(|_| fix.is_none()));
        Self { file, source, line, column, code: error.code, message: &error.message, hint, fix }
    }

    fn fields(&self) -> String {
        let mut text = format!(
            "\"file\":{},\"line\":{},\"column\":{},\"code\":{},\"message\":{}",
            quote(self.file), self.line, self.column, quote(self.code), quote(self.message),
        );
        if let Some(hint) = self.hint {
            text += &format!(",\"hint\":{}", quote(hint));
        }
        if let Some(fix) = self.fix {
            text += ",\"fix\":{";
            let (line, column) = diagnostic(self.source, fix.pos);
            if (line, column) != (self.line, self.column) {
                text += &format!("\"line\":{line},\"column\":{column},");
            }
            let removed = self.source[fix.pos..fix.pos + fix.remove].chars().count();
            text += &format!("\"remove\":{removed},\"insert\":{}}}", quote(&fix.insert));
        }
        text
    }

    fn print(&self) {
        let (file, message) = (clean(self.file, PATH), clean(self.message, SIGNATURE));
        eprintln!("{file}:{}:{} [{}] {message}", self.line, self.column, self.code);
        if let Some(s) = self.source.lines().nth(self.line - 1) {
            let (text, cells) = excerpt(s, self.column - 1);
            eprintln!("  {text}\n  {}^", " ".repeat(cells));
        }
        if let Some(fix) = self.fix {
            let (line, column) = diagnostic(self.source, fix.pos);
            let place = if (line, column) == (self.line, self.column) { String::new() } else { format!(" at {line}:{column}") };
            let old = &self.source[fix.pos..fix.pos + fix.remove];
            eprintln!("  fix: {}{place}", match (old.is_empty(), fix.insert.is_empty()) {
                (true, _) => format!("insert {}", literal(&fix.insert)),
                (_, true) => format!("remove {}", literal(old)),
                _ => format!("replace {} with {}", literal(old), literal(&fix.insert)),
            });
        }
        if let Some(hint) = self.hint {
            eprintln!("  hint: {}", clean(hint, SIGNATURE));
        }
    }
}

// The part of a line around one character, and the terminal cells before it.
fn excerpt(line: &str, column: usize) -> (String, usize) {
    let count = line.chars().count();
    let start = if count <= WIDTH { 0 } else { column.saturating_sub(BEFORE).min(count - WIDTH) };
    let part = |from: usize, to: usize| clean(&line.chars().skip(from).take(to - from).collect::<String>(), usize::MAX);
    let end = count.min(start + WIDTH);
    let mark = |cut: bool| if cut { "..." } else { "" };
    let before = format!("{}{}", mark(start > 0), part(start, column.clamp(start, end)));
    let mut joined = false;
    let cells = before.chars().map(|c| if std::mem::replace(&mut joined, c == '\u{200d}') { 0 } else { cells(c) }).sum();
    (format!("{before}{}{}", part(column.clamp(start, end), end), mark(end < count)), cells)
}

// Terminals draw combining marks over the character before them, and East
// Asian text and emoji two cells wide.
fn cells(c: char) -> usize {
    match c as u32 {
        0x300..=0x36f | 0x1ab0..=0x1aff | 0x1dc0..=0x1dff | 0x200c..=0x200d | 0x20d0..=0x20ff | 0xfe00..=0xfe0f
        | 0xfe20..=0xfe2f | 0x1f3fb..=0x1f3ff => 0,
        0x1100..=0x115f | 0x2e80..=0x303e | 0x3041..=0x33ff | 0x3400..=0x4dbf | 0x4e00..=0xa4cf | 0xac00..=0xd7a3
        | 0xf900..=0xfaff | 0xfe30..=0xfe6f | 0xff00..=0xff60 | 0xffe0..=0xffe6 | 0x1f300..=0x1f64f | 0x1f680..=0x1f6ff
        | 0x1f900..=0x1f9ff | 0x20000..=0x3fffd => 2,
        _ => 1,
    }
}

// Twenty semicolons must not hide the one error that needs thought. Leave
// out repeats of the same correction first, then whatever comes last, but
// always keep the main error.
fn select(all: &[Diagnostic], main: usize) -> Vec<usize> {
    if all.len() <= LIMIT {
        return (0..all.len()).collect();
    }
    let mut seen = HashSet::new();
    let repeats: Vec<bool> = all
        .iter()
        .enumerate()
        .map(|(i, d)| d.fix.as_ref().is_some_and(|f| !seen.insert((d.error.code, f.insert.as_str())) && i != main))
        .collect();
    let mut room = LIMIT.saturating_sub(repeats.iter().filter(|r| !**r).count());
    let mut kept = Vec::new();
    for (i, repeat) in repeats.into_iter().enumerate() {
        if repeat {
            if room == 0 {
                continue;
            }
            room -= 1;
        }
        kept.push(i);
    }
    kept.truncate(LIMIT);
    if !kept.contains(&main) {
        // Everything kept comes before it.
        kept[LIMIT - 1] = main;
    }
    kept
}

// The reported form of the error that stopped the ordinary check. Advice can
// change its code, or move it within its line.
fn main_error(outcome: &Outcome, file: usize, first: &Error) -> Option<usize> {
    let source = outcome.files[file].original.as_bytes();
    let start = source[..first.pos].iter().rposition(|&b| b == b'\n').map_or(0, |i| i + 1);
    let end = source[first.pos..].iter().position(|&b| b == b'\n').map_or(source.len(), |i| first.pos + i);
    let rows = outcome.diagnostics.iter().enumerate();
    rows.filter(|(_, d)| d.file == file && (start..=end).contains(&d.error.pos))
        .min_by_key(|(_, d)| {
            let distance = d.error.pos.abs_diff(first.pos);
            (distance != 0, d.error.code != first.code, distance)
        })
        .map(|(i, _)| i)
}

pub fn show(outcome: &Outcome, entry: &str, main: usize, json: bool) {
    let kept = select(&outcome.diagnostics, main);
    let rows: Vec<_> = kept
        .iter()
        .map(|&i| &outcome.diagnostics[i])
        .map(|d| {
            let file = &outcome.files[d.file];
            Row::new(&file.shown, &file.original, &d.error, d.hint.as_deref(), d.fix.as_ref())
        })
        .collect();
    let main = kept.iter().position(|&i| i == main).unwrap_or(0);
    print(&rows, main, outcome.diagnostics.len() - rows.len(), json);
    let fixes = outcome.diagnostics.iter().filter(|d| d.fix.is_some()).count();
    if !json && (outcome.diagnostics.len() > 1 || fixes > 0) {
        let (n, s) = (outcome.diagnostics.len(), if outcome.diagnostics.len() == 1 { "" } else { "s" });
        match fixes {
            0 => eprintln!("{n} errors"),
            _ => eprintln!("{n} error{s}, {fixes} with an exact fix. Preview: vela fix {}", clean(entry, PATH)),
        }
    }
}

fn print(rows: &[Row], main: usize, omitted: usize, json: bool) {
    if json {
        let all: Vec<_> = rows.iter().map(|r| format!("{{{}}}", r.fields())).collect();
        let more = if omitted == 0 { String::new() } else { format!(",\"omitted\":{omitted}") };
        println!("{{\"ok\":false,{},\"diagnostics\":[{}]{more}}}", rows[main].fields(), all.join(","));
    } else {
        rows.iter().for_each(Row::print);
        if omitted != 0 {
            eprintln!("{omitted} more not shown");
        }
    }
}

// The ordinary compiler stopped at this error. Report it with every other
// independent one, or alone when its source cannot be edited.
pub fn failure(project: &Project, entry: &str, error: Error, options: Options, json: bool) {
    let place = project.place(error.pos);
    if let (Some(mut outcome), Some((path, pos))) = (recover::run(entry, options), place) {
        if let Some(file) = outcome.files.iter().position(|f| f.path == path) {
            let first = Error { pos, ..error };
            let main = main_error(&outcome, file, &first).unwrap_or_else(|| {
                // Recovery explained the program in another way. Clients that
                // read one error still get the same one.
                let at = outcome.diagnostics.partition_point(|d| (d.file, d.error.pos) < (file, pos));
                outcome.diagnostics.insert(at, Diagnostic { file, error: first, hint: None, fix: None });
                at
            });
            return show(&outcome, entry, main, json);
        }
    }
    alone(project, error, json);
}

pub fn alone(project: &Project, mut error: Error, json: bool) {
    let (path, source, pos) = project.location(error.pos);
    error.pos = pos;
    print(&[Row::new(path, source, &error, None, None)], 0, 0, json);
}
