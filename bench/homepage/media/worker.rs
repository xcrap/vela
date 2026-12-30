//! Rust's standard float parser and the same one-call-per-stream codec
//! adapters as Vela. Inputs and outputs are owned by this process.
use std::{env, fs, path::Path};

extern "C" {
    fn vx_ext_beginCodec(op: u64, out: *mut u8, capacity: u64);
    fn vx_ext_transform(data: *const u8, size: u64, out: *mut u8, capacity: u64) -> u64;
    fn vx_ext_closeCodec();
}

fn transform(data: &[u8], out: &mut [u8]) -> u64 {
    // The adapter bounds its writes by the supplied capacity and retains no spans.
    unsafe { vx_ext_transform(data.as_ptr(), data.len() as u64, out.as_mut_ptr(), out.len() as u64) }
}

fn hash(start: u64, data: &[u8]) -> u64 {
    data.iter().fold(start, |h, b| (h ^ u64::from(*b)).wrapping_mul(1099511628211))
}

fn floats(path: &str) {
    let source = fs::read_to_string(path).unwrap();
    let (mut count, mut xor, mut sum) = (0_u64, 0_u64, 0_u64);
    for line in source.lines().filter(|s| !s.is_empty()) {
        let v = line.parse::<f64>().unwrap();
        assert!(v.is_finite());
        count += 1;
        xor ^= v.to_bits();
        sum = sum.wrapping_add(v.to_bits());
    }
    println!("{count}\n{xor}\n{sum}");
}

fn main() {
    let args: Vec<_> = env::args().skip(1).collect();
    if args[0] == "float" {
        return floats(&args[1]);
    }
    let mode: u64 = args[0].parse().unwrap();
    let rounds: usize = args[1].parse().unwrap();
    let dump = &args[2];
    let files: Vec<_> = args[3..].iter().map(|name| fs::read(name).unwrap()).collect();
    assert!(rounds > 0 && !files.is_empty());
    let mut out = vec![0_u8; 1 << 26];
    // One session per command. No callbacks or concurrent entry.
    unsafe { vx_ext_beginCodec(mode, out.as_mut_ptr(), out.len() as u64) };
    let mut digest = 14695981039346656037;
    if matches!(mode, 10 | 11) {
        let mut shape = 0;
        digest = 0;
        for i in 0..rounds {
            shape = transform(&files[0], &mut out);
            let n = (shape >> 32) * (shape & 0xffffffff) * 4;
            if i == 0 {
                let pixels = &out[..n as usize];
                digest = hash(14695981039346656037, pixels);
                if dump != "-" {
                    fs::write(dump, pixels).unwrap();
                }
            }
        }
        println!("{}\n{}\n{}", shape >> 32, shape & 0xffffffff, digest);
    } else {
        let path = |i| Path::new(dump).join(format!("in{i}.zz"));
        let coded: Vec<_> = if mode == 0 {
            (0..files.len()).map(|i| fs::read(path(i)).unwrap()).collect()
        } else {
            Vec::new()
        };
        let mut total = 0;
        for r in 0..rounds {
            total = 0;
            for (i, raw) in files.iter().enumerate() {
                let bytes = if mode == 0 { &coded[i] } else { raw };
                let n = transform(bytes, &mut out) as usize;
                if mode == 0 {
                    assert_eq!(n, raw.len());
                    if r == 0 {
                        digest = hash(digest, &out[..n]);
                    }
                } else if r == 0 && dump != "-" {
                    fs::write(path(i), &out[..n]).unwrap();
                }
                total += n;
            }
        }
        println!("{}\n{}", files.iter().map(Vec::len).sum::<usize>(), total);
        if mode == 0 {
            println!("{digest}");
        }
    }
    unsafe { vx_ext_closeCodec() };
}
