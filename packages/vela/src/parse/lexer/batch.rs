// Stage 1. Vela walks the bounded input and records complete token spans.
// Rust keeps the borrowed strings and attaches module-relative offsets.
use super::*;

#[repr(C)]
struct TokenBatch {
    words: usize,
    offset: usize,
}

extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_scan_batch")]
    fn vela_scan_batch(
        source: *const u8,
        len: usize,
        spans: *mut usize,
        capacity: usize,
    ) -> TokenBatch;
}

pub(in super::super) fn lex_unit(source: &str, base: Pos) -> Res<Vec<Token<'_>>> {
    let mut spans = [0usize; 512];
    let mut tokens = Vec::with_capacity((source.len() / 4).min(16384));
    let mut end = 0;
    loop {
        let start = end;
        let input = &source.as_bytes()[start..];
        // SAFETY: the source and scratch slices do not overlap. The Vela
        // scanner checks both lengths and retains neither pointer.
        let batch = unsafe {
            vela_scan_batch(input.as_ptr(), input.len(), spans.as_mut_ptr(), spans.len())
        };
        assert!(batch.words >= 2 && batch.words % 2 == 0);
        let pairs = spans[..batch.words].chunks_exact(2);
        tokens.reserve(pairs.len());
        for pair in pairs {
            let at = start + (pair[0] >> 1);
            let pos = base + at;
            let new_line = pair[0] & 1 != 0;
            let length = pair[1];
            if length == 0 {
                if at != source.len() {
                    return token_error(&source[at..], pos, batch.offset);
                }
                tokens.push(Token {
                    pos,
                    new_line,
                    text: "",
                });
                return Ok(tokens);
            }
            end = at + length;
            tokens.push(Token {
                pos,
                new_line,
                text: &source[at..end],
            });
        }
    }
}
