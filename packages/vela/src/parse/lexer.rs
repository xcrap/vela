// Each token borrows its spelling from the input.
use crate::ast::*;

#[repr(C)]
struct Trivia {
    len: usize,
    line_break: usize,
}

extern "C" {
    fn vela_scan_trivia(ptr: *const u8, len: usize) -> Trivia;
    pub(super) fn vela_scan_word(ptr: *const u8, len: usize) -> usize;
}

#[derive(Clone, Copy, Debug)]
pub(super) struct Token<'a> {
    pub(super) pos: Pos,
    pub(super) text: &'a str,
    pub(super) new_line: bool,
}

pub(super) fn lex(source: &str) -> Res<Vec<Token<'_>>> {
    let mut tokens = Vec::new();
    let mut end = 0;
    loop {
        let bytes = &source.as_bytes()[end..];
        // SAFETY: scan.s reads at most len bytes, retains no pointers and returns at
        // an ASCII delimiter or EOF, including when a comment contains UTF-8.
        let skip = unsafe { vela_scan_trivia(bytes.as_ptr(), bytes.len()) };
        let pos = end + skip.len;
        let rest = &source[pos..];
        let b = rest.as_bytes();
        let new_line = skip.line_break != 0;
        let Some(&first) = b.first() else {
            tokens.push(Token {
                pos,
                text: "",
                new_line,
            });
            return Ok(tokens);
        };
        let size = match first {
            b'0'..=b'9' => number_len(b),
            b'a'..=b'z' | b'A'..=b'Z' | b'_' => {
                // SAFETY: same bounded slice contract. A word contains only ASCII.
                unsafe { vela_scan_word(b.as_ptr(), b.len()) }
            }
            b'"' | b'\'' => {
                let mut escaped = false;
                let mut i = 1;
                loop {
                    match b.get(i) {
                        None | Some(b'\n' | b'\r') => {
                            if first == b'\'' {
                                return err(
                                    pos,
                                    "unterminated_byte",
                                    "Close this byte literal with a single quote on the same line",
                                );
                            }
                            return err(
                                pos,
                                "unterminated_string",
                                "Expected a closing quote before the end of the line",
                            );
                        }
                        Some(0) => {
                            if first == b'\'' {
                                return err(pos + i, "invalid_byte", r"Use '\0' for a zero byte");
                            }
                            return err(pos + i, "invalid_string", "NUL is not allowed in a string");
                        }
                        Some(&c) if c == first && !escaped => break i + 1,
                        Some(c) => escaped = !escaped && *c == b'\\',
                    }
                    i += 1;
                }
            }
            b';' => {
                return err(
                    pos,
                    "unexpected_semicolon",
                    "Use a newline between statements",
                )
            }
            _ if matches!(
                b.get(..2),
                Some(b"->" | b".." | b"==" | b"!=" | b"<=" | b">=" | b"<<" | b">>" | b"&&" | b"||")
            ) =>
            {
                2
            }
            _ if b"()[]{}.,:~!+-*/%&|^<>=?".contains(&first) => 1,
            _ => {
                return err(
                    pos,
                    "invalid_character",
                    format!("Unexpected character {:?}", rest.chars().next().unwrap()),
                )
            }
        };
        end = pos + size;
        tokens.push(Token {
            pos,
            text: &rest[..size],
            new_line,
        });
    }
}

// A byte literal is an integer spelling. It can name all 256 bytes without
// introducing a non-UTF-8 sequence or an embedded NUL into a Vela string.
pub(super) fn byte(token: Token<'_>) -> Res<u8> {
    let payload = &token.text.as_bytes()[1..token.text.len() - 1];
    match payload {
        [b'\\', b'n'] => Ok(b'\n'),
        [b'\\', b'r'] => Ok(b'\r'),
        [b'\\', b't'] => Ok(b'\t'),
        [b'\\', b'0'] => Ok(0),
        [b'\\', c @ (b'\'' | b'"' | b'\\')] => Ok(*c),
        [b'\\', b'x', high, low] if high.is_ascii_hexdigit() && low.is_ascii_hexdigit() => {
            let digit = |n: u8| (n as char).to_digit(16).unwrap() as u8;
            Ok(digit(*high) * 16 + digit(*low))
        }
        [b'\\', b'x', ..] => err(
            token.pos + 1,
            "invalid_escape",
            r"Use exactly two hexadecimal digits in a byte escape, e.g. '\xFF'",
        ),
        [b'\\', ..] => err(token.pos + 1, "invalid_escape", "Unknown byte escape"),
        [c @ b' '..=b'~'] => Ok(*c),
        _ => err(
            token.pos,
            "invalid_byte",
            r"Use one printable ASCII character or a byte escape, e.g. 'A' or '\xFF'",
        ),
    }
}

