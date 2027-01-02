// flate2 with miniz_oxide or zlib-rs as its pure Rust backend, crc32fast and simd-adler32.
// Usage: inflate raw|gzip|stream|crc32|adler32 FILE SIZE REPEAT [OUTPUT].
use flate2::{bufread::GzDecoder, Decompress, FlushDecompress, Status};
use std::io::{BufRead, Read};

/// Hands out a slice in pieces of 64 KiB. A BufReader would copy them first.
struct Pieces<'a>(&'a [u8]);

impl Read for Pieces<'_> {
    fn read(&mut self, out: &mut [u8]) -> std::io::Result<usize> {
        self.0.read(out)
    }
}

impl BufRead for Pieces<'_> {
    fn fill_buf(&mut self) -> std::io::Result<&[u8]> {
        Ok(&self.0[..self.0.len().min(65536)])
    }
    fn consume(&mut self, n: usize) {
        self.0 = &self.0[n..];
    }
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let input = std::fs::read(&args[2]).unwrap();
    let size: usize = args[3].parse().unwrap();
    let repeat: usize = args[4].parse().unwrap();
    match args[1].as_str() {
        "crc32" => {
            let mut hasher = crc32fast::Hasher::new();
            for _ in 0..repeat {
                hasher.update(&input);
            }
            return println!("{} {}", input.len(), hasher.finalize());
        }
        "adler32" => {
            let mut hasher = simd_adler32::Adler32::new();
            for _ in 0..repeat {
                hasher.write(&input);
            }
            return println!("{} {}", input.len(), hasher.finish());
        }
        "stream" => {
            // Pieces of 64 KiB in and out.
            let (mut chunk, mut total) = (vec![0u8; 65536], 0);
            for _ in 0..repeat {
                let mut decoder = GzDecoder::new(Pieces(&input));
                total = 0;
                loop {
                    match decoder.read(&mut chunk).unwrap() {
                        0 => break,
                        n => total += n,
                    }
                }
            }
            return println!("{}", total);
        }
        _ => {}
    }
    let mut out = vec![0u8; size];
    let mut got = 0;
    let mut raw = Decompress::new(false);
    for _ in 0..repeat {
        if args[1] == "gzip" {
            let mut decoder = GzDecoder::new(&input[..]);
            decoder.read_exact(&mut out).unwrap();
            // The checksum is verified when the decoder reports the end.
            assert_eq!(decoder.read(&mut [0u8; 1]).unwrap(), 0);
            got = size;
        } else {
            raw.reset(false);
            let status = raw.decompress(&input, &mut out, FlushDecompress::Finish).unwrap();
            assert!(matches!(status, Status::StreamEnd));
            got = raw.total_out() as usize;
        }
    }
    let sample = out[..got].iter().step_by(1021).fold(0u32, |h, &b| h.wrapping_mul(31).wrapping_add(b as u32));
    println!("{} {}", got, sample);
    if let Some(path) = args.get(5) {
        std::fs::write(path, &out[..got]).unwrap();
    }
}
