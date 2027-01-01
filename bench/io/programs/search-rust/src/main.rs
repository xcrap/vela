// The Rust rival of search.vel. The searcher is the memchr crate, which is
// what ripgrep and the regex crate use, or the standard library ("std").
use memchr::{memchr, memchr_iter, memmem, memrchr, memrchr_iter};
use std::env::args;
use std::hint::black_box;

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

fn numbered(data: &[u8], needle: &[u8]) -> Total {
    let finder = memmem::Finder::new(needle);
    let (mut t, mut from, mut line, mut counted) = ((0, 0), 0, 1u64, 0);
    while let Some(i) = finder.find(&data[from..]) {
        let at = from + i;
        let begin = memrchr(b'\n', &data[..at]).map_or(0, |i| i + 1);
        line += memchr_iter(b'\n', &data[counted..begin]).count() as u64;
        counted = begin;
        t = (t.0 + 1, t.1 + line + begin as u64);
        match memchr(b'\n', &data[at..]) {
            Some(i) => from = at + i,
            None => break,
        }
    }
    t
}

fn backward(data: &[u8]) -> Total {
    memrchr_iter(b'\n', data).fold((0, 0), |t, at| (t.0 + 1, t.1 + at as u64))
}

fn lengths(data: &[u8]) -> Total {
    let mut all = Vec::new();
    let mut start = 0;
    for at in memchr_iter(b'\n', data) {
        all.push((at - start) as u64);
        start = at + 1;
    }
    if start < data.len() {
        all.push((data.len() - start) as u64);
    }
    (all.len() as u64, all.iter().map(|n| n * n).sum())
}

fn lengths_std(data: &[u8]) -> Total {
    let mut all: Vec<u64> = data.split(|&b| b == b'\n').map(|line| line.len() as u64).collect();
    if data.is_empty() || data.ends_with(b"\n") {
        all.pop();
    }
    (all.len() as u64, all.iter().map(|n| n * n).sum())
}

fn repeated(data: &[u8], size: usize) -> Total {
    let mut t = (0, 0);
    for i in 1..data.len() / size {
        if data[(i - 1) * size..i * size] == data[i * size..(i + 1) * size] {
            t = (t.0 + 1, t.1 + i as u64);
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
            "count" => (memchr_iter(b'\n', black_box(&data)).count() as u64, 0),
            "count-std" => (black_box(&data).iter().filter(|&&b| b == b'\n').count() as u64, 0),
            "numbered" => numbered(&data, needle),
            "backward" => backward(&data),
            "lengths" => lengths(&data),
            "lengths-std" => lengths_std(&data),
            "repeated-std" => repeated(&data, size),
            "contains" => (memmem::find(black_box(&data), needle).is_some() as u64, 0),
            "contains-std" => (black_box(text).contains(&a[3]) as u64, 0),
            _ => panic!("unknown mode"),
        };
        total = (total.0 + t.0, total.1.wrapping_add(t.1));
    }
    println!("{} {}", total.0, total.1);
}
