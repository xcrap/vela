// Syntax that models and people carry over from other languages. A match
// only happens after the ordinary parser has rejected the source, so names
// such as let and var stay available to programs that already use them.
//
// An edit is allowed only if the corrected program cannot check and still mean
// something else. Where a habit has two readings, the message explains it.
use super::spelling::Names;
use super::words::{closest, Item, Statement, Words};
use super::Edit;
use crate::ast::{Pos, Ty};
use crate::parse::numeric_literal;
use std::collections::HashSet;
use std::rc::Rc;

pub struct Habit {
    pub pos: Pos,
    pub message: String,
    pub edit: Option<Edit>,
}

pub const COMMENT: &str = "Vela comments start with '//' on every line";
const POWER: &str = "Vela has no '**' for powers. Multiply, or write a loop";

fn say(pos: Pos, message: impl Into<String>, edit: Option<Edit>) -> Option<Habit> {
    Some(Habit { pos, message: message.into(), edit })
}

fn swap(from: Pos, to: Pos, insert: impl Into<String>) -> Option<Edit> {
    Some(Edit { pos: from, remove: to - from, insert: insert.into() })
}

fn level(op: &str) -> usize {
    match op {
        "||" => 1,
        "&&" => 2,
        "==" | "!=" => 3,
        "<" | ">" | "<=" | ">=" => 4,
        "|" => 5,
        "^" => 6,
        "&" => 7,
        "<<" | ">>" => 8,
        "+" | "-" => 9,
        "*" | "/" | "%" => 10,
        _ => 0,
    }
}

pub struct Reader<'a> {
    pub words: &'a Words,
    pub source: &'a str,
    // Declared in text that recovery has blanked.
    pub lost: HashSet<String>,
    pub names: Rc<Names>,
}

