// The Rust side of map.vel. "mmap" is memmap2 as documented, "advised" adds
// its WillNeed hint, "read" is std::fs::read, "reuse" fills one Vec again and
// again and "stream" reads through one 1 MiB buffer.
use memmap2::{Advice, Mmap};
use std::fs::File;
use std::io::Read;

fn work(kind: &str, data: &[u8]) -> u64 {
    let n = data.len() as u64;
    match kind {
        "sum" => n + data.iter().map(|&b| b as u64).sum::<u64>(),
        "touch" => n + data.iter().step_by(4096).map(|&b| b as u64).sum::<u64>(),
        _ => n + data.get(data.len() / 2).map_or(0, |&b| b as u64),
    }
}

fn main() -> std::io::Result<()> {
    let args: Vec<String> = std::env::args().collect();
    let (method, kind, path) = (args[1].as_str(), args[2].as_str(), &args[4]);
    let repeat: u64 = args[3].parse().unwrap();
    let mut sum = 0u64;
    let mut buffer = Vec::new();
    for _ in 0..repeat {
        sum = sum.wrapping_add(match method {
            "mmap" => work(kind, &unsafe { Mmap::map(&File::open(path)?)? }),
            "advised" => {
                let map = unsafe { Mmap::map(&File::open(path)?)? };
                map.advise(Advice::WillNeed)?;
                work(kind, &map)
            }
            "read" => work(kind, &std::fs::read(path)?),
            "reuse" => {
                buffer.clear();
                File::open(path)?.read_to_end(&mut buffer)?;
                work(kind, &buffer)
            }
            _ => {
                // Blocks are multiples of 4096 bytes except the last one.
                buffer.resize(1 << 20, 0);
                let mut file = File::open(path)?;
                let mut part = 0;
                loop {
                    let mut have = 0;
                    while have < buffer.len() {
                        let n = file.read(&mut buffer[have..])?;
                        if n == 0 { break }
                        have += n;
                    }
                    if have == 0 { break }
                    part += work(kind, &buffer[..have]);
                }
                part
            }
        });
    }
    println!("{sum}");
    Ok(())
}
