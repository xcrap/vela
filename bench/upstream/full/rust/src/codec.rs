use crate::{fold, mix, GOLDEN, SEED};
use std::path::PathBuf;

pub fn encode(bytes: &[u8]) -> u64 {
    let encoded = faster_hex::hex_string(bytes);
    encoded
        .bytes()
        .step_by(97)
        .fold(encoded.len() as u64, |h, b| fold(h, b as u64))
}

pub fn decode(hex: &str) -> u64 {
    let mut dst = vec![0; hex.len() / 2];
    faster_hex::hex_decode(hex.as_bytes(), &mut dst).unwrap();
    dst.len() as u64 + dst.iter().map(|&x| x as u64).sum::<u64>()
}

pub fn blake3(data: &[u8]) -> u64 {
    blake3::hash(data)
        .as_bytes()
        .iter()
        .fold(0, |h, &b| h.wrapping_mul(257).wrapping_add(b as u64))
}

fn fold_le(mut h: u64, data: &[u8]) -> u64 {
    let (chunks, tail) = data.as_chunks::<8>();
    for &chunk in chunks {
        h = fold(h, u64::from_le_bytes(chunk));
    }
    for &b in tail {
        h = fold(h, b as u64);
    }
    h
}

pub fn sha256(data: &[u8]) -> u64 {
    use sha2::{Digest, Sha256};
    fold_le(SEED, &Sha256::digest(data))
}

pub fn frame() -> Vec<u8> {
    let path = std::env::var_os("BVR_ZSTD_FRAME")
        .map(PathBuf::from)
        .unwrap_or_else(|| {
            PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../fixtures/zstd_frame.bin")
        });
    std::fs::read(path).expect("reading BVR_ZSTD_FRAME")
}

pub fn decompress(frame: &[u8]) -> u64 {
    let bytes = zstd::bulk::decompress(frame, 4_194_304 + 1024).unwrap();
    fold_le(fold(SEED, bytes.len() as u64), &bytes)
}

pub fn floats(n: u64) -> Vec<f64> {
    (0..n)
        .map(|i| {
            let h = mix(i.wrapping_add(GOLDEN));
            let magnitude = match i % 4 {
                0 => (h % 1_000_001) as f64,
                1 => {
                    (h % 100_000_000) as f64
                        / [10., 100., 1_000., 10_000.][((h >> 28) & 3) as usize]
                }
                kind => {
                    let exp = if kind == 2 {
                        980 + ((h >> 52) % 41)
                    } else {
                        1040 + ((h >> 52) % 51)
                    };
                    f64::from_bits((exp << 52) | (h & 0x000f_ffff_ffff_ffff))
                }
            };
            if h >> 63 != 0 {
                -magnitude
            } else {
                magnitude
            }
        })
        .collect()
}

pub fn round_trip(xs: &[f64]) -> u64 {
    let mut buf = ryu::Buffer::new();
    xs.iter().fold(SEED, |h, &v| {
        let parsed = buf.format(v).parse::<f64>().unwrap();
        fold(h, parsed.to_bits())
    })
}

pub struct Batch {
    records: Vec<Record>,
    payload: Vec<u8>,
}

struct Record {
    tag: u8,
    fields: [u64; 3],
    offset: u32,
    len: u8,
}

fn skew(h: u64) -> u64 {
    match h % 100 {
        0..50 => h & 0x7f,
        50..75 => 0x80 + ((h >> 8) & 0x3f7f),
        75..90 => 0x4000 + ((h >> 8) & 0x0fff_ffff),
        _ => h & 0x00ff_ffff_ffff_ffff,
    }
}

pub fn records(n: u64) -> Batch {
    let mut payload = Vec::with_capacity(n as usize * 8);
    let records = (0..n)
        .map(|i| {
            let h = [mix(i * 3), mix(i * 3 + 1), mix(i * 3 + 2)];
            let offset = payload.len() as u32;
            let len = ((h[0] >> 56) & 15) as u8;
            for k in 0..len {
                payload.push((h[2] >> ((k & 7) * 8)) as u8 ^ k);
            }
            Record {
                tag: (h[0] & 31) as u8,
                fields: h.map(skew),
                offset,
                len,
            }
        })
        .collect();
    Batch { records, payload }
}

fn write(out: &mut Vec<u8>, mut x: u64) {
    while x >= 128 {
        out.push(x as u8 | 128);
        x >>= 7;
    }
    out.push(x as u8);
}

fn read(bytes: &[u8], at: &mut usize) -> Option<u64> {
    let mut x = 0;
    for shift in (0..64).step_by(7) {
        let b = *bytes.get(*at)?;
        *at += 1;
        if shift == 63 && b > 1 {
            return None;
        }
        x |= ((b & 127) as u64) << shift;
        if b < 128 {
            return Some(x);
        }
    }
    None
}

fn unpack(wire: &[u8], count: usize) -> Option<u64> {
    let mut h = fold(SEED, wire.len() as u64);
    let mut at = 0;
    for _ in 0..count {
        let tag = *wire.get(at)? as u64;
        at += 1;
        let a = read(wire, &mut at)?;
        let b = read(wire, &mut at)?;
        let c = read(wire, &mut at)?;
        let len = read(wire, &mut at)?;
        let end = at.checked_add(len as usize)?;
        let payload = wire.get(at..end)?;
        let ps = if payload.is_empty() {
            0
        } else {
            payload[0] as u64 ^ ((*payload.last()? as u64) << 8)
        };
        at = end;
        h = fold(h, tag ^ a ^ b ^ c ^ (len << 16) ^ ps);
    }
    Some(fold(h, at as u64))
}

pub fn wire(batch: &Batch) -> u64 {
    let mut bytes = Vec::with_capacity(batch.records.len() * 20);
    for rec in &batch.records {
        bytes.push(rec.tag);
        for x in rec.fields {
            write(&mut bytes, x);
        }
        write(&mut bytes, rec.len as u64);
        let start = rec.offset as usize;
        bytes.extend_from_slice(&batch.payload[start..start + rec.len as usize]);
    }
    unpack(&bytes, batch.records.len()).unwrap()
}

#[test]
fn varint_boundaries() {
    for x in [0, 1, 127, 128, 16383, 16384, u64::MAX] {
        let mut bytes = Vec::new();
        write(&mut bytes, x);
        let mut at = 0;
        assert_eq!(read(&bytes, &mut at), Some(x));
        assert_eq!(at, bytes.len());
        bytes.pop();
        assert_eq!(read(&bytes, &mut 0), None);
    }
    assert_eq!(read(&[0xff; 10], &mut 0), None);
    assert_eq!(unpack(&[0, 0, 0, 0, 1], 1), None);
}
