// The source edit behind each remark. Lowering proves a change on instructions,
// but a reader makes it in the text. Accept only text with exactly the shape
// that the proof assumed, and quote it. Any other text gets no suggestion.
use crate::ast::Pos;
use crate::inspect::text::clean;
use crate::parse;
use std::collections::BTreeSet;
use std::ops::Range;

pub enum Edit {
    // Walk a buffer in place of counting its index. Without `whole`, the loop
    // may not end at the length of the buffer.
    Walk { buffer: String, index: String, write: bool, whole: bool },
    // Count with `for` in place of `while`.
    Count { index: String },
    // Names and the literals they always hold.
    Literals(Vec<(String, String)>),
    // The number of `% 2^k` instructions in the loop.
    Masks(usize),
    // Collect the pieces of a growing text.
    Parts { text: String },
    // Create a vector or a buffer once.
    Hoist { name: String, vector: bool },
    // Read an element once.
    Read { buffer: String },
}

pub struct Source<'a> {
    text: &'a str,
    words: Vec<(Pos, &'a str, bool)>,
    // The other bracket of each bracket.
    pairs: Vec<usize>,
    // Names already suggested, and the words where they would be visible.
    taken: Vec<(String, Range<usize>)>,
}

struct Loop {
    function: Range<usize>,
    head: usize,
    open: usize,
    close: usize,
}

fn identifier(word: &str) -> bool {
    word.starts_with(|c: char| c.is_ascii_alphabetic() || c == '_')
}

fn number(word: &str) -> Option<u64> {
    match word.strip_prefix("0x") {
        Some(hex) => u64::from_str_radix(hex, 16).ok(),
        None => word.parse().ok(),
    }
}

// An operator or a comma carries a statement over a newline.
fn continues(word: &str) -> bool {
    matches!(
        word,
        "=" | "+" | "-" | "*" | "/" | "%" | "&" | "|" | "^" | "<<" | ">>" | "&&" | "||" | "==" | "!="
            | "<" | "<=" | ">" | ">=" | "!" | "~" | "," | "." | ".." | "->"
    )
}

impl<'a> Source<'a> {
    pub fn new(text: &'a str) -> Option<Self> {
        let words = parse::tokens(text).ok()?;
        let mut pairs = vec![0; words.len()];
        let mut open = Vec::new();
        for (i, w) in words.iter().enumerate() {
            match w.1 {
                "(" | "[" | "{" => open.push(i),
                ")" | "]" | "}" => {
                    let start = open.pop()?;
                    pairs[start] = i;
                    pairs[i] = start;
                }
                _ => {}
            }
        }
        open.is_empty().then_some(Self { text, words, pairs, taken: Vec::new() })
    }

