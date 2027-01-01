// A zlib stream from flate2, with miniz_oxide or zlib-rs as its pure Rust backend.
// Usage: compress LEVEL FILE [OUTPUT]. Prints the stream's length and CRC-32.
use flate2::{Compress, Compression, FlushCompress, Status};

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let level: u32 = args[1].parse().unwrap();
    let input = std::fs::read(&args[2]).unwrap();
    let mut output = Vec::with_capacity(input.len() + input.len() / 1000 + 1024);
    let mut encoder = Compress::new(Compression::new(level), true);
    // A full output vector ends a call early. Add room and continue.
    loop {
        let done = encoder.total_in() as usize;
        match encoder.compress_vec(&input[done..], &mut output, FlushCompress::Finish).unwrap() {
            Status::StreamEnd => break,
            _ => output.reserve(1 << 20),
        }
    }
    println!("{} {}", output.len(), crc32fast::hash(&output));
    if let Some(path) = args.get(3) {
        std::fs::write(path, &output).unwrap();
    }
}
