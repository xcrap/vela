// Constants, enums and match arms. Stage 1 drives the same grammar from
// bootstrap/names.vel. Both hosts share the token test and the diagnostics.
use super::*;

pub(super) const DECLARATION: &str = "fn, struct, enum or const";
pub(super) const NEWLINE: &str = "a newline after the constant";
pub(super) const SEPARATOR: &str = "a comma, newline or '}' after the case";
pub(super) const ARM_END: &str = "a newline or '}' after the match arm";
pub(super) const LAST_ARM: &str = "'}' after the else arm";

#[cfg(not(vela_bootstrap))]
#[path = "names_seed.rs"]
mod seed;

impl Parser<'_> {
    // The first byte of a later token, plus 256 when it starts a line.
    // Zero is the end of the file.
    pub(super) fn lead(&self, distance: usize) -> usize {
        self.tokens.get(self.index + distance).map_or(0, |t| {
            t.text.as_bytes().first().map_or(0, |&b| usize::from(b) | usize::from(t.new_line) << 8)
        })
    }

    // Someone used to other languages tries a local const first. The word
    // itself parses as a name, so only the text after it is unexpected.
    pub(super) fn trailing<T>(&self) -> Res<T> {
        let last = self.tokens[self.index - 1];
        if matches!(last.text, "const" | "enum") {
            return err(last.pos, "declaration_scope", format!("declare {} outside functions", last.text));
        }
        self.expected("a newline or '}' after the statement")
    }

    pub(super) fn reserved_name<T>(&self) -> Res<T> {
        err(self.peek().pos, "reserved_field", "'len' is reserved for byte lengths")
    }

    pub(super) fn qualified_arm<T>(&self) -> Res<T> {
        err(self.peek().pos, "match_case", "name the case alone, without the enum")
    }
}
