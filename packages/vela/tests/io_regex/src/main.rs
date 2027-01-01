//! Answers the cases of io_regex.py with the Rust regex crate. Each case is a
//! pattern, a text and a list of offsets, all with little-endian lengths.
use regex::bytes::{Regex, RegexBuilder};
use std::io::Write;

fn field<'a>(data: &'a [u8], at: &mut usize) -> &'a [u8] {
    let size = u32::from_le_bytes(data[*at..*at + 4].try_into().unwrap()) as usize;
    *at += 4 + size;
    &data[*at - size..*at]
}

fn lines(re: &Regex, text: &[u8], out: &mut Vec<u8>) {
    let (mut start, mut count) = (0, 0);
    let mut list = Vec::new();
    while start < text.len() {
        let end = text[start..].iter().position(|&b| b == b'\n').map_or(text.len(), |n| start + n);
        if re.is_match(&text[start..end]) {
            count += 1;
            write!(list, " {start}-{end}").unwrap();
        }
        start = end + 1;
    }
    write!(out, " lines {count}").unwrap();
    out.extend(list);
}

fn main() {
    let input = std::fs::read(std::env::args().nth(1).unwrap()).unwrap();
    let (mut at, mut out) = (0, Vec::new());
    while at < input.len() {
        let pattern = std::str::from_utf8(field(&input, &mut at)).unwrap();
        let text = field(&input, &mut at);
        let starts = field(&input, &mut at);
        match RegexBuilder::new(pattern).unicode(false).size_limit(1 << 28).dfa_size_limit(1 << 28).build() {
            Err(_) => out.extend(b"invalid"),
            Ok(re) => {
                write!(out, "count {}", re.find_iter(text).count()).unwrap();
                for start in starts.chunks(4) {
                    let start = u32::from_le_bytes(start.try_into().unwrap()) as usize;
                    match re.find_at(text, start) {
                        Some(m) => write!(out, " {}-{}", m.start(), m.end()).unwrap(),
                        None => out.extend(b" none"),
                    }
                }
                lines(&re, text, &mut out);
            }
        }
        out.push(b'\n');
    }
    std::io::stdout().write_all(&out).unwrap();
}
