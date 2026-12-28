use crate::{fold, lcg, mix, SEED};
use memchr::memmem;

const NEEDLES: [&str; 16] = [
    "struct",
    "enum",
    "trait",
    "service",
    "layer",
    "impl",
    "const",
    "namespace",
    "match",
    "while",
    "return",
    "break",
    "continue",
    "fails",
    "needs",
    "provide",
];

pub fn source(len: usize) -> Vec<u8> {
    let mut src = Vec::with_capacity(len + 64);
    let mut rng = 0xfeedfacecafebeef;
    let mut col = 0;
    while src.len() < len {
        let r = lcg(&mut rng) >> 32;
        match r % 128 {
            i @ 0..16 => src.extend_from_slice(NEEDLES[i as usize].as_bytes()),
            16..40 => {
                src.extend_from_slice(b"alpha_");
                src.push(b'0' + (r & 7) as u8);
            }
            40..64 => {
                src.extend_from_slice(b"value_x");
                src.push(b'a' + ((r >> 3) & 7) as u8);
            }
            64..88 => src.extend_from_slice(b"node_id"),
            88..104 => src.extend_from_slice(b"compute_hash"),
            104..116 => src.extend_from_slice(b"u64"),
            _ => src.extend_from_slice(b"0x1a2b"),
        }
        col = (col + 1) % 10;
        src.push(if col == 0 { b'\n' } else { b' ' });
    }
    src.truncate(len);
    src
}

pub fn keywords(src: &[u8]) -> u64 {
    let mut acc = SEED;
    for limit in [8, 16] {
        let mut n = 0;
        let mut total = 0u64;
        for (id, needle) in NEEDLES[..limit].iter().enumerate() {
            for pos in memmem::find_iter(src, needle.as_bytes()) {
                n += 1;
                total = total.wrapping_add(mix(((pos << 8) | id) as u64));
            }
        }
        acc = fold(fold(acc, n), total);
    }
    acc
}

pub struct Inputs {
    text: Vec<u8>,
    probes: Vec<Vec<u8>>,
}

pub fn utf8(len: usize) -> Inputs {
    let mut text = Vec::with_capacity(len);
    let mut rng = 0x3141592653589793;
    while text.len() + 16 <= len {
        let r = lcg(&mut rng) >> 32;
        for k in 0..12 {
            text.push(b'a' + ((r + k * 5) % 26) as u8);
        }
        let bits = (r & 31) as u8;
        text.extend_from_slice(&match r % 3 {
            0 => [0xc3, 0xa0 + bits, 0xc3, 0xa0 + ((r >> 5) & 31) as u8],
            1 => [0xe4, 0xb8, 0x80 + bits, 0x20],
            _ => [0xf0, 0x9f, 0x98, 0x80 + bits],
        });
    }
    text.resize(len, b' ');
    let tails: &[&[u8]] = &[
        &[0x80],
        &[0xc0, 0xaf],
        &[0xe0, 0x80, 0xaf],
        &[0xed, 0xa0, 0x80],
        &[0xf4, 0x90, 0x80, 0x80],
        &[0xc3],
        &[0xf0, 0x9f, 0x98],
        &[0xff],
    ];
    let probes = tails
        .iter()
        .map(|&tail| [b"ok_prefix_", tail].concat())
        .collect();
    Inputs { text, probes }
}

pub fn validate(input: &Inputs) -> u64 {
    use simdutf8::basic::from_utf8;
    let len = from_utf8(&input.text).map_or(0, |s| s.len() as u64);
    let mut mask = 0;
    for (i, p) in input.probes.iter().enumerate() {
        if from_utf8(p).is_err() {
            mask |= 1 << i;
        }
    }
    fold(fold(SEED, len), mask)
}
