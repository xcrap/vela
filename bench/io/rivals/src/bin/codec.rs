//! codec gzip|deflate LEVEL FILE OUT, codec gunzip FILE OUT, codec crc32|adler32 FILE.
//! Compression uses zlib-rs, a Rust port of zlib-ng.
use flate2::{Compress, Compression, FlushCompress};
use io_rivals::map;
use std::io::{Read, Write};
use std::path::Path;

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args: Vec<String> = std::env::args().collect();
    match args[1].as_str() {
        "gzip" => {
            let data = map(Path::new(&args[3]))?;
            let out = Vec::with_capacity(data.len() / 2 + 1024);
            let mut encoder = flate2::write::GzEncoder::new(out, Compression::new(args[2].parse()?));
            encoder.write_all(&data)?;
            std::fs::write(&args[4], encoder.finish()?)?;
        }
        "deflate" => {
            let data = map(Path::new(&args[3]))?;
            let mut out = Vec::with_capacity(data.len() + data.len() / 1000 + 1024);
            let mut state = Compress::new(Compression::new(args[2].parse()?), false);
            state.compress_vec(&data, &mut out, FlushCompress::Finish)?;
            std::fs::write(&args[4], out)?;
        }
        "gunzip" => {
            let data = map(Path::new(&args[2]))?;
            // The trailer holds the size modulo 2^32, a good first guess.
            let tail: [u8; 4] = data[data.len().checked_sub(4).ok_or("truncated")?..].try_into()?;
            let mut out = Vec::with_capacity(u32::from_le_bytes(tail) as usize + 1);
            flate2::bufread::MultiGzDecoder::new(&data[..]).read_to_end(&mut out)?;
            std::fs::write(&args[3], out)?;
        }
        "crc32" => println!("{}", crc32fast::hash(&map(Path::new(&args[2]))?)),
        "adler32" => println!("{}", simd_adler32::adler32(&&map(Path::new(&args[2]))?[..])),
        _ => return Err("unknown mode".into()),
    }
    Ok(())
}