    fn word(&self, i: usize) -> &'a str {
        self.words.get(i).map_or("", |w| w.1)
    }

    fn before(&self, i: usize) -> &'a str {
        i.checked_sub(1).map_or("", |i| self.word(i))
    }

    // The word at a position in this file.
    fn find(&self, at: Pos) -> Option<usize> {
        self.words.partition_point(|w| w.0 <= at).checked_sub(1)
    }

    // The source of some words, if it is short and stays on one line. A comment
    // ends a line. An edit must be exact, so it never quotes text that would be
    // printed in another way, such as a tab or a hidden mark in a string.
    fn quote(&self, words: Range<usize>) -> Option<&'a str> {
        let last = self.words.get(words.end.checked_sub(1).filter(|&i| i >= words.start)?)?;
        let text = &self.text[self.words[words.start].0..last.0 + last.1.len()];
        (text.len() <= 200 && clean(text, usize::MAX) == text).then_some(text)
    }

    fn uses<'s>(&'s self, name: &'s str, words: Range<usize>) -> impl Iterator<Item = usize> + 's {
        words.filter(move |&i| self.word(i) == name && self.before(i) != ".")
    }

    fn has(&self, word: &str, words: Range<usize>) -> bool {
        self.words[words].iter().any(|w| w.1 == word)
    }

    // The first word of a statement.
    fn starts(&self, i: usize) -> bool {
        matches!(self.before(i), "{" | "}") || self.words[i].2 && !continues(self.before(i))
    }

    fn ends(&self, start: usize, limit: usize) -> usize {
        let mut i = start + 1;
        while i < limit && self.word(i) != "}" && !(self.words[i].2 && !continues(self.word(i - 1))) {
            i = if matches!(self.word(i), "(" | "[" | "{") { self.pairs[i] + 1 } else { i + 1 };
        }
        i
    }

    // `for name in` and `for mut name in`.
    fn binds(&self, i: usize) -> bool {
        self.before(i) == "for" || self.before(i) == "mut" && self.before(i - 1) == "for"
    }

    // The loop itself, or a statement in it, gives this name a value.
    fn changes(&self, name: &str, l: &Loop) -> bool {
        self.uses(name, l.head..l.close).any(|i| {
            self.binds(i) || self.before(i) == "move" || self.word(i + 1) == "="
                || self.word(i + 1) == "." && self.word(i + 3) == "="
        })
    }

    // The top-level function around a word, from `fn` to its last brace, and
    // the brace that opens its body.
    fn function(&self, at: usize) -> Option<(Range<usize>, usize)> {
        let (mut i, mut start) = (0, None);
        while i < self.words.len() {
            match self.word(i) {
                "fn" => start = Some(i),
                "(" | "[" => i = self.pairs[i],
                "{" => {
                    if let Some(start) = start.filter(|s| (*s..=self.pairs[i]).contains(&at)) {
                        return Some((start..self.pairs[i] + 1, i));
                    }
                    (i, start) = (self.pairs[i], None);
                }
                _ => {}
            }
            i += 1;
        }
        None
    }

    fn loop_at(&self, at: Pos) -> Option<Loop> {
        let head = self.find(at).filter(|&i| matches!(self.word(i), "for" | "while"))?;
        let mut open = head + 1;
        while self.word(open) != "{" {
            open = if matches!(self.word(open), "(" | "[") { self.pairs[open] + 1 } else { open + 1 };
            if open >= self.words.len() {
                return None;
            }
        }
        Some(Loop { function: self.function(head)?.0, head, open, close: self.pairs[open] })
    }

    // A name that the function, the declarations around it and earlier
    // suggestions for the same words do not use.
    fn free(&self, wanted: &[&str], function: &Range<usize>, visible: &Range<usize>) -> String {
        let mut used = BTreeSet::new();
        let mut i = 0;
        while i < self.words.len() {
            used.insert(self.word(i));
            i = if self.word(i) == "{" && !function.contains(&i) { self.pairs[i] } else { i + 1 };
        }
        let free = |name: &str| {
            !used.contains(name) && !self.taken.iter().any(|(taken, words)| {
                taken == name && words.start < visible.end && visible.start < words.end
            })
        };
        let last = wanted[wanted.len() - 1];
        wanted.iter().map(|w| w.to_string()).chain((2..).map(|n| format!("{last}{n}")))
            .find(|name| free(name)).expect("endless names")
    }

    fn fresh(&mut self, wanted: &[&str], function: &Range<usize>, visible: Range<usize>) -> String {
        let name = self.free(wanted, function, &visible);
        self.taken.push((name.clone(), visible));
        name
    }

    // Whether every pass of the loop gets to this word.
    pub fn always(&self, at: Pos, head: Pos) -> bool {
        let (Some(l), Some(at)) = (self.loop_at(head), self.find(at)) else { return false };
        let mut first = at;
        while first > l.head && !self.starts(first) {
            first -= 1;
        }
        if self.has("&&", first..at) || self.has("||", first..at) {
            return false;
        }
        let mut i = at;
        while i > l.open {
            i -= 1;
            match self.word(i) {
                "}" | ")" | "]" => i = self.pairs[i],
                "{" => return i == l.open,
                _ => {}
            }
        }
        true
    }

    // The text between the brackets around a word.
    pub fn index(&self, at: Pos) -> Option<&'a str> {
        let open = self.bracket(self.find(at)?)?;
        self.quote(open + 1..self.pairs[open])
    }

    fn bracket(&self, mut i: usize) -> Option<usize> {
        loop {
            match self.word(i) {
                "[" => return Some(i),
                ")" | "]" => i = self.pairs[i],
                "{" | "}" => return None,
                _ => {}
            }
            i = i.checked_sub(1)?;
        }
    }

    // The edit in words, and whether it keeps every result.
    pub fn suggest(&mut self, edit: &Edit, at: Pos, head: Pos) -> Option<(String, bool)> {
        let l = self.loop_at(head)?;
        let at = self.find(at).filter(|i| (l.head..l.close).contains(i))?;
        // A closure has a scope of its own.
        if self.has("fn", l.head..l.close) {
            return None;
        }
        match edit {
            Edit::Walk { buffer, index, write, whole } => self.walk(&l, buffer, index, *write, *whole),
            Edit::Count { index } => self.count(&l, index).map(|text| (text, true)),
            Edit::Literals(values) => self.literals(&l, at, values).map(|text| (text, true)),
            Edit::Masks(count) => self.masks(&l, *count).map(|text| (text, true)),
            Edit::Parts { text } => self.parts(&l, text).map(|text| (text, true)),
            Edit::Hoist { name, vector } => self.hoist(&l, at, name, *vector),
            Edit::Read { buffer } => self.read(&l, at, buffer).map(|text| (text, false)),
        }
    }

    // `while index < bound { …; index = index + 1 }`. Return the bound and the
    // first word of the last statement.
    fn counter(&self, l: &Loop, index: &str) -> Option<(&'a str, usize)> {
        let bound = l.head + 3..l.open;
        let step = l.close.checked_sub(5).filter(|&i| i > l.open)?;
        let steps = |words: [&str; 5]| (0..5).all(|k| self.word(step + k) == words[k]);
        if self.word(l.head + 1) != index
            || self.word(l.head + 2) != "<"
            || self.words[bound.clone()].iter().any(|w| matches!(w.1, "&&" | "||" | "==" | "!=" | "?"))
            || !steps([index, "=", index, "+", "1"]) && !steps([index, "=", "1", "+", index])
            || !self.starts(step)
            || self.uses(index, bound.clone()).next().is_some()
            || self.uses(index, l.open..step).any(|i| self.word(i + 1) == "=" || self.binds(i))
        {
            return None;
        }
        Some((self.quote(bound)?, step))
    }

    fn walk(&mut self, l: &Loop, buffer: &str, index: &str, write: bool, whole: bool) -> Option<(String, bool)> {
        let header = self.quote(l.head..l.open)?;
        let (end, bound, after) = if self.word(l.head) == "while" {
            let (bound, step) = self.counter(l, index)?;
            let step = (step, self.quote(step..l.close)?);
            (step.0, bound, format!(". Drop `{}` and write `{index} = {bound}` after the loop", step.1))
        } else {
            let range = (l.head..l.open).find(|&i| self.word(i) == "..")?;
            (l.close, self.quote(range + 1..l.open)?, String::new())
        };
        let element = |i: usize| {
            self.word(i) == buffer && self.before(i) != "." && self.word(i + 1) == "["
                && self.word(i + 2) == index && self.word(i + 3) == "]"
        };
        if self.word(l.head + 1) != index {
            return None;
        }
        // The index has no other use, and an exclusive walk hides the buffer.
        if self.uses(index, l.open..end).any(|i| i < 2 || !element(i - 2)) {
            return None;
        }
        let mut found = false;
        for i in self.uses(buffer, l.open..end) {
            if element(i) {
                found = true;
                if !write && self.word(i + 4) == "=" {
                    return None;
                }
            } else if write || self.word(i + 1) != "[" && (self.word(i + 1), self.word(i + 2)) != (".", "len") {
                return None;
            }
        }
        if !found {
            return None;
        }
        let item = self.fresh(&["x", "item", "element"], &l.function, l.head..l.close);
        let walk = format!("`for {}{item} in {buffer}`", if write { "mut " } else { "" });
        let text = format!("write {walk} in place of `{header}` and {item} in place of {buffer}[{index}]{after}");
        Some(if whole {
            (text, true)
        } else {
            (format!("if {bound} is always {buffer}.len, {text}. With any other length the result changes"), false)
        })
    }

    fn count(&mut self, l: &Loop, index: &str) -> Option<String> {
        let header = self.quote(l.head..l.open)?;
        let (bound, step) = self.counter(l, index)?;
        let last = self.quote(step..l.close)?;
        let used = self.uses(index, l.open..step).next().is_some();
        let k = self.fresh(&["k", "at", "index"], &l.function, l.head..l.close);
        let body = if used { format!(" and {k} in place of {index} in the loop") } else { String::new() };
        Some(format!("write `for {k} in 0..{bound}` in place of `{header}`{body}. Drop `{last}` and write `{index} = {bound}` after the loop"))
    }

    fn literals(&self, l: &Loop, at: usize, values: &[(String, String)]) -> Option<String> {
        if at != l.head && !values.iter().any(|(name, _)| self.word(at) == name) {
            return None;
        }
        for (name, _) in values {
            let mut uses = self.uses(name, l.head..l.close).peekable();
            uses.peek()?;
            if uses.any(|i| matches!(self.word(i + 1), "=" | "." | "[" | "(") || matches!(self.before(i), "mut" | "move") || self.binds(i)) {
                return None;
            }
        }
        let (names, literals): (Vec<_>, Vec<_>) = values.iter().map(|(n, v)| (n.as_str(), v.as_str())).unzip();
        let mut text = format!("write {} in place of {} in this loop", literals.join(" and "), names.join(" and "));
        if let [(name, value)] = values {
            text.push_str(&self.constant(l, name, value).unwrap_or_default());
        }
        Some(text)
    }

    // A constant is visible in the whole file, so nothing else may use its name.
    fn constant(&self, l: &Loop, name: &str, value: &str) -> Option<String> {
        let all = 0..self.words.len();
        let elsewhere = all.filter(|&i| self.word(i) == name)
            .any(|i| !l.function.contains(&i) || self.before(i) == ".");
        if elsewhere || self.has("fn", l.function.start + 1..l.function.end) {
            return None;
        }
        let mut set = self.uses(name, l.function.clone()).filter(|&i| self.word(i + 1) == "=");
        let (Some(i), None) = (set.next(), set.next()) else { return None };
        let line = self.quote(i..self.ends(i, l.function.end)).filter(|_| self.starts(i))?;
        let function = self.word(l.function.start + 1);
        Some(format!(", or delete `{line}` and write `const {name} = {value}` above `fn {function}`"))
    }

    // The first word of the left operand of the `*`, `/` or `%` at `at`.
    fn operand(&self, at: usize) -> Option<usize> {
        let mut i = at.checked_sub(1)?;
        loop {
            if matches!(self.word(i), ")" | "]") {
                i = self.pairs[i];
                // The name of a call or an indexed buffer.
                if self.word(i) == "[" || identifier(self.before(i)) && !matches!(self.before(i), "return" | "in" | "if" | "while") {
                    i -= 1;
                }
            }
            let word = self.word(i);
            if !(word == "(" || identifier(word) || number(word).is_some()) {
                return None;
            }
            while self.before(i) == "." {
                i -= 2;
            }
            while self.before(i) == "~" {
                i -= 1;
            }
            match self.before(i) {
                "*" | "/" => i = i.checked_sub(2)?,
                // A subtraction ends the operand. A sign would belong to it.
                "-" if matches!(self.before(i - 1), ")" | "]") || number(self.before(i - 1)).is_some()
                    || identifier(self.before(i - 1)) && self.before(i - 1) != "return" => return Some(i),
                "%" | "-" | "!" | "?" => return None,
                _ => return Some(i),
            }
        }
    }

    fn masks(&self, l: &Loop, count: usize) -> Option<String> {
        let mut found = Vec::new();
        for i in (l.head..l.close).filter(|&i| self.word(i) == "%") {
            let Some(n) = number(self.word(i + 1)).filter(|n| n.is_power_of_two()) else { continue };
            let start = self.operand(i)?;
            found.push((start..i + 2, self.quote(start..i + 2)?, format!("({} & {})", self.quote(start..i)?, n - 1)));
        }
        if found.is_empty() || found.len() != count {
            return None;
        }
        // Each quoted text must name exactly the operands it was read from.
        let same = |i: usize, words: &Range<usize>| {
            words.clone().enumerate().all(|(k, w)| self.word(i + k) == self.word(w))
        };
        for (words, ..) in &found {
            let places = (l.head..l.close).filter(|&i| same(i, words)).count();
            let whole = found.iter().filter(|f| f.0.len() == words.len() && same(f.0.start, words)).count();
            if places != whole {
                return None;
            }
        }
        let mut edits: Vec<String> = Vec::new();
        for (_, old, new) in found {
            let edit = format!("`{new}` in place of `{old}`");
            if !edits.contains(&edit) {
                edits.push(edit);
            }
        }
        Some(format!("write {}, with the parentheses, since & binds looser than %. Both give the same u64", edits.join(" and ")))
    }

    fn parts(&mut self, l: &Loop, text: &str) -> Option<String> {
        let mut places = Vec::new();
        let mut next = 0;
        for i in self.uses(text, l.head..l.close) {
            // Every use is `text = text + piece`, and no piece reads the text.
            if places.last() == Some(&(i.wrapping_sub(2))) {
                continue;
            }
            let shape = self.starts(i) && self.word(i + 1) == "=" && self.word(i + 2) == text && self.word(i + 3) == "+";
            if i < next || !shape {
                return None;
            }
            next = self.ends(i, l.close);
            places.push(i);
        }
        let first = *places.first()?;
        let end = self.ends(first, l.close);
        let general = format!("{text} = {text} + …");
        let (line, piece) = self.quote(first..end).zip(self.quote(first + 4..end))
            .filter(|(line, _)| places.len() == 1 && line.len() < 80).unwrap_or((&general, "…"));
        let parts = self.fresh(&["parts", "pieces"], &l.function, l.function.clone());
        Some(format!(
            "write `{parts} = stringVector()` and `push(mut {parts}, {text})` before the loop, `push(mut {parts}, {piece})` in place of {}`{line}`, and `{text} = joinText({parts}, \"\")` after the loop",
            if places.len() == 1 { "" } else { "each " },
        ))
    }

    fn hoist(&mut self, l: &Loop, at: usize, name: &str, vector: bool) -> Option<(String, bool)> {
        let end = self.ends(at, l.close);
        let call = self.word(at + 2);
        if self.word(at) != name || self.word(at + 1) != "=" || self.word(at + 3) != "(" || self.pairs[at + 3] + 1 != end
            || vector != call.to_ascii_lowercase().ends_with("vector")
            || !vector && !matches!(call, "heap" | "array" | "floats")
        {
            return None;
        }
        // The name moves to the block around the loop, so it must be free there.
        let around = self.uses(name, l.function.clone()).any(|i| !(l.open..l.close).contains(&i));
        let owned = self.uses(name, l.open..l.close).filter(|&i| i != at)
            .any(|i| self.word(i + 1) == "=" || self.before(i) == "move" || self.binds(i));
        if around || owned {
            return None;
        }
        let size = at + 4..end - 1;
        let fixed = size.is_empty() || size.len() == 1 && number(self.word(size.start)).is_some_and(|n| n < 1 << 20);
        if !fixed {
            for i in size {
                let word = self.word(i);
                if matches!(word, "(" | "[" | "?") || identifier(word) && self.before(i) != "." && self.changes(word, l) {
                    return None;
                }
            }
        }
        let line = self.quote(at..end)?;
        let mut text = if vector {
            format!("write `{line}` before the loop and `clear(mut {name})` in its place")
        } else {
            let x = self.fresh(&["x", "item", "element"], &l.function, l.head..l.close);
            format!("write `{line}` before the loop and `for mut {x} in {name} {{ {x} = 0 }}` in its place")
        };
        if !fixed {
            text.push_str(". The size is then checked even if the loop never runs");
        }
        Some((text, fixed))
    }

    fn read(&mut self, l: &Loop, at: usize, buffer: &str) -> Option<String> {
        let open = self.bracket(at).filter(|&i| i > l.head + 1)?;
        let close = self.pairs[open];
        if self.word(open - 1) != buffer || self.before(open - 1) == "." || self.word(close + 1) == "=" || self.changes(buffer, l) {
            return None;
        }
        for i in open + 1..close {
            let word = self.word(i);
            if matches!(word, "(" | "?") || identifier(word) && self.before(i) != "." && self.changes(word, l) {
                return None;
            }
        }
        let read = self.quote(open - 1..close + 1)?;
        let value = self.fresh(&["value", "fixed", "held"], &l.function, l.function.clone());
        Some(format!("write `{value} = {read}` before the loop and {value} in place of {read} in it. A bad index then stops the program even if no pass would have read it"))
    }

    // `return a && b` as the last statement of a helper without other logic.
    pub fn logic(&self, function: Pos, op: &str, value: bool) -> Option<String> {
        let (words, open) = self.function(self.find(function)?)?;
        let close = words.end - 1;
        let mut found = (open..close).filter(|&i| matches!(self.word(i), "&&" | "||"));
        let (Some(at), None) = (found.next(), found.next()) else { return None };
        let start = (open..at).rev().find(|&i| self.word(i) == "return")?;
        let nested = (start..at).any(|i| matches!(self.word(i), "(" | "[" | "{") && self.pairs[i] > at);
        if self.word(at) != op || nested || self.ends(start, close) != close {
            return None;
        }
        let (a, b) = (self.quote(start + 1..at)?, self.quote(at + 1..close)?);
        let test = if value { a.to_owned() } else { format!("!({a})") };
        let name = self.word(words.start + 1);
        Some(format!("in {name}, write `if {test} {{ return {value} }}` and `return {b}` in place of `{}`", self.quote(start..close)?))
    }

    // Straight assignments with one name used twice.
    pub fn renamed(&self, function: Pos) -> Option<String> {
        let (words, open) = self.function(self.find(function)?)?;
        let (mut seen, mut again) = (BTreeSet::new(), Vec::new());
        let mut i = open + 1;
        while self.word(i + 1) == "=" {
            if !seen.insert(self.word(i)) {
                again.push(i);
            }
            i = self.ends(i, words.end - 1);
        }
        let [at] = again[..] else { return None };
        let old = self.word(at);
        let (second, third) = (format!("{old}2"), format!("{old}3"));
        let name = self.word(words.start + 1);
        let new = self.free(&[&second, &third], &words, &words);
        Some(format!("in {name}, write `{new} =` in place of the second `{old} =`, and {new} in place of {old} after that statement"))
    }

    // A helper that falls off its end.
    pub fn valued(&self, function: Pos) -> Option<String> {
        let (words, open) = self.function(self.find(function)?)?;
        let falls = !self.has("return", open..words.end) && !self.has("->", words.start..open);
        let name = self.word(words.start + 1);
        falls.then(|| format!("in {name}, write `-> u64` before the first brace and `return 0` as the last line. Callers may ignore the value"))
    }
}
