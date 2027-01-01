//! Print or count the lines of a file that match a pattern, with the regex
//! crate's byte API. Reads 256 KiB at a time like regex_lines.vel and asks
//! only for the earliest proof of a match on each line.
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
            out.extend_from_slice(&data[start..stop]);
            out.push(b'\n');
            if out.len() >= 65536 {
                std::io::stdout().write_all(out).unwrap();
                out.clear();
            }
        }
        at = stop + 1;
    }
    count
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let counting = args.get(3).is_some_and(|a| a == "count");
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
        total += block(&re, &data[..cut], if counting { None } else { Some(&mut out) });
        if n == 0 { break }
        data.copy_within(cut..used, 0);
        held = used - cut;
    }
    if counting { println!("{total}") } else { std::io::stdout().write_all(&out).unwrap() }
}
