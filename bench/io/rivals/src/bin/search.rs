//! search lines|count FILE NEEDLE, or search regex|regexcount FILE PATTERN.
use io_rivals::{decimal, finish, map};
use memchr::{memchr, memmem, memrchr};
use regex::bytes::RegexBuilder;
use std::path::Path;

/// Call `hit` with each line that holds a match, stopping the scan at its end.
fn each(data: &[u8], find: impl Fn(&[u8], usize) -> Option<usize>, mut hit: impl FnMut(&[u8])) {
    let mut from = 0;
    while let Some(at) = find(data, from) {
        let start = memrchr(b'\n', &data[from..at]).map_or(from, |i| from + i + 1);
        let end = memchr(b'\n', &data[at..]).map_or(data.len(), |i| at + i);
        hit(&data[start..end]);
        from = end + 1;
        if from >= data.len() {
            break;
        }
    }
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args: Vec<String> = std::env::args().collect();
    let data = map(Path::new(&args[2]))?;
    let mut out = Vec::with_capacity(1 << 20);
    let mut count = 0;
    let lines = |out: &mut Vec<u8>, line: &[u8]| {
        out.extend_from_slice(line);
        out.push(b'\n');
    };
    if args[1].starts_with("regex") {
        // Like a line-oriented grep: `.` stops at the end of a line.
        let pattern = RegexBuilder::new(&args[3]).unicode(false).build()?;
        let find = |d: &[u8], from: usize| pattern.find_at(d, from).map(|m| m.start());
        each(&data, find, |line| if args[1] == "regexcount" { count += 1 } else { lines(&mut out, line) });
    } else {
        let finder = memmem::Finder::new(args[3].as_bytes());
        let find = |d: &[u8], from: usize| finder.find(&d[from..]).map(|i| from + i);
        each(&data, find, |line| if args[1] == "count" { count += 1 } else { lines(&mut out, line) });
    }
    if args[1].ends_with("count") {
        decimal(&mut out, count);
        out.push(b'\n');
    }
    Ok(finish(&out)?)
}
