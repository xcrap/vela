// Fixed-width regular expression parts with byte masks for each alternative.
use super::{fail, find};
use std::io::Write;

fn plain(c: u8) -> bool {
    c.is_ascii_alphanumeric() || b"-_=: /".contains(&c)
}

struct Part {
    literal: Vec<u8>,
    table: Vec<[u64; 256]>,
}

fn term(mut s: &[u8], mut width: usize, bit: u64, table: &mut [[u64; 256]]) -> usize {
    while !s.is_empty() {
        let class = if s[0] == b'[' {
            let close = s.iter().position(|&b| b == b']').unwrap_or_else(|| fail("open class"));
            if close == 1 { fail("empty class") }
            let class = &s[1..close];
            s = &s[close + 1..];
            class
        } else {
            let atom = &s[..1];
            s = &s[1..];
            atom
        };
        let copies = if s.first() == Some(&b'{') {
            if s.len() < 3 || !(b'1'..=b'9').contains(&s[1]) || s[2] != b'}' { fail("bad repeat") }
            let n = (s[1] - b'0') as usize;
            s = &s[3..];
            n
        } else { 1 };
        if width + copies > table.len() { fail("expression too wide") }
        let mut i = 0;
        while i < class.len() {
            let lo = class[i];
            i += 1;
            let hi = if class.get(i) == Some(&b'-') {
                i += 2;
                *class.get(i - 1).unwrap_or_else(|| fail("bad range"))
            } else { lo };
            if !plain(lo) || !plain(hi) || hi < lo { fail("bad range") }
            for row in &mut table[width..width + copies] {
                for c in lo..=hi { row[c as usize] |= bit }
            }
        }
        width += copies;
    }
    width
}

impl Part {
    fn compile(s: &[u8]) -> Self {
        let literal = s.iter().copied().take_while(|&c| plain(c)).collect();
        let mut table = vec![[0; 256]; 64];
        let width = if let Some(i) = s.iter().position(|&c| c == b'(') {
            let tail = s[i + 1..].strip_suffix(b")").unwrap_or_else(|| fail("expected final group"));
            let mut width = 0;
            for (j, option) in tail.split(|&c| c == b'|').enumerate() {
                if j >= 64 || option.is_empty() { fail("bad alternative") }
                let base = term(&s[..i], 0, 1 << j, &mut table);
                let size = term(option, base, 1 << j, &mut table);
                if width != 0 && size != width { fail("alternatives differ in width") }
                width = size;
            }
            width
        } else { term(s, 0, 1, &mut table) };
        if width == 0 { fail("empty expression") }
        table.truncate(width);
        Self { literal, table }
    }

    fn next(&self, data: &[u8], mut start: usize) -> Option<usize> {
        while let Some(at) = find(data, start, &self.literal) {
            let bytes = data.get(at..at + self.table.len())?;
            let mut mask = u64::MAX;
            for i in self.literal.len()..self.table.len() {
                mask &= self.table[i][bytes[i] as usize];
                if mask == 0 { break }
            }
            if mask != 0 { return Some(at) }
            start = at + 1;
        }
        None
    }
}

pub fn select(data: &[u8], expr: &str, out: &mut impl Write) {
    let (a, b) = expr.split_once(".*").unwrap_or_else(|| fail("expected .* between two expressions"));
    let left = Part::compile(a.as_bytes());
    let right = Part::compile(b.as_bytes());
    let (mut start, mut tail) = (0, 0);
    while let Some(at) = left.next(data, start) {
        if tail < at + left.table.len() {
            let Some(hit) = right.next(data, at + left.table.len()) else { break };
            tail = hit;
        }
        let end = find(data, at, b"\n").unwrap_or(data.len());
        if tail < end {
            let begin = data[..at].iter().rposition(|&c| c == b'\n').map_or(0, |k| k + 1);
            out.write_all(&data[begin..end]).unwrap();
            out.write_all(b"\n").unwrap();
        }
        start = end + 1;
    }
}
