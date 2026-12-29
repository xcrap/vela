// Each token borrows its spelling from the input.
use crate::ast::*;

#[cfg(vela_bootstrap)]
mod batch;
#[cfg(vela_bootstrap)]
pub(super) use batch::{lex_unit, Tokens};

#[cfg(not(vela_bootstrap))]
#[repr(C)]
struct Trivia {
    len: usize,
    line_break: usize,
}

extern "C" {
    #[cfg(not(vela_bootstrap))]
    fn vela_scan_trivia(ptr: *const u8, len: usize) -> Trivia;
    #[cfg(any(not(vela_bootstrap), test))]
    #[cfg_attr(
        all(target_os = "linux", vela_bootstrap),
        link_name = "vx_user.vela_scan_word"
    )]
    pub(super) fn vela_scan_word(ptr: *const u8, len: usize) -> usize;
}

#[derive(Clone, Copy, Debug)]
pub(super) struct Token<'a> {
    pub(super) pos: Pos,
    pub(super) text: &'a str,
    pub(super) new_line: bool,
}

#[cfg(all(test, vela_bootstrap))]
pub(super) fn lex(source: &str) -> Res<Vec<Token<'_>>> {
    let tokens = lex_unit(source, 0)?;
    Ok((0..tokens.len()).map(|i| tokens.at(i)).collect())
}

// Both hosts read a token by its index. Stage 1 creates it on demand from
// the words that its Vela modules borrow.
#[cfg(not(vela_bootstrap))]
pub(super) struct Tokens<'a>(Vec<Token<'a>>);

#[cfg(not(vela_bootstrap))]
impl<'a> Tokens<'a> {
    pub(super) fn at(&self, index: usize) -> Token<'a> {
        self.0[index]
    }

    // Including the empty token at EOF.
    pub(super) fn len(&self) -> usize {
        self.0.len()
    }
}

// Offsets are unique across the full import graph, so add the file's base
// to every token and to a lexer error.
#[cfg(not(vela_bootstrap))]
pub(super) fn lex_unit(source: &str, base: Pos) -> Res<Tokens<'_>> {
    let mut tokens = lex(source).map_err(|mut e| {
        e.pos += base;
        e
    })?;
    for token in &mut tokens {
        token.pos += base;
    }
    Ok(Tokens(tokens))
}

#[cfg(not(vela_bootstrap))]
pub(super) fn lex(source: &str) -> Res<Vec<Token<'_>>> {
    let mut tokens = Vec::with_capacity((source.len() / 4).min(16384));
    let mut end = 0;
    loop {
        let bytes = &source.as_bytes()[end..];
        // SAFETY: both scanners read at most len bytes, retain no pointers and return at
        // an ASCII delimiter or EOF, including when a comment contains UTF-8.
        let skip = unsafe { vela_scan_trivia(bytes.as_ptr(), bytes.len()) };
        let pos = end + skip.len;
        let rest = &source[pos..];
        let b = rest.as_bytes();
        let new_line = skip.line_break != 0;
        if b.is_empty() {
            tokens.push(Token {
                pos,
                text: "",
                new_line,
            });
            return Ok(tokens);
        }
        let size = match token_len(b) {
            Ok(size) => size,
            Err(offset) => return token_error(rest, pos, offset),
        };
        end = pos + size;
        tokens.push(Token {
            pos,
            text: &rest[..size],
            new_line,
        });
    }
}

#[cold]
fn token_error<T>(rest: &str, pos: Pos, offset: usize) -> Res<T> {
    match rest.as_bytes()[0] {
        b'\'' if offset > 0 => err(pos + offset, "invalid_byte", r"Use '\0' for a zero byte"),
        b'"' if offset > 0 => err(
            pos + offset,
            "invalid_string",
            "NUL is not allowed in a string",
        ),
        b'\'' => err(
            pos,
            "unterminated_byte",
            "Close this byte literal with a single quote on the same line",
        ),
        b'"' => err(
            pos,
            "unterminated_string",
            "Expected a closing quote before the end of the line",
        ),
        b';' => err(
            pos,
            "unexpected_semicolon",
            "Use a newline between statements",
        ),
        _ => err(
            pos,
            "invalid_character",
            format!("Unexpected character {:?}", rest.chars().next().unwrap()),
        ),
    }
}

// The seed receives nonempty input after trivia. Return either the
// length of the token or the offset of the offending byte.
#[cfg(not(vela_bootstrap))]
fn token_len(input: &[u8]) -> Result<usize, usize> {
    match input[0] {
        b'0'..=b'9' => Ok(number_len(input)),
        b'a'..=b'z' | b'A'..=b'Z' | b'_' => {
            // SAFETY: the scanner is bounded by the slice. A word is ASCII.
            Ok(unsafe { vela_scan_word(input.as_ptr(), input.len()) })
        }
        quote @ (b'"' | b'\'') => {
            let mut escaped = false;
            for (i, &ch) in input.iter().enumerate().skip(1) {
                match ch {
                    b'\n' | b'\r' => return Err(0),
                    0 => return Err(i),
                    _ if ch == quote && !escaped => return Ok(i + 1),
                    _ => escaped = !escaped && ch == b'\\',
                }
            }
            Err(0)
        }
        _ if matches!(
            input.get(..2),
            Some(b"->" | b".." | b"==" | b"!=" | b"<=" | b">=" | b"<<" | b">>" | b"&&" | b"||")
        ) =>
        {
            Ok(2)
        }
        ch if b"()[]{}.,:~!+-*/%&|^<>=?".contains(&ch) => Ok(1),
        _ => Err(0),
    }
}

#[cfg(vela_bootstrap)]
mod literals;
#[cfg(vela_bootstrap)]
pub(super) use literals::{byte, number, string};

// A byte literal is an integer spelling. It can name all 256 bytes without
// introducing a non-UTF-8 sequence or an embedded NUL into a Vela string.
#[cfg(not(vela_bootstrap))]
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

#[cfg(not(vela_bootstrap))]
pub(super) fn string(token: Token<'_>) -> Res<String> {
    let payload = &token.text[1..token.text.len() - 1];
    if !payload.contains('\\') {
        return Ok(payload.to_owned());
    }
    let mut chars = payload.char_indices();
    let mut text = String::with_capacity(payload.len());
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
#[cfg(not(vela_bootstrap))]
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

#[cfg(not(vela_bootstrap))]
pub(super) fn number(t: Token<'_>) -> Res<E<'static>> {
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
            return float(t);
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

fn float(t: Token<'_>) -> Res<E<'static>> {
    let cleaned;
    let raw = if t.text.contains('_') {
        cleaned = t.text.replace('_', "");
        &cleaned
    } else {
        t.text
    };
    let Ok(value) = raw.parse::<f64>() else {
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
    Ok(E::Float(value))
}
