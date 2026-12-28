// Stage 1. Vela owns literal decoding. Rust owns token storage, diagnostic
// positions, and the final decimal-to-binary64 conversion.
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
    fn vela_parse_string(ptr: *mut u8, len: usize) -> Literal;
}

pub(in super::super) fn number(t: Token<'_>) -> Res<E> {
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
    let mut payload = t.text.as_bytes()[1..t.text.len() - 1].to_vec();
    // SAFETY: Vela exclusively borrows this buffer, compacts it in place,
    // and retains no references. The source token remains unchanged.
    let parsed = unsafe { vela_parse_string(payload.as_mut_ptr(), payload.len()) };
    if parsed.status != 0 {
        return err(
            t.pos + 1 + parsed.value as usize,
            "invalid_escape",
            "Unknown string escape",
        );
    }
    payload.truncate(parsed.value as usize);
    Ok(String::from_utf8(payload).expect("decoded escapes preserve UTF-8"))
}
