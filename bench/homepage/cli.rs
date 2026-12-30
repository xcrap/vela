// Rust port of bench/homepage/cli.vel. Standard library only.
// Modes: filter FILE LIMIT, sum FILE, words DIR NEEDLE, count DIR NEEDLE, regex FILE PATTERN.
mod pattern;
use std::io::{BufWriter, Write};
use std::process::exit;

fn fail(message: &str) -> ! {
    eprintln!("{message}");
    exit(70)
}

fn number(s: &[u8], start: usize) -> u64 {
    let mut i = start;
    let mut v: u64 = 0;
    while i < s.len() && s[i].is_ascii_digit() {
        v = v.checked_mul(10).and_then(|v| v.checked_add((s[i] - b'0') as u64))
            .unwrap_or_else(|| fail("bad integer"));
        i += 1;
    }
    if i == start { fail("bad integer") }
    v
}

fn column(s: &[u8]) -> u64 {
    let mut i = 0;
    let mut sum: u64 = 0;
    while i < s.len() {
        for _ in 0..2 {
            while i < s.len() && s[i] != b'\t' && s[i] != b'\n' { i += 1 }
            if i >= s.len() || s[i] != b'\t' { fail("short row") }
            i += 1;
        }
        sum = sum.wrapping_add(number(s, i));
        while i < s.len() && s[i] != b'\n' { i += 1 }
        i += 1;
    }
    sum
}

fn ws(s: &[u8], mut i: usize) -> usize {
    while i < s.len() && matches!(s[i], b' ' | b'\t' | b'\n' | b'\r') { i += 1 }
    i
}

fn string_end(s: &[u8], mut i: usize) -> usize {
    // i is just after the opening quote; returns index after the closing quote.
    while i < s.len() {
        match s[i] {
            b'"' => return i + 1,
            b'\\' => i += 2,
            c if c < 0x20 => fail("control in string"),
            _ => i += 1,
        }
    }
    fail("unterminated string")
}

// Validates one JSON value starting at a non-space byte and returns its end.
fn value_end(s: &[u8], i: usize) -> usize {
    if i >= s.len() { fail("missing value") }
    match s[i] {
        b'"' => string_end(s, i + 1),
        b'{' => {
            let mut j = ws(s, i + 1);
            if j < s.len() && s[j] == b'}' { return j + 1 }
            loop {
                if j >= s.len() || s[j] != b'"' { fail("expected key") }
                j = ws(s, string_end(s, j + 1));
                if j >= s.len() || s[j] != b':' { fail("expected colon") }
                j = ws(s, value_end(s, ws(s, j + 1)));
                if j < s.len() && s[j] == b',' { j = ws(s, j + 1); continue }
                if j < s.len() && s[j] == b'}' { return j + 1 }
                fail("bad object")
            }
        }
        b'[' => {
            let mut j = ws(s, i + 1);
            if j < s.len() && s[j] == b']' { return j + 1 }
            loop {
                j = ws(s, value_end(s, j));
                if j < s.len() && s[j] == b',' { j = ws(s, j + 1); continue }
                if j < s.len() && s[j] == b']' { return j + 1 }
                fail("bad array")
            }
        }
        b't' if s[i..].starts_with(b"true") => i + 4,
        b'f' if s[i..].starts_with(b"false") => i + 5,
        b'n' if s[i..].starts_with(b"null") => i + 4,
        b'-' | b'0'..=b'9' => {
            let mut j = i + 1;
            while j < s.len() && matches!(s[j], b'0'..=b'9' | b'.' | b'e' | b'E' | b'+' | b'-') { j += 1 }
            j
        }
        _ => fail("bad value"),
    }
}

// Top-level object: records offsets of the "id" and "status" values.
fn project(s: &[u8], i: usize) -> (usize, usize, usize) {
    if s[i] != b'{' { fail("bad object") }
    let (mut id, mut status) = (0, 0);
    let mut j = ws(s, i + 1);
    if j < s.len() && s[j] == b'}' { return (j + 1, id, status) }
    loop {
        if j >= s.len() || s[j] != b'"' { fail("expected key") }
        let key_end = string_end(s, j + 1);
        let key = &s[j + 1..key_end - 1];
        j = ws(s, key_end);
        if j >= s.len() || s[j] != b':' { fail("expected colon") }
        let at = ws(s, j + 1);
        if key == b"id" { id = at } else if key == b"status" { status = at }
        j = ws(s, value_end(s, at));
        if j < s.len() && s[j] == b',' { j = ws(s, j + 1); continue }
        if j < s.len() && s[j] == b'}' { return (j + 1, id, status) }
        fail("bad object")
    }
}

