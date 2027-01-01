//! Print or count the matching lines or the matches of a pattern in a file,
//! with the regex crate's byte API and the modes of regex_lines.vel. Reads
//! 256 KiB at a time, which was as fast as 1 MiB or faster. Lines only ask for
//! the earliest proof of a match.
use regex::bytes::{Regex, RegexBuilder};
use std::fs::File;
use std::io::{Read, Write};

fn block(re: &Regex, data: &[u8], mut out: Option<&mut Vec<u8>>) -> usize {
    let (mut at, mut count) = (0, 0);
    while at < data.len() {
        let Some(end) = re.shortest_match_at(data, at) else { break };
        // An empty match after the last LF is not on a line.
        if end == data.len() && data[end - 1] == b'\n' { break }
        let start = memchr::memrchr(b'\n', &data[at..end]).map_or(at, |n| at + n + 1);
        let stop = memchr::memchr(b'\n', &data[end..]).map_or(data.len(), |n| end + n);
        count += 1;
        if let Some(out) = out.as_deref_mut() {
            put(out, &data[start..stop]);
        }
        at = stop + 1;
    }
    count
}

fn put(out: &mut Vec<u8>, text: &[u8]) {
    out.extend_from_slice(text);
    out.push(b'\n');
    if out.len() >= 65536 {
        std::io::stdout().write_all(out).unwrap();
        out.clear();
    }
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let mode = args.get(3).map_or("", |a| a.as_str());
    let re = RegexBuilder::new(&args[2]).unicode(false).multi_line(true).build().unwrap();
    let mut file = File::open(&args[1]).unwrap();
    let mut data = vec![0; 262_144];
    let mut out = Vec::with_capacity(1 << 17);
    let (mut held, mut total) = (0, 0);
    loop {
        if held == data.len() { data.resize(held * 2, 0) }
        let n = file.read(&mut data[held..]).unwrap();
        let used = held + n;
        let cut = if n == 0 { used } else { memchr::memrchr(b'\n', &data[held..used]).map_or(0, |i| held + i + 1) };
        let text = &data[..cut];
        total += match mode {
            "count" => block(&re, text, None),
            "total" => re.find_iter(text).count(),
            "matches" => re.find_iter(text).map(|m| put(&mut out, m.as_bytes())).count(),
            _ => block(&re, text, Some(&mut out)),
        };
        if n == 0 { break }
        data.copy_within(cut..used, 0);
        held = used - cut;
    }
    if mode == "count" || mode == "total" { println!("{total}") } else { std::io::stdout().write_all(&out).unwrap() }
}