impl Reader<'_> {
    fn word(&self, i: usize) -> &str {
        self.words.text(i)
    }

    fn slice(&self, from: usize, to: usize) -> &str {
        if to <= from {
            return "";
        }
        &self.source[self.words.pos(from)..self.words.0[to - 1].end()]
    }

    // Lower than the given level at the outer depth of a range of words.
    fn binds_looser(&self, from: usize, to: usize, than: usize) -> bool {
        let mut depth = 0usize;
        (from..to).any(|i| {
            match self.word(i) {
                "(" | "[" => depth += 1,
                ")" | "]" => depth = depth.saturating_sub(1),
                op => return depth == 0 && i > from && (1..=than).contains(&level(op)),
            }
            false
        })
    }

    // Dropping an annotation is exact only if the text of the value shows that
    // it has this type by itself. Vela never converts between types.
    fn inferred(&self, ty: &str, from: usize, to: usize) -> bool {
        let first = self.word(from);
        let value = if self.binds_looser(from, to, 4) || first == "!" || to == from + 1 && matches!(first, "true" | "false") {
            "bool"
        } else if first.starts_with('"') && (to == from + 1 || self.word(from + 1) == "+") {
            "string"
        } else if let Some((kind, _)) = numeric_literal(first) {
            if kind == Ty::F64 { "f64" } else { "u64" }
        } else if matches!(first, "u64" | "i64" | "f64") && self.word(from + 1) == "(" {
            first
        } else {
            return false;
        };
        match ty {
            "usize" => value == "u64",
            "String" | "&str" | "str" => value == "string",
            _ => ty == value,
        }
    }

    pub fn statement(&self, s: &Statement, t: usize) -> Option<Habit> {
        self.keyword(s, t)
            .or_else(|| self.arm(t))
            .or_else(|| self.declaration(s, t))
            .or_else(|| self.compound_assignment(s, t))
            .or_else(|| step(self.words, s.start))
            .or_else(|| self.print_macro(t))
            .or_else(|| self.header(s, t))
            .or_else(|| self.reference(t))
            .or_else(|| self.operator_word(t))
            .or_else(|| self.literal(s, t))
    }

    // retrun x, whlie a { } and } esle { }
    fn keyword(&self, s: &Statement, t: usize) -> Option<Habit> {
        let w = self.words;
        let (at, known): (_, &[&str]) = if t > s.start && self.word(t - 1) == "}" {
            (t, &["else"])
        } else if t == s.start + 1 && !matches!(self.word(t), "(" | "." | "=" | "[") {
            (s.start, &["return", "while", "for", "else"])
        } else {
            return None;
        };
        let word = self.word(at).to_owned();
        if !w.is_name(at) || word == "elif" {
            return None;
        }
        self.misspelled(at, known)
    }

    fn misspelled(&self, at: usize, known: &[&str]) -> Option<Habit> {
        let (w, word) = (self.words, self.word(at));
        let near = closest(word, known.iter().map(|k| k.to_string()));
        let [best] = near.names() else { return None };
        let edit = self.names.certain(word, &near, |_| false).and_then(|to| swap(w.pos(at), w.0[at].end(), to));
        say(w.pos(at), format!("Expected {best}, found '{word}'"), edit)
    }

    // Without its enum a case could belong to another one. This file shows
    // every enum only if it imports nothing.
    fn only_case(&self, owner: &str, case: &str) -> bool {
        let w = self.words;
        let mut owners = (0..w.0.len()).filter(|&i| self.word(i) == "enum" && w.is_name(i + 1)).filter(|&i| {
            (i + 3..w.0.len()).take_while(|&k| self.word(k) != "}").any(|k| self.word(k) == case)
        });
        self.word(0) != "import" && owners.next().is_some_and(|i| self.word(i + 1) == owner) && owners.next().is_none()
    }

    // Low => { }, Low => return 1, Tone.Low { } and a comma after an arm.
    fn arm(&self, t: usize) -> Option<Habit> {
        let w = self.words;
        let pos = w.pos(t);
        if t == 0 {
            return None;
        }
        if self.word(t) == "=" && self.word(t + 1) == ">" && w.adjacent(t) {
            let case = self.word(t - 1);
            if self.word(t + 2) == "{" {
                return say(pos, format!("Vela opens a match arm without '=>': {case} {{ }}"), swap(pos, w.pos(t + 2), ""));
            }
            let last = (t + 2..w.0.len()).find(|&i| w.ends_line(i))?;
            let end = w.0[last].end();
            let last = if self.word(last) == "," { last - 1 } else { last };
            // A value needs a return or a variable, which only the author knows.
            let runs = self.word(t + 2) == "return" || w.is_name(t + 2) && matches!(self.word(t + 3), "(" | "=");
            let runs = runs && (t + 2..=last).all(|i| self.word(i) != "=" || self.word(i + 1) != ">");
            let edit = swap(pos, end, format!("{{ {} }}", self.slice(t + 2, last + 1))).filter(|_| runs);
            return say(pos, format!("Vela puts the body of a match arm in braces: {case} {{ }}"), edit);
        }
        if self.word(t) == "." && w.is_name(t - 1) && w.is_name(t + 1) {
            // module.Tone.Low has one more name in front of the case.
            let case = if self.word(t + 2) == "." { t + 3 } else { t + 1 };
            if matches!(self.word(case + 1), "{" | ",") && w.0[t - 1].new_line {
                let from = w.pos(t - 1);
                let edit = swap(from, w.pos(case), "").filter(|_| case == t + 1 && self.only_case(self.word(t - 1), self.word(case)));
                return say(from, format!("name the case alone, without the enum: {}", self.word(case)), edit);
            }
        }
        if self.word(t) == "," && self.word(t - 1) == "}" && w.ends_line(t) {
            return say(pos, "Vela separates match arms with a new line", swap(pos, pos + 1, ""));
        }
        None
    }

    // An earlier local of the same name in a block around this one. A new
    // variable elsewhere would be the same variable in Vela.
    fn shadows(&self, start: usize, name: &str) -> bool {
        if self.lost.contains(name) {
            return true;
        }
        let mut depth = 0isize;
        for i in (0..start).rev() {
            match self.word(i) {
                "}" => depth += 1,
                "{" => depth -= 1,
                "fn" if self.words.is_name(i + 1) => return false,
                word if word == name && depth < 0 && matches!(self.word(i + 1), "=" | ":" | "in") => return true,
                _ => {}
            }
        }
        false
    }

    fn preview(&self, name: usize, value: usize, end: usize) -> String {
        let text = self.slice(value, end);
        let name = self.word(name);
        if text.is_empty() || text.len() > 32 || text.contains('\n') {
            format!("{name} = ...")
        } else {
            format!("{name} = {text}")
        }
    }

    // let x = 5, let mut x: u64 = 5, var x = 5, const x = 5, int x = 5,
    // mut x = 5, x: u64 = 5 and x := 5.
    fn declaration(&self, s: &Statement, t: usize) -> Option<Habit> {
        let w = self.words;
        let mut name = s.start;
        let mut typed = None;
        match self.word(name) {
            "let" | "var" | "const" | "val" | "auto" => name += 1,
            ty @ ("int" | "u64" | "i64" | "f64" | "bool" | "string" | "String" | "usize" | "double")
                if w.is_name(name + 1) =>
            {
                typed = Some(ty.to_owned());
                name += 1;
            }
            _ => {}
        }
        if self.word(name) == "mut" {
            name += 1;
        }
        if !w.is_name(name) || w.0[name].new_line && name > s.start || t > s.end {
            return None;
        }
        let mut equals = name + 1;
        if self.word(equals) == ":" {
            while equals < s.end && self.word(equals) != "=" {
                equals += 1;
            }
            if equals > name + 2 {
                typed = Some(self.slice(name + 2, equals).to_owned());
            }
        }
        let pos = w.pos(s.start);
        if self.word(equals) != "=" {
            if matches!(self.word(s.start), "let" | "var") && t == s.start + 1 {
                return say(pos, "Vela declares a local with its first value, for example x = 0", None);
            }
            return None;
        }
        // The error must come from this prefix and not from the value.
        if name == s.start && equals == name + 1 || t > equals {
            return None;
        }
        let shown = self.preview(name, equals + 1, s.end);
        let exact = typed.as_deref().is_none_or(|ty| self.inferred(ty, equals + 1, s.end));
        let plain = if equals == name + 1 {
            swap(pos, w.pos(name), "")
        } else {
            let gap = if w.pos(equals) > w.0[equals - 1].end() { "" } else { " " };
            let from = if name == s.start { w.0[name].end() } else { pos };
            let kept = if name == s.start { "" } else { self.word(name) };
            let to = if gap.is_empty() { w.0[equals - 1].end() } else { w.pos(equals) };
            swap(from, to, format!("{kept}{gap}"))
        };
        match (typed, exact) {
            (Some(ty), false) => say(
                pos,
                format!("Vela infers local types. Write {shown} with a value whose type is what you want instead of {ty}"),
                None,
            ),
            _ if self.shadows(s.start, self.word(name)) => {
                let name = self.word(name);
                say(pos, format!("Vela would assign to the outer '{name}' here. Give this local its own name and drop the keyword"), None)
            }
            _ if self.word(s.start) == "const" => {
                // As a local it could change, which a constant must not.
                let assigned = (0..w.0.len()).filter(|&i| self.word(i) == self.word(name) && matches!(self.word(i + 1), "=" | "+" | "-"));
                let edit = plain.filter(|_| assigned.count() == 1);
                say(pos, format!("declare const outside functions, or write {shown} for a local"), edit)
            }
            _ => say(pos, format!("Vela declares and assigns a local the same way: {shown}"), plain),
        }
    }

    // x += 1 for every binary operator, on a name, field or element.
    fn compound_assignment(&self, s: &Statement, t: usize) -> Option<Habit> {
        let w = self.words;
        let op = t.checked_sub(1).filter(|&op| op > s.start)?;
        if self.word(t) != "=" || level(self.word(op)) < 5 || !w.adjacent(op) {
            return None;
        }
        let target = self.slice(s.start, op);
        if w.atom_end(s.start)? + 1 != op || target.contains('\n') {
            return None;
        }
        let sign = self.word(op);
        let value = self.slice(t + 1, s.end);
        // Joining text gives the same result in any grouping.
        let joins = sign == "+" && self.word(t + 1).starts_with('"') && !self.binds_looser(t + 1, s.end, level(sign) - 1);
        let wrap = !joins && self.binds_looser(t + 1, s.end, level(sign));
        let shown = if wrap { format!("({value})") } else { value.to_owned() };
        let message = format!("Vela has no '{sign}='. Write {target} = {target} {sign} {shown}");
        // Repeating a call in an index would run it twice.
        if target.contains('(') || value.is_empty() || value.contains('\n') {
            return say(w.pos(op), format!("Vela has no '{sign}='. Assign the whole expression"), None);
        }
        let edit = if wrap {
            swap(w.pos(op), w.0[s.end - 1].end(), format!("= {target} {sign} {shown}"))
        } else {
            swap(w.pos(op), w.0[t].end(), format!("= {target} {sign}"))
        };
        say(w.pos(op), message, edit)
    }

    // println!("{}", x), format! and other macros.
    fn print_macro(&self, t: usize) -> Option<Habit> {
        let w = self.words;
        let name = t.checked_sub(1)?;
        if self.word(t) != "!" || !w.is_name(name) || !matches!(self.word(t + 1), "(" | "[") {
            return None;
        }
        let pos = w.pos(name);
        let close = w.close(t + 1)?;
        match self.word(name) {
            // Rust's print! does not end the line, so it has no exact match.
            macro_name @ ("println" | "print" | "eprintln") => {
                let (call, edit) = self.print_call(name, t + 1, close);
                say(pos, format!("Vela has no macros. Write {call}"), edit.filter(|_| macro_name == "println"))
            }
            "panic" => say(
                pos,
                "Vela has no macros. Write fail(\"message\") to stop the program",
                swap(pos, w.0[t].end(), "fail").filter(|_| {
                    close == t + 3 && self.word(t + 2).starts_with('"') && !self.word(t + 2).contains(['{', '}'])
                }),
            ),
            "format" => say(pos, "Vela has no macros. Join strings with + and format numbers with text(n)", None),
            "vec" => say(pos, "Vela has no macros. Use vector() and push(mut items, value)", None),
            other => say(pos, format!("Vela has no macros such as {other}!"), None),
        }
    }

    // The equivalent print call, with an edit only when no type is needed
    // to choose between joining a string and formatting a number.
    fn print_call(&self, name: usize, open: usize, close: usize) -> (String, Option<Edit>) {
        let w = self.words;
        let (from, to) = (w.pos(name), w.0[close].end());
        let first = self.word(open + 1);
        if close == open + 1 {
            return ("print(\"\")".into(), swap(from, to, "print(\"\")"));
        }
        if !first.starts_with('"') {
            return ("print(value)".into(), None);
        }
        let mut args = Vec::new();
        let (mut start, mut depth) = (open + 3, 0usize);
        for i in open + 3..=close {
            match self.word(i) {
                "(" | "[" => depth += 1,
                ")" | "]" if i < close => depth = depth.saturating_sub(1),
                "," | ")" if depth == 0 && i > start => {
                    args.push(self.slice(start, i).to_owned());
                    start = i + 1;
                }
                _ => {}
            }
        }
        let text = &first[1..first.len() - 1];
        if !text.contains(['{', '}']) && args.is_empty() {
            return (format!("print({first})"), swap(from, w.pos(open), "print"));
        }
        if text == "{}" && args.len() == 1 {
            let call = format!("print({})", args[0]);
            return (call.clone(), swap(from, to, call));
        }
        // Rust writes one brace as two.
        let mut parts = Vec::new();
        let mut plain = String::new();
        let mut rest = text;
        let mut next = 0..;
        let mut formats = false;
        while let Some(at) = rest.find(['{', '}']) {
            let (before, after) = rest.split_at(at);
            plain += before;
            rest = &after[1..];
            if rest.starts_with(&after[..1]) {
                plain += &after[..1];
                rest = &rest[1..];
            } else if after.starts_with('{') {
                formats = true;
                let (inside, tail) = rest.split_once('}').unwrap_or((rest, ""));
                if !plain.is_empty() {
                    parts.push(format!("\"{}\"", std::mem::take(&mut plain)));
                }
                let named = inside.split(':').next().unwrap_or("");
                let number = if named.is_empty() { next.next() } else { named.parse().ok() };
                let value = number.map_or(named, |n: usize| args.get(n).map_or("value", String::as_str));
                parts.push(if value.starts_with('"') { value.into() } else { format!("text({value})") });
                rest = tail;
            }
        }
        plain += rest;
        if !plain.is_empty() || parts.is_empty() {
            parts.push(format!("\"{plain}\""));
        }
        let note = if formats { ". Use text() for numbers only" } else { "" };
        (format!("print({}){note}", parts.join(" + ")), None)
    }

    // Conditions, ranges and loop spellings before a block.
    fn header(&self, s: &Statement, t: usize) -> Option<Habit> {
        let w = self.words;
        let pos = w.pos(t);
        if self.word(t) == "elif" {
            return say(pos, "Vela spells this 'else if'", swap(pos, w.0[t].end(), "else if"));
        }
        if self.word(t) == "{" && t == s.start + 1 && self.word(s.start) == "loop" {
            let pos = w.pos(s.start);
            return say(pos, "Vela spells an endless loop 'while true'", swap(pos, w.0[s.start].end(), "while true"));
        }
        if self.word(t) == "{" && t > s.start && w.is_name(t - 1) && self.word(t + 2) == ":" {
            let name = self.word(t - 1);
            return say(pos, format!("Construct a struct by position: {name}(first, second), in field order"), None);
        }
        // A closed range such as 0..=n.
        if self.word(t) == "=" && t > s.start && self.word(t - 1) == ".." && w.adjacent(t - 1) {
            let brace = s.header.map_or(s.end, |(_, brace)| brace);
            // Adding one must not wrap. Even a small first literal could
            // be part of an expression such as 0 - 1.
            let counts = s.header.is_some_and(|(head, _)| self.word(head) == "for");
            let mut from = t + 1;
            let mut to = brace;
            while from + 2 < to && self.word(from) == "(" && self.word(to - 1) == ")" {
                from += 1;
                to -= 1;
            }
            if !counts || to != from + 1 || !matches!(numeric_literal(self.word(from)), Some((Ty::U64, n)) if n < u64::MAX) {
                return say(pos, "A range excludes its end. Adding one to the maximum u64 wraps to zero. Handle the last value separately", None);
            }
            let sum = format!("{} + 1", self.slice(t + 1, brace));
            let edit = swap(pos, w.0[brace - 1].end(), &*sum);
            return say(pos, format!("A range excludes its end. Write ..{sum}"), edit);
        }
        if self.word(s.start) == "for" && self.word(s.start + 1) == "(" && t <= s.start + 3 {
            return say(pos, "Vela loops without brackets: for item in items { } or for i in 0..n { }", None);
        }
        if t > s.start && self.word(t - 1) == "let" && matches!(self.word(t.wrapping_sub(2)), "if" | "while") {
            return say(w.pos(t - 1), "Vela binds a Result first. Write r = call() and then test r.ok", None);
        }
        let (head, brace) = s.header?;
        let operand = |i: usize| level(self.word(i)) == 0 && !matches!(self.word(i), "=" | "!" | "{" | "(");
        if self.word(t) == "=" && matches!(self.word(head), "if" | "while") && operand(t - 1) && (operand(t + 1) || self.word(t + 1) == "(") {
            // An assignment to a literal makes no sense as a condition, while
            // one to a call is common in C.
            let first = |c: char| c.is_ascii_digit() || matches!(c, '"' | '\'');
            let literal = self.word(t + 1).starts_with(first) || matches!(self.word(t + 1), "true" | "false");
            let edit = swap(pos, w.0[t].end(), "==").filter(|_| literal && matches!(self.word(t + 2), "{" | "&&" | "||" | "and" | "or"));
            return say(pos, "Compare with '=='", edit);
        }
        if self.word(head) == "for" && self.word(head + 2) == "in" && self.word(head + 3) == "range" {
            let (open, close) = (head + 4, w.close(head + 4)?);
            let inside = self.slice(open + 1, close);
            let mut depth = 0;
            let commas: Vec<_> = (open + 1..close)
                .filter(|&i| {
                    depth += matches!(self.word(i), "(" | "[") as i32 - matches!(self.word(i), ")" | "]") as i32;
                    depth == 0 && self.word(i) == ","
                })
                .collect();
            let range = match commas.as_slice() {
                [] => format!("0..{inside}"),
                [i] => format!("{}..{}", self.slice(open + 1, *i), self.slice(i + 1, close)),
                _ => return say(w.pos(head + 3), "Vela ranges have no step. Use while for this loop", None),
            };
            let edit = swap(w.pos(head + 3), w.0[close].end(), &*range)
                .filter(|_| close + 1 == brace && !inside.is_empty() && !self.names.declares("range"));
            return say(w.pos(head + 3), format!("Write the range as {range}"), edit);
        }
        None
    }

    // Whether word t starts an argument of a call.
    fn argument(&self, t: usize) -> bool {
        let mut depth = 0usize;
        let open = (0..t).rev().find(|&i| {
            match self.word(i) {
                ")" | "]" | "}" => depth += 1,
                "(" | "[" | "{" if depth == 0 => return true,
                "(" | "[" | "{" => depth -= 1,
                _ => {}
            }
            false
        });
        let call = open.filter(|&i| i > 0 && self.word(i) == "(" && self.words.is_name(i - 1));
        matches!(self.word(t - 1), "(" | ",")
            && call.is_some_and(|i| !matches!(self.word(i - 1), "if" | "while" | "for" | "in" | "return" | "match" | "and" | "or" | "not"))
    }

    // &x, &mut x and *x in an expression.
    fn reference(&self, t: usize) -> Option<Habit> {
        let w = self.words;
        let mark = self.word(t);
        if !matches!(mark, "&" | "*") || !w.adjacent(t) || t == 0 {
            return None;
        }
        let pos = w.pos(t);
        if mark == "*" {
            // x ** 2 stops at the second sign. *p can be a copy, the first
            // element or, in Python, a list of arguments.
            let power = self.word(t - 1) == "*" && w.adjacent(t - 1);
            let message = if power { POWER } else { "Vela has no pointers to dereference. Use the name directly" };
            return say(pos, message, None);
        }
        // Outside a call the name would be a copy or a new owner.
        let edit = swap(pos, pos + 1, "").filter(|_| self.argument(t));
        if self.word(t + 1) == "mut" {
            return say(pos, "Vela lends a buffer for writing with 'mut name', without '&'", edit);
        }
        say(pos, "Vela lends buffers by name, without '&'", edit)
    }

    // and, or, not
    fn operator_word(&self, t: usize) -> Option<Habit> {
        let w = self.words;
        let pos = w.pos(t);
        for (word, sign) in [("and", "&&"), ("or", "||")] {
            if self.word(t) == word {
                return say(pos, format!("Vela spells '{word}' as '{sign}'"), swap(pos, w.0[t].end(), sign));
            }
        }
        let not = t.checked_sub(1).filter(|&i| self.word(i) == "not")?;
        let end = w.atom_end(t)?;
        let single = matches!(self.word(end + 1), "{" | ")" | "&&" | "||" | "and" | "or" | "") || w.0[end + 1].new_line;
        let edit = swap(w.pos(not), pos, "!").filter(|_| single);
        say(w.pos(not), "Vela spells 'not' as '!'", edit)
    }

    fn path(&self, t: usize) -> Option<Habit> {
        let w = self.words;
        let (from, call) = (w.pos(t - 1), t + 3);
        let end = |i: usize| w.0[i].end() - from;
        let empty = self.word(call) == "(" && self.word(call + 1) == ")";
        let quoted = self.word(call) == "(" && self.word(call + 1).starts_with('"') && self.word(call + 2) == ")";
        match (self.word(t - 1), self.word(t + 2)) {
            ("String", "from") if quoted => {
                let text = self.word(call + 1);
                say(from, format!("A string literal is a string. Write {text}"), swap(from, from + end(call + 2), text))
            }
            ("String", "new") if empty => {
                say(from, "Write \"\" for an empty string", swap(from, from + end(call + 1), "\"\""))
            }
            ("Vec", _) => say(from, "Create a vector with vector(), byteVector() or stringVector()", None),
            _ => say(w.pos(t), "Vela has no '::'. Call an imported function as module.name(...)", None),
        }
    }

    // 'text' in single quotes, and a conditional used as a value.
    fn literal(&self, s: &Statement, t: usize) -> Option<Habit> {
        let w = self.words;
        let text = self.word(t);
        if text.len() > 3 && text.starts_with('\'') && !text.starts_with("'\\") {
            let inside = &text[1..text.len() - 1];
            // One character may have been meant as a number.
            let edit = swap(w.pos(t), w.0[t].end(), format!("\"{inside}\"")).filter(|_| !inside.contains('"') && inside.chars().count() > 1);
            return say(w.pos(t), "Single quotes hold one byte. Use double quotes for text", edit);
        }
        // String::from("a") and Vec::new().
        if text == ":" && self.word(t + 1) == ":" && t > s.start && w.is_name(t - 1) && w.is_name(t + 2) {
            return self.path(t);
        }
        // arg(1).len, row.name.len, or a member of an element.
        let nested = t > s.start + 1 && w.is_name(t - 1) && self.word(t - 2) == ".";
        if text == "." && t > s.start && (nested || matches!(self.word(t - 1), ")" | "]" | "?")) && w.is_name(t + 1) {
            let member = self.word(t + 1);
            if self.word(t + 2) == "(" {
                let text = helper(member).unwrap_or("Vela has no methods. Assign the part before the dot to a local and pass it to a function");
                return say(w.pos(t), text, None);
            }
            let part = if nested { format!("{}.{}", self.word(t - 3), self.word(t - 1)) } else { "the part before it".into() };
            return say(w.pos(t), format!("Vela reads .{member} from a named value. Assign {part} to a local first"), None);
        }
        if t > s.start + 1 && self.word(t - 1) == "in" && w.is_name(t) && matches!(self.word(t + 1), "(" | ".") {
            return say(w.pos(t), "A loop reads a range or a named collection. Assign this value to a local first", None);
        }
        if t > s.start && self.word(t - 1) == "?" && (t..s.end).any(|i| self.word(i) == ":") {
            return say(w.pos(t - 1), "Vela has no ?: operator. Assign inside each branch of an if", None);
        }
        if t > s.start && self.word(t - 1) == "fn" && w.is_name(t) {
            let name = self.word(t);
            return say(w.pos(t - 1), format!("Vela declares functions outside other functions. Move '{name}' to the top level"), None);
        }
        if text == "|" || text == "||" {
            return say(w.pos(t), "Vela writes an inline function as fn[](x) { return x }, directly in a call", None);
        }
        if text == "*" && self.word(t - 1) == "*" && w.adjacent(t - 1) {
            return say(w.pos(t), POWER, None);
        }
        if let Some(habit) = self.block_comment(t) {
            return Some(habit);
        }
        if text == "if" && t > s.start && matches!(self.word(t - 1), "=" | "return" | "(" | ",") {
            return say(w.pos(t), "An if has no value in Vela. Assign or return inside each branch", None);
        }
        None
    }

    // Only one without an end is still here.
    fn block_comment(&self, t: usize) -> Option<Habit> {
        let open = |i: usize| self.word(i) == "/" && self.word(i + 1) == "*" && self.words.adjacent(i);
        let at = [t, t.wrapping_sub(1)].into_iter().find(|&i| open(i))?;
        say(self.words.pos(at), COMMENT, None)
    }

    // Signatures and field types.
    pub fn signature(&self, item: &Item, t: usize) -> Option<Habit> {
        let w = self.words;
        let pos = w.pos(t);
        let brace = item.open.unwrap_or(item.end);
        if t > brace && self.word(item.start) == "fn" {
            return None;
        }
        // const LIMIT: u64 = 10
        if self.word(item.start) == "const" && self.word(t) == ":" && t == item.name + 1 {
            let equals = (t..item.end).find(|&i| self.word(i) == "=")?;
            let ty = self.slice(t + 1, equals);
            let edit = swap(pos, w.0[equals - 1].end(), "").filter(|_| self.inferred(ty, equals + 1, item.end));
            return say(pos, "Vela infers the type of a constant from its value", edit);
        }
        if self.word(t) == ":" && self.word(t - 1) == ")" {
            if w.0[t + 1].new_line {
                return say(pos, "Vela puts a function body in braces: { }", None);
            }
            return say(pos, "Vela writes a return type after '->'", swap(pos, pos + 1, " ->"));
        }
        // name: &mut T and name: mut T put the marker before the name.
        let marked = if self.word(t) == "&" && self.word(t + 1) == "mut" { t + 1 } else { t };
        if self.word(marked) == "mut" && t >= 2 && self.word(t - 1) == ":" && self.word(item.start) != "struct" {
            let name = t - 2;
            return say(
                w.pos(name),
                format!("Vela marks a writable parameter before its name: mut {}", self.word(name)),
                swap(w.pos(name), w.pos(marked + 1), format!("mut {}: ", self.word(name))),
            );
        }
        if self.word(t) == "<" && matches!(self.word(t - 1), "Vec" | "Array" | "List" | "vector") {
            return say(w.pos(t - 1), "Vela has vector for u64 values, byteVector and stringVector", None);
        }
        if self.word(t) == "&" {
            if matches!(self.word(t + 1), "str" | "String") {
                return say(pos, "Vela's text type is string", swap(pos, w.0[t + 1].end(), "string"));
            }
            // As a result it would be a new owner instead of a loan.
            let parameter = self.word(item.start) == "fn" && self.word(t - 1) == ":";
            return say(pos, "Vela lends a parameter by default, without '&'", swap(pos, pos + 1, "").filter(|_| parameter));
        }
        if self.word(t) == "[" && matches!(self.word(t + 1), "u8" | "u64") && self.word(t + 2) == "]" {
            let ty = self.word(t + 1);
            return say(pos, format!("Vela writes this type as {ty}[]"), swap(pos, w.0[t + 2].end(), format!("{ty}[]")));
        }
        None
    }

    // Keywords that introduce a function elsewhere. Other declarations keep
    // the ordinary message.
    pub fn top_level(&self, t: usize) -> Option<Habit> {
        let w = self.words;
        let pos = w.pos(t);
        match self.word(t) {
            "pub" | "export" if matches!(self.word(t + 1), "fn" | "struct" | "extern" | "enum" | "const") => {
                say(pos, "Every Vela declaration is visible to importing modules", swap(pos, w.pos(t + 1), ""))
            }
            word @ ("def" | "func" | "function" | "fun") if w.is_name(t + 1) => {
                say(pos, format!("Vela spells '{word}' as 'fn'"), swap(pos, w.0[t].end(), "fn"))
            }
            word @ ("let" | "var" | "val" | "static" | "final") if w.is_name(t + 1) && self.word(t + 2) == "=" => {
                say(pos, "Vela names a fixed value with const at the top level", swap(pos, w.pos(t) + word.len(), "const"))
            }
            "use" | "from" | "include" | "using" => say(pos, "Vela imports a module with 'import name'", None),
            _ if self.block_comment(t).is_some() => self.block_comment(t),
            word if t > 0 && self.word(t - 1) == "import" && word.starts_with('"') => {
                say(pos, "Vela imports a module by its name, without quotes: import json", None)
            }
            _ => self.misspelled(t, &["import", "struct", "extern", "enum", "const"]),
        }
    }
}