fn select_rows(s: &[u8], limit: u64, out: &mut impl Write) {
    let mut i = ws(s, 0);
    if i == s.len() || s[i] != b'[' { fail("expected array") }
    i = ws(s, i + 1);
    while i < s.len() && s[i] != b']' {
        let (after, id, status) = project(s, i);
        if id == 0 || status == 0 { fail("bad object") }
        if number(s, status) >= limit { writeln!(out, "{}", number(s, id)).unwrap() }
        i = ws(s, after);
        if i >= s.len() { fail("missing close") }
        if s[i] == b',' {
            i = ws(s, i + 1);
            if i == s.len() || s[i] == b']' { fail("invalid comma") }
        } else if s[i] != b']' { fail("missing comma") }
    }
    if i >= s.len() || ws(s, i + 1) != s.len() { fail("trailing data") }
}

fn find(hay: &[u8], start: usize, needle: &[u8]) -> Option<usize> {
    if needle.is_empty() { return Some(start) }
    let first = needle[0];
    let mut i = start;
    while i + needle.len() <= hay.len() {
        match hay[i..hay.len() - needle.len() + 1].iter().position(|&b| b == first) {
            None => return None,
            Some(k) => i += k,
        }
        if &hay[i..i + needle.len()] == needle { return Some(i) }
        i += 1;
    }
    None
}

fn lines(path: &str, src: &[u8], needle: &[u8], counts: bool, out: &mut impl Write) -> u64 {
    let (mut start, mut line, mut hits) = (0usize, 1u64, 0u64);
    while start < src.len() {
        let Some(at) = find(src, start, needle) else { break };
        let stop = src[at..].iter().position(|&b| b == b'\n').map_or(src.len(), |k| at + k);
        if !counts {
            for i in start..at {
                if src[i] == b'\n' { line += 1; start = i + 1 }
            }
            out.write_all(path.as_bytes()).unwrap();
            write!(out, ":{line}:").unwrap();
            out.write_all(&src[start..stop]).unwrap();
            out.write_all(b"\n").unwrap();
        }
        hits += 1;
        start = stop + 1;
        line += 1;
    }
    hits
}

fn walk(dir: &str, names: &mut Vec<String>) {
    let mut entries: Vec<_> = std::fs::read_dir(dir).unwrap_or_else(|_| fail("read dir"))
        .map(|e| e.unwrap_or_else(|_| fail("read dir"))).collect();
    entries.sort_by_key(|e| e.file_name());
    for e in entries {
        let path = format!("{dir}/{}", e.file_name().to_string_lossy());
        let kind = e.file_type().unwrap_or_else(|_| fail("file type"));
        if kind.is_dir() { walk(&path, names) } else if kind.is_file() { names.push(path) }
    }
}

fn search(root: &str, needle: &[u8], counts: bool, out: &mut impl Write) {
    let mut names = Vec::new();
    walk(root.trim_end_matches('/'), &mut names);
    for path in names {
        let data = std::fs::read(&path).unwrap_or_else(|_| fail("read file"));
        let n = lines(&path, &data, needle, counts, out);
        if counts && n != 0 { writeln!(out, "{path}:{n}").unwrap() }
    }
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let arg = |n: usize| args.get(n).cloned().unwrap_or_default();
    let read = |p: &str| std::fs::read(p).unwrap_or_else(|_| fail("read file"));
    let stdout = std::io::stdout();
    let mut out = BufWriter::new(stdout.lock());
    match arg(1).as_str() {
        "filter" => select_rows(&read(&arg(2)), number(arg(3).as_bytes(), 0), &mut out),
        "sum" => writeln!(out, "{}", column(&read(&arg(2)))).unwrap(),
        m @ ("words" | "count") => search(&arg(2), arg(3).as_bytes(), m == "count", &mut out),
        "regex" => pattern::select(&read(&arg(2)), &arg(3), &mut out),
        _ => fail("usage: cli filter|sum|words|count|regex ..."),
    }
}
