// Stage 1. Vela decodes literals while it parses. Rust converts decimal
// literals to binary64 and uses the same decoders to explain a bad one.
use super::{float, Token};
use crate::ast::*;

#[repr(C)]
struct Literal {
    value: u64,
    status: u64,
}

extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_parse_number")]
    fn vela_parse_number(ptr: *const u8, len: usize) -> Literal;
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_parse_byte")]
    fn vela_parse_byte(ptr: *const u8, len: usize) -> Literal;
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_parse_string")]
    fn vela_parse_string(ptr: *const u8, len: usize, out: *mut u8, capacity: usize) -> Literal;
}

pub(in super::super) fn number(t: Token<'_>) -> Res<E<'static>> {
    // SAFETY: the decoder borrows exactly the bytes in the token for this call.
    let parsed = unsafe { vela_parse_number(t.text.as_ptr(), t.text.len()) };
    match parsed.status {
        0 => Ok(E::Num(parsed.value)),
        1 => float(t),
        2 => err(
            t.pos,
            "invalid_float",
            "Use '_' only between decimal digits",
        ),
        3 => err(
            t.pos,
            "invalid_integer",
            format!("Invalid base-{} integer", parsed.value),
        ),
        4 => err(t.pos, "invalid_integer", "Expected an integer digit"),
        5 => err(t.pos, "integer_overflow", "Literal exceeds the u64 maximum"),
        _ => unreachable!("unknown number status"),
    }
}

pub(in super::super) fn byte(t: Token<'_>) -> Res<u8> {
    let payload = &t.text.as_bytes()[1..t.text.len() - 1];
    // SAFETY: the payload stays borrowed until the decoder returns.
    let parsed = unsafe { vela_parse_byte(payload.as_ptr(), payload.len()) };
    match parsed.status {
        0 => Ok(parsed.value as u8),
        1 => err(
            t.pos + 1,
            "invalid_escape",
            r"Use exactly two hexadecimal digits in a byte escape, e.g. '\xFF'",
        ),
        2 => err(t.pos + 1, "invalid_escape", "Unknown byte escape"),
        3 => err(
            t.pos,
            "invalid_byte",
            r"Use one printable ASCII character or a byte escape, e.g. 'A' or '\xFF'",
        ),
        _ => unreachable!("unknown byte status"),
    }
}

pub(in super::super) fn string(t: Token<'_>) -> Res<String> {
    let payload = &t.text.as_bytes()[1..t.text.len() - 1];
    let mut text = Vec::with_capacity(payload.len());
    // SAFETY: the token and the output do not overlap. Vela checks both
    // lengths, retains no references and never writes more than it reads.
    let parsed = unsafe {
        vela_parse_string(payload.as_ptr(), payload.len(), text.as_mut_ptr(), text.capacity())
    };
    if parsed.status != 0 {
        return err(
            t.pos + 1 + parsed.value as usize,
            "invalid_escape",
            "Unknown string escape",
        );
    }
    assert!(parsed.value as usize <= text.capacity());
    // SAFETY: the decoder wrote exactly this many bytes.
    unsafe { text.set_len(parsed.value as usize) };
    Ok(String::from_utf8(text).expect("decoded escapes preserve UTF-8"))
}
