// Token spans for recovery. The tree has no end positions yet, so statement
// and declaration boundaries come from the token stream of one source file.
use super::spelling::Names;
use super::Edit;
use crate::ast::{Pos, Res};

#[derive(Clone, Debug)]
pub struct Word {
    pub pos: Pos,
    pub text: String,
    pub new_line: bool,
}

impl Word {
    pub fn end(&self) -> Pos {
        self.pos + self.text.len()
    }

    pub fn is_name(&self) -> bool {
        self.text.starts_with(|c: char| c.is_ascii_alphabetic() || c == '_')
    }
}

// One file, or several files at their offsets in the import graph. The list
// always ends with the empty word that marks the end of a file.
#[derive(Clone, Debug, Default)]
pub struct Words(pub Vec<Word>);

// A declaration occupies words start..end. Its body, if any, opens at a brace.
#[derive(Clone, Copy, Debug)]
pub struct Item {
    pub start: usize,
    pub name: usize,
    pub open: Option<usize>,
    pub end: usize,
    // Braces still open where the next declaration begins.
    pub missing: usize,
}

#[derive(Clone, Copy, Debug)]
pub struct Statement {
    pub start: usize,
    pub end: usize,
    // The last if, while or for at the same level before the error, with
    // the brace that opens its block.
    pub header: Option<(usize, usize)>,
}

struct Level {
    block: bool,
    // The braces around the arms of a match. An arm is not a statement.
    arms: bool,
    start: usize,
    header: Option<usize>,
}

// An operator, comma or opening delimiter carries a statement over a newline.
pub fn continues(text: &str) -> bool {
    matches!(
        text,
        "=" | "+" | "-" | "*" | "/" | "%" | "&" | "|" | "^" | "<<" | ">>" | "&&" | "||" | "==" | "!="
            | "<" | "<=" | ">" | ">=" | "!" | "~" | "," | "." | ".." | ":" | "->" | "in" | "mut"
            | "move" | "if" | "while" | "for" | "else"
    )
}

impl Words {
    pub fn read(source: &str, base: Pos) -> Res<Self> {
        Ok(Self(
            crate::parse::tokens(source)?
                .into_iter()
                .map(|(pos, text, new_line)| Word { pos: base + pos, text: text.into(), new_line })
                .collect(),
        ))
    }

    pub fn text(&self, i: usize) -> &str {
        self.0.get(i).map_or("", |w| &w.text)
    }

    pub fn pos(&self, i: usize) -> Pos {
        self.0.get(i).or(self.0.last()).map_or(0, |w| w.pos)
    }

    pub fn is_name(&self, i: usize) -> bool {
        self.0.get(i).is_some_and(Word::is_name)
    }

    // The word at a position, or the first one after it.
    pub fn at(&self, pos: Pos) -> usize {
        self.0.partition_point(|w| w.pos < pos).min(self.0.len().saturating_sub(1))
    }

    pub fn exact(&self, pos: Pos) -> Option<usize> {
        let i = self.at(pos);
        (self.0.get(i)?.pos == pos).then_some(i)
    }

    // Where the line around word i starts, and the next one.
    pub fn line(&self, i: usize) -> (Pos, Pos) {
        let first = (0..=i).rev().find(|&k| self.0[k].new_line).unwrap_or(0);
        let last = (i + 1..self.0.len()).find(|&k| self.0[k].new_line).unwrap_or(self.0.len() - 1);
        (self.pos(first), self.pos(last))
    }

    pub fn adjacent(&self, i: usize) -> bool {
        self.0.get(i).zip(self.0.get(i + 1)).is_some_and(|(a, b)| a.end() == b.pos)
    }

    pub fn ends_line(&self, i: usize) -> bool {
        self.0.get(i + 1).is_none_or(|w| w.new_line || matches!(w.text.as_str(), "" | "}"))
    }

    // The matching closing delimiter for the one at i.
    pub fn close(&self, i: usize) -> Option<usize> {
        let mut depth = 0usize;
        for (k, w) in self.0.iter().enumerate().skip(i) {
            match w.text.as_str() {
                "(" | "[" | "{" => depth += 1,
                ")" | "]" | "}" => {
                    depth = depth.checked_sub(1)?;
                    if depth == 0 {
                        return Some(k);
                    }
                }
                _ => {}
            }
        }
        None
    }

