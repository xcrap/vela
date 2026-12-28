// One source file during recovery. Exact edits change both texts. Blanking a
// bad statement changes only the working text and keeps every byte offset, so
// the ordinary parser can continue with the statements around it.
use super::spelling::{regions, Region};
use super::words::Word;
use super::Edit;
use crate::ast::Pos;
use std::collections::HashSet;
use std::path::PathBuf;

const INSERTED: u8 = 1;
const QUIET: u8 = 2;

pub struct File {
    pub path: PathBuf,
    pub shown: String,
    pub original: String,
    // Exact edits only. This is what vela fix writes.
    pub fixed: String,
    pub work: String,
    // Names assigned in blanked text. Their later uses are not new errors.
    pub lost: HashSet<String>,
    // For each working byte and the end of the file, its original offset.
    origin: Vec<Pos>,
    flags: Vec<u8>,
}

impl File {
    pub fn new(path: PathBuf, shown: String, original: String) -> Self {
        let n = original.len();
        Self {
            path,
            shown,
            fixed: original.clone(),
            work: original.clone(),
            original,
            lost: HashSet::new(),
            origin: (0..=n).collect(),
            flags: vec![0; n + 1],
        }
    }

    pub fn origin(&self, pos: Pos) -> Pos {
        self.origin[pos.min(self.origin.len() - 1)]
    }

    // Every exact edit passes here before it is offered. A line that recovery
    // has blanked or repaired is no longer the author's text, so nothing may
    // be copied from it or removed with it. A comment has to survive.
    pub fn accept(&self, edit: Edit) -> Option<Edit> {
        let to = edit.pos + edit.remove;
        let old = self.work.get(edit.pos..to)?;
        let lines = self.line(edit.pos).0..self.line(edit.pos.max(to.saturating_sub(1))).1;
        if self.work.as_bytes()[lines.clone()] != self.fixed.as_bytes()[lines] {
            return None;
        }
        let comments = regions(old).filter(|(kind, from, _)| *kind == Region::Line || *kind == Region::Block && *from > 0);
        if comments.into_iter().any(|(_, from, to)| !edit.insert.contains(old[from..to].trim_end())) {
            return None;
        }
        // An inserted line ends like the one it follows.
        let end = self.work[edit.pos..].find('\n').map(|n| edit.pos + n).or(self.work.find('\n'));
        let windows = end.is_some_and(|n| self.work[..n].ends_with('\r'));
        let mut insert = edit.insert.replace("\r\n", "\n");
        if windows {
            insert = insert.replace('\n', "\r\n");
        }
        Some(Edit { insert, ..edit })
    }

    // Express an edit in original offsets. Text that an earlier edit has
    // inserted or removed cannot be described there.
    pub fn original_edit(&self, edit: &Edit) -> Option<Edit> {
        let (from, to) = (edit.pos, edit.pos + edit.remove);
        let span = self.origin.get(from..to.max(from + 1))?;
        let whole = span.windows(2).all(|w| w[1] == w[0] + 1);
        let fresh = self.flags[from..to.max(from + 1)].iter().all(|f| f & INSERTED == 0);
        (whole && fresh && self.fixed.is_char_boundary(from) && self.fixed.is_char_boundary(to))
            .then(|| Edit { pos: span[0], ..edit.clone() })
    }

    // All positions refer to the text before the first of these edits.
    pub fn apply(&mut self, mut edits: Vec<Edit>) {
        if edits.is_empty() {
            return;
        }
        edits.sort_by_key(|e| e.pos);
        let mut next = Self::new(PathBuf::new(), String::new(), String::new());
        (next.origin, next.flags) = (Vec::new(), Vec::new());
        let mut from = 0;
        for edit in &edits {
            debug_assert!(edit.pos >= from);
            next.copy(self, from..edit.pos);
            next.fixed += &edit.insert;
            next.work += &edit.insert;
            next.origin.extend(edit.insert.bytes().map(|_| self.origin[edit.pos]));
            next.flags.extend(edit.insert.bytes().map(|_| INSERTED));
            from = edit.pos + edit.remove;
        }
        next.copy(self, from..self.work.len());
        next.origin.push(self.origin[self.work.len()]);
        next.flags.push(self.flags[self.work.len()]);
        (self.fixed, self.work, self.origin, self.flags) = (next.fixed, next.work, next.origin, next.flags);
    }

    fn copy(&mut self, from: &Self, span: std::ops::Range<Pos>) {
        self.fixed += &from.fixed[span.clone()];
        self.work += &from.work[span.clone()];
        self.origin.extend(&from.origin[span.clone()]);
        self.flags.extend(&from.flags[span]);
    }

    pub fn quiet(&self, from: Pos, to: Pos) -> bool {
        let from = from.min(self.flags.len() - 1);
        let to = to.clamp(from + 1, self.flags.len());
        self.flags[from..to].iter().any(|f| f & QUIET != 0)
    }

    pub fn hush(&mut self, from: Pos, to: Pos) {
        let n = self.flags.len();
        for flag in &mut self.flags[from.min(n)..to.min(n)] {
            *flag |= QUIET;
        }
    }

    // Line breaks stay, since they end the statement before them. Returns
    // false if nothing was left to blank.
    pub fn blank(&mut self, from: Pos, to: Pos, instead: &str) -> bool {
        let to = to.min(self.work.len());
        let changed = self.erase(from, to, instead);
        self.hush(from, to);
        changed
    }

