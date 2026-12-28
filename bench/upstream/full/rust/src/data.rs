use crate::{fold, lcg, mix, GOLDEN, SEED};
use serde_json::Value;
use std::fmt::Write;

pub fn words(n: u64) -> Vec<u64> {
    (0..n).map(mix).collect()
}

pub fn bytes(n: u64) -> Vec<u8> {
    (0..n).map(|i| mix(i) as u8).collect()
}

pub fn sum(xs: &[u64]) -> u64 {
    xs.iter().copied().fold(0, u64::wrapping_add)
}

pub fn equal((a, b): &(Vec<u8>, Vec<u8>)) -> u64 {
    if a == b {
        fold(1, a.len() as u64)
    } else {
        0
    }
}

pub fn text(n: usize) -> Vec<u8> {
    let mut rng = 12345;
    let mut left = 0;
    (0..n)
        .map(|_| {
            let x = lcg(&mut rng);
            if left == 0 {
                left = 20 + (x >> 58);
                b'\n'
            } else {
                left -= 1;
                b'a' + (x >> 60) as u8
            }
        })
        .collect()
}

pub fn lines(src: &[u8]) -> u64 {
    let mut lens = Vec::new();
    let mut start = 0;
    for end in memchr::memchr_iter(b'\n', src) {
        lens.push(end - start);
        start = end + 1;
    }
    if start < src.len() {
        lens.push(src.len() - start);
    }
    lens.iter()
        .fold(lens.len() as u64, |h, &len| fold(h, len as u64))
}

pub fn format(xs: &[u64]) -> u64 {
    let mut acc = 0;
    for &x in xs {
        let mut buffer = itoa::Buffer::new();
        let s = buffer.format(x).as_bytes();
        acc = fold(acc, s.len() as u64);
        acc = fold(acc, s[0] as u64 + s[s.len() - 1] as u64);
    }
    acc
}

pub fn decimals(n: u64) -> Vec<String> {
    (0..n)
        .map(|i| {
            let digits = (mix(i ^ GOLDEN) % 19) as u32 + 1;
            let lo = 10u64.pow(digits - 1);
            (lo + (mix(i) % (10u64.pow(digits) - lo))).to_string()
        })
        .collect()
}

pub fn parse(xs: &[String]) -> u64 {
    xs.iter()
        .map(|s| s.parse::<u64>().unwrap_or_default())
        .fold(0, u64::wrapping_add)
}

pub fn json(n: u64) -> String {
    let mut doc = String::from("[");
    for i in 0..n {
        if i > 0 {
            doc.push(',');
        }
        write!(
            doc,
            r#"{{"id":{},"name":"user{}","ok":{},"v":{}}}"#,
            mix(i) % 1_000_000,
            mix(i + 1) % 10_000,
            mix(i + 2) & 1 == 0,
            mix(i + 3) % 100_000_000
        )
        .unwrap();
    }
    doc.push(']');
    doc
}

fn json_fold(acc: u64, v: &Value) -> u64 {
    match v {
        Value::Null => fold(acc, 0x11),
        Value::Bool(b) => fold(acc, if *b { 0x22 } else { 0x33 }),
        Value::Number(x) => {
            let len = match x.as_u64() {
                Some(0) => 1,
                Some(n) => n.ilog10() as u64 + 1,
                None => x.to_string().len() as u64,
            };
            fold(acc, 0x44 + len)
        }
        Value::String(s) => fold(acc, 0x55 + s.len() as u64),
        Value::Array(xs) => xs.iter().fold(fold(acc, 0x66 + xs.len() as u64), json_fold),
        Value::Object(m) => m
            .iter()
            .fold(fold(acc, 0x77 + m.len() as u64), |a, (k, v)| {
                json_fold(fold(a, 0x88 + k.len() as u64), v)
            }),
    }
}

pub fn parse_json(doc: &str) -> u64 {
    json_fold(0, &serde_json::from_str(doc).unwrap())
}

pub fn push_str(n: usize) -> u64 {
    let mut s = String::new();
    let mut sum = 0;
    for i in 0..n {
        s.push_str("abcdefgh");
        if s.len() == 4096 {
            sum += s.as_bytes()[i & 4095] as u64;
            s.clear();
        }
    }
    sum ^ s.len() as u64
}

pub fn join(n: usize) -> u64 {
    let parts: Vec<_> = (0..8).map(|i| format!("part{i}")).collect();
    let seps: Vec<_> = (0..64).map(|i| format!(",{i}")).collect();
    let mut h = SEED;
    for i in 0..n {
        let joined = parts.join(&seps[i & 63]);
        h = fold(h, (joined.len() ^ i) as u64);
        for b in joined.bytes() {
            h = fold(h, b as u64);
        }
    }
    h
}