    // The last word of a name with its optional member, index or arguments.
    pub fn atom_end(&self, i: usize) -> Option<usize> {
        if !self.is_name(i) {
            return self.0.get(i).filter(|w| !w.text.is_empty()).map(|_| i);
        }
        let mut last = i;
        if self.text(i + 1) == "." && self.is_name(i + 2) {
            last = i + 2;
        }
        if matches!(self.text(last + 1), "(" | "[") && !self.0[last + 1].new_line {
            last = self.close(last + 1)?;
        }
        Some(last)
    }

    // A closure or function type has a bracket after fn, never at the margin.
    fn declares(&self, i: usize, margin: bool) -> bool {
        match self.text(i) {
            "fn" => self.is_name(i + 1) || margin,
            "extern" => self.text(i + 1) == "fn",
            "struct" | "enum" | "const" => self.is_name(i + 1),
            _ => false,
        }
    }

    // As in the parser: match is an ordinary name unless a value follows it.
    fn matches(&self, i: usize) -> bool {
        let Some(next) = self.0.get(i + 1).filter(|w| self.text(i) == "match" && !w.new_line) else { return false };
        next.is_name() || next.text.starts_with(|c: char| c.is_ascii_digit() || matches!(c, '"' | '\''))
            || next.text == "(" && self.close(i + 1).is_some_and(|end| self.text(end + 1) == "{")
    }

    // A declaration starts at the left margin, or anywhere outside braces.
    // An indented fn inside a body is a nested function, not a new item.
    pub fn items(&self, source: &str) -> Vec<Item> {
        let mut items: Vec<Item> = Vec::new();
        let mut depth = 0usize;
        let mut open = false;
        for (i, w) in self.0.iter().enumerate() {
            let margin = w.pos == 0 || source.as_bytes().get(w.pos - 1) == Some(&b'\n');
            let follows = i > 0 && self.text(i - 1) == "extern";
            // A const inside a body is a habit from another language.
            let outside = depth == 0 || margin && w.text != "const";
            if self.declares(i, margin) && !follows && outside {
                if let Some(last) = items.last_mut().filter(|_| open) {
                    last.end = i;
                    last.missing = depth;
                }
                depth = 0;
                open = true;
                let name = i + if w.text == "extern" { 2 } else { 1 };
                items.push(Item { start: i, name, open: None, end: i + 1, missing: 0 });
                continue;
            }
            let Some(item) = items.last_mut().filter(|_| open) else { continue };
            // A constant or an external function ends with its line.
            if margin && item.open.is_none() && w.is_name() {
                open = false;
                continue;
            }
            match w.text.as_str() {
                "{" => {
                    item.open.get_or_insert(i);
                    depth += 1;
                }
                "}" if depth > 0 => {
                    depth -= 1;
                    if depth == 0 {
                        item.end = i + 1;
                        open = false;
                    }
                }
                "" => {
                    item.end = i;
                    item.missing = depth;
                    open = false;
                }
                _ => item.end = i + 1,
            }
        }
        items
    }

    // The outermost bracket around t that also contains a block, as in a call
    // with an inline closure. An emptied closure would fail its own checks.
    pub fn closure(&self, item: &Item, t: usize) -> Option<usize> {
        let mut open = Vec::new();
        for i in item.open? + 1..t {
            match self.text(i) {
                "(" | "[" | "{" => open.push(i),
                ")" | "]" | "}" => {
                    open.pop();
                }
                _ => {}
            }
        }
        let outer = open.iter().position(|&i| self.text(i) != "{")?;
        open[outer..].iter().any(|&i| self.text(i) == "{").then_some(open[outer])
    }

