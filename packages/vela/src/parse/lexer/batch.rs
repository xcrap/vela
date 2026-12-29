// Stage 1. Vela scans the source into plain words, which the Vela parsers
// borrow directly. Rust owns the storage and the diagnostics.
use super::super::Parser;
use super::*;

// Set in a token's first word when a line break precedes it.
const NEW_LINE: u64 = 1 << 63;

// Two words per token: the byte offset from the start of the file, with
// NEW_LINE, then the byte length. The last token is the only empty one.
pub(in super::super) struct Tokens<'a> {
    pub(in super::super) source: &'a str,
    // Added to an offset to get a position in the full import graph.
    pub(in super::super) base: Pos,
    words: Vec<u64>,
}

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
        start: usize,
        tokens: *mut u64,
        capacity: usize,
    ) -> TokenBatch;
}

pub(in super::super) fn lex_unit(source: &str, base: Pos) -> Res<Tokens<'_>> {
    // Most files need one word for every two or three bytes. Dense or very
    // large input grows the vector between calls.
    let mut words = Vec::with_capacity((source.len() / 2).min(1 << 16));
    let mut end = 0;
    loop {
        words.reserve(512);
        let used = words.len();
        let room = words.spare_capacity_mut();
        // SAFETY: the source and the spare capacity do not overlap and end is
        // within the source. The Vela scanner checks both lengths, writes the
        // words it counts and retains neither pointer.
        let batch = unsafe {
            vela_scan_batch(source.as_ptr(), source.len(), end, room.as_mut_ptr().cast(), room.len())
        };
        assert!(batch.words >= 2 && batch.words % 2 == 0 && batch.words <= room.len());
        // SAFETY: the scanner initialized exactly this many spare words.
        unsafe { words.set_len(used + batch.words) };
        let at = (words[words.len() - 2] & !NEW_LINE) as usize;
        let len = words[words.len() - 1] as usize;
        if len == 0 {
            if at != source.len() {
                return token_error(&source[at..], base + at, batch.offset);
            }
            return Ok(Tokens { source, base, words });
        }
        end = at + len;
    }
}

impl<'a> Tokens<'a> {
    // A view for the callbacks and diagnostics that still need the spelling.
    pub(in super::super) fn at(&self, index: usize) -> Token<'a> {
        let [at, len] = [self.words[index * 2], self.words[index * 2 + 1]];
        let start = (at & !NEW_LINE) as usize;
        Token {
            pos: self.base + start,
            text: &self.source[start..start + len as usize],
            new_line: at & NEW_LINE != 0,
        }
    }

    // Including the empty token at EOF.
    pub(in super::super) fn len(&self) -> usize {
        self.words.len() / 2
    }
}

// A Vela parser receives the source, the words and the current index, then
// returns the index it reached. An index counts tokens, not words.
impl<'a> Parser<'a> {
    pub(in super::super) fn source(&self) -> &'a str {
        self.tokens.source
    }

    pub(in super::super) fn words(&self) -> &[u64] {
        &self.tokens.words
    }

    pub(in super::super) fn index(&self) -> usize {
        self.index
    }

    pub(in super::super) fn seek(&mut self, index: usize) {
        assert!(index < self.tokens.len(), "token index");
        self.index = index;
    }
}