pub(super) fn string(token: Token<'_>) -> Res<String> {
    let mut chars = token.text[1..token.text.len() - 1].char_indices();
    let mut text = String::new();
    while let Some((i, c)) = chars.next() {
        let c = if c != '\\' {
            c
        } else {
            match chars.next() {
                Some((_, 'n')) => '\n',
                Some((_, 't')) => '\t',
                Some((_, 'r')) => '\r',
                Some((_, '\\')) => '\\',
                Some((_, '"')) => '"',
                _ => return err(token.pos + 1 + i, "invalid_escape", "Unknown string escape"),
            }
        };
        text.push(c);
    }
    Ok(text)
}

// A decimal dot must be followed by a digit. In particular 0..n still
// tokenizes as an integer, a range operator, and a name.
fn number_len(input: &[u8]) -> usize {
    let mut end = 0;
    let digits = |end: &mut usize| {
        while matches!(input.get(*end), Some(b'0'..=b'9' | b'_')) {
            *end += 1;
        }
    };
    digits(&mut end);
    if input.get(end) == Some(&b'.') && input.get(end + 1).is_some_and(u8::is_ascii_digit) {
        end += 1;
        digits(&mut end);
    }
    if matches!(input.get(end), Some(b'e' | b'E')) {
        end += 1;
        if matches!(input.get(end), Some(b'+' | b'-')) {
            end += 1;
        }
    }
    // Keep trailing letters (including hexadecimal digits) in this token.
    // The parser can then reject a malformed literal at its start.
    let suffix = &input[end..];
    // SAFETY: the scanner is bounded by the remaining length, even at EOF.
    end + unsafe { vela_scan_word(suffix.as_ptr(), suffix.len()) }
}

pub(super) fn number(t: Token<'_>) -> Res<E> {
    let (radix, digits) = match t
        .text
        .strip_prefix("0x")
        .or_else(|| t.text.strip_prefix("0X"))
    {
        Some(hex) => (16, hex),
        None if t.text.contains(['.', 'e', 'E']) => {
            let digits = t.text.as_bytes();
            for (i, &ch) in digits.iter().enumerate() {
                if ch == b'_'
                    && (i == 0
                        || !digits[i - 1].is_ascii_digit()
                        || !digits.get(i + 1).is_some_and(u8::is_ascii_digit))
                {
                    return err(
                        t.pos,
                        "invalid_float",
                        "Use '_' only between decimal digits",
                    );
                }
            }
            let Ok(value) = t.text.replace('_', "").parse::<f64>() else {
                return err(
                    t.pos,
                    "invalid_float",
                    "Expected a decimal number, e.g. 1.5e-2",
                );
            };
            if !value.is_finite() {
                return err(
                    t.pos,
                    "float_overflow",
                    "Literal exceeds the finite f64 range",
                );
            }
            return Ok(E::Float(value));
        }
        None => (10, t.text),
    };
    let mut value = 0u64;
    let mut after_digit = false;
    for ch in digits.chars() {
        if ch == '_' && after_digit {
            after_digit = false;
            continue;
        }
        let Some(d) = ch.to_digit(radix) else {
            return err(
                t.pos,
                "invalid_integer",
                format!("Invalid base-{radix} integer"),
            );
        };
        after_digit = true;
        value = value
            .checked_mul(radix.into())
            .and_then(|v| v.checked_add(d.into()))
            .ok_or_else(|| Error {
                pos: t.pos,
                code: "integer_overflow",
                message: "Literal exceeds the u64 maximum".into(),
            })?;
    }
    if !after_digit {
        return err(t.pos, "invalid_integer", "Expected an integer digit");
    }
    Ok(E::Num(value))
}