    // Find the statement the parser was reading when it stopped at word t.
    pub fn statement(&self, item: &Item, t: usize) -> Option<Statement> {
        let open = item.open.filter(|&open| open < t)?;
        let mut levels = vec![Level { block: true, arms: false, start: open + 1, header: None }];
        for i in open + 1..=t {
            let w = &self.0[i];
            let fresh = w.new_line && !continues(self.text(i - 1)) && w.text != "}";
            if let Some(level) = levels.last_mut() {
                if level.block && fresh {
                    level.start = i;
                    level.header = None;
                }
                if level.block && matches!(w.text.as_str(), "if" | "while" | "for") {
                    level.header = Some(i);
                }
            }
            if i == t {
                break;
            }
            match w.text.as_str() {
                "(" | "[" => levels.push(Level { block: false, arms: false, start: i, header: None }),
                ")" | "]" => {
                    if levels.last().is_some_and(|l| !l.block) {
                        levels.pop();
                    }
                }
                "{" => {
                    let arms = levels.last().is_some_and(|l| {
                        l.block && !l.arms && self.matches(l.start) && (l.start..i).all(|k| self.text(k) != "{")
                    });
                    levels.push(Level { block: true, arms, start: i + 1, header: None });
                }
                "}" => {
                    while levels.len() > 1 && !levels.pop().unwrap().block {}
                }
                _ => {}
            }
        }
        // Dropping one arm would only make its match incomplete.
        let level = levels.iter().rfind(|l| l.block && !l.arms)?;
        let from = if t > level.start && (self.0[t].new_line || matches!(self.text(t), "}" | "")) {
            t
        } else {
            t + 1
        };
        let (mut braces, mut parens) = (0isize, 0isize);
        for i in level.start..from {
            match self.text(i) {
                "{" => braces += 1,
                "}" => braces -= 1,
                "(" | "[" => parens += 1,
                ")" | "]" => parens -= 1,
                _ => {}
            }
        }
        // Prefer an end where every parenthesis closes. An unclosed one
        // must not swallow the statements on the lines that follow.
        let mut fallback = None;
        let mut end = None;
        for i in from..item.end.max(from) {
            let w = self.text(i);
            let fresh = self.0[i].new_line && !continues(self.text(i - 1));
            if braces <= 0 && (fresh || w == "}") {
                fallback.get_or_insert(i);
                if parens <= 0 {
                    end = Some(i);
                }
                if parens <= 0 || w == "}" {
                    break;
                }
            }
            match w {
                "{" => braces += 1,
                "}" => braces -= 1,
                "(" | "[" => parens += 1,
                ")" | "]" => parens -= 1,
                _ => {}
            }
        }
        let end = end.or(fallback).unwrap_or(item.end);
        let header = level.header.filter(|&h| h <= t).and_then(|h| {
            let brace = (t.max(h + 1)..end).find(|&i| self.text(i) == "{")?;
            let block = (h + 1..t).any(|i| self.text(i) == "{");
            let one_line = (t + 1..=brace).all(|i| !self.0[i].new_line || continues(self.text(i - 1)));
            (!block && one_line).then_some((h, brace))
        });
        Some(Statement { start: level.start, end, header })
    }
}

const MAX_DISTANCE: usize = 2;

// No candidate survives more than two edits. Keep the five diagonals
// with |i - j| <= 2 and a sentinel on each side. Adjacent transpositions
// need the row two steps back, at the same diagonal as the current cell.
fn distance(a: &[u8], b: &[u8]) -> usize {
    const LIMIT: usize = MAX_DISTANCE;
    const FAR: usize = LIMIT + 1;
    const EMPTY: [usize; 2 * LIMIT + 3] = [FAR; 2 * LIMIT + 3];
    if a.len().abs_diff(b.len()) > LIMIT {
        return FAR;
    }
    let (mut older, mut previous) = (EMPTY, EMPTY);
    for i in 0..=a.len() {
        let mut row = EMPTY;
        for j in i.saturating_sub(LIMIT)..=b.len().min(i + LIMIT) {
            let k = j + LIMIT + 1 - i;
            row[k] = if i == 0 || j == 0 {
                i + j
            } else {
                let change = usize::from(a[i - 1] != b[j - 1]);
                let mut n = (previous[k + 1] + 1).min(row[k - 1] + 1).min(previous[k] + change);
                if i > 1 && j > 1 && a[i - 1] == b[j - 2] && a[i - 2] == b[j - 1] {
                    n = n.min(older[k] + 1);
                }
                n.min(FAR)
            };
        }
        older = previous;
        previous = row;
    }
    previous[b.len() + LIMIT + 1 - a.len()]
}