// x++ and x-- alone on a line, from the word where the statement starts.
pub fn step(words: &Words, start: usize) -> Option<Habit> {
    let end = words.atom_end(start)?;
    let sign = words.text(end + 1);
    if !matches!(sign, "+" | "-") || words.text(end + 2) != sign || !words.adjacent(end + 1) || !words.ends_line(end + 2) {
        return None;
    }
    let target: String = words.0[start..=end].iter().map(|w| w.text.as_str()).collect();
    let message = format!("Vela has no '{sign}{sign}'. Write {target} = {target} {sign} 1");
    let from = words.0[end].end();
    let edit = swap(from, words.0[end + 2].end(), format!(" = {target} {sign} 1"));
    // Repeating a call in an index would run it twice.
    say(words.pos(end + 1), message, edit.filter(|_| !target.contains('(')))
}

pub const TYPES: &[&str] = &[
    "u64", "i64", "f64", "bool", "string", "u8", "wordMap", "dict", "vector", "byteVector", "stringVector", "vectors",
    "byteVectors", "Blob", "Socket", "Reactor", "Result",
];

// Other spellings of built-in types.
pub fn type_name(name: &str) -> Option<(&'static str, bool)> {
    Some(match name {
        "String" | "str" => ("string", true),
        "usize" | "uint64" => ("u64", true),
        "boolean" | "Bool" => ("bool", true),
        "double" | "float64" => ("f64", true),
        "int64" => ("i64", true),
        "int" | "uint" | "u32" | "u16" | "u8" | "byte" => ("u64", false),
        "i32" | "i16" | "i8" | "isize" | "long" => ("i64", false),
        "f32" | "float" => ("f64", false),
        _ => return None,
    })
}