    // Blank text without hiding later errors beside it, as for a comment.
    pub fn erase(&mut self, from: Pos, to: Pos, instead: &str) -> bool {
        let old = &self.work[from..to];
        let mut text: String = old.bytes().map(|b| if b == b'\n' { '\n' } else { ' ' }).collect();
        if instead.len() <= text.len() && !text[..instead.len()].contains('\n') {
            text.replace_range(..instead.len(), instead);
        }
        let changed = text != old;
        self.work.replace_range(from..to, &text);
        changed
    }

    // Open a body whose brace is missing in the space before its first word.
    pub fn open(&mut self, first: &Word) -> bool {
        let space = first.pos.checked_sub(1).filter(|&i| self.work.as_bytes()[i].is_ascii_whitespace());
        let Some(at) = space else { return false };
        self.work.replace_range(at..at + 1, "{");
        true
    }

    // Close a body whose brace is missing in the space after its last word.
    pub fn close(&mut self, last: &Word, braces: usize) -> bool {
        let from = last.end();
        let blank = self.work[from..].bytes().take_while(u8::is_ascii_whitespace).count();
        if blank < braces {
            return false;
        }
        self.work.replace_range(from..from + braces, &"}".repeat(braces));
        true
    }

    // Names a blanked range may have declared, even if its = is missing.
    pub fn lose(&mut self, words: &[Word]) {
        for (i, w) in words.iter().enumerate() {
            let after = words.get(i + 1);
            let next = after.map_or("", |w| w.text.as_str());
            let bare = i == 0 && after.is_some() && !matches!(next, "(" | "[" | "." | "!");
            if w.is_name() && (bare || matches!(next, "=" | ":" | "in" | "of" | ",")) || i > 0 && words[i - 1].text == "fn" {
                self.lost.insert(w.text.clone());
            }
        }
    }

    // For each line of the fixed text, the original line it copies.
    pub fn unchanged_lines(&self) -> Vec<Option<usize>> {
        let mut starts = vec![0];
        starts.extend(self.original.match_indices('\n').map(|(i, _)| i + 1));
        let mut lines = Vec::new();
        let mut from = 0;
        for text in self.fixed.split_inclusive('\n') {
            let to = from + text.len();
            let origin = self.origin[from];
            let whole = self.flags[from..to].iter().all(|f| f & INSERTED == 0)
                && self.origin[from..to].windows(2).all(|w| w[1] == w[0] + 1)
                && self.original[origin..].split_inclusive('\n').next() == Some(text);
            lines.push(starts.binary_search(&origin).ok().filter(|_| whole));
            from = to;
        }
        lines
    }

    pub fn line(&self, pos: Pos) -> (Pos, Pos) {
        let bytes = self.work.as_bytes();
        let start = bytes[..pos].iter().rposition(|&b| b == b'\n').map_or(0, |i| i + 1);
        let end = bytes[pos..].iter().position(|&b| b == b'\n').map_or(bytes.len(), |i| pos + i);
        (start, end)
    }
}

#[test]
fn edits_keep_original_offsets() {
    let mut file = File::new(PathBuf::new(), String::new(), "let a = 1\nb += é\n".into());
    file.apply(vec![Edit { pos: 0, remove: 4, insert: String::new() }]);
    assert_eq!((file.origin(0), file.origin(6)), (4, 10));
    let edit = Edit { pos: 8, remove: 2, insert: "= b +".into() };
    assert_eq!(file.original_edit(&edit).unwrap().pos, 12);
    file.apply(vec![edit]);
    assert_eq!(file.fixed, "a = 1\nb = b + é\n");
    // Neither inserted text nor half a character has an original range.
    assert!(file.original_edit(&Edit { pos: 9, remove: 1, insert: String::new() }).is_none());
    assert!(file.original_edit(&Edit { pos: 14, remove: 1, insert: String::new() }).is_none());
    assert!(file.blank(6, file.work.len(), ""));
    assert_eq!(file.work, "a = 1\n          \n");
    assert_eq!(file.work.len(), file.fixed.len());
    assert!(file.quiet(7, 8) && !file.quiet(0, 5));
}

#[test]
fn edits_keep_the_text_of_the_author() {
    let mut file = File::new(PathBuf::new(), String::new(), "a = é; b = 1\r\nc // why\r\nd\r\n".into());
    let edit = |pos, remove, insert: &str| Edit { pos, remove, insert: insert.into() };
    assert_eq!(file.accept(edit(6, 2, "\n")).unwrap().insert, "\r\n");
    assert!(file.accept(edit(15, 11, "c ")).is_none());
    assert!(file.accept(edit(15, 11, "x // why\n")).is_some());
    assert!(file.blank(4, 6, ""));
    // The whole line is damaged, and the next one is not.
    assert!(file.accept(edit(0, 1, "x")).is_none());
    assert!(file.accept(edit(15, 1, "x")).is_some());
    file.apply(vec![edit(25, 1, "e"), edit(15, 1, "")]);
    assert_eq!(file.fixed, "a = é; b = 1\r\n // why\r\ne\r\n");
    assert_eq!((file.origin(15), file.origin(24)), (16, 25));
}