pub enum Close {
    // One candidate is closest. Names::certain decides whether it is meant.
    One(String),
    Some(Vec<String>),
    None,
}

impl Close {
    pub fn hint(&self) -> Option<String> {
        match self {
            Self::One(best) => Some(format!("Did you mean '{best}'?")),
            Self::Some(all) => Some(format!("Similar names: {}", all.join(", "))),
            Self::None => None,
        }
    }

    // The closest names of two groups together.
    pub fn join(self, name: &str, other: Self) -> Self {
        match (self, other) {
            (one, Self::None) | (Self::None, one) => one,
            (a, b) => closest(name, a.names().iter().chain(b.names()).cloned()),
        }
    }

    pub fn names(&self) -> &[String] {
        match self {
            Self::One(best) => std::slice::from_ref(best),
            Self::Some(all) => all,
            Self::None => &[],
        }
    }
}

// A short name or one that differs only in its digits is a guess. x1 and x2
// are separate names far more often than one is a misspelling of the other.
pub fn closest(name: &str, candidates: impl IntoIterator<Item = String>) -> Close {
    let limit = match name.len() {
        0..=2 => return Close::None,
        3..=5 => 1,
        _ => MAX_DISTANCE,
    };
    let letters = |s: &str| s.chars().filter(|c| !c.is_ascii_digit()).collect::<String>();
    let mut found: Vec<(usize, String)> = candidates
        .into_iter()
        .filter(|c| c != name && c.len().abs_diff(name.len()) <= limit && c.len() > 2)
        .map(|c| {
            let same = c.eq_ignore_ascii_case(name);
            (if same { 0 } else { distance(name.as_bytes(), c.as_bytes()) }, c)
        })
        .filter(|(n, _)| *n <= limit)
        .collect();
    found.sort();
    found.dedup();
    match found.as_slice() {
        [] => Close::None,
        [(_, one)] if letters(one) != letters(name) || one.eq_ignore_ascii_case(name) => Close::One(one.clone()),
        [(0, one), (n, _), ..] if *n > 0 => Close::One(one.clone()),
        _ => Close::Some(found.into_iter().take(3).map(|(_, c)| c).collect()),
    }
}

// Correct a case from: 'Loan' has no case 'Shard', it has None and Shared.
// The message lists every case, also when name resolution stopped here.
pub fn case(words: &Words, names: &Names, t: usize, message: &str) -> (Option<String>, Option<Edit>) {
    let Some((head, cases)) = message.split_once("', it has ") else { return (None, None) };
    let wrong = head.rsplit('\'').next().unwrap_or("");
    let cases = cases.split(", ").flat_map(|part| part.split(" and ")).map(String::from);
    let near = closest(wrong, cases);
    let word = words.0[t..].iter().take(5).find(|w| w.text == wrong);
    let edit = names.certain(wrong, &near, |_| false).zip(word);
    (near.hint(), edit.map(|(insert, word)| Edit { pos: word.pos, remove: wrong.len(), insert }))
}

