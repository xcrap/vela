// A zlib stream from flate2, with miniz_oxide or zlib-rs as its pure Rust backend.
// Usage: compress LEVEL FILE [OUTPUT]. Prints the stream's length and CRC-32.
use flate2::{Compress, Compression, FlushCompress, Status};

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let level: u32 = args[1].parse().unwrap();
    let input = std::fs::read(&args[2]).unwrap();
    let mut output = Vec::with_capacity(input.len() + input.len() / 1000 + 1024);
    let mut encoder = Compress::new(Compression::new(level), true);
    let status = encoder.compress_vec(&input, &mut output, FlushCompress::Finish).unwrap();
    assert!(matches!(status, Status::StreamEnd));
    println!("{} {}", output.len(), crc32fast::hash(&output));
    if let Some(path) = args.get(3) {
        std::fs::write(path, &output).unwrap();
    }
}
