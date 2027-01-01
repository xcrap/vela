// zlib streams from flate2, with miniz_oxide or zlib-rs as its pure Rust backend.
// Usage: compress LEVEL FILE [OUTPUT [SIZE]]. With SIZE, every SIZE bytes of the
// file become a stream of their own, and the encoder keeps its state between
// them. An OUTPUT of - writes nothing. Prints the length and CRC-32 of all streams.
use flate2::{Compress, Compression, FlushCompress, Status};

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let level: u32 = args[1].parse().unwrap();
    let input = std::fs::read(&args[2]).unwrap();
    let piece = args.get(4).map_or(input.len().max(1), |size| size.parse().unwrap());
    let path = args.get(3).filter(|path| *path != "-");
    let mut output = Vec::with_capacity(piece + piece / 1000 + 1024);
    let mut all = Vec::new();
    let mut encoder = Compress::new(Compression::new(level), true);
    let mut hash = crc32fast::Hasher::new();
    let mut total = 0;
    let mut at = 0;
    loop {
        let part = &input[at..input.len().min(at + piece)];
        output.clear();
        // A full output vector ends a call early. Add room and continue.
        loop {
            let done = encoder.total_in() as usize;
            match encoder.compress_vec(&part[done..], &mut output, FlushCompress::Finish).unwrap() {
                Status::StreamEnd => break,
                _ => output.reserve(1 << 20),
            }
        }
        encoder.reset();
        hash.update(&output);
        total += output.len();
        if path.is_some() {
            all.extend_from_slice(&output);
        }
        at += part.len();
        if at >= input.len() {
            break;
        }
    }
    println!("{} {}", total, hash.finalize());
    if let Some(path) = path {
        std::fs::write(path, &all).unwrap();
    }
}