// The spelling a diagnostic refers to, as in: undefined name 'total'.
pub fn quoted(message: &str) -> Option<&str> {
    message.split('\'').nth(1)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn span(source: &str, at: &str) -> String {
        let words = Words::read(source, 0).unwrap();
        let t = words.at(source.find(at).unwrap());
        let items = words.items(source);
        let item = items.iter().rfind(|i| i.start <= t).unwrap();
        let s = words.statement(item, t).unwrap();
        source[words.pos(s.start)..words.0[s.end - 1].end()].into()
    }

    #[test]
    fn statement_boundaries() {
        let source = "fn f() {\n a = 1\n b = (2 @\n c = 3\n}\n".replace('@', "ZZ");
        assert_eq!(span(&source, "ZZ"), "b = (2 ZZ");
        let source = "fn f() {\n if a {\n  b = ZZ\n }\n c = 1\n}\n";
        assert_eq!(span(source, "ZZ"), "b = ZZ");
        let source = "fn f() {\n call(1,\n  2 ZZ,\n  3)\n c = 1\n}\n";
        assert_eq!(span(source, "ZZ"), "call(1,\n  2 ZZ,\n  3)");
        let source = "fn f() {\n x = 1 +\n  ZZ\n y = 2\n}\n";
        assert_eq!(span(source, "ZZ"), "x = 1 +\n  ZZ");
    }

    #[test]
    fn an_unclosed_brace_ends_at_the_next_declaration() {
        let source = "fn f() {\n if a {\n  b = 1\nfn g() {\n}\n";
        let items = Words::read(source, 0).unwrap().items(source);
        assert_eq!(items.len(), 2);
        assert_eq!((items[0].missing, items[1].missing), (2, 0));
    }

    #[test]
    fn a_match_arm_is_not_a_statement() {
        let source = "fn f() {\n a = 1\n match a {\n  One { b = 1 }\n  Two ZZ { c = 2 }\n }\n d = 3\n}\n";
        assert_eq!(span(source, "ZZ"), "match a {\n  One { b = 1 }\n  Two ZZ { c = 2 }\n }");
        let source = "fn f() {\n match a {\n  One {\n   b = 1\n   c = ZZ\n  }\n }\n}\n";
        assert_eq!(span(source, "ZZ"), "c = ZZ");
        // An ordinary local with that name.
        let source = "fn f() {\n match = 1\n if match == 1 {\n  b = ZZ\n }\n}\n";
        assert_eq!(span(source, "ZZ"), "b = ZZ");
    }

    #[test]
    fn constants_are_declarations() {
        let source = "const a = 1\nfn f() {\n const b = 2\n}\nenum E { A, B }\nconst c = 3\n";
        let words = Words::read(source, 0).unwrap();
        let names: Vec<_> = words.items(source).iter().map(|i| words.text(i.name).to_owned()).collect();
        assert_eq!(names, ["a", "f", "E", "c"]);
    }

    #[test]
    fn bounded_spelling_distance() {
        // Compare with the full table for every pair of short binary words.
        fn reference(a: &[u8], b: &[u8]) -> usize {
            let mut rows = [[0; 7]; 7];
            for i in 0..=a.len() {
                for j in 0..=b.len() {
                    let mut n = i + j;
                    if i != 0 && j != 0 {
                        let change = usize::from(a[i - 1] != b[j - 1]);
                        n = (rows[i - 1][j] + 1).min(rows[i][j - 1] + 1).min(rows[i - 1][j - 1] + change);
                        if i > 1 && j > 1 && a[i - 1] == b[j - 2] && a[i - 2] == b[j - 1] {
                            n = n.min(rows[i - 2][j - 2] + 1);
                        }
                    }
                    rows[i][j] = n;
                }
            }
            rows[a.len()][b.len()]
        }
        let words: Vec<_> = (1..128).map(|n| format!("{n:b}")[1..].to_string()).collect();
        for a in &words {
            for b in &words {
                let (x, y) = (a.as_bytes(), b.as_bytes());
                assert_eq!(distance(x, y), reference(x, y).min(3), "{a} and {b}");
            }
        }
        let prefix = "x".repeat(100_000);
        let target = format!("{prefix}counter");
        let choices = [target.clone(), "z".repeat(target.len())];
        assert!(matches!(closest(&format!("{prefix}conuter"), choices), Close::One(n) if n == target));
    }

    #[test]
    fn close_names() {
        let pick = |name: &str, all: &[&str]| match closest(name, all.iter().map(|s| s.to_string())) {
            Close::One(s) => s,
            Close::Some(all) => all.join("|"),
            Close::None => String::new(),
        };
        assert_eq!(pick("cuont", &["count", "total"]), "count");
        assert_eq!(pick("buffe", &["buffer", "buffet"]), "buffer|buffet");
        assert_eq!(pick("x1", &["x2"]), "");
        assert_eq!(pick("row1", &["row2"]), "row2");
        assert!(matches!(closest("row1", ["row2".to_string()]), Close::Some(_)));
        assert_eq!(pick("Total", &["total", "totals"]), "total");
        assert_eq!(pick("abc", &["xyz"]), "");
    }
}
