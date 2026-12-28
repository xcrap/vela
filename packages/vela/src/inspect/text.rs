// Source files can come from anyone, and their text reaches terminals and
// models. Before it is printed it is cut to a length and kept on one line,
// without characters that move the cursor, reorder a line or stay invisible.

pub const NAME: usize = 100;
pub const COMMENT: usize = 240;
// Room for an enum with all of its 256 cases, if the names are short.
pub const SIGNATURE: usize = 4000;
// Longer than any path the system accepts.
pub const PATH: usize = 4096;

pub fn clean(text: &str, limit: usize) -> String {
    let mut out: String = text.chars().take(limit).map(visible).collect();
    if text.len() > limit {
        let all = text.chars().count();
        if all > limit { out += &format!("... ({all} characters)"); }
    }
    out
}

fn visible(c: char) -> char {
    match c {
        '\t' => ' ',
        // Soft hyphens, direction marks, line separators, joiners without a
        // shape and tag characters. Emoji and scripts need U+200C and U+200D.
        '\u{ad}' | '\u{61c}' | '\u{180e}' | '\u{200b}' | '\u{200e}' | '\u{200f}' | '\u{2028}'..='\u{202e}'
        | '\u{2060}'..='\u{206f}' | '\u{feff}' | '\u{fff9}'..='\u{fffb}' | '\u{e0000}'..='\u{e0fff}' => '\u{fffd}',
        c if c.is_control() => '\u{fffd}',
        c => c,
    }
}

// A string constant as a quoted literal. Escapes stay whole when it is cut.
pub fn literal(value: &str) -> String {
    let short: String = value.chars().take(COMMENT).collect();
    let mut out = clean(&crate::quote(&short), usize::MAX);
    if short.len() < value.len() { out += &format!("... ({} characters)", value.chars().count()); }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn hostile_text() {
        assert_eq!(clean("plain, tab\tand caf\u{e9}", 50), "plain, tab and caf\u{e9}");
        assert_eq!(clean("a\u{1b}[31m\r\n\u{9b}\u{202e}\u{e0041}b", 50), "a\u{fffd}[31m\u{fffd}\u{fffd}\u{fffd}\u{fffd}\u{fffd}b");
        assert_eq!(clean("\u{e9}\u{e9}\u{e9}", 3), "\u{e9}\u{e9}\u{e9}");
        assert_eq!(clean("abcdef", 3), "abc... (6 characters)");
        assert_eq!(literal("a\"\u{1b}"), r#""a\"\u001b""#);
        assert_eq!(literal(&"z".repeat(300)), format!("\"{}\"... (300 characters)", "z".repeat(240)));
    }
}
