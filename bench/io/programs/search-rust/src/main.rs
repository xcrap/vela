// The Rust rival of search.vel. The searcher is the memchr crate, which is
// what ripgrep and the regex crate use, or the standard library ("std").
use memchr::{memchr, memmem};
use std::env::args;

type Total = (u64, u64);

fn every(data: &[u8], needle: &[u8]) -> Total {
    let mut t = (0, 0);
    for at in memmem::Finder::new(needle).find_iter(data) {
        t = (t.0 + 1, t.1 + at as u64);
    }
    t
}

fn every_std(data: &str, needle: &str) -> Total {
    let mut t = (0, 0);
    for (at, _) in data.match_indices(needle) {
        t = (t.0 + 1, t.1 + at as u64);
    }
    t
}

fn lines(data: &[u8], needle: &[u8]) -> Total {
    let finder = memmem::Finder::new(needle);
    let (mut t, mut from) = ((0, 0), 0);
    while let Some(i) = finder.find(&data[from..]) {
        let at = from + i;
        t = (t.0 + 1, t.1 + at as u64);
        match memchr(b'\n', &data[at + needle.len()..]) {
            Some(i) => from = at + needle.len() + i,
            None => break,
        }
    }
    t
}

fn lines_std(data: &str, needle: &str) -> Total {
    let (mut t, mut from) = ((0, 0), 0);
    while let Some(i) = data[from..].find(needle) {
        let at = from + i;
        t = (t.0 + 1, t.1 + at as u64);
        match data[at + needle.len()..].find('\n') {
            Some(i) => from = at + needle.len() + i,
            None => break,
        }
    }
    t
}

fn blocks(data: &[u8], needle: &[u8], size: usize) -> Total {
    let finder = memmem::Finder::new(needle);
    let mut t = (0, 0);
    for (i, block) in data.chunks_exact(size).enumerate() {
        if let Some(at) = finder.find(block) {
            t = (t.0 + 1, t.1 + (i * size + at) as u64);
        }
    }
    t
}

fn main() {
    let a: Vec<String> = args().collect();
    let data = std::fs::read(&a[2]).unwrap();
    let text = if a[1].ends_with("std") { std::str::from_utf8(&data).unwrap() } else { "" };
    let (needle, size) = (a[3].as_bytes(), a[5].parse().unwrap());
    let mut total: Total = (0, 0);
    for _ in 0..a[4].parse::<u64>().unwrap() {
        let t = match a[1].as_str() {
            "every" => every(&data, needle),
            "every-std" => every_std(text, &a[3]),
            "lines" => lines(&data, needle),
            "lines-std" => lines_std(text, &a[3]),
            "blocks" => blocks(&data, needle, size),
            _ => panic!("unknown mode"),
        };
        total = (total.0 + t.0, total.1.wrapping_add(t.1));
    }
    println!("{} {}", total.0, total.1);
}