// Names with no equivalent, reported as undefined by the checker.
pub fn absent(name: &str) -> Option<&'static str> {
    Some(match name {
        "null" | "nil" | "None" | "NULL" | "undefined" | "nullptr" => {
            "Vela has no null. Return a Result, or use an empty string, zero or a separate bool"
        }
        "break" => "Put the condition in 'while', or return from a helper function",
        "continue" => "Put the rest of the loop body in an 'if'",
        "pass" => "Vela needs no pass. An empty block is valid",
        "self" | "this" => "Vela has no methods. Pass the value as a parameter",
        _ => return None,
    })
}

// Text helpers that programs from other languages expect.
pub fn helper(name: &str) -> Option<&'static str> {
    Some(match name {
        "startsWith" | "starts_with" | "startswith" | "hasPrefix" | "endsWith" | "ends_with" | "endswith" | "hasSuffix" => {
            "Vela has no prefix or suffix test. Compare the bytes text[i] in a loop"
        }
        "split" | "trim" | "strip" | "find" | "indexOf" | "index_of" | "lines" | "substring" | "substr" => {
            "Vela has no such text function. Find the byte positions in a loop over text[i], then cut with slice(text, start, end)"
        }
        _ => return None,
    })
}

// A method call on a local, rewritten as the built-in with that meaning. The
// text goes before the receiver, after it and before the closing bracket.
pub fn method(name: &str, empty: bool) -> Option<(&'static str, &'static str)> {
    Some(match (name, empty) {
        ("push" | "append" | "push_back" | "push_str", false) => ("push(mut ", ", "),
        ("pop", true) => ("pop(mut ", ")"),
        ("clear", true) => ("clear(mut ", ")"),
        ("sort", true) => ("sort(mut ", ")"),
        ("contains" | "includes", false) => ("contains(", ", "),
        ("to_string" | "toString", true) => ("text(", ")"),
        ("len" | "length" | "size", true) => ("", ".len"),
        _ => return None,
    })
}

// A free function from another language with one obvious counterpart.
pub fn function(name: &str) -> Option<&'static str> {
    Some(match name {
        "println" | "puts" | "echo" => "print",
        "panic" => "fail",
        "Ok" => "success",
        "Err" => "failure",
        "str" | "String" | "to_string" | "toString" | "itoa" => "text",
        _ => return None,
    })
}
